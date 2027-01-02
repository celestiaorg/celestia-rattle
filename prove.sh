#!/usr/bin/env bash
# Check the proofs. Usage: RATTLE_HOME=... ./prove.sh [core] [tools] [node]
#   core   the contracts of the modules with proofs, in about a minute
#   tools  the memory safety of all code in the smaller executable
#   node   the same for the consensus node; the foreign functions are axioms
# The last two need about 30 GB of memory and 10 minutes on 16 cores.
set -euo pipefail
cd "$(dirname "$0")"
: "${RATTLE_HOME:?set it to the rattle folder of the Rattle checkout}"
[ $# -gt 0 ] || set -- core
# The node's proof assumes that each of these is safe to call and returns. A
# new foreign function needs a decision here.
foreign=(
    privval::consensus_public privval::consensus_sign secret::peer_ephemeral
    secret::peer_session secret::peer_frame grpc_listen grpc_receive
    grpc_respond restore_large_parts encode_large sha256_blocks inflate_open
    inflate_close inflate_step verify_p256 verify_secp256k1 valid_p256
    verify_sp1 ics23_hash eth_signer websocket_accept keccak256
    cosmos_address validator_signature fibre_signature verify_cosmos_direct
)
work=$PWD/target/prove
mkdir -p "$work"
cp "$RATTLE_HOME/.bazelversion" "$work"
cat >"$work/MODULE.bazel" <<EOF
bazel_dep(name = "rattle")
local_path_override(module_name = "rattle", path = "$(realpath "$RATTLE_HOME")")
bazel_dep(name = "rules_cc", version = "0.2.18")
EOF
echo 'build --incompatible_strict_action_env' >"$work/.bazelrc"
for name in "$@"; do
    rm -rf "${work:?}/$name"
    mkdir -p "$work/$name/src"
    cp -r specs proofs "$work/$name"
    std='const_eval = True, deps = ["@rattle//library/std"]'
    case $name in
    core)
        cp src/{ballots,canonical,commitment,decimal,fixed,guard,halt,iavl,inflation,layout,limbs,lock,merkle,money,multistore,nmt,reader,rotation,rules,sha256,shares,signers,tally,trust,varint,window,members,pace,choice,median,poll,fee,rank,header,fault,checked,schedule,rewards,tip,grid,balance,saved,exist,record,stake,chosen,deadline,roster,calendar,table,scan,deflate,wire,proto,bits,capped,versions,packing,asking,sets,sdk_value,minting,queue_keys,json,blocksync,netaddr,validator,wal,letters,galois,coding,repair,eds,extended,weave,share_json,times,ticker,messages,bft_packet,parts,pledge,loose,clean,census,offer,keys,proposer,commits,heads,trail,witness,canon,maps,bits_wire,packets,mesh_topology,abci_types,abci_schema,abci_wire,accuse,ics23,multikey,registry,text_fields,amino_fields,literal,go_text,tx_schema,tx_envelope,blob_tx,tx_fields,tx_form,address,state,vote_board,peer_maps,peer_limits,vote_box,raw_votes,meter,peer_round,wants,state_store,aunts,wrapped,forms,blocks,electors,exhibits,link,walk,dispute,session,basic,json_compact,search_query,snapshot_pool,delivery,mailbox,host,handshake,stage,succession,cat_state,sync_pool,burn,stake_record,nonce,event,govern,halves,part_wire,coins,limits,allowance,listed,overlay,balances,fee_coins,blob_gas,quoted,cache,access,base64,ack,accounts,stakes,durations,gov_params,gov_start,plan,follow,unpack,share_proof,txproof,client_votes,client_rules,v046_shares,v046_purse,v046_rates,v046_records,v046_liveness,v046_keys,v046_growth,v046_vesting,v046_fees,v046_tally,v046_signal,v046_moves,v046_allowance,v046_gas,v046_paths,mint_record,v046_ends,v046_owners,v046_policy,v046_escape,v046_delay,v046_store,v046_vault,v046_accounts,v046_payments,v046_subspaces,v046_pools,unbonding,pending,validator_rows,elections,redelegations,leaving,candidacy,bygone,v046_signing,v046_sums,v046_earnings,v046_fee_grants,v046_grants,vesting,send,transfers,treasury,v046_iter,carry,v046_validators,v046_moving,v046_rewards,voting,outbox,turns,gossip,tolls,stake_gas,maturity,completions,strikes,unbond_gas,roll,pursuit,relocate,muster,consent,postage,grant_rules,authz_rules,grant_use,grant_rest,endow,v046_bonds,v046_unbonding,peer_news,block_news,cursor,notices,remit,admit,tx_pool,recent,prop_room,prop_block,prop_rounds,evidence_table,vote_rounds,pool_book,cat_requests,cat_rules,prop_compact,intake,v046_slashes,fee_grants,v046_reasons,v046_ibc_keys,v046_clients,v046_lists,v046_channels,v046_ballots,v046_checks,outgoing,sync_wire,stored,snapshot_sums,peer_pace,ibc_urls,ibc_ids,ibc_basic,ibc_records,ibc_denoms,go_json,block_json,state_json,reply_json,precheck,replies,records,coin_lists,block_params,actions,v046_events,v046_texts,v046_results,v046_upgrades,v046_messages,legacy_rules,v046_rules,prop_peers,vote_sets,peer_lines,vote_view,pool_answers,assembly,vote_entries,evidence_asks,block_rows,peer_facts,peer_rows,wal_rows,frames,http_rows,home_rows,json_read,evidence_json,genesis_fields,checkpoint_json,rpc_args,request_json,paging,zk_rules,proof_ops,hyper_rules,ism_routes,promise_rules,ibc_forms,query_rules,ica_rules,inclusion_rules,json_scalar,json_texts,header_text,tx_json,round_json,net_json,solo_text,call_rules,rest_text,gov_legacy,requests,remarks,app_rules,chain_record,provider_host,gov_coins,v046_words,v046_entry,v046_bridge,v046_ibc_rules,frozen_rules,v046_start,v046_light_rules,ibc_keys,ibc_ends,ibc_events,ibc_upgrades,hyper_moves,pex_rows,head_rows,sign_rows,lossy,link_rows,disk_rows,image_rows,round_rows,dialing,genesis_read,export_rows,wire_rules,node_rows,search_rules,observer_rules,probe_rules,text_lists,tx_events,cat_sources,plans,escrow,promise_times,form_words,compact_text,light_trust,ibc_packets,ibc_faults,hyper_fees,hyper_genesis,hyper_views,blob_payment,gov_contents,account_import,state_edit,query_fault,keeper_params,outcome_json,v046_audits,v046_stake_rules,v046_values,v046_openings,query_texts,query_rows,rpc_texts,grpc_texts,route_texts,chain_rows,clocks,inbox_rows,log_rows,memory_rows,sync_rows,shelves,trace_rows,query_routes,query_checks,node_rules,option_rules,authority_rules,tx_rules,stage_rules,chain_checks,flow_rules,boot_rules,client_moves,channel_moves,upgrade_moves,ibc_reports,v046_client_rules,v046_handshakes,v046_packet_rules,moves,light_texts,evidence_ledger,escrow_texts,prop_steps,block_spans,shelf_index,state_log,journal_rows,talk,ties,reach,round_state,v046_transfers,v046_members,v046_forwards,v046_gov_rules,reward_rows,sign_info,grant_import,signer_rules,coin_answers,go_quote,memo_scan}.rt "$work/core/src"
        printf '#![dialect(Rust)]\n#![targets("x86_64-linux")]\npub mod ballots;\npub mod canonical;\npub mod commitment;\npub mod decimal;\npub mod fixed;\npub mod guard;\npub mod halt;\npub mod iavl;\npub mod inflation;\npub mod layout;\npub mod limbs;\npub mod lock;\npub mod merkle;\npub mod money;\npub mod multistore;\npub mod nmt;\npub mod reader;\npub mod rotation;\npub mod rules;\npub mod sha256;\npub mod shares;\npub mod signers;\npub mod tally;\npub mod trust;\npub mod varint;\npub mod window;\npub mod members;\npub mod pace;\npub mod choice;\npub mod median;\npub mod poll;\npub mod fee;\npub mod rank;\npub mod header;\npub mod fault;\npub mod checked;\npub mod schedule;\npub mod rewards;\npub mod tip;\npub mod grid;\npub mod balance;\npub mod saved;\npub mod exist;\npub mod record;\npub mod stake;\npub mod chosen;\npub mod deadline;\npub mod roster;\npub mod calendar;\npub mod table;\npub mod scan;\npub mod deflate;\npub mod wire;\npub mod proto;\npub mod bits;\npub mod capped;\npub mod versions;\npub mod packing;\npub mod asking;\npub mod sets;\npub mod sdk_value;\npub mod minting;\npub mod queue_keys;\npub mod json;\npub mod blocksync;\npub mod netaddr;\npub mod validator;\npub mod wal;\npub mod letters;\npub mod galois;\npub mod coding;\npub mod repair;\npub mod eds;\npub mod extended;\npub mod weave;\npub mod share_json;\npub mod times;\npub mod ticker;\npub mod messages;\npub mod bft_packet;\npub mod parts;\npub mod pledge;\npub mod loose;\npub mod clean;\npub mod census;\npub mod offer;\npub mod keys;\npub mod proposer;\npub mod commits;\npub mod heads;\npub mod trail;\npub mod witness;\npub mod canon;\npub mod maps;\npub mod bits_wire;\npub mod packets;\npub mod mesh_topology;\npub mod abci_types;\npub mod abci_schema;\npub mod abci_wire;\npub mod accuse;\npub mod ics23;\npub mod multikey;\npub mod registry;\npub mod text_fields;\npub mod amino_fields;\npub mod literal;\npub mod go_text;\npub mod tx_schema;\npub mod tx_envelope;\npub mod blob_tx;\npub mod tx_fields;\npub mod tx_form;\npub mod address;\npub mod state;\npub mod vote_board;\npub mod peer_maps;\npub mod peer_limits;\npub mod vote_box;\npub mod raw_votes;\npub mod meter;\npub mod peer_round;\npub mod wants;\npub mod state_store;\npub mod aunts;\npub mod wrapped;\npub mod forms;\npub mod blocks;\npub mod electors;\npub mod exhibits;\npub mod link;\npub mod walk;\npub mod dispute;\npub mod session;\npub mod basic;\npub mod json_compact;\npub mod search_query;\npub mod snapshot_pool;\npub mod delivery;\npub mod mailbox;\npub mod host;\npub mod handshake;\npub mod stage;\npub mod succession;\npub mod cat_state;\npub mod sync_pool;\npub mod burn;\npub mod stake_record;\npub mod nonce;\npub mod event;\npub mod govern;\npub mod halves;\npub mod part_wire;\npub mod coins;\npub mod limits;\npub mod allowance;\npub mod listed;\npub mod overlay;\npub mod balances;\npub mod fee_coins;\npub mod blob_gas;\npub mod quoted;\npub mod cache;\npub mod access;\npub mod base64;\npub mod ack;\npub mod accounts;\npub mod stakes;\npub mod durations;\npub mod gov_params;\npub mod gov_start;\npub mod plan;\npub mod follow;\npub mod unpack;\npub mod share_proof;\npub mod txproof;\npub mod client_votes;\npub mod client_rules;\npub mod v046_shares;\npub mod v046_purse;\npub mod v046_rates;\npub mod v046_records;\npub mod v046_liveness;\npub mod v046_keys;\npub mod v046_growth;\npub mod v046_vesting;\npub mod v046_fees;\npub mod v046_tally;\npub mod v046_signal;\npub mod v046_moves;\npub mod v046_allowance;\npub mod v046_gas;\npub mod v046_paths;\npub mod mint_record;\npub mod v046_ends;\npub mod v046_owners;\npub mod v046_policy;\npub mod v046_escape;\npub mod v046_delay;\npub mod v046_store;\npub mod v046_vault;\npub mod v046_accounts;\npub mod v046_payments;\npub mod v046_subspaces;\npub mod v046_pools;\npub mod unbonding;\npub mod pending;\npub mod validator_rows;\npub mod elections;\npub mod redelegations;\npub mod leaving;\npub mod candidacy;\npub mod bygone;\npub mod v046_signing;\npub mod v046_sums;\npub mod v046_earnings;\npub mod v046_fee_grants;\npub mod v046_grants;\npub mod vesting;\npub mod send;\npub mod transfers;\npub mod treasury;\npub mod v046_iter;\npub mod carry;\npub mod v046_validators;\npub mod v046_moving;\npub mod v046_rewards;\npub mod voting;\npub mod outbox;\npub mod turns;\npub mod gossip;\npub mod tolls;\npub mod stake_gas;\npub mod maturity;\npub mod completions;\npub mod strikes;\npub mod unbond_gas;\npub mod roll;\npub mod pursuit;\npub mod relocate;\npub mod muster;\npub mod consent;\npub mod postage;\npub mod grant_rules;\npub mod authz_rules;\npub mod grant_use;\npub mod grant_rest;\npub mod endow;\npub mod v046_bonds;\npub mod v046_unbonding;\npub mod peer_news;\npub mod block_news;\npub mod cursor;\npub mod notices;\npub mod remit;\npub mod admit;\npub mod tx_pool;\npub mod recent;\npub mod prop_room;\npub mod prop_block;\npub mod prop_rounds;\npub mod evidence_table;\npub mod vote_rounds;\npub mod pool_book;\npub mod cat_requests;\npub mod cat_rules;\npub mod prop_compact;\npub mod intake;\npub mod v046_slashes;\npub mod fee_grants;\npub mod v046_reasons;\npub mod v046_ibc_keys;\npub mod v046_clients;\npub mod v046_lists;\npub mod v046_channels;\npub mod v046_ballots;\npub mod v046_checks;\npub mod outgoing;\npub mod sync_wire;\npub mod stored;\npub mod snapshot_sums;\npub mod peer_pace;\npub mod ibc_urls;\npub mod ibc_ids;\npub mod ibc_basic;\npub mod ibc_records;\npub mod ibc_denoms;\npub mod go_json;\npub mod block_json;\npub mod state_json;\npub mod reply_json;\npub mod precheck;\npub mod replies;\npub mod records;\npub mod coin_lists;\npub mod block_params;\npub mod actions;\npub mod v046_events;\npub mod v046_texts;\npub mod v046_results;\npub mod v046_upgrades;\npub mod v046_messages;\npub mod legacy_rules;\npub mod v046_rules;\npub mod prop_peers;\npub mod vote_sets;\npub mod peer_lines;\npub mod vote_view;\npub mod pool_answers;\npub mod assembly;\npub mod vote_entries;\npub mod evidence_asks;\npub mod block_rows;\npub mod peer_facts;\npub mod peer_rows;\npub mod wal_rows;\npub mod frames;\npub mod http_rows;\npub mod home_rows;\npub mod json_read;\npub mod evidence_json;\npub mod genesis_fields;\npub mod checkpoint_json;\npub mod rpc_args;\npub mod request_json;\npub mod paging;\npub mod zk_rules;\npub mod proof_ops;\npub mod hyper_rules;\npub mod ism_routes;\npub mod promise_rules;\npub mod ibc_forms;\npub mod query_rules;\npub mod ica_rules;\npub mod inclusion_rules;\npub mod json_scalar;\npub mod json_texts;\npub mod header_text;\npub mod tx_json;\npub mod round_json;\npub mod net_json;\npub mod solo_text;\npub mod call_rules;\npub mod rest_text;\npub mod gov_legacy;\npub mod requests;\npub mod remarks;\npub mod app_rules;\npub mod chain_record;\npub mod provider_host;\npub mod gov_coins;\npub mod v046_words;\npub mod v046_entry;\npub mod v046_bridge;\npub mod v046_ibc_rules;\npub mod frozen_rules;\npub mod v046_start;\npub mod v046_light_rules;\npub mod ibc_keys;\npub mod ibc_ends;\npub mod ibc_events;\npub mod ibc_upgrades;\npub mod hyper_moves;\npub mod pex_rows;\npub mod head_rows;\npub mod sign_rows;\npub mod lossy;\npub mod link_rows;\npub mod disk_rows;\npub mod image_rows;\npub mod round_rows;\npub mod dialing;\npub mod genesis_read;\npub mod export_rows;\npub mod wire_rules;\npub mod node_rows;\npub mod search_rules;\npub mod observer_rules;\npub mod probe_rules;\npub mod text_lists;\npub mod tx_events;\npub mod cat_sources;\npub mod plans;\npub mod escrow;\npub mod promise_times;\npub mod form_words;\npub mod compact_text;\npub mod light_trust;\npub mod ibc_packets;\npub mod ibc_faults;\npub mod hyper_fees;\npub mod hyper_genesis;\npub mod hyper_views;\npub mod blob_payment;\npub mod gov_contents;\npub mod account_import;\npub mod state_edit;\npub mod query_fault;\npub mod keeper_params;\npub mod outcome_json;\npub mod v046_audits;\npub mod v046_stake_rules;\npub mod v046_values;\npub mod v046_openings;\npub mod query_texts;\npub mod query_rows;\npub mod rpc_texts;\npub mod grpc_texts;\npub mod route_texts;\npub mod chain_rows;\npub mod clocks;\npub mod inbox_rows;\npub mod log_rows;\npub mod memory_rows;\npub mod sync_rows;\npub mod shelves;\npub mod trace_rows;\npub mod query_routes;\npub mod query_checks;\npub mod node_rules;\npub mod option_rules;\npub mod authority_rules;\npub mod tx_rules;\npub mod stage_rules;\npub mod chain_checks;\npub mod flow_rules;\npub mod boot_rules;\npub mod client_moves;\npub mod channel_moves;\npub mod upgrade_moves;\npub mod ibc_reports;\npub mod v046_client_rules;\npub mod v046_handshakes;\npub mod v046_packet_rules;\npub mod moves;\npub mod light_texts;\npub mod evidence_ledger;\npub mod escrow_texts;\npub mod prop_steps;\npub mod block_spans;\npub mod shelf_index;\npub mod state_log;\npub mod journal_rows;\npub mod talk;\npub mod ties;\npub mod reach;\npub mod round_state;\npub mod v046_transfers;\npub mod v046_members;\npub mod v046_forwards;\npub mod v046_gov_rules;\npub mod reward_rows;\npub mod sign_info;\npub mod grant_import;\npub mod signer_rules;\npub mod coin_answers;\npub mod go_quote;\npub mod memo_scan;\n' \
            >"$work/core/src/lib.rt"
        # The hash of the node can use the instructions of the CPU. The contract
        # of that foreign function is all that `sha256.rt` knows of it.
        cat >>"$work/core/src/lib.rt" <<'EOF'
