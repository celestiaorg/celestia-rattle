// Compare live SDK keepers with optional auth and staking state.
use celestia_core_proto::abci::{Request, request::Value};
use celestia_proto::cosmos::staking::v1beta1::MsgDelegate;
use celestia_proto::cosmos::{
    bank::v1beta1::MsgSend,
    tx::v1beta1::{TxBody, TxRaw},
};
use multistore::{CommitId, StoreInfo};
use prost::Message;
use sdk::{Context, ExecMode, Header, Kind, MultiStore};
use std::io::{Read, Write};

fn main() {
    let metered = std::env::args().any(|s| s == "--gas");
    let signed = std::env::args().any(|s| s == "--signed");
    let full = std::env::args().any(|s| s == "--full-result");
    let emit = std::env::args().any(|s| s == "--events");
    let mut auth = false;
    let mut fibre = false;
    let mut staking = false;
    let mut slashing = false;
    let mut distribution = false;
    let mut chain = String::new();
    let mut last_hash = vec![
        227, 176, 196, 66, 152, 252, 28, 20, 154, 251, 244, 200, 153, 111, 185, 36, 39, 174, 65,
        228, 100, 155, 147, 76, 164, 149, 153, 27, 120, 82, 184, 85,
    ];
    let mut ms = MultiStore::new();
    for name in [
        "acc",
        "bank",
        "mint",
        "staking",
        "circuit",
        "minfee",
        "blob",
        "slashing",
        "distribution",
        "fibre",
    ] {
        ms.mount(name, Kind::Iavl).unwrap();
    }
    let mut input = Vec::new();
    std::io::stdin().read_to_end(&mut input).unwrap();
    let mut raw = input.as_slice();
    while !raw.is_empty() {
        let request = Request::decode_length_delimited(&mut raw).unwrap();
        match request.value.unwrap() {
            Value::InitChain(req) => {
                let gs: serde_json::Value = serde_json::from_slice(&req.app_state_bytes).unwrap();
                let mut ctx = Context::new(
                    &mut ms,
                    Header {
                        time: req.time.unwrap_or_default(),
                        ..Default::default()
                    },
                    ExecMode::Finalize,
                );
                chain = req.chain_id;
                staking = gs.get("staking").is_some();
                auth = gs.get("auth").is_some();
                if auth {
                    x_auth::init_genesis(&mut ctx, &gs["auth"]).unwrap();
                }
                x_bank::init_genesis(&mut ctx, &gs["bank"]).unwrap();
                fibre = gs.get("fibre").is_some();
                if fibre {
                    x_fibre::init_genesis_json(&mut ctx, &gs["fibre"]).unwrap();
                }
                if staking {
                    distribution = gs.get("distribution").is_some();
                    slashing = gs.get("slashing").is_some();
                    let mut hooks: Vec<Box<dyn x_staking::StakingHooks>> = Vec::new();
                    if distribution {
                        hooks.push(Box::new(x_distribution::Hooks));
                    }
                    if slashing {
                        hooks.push(Box::new(x_slashing::Hooks));
                    }
                    x_staking::set_hooks(std::sync::Arc::new(x_staking::MultiStakingHooks(hooks)));
                    if distribution {
                        x_distribution::init_genesis(&mut ctx, &gs["distribution"]).unwrap();
                    }
                    x_staking::init_genesis(&mut ctx, &gs["staking"]).unwrap();
                    if slashing {
                        x_slashing::init_genesis(&mut ctx, &gs["slashing"]).unwrap();
                    }
                }
                if signed {
                    x_minfee::init_genesis_json(&mut ctx, &gs["minfee"]).unwrap();
                    x_blob::init_genesis_json(&mut ctx, &gs["blob"]).unwrap();
                }
                x_mint::init_genesis_json(&mut ctx, &gs["mint"]).unwrap();
            }
            Value::FinalizeBlock(req) => {
                let mut ctx = Context::new(
                    &mut ms,
                    Header {
                        time: req.time.unwrap_or_default(),
                        height: req.height,
                        chain_id: chain.clone(),
                        app_hash: last_hash.clone(),
                        next_validators_hash: req.next_validators_hash,
                        proposer_address: req.proposer_address,
                        ..Default::default()
                    },
                    ExecMode::Finalize,
                );
                x_mint::begin_block(&mut ctx).unwrap();
                if fibre {
                    x_fibre::begin_block(&mut ctx).unwrap();
                }
                if staking {
                    if distribution {
                        ctx.vote_infos = req.decided_last_commit.clone().unwrap_or_default().votes;
                        x_distribution::begin_block(&mut ctx).unwrap();
                    }
                    if slashing {
                        for vote in req.decided_last_commit.unwrap_or_default().votes {
                            let val = vote.validator.unwrap();
                            x_slashing::handle_validator_signature(
                                &mut ctx,
                                &val.address,
                                val.power,
                                vote.block_id_flag,
                            )
                            .unwrap();
                        }
                    }
                    x_staking::begin_block(&mut ctx).unwrap();
                }
                let mut prepared = Vec::new();
                for raw_tx in req.txs {
                    if signed {
                        let tx = app::txpipe::decode_tx(&raw_tx).unwrap();
                        ctx.tx_bytes = raw_tx.clone();
                        ctx.events.take();
                        match x_ante::ante_handle(
                            &mut ctx,
                            &tx,
                            false,
                            &x_ante::StoreDeps::new(None),
                        ) {
                            Ok(outcome) => prepared.push((
                                raw_tx,
                                ctx.events.take(),
                                outcome.gas_wanted,
                                ctx.gas.clone(),
                            )),
                            Err(e) => eprintln!("ante rejected: {:?}", e.error),
                        }
                        continue;
                    }
                    let tx = TxRaw::decode(raw_tx.as_slice()).unwrap();
                    let body = TxBody::decode(tx.body_bytes.as_slice()).unwrap();
                    if auth {
                        use celestia_proto::cosmos::tx::v1beta1::AuthInfo;
                        let info = AuthInfo::decode(tx.auth_info_bytes.as_slice()).unwrap();
                        let first = &body.messages[0];
                        let sender = match first.type_url.as_str() {
                            "/cosmos.bank.v1beta1.MsgMultiSend" => {
                                celestia_proto::cosmos::bank::v1beta1::MsgMultiSend::decode(
                                    first.value.as_slice(),
                                )
                                .unwrap()
                                .inputs[0]
                                    .address
                                    .clone()
                            }
                            "/cosmos.staking.v1beta1.MsgDelegate"
                            | "/cosmos.staking.v1beta1.MsgUndelegate" => {
                                MsgDelegate::decode(first.value.as_slice())
                                    .unwrap()
                                    .delegator_address
                            }
                            _ => {
                                MsgSend::decode(first.value.as_slice())
                                    .unwrap()
                                    .from_address
                            }
                        };
                        let addr = if first.type_url
                            == "/cosmos.distribution.v1beta1.MsgWithdrawValidatorCommission"
                            || first.type_url == "/cosmos.slashing.v1beta1.MsgUnjail"
                        {
                            x_staking::addr::val_from_string(&sender).unwrap()
                        } else {
                            x_auth::parse_bech32(&sender).unwrap()
                        };
                        let Some(mut account) = x_auth::get_account(&mut ctx, &addr).unwrap()
                        else {
                            continue;
                        };
                        if account.sequence() != info.signer_infos[0].sequence {
                            continue;
                        }
                        if let Some(fee) = info.fee {
                            let coins = sdk::coins::Coins::from_proto(&fee.amount).unwrap();
                            if !coins.is_empty()
                                && x_bank::send_from_account_to_module(
                                    &mut ctx,
                                    &addr,
                                    x_auth::FEE_COLLECTOR,
                                    &coins,
                                )
                                .is_err()
                            {
                                continue;
                            }
                        }
                        account.base_mut().sequence += 1;
                        x_auth::set_account(&mut ctx, &account).unwrap();
                    }
                    prepared.push((raw_tx, Vec::new(), 0, kvstore::GasMeter::infinite()));
                }
                for (raw_tx, ante_events, gas_wanted, gas) in prepared {
                    let mut tx = app::tx::Prepared {
                        tx: Some(app::txpipe::decode_tx(&raw_tx).unwrap()),
                        tx_bytes: raw_tx,
                        gas,
                        gas_wanted,
                        ante_events,
                    };
                    let result = app::tx::run_msgs(&mut ctx, &mut tx, true);
                    if emit {
                        let mut res = celestia_core_proto::abci::ExecTxResult::default();
                        if metered {
                            res.gas_used = tx.gas.consumed() as i64;
                        }
                        res.gas_wanted = gas_wanted as i64;
                        if signed {
                            let sigs =
                                x_ante::txview::signatures_v2(tx.tx.as_ref().unwrap()).unwrap();
                            for sig in sigs {
                                if let Some(pk) = sig.pub_key {
                                    res.signers.push(x_ante::txview::bytes_to_bech32(
                                        &pk.address().unwrap(),
                                    ));
                                }
                            }
                        }
                        if full {
                            let signers = res.signers;
                            res = app::tx::exec_result(&tx, result);
                            res.signers = signers;
                        } else {
                            res.events = tx.ante_events;
                            if let Ok(r) = result {
                                res.events = r.events;
                                res.data = r.data;
                            }
                        }
                        std::io::stdout()
                            .write_all(&res.encode_length_delimited_to_vec())
                            .unwrap();
                    }
                }
                if staking {
                    // EndBlock is outside the final transaction gas meter.
                    ctx.gas = kvstore::GasMeter::infinite();
                    x_staking::end_block(&mut ctx).unwrap();
                }
                ms.flush().unwrap();
                let infos: Vec<_> = [
                    "bank",
                    "mint",
                    "acc",
                    "staking",
                    "minfee",
                    "blob",
                    "slashing",
                    "distribution",
                    "fibre",
                ]
                .into_iter()
                .filter(|name| signed || !matches!(*name, "minfee" | "blob"))
                .filter(|name| fibre || *name != "fibre")
                .filter(|name| distribution || *name != "distribution")
                .filter(|name| slashing || *name != "slashing")
                .filter(|name| staking || *name != "staking")
                .filter(|name| auth || *name != "acc")
                .map(|name| StoreInfo {
                    name: name.into(),
                    commit_id: CommitId {
                        version: req.height,
                        hash: ms.root().get_store(name).unwrap().tree().root_hash(),
                    },
                })
                .collect();
                last_hash = multistore::commit_info_hash(&infos).unwrap().to_vec();
                if !emit {
                    std::io::stdout().write_all(&last_hash).unwrap();
                }
            }
            Value::Commit(_) => {
                ms.commit().unwrap();
            }
            _ => {}
        }
    }
}
