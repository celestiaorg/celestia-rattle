// Full errors instead of the truncated logs in the Go fixture.
use std::io::{Read, Write};
fn main() {
    let mode = std::env::args().nth(1);
    let mut input = vec![];
    std::io::stdin().read_to_end(&mut input).unwrap();
    let mut src = input.as_slice();
    let mut out = std::io::stdout().lock();
    while !src.is_empty() {
        let size = prost::decode_length_delimiter(&mut src).unwrap();
        let (tx, next) = src.split_at(size);
        src = next;
        if let Some(v) = &mode {
            use prost::Message;
            let answer = match txdecode::unmarshal_cosmos_tx_json(tx, v == "9") {
                Ok(messages) => {
                    let mut answer = vec![0];
                    for m in messages {
                        answer.push(10);
                        let a = m.unwrap_or_else(|| celestia_proto::Any {
                            type_url: "/".into(),
                            value: vec![],
                        });
                        a.encode_length_delimited(&mut answer).unwrap();
                    }
                    answer
                }
                Err(txdecode::GoFail::Err(_)) => vec![1],
                Err(txdecode::GoFail::Panic(_)) => vec![2],
            };
            let mut size = vec![];
            prost::encode_length_delimiter(answer.len(), &mut size).unwrap();
            out.write_all(&size).unwrap();
            out.write_all(&answer).unwrap();
            continue;
        }
        let log = txdecode::decode(tx)
            .err()
            .map(|e| e.log)
            .unwrap_or_default();
        let mut buf = Vec::new();
        prost::encode_length_delimiter(log.len(), &mut buf).unwrap();
        out.write_all(&buf).unwrap();
        out.write_all(log.as_bytes()).unwrap();
    }
}