ghost { use Rattle.app.specs.Sha256 as sha };
ghost { use Rattle.app.specs.Ics23 as ics };
ghost { use Rattle.app.specs.Keccak as sponge };
#[total]
fn sha256_blocks(state: &mut [u8], blocks: &[u8]) -> bool
    ensures { sha.Absorbs state.old blocks.now state.new result }
{
    let _ = (state, blocks);
    false
}
#[total]
fn cosmos_address(key: &[u8], out: &mut [u8]) -> bool
    ensures { length out.new ≡ length out.old }
{
    let _ = (key, out);
    false
}
// The other hashes of ICS-23 proofs are foreign too.
#[total]
fn ics23_hash(op: usize, data: &[u8], out: &mut [u8]) -> usize
    ensures { ics.Hashes op data.now out.new result }
{
    let _ = (op, data, out);
    0
}
// Hyperlane hashes with Keccak-256.
#[total]
fn keccak256(data: &[u8], out: &mut [u8]) -> bool
    ensures { sponge.Hashes data.now out.old out.new result }
{
    let _ = (data, out);
    false
}
// The same for the check of a P-256 key: `tx_schema.rt` knows only that it returns.
#[total]
fn valid_p256(point: &[u8]) -> bool {
    let _ = point;
    false
}
fn validator_signature(_key: &[u8], _data: &[u8], _sig: &[u8]) -> bool {
    false
}
EOF
        cat >"$work/core/BUILD.bazel" <<EOF
