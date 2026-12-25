mod height_votes;
mod observer;
mod peer_state;
mod ticker;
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
    #[prost(message, optional, tag = "3")]
    commit: Option<types::Commit>,
    #[prost(message, optional, tag = "8")]
    result: Option<ctypes::proto::abci::ResponseFinalizeBlock>,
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
    if std::env::args().nth(1).as_deref() == Some("--wal-roundtrip") {
        let (records, used, error) = consensus::wal::decode_all(data);
        assert!(error.is_none(), "{error:?}");
        assert_eq!(used, data.len());
        let mut output = std::io::stdout().lock();
        for record in records {
            output.write_all(&consensus::wal::encode(&record).unwrap()).unwrap();
        }
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--snapshot-state") {
        snapshot_state(data);
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--ticker") {
        ticker::run(data);
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--round") {
        observer::restart(data);
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--observer") {
        observer::run(data);
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--receive") {
        peer_state::receive(data);
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--peer-state") {
        peer_state::run(data);
        return;
    }
    if matches!(
        std::env::args().nth(1).as_deref(),
        Some("--height-votes" | "--vote-strings")
    ) {
        height_votes::run(data);
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--sync-check") {
        use blocksync::msgs::{MAX_MSG_SIZE, validate_block_sync_bytes, validate_msg};
        let mut out = std::io::stdout().lock();
        while !data.is_empty() {
            let n = prost::decode_length_delimiter(&mut data).unwrap();
            let (raw, rest) = data.split_at(n);
            data = rest;
            let valid = raw.len() <= MAX_MSG_SIZE
                && validate_block_sync_bytes(raw).is_ok()
                && ctypes::gogo_decode::<ctypes::proto::blocksync::Message>(raw)
                    .is_ok_and(|m| validate_msg(&m).is_ok());
            out.write_all(&[1, valid as u8]).unwrap();
        }
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--genesis") {
        let doc =
            nodestore::GenesisDoc::from_json(data, ctypes::Time::from_unix(1700000000, 0)).unwrap();
        let state = nodestore::state::make_genesis_state(&doc).unwrap();
        let req = ctypes::proto::abci::RequestInitChain {
            time: Some(doc.genesis_time.to_proto()),
            chain_id: doc.chain_id,
            consensus_params: Some(doc.consensus_params.to_proto()),
            validators: nodestore::state::validator_updates_to_abci(&state.validators),
            app_state_bytes: doc.app_state,
            initial_height: doc.initial_height,
        };
        std::io::stdout()
            .write_all(
                &Request {
                    value: Some(Value::InitChain(req)),
                }
                .encode_length_delimited_to_vec(),
            )
            .unwrap();
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--state") {
        states(data);
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--store") {
        store(data);
        return;
    }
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

