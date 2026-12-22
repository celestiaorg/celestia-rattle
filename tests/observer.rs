// Exercise ConsensusState on a first height with no local signer. Without
// proposal data the app must never be asked to execute a block.
use consensus::{Clock, ConsensusConfig, ConsensusMessage, ConsensusState, NilWal};
use ctypes::{
    BlockId, ConsensusParams, Time, ValidatorSet,
    proto::{abci, types},
};
use nodestore::{
    AppConn, BlockExecutor, BlockStore, MemEvidencePool, StateStore, execution::NopMempool,
    state::*,
};
use prost::Message;
use std::{
    io::Write,
    sync::{Arc, Mutex},
};
struct App;
impl AppConn for App {
    fn info(&mut self) -> nodestore::Result<abci::ResponseInfo> {
        unreachable!()
    }
    fn init_chain(
        &mut self,
        _: abci::RequestInitChain,
    ) -> nodestore::Result<abci::ResponseInitChain> {
        unreachable!()
    }
    fn prepare_proposal(
        &mut self,
        _: abci::RequestPrepareProposal,
    ) -> nodestore::Result<abci::ResponsePrepareProposal> {
        unreachable!()
    }
    fn process_proposal(
        &mut self,
        _: abci::RequestProcessProposal,
    ) -> nodestore::Result<abci::ResponseProcessProposal> {
        unreachable!()
    }
    fn finalize_block(
        &mut self,
        _: abci::RequestFinalizeBlock,
    ) -> nodestore::Result<abci::ResponseFinalizeBlock> {
        unreachable!()
    }
    fn commit(&mut self) -> nodestore::Result<abci::ResponseCommit> {
        unreachable!()
    }
}
#[derive(Clone)]
struct Logical(Arc<Mutex<Time>>);
impl Clock for Logical {
    fn now(&self) -> Time {
        *self.0.lock().unwrap()
    }
    fn sleep_until(&mut self, t: Time) -> bool {
        *self.0.lock().unwrap() = t;
        true
    }
}
#[derive(Message)]
struct Input {
    #[prost(string, tag = "1")]
    chain: String,
    #[prost(int64, tag = "2")]
    height: i64,
    #[prost(int64, tag = "3")]
    start: i64,
    #[prost(message, optional, tag = "4")]
    timeouts: Option<abci::TimeoutInfo>,
    #[prost(message, required, tag = "5")]
    set: types::ValidatorSet,
    #[prost(int64, tag = "7")]
    enable: i64,
    #[prost(message, repeated, tag = "8")]
    ops: Vec<Op>,
}
#[derive(Message)]
struct Op {
    #[prost(int64, tag = "1")]
    advance: i64,
    #[prost(message, optional, tag = "2")]
    vote: Option<types::Vote>,
    #[prost(string, tag = "3")]
    peer: String,
    #[prost(message, optional, tag = "4")]
    proposal: Option<types::Proposal>,
    #[prost(message, optional, tag = "5")]
    part: Option<types::Part>,
    #[prost(int64, tag = "6")]
    height: i64,
    #[prost(int32, tag = "7")]
    round: i32,
}
#[derive(Message)]
struct Output {
    #[prost(message, repeated, tag = "1")]
    steps: Vec<Step>,
}
#[derive(Message)]
struct Step {
    #[prost(int32, tag = "1")]
    round: i32,
    #[prost(uint32, tag = "2")]
    step: u32,
    #[prost(int64, tag = "3")]
    now: i64,
    #[prost(int64, tag = "4")]
    deadline: i64,
    #[prost(int32, tag = "5")]
    commit: i32,
    #[prost(bool, tag = "6")]
    triggered: bool,
    #[prost(uint64, tag = "7")]
    votes: u64,
    #[prost(bytes, tag = "8")]
    proposer: Vec<u8>,
    #[prost(bytes, tag = "9")]
    proposal: Vec<u8>,
    #[prost(bytes, tag = "10")]
    parts: Vec<u8>,
    #[prost(bytes, tag = "11")]
    bits: Vec<u8>,
    #[prost(bytes, tag = "12")]
    block: Vec<u8>,
    #[prost(int32, tag = "13")]
    valid: i32,
}
pub fn run(mut data: &[u8]) {
    let mut out = std::io::stdout().lock();
    while !data.is_empty() {
        let q = Input::decode_length_delimited(&mut data).unwrap();
        let set = ValidatorSet::from_proto(&q.set).unwrap();
        let mut params = ConsensusParams::default();
        params.block.max_bytes = 134217728;
        params.abci.vote_extensions_enable_height = q.enable;
        let clock = Logical(Arc::new(Mutex::new(Time::from_unix(q.start, 0))));
        let state = State {
            version: init_state_version(1),
            software: TM_CORE_SEM_VER.into(),
            chain_id: q.chain,
            initial_height: q.height,
            last_block_height: 0,
            last_block_id: BlockId::default(),
            last_block_time: clock.now(),
            next_validators: set.copy_increment_proposer_priority(1).unwrap(),
            validators: set,
            last_validators: ValidatorSet::default(),
            last_height_validators_changed: q.height,
            consensus_params: params,
            last_height_consensus_params_changed: q.height,
            last_results_hash: tx_results_hash(&[]),
            app_hash: vec![],
            timeouts: Timeouts::from_abci(q.timeouts.as_ref()).unwrap(),
        };
        let ss = StateStore::new(Arc::new(kvdb::MemBackend::new()));
        let bs = BlockStore::new(Arc::new(kvdb::MemBackend::new())).unwrap();
        let exec = BlockExecutor::new(
            ss.clone(),
            bs.clone(),
            Box::new(App),
            Arc::new(NopMempool),
            Box::new(MemEvidencePool::new(ss, bs)),
        );
        let mut cs = ConsensusState::new(
            ConsensusConfig::default(),
            state,
            exec,
            Box::new(NilWal),
            Box::new(clock.clone()),
            None,
        )
        .unwrap();
        cs.start().unwrap();
        let mut steps = vec![];
        let mut votes = 0;
        for op in q.ops {
            let now = add_duration(clock.now(), op.advance);
            *clock.0.lock().unwrap() = now;
            if let Some(p) = op.part {
                cs.receive_peer(
                    ConsensusMessage::BlockPart {
                        height: op.height,
                        round: op.round,
                        part: ctypes::Part::from_proto(&p).unwrap(),
                    },
                    &op.peer,
                )
            } else if let Some(p) = op.proposal {
                cs.receive_peer(
                    ConsensusMessage::Proposal(ctypes::Proposal::from_proto(&p).unwrap()),
                    &op.peer,
                );
            } else if let Some(v) = op.vote {
                cs.receive_peer(
                    ConsensusMessage::Vote(ctypes::Vote::from_proto(&v).unwrap()),
                    &op.peer,
                );
            } else {
                cs.tick();
            }
            assert_eq!(cs.failure(), None);
            votes += cs
                .take_events()
                .iter()
                .filter(|e| matches!(e, consensus::Event::Vote(_)))
                .count() as u64;
            let r = cs.round_state();
            steps.push(Step {
                round: r.round,
                step: r.step.as_u32(),
                now: clock.now().unix_nanos() as i64,
                deadline: cs.next_timeout().map_or(0, |t| t.unix_nanos() as i64),
                commit: r.commit_round,
                triggered: r.triggered_timeout_precommit,
                votes,
                parts: r
                    .proposal_block_parts
                    .as_ref()
                    .map_or_else(Vec::new, |p| p.header().to_proto().encode_to_vec()),
                bits: r.proposal_block_parts.as_ref().map_or_else(Vec::new, |p| {
                    ctypes::BitArray(p.bit_array()).to_proto().encode_to_vec()
                }),
                block: r
                    .proposal_block
                    .as_ref()
                    .and_then(|b| b.header.hash())
                    .unwrap_or_default(),
                valid: r.valid_round,
                proposer: r.validators.peek_proposer().unwrap().address.clone(),
                proposal: r
                    .proposal
                    .as_ref()
                    .map_or_else(Vec::new, |p| p.block_id.to_proto().encode_to_vec()),
            });
        }
        out.write_all(&Output { steps }.encode_length_delimited_to_vec())
            .unwrap();
    }
}

