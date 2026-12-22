use consensus::{
    RoundStep,
    peer_state::{NewRoundStep, PeerState, VoteSetReader},
};
use ctypes::{PartSetHeader, Proposal, Time, Vote, proto::libs::bits::BitArray};
use prost::Message;
use std::io::Write;
#[derive(Message)]
struct Input {
    #[prost(message, repeated, tag = "1")]
    ops: Vec<Op>,
}
#[derive(Message)]
struct Op {
    #[prost(int32, tag = "1")]
    op: i32,
    #[prost(int64, tag = "2")]
    h: i64,
    #[prost(int32, tag = "3")]
    r: i32,
    #[prost(int32, tag = "4")]
    t: i32,
    #[prost(uint32, tag = "5")]
    n: u32,
    #[prost(int32, tag = "6")]
    index: i32,
    #[prost(int32, tag = "7")]
    other: i32,
    #[prost(bool, tag = "8")]
    commit: bool,
    #[prost(message, required, tag = "9")]
    votes: BitArray,
    #[prost(message, optional, tag = "10")]
    ours: Option<BitArray>,
    #[prost(bytes, tag = "11")]
    hash: Vec<u8>,
    #[prost(int64, tag = "12")]
    elapsed: i64,
    #[prost(int64, tag = "13")]
    now: i64,
}
#[derive(Message)]
struct Output {
    #[prost(message, repeated, tag = "1")]
    steps: Vec<Step>,
}
#[derive(Message)]
struct Step {
    #[prost(int64, tag = "1")]
    h: i64,
    #[prost(int32, tag = "2")]
    r: i32,
    #[prost(int32, tag = "3")]
    step: i32,
    #[prost(int64, tag = "4")]
    start: i64,
    #[prost(bool, tag = "5")]
    proposal: bool,
    #[prost(uint32, tag = "6")]
    total: u32,
    #[prost(int32, tag = "7")]
    pol: i32,
    #[prost(int32, tag = "8")]
    last: i32,
    #[prost(int32, tag = "9")]
    catch: i32,
    #[prost(uint32, tag = "10")]
    votes: u32,
    #[prost(uint32, tag = "11")]
    parts: u32,
    #[prost(bytes, tag = "12")]
    hash: Vec<u8>,
    #[prost(bytes, repeated, tag = "13")]
    bits: Vec<Vec<u8>>,
    #[prost(uint32, tag = "14")]
    status: u32,
    #[prost(bytes, tag = "15")]
    forward: Vec<u8>,
}
impl VoteSetReader for Op {
    fn height(&self) -> i64 {
        self.h
    }
    fn round(&self) -> i32 {
        self.r
    }
    fn vote_type(&self) -> i32 {
        self.t
    }
    fn size(&self) -> usize {
        self.n as usize
    }
    fn is_commit(&self) -> bool {
        self.commit
    }
    fn bit_array(&self) -> ctypes::BitArray {
        ctypes::BitArray::from_proto(&self.votes)
    }
    fn get_by_index(&self, index: i32) -> Option<Vote> {
        Some(Vote {
            validator_index: index,
            ..Default::default()
        })
    }
}
pub fn run(mut data: &[u8]) {
    let mut out = std::io::stdout().lock();
    while !data.is_empty() {
        let q = Input::decode_length_delimited(&mut data).unwrap();
        let p = PeerState::new();
        let mut steps = vec![];
        for o in q.ops {
            let (h, r, t) = (o.h, o.r, o.t);
            let header = PartSetHeader {
                total: o.n,
                hash: o.hash.clone(),
            };
            let mut missing = ctypes::BitArray::default();
            match o.op {
                1 => p.apply_new_round_step(
                    &NewRoundStep {
                        height: h,
                        round: r,
                        step: RoundStep::from_u32(t as u32).unwrap(),
                        seconds_since_start_time: o.elapsed,
                        last_commit_round: o.other,
                    },
                    Time {
                        seconds: o.now,
                        nanos: 0,
                    },
                ),
                2 => p.ensure_vote_bit_arrays(h, o.size()),
                3 => {
                    let mut prop = Proposal {
                        height: h,
                        round: r,
                        pol_round: o.other,
                        ..Default::default()
                    };
                    prop.block_id.part_set_header = header;
                    p.set_has_proposal(&prop)
                }
                4 => p.init_proposal_block_parts(&header),
                5 => p.set_has_proposal_block_part(h, r, o.index as usize),
                6 => p.apply_new_valid_block(h, r, &header, &o.bit_array(), o.commit),
                7 => p.apply_proposal_pol(h, r, &o.bit_array()),
                8 => p.apply_has_vote(h, r, t, o.index),
                9 => p.set_has_vote(&Vote {
                    height: h,
                    round: r,
                    vote_type: t,
                    validator_index: o.index,
                    ..Default::default()
                }),
                10 => p.apply_vote_set_bits(
                    h,
                    r,
                    t,
                    &o.bit_array(),
                    o.ours.as_ref().map(ctypes::BitArray::from_proto).as_ref(),
                ),
                11 => {
                    let pick = p.pick_vote_to_send(&o);
                    if o.n > 0 {
                        if let Some(peer) = p.round_state().vote_bit_array_mut(h, r, t) {
                            missing = o.bit_array().sub(peer);
                        }
                    }
                    if let Some(v) = pick {
                        assert!(missing.get(v.validator_index as usize));
                    } else {
                        assert!(missing.is_empty());
                    }
                }
                12 => {
                    p.record_vote();
                }
                13 => {
                    p.record_block_part();
                }
                _ => panic!(),
            }
            steps.push(snapshot(&p, missing));
        }
        out.write_all(&Output { steps }.encode_length_delimited_to_vec())
            .unwrap();
    }
}