// Feed the node store the committed application results. UpdateState itself
// clears app_hash until the ABCI commit step installs the result.
fn states(mut data: &[u8]) {
    use ctypes::{BlockId, ConsensusParams, Header, Time, proto::abci};
    use nodestore::state::*;
    let mut out = std::io::stdout().lock();
    let req = abci::RequestInitChain::decode_length_delimited(&mut data).unwrap();
    let res = abci::ResponseInitChain::decode_length_delimited(&mut data).unwrap();
    let mut params = ConsensusParams::from_proto(req.consensus_params.as_ref().unwrap()).unwrap();
    if res.consensus_params.is_some() {
        params = params.update(res.consensus_params.as_ref()).unwrap();
    }
    let set = ValidatorSet::new(&validator_updates_from_abci(&res.validators).unwrap()).unwrap();
    let mut state = State {
        version: init_state_version(params.version.app),
        software: TM_CORE_SEM_VER.into(),
        chain_id: req.chain_id,
        initial_height: 1,
        last_block_height: 0,
        last_block_id: BlockId::default(),
        last_block_time: Time::from_proto(req.time.as_ref()).unwrap(),
        next_validators: set.copy_increment_proposer_priority(1).unwrap(),
        validators: set,
        last_validators: ValidatorSet::default(),
        last_height_validators_changed: 1,
        consensus_params: params,
        last_height_consensus_params_changed: 1,
        last_results_hash: tx_results_hash(&[]),
        app_hash: res.app_hash,
        timeouts: Timeouts::from_abci(res.timeout_info.as_ref()).unwrap(),
    };
    let mode = std::env::args().nth(2);
    let db = std::sync::Arc::new(kvdb::MemBackend::new());
    let mut store = nodestore::StateStore::new(db.clone());
    store.discard_abci_responses = mode.as_deref() == Some("discard");
    loop {
        if mode.is_some() {
            if mode.as_deref() != Some("bootstrap") {
                store.save(&state).unwrap();
            }
        } else {
            out.write_all(&state.to_proto().unwrap().encode_length_delimited_to_vec())
                .unwrap();
        }
        if data.is_empty() {
            break;
        }
        let id = BlockId::from_proto(&types::BlockId::decode_length_delimited(&mut data).unwrap())
            .unwrap();
        let h = Header::from_proto(&types::Header::decode_length_delimited(&mut data).unwrap())
            .unwrap();
        let response = abci::ResponseFinalizeBlock::decode_length_delimited(&mut data).unwrap();
        let updates = validator_updates_from_abci(&response.validator_updates).unwrap();
        state = update_state(&state, id, &h, &response, &updates).unwrap();
        if mode.is_some() && mode.as_deref() != Some("bootstrap") {
            store
                .save_finalize_block_response(h.height, &response)
                .unwrap();
        }
        state.app_hash = response.app_hash;
    }
    if let Some(mode) = mode {
        if mode == "bootstrap" {
            store.bootstrap(&state).unwrap();
        }
        if mode == "prune" {
            store
                .prune_states(1, state.last_block_height, state.last_block_height / 2)
                .unwrap();
        }
        if mode == "read" {
            for height in 1..=state.last_block_height + 2 {
                let vals = store.load_validators(height).unwrap().to_proto().unwrap();
                out.write_all(&vals.encode_length_delimited_to_vec())
                    .unwrap();
                if height <= state.last_block_height + 1 {
                    let p = store.load_consensus_params(height).unwrap().to_proto();
                    out.write_all(&p.encode_length_delimited_to_vec()).unwrap();
                }
            }
        } else {
            export(&*db, &mut out);
        }
    }
}

fn store(mut data: &[u8]) {
    use kvdb::MemBackend;
    use std::sync::Arc;
    let db = Arc::new(MemBackend::new());
    let store = nodestore::BlockStore::new(db.clone()).unwrap();
    let op = std::env::args().nth(2);
    let prune = op
        .as_ref()
        .and_then(|x| x.parse::<i64>().ok())
        .map(|height| {
            let state = ctypes::proto::state::State::decode_length_delimited(&mut data).unwrap();
            (height, nodestore::State::from_proto(&state).unwrap())
        });
    while !data.is_empty() {
        let record = Record::decode_length_delimited(&mut data).unwrap();
        let mut block = Block::from_proto(&record.block).unwrap();
        let parts = block.make_part_set(ctypes::BLOCK_PART_SIZE_BYTES).unwrap();
        let commit = ctypes::Commit::from_proto(&record.commit.unwrap()).unwrap();
        if let Some(ext) = record.extended {
            store
                .save_block_with_extended_commit(
                    &mut block,
                    &parts,
                    &ctypes::ExtendedCommit::from_proto(&ext).unwrap(),
                )
                .unwrap();
        } else {
            store.save_block(&mut block, &parts, &commit).unwrap();
        }
        if let Some(res) = record.result {
            store.save_tx_info(&block, &res.tx_results).unwrap();
        }
    }
    let mut output = std::io::stdout().lock();
    if let Some((height, state)) = prune {
        store.prune_blocks(height, &state).unwrap();
    }
    if op.as_deref() == Some("rollback") {
        store.delete_latest_block().unwrap();
    }
    export(&*db, &mut output);
}

