// Run the mainnet sample against the pinned SDK's current ante handler.
// Both implementations receive the same initial keeper bytes.
use celestia_proto::cosmos::auth::v1beta1::{BaseAccount, Params};
use prost::Message;
use sdk::{Context, ExecMode, Header, Kind, MultiStore};
use serde_json::{Value, json};

fn main() {
    let data: Value = serde_json::from_reader(std::io::stdin().lock()).unwrap();
    for case in data["cases"].as_array().unwrap() {
        let header = Header {
            chain_id: data["chain_id"].as_str().unwrap().into(),
            height: case["height"].as_i64().unwrap(),
            ..Default::default()
        };
        let mut ms = MultiStore::new();
        for name in ["acc", "bank", "circuit", "minfee", "blob", "feegrant"] {
            ms.mount(name, Kind::Iavl).unwrap();
        }
        let mut keys = vec![
            ("acc", vec![0]),
            ("minfee", b"params".to_vec()),
            ("blob", b"params".to_vec()),
        ];
        {
            let mut ctx = Context::new(&mut ms, header.clone(), ExecMode::Finalize);
            x_auth::set_params(
                &mut ctx,
                &Params {
                    max_memo_characters: 256,
                    tx_sig_limit: 7,
                    tx_size_cost_per_byte: 10,
                    sig_verify_cost_ed25519: 590,
                    sig_verify_cost_secp256k1: 1000,
                },
            )
            .unwrap();
            x_auth::get_module_account(&mut ctx, x_auth::FEE_COLLECTOR).unwrap();
            ctx.set(
                "minfee",
                b"params".to_vec(),
                celestia_proto::celestia::minfee::v1::Params {
                    network_min_gas_price: "1000000000000".into(),
                }
                .encode_to_vec(),
            )
            .unwrap();
            ctx.set(
                "blob",
                b"params".to_vec(),
                celestia_proto::celestia::blob::v1::Params {
                    gas_per_blob_byte: 8,
                    gov_max_square_size: 256,
                }
                .encode_to_vec(),
            )
            .unwrap();
            let collector = x_auth::module_address(x_auth::FEE_COLLECTOR);
            keys.push(("acc", [&[1][..], &collector].concat()));
            keys.push(("bank", [&[2, 20][..], &collector, b"utia"].concat()));
            for a in case["accounts"].as_array().unwrap() {
                let addr = hex::decode(a["address_hex"].as_str().unwrap()).unwrap();
                keys.push(("acc", [&[1][..], &addr].concat()));
                let pk = a["public_key_any_hex"]
                    .as_str()
                    .filter(|x| !x.is_empty())
                    .map(|x| {
                        celestia_proto::Any::decode(hex::decode(x).unwrap().as_slice()).unwrap()
                    });
                x_auth::set_account(
                    &mut ctx,
                    &x_auth::Account::Base(BaseAccount {
                        address: x_auth::bech32(&addr).unwrap(),
                        pub_key: pk,
                        account_number: a["account_number"].as_u64().unwrap(),
                        sequence: a["sequence"].as_u64().unwrap(),
                    }),
                )
                .unwrap();
            }
            for b in case["balances"].as_array().unwrap() {
                let addr = hex::decode(b["address_hex"].as_str().unwrap()).unwrap();
                let denom = b["denom"].as_str().unwrap();
                let amount = b["amount"].as_str().unwrap().parse().unwrap();
                keys.push((
                    "bank",
                    [&[2, addr.len() as u8][..], &addr, denom.as_bytes()].concat(),
                ));
                x_bank::set_balance(
                    &mut ctx,
                    &addr,
                    &sdk::coins::Coin::with_amount(denom, amount),
                )
                .unwrap();
            }
        }
        ms.flush().unwrap();
        ms.commit().unwrap();
        let snapshot = |ctx: &mut Context<'_>| {
            keys.iter()
                .map(|(s, k)| json!([s, hex::encode(k), ctx.get(s, k).unwrap().map(hex::encode)]))
                .collect::<Vec<_>>()
        };
        let before = snapshot(&mut Context::new(
            &mut ms,
            header.clone(),
            ExecMode::Finalize,
        ));
        let mut ctx = Context::new(&mut ms, header.clone(), ExecMode::Finalize);
        ctx.tx_bytes = hex::decode(case["tx_raw_hex"].as_str().unwrap()).unwrap();
        let tx = app::txpipe::decode_tx(&ctx.tx_bytes).unwrap();
        let (code, log, wanted, priority) =
            match x_ante::ante_handle(&mut ctx, &tx, false, &x_ante::StoreDeps::new(None)) {
                Ok(v) => (0, String::new(), v.gas_wanted, v.priority),
                Err(e) => (e.error.code, e.error.log, e.gas_wanted, 0),
            };
        let gas = ctx.gas.consumed();
        let events = ctx
            .events
            .take()
            .into_iter()
            .map(|e| hex::encode(e.encode_to_vec()))
            .collect::<Vec<_>>();
        let after = snapshot(&mut Context::new(&mut ms, header, ExecMode::Finalize));
        println!(
            "{}",
            json!({"before":before,"after":after,"outcome":[code,log,wanted,gas,priority],"events":events})
        );
    }
}
