// Exchange real SecretConnection and MConnection frames with the Rattle node.
use p2p::{
    ChannelDescriptor, MConnConfig, MConnection, NetAddress, NodeInfo, NodeKey, ProtocolVersion,
    Transport, TransportConfig,
};
use std::io::Read;
use std::{io::Write, time::Duration};
#[tokio::main(flavor = "current_thread")]
async fn main() {
    let args = std::env::args().collect::<Vec<_>>();
    let key = NodeKey::generate();
    let info = NodeInfo {
        protocol_version: ProtocolVersion {
            p2p: 8,
            block: 11,
            app: 0,
        },
        id: key.id().to_string(),
        listen_addr: "127.0.0.1:26656".into(),
        network: args[1].clone(),
        moniker: "reference".into(),
        channels: vec![64],
        ..Default::default()
    };
    let id = key.id();
    let transport = Transport::new(key, info, TransportConfig::default());
    let serve = args[2] == "serve";
    let conn = if serve {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        println!("{id}@{}", listener.local_addr().unwrap());
        let (socket, _) = listener.accept().await.unwrap();
        transport.accept(socket).await.unwrap()
    } else {
        let remote = NetAddress::parse(&args[2]).unwrap();
        transport.dial(&remote).await.unwrap()
    };
    let (link, mut rx) = MConnection::start(
        conn.reader,
        conn.writer,
        &[ChannelDescriptor::new(64, 1)],
        MConnConfig::default(),
    )
    .unwrap();
    let mut data = vec![];
    std::io::stdin().read_to_end(&mut data).unwrap();
    let mut input = data.as_slice();
    if serve {
        let (reactor, output) = reactor(input);
        loop {
            for payload in output.try_iter() {
                assert!(link.send(64, payload).await);
            }
            let Some((ch, payload)) = tokio::time::timeout(Duration::from_secs(30), rx.recv())
                .await
                .unwrap()
            else {
                return;
            };
            assert_eq!(ch, 64);
            reactor.receive_bytes("rattle", &payload).unwrap();
        }
    }
    // Both reactors advertise status when adding a peer.
    let (ch, status) = tokio::time::timeout(Duration::from_secs(15), rx.recv())
        .await
        .unwrap()
        .unwrap();
    assert_eq!(ch, 64);
    assert_eq!(status.first(), Some(&42));
    assert!(link.send(64, blocksync::msgs::status_response(0, 0)).await);
    while !input.is_empty() {
        let req = take(&mut input);
        assert!(link.send(64, req.to_vec()).await);
        let (ch, payload) = tokio::time::timeout(Duration::from_secs(15), rx.recv())
            .await
            .unwrap()
            .unwrap();
        assert_eq!(ch, 64);
        if req == [34, 0] {
            assert_eq!(status, payload);
        }
        let mut reply = vec![];
        prost::encode_length_delimiter(payload.len(), &mut reply).unwrap();
        reply.extend(payload);
        std::io::stdout().write_all(&reply).unwrap();
    }
    link.stop();
}
use blocksync::reactor::{Network, Reactor};
use std::sync::{Arc, mpsc};
struct Queue(mpsc::Sender<Vec<u8>>);
impl Network for Queue {
    fn try_send(&self, _: &str, msg: Vec<u8>) -> bool {
        self.0.send(msg).is_ok()
    }
    fn broadcast(&self, msg: Vec<u8>) {
        self.0.send(msg).unwrap()
    }
    fn stop_peer_for_error(&self, _: &str, reason: &str) {
        panic!("{reason}")
    }
}
fn take<'a>(data: &mut &'a [u8]) -> &'a [u8] {
    let n = prost::decode_length_delimiter(&mut *data).unwrap();
    let (head, tail) = data.split_at(n);
    *data = tail;
    head
}
fn database(mut data: &[u8]) -> Arc<kvdb::MemBackend> {
    use kvdb::KvBackend;
    let db = Arc::new(kvdb::MemBackend::new());
    let mut batch = kvdb::WriteBatch::default();
    while !data.is_empty() {
        batch.put(take(&mut data), take(&mut data));
    }
    db.write(batch).unwrap();
    db
}
fn reactor(mut input: &[u8]) -> (Reactor, mpsc::Receiver<Vec<u8>>) {
    let blocks = nodestore::BlockStore::new(database(take(&mut input))).unwrap();
    let store = nodestore::StateStore::new(database(take(&mut input)));
    let state = store.load().unwrap().unwrap();
    let reactor = Reactor::new(&state, blocks, store, 0, Default::default()).unwrap();
    let (tx, rx) = mpsc::channel();
    reactor.set_network(Arc::new(Queue(tx)));
    reactor.add_peer_id("rattle");
    reactor.broadcast_status_request();
    (reactor, rx)
}
