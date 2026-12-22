// Import a format-3 item stream into a new reference multistore, return the
// commitment and re-export the reconstructed IAVL nodes in SDK order.
use multistore::{Store, StoreKind};
use std::io::{Read, Write};
fn main() {
    let mut args = std::env::args().skip(1);
    let height = args.next().unwrap().parse::<u64>().unwrap();
    let mut store = Store::new();
    for name in args {
        store.mount_store(name, StoreKind::Iavl).unwrap();
    }
    let mut input = Vec::new();
    std::io::stdin().read_to_end(&mut input).unwrap();
    let id = snapshots::read_items(&mut store, height, &mut input.as_slice()).unwrap();
    let mut out = std::io::stdout().lock();
    out.write_all(&id.hash).unwrap();
    snapshots::write_items(&store, height, &mut out).unwrap();
}