fn export(db: &dyn kvdb::KvBackend, output: &mut impl Write) {
    for pair in db.range(None, None, false).unwrap() {
        let (k, v) = pair.unwrap();
        for b in [k, v] {
            let mut prefix = vec![];
            prost::encode_length_delimiter(b.len(), &mut prefix).unwrap();
            output.write_all(&prefix).unwrap();
            output.write_all(&b).unwrap();
        }
    }
}

// Use the same three signed heights as LightClientStateProvider::state,
// then exercise the real node stores' bootstrap methods.
fn snapshot_state(mut data: &[u8]) {
    use ctypes::{Commit, ConsensusParams, Header};
    use nodestore::state::{State, TM_CORE_SEM_VER};
    use std::sync::Arc;
    let mut read = || {
        let r = Record::decode_length_delimited(&mut data).unwrap();
        (
            Header::from_proto(r.block.header.as_ref().unwrap()).unwrap(),
            ValidatorSet::from_proto(&r.vals).unwrap(),
            Commit::from_proto(r.commit.as_ref().unwrap()).unwrap(),
        )
    };
    let (last, last_validators, commit) = read();
    let (current, validators, _) = read();
    let (next, next_validators, _) = read();
    let params = types::ConsensusParams::decode_length_delimited(&mut data).unwrap();
    let consensus_params = ConsensusParams::from_proto(&params).unwrap();
    consensus_params.validate_basic().unwrap();
    assert_eq!(current.consensus_hash, consensus_params.hash());
    let mut state = State {
        version: current.version,
        software: TM_CORE_SEM_VER.into(),
        chain_id: last.chain_id,
        initial_height: 1,
        last_block_height: last.height,
        last_block_id: commit.block_id.clone(),
        last_block_time: last.time,
        next_validators,
        validators,
        last_validators,
        last_height_validators_changed: next.height,
        consensus_params,
        last_height_consensus_params_changed: current.height,
        last_results_hash: current.last_results_hash,
        app_hash: current.app_hash,
        timeouts: Default::default(),
    };
    let states = Arc::new(kvdb::MemBackend::new());
    let blocks = Arc::new(kvdb::MemBackend::new());
    let store = nodestore::StateStore::new(states.clone());
    let archive = nodestore::BlockStore::new(blocks.clone()).unwrap();
    store.bootstrap(&state).unwrap();
    archive.save_seen_commit(last.height, &commit).unwrap();
    while !data.is_empty() {
        let r = Record::decode_length_delimited(&mut data).unwrap();
        let mut b = Block::from_proto(&r.block).unwrap();
        let parts = b.make_part_set(ctypes::BLOCK_PART_SIZE_BYTES).unwrap();
        let signed = Commit::from_proto(&r.commit.unwrap()).unwrap();
        archive.save_block(&mut b, &parts, &signed).unwrap();
        let res = r.result.unwrap();
        archive.save_tx_info(&b, &res.tx_results).unwrap();
        let updates =
            nodestore::state::validator_updates_from_abci(&res.validator_updates).unwrap();
        state = nodestore::state::update_state(&state, signed.block_id, &b.header, &res, &updates)
            .unwrap();
        store
            .save_finalize_block_response(b.header.height, &res)
            .unwrap();
        state.app_hash = res.app_hash;
        store.save(&state).unwrap();
    }
    let mut out = std::io::stdout().lock();
    out.write_all(&state.to_proto().unwrap().encode_length_delimited_to_vec())
        .unwrap();
    for db in [states, blocks] {
        let mut data = vec![];
        export(db.as_ref(), &mut data);
        let mut prefix = vec![];
        prost::encode_length_delimiter(data.len(), &mut prefix).unwrap();
        out.write_all(&prefix).unwrap();
        out.write_all(&data).unwrap();
    }
}
