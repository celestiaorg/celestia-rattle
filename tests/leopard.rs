// Independent reference executable linked against celestia-rs's Leopard crate.
use std::io::{Read, Write};

fn main() {
    let mut bytes = Vec::new();
    std::io::stdin().read_to_end(&mut bytes).unwrap();
    if let Some(arg) = std::env::args().nth(1) {
        let width: usize = arg.parse().unwrap();
        let mut raw = bytes.as_slice();
        let mut cells = Vec::new();
        while !raw.is_empty() {
            if raw[0] == 0 {
                cells.push(Vec::new());
                raw = &raw[1..];
            } else {
                assert_eq!(&raw[..2], &[128, 4]);
                cells.push(raw[2..514].to_vec());
                raw = &raw[514..];
            }
        }
        assert_eq!(cells.len(), width * width);
        loop {
            let before = cells.iter().filter(|v| v.is_empty()).count();
            if before == 0 {
                break;
            }
            for row in cells.chunks_mut(width) {
                if row.iter().filter(|v| !v.is_empty()).count() >= width / 2 {
                    leopard::reconstruct(row, width / 2).unwrap();
                }
            }
            for j in 0..width {
                let mut col: Vec<_> = cells.chunks_mut(width).map(|r| &mut r[j]).collect();
                if col.iter().filter(|v| !v.is_empty()).count() >= width / 2 {
                    leopard::reconstruct(&mut col, width / 2).unwrap();
                }
            }
            assert!(cells.iter().filter(|v| v.is_empty()).count() < before);
        }
        std::io::stdout().write_all(&cells.concat()).unwrap();
        return;
    }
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
