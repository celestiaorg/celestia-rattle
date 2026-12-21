use celestia_core_proto::abci::{Request, request::Value};
use prost::Message;
use std::io::Read;

fn main() {
    let mut raw = Vec::new();
    std::io::stdin().read_to_end(&mut raw).unwrap();
    let mut input = raw.as_slice();
    while !input.is_empty() {
        let req = Request::decode_length_delimited(&mut input).unwrap();
        let Some(Value::CheckTx(r)) = req.value else {
            panic!("expected CheckTx")
        };
        let result = txdecode::unmarshal_blob_tx(&r.tx)
            .and_then(|v| v.ok())
            .and_then(|u| {
                let inner = txdecode::decode(&u.tx).ok()?;
                app::proposal::validate_blob_tx(&inner, &u).ok()?;
                let p = x_blob::pfb_from_msgs(inner.gogo_msgs()).ok()?;
                Some((
                    x_blob::gas_to_consume(&p, 8),
                    x_blob::estimate_gas(&p, 8, 10),
                ))
            });
        match result {
            Some((gas, estimate)) => println!("{gas} {estimate}"),
            None => println!("invalid"),
        }
    }
}
