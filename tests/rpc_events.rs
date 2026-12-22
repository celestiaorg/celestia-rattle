// Real event publication, subscription matching and WebSocket result encoding.
use ctypes::{
    Block, Commit, ValidatorSet,
    proto::{abci, types},
};
use nodestore::BlockEventSink;
use prost::Message;
use rpc::{
    events::{BlockEventPublisher, EventBus},
    query::Query,
    server::{Id, event_frame},
};
use std::{io::Write, sync::Arc};

#[derive(Message)]
struct Record {
    #[prost(message, required, tag = "1")]
    block: types::Block,
    #[prost(message, required, tag = "2")]
    validators: types::ValidatorSet,
    #[prost(message, required, tag = "3")]
    commit: types::Commit,
    #[prost(message, required, tag = "8")]
    response: abci::ResponseFinalizeBlock,
}

pub fn run(mut input: &[u8]) {
    let bus = Arc::new(EventBus::new());
    let query = std::env::args().nth(2).unwrap();
    let mut sub = bus
        .subscribe("test", Query::new(&query).unwrap(), 1024)
        .unwrap();
    let publisher = BlockEventPublisher {
        bus,
        tx_indexer: None,
        block_indexer: None,
    };
    while !input.is_empty() {
        let r = Record::decode_length_delimited(&mut input).unwrap();
        let commit = Commit::from_proto(&r.commit).unwrap();
        publisher.fire_events(&nodestore::FiredBlock {
            block: &Block::from_proto(&r.block).unwrap(),
            block_id: &commit.block_id,
            response: &r.response,
            validator_updates: &[],
            validators: &ValidatorSet::from_proto(&r.validators).unwrap(),
            seen_commit: Some(commit.clone()),
        });
        let mut output = Vec::new();
        while let Ok(msg) = sub.out.try_recv() {
            let json = event_frame(&Some(Id::Int(42)), &query, &msg);
            prost::encode_length_delimiter(json.len(), &mut output).unwrap();
            output.extend_from_slice(json.as_bytes());
        }
        let mut head = vec![];
        prost::encode_length_delimiter(output.len(), &mut head).unwrap();
        let mut out = std::io::stdout().lock();
        out.write_all(&head).unwrap();
        out.write_all(&output).unwrap();
    }
}
