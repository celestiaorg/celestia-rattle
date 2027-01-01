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
        cp src/{ballots,canonical,commitment,decimal,fixed,guard,halt,iavl,inflation,layout,limbs,lock,merkle,money,multistore,nmt,reader,rotation,rules,sha256,shares,signers,tally,trust,varint,window,members,pace,choice,median,poll,fee,rank,header,fault,checked,schedule,rewards,tip,grid,balance,saved,exist,record,stake,chosen,deadline,roster,calendar,table,scan,deflate,wire,proto,bits,capped,versions,packing,asking,sets,sdk_value,minting,queue_keys,json,blocksync,netaddr,validator,wal,letters,galois,coding,repair,eds,times,ticker,messages,bft_packet,parts,pledge,loose,clean,census,offer,keys,proposer,commits,heads,trail,witness,canon,maps,bits_wire,packets,mesh_topology,abci_types,abci_schema,abci_wire,accuse,ics23,multikey,registry,text_fields,amino_fields,literal,go_text,tx_schema,tx_envelope,blob_tx,tx_fields,tx_form,address,state,vote_board,peer_maps,peer_limits,vote_box,raw_votes,meter,peer_round,wants,state_store,aunts,wrapped,forms,blocks,electors,exhibits,durations,gossip,delivery}.rt "$work/core/src"
        printf '#![dialect(Rust)]\n#![targets("x86_64-linux")]\npub mod ballots;\npub mod canonical;\npub mod commitment;\npub mod decimal;\npub mod fixed;\npub mod guard;\npub mod halt;\npub mod iavl;\npub mod inflation;\npub mod layout;\npub mod limbs;\npub mod lock;\npub mod merkle;\npub mod money;\npub mod multistore;\npub mod nmt;\npub mod reader;\npub mod rotation;\npub mod rules;\npub mod sha256;\npub mod shares;\npub mod signers;\npub mod tally;\npub mod trust;\npub mod varint;\npub mod window;\npub mod members;\npub mod pace;\npub mod choice;\npub mod median;\npub mod poll;\npub mod fee;\npub mod rank;\npub mod header;\npub mod fault;\npub mod checked;\npub mod schedule;\npub mod rewards;\npub mod tip;\npub mod grid;\npub mod balance;\npub mod saved;\npub mod exist;\npub mod record;\npub mod stake;\npub mod chosen;\npub mod deadline;\npub mod roster;\npub mod calendar;\npub mod table;\npub mod scan;\npub mod deflate;\npub mod wire;\npub mod proto;\npub mod bits;\npub mod capped;\npub mod versions;\npub mod packing;\npub mod asking;\npub mod sets;\npub mod sdk_value;\npub mod minting;\npub mod queue_keys;\npub mod json;\npub mod blocksync;\npub mod netaddr;\npub mod validator;\npub mod wal;\npub mod letters;\npub mod galois;\npub mod coding;\npub mod repair;\npub mod eds;\npub mod times;\npub mod ticker;\npub mod messages;\npub mod bft_packet;\npub mod parts;\npub mod pledge;\npub mod loose;\npub mod clean;\npub mod census;\npub mod offer;\npub mod keys;\npub mod proposer;\npub mod commits;\npub mod heads;\npub mod trail;\npub mod witness;\npub mod canon;\npub mod maps;\npub mod bits_wire;\npub mod packets;\npub mod mesh_topology;\npub mod abci_types;\npub mod abci_schema;\npub mod abci_wire;\npub mod accuse;\npub mod ics23;\npub mod multikey;\npub mod registry;\npub mod text_fields;\npub mod amino_fields;\npub mod literal;\npub mod go_text;\npub mod tx_schema;\npub mod tx_envelope;\npub mod blob_tx;\npub mod tx_fields;\npub mod tx_form;\npub mod address;\npub mod state;\npub mod vote_board;\npub mod peer_maps;\npub mod peer_limits;\npub mod vote_box;\npub mod raw_votes;\npub mod meter;\npub mod peer_round;\npub mod wants;\npub mod state_store;\npub mod aunts;\npub mod wrapped;\npub mod forms;\npub mod blocks;\npub mod electors;\npub mod exhibits;\npub mod durations;\npub mod gossip;\npub mod delivery;\n' \
            >"$work/core/src/lib.rt"
        # The hash of the node can use the instructions of the CPU. The contract
        # of that foreign function is all that `sha256.rt` knows of it.
        cat >>"$work/core/src/lib.rt" <<'EOF'
ghost { use Rattle.app.specs.Sha256 as sha };
ghost { use Rattle.app.specs.Ics23 as ics };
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
