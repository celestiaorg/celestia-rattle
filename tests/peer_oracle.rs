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
    let transport = Transport::new(key, info, TransportConfig::default());
    let remote = NetAddress::parse(&args[2]).unwrap();
    let conn = transport.dial(&remote).await.unwrap();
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
    while !input.is_empty() {
        let n = prost::decode_length_delimiter(&mut input).unwrap();
        let (req, rest) = input.split_at(n);
        input = rest;
        let req = req.to_vec();
        assert!(link.send(64, req).await);
        let (ch, payload) = tokio::time::timeout(Duration::from_secs(15), rx.recv())
            .await
            .unwrap()
            .unwrap();
        assert_eq!(ch, 64);
        let mut reply = vec![];
        prost::encode_length_delimiter(payload.len(), &mut reply).unwrap();
        reply.extend(payload);
        std::io::stdout().write_all(&reply).unwrap();
    }
    link.stop();
}
