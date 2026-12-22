// Compare the Rattle height vote tracker with consensus::HeightVoteSet.
use consensus::height_vote_set::HeightVoteSet;
use ctypes::{BlockId, ValidatorSet, Vote, proto::types};
use prost::Message;
use std::io::Write;
#[derive(Message)]
struct Input {
    #[prost(string, tag = "1")]
    chain: String,
    #[prost(int64, tag = "2")]
    height: i64,
    #[prost(message, required, tag = "5")]
    set: types::ValidatorSet,
    #[prost(int64, tag = "7")]
    enable: i64,
    #[prost(message, repeated, tag = "8")]
    operations: Vec<Op>,
    #[prost(message, optional, tag = "9")]
    proposal: Option<types::Proposal>,
}
#[derive(Message)]
struct Op {
    #[prost(uint32, tag = "1")]
    action: u32,
    #[prost(int32, tag = "2")]
    round: i32,
    #[prost(int32, tag = "3")]
    kind: i32,
    #[prost(string, tag = "4")]
    peer: String,
    #[prost(message, optional, tag = "5")]
    vote: Option<types::Vote>,
    #[prost(message, optional, tag = "6")]
    id: Option<types::BlockId>,
}
#[derive(Message)]
struct Step {
    #[prost(int32, tag = "1")]
    round: i32,
    #[prost(uint32, tag = "2")]
    status: u32,
    #[prost(uint32, tag = "3")]
    pol: u32,
    #[prost(message, optional, tag = "4")]
    id: Option<types::BlockId>,
    #[prost(bool, tag = "5")]
    tracked: bool,
    #[prost(int64, tag = "6")]
    sum: i64,
    #[prost(bool, tag = "7")]
    any: bool,
    #[prost(bool, tag = "8")]
    all: bool,
    #[prost(message, optional, tag = "9")]
    majority: Option<types::BlockId>,
    #[prost(bytes = "vec", tag = "10")]
    votes: Vec<u8>,
    #[prost(bytes = "vec", tag = "11")]
    block_votes: Vec<u8>,
}
#[derive(Message)]
struct Report {
    #[prost(message, repeated, tag = "1")]
    steps: Vec<Step>,
}
pub fn run(mut data: &[u8]) {
    let mut out = std::io::stdout().lock();
    while !data.is_empty() {
        let q = Input::decode_length_delimited(&mut data).unwrap();
        let mut height = HeightVoteSet::new(
            &q.chain,
            q.height,
            ValidatorSet::from_proto(&q.set).unwrap(),
            q.enable > 0 && q.height >= q.enable,
        );
        let mut steps = vec![];
        for op in q.operations {
            let mut r = op.round;
            let mut kind = op.kind;
            let status = match op.action {
                1 => {
                    height.set_round(r);
                    0
                }
                2 => {
                    let vote = Vote::from_proto(&op.vote.unwrap()).unwrap();
                    r = vote.round;
                    kind = vote.vote_type;
                    match height.add_vote(&vote, &op.peer) {
                        Ok(added) => added as u32,
                        Err((added, _)) => 2 + added as u32,
                    }
                }
                3 => {
                    let bid = BlockId::from_proto(op.id.as_ref().unwrap()).unwrap();
                    if height.set_peer_maj23(r, kind, &op.peer, bid).is_ok() {
                        0
                    } else {
                        2
                    }
                }
                4 => 0,
                _ => panic!(),
            };
            let (pol, id) = height.pol_info();
            let mut step = Step {
                round: height.round(),
                status,
                pol: (pol + 1) as u32,
                id: (pol >= 0).then(|| id.to_proto()),
                ..Default::default()
            };
            if let Some(set) = match kind {
                1 => height.prevotes(r),
                2 => height.precommits(r),
                _ => None,
            } {
                step.tracked = true;
                step.votes = set.bit_array().to_proto().encode_to_vec();
                if let Some(id) = op.id {
                    if let Some(bits) =
                        set.bit_array_by_block_id(&BlockId::from_proto(&id).unwrap())
                    {
                        step.block_votes = bits.to_proto().encode_to_vec();
                    }
                }
                step.sum = set.sum();
                step.any = set.has_two_thirds_any();
                step.all = set.has_all();
                step.majority = set.two_thirds_majority().map(|b| b.to_proto());
            }
            steps.push(step);
        }
        if let Some(raw) = &q.proposal {
            let proposal = ctypes::Proposal::from_proto(raw).unwrap();
            let mut set = ValidatorSet::from_proto(&q.set).unwrap();
            if proposal.round > 0 {
                set.increment_proposer_priority(proposal.round).unwrap();
            }
            assert_eq!(proposal.height, q.height);
            assert_eq!(proposal.round, height.round());
            assert_eq!(
                height.pol_info(),
                (proposal.pol_round, proposal.block_id.clone())
            );
            let doc = proposal.sign_bytes(&q.chain).unwrap();
            assert!(
                set.proposer()
                    .unwrap()
                    .pub_key
                    .verify_signature(&doc, &proposal.signature)
            );
        }
        if std::env::args().nth(1).as_deref() == Some("--vote-strings") {
            for r in 0..=height.round() {
                for set in [height.prevotes(r), height.precommits(r)] {
                    let set = set.unwrap();
                    writeln!(out, "{}", set.bit_array_string()).unwrap();
                    for vote in set.vote_strings() {
                        writeln!(out, "{vote}").unwrap();
                    }
                }
            }
            continue;
        }
        out.write_all(&Report { steps }.encode_length_delimited_to_vec())
            .unwrap();
    }
}
