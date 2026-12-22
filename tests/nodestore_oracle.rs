use ctypes::{
    Block, ValidatorSet,
    proto::{
        abci::{Request, RequestProcessProposal, request::Value},
        types,
    },
};
use nodestore::execution::{build_last_commit_info, finalize_request};
use prost::Message;
use std::io::{Read, Write};
#[derive(Message)]
struct Record {
    #[prost(message, required, tag = "1")]
    block: types::Block,
    #[prost(message, required, tag = "2")]
    vals: types::ValidatorSet,
}
fn main() {
    let mut input = vec![];
    std::io::stdin().read_to_end(&mut input).unwrap();
    let mut data = &input[..];
    let mut previous = None;
    let mut output = std::io::stdout().lock();
    while !data.is_empty() {
        let r = Record::decode_length_delimited(&mut data).unwrap();
        let mut block = Block::from_proto(&r.block).unwrap();
        let set = ValidatorSet::from_proto(&r.vals).unwrap();
        let info = build_last_commit_info(&block, previous.as_ref().unwrap_or(&set), 1).unwrap();
        let f = finalize_request(&mut block, info);
        let p = RequestProcessProposal {
            txs: r.block.data.unwrap().txs,
            proposed_last_commit: f.decided_last_commit.clone(),
            misbehavior: f.misbehavior.clone(),
            hash: f.hash.clone(),
            height: f.height,
            time: f.time.clone(),
            next_validators_hash: f.next_validators_hash.clone(),
            proposer_address: f.proposer_address.clone(),
            square_size: block.data.square_size,
            data_root_hash: block.data.hash(),
            header: f.header.clone(),
        };
        for value in [Value::ProcessProposal(p), Value::FinalizeBlock(f)] {
            output
                .write_all(&Request { value: Some(value) }.encode_length_delimited_to_vec())
                .unwrap();
        }
        previous = Some(set);
    }
}
