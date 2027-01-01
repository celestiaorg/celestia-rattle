// Exercise the reference CAT implementation with the real ABCI application.
use abci_server::{Application, codec::encode_frame};
use app::{AbciApp, App};
use mempool::{AppConnMempool, CachedTx, MempoolConfig, TxInfo, TxPool, abci::*, tx_key};
use prost::Message;
use std::{
    io::{Read, Write},
    sync::{Arc, Mutex},
};

struct Connection(Arc<Mutex<App>>);
impl AppConnMempool for Connection {
    fn check_tx(&self, req: RequestCheckTx) -> Result<ResponseCheckTx, String> {
        self.0.lock().unwrap().check_tx(&req)
    }
    fn query_sequence(&self, signer: &[u8]) -> Result<u64, String> {
        Ok(self.0.lock().unwrap().query_sequence(signer).sequence)
    }
}
fn limit(b: &[u8]) -> i64 {
    i64::from_be_bytes(b[..8].try_into().unwrap())
}
fn list(txs: Vec<CachedTx>) -> Vec<u8> {
    let mut b = vec![];
    for tx in txs {
        b.extend(encode_frame(tx.tx()))
    }
    b
}
/// Answer each framed ABCI request as it comes, for mempool_oracle.go.
fn serve(app: &AbciApp) {
    let mut input = std::io::stdin().lock();
    loop {
        let (mut size, mut shift) = (0, 0);
        loop {
            let mut byte = [0];
            if input.read_exact(&mut byte).is_err() {
                return;
            }
            size |= usize::from(byte[0] & 127) << shift;
            shift += 7;
            if byte[0] < 128 {
                break;
            }
        }
        let mut raw = vec![0; size];
        input.read_exact(&mut raw).unwrap();
        let value = app.handle(Request::decode(&raw[..]).unwrap().value.unwrap());
        let reply = Response { value: Some(value) }.encode_to_vec();
        let mut out = std::io::stdout().lock();
        out.write_all(&encode_frame(&reply)).unwrap();
        out.flush().unwrap();
    }
}
fn main() {
    let app = AbciApp::default();
    if std::env::args().nth(1).as_deref() == Some("--app") {
        return serve(&app);
    }
    let mut cfg = MempoolConfig::celestia_app();
    let mut args = std::env::args().skip(1);
    if let Some(b) = args.next() {
        cfg.max_txs_bytes = b.parse().unwrap();
        cfg.max_tx_bytes = args.next().unwrap().parse().unwrap();
        cfg.ttl_num_blocks = args.next().unwrap().parse().unwrap();
        cfg.size = args.next().unwrap().parse().unwrap();
        cfg.cache_size = args.next().unwrap().parse().unwrap();
    }
    let pool = TxPool::new(cfg, Arc::new(Connection(app.shared())), 0);
    let mut pending = None;
    let mut buf = vec![];
    std::io::stdin().read_to_end(&mut buf).unwrap();
    let mut r = buf.as_slice();
    while !r.is_empty() {
        let n = prost::decode_length_delimiter(&mut r).unwrap();
        let (op, rest) = r.split_at(n);
        r = rest;
        let b = &op[1..];
        let out = match op[0] {
            0 => {
                let v = Request::decode(b).unwrap().value.unwrap();
                if let request::Value::FinalizeBlock(block) = &v {
                    pending = Some((
                        block.height,
                        block
                            .txs
                            .iter()
                            .map(|tx| CachedTx::new(tx.to_vec()))
                            .collect::<Vec<_>>(),
                    ));
                }
                let reply = app.handle(v);
                if matches!(reply, response::Value::Commit(_)) {
                    let (h, txs) = pending.take().unwrap();
                    pool.lock()
                        .update(
                            h,
                            &txs,
                            &vec![ExecTxResult::default(); txs.len()],
                            None,
                            None,
                        )
                        .unwrap()
                }
                Response { value: Some(reply) }.encode_to_vec()
            }
            1 => Response {
                value: Some(match pool.check_tx(b, TxInfo::default()) {
                    Ok(r) => response::Value::CheckTx(r),
                    Err(e) => response::Value::Exception(ResponseException {
                        error: e.to_string(),
                    }),
                }),
            }
            .encode_to_vec(),
            2 => list(pool.reap_max_bytes_max_gas(limit(b), limit(&b[8..]))),
            3 => {
                pool.remove_tx_by_key(&tx_key(b));
                vec![]
            }
            4 => {
                pool.flush();
                vec![]
            }
            5 => {
                let key = tx_key(b);
                let (rejected, code, log) = pool.was_recently_rejected(&key);
                let mut out = vec![
                    pool.has(&key) as u8,
                    pool.was_recently_evicted(&key) as u8,
                    rejected as u8,
                ];
                out.extend(code.to_be_bytes());
                out.extend(log.as_bytes());
                out
            }
            6 => list(pool.reap_max_txs(limit(b))),
            7 => [
                pool.height().to_be_bytes(),
                (pool.size() as i64).to_be_bytes(),
                pool.size_bytes().to_be_bytes(),
            ]
            .concat(),
            8 => {
                let mut req = RequestPrepareProposal::decode(&b[16..]).unwrap();
                assert!(req.txs.is_empty());
                req.txs = pool
                    .reap_max_bytes_max_gas(limit(b), limit(&b[8..]))
                    .iter()
                    .map(|tx| tx.tx().to_vec())
                    .collect();
                Response {
                    value: Some(app.handle(request::Value::PrepareProposal(req))),
                }
                .encode_to_vec()
            }
            _ => panic!(),
        };
        std::io::stdout().write_all(&encode_frame(&out)).unwrap();
    }
}
