// Independent reference executable linked against celestia-rs's Leopard crate.
use std::io::{Read, Write};

fn main() {
    let mut bytes = Vec::new();
    std::io::stdin().read_to_end(&mut bytes).unwrap();
    let n = (bytes.len() / 512).isqrt();
    assert_eq!(n * n * 512, bytes.len());
    let mut cells = vec![[0u8; 512]; 4 * n * n];
    for i in 0..n {
        let row = &mut cells[i * 2 * n..(i + 1) * 2 * n];
        for j in 0..n {
            let start = (i * n + j) * 512;
            row[j].copy_from_slice(&bytes[start..start + 512]);
        }
        leopard::encode(row, n).unwrap();
    }
    for j in 0..2 * n {
        let mut col: Vec<_> = cells.chunks_mut(2 * n).map(|r| &mut r[j]).collect();
        leopard::encode(&mut col, n).unwrap();
    }
    std::io::stdout().write_all(cells.as_flattened()).unwrap();
}
