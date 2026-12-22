// Apply celestia-rs RPC encoding to live Rust ABCI results.
use ctypes::proto::abci::{Response, response};
use prost::Message;
use rpc::{
    encode,
    json::J,
    server::{Id, RpcResponse},
};
use std::io::{Read, Write};
fn main() {
    let mut data = vec![];
    std::io::stdin().read_to_end(&mut data).unwrap();
    let mut rd = &data[..];
    let mut out = std::io::stdout().lock();
    let mut id = 0;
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
