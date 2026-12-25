// Apply celestia-rs RPC encoding to live Rust ABCI results.
mod rpc_events;
use ctypes::proto::abci::{Response, response};
use prost::Message;
use rpc::{
    encode,
    json::J,
    server::{Id, RpcResponse},
};
use std::io::{Read, Write};
fn main() {
    if std::env::args().nth(1).as_deref() == Some("--routes") {
        for route in rpc::env::ROUTES {
            let names = route.args.iter().map(|(name, _)| *name).collect::<Vec<_>>();
            println!("{} {}", route.name, names.join(" "));
        }
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--body-limit") {
        print!(
            "{}",
            RpcResponse::invalid_request(
                None,
                "error reading request body: http: request body too large"
            )
            .encode()
        );
        return;
    }
    let mut data = vec![];
    std::io::stdin().read_to_end(&mut data).unwrap();
    if std::env::args().nth(1).as_deref() == Some("--evidence-hash") {
        use rpc::params::{Arg, ArgType, cmtjson_decode};
        let Arg::Evidence(ev) =
            cmtjson_decode(std::str::from_utf8(&data).unwrap(), ArgType::Evidence).unwrap()
        else {
            panic!("missing evidence")
        };
        ev.validate_basic().unwrap();
        std::io::stdout().write_all(&ev.hash()).unwrap();
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--events") {
        return rpc_events::run(&data);
    }
    let mut rd = &data[..];
    let mut out = std::io::stdout().lock();
    if std::env::args().nth(1).as_deref() == Some("--broadcast") {
        let id = std::env::args().nth(2).unwrap().parse().unwrap();
        let height = std::env::args().nth(3).unwrap().parse().unwrap();
        let check = Response::decode_length_delimited(&mut rd).unwrap();
        if let Some(response::Value::Exception(e)) = &check.value {
            out.write_all(
                RpcResponse::internal(
                    Some(Id::Int(id)),
                    &format!("error on broadcastTxCommit: {}", e.error),
                )
                .encode()
                .as_bytes(),
            )
            .unwrap();
            return;
        }
        let Some(response::Value::CheckTx(check)) = check.value else {
            panic!("{check:?}")
        };
        let result = ctypes::proto::abci::ExecTxResult::decode_length_delimited(&mut rd).unwrap();
        let hash = ctypes::Tx(rd.to_vec()).hash();
        let body = J::obj([
            ("check_tx", encode::response_check_tx(&check)),
            ("tx_result", encode::exec_tx_result(&result)),
            ("hash", J::hex(&hash)),
            ("height", J::i64s(height)),
        ]);
        out.write_all(
            RpcResponse::ok(Some(Id::Int(id)), &body)
                .encode()
                .as_bytes(),
        )
        .unwrap();
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--genesis") {
        let doc = nodestore::GenesisDoc::from_json(&data, ctypes::Time::from_unix(1700000000, 0))
            .unwrap();
        let served = rpc::env::GenesisData::from_file(&data, &doc).unwrap();
        out.write_all(served.json.as_bytes()).unwrap();
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--requests") {
        while !rd.is_empty() {
            let n = prost::decode_length_delimiter(&mut rd).unwrap();
            let (body, rest) = rd.split_at(n);
            rd = rest;
            let text = match rpc::server::parse_requests(std::str::from_utf8(body).unwrap()) {
                Err(e) => RpcResponse::parse_error(&e).encode(),
                Ok(items) if items.len() > 10 => RpcResponse::invalid_request(
                    None,
                    "batch request exceeds maximum (10) allowed number of requests",
                )
                .encode(),
                Ok(items) => {
                    let results: Vec<_> = items
                        .into_iter()
                        .filter(|r| r.id.is_some())
                        .map(|r| {
                            {
                                if r.method == "health" {
                                    RpcResponse::ok(r.id, &J::obj([]))
                                } else {
                                    RpcResponse::method_not_found(r.id)
                                }
                            }
                            .encode()
                        })
                        .collect();
                    if results.len() > 1 {
                        format!("[{}]", results.join(","))
                    } else {
                        results.join("")
                    }
                }
            };
            let mut size = vec![];
            prost::encode_length_delimiter(text.len(), &mut size).unwrap();
            out.write_all(&size).unwrap();
            out.write_all(text.as_bytes()).unwrap();
        }
        return;
    }
    let mut id = 0;
    if std::env::args().nth(1).as_deref() == Some("--search") {
        use ctypes::proto::{abci, types};
        use std::sync::Arc;
        let db = Arc::new(kvdb::MemBackend::new());
        let tx = rpc::TxIndexer::new(db.clone());
        let block = rpc::BlockIndexer::new(db);
        let count = prost::decode_length_delimiter(&mut rd).unwrap();
        for height in 1..=count as i64 {
            let b = types::Block::decode_length_delimited(&mut rd).unwrap();
            let response = abci::ResponseFinalizeBlock::decode_length_delimited(&mut rd).unwrap();
            let txs = b
                .data
                .unwrap()
                .txs
                .into_iter()
                .zip(response.tx_results)
                .enumerate()
                .map(|(i, (tx, r))| abci::TxResult {
                    height,
                    index: i as u32,
                    tx,
                    result: Some(r),
                })
                .collect::<Vec<_>>();
            block.index(height, &response.events).unwrap();
            tx.add_batch(&txs).unwrap();
        }
        while !rd.is_empty() {
            let n = prost::decode_length_delimiter(&mut rd).unwrap();
            let expr = std::str::from_utf8(&rd[1..n]).unwrap();
            let query = rpc::query::Query::new(expr);
            let result = if rd[0] == 1 {
                query
                    .and_then(|q| tx.search_paged(&q, "asc", 0, 10000))
                    .map(|(rows, _)| {
                        rows.into_iter()
                            .map(|r| format!("{}:{}", r.height, r.index))
                            .collect::<Vec<_>>()
                    })
            } else {
                query.and_then(|q| block.search(&q)).map(|mut heights| {
                    heights.sort_unstable();
                    heights.iter().map(|h| h.to_string()).collect::<Vec<_>>()
                })
            };
            rd = &rd[n..];
            let text = match result {
                Ok(rows) => rows.join(","),
                Err(e) => format!("!{e}"),
            };
            let mut buf = vec![];
            prost::encode_length_delimiter(text.len(), &mut buf).unwrap();
            out.write_all(&buf).unwrap();
            out.write_all(text.as_bytes()).unwrap();
        }
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--state") {
        use ctypes::proto::{abci, types as pb};
        while !rd.is_empty() {
            let block =
                ctypes::Block::from_proto(&pb::Block::decode_length_delimited(&mut rd).unwrap())
                    .unwrap();
            let seen =
                ctypes::Commit::from_proto(&pb::Commit::decode_length_delimited(&mut rd).unwrap())
                    .unwrap();
            let set = ctypes::ValidatorSet::from_proto(
                &pb::ValidatorSet::decode_length_delimited(&mut rd).unwrap(),
            )
            .unwrap();
            let params = ctypes::params::ConsensusParams::from_proto(
                &pb::ConsensusParams::decode_length_delimited(&mut rd).unwrap(),
            )
            .unwrap();
            let result = abci::ResponseFinalizeBlock::decode_length_delimited(&mut rd).unwrap();
            let height = block.header.height;
            let n = set.validators.len() as i64;
            let results = [
                encode::block_results(height, &result),
                J::obj([
                    ("block_height", J::i64s(height)),
                    ("consensus_params", encode::consensus_params(&params)),
                ]),
                J::obj([
                    ("header", encode::header(&block.header)),
                    ("commit", encode::commit(&seen)),
                    ("data", encode::data(&block.data)),
                    ("validator_set", encode::validator_set(&set)),
                ]),
                J::obj([
                    ("block_height", J::i64s(height)),
                    (
                        "validators",
                        J::Arr(set.validators.iter().map(encode::validator).collect()),
                    ),
                    ("count", J::i64s(n)),
                    ("total", J::i64s(n)),
                ]),
            ];
            for value in results {
                let result = RpcResponse::ok(Some(Id::Int(-1)), &value).encode();
                let mut buf = vec![];
                prost::encode_length_delimiter(result.len(), &mut buf).unwrap();
                out.write_all(&buf).unwrap();
                out.write_all(result.as_bytes()).unwrap();
            }
        }
        return;
    }
    if matches!(
        std::env::args().nth(1).as_deref(),
        Some("--blocks" | "--evidence")
    ) {
        let evidence = std::env::args().nth(1).unwrap() == "--evidence";
        while !rd.is_empty() {
            let value = if evidence {
                let proto =
                    ctypes::proto::types::Evidence::decode_length_delimited(&mut rd).unwrap();
                encode::evidence(&ctypes::Evidence::from_proto(&proto).unwrap())
            } else {
                let proto = ctypes::proto::types::Block::decode_length_delimited(&mut rd).unwrap();
                encode::block(&ctypes::Block::from_proto(&proto).unwrap())
            };
            let result = value.encode();
            let mut bytes = vec![];
            prost::encode_length_delimiter(result.len(), &mut bytes).unwrap();
            out.write_all(&bytes).unwrap();
            out.write_all(result.as_bytes()).unwrap();
        }
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--roots") {
        while !rd.is_empty() {
            let n = prost::decode_length_delimiter(&mut rd).unwrap();
            let raw = &rd[..n];
            rd = &rd[n..];
            let mut tuples = vec![];
            for entry in raw.chunks_exact(40) {
                let mut tuple = vec![0; 24];
                tuple.extend_from_slice(entry);
                tuples.push(tuple);
            }
            let (root, proofs) = ctypes::merkle_proof::proofs_from_byte_slices(&tuples);
            let items = std::iter::once(J::obj([("data_commitment", J::hex(&root))])).chain(
                proofs.into_iter().map(|p| {
                    J::obj([(
                        "proof",
                        encode::merkle_proof(p.total, p.index, &p.leaf_hash, &p.aunts),
                    )])
                }),
            );
            for value in items {
                let result = RpcResponse::ok(Some(Id::Int(id)), &value).encode();
                let mut bytes = vec![];
                prost::encode_length_delimiter(result.len(), &mut bytes).unwrap();
                out.write_all(&bytes).unwrap();
                out.write_all(result.as_bytes()).unwrap();
                id += 1;
            }
        }
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--shares") {
        while !rd.is_empty() {
            let response::Value::Query(q) = Response::decode_length_delimited(&mut rd)
                .unwrap()
                .value
                .unwrap()
            else {
                panic!()
            };
            let response = if q.code != 0 {
                RpcResponse::internal(Some(Id::Int(id)), &q.log)
            } else {
                let proof = encode::share_proof(
                    &ctypes::proto::types::ShareProof::decode(q.value.as_slice()).unwrap(),
                );
                let value = if id % 2 == 0 {
                    proof
                } else {
                    J::obj([("share_proof", proof)])
                };
                RpcResponse::ok(Some(Id::Int(id)), &value)
            };
            let result = response.encode();
            let mut bytes = vec![];
            prost::encode_length_delimiter(result.len(), &mut bytes).unwrap();
            out.write_all(&bytes).unwrap();
            out.write_all(result.as_bytes()).unwrap();
            id += 1;
        }
        return;
    }
    while !rd.is_empty() {
        let n = prost::decode_length_delimiter(&mut rd).unwrap();
        let path = std::str::from_utf8(&rd[..n]).unwrap();
        rd = &rd[n..];
        let value = match Response::decode_length_delimited(&mut rd)
            .unwrap()
            .value
            .unwrap()
        {
            response::Value::CheckTx(r) => encode::response_check_tx(&r),
            response::Value::Info(r) => encode::response_info(&r),
            response::Value::Query(r) => encode::response_query_for_path(path, &r),
            _ => panic!(),
        };
        let result = if path == "check_tx" {
            RpcResponse::ok(Some(Id::Int(id)), &value)
        } else {
            RpcResponse::ok(Some(Id::Int(id)), &J::obj([("response", value)]))
        }
        .encode();
        let mut bytes = vec![];
        prost::encode_length_delimiter(result.len(), &mut bytes).unwrap();
        out.write_all(&bytes).unwrap();
        out.write_all(result.as_bytes()).unwrap();
        id += 1;
    }
}
