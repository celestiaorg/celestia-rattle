// Compare live SDK keepers with optional auth and staking state.
use celestia_core_proto::abci::{Request, request::Value};
use celestia_proto::cosmos::staking::v1beta1::{MsgDelegate, MsgUndelegate};
use celestia_proto::cosmos::{
    bank::v1beta1::MsgSend,
    tx::v1beta1::{TxBody, TxRaw},
};
use multistore::{CommitId, StoreInfo};
use prost::Message;
use sdk::{Context, ExecMode, Header, Kind, MultiStore};
use std::io::{Read, Write};

fn main() {
    let mut auth = false;
    let mut staking = false;
    let mut chain = String::new();
    let mut last_hash = vec![
        227, 176, 196, 66, 152, 252, 28, 20, 154, 251, 244, 200, 153, 111, 185, 36, 39, 174, 65,
        228, 100, 155, 147, 76, 164, 149, 153, 27, 120, 82, 184, 85,
    ];
    let mut ms = MultiStore::new();
    for name in ["acc", "bank", "mint", "staking"] {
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
                if staking {
                    x_staking::init_genesis(&mut ctx, &gs["staking"]).unwrap();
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
                if staking {
                    x_staking::begin_block(&mut ctx).unwrap();
                }
                let mut prepared = Vec::new();
                for tx in req.txs {
                    let tx = TxRaw::decode(tx.as_slice()).unwrap();
                    let body = TxBody::decode(tx.body_bytes.as_slice()).unwrap();
                    if auth {
                        use celestia_proto::cosmos::tx::v1beta1::AuthInfo;
                        let info = AuthInfo::decode(tx.auth_info_bytes.as_slice()).unwrap();
                        let first = &body.messages[0];
                        let sender = match first.type_url.as_str() {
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
                        let addr = x_auth::parse_bech32(&sender).unwrap();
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
                    prepared.push(body);
                }
                for body in prepared {
                    let cp = ctx.branch();
                    let mut ok = true;
                    for any in body.messages {
                        if any.type_url == "/cosmos.staking.v1beta1.MsgUndelegate" {
                            let msg = MsgUndelegate::decode(any.value.as_slice()).unwrap();
                            if x_staking::msgs::handle_undelegate(&mut ctx, &msg).is_err() {
                                ok = false;
                                break;
                            }
                            continue;
                        }
                        if any.type_url == "/cosmos.staking.v1beta1.MsgDelegate" {
                            let msg = MsgDelegate::decode(any.value.as_slice()).unwrap();
                            if x_staking::msgs::handle_delegate(&mut ctx, &msg).is_err() {
                                ok = false;
                                break;
                            }
                            continue;
                        }
                        assert_eq!(any.type_url, "/cosmos.bank.v1beta1.MsgSend");
                        let msg = MsgSend::decode(any.value.as_slice()).unwrap();
                        if x_bank::msgs::handle_send(&mut ctx, &msg).is_err() {
                            ok = false;
                            break;
                        }
                    }
                    if ok {
                        ctx.write(cp);
                    } else {
                        ctx.discard(cp);
                    }
                }
                if staking {
                    x_staking::end_block(&mut ctx).unwrap();
                }
                ms.flush().unwrap();
                let infos: Vec<_> = ["bank", "mint", "acc", "staking"]
                    .into_iter()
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
                std::io::stdout().write_all(&last_hash).unwrap();
            }
            Value::Commit(_) => {
                ms.commit().unwrap();
            }
            _ => {}
        }
    }
}
