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
    while !rd.is_empty() {
        let n = prost::decode_length_delimiter(&mut rd).unwrap();
        let path = std::str::from_utf8(&rd[..n]).unwrap();
        rd = &rd[n..];
        let value = match Response::decode_length_delimited(&mut rd)
            .unwrap()
            .value
            .unwrap()
        {
            response::Value::Info(r) => encode::response_info(&r),
            response::Value::Query(r) => encode::response_query_for_path(path, &r),
            _ => panic!(),
        };
        let result = RpcResponse::ok(Some(Id::Int(id)), &J::obj([("response", value)])).encode();
        let mut bytes = vec![];
        prost::encode_length_delimiter(result.len(), &mut bytes).unwrap();
        out.write_all(&bytes).unwrap();
        out.write_all(result.as_bytes()).unwrap();
        id += 1;
    }
}
