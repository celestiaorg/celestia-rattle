// Run celestia-rs in-process. Export writes, never hashes, to the Rattle
// replay input. Keep expected responses on a separate comparison path.
use abci_server::{Application, codec::encode_frame, record};
use celestia_core_proto::abci::{Request, Response, ResponseFlush, request, response};
use prost::Message;
use std::{
    collections::BTreeMap,
    io::{Read, Write},
};

fn emit(data: &[u8]) {
    std::io::stdout().write_all(&encode_frame(data)).unwrap();
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--exchanges") {
        let mut input = vec![];
        std::io::stdin().read_to_end(&mut input).unwrap();
        let records = record::parse(&input).unwrap();
        for pair in record::exchanges(&records).unwrap() {
            emit(&pair.conn.to_le_bytes());
            emit(&pair.request.encode_to_vec());
            emit(&pair.response.encode_to_vec());
        }
        return;
    }
    let response_wire = std::env::args().nth(1).as_deref() == Some("--abci-response");
    if response_wire || std::env::args().nth(1).as_deref() == Some("--abci-wire") {
        let mut input = vec![];
        std::io::stdin().read_to_end(&mut input).unwrap();
        let mut src = input.as_slice();
        while !src.is_empty() {
            let size = prost::decode_length_delimiter(&mut src).unwrap();
            let (raw, next) = src.split_at(size);
            src = next;
            let decoded = if response_wire {
                Response::decode(raw).map(|r| r.encode_to_vec())
            } else {
                Request::decode(raw).map(|r| r.encode_to_vec())
            };
            match decoded {
                Ok(data) => {
                    let mut row = vec![1];
                    row.extend(data);
                    emit(&row);
                }
                Err(_) => emit(&[]),
            }
        }
        return;
    }
    if std::env::args().nth(1).as_deref() == Some("--query-paths") {
        for path in grpc_query::router().paths() {
            println!("{path}");
        }
        return;
    }
    if std::env::args().any(|a| a == "--ibc-fixture") {
        app::ibc::set_max_block_parts_count(10_000);
    }
    let opt = |name: &str| std::env::args().find_map(|s| s.strip_prefix(name).map(str::to_owned));
    let number = |name: &str| opt(name).map_or(0, |s| s.parse::<u64>().unwrap());
    let mut backend = if let Some(chain) =
        std::env::args().find_map(|s| s.strip_prefix("--sync-chain=").map(str::to_owned))
    {
        let mut options = app::AppOptions {
            chain_id: Some(chain),
            ..Default::default()
        };
        options.snapshots.interval = number("--snapshot-interval=");
        if let Some(keep) = opt("--snapshot-keep-recent=") {
            options.snapshots.keep_recent = keep.parse().unwrap();
        }
        app::App::open_with(std::env::var_os("ORACLE_SNAPSHOT_HOME").unwrap(), options).unwrap()
    } else {
        app::App::new()
    };
    backend.set_node_options(app::NodeOptions {
        halt_height: number("--halt-height="),
        halt_time: number("--halt-time="),
        min_retain_blocks: number("--min-retain-blocks="),
        home: opt("--home=").map(Into::into),
    });
    if let Some(price) = opt("--minimum-gas-price=") {
        backend.set_node_min_gas_price(Some(price.parse().unwrap()));
    }
    let app = app::AbciApp::new(backend);
    let mut input = Vec::new();
    std::io::stdin().read_to_end(&mut input).unwrap();
    let recording = std::env::args().any(|a| a == "--recording");
    let mut requests = Vec::new();
    if recording {
        for entry in record::parse(&input).unwrap() {
            if entry.dir == record::Direction::Request {
                requests.push(Request::decode(entry.bytes.as_slice()).unwrap());
            }
        }
    } else {
        let mut buf = input.as_slice();
        while !buf.is_empty() {
            requests.push(Request::decode_length_delimited(&mut buf).unwrap());
        }
    }
    let export = std::env::args().any(|arg| arg == "--export");
    let mut keys = BTreeMap::new();
    let mut regular = false;
    let grpc = std::env::args().any(|a| a == "--grpc");
    for req in requests {
        let Some(value) = req.value.clone() else {
            continue;
        };
        if grpc && let request::Value::Query(q) = &value {
            let response = match app.grpc_query(&q.path, &q.data, q.height) {
                Ok((value, h)) => celestia_core_proto::abci::ResponseQuery {
                    value,
                    height: h,
                    ..Default::default()
                },
                Err(err) => {
                    let (code, log) = err.grpc_status();
                    celestia_core_proto::abci::ResponseQuery {
                        code: code as u32,
                        log,
                        ..Default::default()
                    }
                }
            };
            emit(&response.encode_to_vec());
            continue;
        }
        if grpc {
            app.handle(value);
            continue;
        }
        if let request::Value::FinalizeBlock(ref b) = value {
            regular = b.txs.is_empty() && b.misbehavior.is_empty();
        }
        let response = match value {
            request::Value::Flush(_) => response::Value::Flush(ResponseFlush {}),
            v => app.handle(v),
        };
        if export {
            continue;
        }
        let mut delta = Vec::new();
        if matches!(response, response::Value::Commit(_)) {
            let shared = app.shared();
            let mut guard = shared.lock().unwrap();
            guard.wait_for_snapshot();
            let height = guard.info().last_block_height;
            let root = guard.multistore().root();
            for name in root.store_names() {
                let tree = root.get_store(name).unwrap().tree();
                // Upgrade stores are mounted after Commit for the next height.
                if !tree.version_exists(height) {
                    continue;
                }
                let iter = tree.export(height).unwrap();
                let name = name.to_owned();
                let mut current = std::collections::BTreeSet::new();
                let mut writes = BTreeMap::new();
                for node in iter {
                    let n = node.unwrap();
                    if n.height == 0 {
                        current.insert(n.key.clone());
                        if n.version == height {
                            writes.insert(n.key, Some(n.value));
                        }
                    }
                }
                if name == "fibre" && (height == 1 || keys.contains_key(&name)) {
                    writes.remove(&vec![7]);
                    if height == 1 {
                        writes.remove(&b"params".to_vec());
                    }
                }
                if let Some(old) = keys.insert(name.clone(), current.clone()) {
                    for key in old.difference(&current) {
                        writes.insert(key.clone(), None);
                    }
                }
                // Treat ordinary mint + distribution blocks as native. Keep
                // the full delta for transfers from hooks or other modules.
                if name == "bank" && regular && height > 1 {
                    let collector = x_auth::module_address("fee_collector");
                    let distribution = x_auth::module_address("distribution");
                    if writes.keys().all(|key| {
                        if key == b"\x00utia" {
                            return true;
                        }
                        let addr = match key.first() {
                            Some(2) if key.len() > 22 => &key[2..22],
                            Some(3) if key.len() > 22 => &key[key.len() - 20..],
                            _ => return false,
                        };
                        addr == collector.as_slice() || addr == distribution.as_slice()
                    }) {
                        writes.clear();
                    }
                }
                delta.extend(encode_frame(name.as_bytes()));
                let mut fields = Vec::new();
                for (key, value) in writes {
                    // Rattle processes regular votes. Keep bonding, unjailing,
                    // and evidence transitions from the SDK hooks.
                    if name == "slashing" {
                        if height == 1 || key.first() == Some(&0x12) {
                            continue;
                        }
                        if key.first() == Some(&1)
                            && let Some(data) = value.as_deref()
                        {
                            let info=celestia_proto::cosmos::slashing::v1beta1::ValidatorSigningInfo::decode(data).unwrap();
                            if !info.tombstoned && info.start_height < height as i64 {
                                continue;
                            }
                        }
                    }
                    if name == "staking"
                        && height == 1
                        && matches!(key.first(), Some(0x51 | 0x21 | 0x31))
                    {
                        continue;
                    }
                    if name == "staking"
                        && matches!(
                            key.first(),
                            Some(0x11 | 0x12 | 0x22 | 0x23 | 0x50 | 0x61 | 0x71)
                        )
                    {
                        continue;
                    }
                    fields.extend(encode_frame(&key));
                    fields.push(u8::from(value.is_some()));
                    if let Some(v) = value {
                        fields.extend(encode_frame(&v));
                    }
                }
                // The Rattle mint keeper derives the store from genesis and header time.
                if name == "distribution" && (height == 1 || regular) {
                    fields.clear();
                }
                if name == "mint"
                    || (height == 1
                        && matches!(
                            name.as_str(),
                            "blob" | "minfee" | "consensus" | "acc" | "bank" | "gov"
                        ))
                {
                    fields.clear();
                }
                delta.extend(encode_frame(&fields));
            }
        }
        emit(&req.encode_to_vec());
        emit(
            &Response {
                value: Some(response),
            }
            .encode_to_vec(),
        );
        emit(&delta);
    }
    if export {
        let app = app.shared();
        let state = match app.lock().unwrap().export_app_state(None) {
            Ok(state) => state,
            Err(e) => {
                eprintln!("{e}");
                std::process::exit(2)
            }
        };
        emit(state.height.to_string().as_bytes());
        emit(state.validators.to_string().as_bytes());
        emit(state.consensus_params.to_string().as_bytes());
        for (name, value) in state.modules {
            emit(name.as_bytes());
            match value {
                app::export::ModuleGenesis::Proto(any) => emit(&any.encode_to_vec()),
                app::export::ModuleGenesis::Json(json) => emit(json.to_string().as_bytes()),
            }
        }
    }
}
