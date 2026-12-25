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
    if args[1] == "book" {
        let path = std::path::Path::new(&args[2]);
        let book = p2p::pex::AddrBook::new(None, false);
        book.load_from_file(path).unwrap();
        for peer in book.known_addresses() {
            println!("{}", peer.addr);
        }
        return;
    }
    let cat = args.get(3);
    let pex = cat.is_some_and(|m| m == "pex");
    let snapshot = cat.is_some_and(|m| m == "snapshot");
    let pause_offer = cat.is_some_and(|m| m == "pause-offer");
    let delayed = pause_offer || cat.is_some_and(|m| m == "pause-prevote");
    let channels = if delayed {
        vec![32, 33, 34, 56, 64]
    } else if snapshot {
        vec![0x60, 0x61]
    } else if pex {
        vec![p2p::pex::PEX_CHANNEL]
    } else if cat.is_some() {
        vec![49, 50]
    } else {
        vec![64]
    };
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
        channels: channels.clone(),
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
        &channels
            .iter()
            .map(|ch| {
                if snapshot {
                    ChannelDescriptor {
                        recv_message_capacity: if *ch == 0x60 { 4_000_000 } else { 16_000_000 },
                        ..ChannelDescriptor::new(*ch, 1)
                    }
                } else {
                    ChannelDescriptor::new(*ch, 1)
                }
            })
            .collect::<Vec<_>>(),
        MConnConfig::default(),
    )
    .unwrap();
    if delayed {
        // Hold one connection open before requesting the proposal or voting.
        use celestia_core_proto::tendermint::{blocksync, consensus};
        use prost::Message as _;
        let step = |step| {
            let event = consensus::NewRoundStep {
                height: 1,
                step,
                last_commit_round: -1,
                ..Default::default()
            };
            consensus::Message {
                sum: Some(consensus::message::Sum::NewRoundStep(event)),
            }
            .encode_to_vec()
        };
        let request = blocksync::Message {
            sum: Some(blocksync::message::Sum::BlockRequest(
                blocksync::BlockRequest { height: 1 },
            )),
        };
        for (channel, data, response) in [
            (64, request.encode_to_vec(), 32),
            (56, vec![], 56),
            (32, step(1), 32),
            (32, step(3), 33),
        ] {
            if pause_offer && response == 33 {
                println!("waiting for proposal");
                std::io::stdout().flush().unwrap();
                while rx.recv().await.is_some() {}
                return;
            }
            assert!(link.send(channel, data).await);
            let (ch, reply) = tokio::time::timeout(Duration::from_secs(12), rx.recv())
                .await
                .unwrap()
                .unwrap();
            assert_eq!(ch, response);
            if ch == 32 {
                assert_eq!(reply, step(1));
            }
        }
        println!("proposal received");
        std::io::stdout().flush().unwrap();
        while rx.recv().await.is_some() {}
        return;
    }
    if cat.is_some_and(|m| m == "sticky") {
        println!("{id}");
    }
    let mut data = vec![];
    std::io::stdin().read_to_end(&mut data).unwrap();
    let mut input = data.as_slice();
    if snapshot {
        use celestia_core_proto::tendermint::statesync::{Message, message::Sum};
        use prost::Message as _;
        while !input.is_empty() {
            let raw = take(&mut input);
            let message = Message::decode(raw).unwrap();
            assert_eq!(message.encode_to_vec(), raw);
            let (channel, request) = match message.sum.unwrap() {
                Sum::SnapshotsRequest(_) => (0x60, true),
                Sum::SnapshotsResponse(_) => (0x60, false),
                Sum::ChunkRequest(_) => (0x61, true),
                Sum::ChunkResponse(_) => (0x61, false),
            };
            if request != serve {
                assert!(link.send(channel, raw.to_vec()).await);
            } else {
                let (ch, data) = tokio::time::timeout(Duration::from_secs(10), rx.recv())
                    .await
                    .unwrap()
                    .unwrap();
                assert_eq!(ch, channel);
                assert!(data == raw, "unexpected state sync packet");
            }
        }
        link.flush_stop();
        tokio::time::sleep(Duration::from_millis(300)).await;
        return;
    }
    if pex {
        use celestia_core_proto::tendermint::p2p as pb;
        use prost::Message as _;
        let request = pb::Message {
            sum: Some(pb::message::Sum::PexRequest(pb::PexRequest {})),
        }
        .encode_to_vec();
        let peers = std::str::from_utf8(input)
            .unwrap()
            .lines()
            .map(|s| NetAddress::parse(s).unwrap())
            .collect::<Vec<_>>();
        let response = p2p::pex::reactor::cap_addresses(&peers).encode_to_vec();
        if !serve {
            assert!(link.send(0, request.clone()).await);
        }
        let (ch, data) = tokio::time::timeout(Duration::from_secs(5), rx.recv())
            .await
            .unwrap()
            .unwrap();
        assert_eq!(ch, 0);
        if serve {
            assert_eq!(data, request);
            assert!(link.send(0, response).await);
            link.flush_stop();
            tokio::time::sleep(Duration::from_millis(250)).await;
        } else {
            assert_eq!(data, response);
            std::io::stdout().write_all(&data).unwrap();
        }
        return;
    }
    if let Some(mode) = cat {
        use celestia_core_proto::tendermint::mempool::{Message, Txs, WantTx, message::Sum};
        use prost::Message as _;
        let encode = |sum| Message { sum: Some(sum) }.encode_to_vec();
        let a = take(&mut input);
        let b = take(&mut input);
        let keys = [mempool::tx_key(a), mempool::tx_key(b)];
        if mode == "sticky" {
            let signer = take(&mut input);
            let score = mempool::cat::sticky::sticky_score64(signer, &id.to_string(), &[]);
            let mut count = 0;
            while count < 2 {
                let Ok(event) = tokio::time::timeout(Duration::from_secs(3), rx.recv()).await
                else {
                    break;
                };
                let (ch, msg) = event.unwrap();
                assert_eq!(ch, 49);
                let Some(Sum::SeenTx(s)) = Message::decode(&msg[..]).unwrap().sum else {
                    panic!("expected SeenTx")
                };
                assert_eq!(s.signer, signer);
                assert_eq!(s.tx_key, keys[count]);
                count += 1;
            }
            println!("{score} {count}");
            // Keep membership stable until the last peer has polled.
            tokio::time::sleep(Duration::from_millis(700)).await;
        } else if mode == "hold" || mode == "backup" {
            let seen = take(&mut input);
            assert!(link.send(49, seen.to_vec()).await);
            if mode == "backup" {
                assert!(
                    tokio::time::timeout(Duration::from_millis(600), rx.recv())
                        .await
                        .is_err()
                );
                println!("queued");
            }
            let (ch, msg) = rx.recv().await.unwrap();
            assert_eq!(ch, 50);
            assert_eq!(
                msg,
                encode(Sum::WantTx(WantTx {
                    tx_key: keys[0].to_vec()
                }))
            );
            if mode == "hold" {
                println!("requested");
                tokio::time::sleep(Duration::from_secs(100)).await;
            } else {
                assert!(
                    link.send(
                        49,
                        encode(Sum::Txs(Txs {
                            txs: vec![a.to_vec()]
                        }))
                    )
                    .await
                );
                assert!(
                    tokio::time::timeout(Duration::from_millis(450), rx.recv())
                        .await
                        .is_err()
                );
                link.flush_stop();
            }
        } else if mode == "pull" {
            let mut seen = vec![];
            while seen.len() < 2 {
                let (ch, msg) = rx.recv().await.unwrap();
                assert_eq!(ch, 49);
                let Some(Sum::SeenTx(s)) = Message::decode(&msg[..]).unwrap().sum else {
                    panic!("expected SeenTx")
                };
                assert_eq!(s.tx_key, keys[seen.len()]);
                assert_eq!(s.sequence, seen.len() as u64);
                assert!(!s.signer.is_empty() && s.signer.len() <= 64);
                seen.push(s);
            }
            for (s, expected) in seen.into_iter().zip([a, b]) {
                assert!(
                    link.send(
                        50,
                        encode(Sum::WantTx(WantTx {
                            tx_key: s.tx_key.clone()
                        }))
                    )
                    .await
                );
                let (ch, msg) = rx.recv().await.unwrap();
                assert_eq!(ch, 49);
                let Some(Sum::Txs(reply)) = Message::decode(&msg[..]).unwrap().sum else {
                    panic!("expected Txs")
                };
                assert_eq!(reply.txs, vec![expected]);
                std::io::stdout()
                    .write_all(&encode(Sum::SeenTx(s)))
                    .unwrap();
                // The wrapper is length-delimited by its inner field.
            }
        } else {
            let first = take(&mut input);
            let second = take(&mut input);
            let txs = |tx: &[u8]| {
                encode(Sum::Txs(Txs {
                    txs: vec![tx.to_vec()],
                }))
            };
            // An unsolicited transaction cannot consume sequence zero.
            assert!(link.send(49, txs(a)).await);
            assert!(link.send(49, second.to_vec()).await);
            assert!(
                tokio::time::timeout(Duration::from_millis(400), rx.recv())
                    .await
                    .is_err()
            );
            assert!(link.send(49, first.to_vec()).await);
            for (k, tx) in keys.into_iter().zip([a, b]) {
                let (ch, msg) = rx.recv().await.unwrap();
                assert_eq!(ch, 50);
                assert_eq!(msg, encode(Sum::WantTx(WantTx { tx_key: k.to_vec() })));
                assert!(link.send(49, txs(tx)).await);
            }
            link.flush_stop();
            tokio::time::sleep(Duration::from_millis(350)).await;
        }
        return;
    }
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
