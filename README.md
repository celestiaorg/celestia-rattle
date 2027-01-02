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
| Proofs of behaviour | None | None | 265 modules do what their specification says. No code of the application or the node panics. |
| Sync from the first block | Runs one embedded binary per old app version. | One binary | One binary |

`python3 tests/proof_coverage.py` prints how much of the code has a proof. On
2027-01-02, 4,380 of 7,789 functions (56.23%) are proved to return without a
panic, and 4,297 of them (55.17%) have a contract that says what the result is.
Add `--files` for the modules without one.

The 358 proved modules cover:

- **Consensus:** the steps, the lock and the choice of each vote, the count of
  votes, the checks of a block and of a commit, the turns of the proposers, the rules of
  evidence, the messages and timeouts, and the consensus log.
- **Light client:** which headers and commits it trusts, when trust ends, and how
  it searches for a block and handles a conflict between its sources.
- **Transactions:** the decoding of a transaction and its blobs, addresses, and
  the members of a multisig account.
- **Signing:** the exact bytes that a validator signs, and the guard of its key.
- **Data availability:** the layout of the square, its Reed-Solomon code and
  roots, and the commitment of a blob.
- **State:** the state tree (IAVL), the stores of the application and of the
  consensus, the app hash and the proofs of another chain.
- **Other chains:** an IBC packet is received at most once, the steps of the IBC
  handshakes, and the messages and the message tree of Hyperlane.
- **Coins:** exact arithmetic, moves between accounts, fees, fee grants, gas, rewards,
  inflation, stakes and vesting.
- **Governance:** the count of votes, the deposits, and the voting periods.
- **Network:** packets between peers, the mesh of peers, and the messages
  between the consensus and the application.
- **Formats:** protobuf, JSON, SHA-256, Merkle trees, zlib and peer addresses.

[The reference](docs/reference.md) says what is proved for each module, and what
is not. Three results:

- The signing rule never allows two different votes for one height, round and
  step, so the evidence of a double vote never names a validator that keeps it.
- When at most one third of the power breaks the lock rules, no two blocks get a
  majority at one height.
- A Merkle proof shows that an item is in the tree, or it contains two messages
  with the same hash.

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