load("@rattle//bazel:rules.bzl", "rattle_library")
rattle_library(name = "app", $std)
EOF
        ;;
    tools)
        cp -r src/. "$work/tools/src"
        rm "$work/tools/src/signed.rt"
        cat >"$work/tools/BUILD.bazel" <<EOF
load("@rattle//bazel:rules.bzl", "rattle_binary")
rattle_binary(name = "app", $std)
EOF
        ;;
    node)
        cp -r src/. "$work/node/src"
        mv "$work/node/src/signed.rt" "$work/node/src/main.rt"
        cargo build --locked --release --manifest-path verifier/Cargo.toml --target-dir target/verify
        # The library has its own copy of Rust's standard library. One object
        # that shows only our functions does not clash with Rattle's copy.
        names=("${foreign[@]##*::}")
        ld -r "${names[@]/#/--undefined=}" -o "$work/node/verifier.o" \
            target/verify/release/libcelestia_verifier.a
        objcopy "${names[@]/#/--keep-global-symbol=}" "$work/node/verifier.o"
        ar rcs "$work/node/libverifier.a" "$work/node/verifier.o"
        rm "$work/node/verifier.o"
        axioms=$(printf '"app::%s", ' "${foreign[@]}")
        cat >"$work/node/BUILD.bazel" <<EOF
load("@rattle//bazel:rules.bzl", "rattle_binary")
load("@rules_cc//cc:cc_import.bzl", "cc_import")
cc_import(name = "verifier", static_library = "libverifier.a")
rattle_binary(name = "app", axioms = [$axioms], cc_deps = [":verifier"], $std)
EOF
        ;;
    *)
        echo "unknown target $name" >&2
        exit 2
        ;;
    esac
done
# A test stops at a failed check, so the rule that code never panics is not for
# tests. They run with rustc, see tests/unit.sh.
for file in "${@/#/$work/}"; do
    find "$file/src" -name '*.rt' -exec sed -i '/^#\[cfg(test)\]$/,/^\(}\|[^ ].*;\)$/d' {} +
done
cd "$work"
bazel build --keep_going "${@/%/:app}"