fn snapshot(p: &PeerState, missing: ctypes::BitArray) -> Step {
    let (s, stats) = p.round_state_and_stats();
    Step {
        status: 0,
        forward: vec![],
        h: s.height,
        r: s.round,
        step: s.step as i32,
        start: s.start_time.seconds,
        proposal: s.proposal,
        total: s.proposal_block_part_set_header.total,
        pol: s.proposal_pol_round,
        last: s.last_commit_round,
        catch: s.catchup_commit_round,
        votes: stats.votes as u32,
        parts: stats.block_parts as u32,
        hash: s.proposal_block_part_set_header.hash,
        bits: [
            s.proposal_block_parts,
            s.proposal_pol,
            s.prevotes,
            s.precommits,
            s.last_commit,
            s.catchup_commit,
            missing,
        ]
        .iter()
        .map(|b| b.to_proto().encode_to_vec())
        .collect(),
    }
}
#[derive(Message)]
struct Trace {
    #[prost(message, repeated, tag = "1")]
    events: Vec<Envelope>,
}
#[derive(Message)]
struct Envelope {
    #[prost(uint32, tag = "1")]
    channel: u32,
    #[prost(bytes, tag = "2")]
    raw: Vec<u8>,
    #[prost(int64, tag = "3")]
    initial: i64,
    #[prost(int64, tag = "4")]
    local: i64,
    #[prost(uint32, tag = "5")]
    n: u32,
    #[prost(uint32, tag = "6")]
    last: u32,
    #[prost(bool, tag = "7")]
    sync: bool,
    #[prost(int64, tag = "8")]
    now: i64,
    #[prost(message, optional, tag = "9")]
    ours: Option<BitArray>,
}
// The reactor's receive_inner is private. Mirror its dispatch, calling the
// public decoder, validator and peer methods for their actual decisions.
fn apply(p: &PeerState, e: &Envelope) -> Result<u32, String> {
    use consensus::{ConsensusMessage as M, reactor::*};
    let m = M::decode(&e.raw)?;
    m.validate_basic()?;
    let ch = e.channel as u8;
    if ch != STATE_CHANNEL && e.sync {
        return Ok(0);
    }
    match (ch, m) {
        (
            STATE_CHANNEL,
            M::NewRoundStep {
                height,
                round,
                step,
                seconds_since_start_time,
                last_commit_round,
            },
        ) => {
            validate_height(height, last_commit_round, e.initial)?;
            p.apply_new_round_step(
                &NewRoundStep {
                    height,
                    round,
                    step,
                    seconds_since_start_time,
                    last_commit_round,
                },
                Time::from_unix(e.now, 0),
            )
        }
        (
            STATE_CHANNEL,
            M::NewValidBlock {
                height,
                round,
                block_part_set_header,
                block_parts,
                is_commit,
            },
        ) => p.apply_new_valid_block(
            height,
            round,
            &block_part_set_header,
            &block_parts,
            is_commit,
        ),
        (
            STATE_CHANNEL,
            M::HasVote {
                height,
                round,
                vote_type,
                index,
            },
        ) => p.apply_has_vote(height, round, vote_type, index),
        (STATE_CHANNEL, M::VoteSetMaj23 { height, .. }) if height == e.local => return Ok(3),
        (DATA_CHANNEL, M::Proposal(v)) => {
            p.set_has_proposal(&v);
            return Ok(2);
        }
        (
            DATA_CHANNEL,
            M::ProposalPol {
                height,
                proposal_pol_round,
                proposal_pol,
            },
        ) => p.apply_proposal_pol(height, proposal_pol_round, &proposal_pol),
        (
            DATA_CHANNEL,
            M::BlockPart {
                height,
                round,
                part,
            },
        ) => {
            p.set_has_proposal_block_part(height, round, part.index as usize);
            return Ok(2);
        }
        (VOTE_CHANNEL, M::Vote(v)) => {
            p.ensure_vote_bit_arrays(e.local, e.n as usize);
            p.ensure_vote_bit_arrays(e.local - 1, e.last as usize);
            p.set_has_vote(&v);
            return Ok(2);
        }
        (
            VOTE_SET_BITS_CHANNEL,
            M::VoteSetBits {
                height,
                round,
                vote_type,
                votes,
                ..
            },
        ) => {
            let ours = e
                .ours
                .as_ref()
                .filter(|_| height == e.local)
                .map(ctypes::BitArray::from_proto);
            p.apply_vote_set_bits(height, round, vote_type, &votes, ours.as_ref());
        }
        _ => return Ok(0),
    }
    Ok(1)
}
pub fn receive(mut data: &[u8]) {
    let mut out = std::io::stdout().lock();
    while !data.is_empty() {
        let mut steps = vec![];
        let p = PeerState::new();
        for e in Trace::decode_length_delimited(&mut data).unwrap().events {
            let status = apply(&p, &e).unwrap_or(4);
            let mut s = snapshot(&p, Default::default());
            s.status = status;
            if matches!(status, 2 | 3) {
                s.forward = e.raw;
            }
            steps.push(s)
        }
        out.write_all(&Output { steps }.encode_length_delimited_to_vec())
            .unwrap();
    }
}