// Open a real ConsensusState from a committed archive. Freeze the clock at
// the latest block time for deterministic offline RPC comparisons.
pub fn restart(mut data: &[u8]) {
    let raw = ctypes::proto::state::State::decode_length_delimited(&mut data).unwrap();
    let state = State::from_proto(&raw).unwrap();
    let clock = Logical(Arc::new(Mutex::new(state.last_block_time)));
    let commit =
        ctypes::Commit::from_proto(&types::Commit::decode_length_delimited(&mut data).unwrap())
            .unwrap();
    let ss = StateStore::new(Arc::new(kvdb::MemBackend::new()));
    let bs = BlockStore::new(Arc::new(kvdb::MemBackend::new())).unwrap();
    bs.save_seen_commit(state.last_block_height, &commit)
        .unwrap();
    let exec = BlockExecutor::new(
        ss.clone(),
        bs.clone(),
        Box::new(App),
        Arc::new(NopMempool),
        Box::new(MemEvidencePool::new(ss, bs)),
    );
    let cs = ConsensusState::new(
        ConsensusConfig::default(),
        state,
        exec,
        Box::new(NilWal),
        Box::new(clock),
        None,
    )
    .unwrap();
    let rs = cs.round_state();
    println!("{}/{}/{}", rs.height, rs.round, rs.step.as_u32());
    println!("{}", rs.start_time.canonical_string());
    println!("{}", rs.commit_time.canonical_string());
    println!("{}", rs.votes.prevotes(0).unwrap().bit_array_string());
    println!("{}", rs.votes.precommits(0).unwrap().bit_array_string());
    let last = rs.last_commit.as_ref().unwrap();
    println!("{}", last.bit_array_string());
    for v in last.vote_strings() {
        println!("{v}");
    }
}
