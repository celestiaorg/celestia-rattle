// Only for the throwaway validator directory created by tests/privval.py.
use celestia_core_proto::tendermint::privval::{self as pb, message::Sum};
use privval::{FilePv, FilePvKey, PrivValidator};
use prost::Message;
use std::io::{Read, Write};

fn main() {
    let key = std::fs::read(std::env::args().nth(1).unwrap()).unwrap();
    let mut pv = FilePv::new(
        FilePvKey::from_priv_key(key.try_into().unwrap()).unwrap(),
        None,
        None,
    );
    let mut data = vec![];
    std::io::stdin().read_to_end(&mut data).unwrap();
    let mut input = data.as_slice();
    let err = |e: privval::Error| pb::RemoteSignerError {
        code: 0,
        description: e.to_string(),
    };
    while !input.is_empty() {
        let sum = match pb::Message::decode_length_delimited(&mut input)
            .unwrap()
            .sum
            .unwrap()
        {
            Sum::SignVoteRequest(r) => {
                let mut vote = r.vote.unwrap();
                let error = pv.sign_vote(&r.chain_id, &mut vote).err().map(err);
                Sum::SignedVoteResponse(pb::SignedVoteResponse {
                    vote: error.is_none().then_some(vote),
                    error,
                })
            }
            Sum::SignProposalRequest(r) => {
                let mut proposal = r.proposal.unwrap();
                let error = pv.sign_proposal(&r.chain_id, &mut proposal).err().map(err);
                Sum::SignedProposalResponse(pb::SignedProposalResponse {
                    proposal: error.is_none().then_some(proposal),
                    error,
                })
            }
            _ => panic!("unexpected request"),
        };
        std::io::stdout()
            .write_all(&pb::Message { sum: Some(sum) }.encode_length_delimited_to_vec())
            .unwrap();
    }
}
