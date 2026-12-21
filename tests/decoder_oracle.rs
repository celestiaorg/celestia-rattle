// Full errors instead of the truncated logs in the Go fixture.
use std::io::{Read, Write};
fn main() {
    let mut input = vec![];
    std::io::stdin().read_to_end(&mut input).unwrap();
    let mut src = input.as_slice();
    let mut out = std::io::stdout().lock();
    while !src.is_empty() {
        let size = prost::decode_length_delimiter(&mut src).unwrap();
        let (tx, next) = src.split_at(size);
        src = next;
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
