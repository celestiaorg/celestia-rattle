// Frame pairs of type URL and body, returning the SDK router's message text.
use std::io::{Read, Write};
fn take<'a>(src: &mut &'a [u8]) -> &'a [u8] {
    let size = prost::decode_length_delimiter(&mut *src).unwrap();
    let (data, tail) = src.split_at(size);
    *src = tail;
    data
}
fn main() {
    let version = std::env::args().nth(1).unwrap().parse().unwrap();
    let mut input = vec![];
    std::io::stdin().read_to_end(&mut input).unwrap();
    let mut src = input.as_slice();
    let mut out = vec![];
    while !src.is_empty() {
        let url = std::str::from_utf8(take(&mut src)).unwrap();
        let value = take(&mut src);
        let text =
            x_ante::gogotext::compact_text(url, value, version).unwrap_or_else(|| url.to_owned());
        prost::encode_length_delimiter(text.len(), &mut out).unwrap();
        out.extend_from_slice(text.as_bytes());
    }
    std::io::stdout().write_all(&out).unwrap();
}
