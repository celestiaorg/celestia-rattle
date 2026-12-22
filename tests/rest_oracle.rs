use abci_server::Application;
use app::{AbciApp, query::GrpcQueryError};
use celestia_core_proto::abci::Request;
use prost::Message;
use std::io::{Read, Write};
include!("../target/rest_reference.rs");

#[derive(Message)]
struct Input {
    #[prost(string, tag = "1")]
    method: String,
    #[prost(string, tag = "2")]
    path: String,
    #[prost(string, optional, tag = "3")]
    height: Option<String>,
    #[prost(bytes, tag = "4")]
    body: Vec<u8>,
    #[prost(bytes, tag = "5")]
    abci: Vec<u8>,
}
#[derive(Message)]
struct Reply {
    #[prost(uint32, tag = "1")]
    status: u32,
    #[prost(bytes, tag = "2")]
    body: Vec<u8>,
    #[prost(string, tag = "3")]
    path: String,
    #[prost(bytes, tag = "4")]
    data: Vec<u8>,
    #[prost(bytes, tag = "5")]
    value: Vec<u8>,
}
fn main() {
    if let Some(port) = std::env::args().nth(1) {
        let port = port.parse::<u16>().unwrap();
        app::comet::set_rpc_address(Some(format!("http://127.0.0.1:{port}")));
    }
    let app = AbciApp::new(app::App::new());
    let mut data = vec![];
    std::io::stdin().read_to_end(&mut data).unwrap();
    let mut input = data.as_slice();
    while !input.is_empty() {
        let r = Input::decode_length_delimited(&mut input).unwrap();
        if !r.abci.is_empty() {
            app.handle(Request::decode(&*r.abci).unwrap().value.unwrap());
            continue;
        }
        let (path, query) = r.path.split_once('?').unwrap_or((&r.path, ""));
        let mut reply = Reply::default();
        if r.method == "GRPC" {
            match app.grpc_query(
                path,
                &r.body,
                r.height.as_deref().unwrap_or("0").parse().unwrap(),
            ) {
                Ok((value, _)) => reply.value = value,
                Err(e) => {
                    let (code, why) = grpc_error_status(path, e);
                    reply.status = code as u32;
                    reply.body = why.into_bytes();
                }
            }
            std::io::stdout()
                .write_all(&reply.encode_length_delimited_to_vec())
                .unwrap();
            continue;
        }
        let out = rest::handle(
            &rest::Request {
                method: &r.method,
                path,
                query,
                height: r.height.as_deref(),
                body: &r.body,
            },
            &mut |p, d, h| {
                reply.path = p.to_owned();
                reply.data = d.to_vec();
                let result = app.grpc_query(p, d, h).map_err(|e| rest_error_status(p, e));
                if let Ok((bytes, _)) = &result {
                    reply.value = bytes.clone()
                }
                result
            },
        );
        reply.status = out.status.into();
        reply.body = body_bytes(&out.body);
        std::io::stdout()
            .write_all(&reply.encode_length_delimited_to_vec())
            .unwrap();
    }
}
