use ctypes::{
    Block, ValidatorSet,
    proto::{
        abci::{Request, RequestPrepareProposal, RequestProcessProposal, request::Value},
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
    #[prost(bytes = "vec", repeated, tag = "4")]
    candidates: Vec<Vec<u8>>,
    #[prost(int64, tag = "5")]
    max: i64,
    #[prost(message, optional, tag = "6")]
    extended: Option<types::ExtendedCommit>,
    #[prost(int64, tag = "7")]
    activate: i64,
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
        let values = if r.max > 0 {
            let ec = if let Some(x) = r.extended {
                ctypes::ExtendedCommit::from_proto(&x).unwrap()
            } else {
                block
                    .last_commit
                    .as_ref()
                    .unwrap()
                    .wrapped_extended_commit()
            };
            let local = nodestore::execution::build_extended_commit_info(
                &ec,
                previous.as_ref().unwrap_or(&set),
                1,
                &ctypes::params::AbciParams {
                    vote_extensions_enable_height: r.activate,
                },
            )
            .unwrap();
            let budget = ctypes::block::max_data_bytes(
                r.max,
                block.evidence.byte_size(),
                set.validators.len(),
            )
            .unwrap();
            vec![Value::PrepareProposal(RequestPrepareProposal {
                max_tx_bytes: budget,
                txs: r.candidates,
                local_last_commit: Some(local),
                misbehavior: p.misbehavior,
                height: p.height,
                time: p.time,
                next_validators_hash: p.next_validators_hash,
                proposer_address: p.proposer_address,
            })]
        } else {
            vec![Value::ProcessProposal(p), Value::FinalizeBlock(f)]
        };
        for value in values {
            output
                .write_all(&Request { value: Some(value) }.encode_length_delimited_to_vec())
                .unwrap();
        }
        previous = Some(set);
    }
}
