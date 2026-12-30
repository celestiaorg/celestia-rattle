# celestia-rattle

A Celestia consensus node written in [Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56),
a Rust dialect whose compiler checks proofs. It started as a port of
[celestia-rs](https://github.com/celestiaorg/celestia-rs) and is tested
against the Go releases of [celestia-app](https://github.com/celestiaorg/celestia-app).

> [!WARNING]
> This is an experiment. The compiler is a research preview and the code is
> unaudited. Do not run it with a validator key that has stake.

## Why

| | celestia-app (Go) | celestia-rs (Rust) | celestia-rattle |
| --- | --- | --- | --- |
| Memory safety | Garbage collector. Data races are possible. | Compiler checks, except `unsafe` code. | Proved for all sources and all inputs. |
| Proofs of behaviour | None | None | Fifty-eight modules do what their specification says. No code of the application or the node panics. |
| Sync from the first block | Runs one embedded binary per old app version. | One binary | One binary |

`python3 tests/proof_coverage.py` prints how much of the code has a proof. On
2026-12-30, 401 of 5,186 functions (7.73%) are proved to return without a
panic, and 378 of them (7.29%) have a contract that says what the result is.
Add `--files` for the modules without one.

The fifty-eight proved modules are the reads and writes in a table, the JSON
reader, the bit array of the votes, the rules of each app version, the packets
between peers, the limits of requests to peers, the sums with the limits of the
Cosmos SDK, the heights of the saved validator sets, the protobuf number format,
the writer and the reader of a protobuf message, the rules for a quorum and for signing, the guard
of the validator key, the bytes that a validator signs, the lock of a
validator, the three modules that check and count its votes, the signers of a
commit, the header checks of the light client, the turns of the
proposers, SHA-256, the Merkle trees over it, the namespaced trees of
the data square, the places of blobs in it, the square itself, the shares and the
commitment of a blob, the four modules for the arithmetic of coins, the
sums of a payment with many outputs, the
inflation schedule, the window of missed blocks, the change of the
validator set and the order of its members, the hash of a block header,
the hash of a validator set,
the match of a header with the state of the chain,
the rules of evidence, the steps of the consensus, the choice of each vote, the
time of a block, the start of an upgrade and the outcome of a governance
vote, the fee and the gas, the rewards, the shares of a validator, the keys of a multisig account, the timeout of IBC packets, the dates in the keys of the queues, the locked coins of a vesting account, the state tree (IAVL), the saved form of its nodes, the IBC proofs about the state of another chain, the records of the consensus log, and the app hash. The
signing rule never allows two different votes for one height, round and
step, so the evidence of a double vote never names a validator that keeps
it. When at most one third of the power breaks the lock rules, no two
blocks get a majority at one height. A Merkle proof shows that an item
is in the tree, or it contains two messages with the same hash.

The proofs do not cover the compiler, the 26 foreign functions (a Rust
library for signatures, hashes, HTTP/2 and compression), or the rest of the
behaviour. Consensus, state transitions and formats have tests against
Go instead. See [Proofs](docs/reference.md#proofs).

## What it does

`celestia-signed start` is a full node or a validator for app versions 9 to
11. It gets its state from a snapshot of a peer or from a genesis file,
follows Mainnet, and can validate next to Go nodes. It also executes the
blocks of app versions 1 to 8, so it can sync a network from its first block.
It stops at the upgrade to version 12.

Where celestia-rs and Go differ, the Go releases v9.0.8, v10.6.0 and v11.0.3
are the authority.

## Build

Use x86-64 Linux with AVX2. The fast build uses rustc and takes a few
minutes. It removes the proof clauses from copies of the sources and changes
nothing else.

```sh
./build-rustc.sh
```

To build with the Rattle compiler, and to check the proofs, see
[Build](docs/reference.md#build) and [Proofs](docs/reference.md#proofs).

## Run

```sh
target/celestia-signed start --home="$HOME_DIR" --chain-id=celestia \
  --seeds="$SEEDS" --rpc-servers="$HOST1:26657,$HOST2:26657" \
  --trust-height="$HEIGHT" --trust-hash="$HASH"
```

All options, validator setup and the known limits are in
[Run a node or a validator](docs/reference.md#run-a-node-or-a-validator).

## Tests

```sh
bash tests/unit.sh             # unit tests
python3 tests/run_all.py       # comparisons with Go and celestia-rs
```

The tests replay 2,119 recorded Go blocks of app versions 1 to 11, run mixed
networks of Go and Rattle validators, and attack them with a hostile
validator. They run 94% of the lines. Some need more setup: see
[Fast build and full test run](docs/reference.md#fast-build-and-full-test-run).
CI builds with rustc. It does not run the Rattle compiler or the proofs.

## More

[docs/reference.md](docs/reference.md) describes every command, format and
test.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

A workflow tags the tip of `main` as a new release each day, when CI passed
and there are new commits. A release has the sources only.

## License

[MIT](LICENSE-MIT)
