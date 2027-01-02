# celestia-rattle reference

An experimental port of data availability, ABCI++ and state storage from
[celestia-rs](https://github.com/celestiaorg/celestia-rs/tree/2da1bf7cc88a1afbe84f2c0ef04cfda11a3fc2d8)
to Anthropic's [Rattle](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56).
The executable uses Rattle's Rust dialect. The build skips the
[proofs](#proofs), which prove.sh checks. Use trusted
inputs only. The compiler is a research preview and the code is unaudited.

`target/celestia-signed start` is a consensus node for app versions 9 to 11. It
executes the blocks of app versions 1 to 8 too, so it can sync from the first
block of a network (see [Older app versions](#older-app-versions)).
It gets its state from peers, follows Mainnet, and can validate next to Go
nodes. See [Run a node or a validator](#run-a-node-or-a-validator). Where
celestia-rs and Go differ, the Go releases v9.0.8, v10.6.0 and v11.0.3 are the
authority. The node stops at the upgrade to v12.

The other commands are tools for tests: an ABCI++ application over stdio or
loopback TCP, offline checks of consensus, evidence and light clients, and
loopback peers and validators with synchronized phases. The smaller executable
has data availability tools and an unsigned simulator.

## Build

Use x86-64 Linux with AVX2. Follow the pinned Rattle repository's
[bootstrap guide](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md).
Set RATTLE_HOME to the rattle subdirectory containing build/rattle.

```sh
(cd "$RATTLE_HOME" && bazel build --output_groups=code //library/{core,os,access,heap,global,alloc,std})
export RATTLE_HOME
./build.sh
python3 -m unittest discover -s tests -v
```

Alternatively, with RATTLE_HOME unset, build.sh uses a compatible rattlec
driver on PATH. The tested driver was the unofficial
[dvelkow preview](https://github.com/dvelkow/rattle-prebuilt) for 3237c149.
No compiler or binary is vendored.

### Fast build and full test run

`build-rustc.sh` builds both executables with rustc in about a minute. It
removes the dialect attribute and the contracts from copies of the sources and
changes nothing else. CI uses this build. It does not replace a build with Rattle.

```sh
export CELESTIA_RS=../celestia-rs        # commit 2da1bf7c, for the oracles
export CELESTIA_RELEASES=../releases     # a newer checkout with v11 recordings
./build-rustc.sh
for script in tests/*oracle.sh; do bash "$script"; done
python3 -m pip install -r tests/requirements.txt
python3 tests/run_all.py
```

`.github/workflows/ci.yml` names the tested commits.

`tests/coverage.sh` builds with counters, runs all tests and prints which
share of the lines ran: 94.0% on 26 December 2026. The largest single gap
is `byzantine.rt`, the attacker of `tests/byzantine.py`, which has a CI job of
its own. `tests/coverage_report.py --lines ledger target/coverage/*.lcov`
prints the lines of one module that no test runs. The counted build is slow.
On it, `start_snapshot.py` can reach its time limit.

## Proofs

`prove.sh` asks Rattle for a verdict on the sources. It needs a Rattle
checkout, as the build does, and Bazel. CI does not run it.

```sh
RATTLE_HOME=../rattle/rattle ./prove.sh                  # the contracts, a minute
RATTLE_HOME=../rattle/rattle ./prove.sh core tools node  # all, 30 GB of memory
```

All code of both executables is proved memory safe: no access out of bounds,
use after free or data race, for any input.

Both executables also never panic. `#![never_panics]` in `main.rt` and in
`signed.rt` makes that the rule for each function, with no exceptions. It holds
for the application, the consensus, the networking, the RPC servers, and the
simulators and test tools. So no transaction, block, vote, packet, request or
stored record can stop a node with a bad index, an overflow or a failed
`unwrap`. The rule does not cover running out of stack or memory, and it assumes
that the foreign functions do not panic.

A proof cannot follow a call through `dyn` or a function pointer. `hosts.rt` has
an enum for each interface of the consensus core instead. Rattle allows
`#[cfg(test)]` on whole items only, so a line that only a test needs starts with
`//test:`, and `rust-source.sh` makes code from it for the unit tests.

A few checks stop the process on purpose, through `halt` in `halt.rt`. Examples
are a node of the state tree that is missing or released twice, a tree that is
too large, a copy to a place that is too small, and a clock that the kernel
refuses to read. To go on after one of these could give a wrong state. For
`iavl.rt` the proofs say when they cannot happen. For the others no proof says it.

`table::at` and the functions beside it give a default value for a place that
does not exist. They are for tables whose size is known. A wrong use would give
a wrong value and not a panic, and only the tests against Go can find it.

458 modules have contracts too. Their functions do what `specs/` says.
Those also never panic and always return. In `iavl.rt` most of them return only
for a good tree, as its row says:

| Module | What is proved |
| --- | --- |
| `varint.rt` | Writing and reading a protobuf number follow the format, and reading what was written gives the number back. The size of a number is the length of its encoding. |
| `members.rt` | The change of the validator set. After a change, each address has its new power and its old priority, or stays the same, or is gone. A new member starts at -1.125 times the total power. No address gets a second place, and the total power stays below the limit. |
| `rank.rt` | The order of the validators: the most power first, then the lowest address. This is a total order, and the sort keeps every member. The active set of the staking module is the first `max_validators` of the candidates that have power, in this order. |
| `header.rt` | The hash of a block header is the Merkle root over its fields, in the encoding of Go. Two headers with one hash have the same fields, or they show two different messages with one SHA-256 hash (`one_header` in `proofs/Header.antt`). |
| `roster.rt` | The hash of a validator set is the Merkle root over its keys and powers, in the encoding of Go. Two sets with one hash have the same keys and powers in the same order, or they show two different messages with one SHA-256 hash (`one_roster` in `proofs/Roster.antt`). So the hash in a header names one set. |
| `keys.rt` | The hash of a validator set that a header can name. A set is accepted only when each validator has the address of its Ed25519 or secp256k1 key and some power, no two have one address, the total is not above the limit, and the proposer is one of them. The hash is then the one of `roster.rt` over these keys and powers. That a secp256k1 key gives its address is a property of the Rust library and is tested only. |
| `tip.rt` | The header that can follow the state of the chain. A header is accepted exactly when it has the height, the chain, the last block, the app hash, the results, the two sets of validators and the parameters of the state, and a later time (the first block can have the time of the genesis). So each accepted header names the one before it, and its validators are the ones that the header before announced (`linked` in `proofs/Tip.antt`). That the caller reads these fields from the header, and that it gives the hash and the results of the block it executed, is tested only. |
| `fault.rt` | Evidence is too old only when both its limits have passed. A double vote has two different blocks with one kind, height and round. A key that signs only with permits never makes such a pair (`honest` in `proofs/Fault.antt`), so its votes cannot be evidence of a double vote. |
| `pace.rt` | The height, the round and the step of the consensus. They only go forward, and a commit ends its height. The fields are private, so no other code can change them. |
| `choice.rt` | What a validator votes for. The consensus can sign only a `Choice`, and only this module makes one. Each choice keeps the rules of the lock. |
| `median.rt` | The time of a block is the weighted median of the times in the last commit, with the rule of app versions 9 to 11. It is between the times of two good validators as long as the others have less than half of the power (`between` in `proofs/Median.antt`). |
| `poll.rt` | An upgrade starts at five sixths of the power, and no two versions can both have it (`one_upgrade` in `proofs/Poll.antt`). The outcome of a governance vote follows from its quorum, veto and majority. The count of the votes of each delegator is tested only. |
| `fee.rt` | The least fee is the exact price of the gas, rounded up. A charge gives the exact sum, and no charge follows one that went above the limit. The cost of a range of deletions is the one of the deletions one by one. The gas of a read or a write of the store is exact, up to the largest number. |
| `window.rt` | The window of missed blocks that decides about jail. A new block changes only its own bit, and the counter stays the number of missed blocks in the window. The penalty, the least number of blocks to sign and the end of the jail time are exact. |
| `reader.rt` | The fields of a protobuf message. Each field has the tag and the value that the bytes give, in order. When the reader accepts the encoding of some numbers and byte strings, it gives exactly these fields (`parsed` in `proofs/Reader.antt`). Of two fields with one tag, the last one counts. The reader stops for all bytes, and gives no more fields than bytes. What it skips in a group, and that it accepts each good message, is tested only. |
| `wire.rt` | The bytes of each writer are exact: a number, a field of bytes, and a transaction with the places of its blobs. A matcher accepts when the wanted bytes are next and only then, and that is so for a field of pieces and for a blob of a BlobTx. A blob that is read passes the check of `shares.rt`. The reader of an `IndexWrapper` gives the last field 1 and 3 and each field 2 of the bytes. The hex reader gives the bytes of the digits or refuses, and it gives back what the upper-case writer wrote (`hex_round_trip` in `proofs/Wire.antt`). The two error texts of Go for a bad hex text are exact. What the reader of an `IndexWrapper` skips in another field is tested only. |
| `proto.rt` | The bytes of a field of bytes and of a number field are exact. A decoded message has the fields that `reader.rt` proves, and not more than the limit. The last field with a tag gives a number or bytes, all fields with a tag give a repeated field, and a removed or replaced field leaves the others in order. Repeated numbers are the plain ones and all of each packed field, in order. The checks of tags, of unknown fields and of the last message of a `oneof` are the ones of `specs/Proto.antt`. |
| `rules.rt` | More than two thirds of the voting power is a quorum. A tree splits at the largest power of two below its size. The signing rule never allows two different documents for one height, round and step, over any number of signatures. The share count of a blob is the least one that holds its bytes. A light client's trust level is from one third to one, with the 64-bit product of Go. A step down a Merkle tree keeps the leaf inside the part it enters, and that part has fewer leaves. |
| `times.rt` | The bytes of a time are the seconds and the nanoseconds of protobuf, also before 1970. Reading what was written gives the time back (`proofs/Times.antt`). |
| `ticker.rt` | Only a timeout of a later height, round or step replaces the deadline, and a deadline fires once. A duration that is read has one sign and fits in 64 bits. Reading what was written gives the timeout back. |
| `messages.rt` | The bytes of votes, proposals, block IDs and parts are exactly the protobuf fields of CometBFT. A message of a peer passes the rules of `ValidateBasic`. Reading what was written gives the same vote, proposal, block ID or part (`proofs/Messages.antt`). |
| `parts.rt` | A block part is kept only when its slot was empty, its size is right and its Merkle proof leads from its place to the root. The parts of a block that is cut are the block again. |
| `bft_packet.rt` | The bytes of each packet of the consensus channels are exact. A packet that is accepted has the values of its last field, and its heights, steps, hashes and bit arrays are inside the limits of Go. All packets without a proposal, a part or a vote keep their values when their bytes are read again; a bit array keeps its size and its bits. |
| `pledge.rt` | What a Fibre payment promise costs, and the exact bytes that its owner signs. |
| `loose.rt` | A field of a protobuf message is read as Go's generated code reads it: a long number loses its high bits, and a group is skipped up to its own end. |
| `clean.rt` | A commit, evidence, vote, proposal or packet that is accepted gives the bytes that Go writes after it read the same message. The specification lists the fields of each message. That a message is refused only for a good reason is tested only. |
| `canon.rt` | A block that is accepted gives the bytes that Go writes after it read the same block. A block whose data already has these bytes is kept without a copy: equal length means equal bytes when each field is in order and has its shortest form. |
| `plan.rt` | A block with exactly given transactions has all of them in the square, in the order of Go: the ordinary ones, the blob payments, the Fibre payments. The blobs are in the order of their namespaces, each at a multiple of its width, and no two share a cell. Each payment has the places of its blobs. When a proposal leaves a transaction out, it did not fit. That a transaction with blobs is recognised as one is tested only. |
| `follow.rt` | A block that opens is for this chain, height and validator set, passes the checks of Go, and has the only bytes that Go writes for it. In block sync, the next block has the commit for the block ID that its header names, and an extended commit is there exactly when vote extensions are active. A block names the one before it and has the median time of its last commit. The signatures are checked by the callers. |
| `unpack.rt` | The transactions that come out of a data square give exactly this square again. A transaction is in the shares from the one with its first byte to the one with its last byte, in the lane for its kind. |
| `share_proof.rt` | A proof for shares has, for each row, the hashes of the largest subtrees beside the range, from left to right, and a path from the root of the row to the data root. A proof for a data root leads to the root of all of them. |
| `txproof.rt` | The list of transactions and the list of results give one proof for each entry. A transaction is accepted only when its hash leads to the expected root. A list that is larger than the request allows holds the error text of Go. |
| `aunts.rt` | Each part of a list gets a Merkle proof that leads from its place to the root of the list, and the root is the one of RFC 6962. |
| `wrapped.rt` | The hash of a transaction covers the transaction inside an `IndexWrapper` or a `BlobTx`, read field by field as the decoders of Go do, or all its bytes when it has no such wrapper. |
| `forms.rt` | A vote or a proposal has nothing wrong exactly when the rules of `ValidateBasic` hold. |
| `blocks.rt` | A block that is accepted is inside the limits and has a valid header. The header has the hashes of the last commit, of the transactions or the data root, and of the evidence, and each item of evidence has the form that Go accepts. The ID of a block has the hash of its header and the root of its parts. Only one encoding of a block is accepted. |
| `exhibits.rt` | Evidence in the pool has the height and the hash that Go gives it. Its record in the file has a length, a checksum and all its fields. The application learns of each validator that the evidence names. |
| `stage.rt` | A new height keeps nothing of the last one. A new round keeps the lock and the last valid block. A precommit for a block and a lock on it need more than two thirds of the prevotes. The decided block has more than two thirds of the precommits, and no later round starts after it. |
| `succession.rt` | A block changes the state as Go does: its validator updates act two heights later, and new parameters act one height later. The next header must fit the last state, and its last commit must have the votes of the last validators. The time of a block is the weighted median of the last votes. |
| `electors.rt` | A validator set that consensus accepts has valid members with power, its proposer is one of them, and the count of its votes has their powers. The set after some rounds is the one that Go gives. |
| `census.rt` | A block that passes the check has at most the allowed number of transactions and signatures. The counts inside evidence stay below their limits. |
| `checked.rt` | A vote whose signature was checked. `ballots.rt` counts no other vote, and only this module makes one, from the exact bytes that the signature must cover. So whoever counts for a block has a signed vote for it, of this height, round and kind (`signed` in `proofs/Checked.antt`). That the caller gives the true result of the signature check is tested only. |
| `ballots.rt` | The votes of one round, block by block. A validator counts at most once for a block, and only for a block that it voted for. A block has the majority as soon as its voters have more than two thirds of the power, and the majority never changes. |
| `vote_board.rt` | The votes themselves, next to the count of `ballots.rt`. A vote that counts is in the list of its block, and no other list changes. Each validator has one vote to show; it changes only to a new vote for the same block or to a vote for the block that won. After a block wins, all votes that count for it are the ones to show, so the commit has more than two thirds of the power (`commits` in `proofs/VoteBoard.antt`). The number of blocks grows only with a claim or with the first vote of a validator. |
| `vote_box.rt` | One vote set of the consensus. Only a vote for its height, round and type, from the validator with that index and address, goes to the check of its signature, and a second vote for the same block does not. The set tracks at most 1000 blocks more than it has validators. The commit has one entry for each validator: a vote for the block that won or for nil, else absent. |
| `peer_limits.rt`, `peer_maps.rt` | What a peer can make a height remember: one claim for each vote set, and two rounds above the current one. Both stop at 1000 peers. |
| `raw_votes.rt` | The encoded votes that `vote_set.rt` counts, with the rules of `vote_board.rt` and the encoded ID of each block. |
| `meter.rt` | The gas meter of a transaction. The used gas is the exact sum of the charges up to and with the first one above the limit, so it stops where Go stops. It never goes down and never wraps. The costs of each access to a store are the ones of the SDK. |
| `peer_news.rt` | What each message of a peer says, and what the node then knows of that peer. An accepted message has one body, and its heights, sizes, hashes and times are inside the limits of Go. Each kind of message changes only the fields that it names, a message that gives an error changes nothing, and only a proposal, a part or a vote goes to consensus. |
| `peer_round.rt` | What a node knows of the consensus of a peer. The peer never goes back to an earlier step, a new round starts without votes, and a vote counts only at its own height, round and type. |
| `wants.rt` | The parts of a block that a peer has and asks for. A read message has no negative height, at most 4098 parts, and hashes of 32 bytes. |
| `event.rt` | The events and responses of transactions and blocks have the bytes of the SDK: a kind, its attributes in order, and the message index or the block phase at the end. A result keeps every event in order. A settlement can also report the burn of an empty amount. Events that are copied from another result lose only the index or phase attribute. An exec names its module only if no event of its messages has one. The mapping of a few messages in `events.rt` is tested only. |
| `block_news.rt` | A block starts with the events of its new tokens and of its fees: the coins come into being at the mint module and go to the fee collector, and each fee that is not zero goes to the distribution module, in the order of the denominations. The result of a transaction keeps the fields of its messages and puts the gas limit, the events of the authorization and the signers in their places. |
| `notices.rt` | The events of new parameters, of the withdrawals and the pruned payments of Fibre, and of burnt tokens, with their exact bytes (`specs/Notices.antt`). The names that are JSON texts come from the caller. That `events.rt` gives the right ones is tested only. |
| `remit.rt` | The gas of a transfer: the lengths that the bank reads and writes for each coin, in its order. An account keeps at least its locked part (`specs/Remit.antt`). |
| `admit.rt` | The checks of a transaction that need no store: the coins of the fee, the search for utia, the size of the record of a signer, and the shares that the blobs need (`specs/Admit.antt`). That `gas.rt` refuses a transaction on their result is tested only. |
| `intake.rt` | What a peer sends on a connection. A length has five bytes at most and is never above its limit. A packet has the fields that its bytes give. A complete message has all bytes of its packets, and a channel never keeps more bytes than the limit of its message and its own capacity (`specs/Intake.antt`). The sockets, the threads and the rates of `mconn.rt` are tested only. |
| `round_state.rt` | What a node keeps in one round of a small group: offers, certificates and proofs, and the orders and steps of a round (`specs/RoundState.antt`). |
| `reach.rt` | Where a node gets its next block (`specs/Reach.antt`). |
| `ties.rt` | The connections of a node (`specs/Ties.antt`). |
| `talk.rt` | What a WebSocket connection does with each frame of its client (`specs/Talk.antt`). |
| `journal_rows.rt` | What the journal of a node records (`specs/JournalRows.antt`). |
| `state_log.rt` | The records of a state file, and how far a checkpoint is (`specs/StateLog.antt`). |
| `shelf_index.rt` | The snapshots that a node has (`specs/ShelfIndex.antt`). |
| `block_spans.rt` | Where each block is in the files of the block store (`specs/BlockSpans.antt`). |
| `trace_rows.rt` | Events of the consensus packets in a trace, and the step that a vote shows (`specs/TraceRows.antt`). |
| `shelves.rt` | The addresses in the book of a node and their buckets (`specs/Shelves.antt`). |
| `sync_rows.rt` | What a peer says in block sync and state sync (`specs/SyncRows.antt`). |
| `memory_rows.rt` | The messages of the executor in memory that the tests use (`specs/MemoryRows.antt`). |
| `log_rows.rt` | The sizes of the files of the consensus write-ahead log (`specs/LogRows.antt`). |
| `clocks.rt` | Pings, limits of the rate and the end of a peer connection (`specs/Clocks.antt`). |
| `inbox_rows.rt` | What waits for the consensus thread (`specs/InboxRows.antt`). |
| `pex_rows.rt` | The rules and the texts of the address book (`specs/PexRows.antt`). |
| `head_rows.rt` | The lines at the start of an HTTP message (`specs/HeadRows.antt`). |
| `sign_rows.rt` | The messages between a node and the signer of its votes (`specs/SignRows.antt`). |
| `lossy.rt` | Bytes as text, with a mark for bad bytes (`specs/Lossy.antt`). |
| `link_rows.rt` | What two nodes tell each other when they connect (`specs/LinkRows.antt`). |
| `disk_rows.rt` | The names and the heads of the files of a node (`specs/DiskRows.antt`). |
| `image_rows.rt` | The checks of a snapshot while a node reads it (`specs/ImageRows.antt`). |
| `round_rows.rt` | The messages between validators with fixed links (`specs/RoundRows.antt`). |
| `dialing.rt` | When to dial a peer, and what a failure means (`specs/Dialing.antt`). |
| `home_rows.rt` | The small files of a node: the ID and the key file, the checkpoint of a state sync, and the trust period with its units (`specs/HomeRows.antt`). |
| `http_rows.rt` | The text of HTTP for the RPC server: the status, the head of an answer, the size of a chunk, and the address with the fields of a form. The sockets and the headers of a request are tested only (`specs/HttpRows.antt`). |
| `frames.rt` | The frames of a WebSocket: the head, the sizes, the mask, the order of the frames of a message, and the codes that close a connection. The sockets and the upgrade are tested only (`specs/Frames.antt`). |
| `wal_rows.rt` | The events of the consensus write-ahead log: the fields of each kind, and the kind that the reader finds. The files of the log and the fast checksum are tested only (`specs/WalRows.antt`). |
| `peer_rows.rt` | The state of a peer as a message, and the way of a message on a consensus channel. A message that is refused, or that comes on a wrong channel, changes nothing (`specs/PeerRows.antt`). |
| `peer_facts.rt` | What a peer says about itself: the first wrong fact in the order of Go, whether two nodes have the same block protocol, network and a common channel, and the cut of a long list of addresses. The check of the listen address is tested only (`specs/PeerFacts.antt`). |
| `block_rows.rt` | The rows of the block store: the keys, the metadata of a block, the result of a transaction for the index, and the first and last height. A status is good only when its first height is not above the last one and both are zero or neither is. The store itself is tested only (`specs/BlockRows.antt`). |
| `outgoing.rt` | The messages that wait for a peer. A queue takes a message only while it has room, its packets have the bytes of the first message in order, and the channel with the least recent traffic for its priority sends next (`specs/Outgoing.antt`). This choice compares exact products, where Go compares ratios in `float32`, so it can differ when two ratios are almost equal. The sockets and the threads of `mconn.rt` are tested only. |
| `peer_pace.rt` | The limits of the peers: the bytes of a sample of a connection, the time before a lost peer is dialed again, and the places of addresses in the book. One source of addresses reaches at most 32 of the 256 new buckets, and one group at most 4 of the 64 old ones. An answer with addresses has the most records that fit. The book itself is tested only (`specs/PeerPace.antt`). |
| `snapshot_sums.rt` | The hashes of a snapshot and the heights that have one. The metadata has the hash of each chunk and of the whole stream, and only the last chunk can be short. A good offer has one hash of 32 bytes for each of at most 1024 chunks. The compression and the files are tested only (`specs/SnapshotSums.antt`). |
| `stored.rt` | The records that a node writes to its own disk: the versions and the checkpoints of the state, the journal, the last signature of a validator, the log of its signer and the marks of its snapshots. Each record has exact bytes. An accepted record of the journal ends with a hash that covers all records before it, and the state of a validator counts only for its own chain and key. The files are tested only (`specs/Stored.antt`). |
| `sync_wire.rt` | The messages of block sync and of state sync. Each message has the bytes of Go. A request for a chunk is refused exactly when its height is zero or a number has more than 32 bits. An answer has either a chunk or the note that it is missing. The reactors that send them are tested only (`specs/SyncWire.antt`). |
| `govern.rt` | The governance of the chain. The parts of a vote are together exactly one, and no option comes twice. A delegator who votes takes the shares away from the vote of the validator, and only bonded validators count. The quorum, the veto and the threshold decide as in `poll.rt`, with the own threshold of an expedited proposal. With more validators than the limit of staking, those with the most power count, in the order of the staking module. A vote moves the four counts by its power, except for two units of rounding (`whole_vote` in `proofs/Govern.antt`). At the end of a proposal, the refunds, the burned coins and the charge are together the deposits, for each coin (`settled`). The end of a period is the exact sum of two times, and each record has the bytes of the SDK. `gov.rt` reads and writes the stores, moves the coins and runs the messages. That part is tested only. |
| `halves.rt` | The parts of a proposed block and of its parity that a node has. A part counts as held only if its bytes are here, so a node never offers or counts a part that it cannot send. A part of the block needs a proof to the root of the header. Parity that does not belong to the block is dropped and does not come back. A peer gets each part three times at most, and never more parts than it can use. The requests to the peers in `prop_state.rt` are tested only. |
| `part_wire.rt` | One part of a proposed block, or of its parity, from a peer. A read part has no negative height, at most 65536 bytes, and the hash of its own bytes. A proof, if there is one, names that hash and has at most 100 hashes of 32 bytes. |
| `prop_compact.rt` | A compact block: the proposal, the places of the transactions and one hash for each part. No two transactions share a byte. The hashes of the parts must lead to the root of the proposal and to the root of the parity. |
| `durations.rt` | Durations in nanoseconds: the text of each one is the one that Go writes. Two durations are compared by their seconds in binary64, as Go does it, so long ones that round to the same number are equal. |
| `gov_params.rt` | The parameters of governance that a vote may set. Accepted ones have sorted deposits of good coins with an expedited deposit that is larger in some coin, periods above zero with a shorter expedited one, and shares of the votes from zero to one. The destination is empty or an account. |
| `actions.rt` | The names of the messages, and which module runs each one. Each check is true exactly for the names in its list: the messages of governance, staking, rewards, grants, signals and the circuit breaker, and the ones that only a passed proposal can hold. An old proposal goes to the module of the first row with its name. |
| `block_params.rt` | The parameters of the consensus. The state has each part that the genesis gives, and always the version. New limits are accepted only when they follow the rules of CometBFT: the size of a block, the age and the size of evidence, and the types of the keys. The first height with vote extensions can only move while it is in the future, to another height in the future. From version 10 a vote cannot change the gas of a block. |
| `coin_lists.rt` | Lists of coins. A genesis file lists good denominations in rising order, with amounts above zero, and they are those of the items of the JSON list. A decimal number has at most 18 places, and its value is exact. A record of rewards splits into whole coins and the rest, and nothing is lost. The deposit of a proposal is enough when `govern.rt` says so, and always without a minimum. |
| `records.rt` | The keys of votes, powers, balances, evidence, slashes and rewards, and some small records. Each one has the layout of the Cosmos SDK. The plan of an upgrade is accepted only with a name, a height above zero, no time and no state of a client. |
| `replies.rt` | Small answers of the application. An error has its code, its code space, its text and its gas in the fields of ABCI. A reason of the SDK has the code of the SDK. A header has its height and time. Every timeout except zero is written in its own field. |
| `gov_legacy.rt` | The replies of governance in the form of v1beta1. Parameters and weights are whole numbers of 10^-18, a proposal has its old content, and a time that is not there is the first one of Go. |
| `app_rules.rt` | Small rules of the application. A bad page has the error of its keeper, each decided block has the votes of all its parts, and the node keeps blocks from a height that the snapshots can need. |
| `remarks.rt` | The texts of some events and errors: the permissions of the circuit breaker, a wrong option of a vote, an error in an inner message, the plan of an upgrade, and a sign mode. Each contract has the exact text. |
| `requests.rt` | Checks of requests. A transaction has gas for each message, a message has one query, and a query of staking has the addresses that its method needs. |
| `provider_host.rt` | The hosts of providers. A good host has a name without brackets and a port from 1 to 65535. The record of a jailed validator goes away a week after the time of its unbonding. |
| `chain_record.rt` | What the executor reads in the stored chain state: the sets, the limits and the timeouts, and the point that the pool of the evidence needs. A commit with extensions gives the plain commit and the list of the extensions. |
| `gov_coins.rt` | The coins of deposits. The record of a deposit has the sum of each denomination. A share is the product toward zero. The text has each amount with its name, and commas between them. Governance takes a deposit only if the minimum names each of its coins. |
| `precheck.rt` | Checks that need no state. A query of an account or a balance gets the bytes of a good address, and names a good denomination. An old proposal always fails, with the code of its first fault. The parameters of staking have a time, counts above zero and a rate from 0 to 1. A failed simulation has its text in the form of its caller. |
| `gov_start.rt` | The governance records of a genesis file. An open proposal waits in the queue of its period, and one without a deadline is refused. The records have the bytes of the SDK, and fields that are absent stay absent. The sum of all deposits is exact for each coin; the account of the module must hold it. `gov_import.rt` reads the file and compares the balance. That part is tested only. |
| `lock.rt` | The lock of a validator moves only with a majority that `ballots.rt` counted, and each change follows the rules in `specs/Agreement.antt`. No two nodes commit different blocks at one height, in any two rounds and after restarts, when the validators that break the rules have at most one third of the power (`no_fork` in `proofs/Lock.antt`). |
| `voting.rt` | Our own votes and proposals. The signer gets a vote that says what the `Choice` says. We send only an answer that agrees with it in all but the time and the signatures, so a precommit for a block has two thirds of the prevotes of its round behind it. A precommit for a block has a signature for its extension when extensions are enabled, and no other vote has one. |
| `outbox.rt` | The queues of the consensus. Our own messages leave in order, and only after the log has them. The messages of each peer, and those that wait during a delayed precommit, leave in order too, and their number and bytes have a bound. The write to the log is outside of the proof. |
| `turns.rt` | When the consensus goes on: the next height, the wait after a commit and before a precommit, when an empty block is necessary, and which votes have an extension to check. |
| `gossip.rt` | What a peer needs from us. A peer gets the votes of its own height only, in the order of Go, and we ask it only about rounds that it told us. |
| `tx_pool.rt` | The transactions that wait for a block. The sums of the bytes and of the transactions are exact after each change, and both limits hold, the one on the number too. A key waits once, in the group of its owner. The groups stand in the order of their priority and then of their arrival, and the transactions of a group in the order of their sequence. Only transactions of other groups with a lower priority make room for a new one. A block gets only transactions that wait. That the victims are as few as possible is tested only. |
| `recent.rt` | The results of the last transactions that were refused or that left. The newest ones stay, and their number has a limit. |
| `prop_room.rt` | What one peer can make the block propagation remember. It is at most 24 proposals of 8 MiB together that wait for a check, 16 heights with 32 rounds each, and 20,000 offers of parts. A waiting proposal never takes the place of one with a lower height. |
| `prop_block.rt` | A block that the block propagation collects. A part of the block is kept only if its proof leads to the root of the header that was proposed, and only once. A block is complete only if each of its parts is here. |
| `prop_rounds.rt` | The blocks that the block propagation collects, by height and round. A height has at most 16 blocks. A round has one proposed block, and a second one is refused. |
| `outcome_json.rt` | The JSON form of a simulation: the gas, the events, and the answer to each message with the fields of its type. Each part has the exact text, and the lists keep their order. |
| `keeper_params.rt` | The parameters that a vote sets for accounts, rewards, penalties and the least gas price. An accepted record has the fields of the message in the layout of the SDK, and each share in it is from zero to one. The texts of the refusals are tested only. |
| `query_fault.rt` | The errors of the queries that come from another chain. The end of the reason gives the code, and the answer leaves that end out when it is one of the three common ones. |
| `state_edit.rt` | Changes of records during an upgrade. One field gets its new value, and the others stay as they are and in their order. A commission goes up to the new minimum only when it is below it. |
| `account_import.rt` | The records that a genesis file gives for accounts with a schedule, public keys, the metadata of denominations and the parameters of staking. Each record has the values of the file, in its order. |
| `gov_contents.rt` | Why governance refuses the content of an old proposal or the metadata of a new one. Content passes only with a title, a text, and a good plan, list of changes or client state for its type. |
| `blob_payment.rt` | What a transaction with blobs agrees with. Its gas is the largest one that a message needs, and each blob has the namespace, version, size and signer that the payment says. |
| `cat_rules.rt` | The messages and the decisions of the CAT mempool. A key has 32 bytes and a signer 1 to 64. Announced transactions are requested only when they follow without a gap, at most 30 ahead. At most 19 peers get an announcement. |
| `ibc_reports.rt` | More events of IBC messages: new clients and channels, and transfers of tokens. |
| `upgrade_moves.rt` | The steps of a channel upgrade that need no store, and the words of a refusal. |
| `channel_moves.rt` | The steps of the handshakes for connections and channels that need no store, and the words of a refusal. |
| `client_moves.rt` | What the messages of the IBC clients do with a client, and the words of a refusal. |
| `hyper_views.rt` | What queries show of the stores of Hyperlane, and the records and texts of the module that checks zero-knowledge proofs |
| `hyper_genesis.rt` | The records of Hyperlane that a genesis file gives as JSON |
| `hyper_fees.rt` | The numbers of Hyperlane: amounts, the price of gas on the other chain, the limits of fees, and collateral |
| `ibc_faults.rt` | The errors about IBC packets, channels and proofs, in the words of ibc-go |
| `ibc_packets.rt` | Records of IBC: packets and transfers that the chain sends, and what it keeps of a packet that it forwards |
| `hyper_moves.rt` | what the messages of Hyperlane and Warp change |
| `ibc_upgrades.rt` | the records and the rules of an IBC channel upgrade |
| `ibc_events.rt` | the events of IBC messages, with the names and the order of ibc-go |
| `ibc_ends.rt` | the decisions of the IBC handlers that need no store: the ends of connections and channels, and the next states of light clients |
| `ibc_keys.rt` | the keys of the IBC store that have a name or a path in them |
| `inclusion_rules.rt` | The checks and the answers of the queries for an inclusion proof. |
| `ica_rules.rt` | The values in the JSON of interchain accounts that have a form of their own: hex addresses, zones, times, and values that are absent. |
| `query_rules.rt` | The checks of the fields of a query before a module sees it: hex, addresses, domains, and the texts of their errors. |
| `query_checks.rt` | Which checks a query gets before a module sees it, and the texts of the checks of Hyperlane, Fibre and the forwarding module. |
| `query_routes.rt` | How the application reads the path of a query: the service that answers it, the store that has the data, and the heights that it can use. |
| `node_rules.rt` | What the node services of the SDK answer to a request, without a client for the RPC server. |
| `authority_rules.rt` | Which messages only the governance module can send, and what each module says to another signer. |
| `tx_rules.rt` | The decisions of the application about a transaction in a check, a proposal and a block. |
| `flow_rules.rt` | The decisions of the application about the genesis, a block and a snapshot, and what the node says about a failure. |
| `option_rules.rt` | Which options of a node cannot stand together. |
| `ibc_forms.rt` | Smaller rules of IBC: the packet of a refund, the metadata of interchain accounts and of forwards, and texts for answers. |
| `promise_rules.rt` | The checks of the messages that pay for a Fibre blob, and of the promise inside them. |
| `ism_routes.rt` | The routes of an ISM of Hyperlane: how they are read, found, changed and written. |
| `hyper_rules.rt` | The rules of Hyperlane and Warp that need no store: the names of the messages, their signers, the identifiers, the address that forwards to another chain, and the records. |
| `proof_ops.rt` | The parts of an ICS-23 proof, and the steps from the leaf of a store to the root of the tree of all stores. |
| `zk_rules.rt` | The checks of the messages of the module zkism: the form of a verifying key, the sizes of a proof and of its public values. Also how the public values are read. |
| `ibc_denoms.rt` | The denominations of coins from other chains: their traces, their names on this chain and what the bank module says of them. Also the checks of a transfer and of the amount in a packet. |
| `ibc_records.rt` | The records of IBC and their keys: clients, connections, channels, packet commitments, what a solo machine signs, and the choice of a connection version. |
| `ibc_basic.rt` | The checks of IBC messages before their fees are paid: packets, channels, upgrades of channels, connections, interchain accounts and Tendermint clients. A message that passes has all that `specs/IbcBasic.antt` says of it. |
| `ibc_ids.rt` | The checks of the names in an IBC message: identifiers, client and chain names, versions, and the order and the connection of a channel. Each error has the code and the codespace of ibc-go. |
| `ibc_urls.rt` | The names of the IBC messages (ICS-2, 3, 4, 20 and 27). Each name has one field with its signer. |
| `cat_requests.rt` | The requests and the waiting messages of the CAT mempool. A peer owes at most 30 transactions, answers each request once, and has at most 1000 messages in its queue. |
| `pool_book.rt` | The transactions of the local pool, and the last ones that were refused or let go. A transaction is in one place. A block takes its transactions and the ones that waited too long. Peers get only the new transactions whose signer has 1 to 64 bytes. |
| `evidence_table.rt` | The evidence that waits for a block, and the evidence in blocks. At most 10,000 items with 32 MiB wait, and the number of bytes is exact. Evidence in a block never waits again. What is expired is forgotten, and nothing else. A proposal gets the first items that fit its limit. |
| `vote_rounds.rt` | The vote sets of one height, by round and type. Each set has the height, the round and the type of its place, and its round is open, so peers cannot make more sets than they can open rounds. A vote changes only its own set. The majority round is the latest one that has a prevote majority. |
| `vote_sets.rt` | The steps around the check of a vote. Only a vote from the validator with its index and address, and that the set does not have, goes to the check. The claim that the signature must cover has the validator, the block, the type, the height and the round of the vote. A vote that is refused changes no set. |
| `prop_steps.rt` | Small decisions of the block propagation: the next task, the parts to ask for, and our own proposal |
| `escrow_texts.rt` | The texts for what an escrow account refuses, and how a payment divides the account |
| `evidence_ledger.rt` | What the evidence pool knows: its table, the state of the chain, and the reports that wait for a block |
| `light_texts.rt` | The texts and the codes of ibc-go for a header or a misbehaviour that a client refuses |
| `moves.rt` | What the consensus state machine does next, from the votes, the lock, the proposal and the step |
| `light_trust.rt` | The first header that a light client trusts, and its steps to a later height |
| `compact_text.rt` | The pieces of the compact text of a message: quoted bytes, labels, numbers and the names of enums |
| `form_words.rt` | The words of Go for what is wrong with a vote or a proposal, and the vote as a commit has it |
| `promise_times.rt` | The parameters of Fibre, and the times that they give: when a promise is too old, too early or expired, and when a withdrawal is ready |
| `escrow.rt` | The records of Fibre in the store: the accounts of escrow, the withdrawals and the paid promises, with their keys and amounts |
| `plans.rt` | Small decisions of `bft_state.rt`: what a timeout or a transaction starts, which vote proves a lock, which parts are missing, and what to do about a refused vote |
| `cat_sources.rt` | What the small node asks of its peers (`cat.rt`): the 15 peers with the highest scores get an announcement, one connection at a time asks for a transaction, and each message is as the contract says |
| `evidence_asks.rt` | the records of the evidence pool, and what it asks and says about evidence |
| `vote_entries.rt` | the names of blocks and the entries of a commit in the vote sets of the tools |
| `assembly.rt` | the parts of a block that the tools put together, and the parts that the pieces of a block cover |
| `pool_answers.rt` | the answers of the local pool, and what the application says of a transaction |
| `vote_view.rt` | The votes that the node shows to its peers. Each vote and each bit is the one of the vote set or of the stored commit. A random choice gives a part or a vote that the peer lacks. The node keeps stored commits and blocks for only a few heights. |
| `peer_lines.rt` | The messages that wait for the consensus, in one line for each sender. The line whose turn it is gives its first message, and then it waits for the other lines. A message goes to the end of its own line and changes no other line. |
| `guard.rt` | The guard of the validator key. It gives a permit for each vote and proposal, and a key that signs only with permits never signs two documents for one height, round and step. The signer cannot sign a vote or a proposal without a permit, because only this module can make one. |
| `tally.rt` | A count of votes is the total power of the validators in it, each counted once. It never overflows. |
| `signers.rt` | The signers of a commit, for the light client and for each commit that the node checks. An accepted commit has members with more than the needed power, each counted once and each with a signature that was found valid. When at most a third of the power is bad, a commit at a trust level of one third or more has a signer that is not bad, and two commits with two thirds of one set share one. |
| `rotation.rt` | The proposer of each round. Every validator gains its power, the one with the highest priority wins, with ties to the lower address, and the winner pays the total power. So a round changes no sum of priorities, unless a priority reaches the end of an `i64`. The scaling and the centering of the priorities before it are the ones of Go. |
| `proposer.rt` | The validator set from block to block. An election centers the priorities and then does the asked number of rounds, and the winner of the last one is the proposer. The updates of a block are taken together or not at all, and the new set is centered and in the order of `rank.rt`. The last commit is accepted only with one vote for each member, with its address and power, and with more than two thirds of the power behind the block. |
| `commits.rt` | Which votes, proposals and commits a node accepts, and what each signature in a commit covers. A commit counts only when members with more than the needed power each have a valid signature over the precommit for its block, and no member counts twice; `consensus.rt` checks the signatures themselves. |
| `heads.rt` | Which headers are taken. A header is good only when it passes the checks of `ValidateBasic` in Go, and a light client takes one only when it has the hash, height, time and validators that the trusted header allows; `light_verify.rt` then counts the signatures. |
| `trail.rt` | What a light client reads from its blocks and finds in its store. After a step that was too large, the next height is always above the trusted one and below the one that failed, so the search ends. |
| `witness.rt` | Whom a light client asks for a block. The primary answers first; when it has nothing, the first witness that has the block becomes the primary, and at least one witness must stay. |
| `accuse.rt` | The evidence of an attack on a light client. Everyone who is accused signed the conflicting block, and every member who did so against the rules is accused, in the order of power and address. |
| `link.rt` | One step of a light client. A step ends well only when the new header follows the old one, the commit is for it, and the check outside said yes to signatures with enough power of both validator sets. |
| `walk.rt` | The way of a light client from a block that it trusts to another one, over each height or with jumps. The way that it returns starts at the trusted block and ends at the target, and each block was verified from the one before it. With each answer on the signatures the client is closer to the target or has one witness less, so it ends. That the caller goes on until the end is tested only. |
| `dispute.rt` | What the witnesses of a light client say about a new block. The client accepts the block only when each witness has no block at this height, has the same one, or was dropped after it failed to show a way to its own block (`none_ignored` in `proofs/Dispute.antt`). For each block after the first one, one witness must also have the same block. The evidence that a provider gets is the one for the two blocks that differ. |
| `session.rt` | A light client from its request to its report. It starts with its own blocks only when the last one has the pinned hash or the client goes on from before. If not, the first block has the pinned hash, and its own validators signed it. A block that an operation gives without a verification is one from the store. |
| `basic.rt` | The stateless checks of a header, or of two headers that disagree, that a client of another chain gets. An accepted header has a commit for its hash, valid validators with the hash that it names, and a height above the trusted one. The revision is the number after the last dash of the chain name. |
| `client_votes.rt` | The count of the signers of a commit for a client of another chain. A commit counts only when validators with the needed power signed it. Each of them counts once, with a valid signature for the block of the commit. |
| `client_rules.rt` | The rules that a new header must follow before its signers count. The trusted validators are the ones that the client stores, the trust did not end, and the header is for the right chain, later than the trusted state and not too far ahead. |
| `v046_shares.rt` | The shares of a validator in app versions 1 to 3. A delegation, a withdrawal and a slash give the amounts of Go, and what a delegator gets is never more than the shares are worth by its rounding. |
| `v046_purse.rt` | Sums and differences of lists of coins in app versions 1 to 3. For each denomination nothing appears and nothing is lost. |
| `v046_rates.rt` | The commission rates of a validator in app versions 1 to 3. A change is refused in the order of Go: too early, out of the limits, or too large. |
| `v046_liveness.rt` | The count of the missed blocks in app versions 1 to 3, and the reasons why a validator can not leave jail. |
| `v046_records.rt` | The entries of an unbonding or a redelegation in app versions 1 to 3. The entries that end keep their order, and a cancelled amount leaves exactly one entry. |
| `v046_keys.rt` | The store keys with addresses in app versions 1 to 3. |
| `v046_growth.rt` | The inflation and the coins of one block in app versions 1 to 3. |
| `v046_vesting.rt` | The vesting coins of an account in app versions 1 to 3. What it counts as delegated goes up by exactly what it delegates, and never goes down by more than what comes back. |
| `v046_fees.rt` | The parts of the fees and the uses of a reward period in app versions 1 to 3. |
| `v046_tally.rt` | The options of a vote and the limits of a proposal in app versions 1 to 3. |
| `v046_signal.rt` | The power that signals for a version in app versions 2 and 3, and the blocks before the upgrade. |
| `v046_moves.rt` | What stays of a balance after a payment, and of the supply after a burn, in app versions 1 to 3. Locked coins do not pay, and no result is below zero. |
| `v046_allowance.rt` | When a fee allowance ends and when its period starts again in app versions 1 to 3. |
| `v046_gas.rt` | The gas prices of the stores and the gas meter in app versions 1 to 3. |
| `v046_paths.rt` | The parts of a store path of IBC, and the packet that an ordered channel takes next, in app versions 1 to 4. |
| `v046_ends.rt` | The ends of IBC connections and channels of app versions 1 to 3 have exactly the bytes of Go. |
| `v046_owners.rt` | A new owner of a capability goes to its place in the order of the names, and no owner is there twice. A port or channel belongs to the one owner that is not the module `ibc`. The stored owners and indexes are also proved. |
| `v046_policy.rt` | Whether the list of an authorization lets a name pass, and how many names Go looks at, which gives the gas. |
| `v046_escape.rt` | The parts of an IBC proof path are written and read as `url.PathEscape` and `url.PathUnescape` of Go do it. |
| `v046_delay.rt` | When the trust of an IBC client ends, when a connection lets a packet pass, and which times of two headers are a fault, in app versions 1 to 3. |
| `v046_reasons.rt` | The errors of app versions 1 to 3: the registered names, the text in front of them, and that a panic stays as it is. |
| `v046_ibc_keys.rt` | The IBC store keys of app versions 1 to 3, and the two texts and the message of a height. |
| `v046_clients.rt` | The states of the light clients in app versions 1 to 3, the document that a solo machine signs, and the codespace of each old error. |
| `v046_channels.rt` | How a channel of app versions 1 to 3 is read, the end that the other chain must have, the names of the states, and the errors of channels and packets. |
| `v046_lists.rt` | The texts and the bytes of coins in app versions 1 to 3, and the coins that a message can have. |
| `v046_ballots.rt` | The records of a proposal and of a vote in app versions 1 to 3, the keys of x/gov, and the names of its errors. |
| `v046_checks.rt` | The checks of staking messages, the description of a validator, the errors of slashing and distribution, and the records of the bridge in app versions 1 to 3. |
| `v046_words.rt` | Texts that Go makes from parts, and lists of addresses without doubles. |
| `v046_entry.rt` | The checks of a transaction that need no store, before app version 4. |
| `v046_bridge.rt` | Records and checks of the bridge of app version 1. |
| `v046_ibc_rules.rt` | The errors and records of transfers, connections and interchain accounts, before app version 4. |
| `v046_audits.rt` | The invariants of the crisis module before app version 4, and the texts of the broken ones. |
| `v046_stake_rules.rt` | The rules for the messages of the staking module before app version 4, and its errors. |
| `v046_values.rt` | The rules for the values of parameters before app version 4, with the errors of Go. |
| `v046_openings.rt` | The rules for the messages of connections, channels and packets before app version 4. |
| `v046_client_rules.rt` | The rules for the clients before app version 4: the checks of messages and proposals, the status, and the answers to a header, an upgrade or a proof. |
| `v046_handshakes.rt` | The steps of the connection and channel handshakes before app version 4: the application of a port, the ends of both chains, the writes, the events and the texts of the errors. |
| `v046_packet_rules.rt` | The rules for the packets before app version 4: the acknowledgements, the timeouts, the order, the writes, the events and the texts of the errors. |
| `v046_members.rt` | The members of amino JSON objects, for the parameters and the genesis before app version 4. |
| `v046_transfers.rt` | The ICS-20 transfers before app version 4: the checks of the messages and of the data of the packets, the amounts, the keys of the traces, the texts and the attributes. |
| `v046_forwards.rt` | The packets that go on to another chain before app version 4: the record of a packet, the next packet, the accounts, the texts of the errors and the genesis. |
| `v046_gov_rules.rt` | The rules of x/gov before app version 4 that do not read the store: the options, the deposits, the parameters, the records, the queues and the texts of the errors. |
| `v046_light_rules.rt` | The checks and errors of light clients of ibc-go v6. |
| `v046_start.rt` | The modules and fields of a genesis file, before app version 4. |
| `frozen_rules.rt` | The messages and fees of accounts with exposed keys. |
| `v046_events.rt` | The bytes of events, the times of Go as text, and a new context of app versions 1 to 3. |
| `v046_texts.rt` | The parameters of x/params and baseapp in amino JSON, and the two writes of a new value. |
| `v046_results.rt` | The result of a transaction in app versions 1 to 3: codes, texts, block gas, the log and response bytes. |
| `v046_upgrades.rt` | The messages and errors of x/signal, the plan of an upgrade and the stores of version 2. |
| `v046_messages.rt` | The messages that app versions 1 to 3 accept, their signers, and the checks of x/bank and x/vesting. |
| `v046_rules.rt` | The rules for the values that a vote can give to parameters before app version 4, and the checks of such a proposal. |
| `legacy_rules.rt` | The small rules of the amino JSON of old transactions: kinds of values, sizes of keys, numbers, and errors with their codes. |
| `v046_store.rt` | A keeper of the old app versions reads the last write of a key, or the value of the last block. A write changes that key of that store only, and a refused access changes nothing but the gas. |
| `v046_vault.rt` | Coins in the bank store of the old app versions. A payment takes from the sum of all accounts, and a receipt adds to it, exactly the coins of the list, and neither changes the supply. An issue or a burn changes the supply of each denomination by its coins and no balance (for amounts that are stored in digits). |
| `v046_accounts.rt` | The accounts of the old app versions in their store, with the module accounts and vesting. A write is below the address and the number of the account and leaves every other store alone. |
| `v046_payments.rt` | The payments of the old bank keeper. A transfer or a delegation keeps the sum of all accounts and the supply; coins that are made or burned change both by the same amount. The steps of a whole message keep this rule together. |
| `v046_subspaces.rt` | The module parameters of the old app versions in their store. A read changes only the gas. |
| `v046_pools.rt` | The coins of the old staking module. A delegation, a move between the two pools, an ended delegation and a slash keep the difference between the supply and the sum of the accounts. |
| `v046_sums.rt` | Lists of coins in the old app versions. A sum, a difference and a sorted list keep the total of each denomination. |
| `v046_signing.rt` | The signing records of the old slashing module, with the bits of missed blocks. |
| `v046_earnings.rt` | The records and the pool of the old distribution module. A payment moves coins only between the module account and the other account. |
| `v046_fee_grants.rt` | The fee allowances of the old app versions. A fee never takes more than the limit of the allowance. |
| `v046_grants.rt` | The authorizations of the old app versions. A payment of the bank never takes more than the limit of the authorization, which ends when nothing is left. |
| `v046_iter.rt` | The iterators over a store of the old app versions. An iterator shows the pairs of its range in order, with the writes from before it was made. A later write does not change what it shows. |
| `v046_validators.rt` | The validators and the delegations of the old staking module in their store. A validator that goes to jail loses its rank, and nothing outside the staking store changes. |
| `v046_moving.rt` | The unbonding delegations and the redelegations of the old staking module, with their indexes and queues. A record and all its indexes come and go together. |
| `v046_rewards.rt` | The hooks that the old staking module calls in the distribution module. A payment of rewards or commission moves coins only between the module account and the address for the rewards. |
| `v046_bonds.rt` | Delegations of the old staking module. A delegation and its end make and lose no coin, and both records get the tokens and shares that follow from the price of a share; a validator without shares goes away after this. |
| `v046_unbonding.rt` | Tokens that leave a validator of the old staking module. They wait in the pool for free tokens, and a record with the unbonding time tells to whom they go; an entry that is over is paid once and leaves the record. |
| `v046_slashes.rt` | Burns a part of the tokens of a validator after a fault, before app version 4. The tokens that left the validator after the fault pay a part of it. |
| `mint_record.rt` | The record of the mint module, and when the stored amount of a year is still right. |
| `sha256.rt` | The hash is the one of FIPS 180-4, for a message of any length that memory can hold and in any number of parts. This includes `Hasher`, which takes the parts one by one (`Taken` in `specs/Sha256.antt`). |
| `merkle.rt` | The root of a list is the root of RFC 6962 over it. A path gives the root that its aunts define, or nothing when their number is wrong. A path that ends in the root of a list has the item at its index, or it holds two different messages with one SHA-256 hash. |
| `nmt.rt` | The root of a row or a column of the data square. It is the namespaced Merkle root over one or more nodes, or nothing when their namespaces are out of order or their number is not a power of two. Two lists of as many nodes with one root are the same list, or they show two different messages with one SHA-256 hash. |
| `canonical.rt` | The bytes that a validator signs for a vote, a proposal and a vote extension. Two votes or proposals with the same bytes agree on the kind, height, round, block, time and chain. An extension never has the bytes of a vote. With `guard.rt`: a key that signs only with permits never signs two different votes of one kind, or two proposals, for one height and round. The node checks the signature of each vote, proposal and commit over these bytes too. |
| `commitment.rt` | The share commitment of a blob: the Merkle root over the namespaced roots of the subtrees that `layout.rt` gives. Each root is over the shares of the blob in order, as `shares.rt` makes them. |
| `layout.rt` | The layout of ADR-013. The square is the smallest one with room for the shares, and the subtrees of a blob have the width that the threshold gives. Each blob starts at the next multiple of its width. The space that the builder sets aside for blobs is enough, in any order of them. The subtrees of a blob cover its shares in order, each the widest that fits. |
| `grid.rt` | The data square: the shares of the transactions, each blob at its place, and the padding of Go between them and at the end. Every blob is valid, no two overlap, and the square has the size that was asked for. The shares at the place of a blob are exactly the shares of this blob (`placed` in `proofs/Grid.antt`). That the builder picks the transactions of Go, sorts the blobs by namespace and writes their places into the payments is tested only. |
| `shares.rt` | The shares of a blob and of a stream of transactions are those of the format: namespace, version, length, signer, place of the first transaction, data and padding. Data that is not valid gives an error. Reading shares gives their data, and it fails for exactly the shares that no data has. Theorem: two different blobs never have the same shares. |
| `limbs.rt` | Natural numbers of any size. Comparison, sum, difference, product, both divisions, and the decimal text in both directions give the exact number. |
| `fixed.rt` | The signed numbers and the decimals of the SDK, on `limbs.rt`. Sum, product and quotient are exact, with the sign and the rounding toward zero of Go. A decimal becomes whole toward zero, up, or to the nearest number, with ties to the even one. A number fits when it is less than 2^256. |
| `decimal.rt` | The operations of the SDK on whole numbers and decimals: each result is the exact one, rounded in the way of Go, and in the range that the store holds. An error means that the result is out of range, or a division by zero. |
| `exist.rt` | ICS-23 proofs about the state tree (IAVL) of another chain. When a proof of membership gives the root of a sorted tree, a lookup of the key in this tree gives this value. When the proofs of the pairs on both sides of a gap give the root, a lookup of the key gives nothing; this also holds before the first pair and after the last one. For the app hash above this tree, an accepted proof shows that the chain has a store with this name and this root. `across` joins both proofs, from the app hash to the value of a key. The exception in each case is that the state and a proof contain two different messages with the same hash. That `ics23.rt` decodes the proofs and refuses what Go refuses, longer leaf prefixes for the app hash, and the proofs for other kinds of trees are tested only. |
| `ics23.rt` | ICS-23 proofs under the proof spec of an IBC client, which anyone can write. No input stops the node, and the loops end. An accepted proof of membership has a leaf and steps that fit the spec, and their hashes lead to the root. An accepted proof of absence has valid proofs of the pairs beside the key, with the key between them, and their paths are neighbors (`neighbors_beside` in `proofs/Ics23Facts.antt`). A chain of proofs leads from the value to the app hash. The panics of Go give code 111222 exactly where the spec names them. The hashes are foreign code, and that they have the sizes of the spec and that number 1 is SHA-256 is assumed and tested. That Go accepts and refuses the same proofs is not proved. |
| `multikey.rt` | The key tree of a multisig account. The address is the first 20 bytes of the SHA-256 hash of the Amino encoding of the whole tree, with at most 10 levels and 100 single keys. The signatures to check are those of the members whose bit is on, at each level at least as many as the threshold, each with the key and the mode of its own member (`Signs` in `specs/Multikey.antt`). The same holds for the keys that gas is paid for, the signatures that are missing in a simulation, and the events of a signature. That `multisig.rt` then checks each signature over the right document is tested only. |
| `json_compact.rt` | JSON without the white space between its tokens. The compact text of an accepted document is the input without tabs, line feeds, carriage returns and spaces outside of strings, and nothing else changes (`strip` in `specs/JsonCompact.antt`). For the first value of an input, the same holds up to the end of this value. The document follows the grammar of JSON (`Reads`). No input stops the node. That each document of this grammar is accepted, and that the errors are those of Go, is tested only. |
| `search_query.rt` | Queries for events. No query stops the node, and the scanner moves forward with each token. A query has at most 512 bytes and gives at least one condition. The amount at the start of a value such as `100utia` has digits, and a point only between digits. The results are compared with those of Go in tests only. |
| `snapshot_pool.rt` | The peers that offer state snapshots, and their chunks. No call stops the node. A chunk that is handed out moves the fetch to the next chunk, and only a chunk of the snapshot at this height is wanted. The choice of the peers is tested only. |
| `delivery.rt` | The packets of an IBC channel. A chain takes each packet once at most (`once` in `proofs/DeliveryFacts.antt`): a receipt or a later sequence stops it, also after an upgrade of the channel. A packet that the sender can time out was not taken before the proven block (`not_before`), and is not taken after it (`not_after`). A commitment stands for one packet data and one timeout, unless two texts have the same hash (`binds`). These hold for each history of the channel in which other writes keep the receipts, drop them only below the start of an upgrade, and leave a closed channel closed. The write of a packet's record is a step of such a history (`arrives_takes`). So is a whole request to prune, with the bounds that the store has (`prunes_next`). After an upgrade no sequence below the new start is taken (`restarts`); that the other end names a start above its older packets is assumed. A counter gives each number one time and then starts at zero again (`count`); the counters of IBC and Hyperlane use it. Pruning leaves no acknowledgement and no receipt in its range, changes no other record, and stores where to go on (`Prunes` in `specs/Delivery.antt`). At the sender, a packet that was sent and has its answer never waits again (`stays_over`), so it is acknowledged or paid back one time at most; the last sequence of all is not covered. That `ibc.rt` calls these functions with the right channel, limit and packet is tested only. For an ordered channel the last sequence of all, 2^64 - 1, is not covered. |
| `handshake.rt` | The states that a handshake step wants of both ends and the state that it leaves. When one end is OPEN, the other end is TRYOPEN or OPEN, however old the proofs were (`both_ends` in `proofs/HandshakeFacts.antt`). The features that TRYOPEN keeps were offered by the other end, and ACK takes them (`offered` and `agreed`). |
| `host.rt` | The names of IBC. `fault` finds what Go finds first, and nothing is wrong exactly with an identifier (`sound` and `complete` in `proofs/HostFacts.antt`). The path of a channel stands for one port and one channel (`one_channel`), and so does its account, unless two hashes start with the same 20 bytes (`one_escrow`). The number at the end of a name, the revision of a chain and the trace of a denomination are those of `specs/Host.antt`. |
| `mailbox.rt` | The parts of Hyperlane that need no store. The nodes that a hook keeps give the root of the tree over all its messages (`root_is` and `grows` in `proofs/MailboxFacts.antt`), and a path that ends in this root starts at the leaf of its index, unless two texts have the same Keccak-256 hash (`in_tree`). A message has its bytes back, and its bytes, its mark in the store and the text that a validator signs stand for one message only (`proofs/MailboxBytes.antt`). An address gives the number of its record (`address_number`). Each signature needs a validator behind the one before, so no validator counts twice (`two_seats`). Keccak-256 itself runs in the verifier library: its contract is `specs/Keccak.antt`, which is assumed and tested. A mailbox takes a message once at most, whatever is written to other records in between (`delivered_once` in `proofs/MailboxFacts.antt`). The other calls that read and write the store are tested only. |
| `saved.rt` | A node of the state tree has one saved form. Reading gives back exactly the node that was written, whatever follows it, and never refuses it. That the database keeps the bytes, and that `state.rt` saves each new node, is tested only. |
| `record.rt` | The frame around each record of the consensus log. After a crash the log has all frames that were written, and maybe a part of one more. The reader then gives exactly the records that were written, in their order, and stops (`recovered`). This holds for any checksum of 32 bits. The log of the validator key (`signer_wal.rt`) uses the same frame, and does not start with a torn or damaged record. That `bft_wal.rt` reads the files in order, computes the checksum of Go, and finds and repairs damage, is tested only. |
| `multistore.rt` | The app hash is the Merkle root over the name and the root of each store. Two states with one app hash have the same stores with the same roots, or they show two different messages with one SHA-256 hash. The stores are in the order of their names, whatever order they come in. |
| `trust.rt` | The light client follows a header only to one on the same chain that is higher and later, whose commit is for that header and whose validators have the root in it. For the next height, the trusted header must name those validators. Going back, the trusted header must name the hash of the block below. |
| `rewards.rt` | The split of the fees of a block. The rewards of the validators and the part for the community give exactly the fees, and each reward is the commission and the part of the delegators. A validator gets its part by voting power, with the rounding of Go. A delegator has earned its stake times the growth of the rewards of one token, for each time between two slashes. A payment is never more than there is, and its whole coins and dust give exactly the amount. The new coins of a block are the exact part of the coins of a year, rounded as in Go. |
| `stake.rt` | The shares of a validator. A delegation raises the tokens by its coins, and the shares of the validator and of the delegator by the same amount. Leaving is the reverse. The coins that shares are worth have the rounding of Go. Some of the shares are never worth more than all tokens (`within`), and all of them are worth all tokens (`all_out`). Who joins and leaves again gets no more coins than it paid (`no_gain`). That the shares of a validator are the sum of its delegations, and the queue of leaving coins, are tested only. |
| `burn.rt` | A slash takes no more than the validator has. The tokens that stay and the coins that both pools burn are the coins from before. |
| `stake_record.rt` | A change of a validator record sets the jail, the tokens and the shares. A record that is read again has these values, and the other fields from before. |
| `nonce.rt` | An account stores the number after the one that was signed. A record that is read again has the same sequence number, account number, address and key. That the signed number must be the stored one is tested only. |
| `accounts.rt` | After a write, a reader of the store finds the new sequence number in an ordinary account, and all other accounts stay. Of a vesting account only the base record changes. No two addresses get the same account number. A module account gets the address, the name and the permissions of its module. |
| `stakes.rt` | A delegation writes its record and its entry in the index of the validator, and no other key. The entry gives the key of the record again. The rank of a validator has its power in whole TIA. |
| `unbonding.rt` | The sum of the coins that leave a record is the sum of its complete entries, and these entries are no longer in it, so no coin is paid twice. A slash takes the smaller of the penalty and the balance, and only the balance changes. New coins join the entry of their block or make a new entry. |
| `pending.rt` | What `unbonding.rt` says holds for the records in the store. The contracts give each write of a change, so a reader knows which keys do not change. An unbonding owes what came in, less the slashes and what it paid, and it pays no entry twice (`settle_pays`, `slash_burns`, `withdraw_returns` and `enter_adds` in proofs/Owed.antt). |
| `validator_rows.rt` | When a delegator joins or leaves, the coins and shares of the validator and of the delegation change by the same amounts, and nobody gets shares that cost more than the coins. The contracts give each write to the store: the record, its rank and the entry of its consensus address. A validator goes away only without shares. |
| `elections.rt` | At the end of a block, CometBFT gets an update for each validator that is new, has another power or left, and no other update. The store gets the same changes. |
| `redelegations.rt` | A redelegation puts its entry at the end of the record, a place in the index of each validator and a place in the queue. A slash of the source reaches only an entry that is not older than the fault and not complete, and it takes no more shares than the delegation has. |
| `leaving.rt` | A validator that leaves the active set gets a place in the queue, and its tokens stay the same. If it comes back, only its own place goes away. |
| `candidacy.rt` | A new validator is not in jail and not bonded, and an edit changes only its description, commission and least own stake. A commission is never above the largest rate of the validator, and an increase never above its step. |
| `bygone.rt` | A cleanup of the records of past blocks removes those of the given height and of the heights below it, and stops at the first height without a record. |
| `stake_gas.rt` | A delegation and an unbonding pay for exactly the writes, reads and deletes of the records that change, in the order of the SDK. When the gas is out, the meter holds the sum up to the charge that did not fit. |
| `maturity.rt` | A validator whose time in the queue is over leaves the store when it has no shares, with its places in the indexes. With shares it stays and is no longer bonded, and on hold nothing changes. |
| `completions.rt` | The queue pays exactly the entries of unbondings and redelegations whose time has come, and takes their lists out of the store. New entries and validators get their place in time order. |
| `strikes.rt` | A slash of the queue takes coins once from each record of the validator that is not over. A cancellation takes them from one entry. |
| `unbond_gas.rt` | The gas of the writes of an unbonding and of its cancellation is the same as in the SDK. |
| `roll.rt` | The validators and the queue as the staking module holds them. The strongest candidates are active at the end of a block, and a validator leaves the jail only with enough stake of its own after its time is over. |
| `pursuit.rt` | A slash reaches the stake that left the validator after the fault, and the coins that are burned are the sum of what each entry pays (`all_counted`). |
| `relocate.rt` | The checks of a redelegation in the order of Go, with their gas, and the end of its entry. A validator that already leaves has its own end. |
| `muster.rt` | The active validators in the record of a block that is over, with the strongest first. |
| `consent.rt` | The rules for a change of a delegation or a validator: the shares cover the coins, there is room for one more unbonding, and a validator can only raise its own stake. |
| `chosen.rt` | The members of a multisig account that sign. They are the keys whose bit is on, at least as many as the threshold (`members`), each a key of the account (`is_key`), and no key counts twice (`different`). That each chosen key gets the check of its own signature is tested only. |
| `deadline.rt` | The timeout of an IBC packet, by height or by time. It stays passed in each later block (`stays`). So when a chain accepts a timeout with a proof from one block, no block from there on takes the packet, and no packet is both received and paid back (`one_fate`). That `ibc.rt` checks the receipt, the proof and the commitment is tested only. |
| `calendar.rt` | The text of a time in the keys of the queues, for example of the coins that leave a validator. Each day has the date after the one of the day before, in the Gregorian calendar (`one_day`). The order of two texts is the order of their times, from the year 1 to the year 9999 (`in_order`, `only_order`). So the keys up to now are the entries that are due. That each queue reads this range is tested only. |
| `versions.rt` | What each app version does in its own way, for example the largest block, the timeouts of the consensus, the age of evidence and the Go module that an error text names. Each rule gives the value of the table in `specs/Versions.antt`, for every version. That the table is right for each release of Go, and that `release.rt` has the version of the current block, is tested only. |
| `packing.rt` | The packets that carry messages over a connection. A packet is exactly the protobuf message of its channel, its end mark and its data. The size limit for a payload is the size of the largest packet that carries it, no more and no less. |
| `asking.rt` | How much a node asks its peers for. The limit of parts for each peer is the least one with which a third of the peers can hold half of the parts. The limit of peers for each part is the least one that gives 34 requests. The limits of block sync are on a straight line between their two ends. |
| `sets.rt` | The heights at which a node saves a whole validator set. The height that it reads for another height is the last one with a whole set. That each whole set is in the store is tested only. |
| `schedule.rt` | The locked coins of a vesting account: the original coins without the free and the delegated ones, for all four kinds of accounts. A delegation uses the locked coins first, and a payout gives the free ones back first. The two parts together change by exactly the amount. |
| `vesting.rt` | The locked coins of an account are those of the schedule in its record, and an ordinary account has none. A delegation or its return changes the counted coins by exactly the amount, and the rest of the record stays. A reward adds what is paid to each coin of the schedule, only before its end. A new account has the coins and the times of its message. |
| `money.rt` | Sums and differences of amounts, which the store has as decimal digits. A payment keeps the sum of the two balances, takes the exact amount, and leaves the locked coins. An issue of new coins raises the supply by the amount that the receiver gets, and a burn lowers both by the same amount. A sum is never above the highest amount. The share of a slash or of a redelegation is the exact quotient, rounded down, and never overflows. |
| `capped.rt` | The sums and differences of `limits.rt`, with the limits of the Cosmos SDK. A sum of two amounts is exact and below 2^256, and a sum of two decimals is below 2^256 with 18 places. A difference is exact, and it is refused when the result would be below zero. The coins of a fee grant, which `limits.rt` reads from protobuf, are tested only. |
| `maps.rt` | The place of a value in a sorted list. `search` gives the place of an equal item, or nothing when no item is equal, and the place is always inside the list. `same` tells whether two sets have the same keys. |
| `bits_wire.rt` | The text of a bit array for JSON has one letter for each bit, and `null` stands for an array without bits. The walk gives each set bit in order. |
| `packets.rt` | The packets of a connection. A message is cut into parts of the payload limit, and only the last part has the end mark. The reader keeps the bytes of each channel apart, gives a message only after its last part, and never holds more than 128 MiB. |
| `mesh_topology.rt` | The links that the nodes of a mesh announce. A row has 1 to 32 neighbors, and a second row of a node must be the same. The diameter is the largest number of links between two nodes: each node is in reach within it, and one pair needs all of it. An error of the diameter says only that it is not known. |
| `abci_types.rt` | The checks of `abci-check`. A message that passes has hashes, addresses and keys of the right length, heights and rounds in range, and vote flags from 1 to 3, in each message inside it too. The name that comes back is the method of the one field in the envelope. An error does not say that the message is bad in Go. |
| `abci_schema.rt` | The table of the ABCI messages. It has no functions. The contracts name the same table in `specs/AbciSchema.antt`, and a proof shows that both are equal. |
| `abci_wire.rt` | Reading and rewriting ABCI messages always ends. The output has only fields of the schema, in the order of the schema. A field that is not repeated comes once at most, times are in range, and each part is a message of the schema again. The contract does not say how the values relate to the input, that a oneof has one field, or when an error comes. |
| `state.rt` | A store is a finite map in the order of its keys. A write changes one key, a read sees the last write, and an older root keeps its map, so a dropped branch leaves no trace. A batch gives the tree of its writes in key order and the same map. A range gives each pair between its limits once, in order. A page without a filter has the rows, the next key and the count that the request asks for. The app hash is the Merkle root over the hashes of all stores by name. |
| `state_store.rt` | A saved state gives the entries of its heights and no others, and a load gives the value of a height or the value that it refers to, rotated to that height. Pruning removes the heights below the range end, but gives a height that is still needed its whole value first. That this is always enough for the heights after it is tested only. |
| `cat_state.rt` | The count of each peer is the number of transactions that it is a source of, and a peer that leaves is a source of nothing. A transaction that came too early waits once per signer and sequence number, within the limits per peer and per signer, and is given out at its sequence number or dropped when it is too old. That the queues of the signers agree with the claims of the peers is tested only. |
| `sync_pool.rt` | The slots are the next heights without a hole, at most 40. Each request goes to a peer that says it has the block, and a block is kept only from a peer that was asked for it. Blocks leave as the pair of the next two heights, and the senders of a bad pair are removed and banned. That the best of the free peers is chosen, and the limit on the bytes that wait, are tested only. |
| `bits.rt` | The bit array of the votes and block parts of a peer. An array of some size has a word for each 64 bits. `set` and `clear` change one bit below the size and no other, and `get` reads it. `add` sets the bits of another array, `missing` gives the bits that only the other one has, and `count` is the number of set bits in the words. `update` puts the bits of a peer in the place of the first bits, or in the place of our own votes when we know them, and leaves no bit past the size. Words from a peer get the size of the array or are refused. The bytes of an array are exact, and an array that is read has at most 1,000,000 bits, a word for each 64 of them, and the bits that the bytes give. |
| `balance.rt` | A payment with many outputs is accepted only when its outputs have, for each denomination, exactly the sum that the input has. So it creates and destroys no coins. That a payment with equal sums is also accepted is tested only. |
| `iavl.rt` | The state tree does what its specification does: the insertion, deletion and rotations of Go, the hash of each node, reads, and ranges in the order of the keys. A write leaves each older version as it was. Theorems: the pairs of a tree stay sorted, a read after a write gives the new value and no other key changes, and the heights of two siblings differ by one at most. Each version that is still kept has its tree, however many writes, commits and prunings there are (`versions_stay` in `proofs/Links.antt`): a node is freed only when no kept version uses it. Loading keeps the trees of the given roots. No function panics. Each one returns, and does not stop the process through `halt`, when its condition in `specs/IavlEnds.antt` holds: the tree is good and has room, with at most 2^32 slots, fewer than 2^32 leaves and uses of a node, and versions below 2^63 for a hash. That the code which calls these functions always keeps the conditions is not proved, and a damaged tree still stops the process. No proof says that each unused node is freed, or that the file has the right nodes. |
| `inflation.rt` | The yearly rate of new tokens, with the rounding of Go at each step. It is never above the first rate and never below 1.5 percent, and its calculation never overflows. The part of a year since the last block, and the products and quotients of decimals of 128 bits, are the nearest ones, with ties to the even one. |
| `table.rt` | Reads and writes at an index that never fail. A read past the end gives the default value, and a write past the end changes nothing. The first items, the last items and a part of a list are exactly those of the list, cut at its end. A power of two below 64 is exact, and a power of ten is exact or the largest number. `copy` has no proof, because it stops the node when there is no room. |
| `memo_scan.rt` | How the policy of the mempool reads the JSON of a memo, which need not be valid. Each function gives what the rules in `specs/MemoScan.antt` say: the members of the object and its depth, the characters of a key with its escapes, whether a key is a name or is like it, and whether a string has half of a pair of units. |
| `go_quote.rt` | A text as the `%q` verb of Go writes it, for all bytes: each escape, and `\x` with two digits for a byte that is not in a character. A character that Go cannot print gets `\u` with four digits or `\U` with eight. The table of these characters is a constant of the source. It is proved that the table is in order and that the search in it gives the right answer, and a test compares all characters with Go. |
| `coin_answers.rt` | The sum of two records of coins has the sum of each denomination. It also proves the text of the coins of an event, the free part of a balance, whether one coin of a deposit has its part of the least amount, which denominations a message lets accounts send, and the least price of the genesis. |
| `signer_rules.rt` | Which field of a message has its signer, and who signs it. The list of signers gets each address once. A key is the one of a signer only if it gives the address. The address of a secp256k1 key comes from a Rust library, so only its length is proved. |
| `grant_import.rt` | The grants of a genesis file, for fees and for messages, as the state holds them. `null` is the same as no field. A period has no part of a nanosecond, and a grant for stakes has only one list of validators. |
| `sign_info.rt` | The parameters of slashing and the signing records of validators, as a genesis file gives them and as a block changes them: one more block, a jail term that starts the count again, and the end of a validator. Each field keeps its value or gets the one that the rule in `specs/SignInfo.antt` names. |
| `reward_rows.rt` | The records of rewards. A period goes with its last user. What a validator owes gets smaller by the paid or the moved amount of each denomination, and an amount below zero is an error. The stake of a delegator is the part of the tokens that the shares give, with the rounding of Go. The rewards of each coin follow from the stake and the ratio in each part of the time. |
| `scan.rt` | The JSON reader that `json.rt` gives to the node. White space at the start goes and nothing else (`trim`). A number is one of the JSON grammar in `specs/Scan.antt`. The end of a value is inside the input and after its start, so each loop over values ends. `parse` gives the value at the start of the input with only white space after it. `text` gives the bytes between two quotes. A container has fewer entries than bytes. The bytes of an unescaped string are UTF-8, also after the repair of Go. The end of a value is the one of the rules in `specs/Scan.antt`, with at most 129 levels. `get` gives the first field with the name, and its error says that the reader refuses the text or that the object has no such field. |
| `sdk_value.rt` | The numbers of the Cosmos SDK that `sdk_math.rt` gives to the modules. A text gives the number of its digits, and the text of a number has these digits, with one zero before the point where there is no other. A 256-bit number has the value of its 32 bytes. An `i64` has the value of the number, or the number is out of range. Powers and roots follow the steps of Go in `specs/SdkValue.antt`, with its rounding at each step. How near a root is to the exact one is not proved. |
| `minting.rt` | The arithmetic of `mint.rt`. An amount is the number of its digits, and each number below 2^128 is accepted. The rate of a year and the coins of a block are those of `inflation.rt` for the time between two blocks. The store is tested only. |
| `queue_keys.rt` | The keys and records of the queues in `unbond.rt`, byte for byte. The text of a time is the one of `calendar.rt` for the seconds since 1970. A text that is read as a time is the start of the text of this time, and the places that are not there are zeros. The end of an unbonding is the sum of the time and the delay, with less than a second of nanoseconds. The store is tested only. |
| `json.rt` | The fields of a genesis file. A UTC time gives the timestamp message of the time that its text shows. A string is written as it is unescaped, or left out. An enumeration is the place of its name, or its number. |
| `literal.rt` | The integers and decimals in the text of a transaction, in the literal syntax of Go. An accepted text gives the number of its digits in its base, inside the limits of the SDK, and is stored as this number in plain digits with its sign (`Canonical` in `specs/Literal.antt`). |
| `go_text.rt` | Text that Go does not check for UTF-8. `restore` puts back each byte that `go_string` has replaced. That the two are inverse is tested only. |
| `tx_schema.rt` | The table of message types that a release knows. A type URL gives the type with its name, and a field gives its entry, or none when the release does not have it. The fields that came later and the members of a oneof have their own list. A field with a Go type of its own holds a number, address, time or duration in the limits of Go (`Custom` in `specs/TxSchema.antt`). |
| `tx_envelope.rt` | The outside of a transaction. An accepted envelope has only fields of bytes, in order, each with its length in the shortest form (ADR-027). The envelope with places in the square gives back the transaction inside it. |
| `blob_tx.rt` | A transaction with blobs. An accepted one has one blob or more, each with a namespace, version, signer and data that are valid together. It gives back the transaction inside it, and except in old releases it is the one encoding of its parts (`Holds` in `specs/BlobTx.antt`). |
| `tx_fields.rt` | The fields of a decoded message. At each depth, an accepted message has only fields of the table with the right wire type, or, where Go permits it, fields whose number says that they can be left out (`Known` in `specs/TxFields.antt`). The strict form of a loose message has its fields in order, without those that Go skips (`Copies`). Each `Any` has a type that its place accepts. |
| `tx_form.rt` | The form that Go gives a decoded message: only fields of the table, in its order, each number in its shortest form. Each field that an encoder writes comes from the values of this field in the message, and a field is left out only for a reason (`specs/TxMade.antt`, `specs/TxNormal.antt`). An accepted transaction has all the rules above for its envelope, body and signer data (`Accepted` in `specs/TxForm.antt`). A value that is joined from parts has the loose rule for its fields. Each function returns for any bytes. |
| `address.rt` | Bech32 addresses. An accepted text is a prefix, the digit 1 and letters with a right checksum, all in one case, and the bytes that are returned have the bits of these letters. An account has the asked prefix and 1 to 255 bytes. The text that is written has the right checksum too. The comparison without case has no contract. |
| `coins.rt` | A denomination is a letter and 2 to 127 letters, digits or marks. A payment is accepted only when its denominations are good and in order, and each amount is a number above zero (`Valid` in `specs/Coins.antt`). |
| `limits.rt` | A limit holds, for each denomination, the sum of the coins in the message. What is left after a payment, plus the payment, is the limit, for each denomination. |
| `allowance.rt` | A fee grant pays a fee only when the fee and what is left are its limit, for each denomination, and the same for the limit of the period. The new period, its reset, the end of the grant, the list of messages and each refusal follow `specs/Allowance.antt`. |
| `overlay.rt` | A read of a store sees the last write of the key, or the value in the tree. A write adds itself at the end and changes nothing else, a revert leaves exactly the writes before the mark, and an iterator sees the last write before its mark (`specs/Writes.antt`). |
| `cache.rt` | A scan of a store gives the live keys of a range in order, each one time, up to its limit: the tree with all writes of the overlay in it. The next written key of a range is the nearest one. A scan below a prefix lists a key when a reader sees a value for it, and only then (`specs/KeyScan.antt`). A flush leaves in the tree exactly what a read of the overlay saw, and the first block writes the genesis keys again in one batch (`specs/Cache.antt`). |
| `cursor.rt` | A walk over a store, one row at a time. It gives the live rows of a range, with the writes of the overlay in them, each one time and in order, or in the reverse order. Each call gives the first row that is left and keeps the rest, and the walk ends when no row is left. So a walk below a prefix gives the keys that the scan of `cache.rt` lists, in the same order (`specs/Cursor.antt`). |
| `access.rt` | The reads and writes of a store with a gas meter. A read gives what the tree with the writes of the overlay holds, and a write is one more update of it. A failed charge gives an error and changes nothing. The costs are the ones of `meter.rt`. A walk over a prefix gives each value under it, in the order of the keys, and costs what the iterator of the SDK costs. |
| `base64.rt` | How Go reads base64. An accepted text has the bytes of `decode` in `specs/Base64.antt`, without its line breaks. The strict reader accepts only the text that the writer gives. Reading gives back what was written (`decoded` in `proofs/Base64Facts.antt`), so two values have two texts. That Go accepts and refuses the same texts is tested only. |
| `ack.rt` | The acknowledgement of an IBC packet. Each text that ibc-go writes for a result or for an error without escapes gives this result or error, and no other text gives one. One text has one result (`one_result` in `proofs/AckFacts.antt`) and is never also an error (`not_both`). No input stops the node. An error with escapes and the reasons for a refusal are tested only. |
| `listed.rt` | An address is found only when it is in the list, and always when the list is in order. A transfer is refused only when its sender is in the list and its receiver is neither the recovery address nor the fee collector. |
| `balances.rt` | A transfer between two accounts makes and loses no coin: for each denomination, the sum over any list of accounts that has both is unchanged. A payment takes exactly its coins from the payer and gives exactly them to the receiver. A fee, and the fees of a block that go to the distribution account, keep the same sum. Mint and burn change the supply and one balance by the same amount. A refused transfer writes nothing, and no other balance changes (`specs/Balances.antt`). |
| `send.rt` | A transfer to one or more receivers takes from the payer what its message says and gives each receiver its part. When the two sides are equal, any list of accounts with the payer and the receivers has the same sum as before, also when the payer is a receiver. The coins of a frozen account go only to the recovery address or the fee collector. A receiver without an account gets one. |
| `transfers.rt` | A transfer has the accounts and the coins of its message. Each denomination is there once, in order, and with more than zero. The receivers get together what the sender pays. A message with many receivers has exactly one sender. The two vesting types that the network refuses give no transfer. |
| `treasury.rt` | The coins of all accounts together grow with the supply when the chain makes coins, and shrink with it when a module burns some. This holds for each denomination and for any list of accounts with the module in it. Staked coins that move between the pools and their owners keep the sum, also when both accounts are the same. |
| `carry.rt` | A whole transfer message, from its bytes to the coins of its accounts. If it succeeds, the accounts that include the payer and the receivers have the same coins together as before, for each denomination, also when the payer is one of the receivers, and the supply stays. Each denomination can be sent, no closed account receives coins, and a frozen account pays only the two accounts that the network allows. A new vesting account gets the record that the message describes, and only at an address without an account. |
| `tolls.rt` | The fee of a transaction, from its bytes to the coins. The payer pays exactly the coins of the fee to the collector, they are enough for the gas at the lowest price, and the priority is what one of the coins pays for the gas. A fee that fails changes nothing. The coins that the collector has go to the module that shares them, and a reward pays exactly the coins of its record. All of these keep the sum of the coins and the supply. |
| `postage.rt` | A message that pays for blobs. If it passes the checks, each blob has a namespace that a user can write to, a size, a known share version and a commitment of 32 bytes, and the signer is an account. The gas is that of the shares of all blobs, and the event has exactly the sizes, the namespaces and the signer of the message. |
| `grant_rules.rt` | The rules for a new fee grant, its form in the state and its gas. An accepted allowance has a known type, valid limits, no negative time, and period limits only in denominations of the total limit; each restriction names some messages and holds an accepted allowance. The stored bytes are exactly the encoding of the SDK. The gas of a fee from a grant that stays in the state is exactly that of its reads, checks and write. |
| `authz_rules.rt` | The rules for an authorization to act for another account, its keys and its form in the state. A bank limit is present, more than zero and without duplicate addresses; a staking limit is not negative and names a type. The message that an authorization is for, the stored bytes and the keys of the queues are exact, and an address counts as listed only if it is in the list. The rules of a transfer authorization are not proved here. |
| `grant_use.rt` | The payment of a fee from a grant. For each denomination, the sum that is compared with a limit is exactly that of the coins of the fee, so no coin is counted twice or left out. Coins that are not valid can pay only from an allowance without a limit. An authorization to send uses the same sums. |
| `grant_rest.rt` | What a limit leaves after a stake or a transfer for another account. The limit goes down by exactly the amount, and the limits of other denominations stay as they are. A stake with an amount below zero raises the limit by that amount. |
| `endow.rt` | The coins of an account at genesis. The account gets exactly the coins of the file, and the supply of each denomination stays the sum of the balances of all accounts. |
| `fee_coins.rt` | The coins of a fee are accepted only when each denomination is good and comes after the one before it, and each amount is above zero without a zero at the front. The amount of utia is the one in the list, or zero (`specs/FeeCoins.antt`). |
| `blob_gas.rt` | The gas that a message for blobs declares is 4096 for each share of each blob, up to the largest number of 64 bits. Each namespace is one that a user can write to, and there is one size, version and commitment for each. The base64 text follows `specs/BlobGas.antt`. |
| `quoted.rt` | A JSON string with the escapes of Go is made for all bytes, without a panic. |
| `blocksync.rt` | The first check of a block sync message, before the node decodes it. A message that passes has at most the allowed size, count of fields, transactions, votes, vote extensions and signatures in its evidence (`Checked` in `specs/Blocksync.antt`). That a good message always passes is tested only. |
| `netaddr.rt` | The address of a peer. The node ID, the split of host and port, the test of a domain name, the choice of IPv4 first, the routable ranges and the group of an address for the address book follow `specs/Netaddr.antt`. The DNS lookup is outside of the proof. |
| `validator.rt` | The requests of the consensus to the validator key. The signed bytes are those of `canonical.rt` for the vote or proposal in the request, `guard.rt` gave a permit for them, and a request for the same place gets the old signature and time back. The check of a signature is outside of the proof. |
| `wal.rt` | The consensus log on `record.rt`, with the CRC-32C of Go. Each record that the reader accepts is a whole frame with the right checksum around a valid event. The good first part of a log, the end of a height and the records after it are found as `specs/Wal.antt` says. The tail of a log has each good record, and it names an error when the rest is not a record. The access to the files is outside of the proof. |
| `letters.rt` | The upper case of a text and the text that `encoding/json` matches. Each character becomes the one that the first row with it in the table gives, or stays as it is. That the table is the one of Go is tested only. |
| `offer.rt` | What a peer says about a snapshot of the state. An announcement that the node uses has a height above zero, format 3, 1 to 10,000 chunks and one hash of 32 bytes for each chunk, and it is written again without anything else (`Offered` in `specs/Offer.antt`). A chunk passes only with the hash at its place. The choice of the snapshot and of the peers (`snapshot_pool.rt`) is tested only. |
| `deflate.rt` | The zlib encoder. The package merge of the code lengths ends, because each step leaves less work (`work` in `specs/Deflate.antt`), and no code is longer than its limit. The run-length code of the lengths describes exactly these lengths, as in RFC 1951 (`Coded`). The first offset of a code and its count of extra bits are those of RFC 1951, a match token gives back its length and its offset, and a count goes up by one at its place only. The bits that are written come one after the other with nothing lost (`Adds`), and the head of a stored block is the one of RFC 1951 (`Stored`). The window keeps its size, and a match stays inside the bytes that are there. The whole encoder ends and does not panic. That its bytes are those of Go is tested only. |
| `galois.rt` | The arithmetic of GF(2^8) and GF(2^16) with the polynomials and the numbering of Leopard. The logarithm and power tables give the product of the field, and the factors of the butterflies are those of the code. |
| `coding.rt` | The encoder of the data square without threads and vector instructions. For each square width the parity shards are those of the Leopard code. |
| `repair.rt` | The parts of the recovery of missing shares: the tables of products and inverses, the weights of the interpolation and the shape of the square. A repair keeps all sizes and never marks a known share as missing. That the repaired bytes are the original ones is not proved; the node compares the data root. |
| `eds.rt` | The trees over the extended square. The root of a row, a column or a blob is over the shares of that part in order, and only the first quarter has namespaces of its own. The fields of the header are the row roots and then the column roots. |
| `extended.rt` | The parts of the extended square that a thread computes: a row of the upper half, a block of columns, and a row of the lower half. Their contracts hold for a parity that is the one of the Leopard code. Together they give the row and column roots of the square whose first quarter has the shares, and in which each row of the upper half and each column has its parity in the second half (`data_roots` in `proofs/ExtendedFacts.antt`). For squares of at most 128 shares the parity is the one of `coding.rt`, which is proved. For wider squares, that the foreign encoder gives this parity is a hypothesis of the theorem. That each thread puts its result at its place is a hypothesis too. |
| `weave.rt` | The results of threads in one list. If thread p gives the results for p, p + n, p + 2n and so on, the list has each result at its place (`in_order` in `proofs/WeaveFacts.antt`). That the threads of `parallel.rt` do so is tested only. |
| `quoted.rt` | A JSON string in the text of Go: each escape, the characters of HTML that Go also escapes, and `\ufffd` for each byte that is not in a UTF-8 character. |
| `go_json.rt` | The pieces of a JSON reply: objects, lists, members, numbers in quotes, hex and base64. |
| `block_json.rt` | The JSON texts of blocks, headers, commits, votes, validators and evidence in the RPC. Each has the fields of the decoded message in the order of Go. |
| `state_json.rt` | The same for block results, transaction results, events, consensus parameters, validator updates, timeouts, `abci_info` and `abci_query`. |
| `reply_json.rt` | The JSON texts of the event for a block and for a transaction, which leave out empty fields, and of the reply to `status`. |
| `json_read.rt` | The numbers, hexadecimal digits, base64 bytes and times in the fields of a JSON request, and the writing of each one as a field of a message. A field that is missing or null gives nothing. |
| `evidence_json.rt` | The evidence of a duplicate vote in the JSON of CometBFT, as the message that a block has. |
| `genesis_fields.rt` | The fields of a genesis file, where the last entry with a name counts, the consensus parameters in it with their defaults, and time zones. |
| `checkpoint_json.rt` | A `signed_block` reply in JSON as the light block that a checkpoint has, and the comparison of the signed headers of two checkpoints. |
| `rpc_args.rt` | The arguments of an RPC call as Go reads them: the escapes of a URI, numbers, flags, bytes and hashes, the request of `abci_query`, and the text of a reply that is an error. |
| `request_json.rt` | The checks of the escapes in a JSON-RPC request, and the names that Go gives to the types of its values. |
| `paging.rt` | The rows of a page, and the heights that a call can ask for. |
| `json_scalar.rt` | The integers, booleans, signing modes and durations in the JSON of a protobuf message. A number has the value of its digits, or there is an error. A duration keeps its seconds and nanoseconds exactly. |
| `json_texts.rt` | The errors of the JSON readers for a value or a field that they refuse, in the words of serde, pbjson and Go. |
| `header_text.rt` | The errors of CometBFT for a block header. |
| `tx_json.rt` | The JSON texts of `tx`, `tx_status`, `unconfirmed_txs` and `broadcast_tx`, and the limit on the transactions in a reply. |
| `round_json.rt` | The JSON texts of votes, proposals and block parts in the state of consensus, and the sum of the voting power without an overflow. |
| `net_json.rt` | The JSON texts of the peers and listeners in `net_info`. |
| `solo_text.rt` | The errors of the solo machine light client, and the check that a signature is not older than the last one. |
| `call_rules.rt` | The RPC methods for which Go counts the arguments or reads one block, and the texts around a reply. |
| `rest_text.rt` | The status of HTTP for a code of gRPC, the errors of the REST gateway, and the first bad escape of a query. |
| `query_texts.rt` | The texts of the errors of the application for a query, a check and the genesis. |
| `query_rows.rt` | The answers of the application to a query, the heights that it can read, and when it stops. |
| `rpc_texts.rt` | The replies and the errors of the RPC server and of its subscriptions, in the JSON of CometBFT. |
| `grpc_texts.rt` | The replies of the gRPC server, the codes of gRPC in the errors of the SDK, and the parts of a block in a stream. |
| `route_texts.rt` | The errors of the routing ISMs of Hyperlane, and the gas for the laps of a cycle. |
| `chain_rows.rt` | The messages that the chain of blocks makes: records, votes before their signature, and parts of a request and of a header. |
| `chain_checks.rt` | What a block must have in common with the chain and with the requests for it, and what a signer saves before it signs. |
| `stage_rules.rt` | What a validator does in each step of a round: the block that it takes, the votes that it needs, and the lock that it keeps. |
| `boot_rules.rt` | The checks of a checkpoint that a node starts from, the state that it makes from one, and the versions of a replay. |
| `genesis_read.rt` | The parts of a genesis document: its strings, numbers and words, the place of an error, and the errors for its sections. |
| `export_rows.rt` | The rows of an exported genesis: accounts, grants, channels, packets, block limits, and the state of a validator. |
| `wire_rules.rt` | The errors of a query with a bad key or a bad wire type, as Rust and Go write them. |
| `node_rows.rt` | The limits of a page, and the answers about blocks, validators, keys and the state of a transaction. |
| `search_rules.rt` | The order of a search, its page, its height, and its errors. |
| `observer_rules.rt` | The steps and time limits of a node that follows a round, and when a proposal is for it. |
| `probe_rules.rt` | What the test tools compute: random numbers, damaged bytes and bad messages. Also the next height that a light client tries. |
| `text_lists.rt` | Lists and maps as Go prints them, and what can start a JSON value. |
| `tx_events.rt` | The single events of payments, delegations, fee allowances and the ante handler. |
| `share_json.rt` | The JSON text of the proof that shares are in a block. It has the fields of the decoded messages in the order of Go, numbers and bytes in the form of Go, and no field that Go leaves out. |

The proofs do not cover:

- The foreign functions. The proof of the node assumes that the 26 functions
  that `prove.sh` lists are safe to call, return and do not panic. They are the
  Rust library for signatures, hashes, HTTP/2 and compression. The node hashes
  with the SHA-256 instructions of the CPU when it has them. That `sha256_blocks` then
  gives the state that `sha256.rt` would give is an assumption
  too, and that `cosmos_address` keeps the length of its output, that
  `valid_p256` returns, and that `ics23_hash` returns a digest of the right size,
  which is SHA-256 for its first kind.
- The compiler, the linker, libc and the kernel. Because the node has foreign
  code, no theorem covers its executable, only its sources.
- That a repaired square has its original bytes (`repair.rt`). The node encodes
  it again and compares the data root. For squares wider than 128 shares, the
  node encodes with a foreign function. The tests compare its parity bytes with
  those of `coding.rt`, and the roots with Go.
- That threads run and give their results back (`parallel.rt`, `leopard.rt`).
- The code of the state machine around the proved functions: which records a
  message reads and writes, in which order, and its gas. This includes the
  Hyperlane message tree, the periodic limits of fee grants, and the escrow and
  the names of IBC tokens.
- The rest of the behaviour. Consensus, state transitions and formats have
  tests against Go, not proofs. For agreement, tests show the rest: `Core`
  gives `checked.rt` the key of the right validator, asks for each step in
  its turn, and finds the newest lock again in its log after a restart. For
  signing, they show that the signer stores each new signature before it
  leaves.

rustc cannot read a contract, so `rust-source.sh` removes each clause, which
must be on a line of its own. It also puts `os.rustc` in place of `os.rt`: locks,
threads and the clock have contracts in the plain dialect of Rattle, but not in
its Rust dialect.

## Signed ABCI experiment

The optional signed executable runs the simulator's keeper subset on
stdin and stdout. It requires auth genesis, a nonempty chain ID and
secp256k1 or P-256 signatures. Transactions can use multiple direct signers
in first-use order, including an explicit fee payer. All signers authorize
the same body and AuthInfo with their own account numbers and sequences.
An auxiliary signer can use SIGN_MODE_DIRECT_AUX to authorize the body
and their own sequence. The fee payer must sign the complete transaction
in direct mode for DirectAux batches. Run `python3 tests/signed_multiple.py`
to check fee payments, sequence updates, events and atomic rejection against
the SDK. For SIGN_MODE_DIRECT, Rattle builds SignDoc
from the original body and auth bytes, the chain ID and the stored
account number. SIGN_MODE_LEGACY_AMINO_JSON uses the SDK message descriptors
to order and encode fields. Regenerate them with `python3 tests/generate_amino.py` after building the oracle. Run
`python3 tests/signed_amino.py` for celestia-rs sign bytes, Go string
escaping and rejection of modified transactions. The app checks sequence and timeout height, and persists the
public key on first successful authorization. A small Rust static library
uses RustCrypto k256, p256, SHA-256 and RIPEMD-160 to check the signature and
the sender address through Rattle's C ABI. The ABCI server takes no private keys.

Build on x86-64 Linux with the pinned prebuilt Rattle tools, Cargo (Rust
2024 edition), and a C linker. For another toolchain set RATTLE_LIB to
the directory containing the prebuilt .rtb, .rtg, .rti and .rtc files.
The signature comparison also requires Python cryptography 45 or newer.

```sh
./build.sh
./build-signed.sh
tests/oracle.sh
python3 tests/signed_check.py
python3 tests/signed_gas.py
python3 tests/gas_steps.py
python3 tests/signed_staking.py
python3 tests/signed_rewards.py
python3 tests/signed_fibre.py
python3 tests/signed_promises.py
target/celestia-signed abci-signed [journal]
```

The signed comparison runs 25 transfers through the Rust ante handler and
router and compares commitments across auth, bank, mint, minfee and blob.
It checks gas wanted and consumed, message data, fee transfers, signer
events and handler events. The signed path charges transaction size,
signature verification, circuit checks, auth indexes, fee transfers,
MsgSend bank accesses and blob shares. The gas boundary suite compares
30 signed bank and blob commitments, including failures that retain
fees and sequence changes but roll back messages. The gas step test
resubmits transfers, multisends and blob payments at each successive
failure's gasUsed, comparing the full replies including exact operation
descriptors and rollback roots with v9 and v10. The
staking suite checks twelve transactions at, above and below the gas
limit, including repeated withdrawals in a single transaction. Unsigned simulations skip SDK gas accounting.

Signed journals have a distinct format. Only use trusted genesis and
isolated test inputs. The ordinary abci-sim commands accept unsigned
transactions. The code is unaudited, so do not use it with a validator key
that holds real stake.

### Start from genesis JSON

The signed binary reads CometBFT GenesisDoc and Cosmos SDK AppGenesis
JSON. To initialize a new local signed journal, run this once with a fresh
journal path.

```sh
target/celestia-signed genesis-request < genesis.json > init.abci
target/celestia-signed abci-signed node.wal < init.abci > init.reply
```

The first command emits a framed ABCI InitChain request. If genesis time
is missing or the Go zero time, supply fallback Unix seconds as the
argument after `genesis-request`. This keeps conversion deterministic.
The converter checks addresses, public keys, voting powers and consensus
parameters and orders validators by power and address. It validates
`app_hash` syntax but InitChain has no field for that hash.
Use canonical SDK JSON numbers and quoted fixed-point decimals. The
converter preserves numeric spelling in app state. It validates calendar
dates and zone offsets more strictly than the Rust parser. The offline
signed chain commands currently require initial height one.

`python tests/genesis_doc.py` checks both layouts for 30 devnets against
`nodestore::GenesisDoc` and compares application initialization with
the Rust ABCI oracle. Build both oracles first with `tests/oracle.sh`
and `tests/nodestore_oracle.sh`.

## Binary interface

Except for streaming ABCI, commands read stdin to EOF and write binary stdout except for layout.
Diagnostics go to stderr. Invalid requests exit with status 2.

```sh
# One length-delimited transaction containing the five bytes "alpha"
printf '\005alpha' | ./celestia square > square.bin
./celestia hash < square.bin | od -An -tx1
./celestia dah < square.bin > header.pb

ns=00000000000000000000000000000000000000000000000000000a0b0c
printf 'blob-data' | ./celestia blob "$ns" 0 '' > shares.bin
./celestia commit 64 < shares.bin | od -An -tx1
./celestia unblob < shares.bin
./celestia layout 3 4 2 11 1 </dev/null  # 3 8 19 20
```

| Command | Input and output |
| --- | --- |
| blob NS VERSION SIGNER | Raw payload to 512-byte sparse shares. NS is 29 bytes in hex. Use an empty signer for v0 and 20 hex-encoded bytes for v1 and v2. Fibre v2 requires a 36-byte payload. |
| unblob | One canonical sparse sequence to its payload. |
| compact ID | Nonempty transactions framed with unsigned varint lengths to shares. Choose 1 for ordinary transactions, 4 for PayForBlob or 5 for PayForFibre. |
| uncompact | One canonical compact sequence to framed transactions. |
| commit THRESHOLD | One sparse sequence to the 32-byte commitment. The usual threshold is 64. |
| layout CURSOR THRESHOLD [COUNTS...] | Blob lengths in shares to aligned starts followed by the exclusive end. |
| build WIDTH THRESHOLD | Select framed ordinary and protobuf BlobTx transactions in priority order, skip those that do not fit, and output the mixed ODS. |
| included WIDTH THRESHOLD | Return the same selection as framed transactions, with ordinary transactions first. |
| construct WIDTH THRESHOLD | Build the exact ordered block. Reject capacity overflow or ordinary transactions after blob transactions. |
| deconstruct THRESHOLD | Recover framed transactions from a canonical mixed ODS. Reject inconsistent indexes and padding by rebuilding the square. |
| square | Ordinary framed transactions to a row-major, tail-padded original data square (ODS). Empty input gives the minimum square. |
| extend | ODS to a row-major extended square via GF(256) Reed-Solomon encoding. Supported ODS widths are powers of two from 1 through 128. |
| recover DATA_HASH | Row-major EDS with each cell framed by a protobuf varint length (512 if present, 0 if missing). Returns raw EDS bytes after checking parity and the trusted hex data hash. |
| dah / hash | ODS to a protobuf data availability header or the 32-byte Tendermint Merkle root over its row and column roots. |

## Mixed blocks

For a stream of unsigned-varint length-prefixed transaction bytes, use a
power-of-two maximum width up to 128 and a positive subtree threshold.
The following checks that selection and exact construction agree.

```sh
./celestia build 128 64 < candidates.bin > proposal.ods
./celestia included 128 64 < candidates.bin > block.bin
./celestia construct 128 64 < block.bin | cmp - proposal.ods
./celestia deconstruct 64 < proposal.ods | cmp - block.bin
./celestia hash < proposal.ods | od -An -tx1
```

The builder recognizes go-square BLOB wrappers and writes packed INDX
wrappers in the PayForBlob namespace. It reserves worst-case index space
before sorting blobs stably by namespace and aligning them to subtree widths.
It counts actual encoded shares including signer overhead. The reverse path
uses share sequence lengths and returns canonical protobuf wrappers. It cannot
preserve unknown fields or field ordering and does not cross-check declared
SDK payment sizes. PayForFibre transactions occupy namespace 5 and generate signed system blobs.
The builder checks their encoding but does not settle escrow.

This is a low-level codec. It accepts structurally valid reserved namespaces
for fixture compatibility and does not enforce transaction admission rules.
Decoding checks canonical encoding by rebuilding one complete sequence.
Inputs and outputs are buffered in memory. The direct interpolation encoder
prioritizes clarity over speed on large squares.

## Tests and provenance

The MIT-licensed reference project's Go-generated share and square vectors
are in tests/fixtures. Tests compare bytes, exercise invalid encodings, and
check signed commitments independently with Python hashlib. The older
go-square v1 commitment for namespace 05 predates PayForFibre. That case
uses an independent calculation with the current four reserved bytes.

For differential testing, check out the linked celestia-rs revision and use
Rust 1.98 with Python 3.9 or newer. The harness links the reference Leopard
crate directly and compares every extended byte at each supported width.
It also checks recovery against Leopard on parity-only and scattered inputs.
Recovery alternates rows and columns with at least half their shares available.
It stops with an error if no axis can advance. It does not correct bad shares.

```sh
CELESTIA_RS=../celestia-rs tests/leopard_oracle.sh
python3 tests/recovery.py
```

## State storage

The Rattle IAVL tree uses path copying, versioned node hashes and AVL
rotations. The multistore root commits to names in byte order and SHA-256
digests of the store roots. The in-memory arena retains old paths.

`state` reads a replay stream. Integers are unsigned varints. Byte strings
have an unsigned varint length prefix. Start with a store count and that many
store names. Each batch gives a version, write count and the writes in order.
Each write contains a zero-based index into the sorted names, a key and an
operation (0 deletes, 1 sets and is followed by a byte string). Each batch
emits a 32-byte root per sorted store followed by the 32-byte app hash.

To reproduce the first commit from the reference devnet key-value snapshots,
run the following. This checks the storage layer independently of execution.

```sh
python3 tests/test_state.py ../celestia-rs/conformance/fixtures/devnet
```

## ABCI++ and replay

`abci` reads uvarint-framed celestia-core requests on stdin and flushes a
framed reply after each request. It accepts frames up to 128 MiB. The current
standalone endpoint supports handshake, basic queries, empty proposals and
snapshot refusal. Calls requiring unavailable SDK execution return exceptions.
It is unsuitable for a validator.

`abci-replay` is a separate trusted test interface. Each request is followed
by a second frame, empty except at FinalizeBlock. Its payload is a sorted
series of length-prefixed store names and length-prefixed mutation batches.
Each mutation is a framed key and the operation/value from the storage
format above. Never expose this interface to peers.

The reference harness runs the Rust App on the original ABCI recordings,
exports written leaves and deletions for unported effects, and provides those
writes to Rattle at FinalizeBlock. Rattle independently rebuilds the trees
and app hashes, stages updates until Commit, and serves historical reads.
It computes proposal squares and data roots from the supplied transactions.
The comparison covers Info, Flush, PrepareProposal, ProcessProposal, Commit,
the InitChain validator list, hash and timeouts, and FinalizeBlock validator
updates, consensus parameters, hash and timeouts. It excludes module
events, tx results and other requests. A reference upgrade halt ends comparison at the last
committed height.

With the pinned celestia-rs checkout and its Rust toolchain installed, run

```sh
export CELESTIA_RS=../celestia-rs
tests/oracle.sh
python3 tests/test_abci.py
python3 tests/replay.py "$CELESTIA_RS"/conformance/fixtures/devnet/*/abci.rec
```

For non-exported devnet genesis, the staking keeper selects validators
from genesis records and MsgCreateValidator entries. It builds validator
and delegation records, self-delegation shares, commissions and the
reverse delegation index. Preloaded records must have initial unbonding
and commission timestamps. The reference supplies subsequent validator
and delegation mutations. EndBlock consumes
changed validator records from the reference, ranks unjailed operators
by whole TIA, and computes promotions, power changes and removals.
Rattle encodes genesis staking parameters with whole-second durations.
It maintains consensus-address indexes and operator rankings.
It writes last validator powers, total power and validator updates. The harness omits those keys at every height. The reference
still executes delegation, slashing, bonding and unbonding.

Run `python3 tests/test_staking.py` to compare historical Params, Pool,
Validator, Delegation, DelegatorValidator and HistoricalInfo queries.
BeginBlock records the prior validator set in consensus-address order
within each power level and prunes expired entries. The replay uses the
final token amount for a newly jailed validator with unchanged shares to model the earlier
slashing step. A simultaneous token change later in the same block
could make that reconstruction inaccurate. The delegation
calculation uses LegacyDec for shares, with whole token amounts up to
128 bits subject to the validator power limit. It rounds to 18 decimal
places before truncating to utia.

The replay also builds the auth params, account indexes and counter, base
accounts, four vesting types and six module accounts from devnet genesis.
It assumes the devnet module creation order. Rattle applies key installation
and sequence changes for trusted single-signer genesis transactions.
The Rust harness supplies subsequent auth writes. Run `python3 tests/test_accounts.py`
to compare account lookups by address and number, module lookups, params
and address conversions against celestia-rs.

Rattle derives the first blob, minfee and consensus stores from InitChain.
The harness omits their first-height writes. Subsequent parameter changes
still use reference effects. The consensus codec expects canonical nested
protobuf fields. The minfee parser accepts unsigned decimals up to 18
fractional digits. Run `python3 tests/test_params.py` for historical Params
and NetworkMinGasPrice queries against the reference.

## Distribution

Rattle initializes validator reward periods from staking genesis, updates
the previous proposer, and allocates fees and mint proceeds by voting
power. It tracks community tax, validator commission, outstanding rewards
and the cumulative reward ratio at a downtime slash. The replay harness
omits distribution writes at genesis and on subsequent blocks without
transactions or evidence. It supplies effects for other blocks.

Run `python3 tests/test_distribution.py` to compare the query service and
raw historical records against celestia-rs. The standalone runner accepts
empty distribution genesis with staking and auth. It supports normal
vote allocation, downtime events and changes to active delegations.
The distribution hooks close reward periods before each stake change,
retain whole coins for later withdrawal, and return the fractional part
to the community pool. Run `python3 tests/test_rewards.py` for a direct
comparison of store commitments and transaction events, including rollback.
The transaction router also supports MsgSetWithdrawAddress,
MsgWithdrawDelegatorReward and MsgWithdrawValidatorCommission. Claims
on active continuous and delayed vesting schedules extend the original
vesting balance for matching denominations. Run
`python3 tests/test_withdraw.py` for payout and rollback comparisons.
After the signed build, `python3 tests/signed_rewards.py` compares
direct signatures, signer addresses, events and four commitments against
the Rust ante handler and router. Reward calculation accounts for slash events between the delegation and
claim, including claims on jailed validators. Genesis accepts reward histories, commissions,
delegator starting records, withdrawal destinations, slash events and the
community pool. Run `python3 tests/import_distribution.py` for redirected
commission payouts and rejection of mismatched module balances.

## Mint

The replay harness discards the Rust mint store writes. Rattle recreates
GenesisTime and Minter with the block timestamps, bank supply, 365.2425-day
year, rounded LegacyDec disinflation and the inflation floor. The first bank store is derived from genesis balances, denomination
metadata, send settings, validator fees and self-delegations. The harness
omits subsequent bank writes for blocks without transactions or evidence
when only supply, the fee collector and distribution balances change.
Rattle applies mint and fee distribution before merging remaining writes.
The replay runner reports the number of heights with no bank writes in
the input. On the reference devnets this is 1,456 of 2,295 heights. Run
`python3 tests/test_denoms.py` to compare historical Balance, SupplyOf,
Params and DenomMetadata responses against the Rust query service.
Minting and fee distribution use SDK Int and LegacyDec bounds.
The signed application calculates annual provisions from the staking
supply in utia. It issues the mint module's configured denomination
and distributes it alongside fees collected in other denominations.
Run `python tests/mint_denom.py` to check mixed rewards, zero issuance,
invalid denominations and post-restart supply queries.

`mint GENESIS_NS BLOCK_NS` prints the inflation rate scaled by 10^18.
`mint PREVIOUS_NS BLOCK_NS ANNUAL_SCALED` prints whole minted utia.
The tests cover the reference inflation and provision vectors.

## Standalone keeper simulation

`abci-sim` is a trusted, in-memory module test runner. It uses ordinary
ABCI frames and runs Rattle without the Rust oracle. InitChain expects JSON
app state restricted to bank, mint and optional auth, blob, minfee and staking with genutil, distribution and slashing, multi-denomination balances, plain ASCII account
strings and default send settings. The tests in tests/test_bank.py show
how to construct a complete session.

FinalizeBlock runs mint, credits the fee collector, and applies Cosmos TxRaw
bodies containing MsgSend and single-input MsgMultiSend with sorted,
unique denominations. Multi-send checks conservation per denomination
and debits the entire input before crediting outputs. Run
`python3 tests/test_multisend.py` to compare repeated recipients,
mixed coins and rollback against the live router. Vesting locks
apply separately to each denomination. It discards the entire message batch on failure.
Commit publishes the new roots. Queries support versioned store keys,
Balance, SupplyOf, Params and DenomMetadata. Additional queries include
AllBalances, SpendableBalances, SpendableBalanceByDenom, TotalSupply,
DenomOwners and DenomsMetadata. The bank, auth, slashing and staking
query services support offset, cursor and reverse pagination for lists.
`python3 tests/test_pages.py` compares 436 historical responses against
celestia-rs. The IAVL iterator seeks to the page cursor and retains one
pending subtree per level. Counting totals still visits every match. Proposal checks run on a discarded branch.
This mode **does not authenticate transactions**. Keep it
isolated from networks. Only the simulated stores contribute to its root.

Run `python3 tests/test_bank.py` after tests/oracle.sh to compare the
bank and mint root at every height against live celestia-rs SDK keepers.

With auth genesis present, the simulation expects one SignerInfo per transaction.
It stores optional Ed25519 and secp256k1 key bytes without verifying them.
Base accounts and continuous, delayed, periodic and permanently locked
vesting accounts can send. Fees and transfers respect utia locks using
whole-second block time and the existing delegated vesting balance.
The message router creates continuous and delayed accounts with
MsgCreateVestingAccount. It rejects duplicate accounts and returns SDK code 18
for permanent and periodic creation, matching the Celestia fork.
Genesis vesting schedules accept signed Unix seconds. Run
`python tests/vesting_time.py` to compare spendable balances and signed
transfers for schedules that start before 1970. Run
`python3 tests/test_vesting.py` to compare the three keeper roots at
vesting boundaries. It checks sequence numbers,
creates recipient accounts, and maintains account-number indexes. CheckTx
reserves declared utia fees and sequences in a separate cache. The transaction must specify positive gas. The signed server
can charge an authorized fee granter. The network minimum applies
to declared gas. CheckTx also applies a 0.004 utia per gas node minimum,
reports fee priority and takes the address from the message sender.
Gas metering remains partial. Run
`python3 tests/test_fee.py` to compare rounding and priority with the SDK. Failed fees roll back the sequence. Failed messages keep
the fee and sequence increment. Commit resets check state. Version 10
(the default) checks all signers and deducts fees before running messages.
Version 9 interleaves the two phases. Proposals with auth run only the
preliminary checks for transfers. Start a new journal for format 3. This tests
state transitions for preauthenticated inputs only.

Run `python3 tests/test_auth.py` for the corresponding three-store
comparison. The Rust harness uses the reference account keeper to update
sequences directly and calls x/bank and x/mint. It skips the full ante chain.

### Standalone staking

With auth enabled, the simulator accepts a pre-funded bonded validator
set or genutil MsgCreateValidator transactions. The unsigned simulator
trusts these transactions. The signed binary reconstructs the protobuf
sign bytes from genesis JSON, checks the operator address, sequence and
signature, and uses account number zero at height zero. Full signed genesis supports
multiple signers, explicit fee payers and DIRECT_AUX. Partial genesis
replay supports one signer. Run `python tests/genesis_multiple.py` for
signature order, sequence and payer checks. Genesis still needs to come
from a trusted source. Run `python tests/genesis_signatures.py` to compare
freshly signed validator registrations, modified transactions and
journal recovery against celestia-rs. In a full signed genesis, the same
ante handler used for block transactions checks fees and signer records
with the SDK's unlimited genesis meter. Run
`python tests/genesis_fields.py` to compare malformed gentx fields, aliases,
embedded message types, decimals, signing modes and base64. Run
`python tests/genesis_validators.py` for fee limits, commission bounds,
self-delegations, duplicate operators and sequence errors.
`python tests/genesis_delegations.py` and `python tests/genesis_election.py`
check validator edits, height-zero unbonding, unjailing, redelegation, ties and
power changes before the first block. They include delegated validator
creation through `MsgExec`, grant failures and nested commission formats.
The signed application imports
validators first and runs the election after all genesis messages.
`python tests/genesis_governance.py` checks signed proposal submission,
deposits, cancellation, legacy votes, weighted votes and errors before
block one. Later genesis transactions see earlier proposal changes.
`python tests/genesis_circuit.py` checks that circuit permissions and
disabled message URLs take effect after genutil. `python tests/genesis_queries.py`
checks staged account, staking and bank state, plus membership proofs against
IBC clients imported before the first genesis transaction.
`python tests/genesis_clients.py` compares signed Tendermint and solo-machine
client creation, key rotations and connection initiation at height zero.
`python tests/genesis_channels.py` compares 60 signed channel handshakes and
closures before the transfer and ICA port bindings, then 36 deliveries after
InitChain with imported capabilities.
`python tests/genesis_upgrades.py` covers 48 signed channel upgrade requests
with and without restored capability owners.
`python tests/genesis_packets.py` compares 40 signed packet deliveries with
restored channel owners and escrow balances. `python tests/refund_balance.py`
checks retry after failed refunds and negative escrow totals at height two.
`python tests/genesis_signals.py` compares validator version signals, upgrade
attempts and Fibre registration before the initial validator election.
`python tests/genesis_fibre.py` checks escrow balances, withdrawal queues and
import precedence across 15 signed InitChain scenarios.
`python tests/genesis_hyper.py` compares signed Hyperlane, zkISM and Warp
initialization across v9 and v10, including cross-transaction dependencies.
`python tests/genesis_blobs.py` checks declared blob payments, mixed messages,
share versions and namespace validation in 18 signed v9 and v10 cases.
`python tests/genesis_promises.py` compares 23 Fibre payment and timeout cases,
including signed promises against balances funded in earlier gentxs.
`python tests/genesis_order.py` checks authority errors and the responses to
evidence and transfers before those modules import their genesis records.
`python tests/genesis_transfers.py` checks signed sends, multisends and
vesting account creation before and after registration, including
separate transactions that spend from the same account. It also checks
authorization and fee allowance grants, replacement, revocation and
missing grants before the module genesis records are imported.
Run `python tests/genesis_exec.py` for delegated bank sends and fee sponsorship
across signed genesis transactions. `python tests/exec_coins.py` checks how
the authorization and bank keepers handle zero, negative, repeated and
unsorted coins during block delivery.
`python tests/genesis_vesting.py` checks the SDK rejection logs for periodic
and permanently locked account creation at genesis.
`python tests/genesis_rewards.py` covers community funding, reward deposits
after registration, commission and delegation withdrawals, and changes
to the withdrawal address.

The simulator checks both staking pool balances and rejects initial unbonding and redelegation queues. It tracks
the header and validator set for the configured historical window.
Run `python3 tests/test_bonded.py` to compare auth, bank, mint and staking
commitments against live Rust keepers with no external state writes.
That comparison excludes distribution and slashing hooks.

With slashing genesis, Rattle builds the consensus key index
and signing records for newly bonded genesis validators. It counts
absent votes in a rolling bitmap and skips previously jailed validators
in replay. Genesis accepts exported signing info, jail times and missed
block bitmaps. Run `python3 tests/import_slashing.py` to test recovery across
word and chunk boundaries on v9 and v10. Replay still
uses the reference for later bonding, staking and bank effects of
penalties, and evidence handling. Standalone execution burns the downtime
penalty, jails the validator, moves the remaining stake to the not-bonded
pool and processes validator unbonding at maturity. Eligible unbonding
delegations are charged first. The remainder is burned from the bonded
pool. Run `python3 tests/test_downtime.py` to check the five-store
standalone commitment through a partial withdrawal, a missed vote,
jailing and both queue completions. Run
`python3 tests/test_slashing.py` to compare historical Params and
SigningInfo and exercise missed votes with a four-block window, a 2%
penalty and validator unbonding.

MsgUnjail checks minimum self-delegation, jail expiry and tombstone status.
Rebonding removes the validator from its old queue, resets its signing
start height and transfers the net stake between pools. Run
`python3 tests/test_unjail.py` to compare repeated jailing and unjailing
before and after the original queue matures.

Base and vesting accounts can combine MsgDelegate to an active validator with MsgSend
in a single transaction. The message branch covers bank, auth and staking
writes and the validator set. A failing message rolls back that branch.
EndBlock selects validators after all messages. Run
`python3 tests/test_delegate.py` to compare two starting exchange rates
with the Rust keepers.

MsgUndelegate supports partial withdrawals and jails validators who fall
below their minimum self-delegation. Funds move to the not-bonded pool
until EndBlock reaches the completion time. The simulator tracks entry
limits, merges same-block withdrawals, and restores the queue on journal
replay. Run `python3 tests/test_unbond.py` for a comparison through payout.
Vesting accounts delegate locked funds first. Payouts reduce delegated
free balances before delegated vesting balances. Run
`python3 tests/test_vesting_stake.py` to compare all four schedule types.
Withdrawing the final shares of an unbonded validator removes its
validator, reward and consensus key records.

Run `python3 tests/test_events.py` to compare TxMsgData and indexed bank
and staking events with the celestia-rs message router. The comparison
excludes ante events, block events and SDK gas. Failed message batches
discard events and response data along with the message writes.

## Historical queries

An ABCI Query for `/store/<name>/key` with `prove=true` and a committed
height above one returns an IAVL membership or neighbor-based non-membership
proof and a simple Merkle proof of the store root. Both use ICS-23
CommitmentProof messages. The historical view retains prior tree roots
in memory. No proof is produced for a completely empty tree.

After building the oracle, run `python3 tests/test_proof.py`. It requests
proofs from the Rust app immediately at each commit and compares the complete
proof operations with historical reads after Rattle has advanced to height 20.

### Restarting a simulation

Use `./celestia abci-sim PATH` to keep a local journal. The process holds
an exclusive file lock, syncs genesis and committed blocks before replying,
and verifies the checksum chain and recomputed app hashes at startup.
Uncommitted FinalizeBlock calls and speculative CheckTx entries disappear
after restart. Startup reexecutes the whole history. Back up the journal
before changing versions. Truncated or corrupted records cause an error,
and this format has no automatic repair or pruning. Protect the file as
trusted input. Checksums do not authenticate a writer.

## Blob payments

`pfb` accepts one raw BlobTx and prints the x/blob gas charge and estimate.
It validates canonical wrapper encoding, message shape, namespaces, versions,
sizes, v1 signer equality and share commitments. During proposal processing
the simulation requires the full wrapper. FinalizeBlock can also execute the
stripped inner SDK transaction, as sent by celestia-core. That path can only
validate declarations, so prior proposal validation is essential. The
simulation reports the x/blob gas and typed event without computing an SDK gas bill.

Run `python3 tests/test_payment.py` after tests/oracle.sh for recorded
v9/v10 payments, altered attachments, gas and typed event bytes.

### Local ABCI connections

The TCP decoder validates request fields, timestamps and durations before
locking the application. Invalid protobuf closes that connection. A valid
request that fails during application execution still receives an ABCI reply.
Use `python tests/abci_socket.py` to check connection isolation and recovery.
Run `python tests/abci_wire.py` to compare decoding and re-encoding with
celestia-core-proto, including deterministic byte mutations. Regenerate
the request and response message definitions with `python tests/generate_abci.py`.
It also writes the table for the proofs, `specs/AbciSchema.antt`.
The diagnostic `./celestia abci-wire` accepts length-delimited requests
and `./celestia abci-response` accepts length-delimited responses. Both
return one frame per input. Empty frames indicate decoding errors.
Successful frames contain a byte of value 1 followed by the re-encoded message.


`target/celestia-signed abci-signed-tcp 0 [JOURNAL]` starts the signed
application on loopback with the latest-height proof policy. It prints
the bound address and accepts concurrent ABCI connections. The journal
is compatible with signed stdio. Local clients control consensus requests,
so keep the listener isolated even when transaction signatures are checked.
Run `python3 tests/standalone.py --tcp` to compare every reply over TCP
with a journal restart after the first commit on each network.
Run `python3 tests/reopen_check.py` to compare signed sessions with a reopened
Rust database on v9 and v10. Until the next Commit, CheckTx and simulation
use an empty header. Latest status and spendable balances reflect that
reset while committed height and application hash remain available via Info.

### Record and inspect signed ABCI sessions

Add `--record=PATH` to a signed stdio or TCP application, including the
snapshot servers. Use a new path for each run. The recorder creates a
private file with mode 0600 and writes each completed request and reply
in application order before sending the reply to the caller. TCP
connection IDs start at zero in accept order. Stdio uses ID zero.
The file contains raw requests, transactions and replies. Protect it as
you would a full copy of the application data. Keep the journal for
recovery. Recordings omit incomplete requests and are never replayed at
startup.

Each record uses a four-byte little-endian connection ID, a direction
byte (0 request, 1 response), a four-byte little-endian length and the
protobuf payload. This matches the `celestia-rs` ABCI recorder.

```sh
target/celestia-signed abci-signed-tcp 0 app.wal --record=session.rec
./celestia abci-exchanges < session.rec > pairs.bin
```

The offline reader emits three varint-framed fields per pair in global
request order. They contain the four-byte connection ID, decoded and
re-encoded request and decoded and re-encoded response. It pairs each
connection in FIFO order, skips requests without replies, and rejects
orphan responses and truncated records. On response decode failure it
retries with lossy UTF-8 conversion confined to exception messages and
CheckTx and FinalizeBlock transaction logs and info. Run
`python tests/abci_record.py` to compare pairing and live capture with
the Rust recorder and app.

Run `target/celestia-signed check-recording < session.rec` to replay
complete exchanges from a fresh app using the latest-height proof policy.
Use `check-recording-archive` for the default signed stdio proof policy.
Both commands expect a self-contained session with default node options.
They do not load an existing journal or run the snapshot server. The
checker rejects missing replies, compares normalized protobuf responses
and reports the first mismatch by exchange number, connection, request
tag, committed height and byte offset. Recorded responses never enter
the state machine.

Run `python tests/recorded_devnets.py` to compare Rattle directly to all
32 recorded Go sessions. The four IBC histories use
`check-recording-ibc-fixture` for historical proofs and the fixture's
10,000-part limit. Normal node operation retains the 2,049-part limit.
Strict checking matches 25,500 of 25,504 decoded responses. On
`ibc-upgrades`, the test also runs with the explicit `--go-text` option
and checks the four reported exceptions against the fixture. This follows
the diagnostic allowances in the Rust devnet conformance tests. It
normalizes a nonbreaking space after `proto:` in an ICA callback error
and strips the Go stack trace wrapper from three recovered panic logs.
It still compares the panic value, every other event attribute, transaction
data, gas values and application hashes. No live response is altered.

`./celestia abci-sim-tcp 0 [JOURNAL]` starts the **unauthenticated
simulator** on 127.0.0.1 and prints its bound address. Substitute a port
number for 0 to choose a fixed port. Use it only on an isolated computer
with trusted local clients. Any local process can submit transactions.
Never forward the port or attach this simulator to a live chain.
`python3 tests/socket_check.py` starts a temporary instance and checks
commit visibility across connections, partial frames and reconnects.

### Standalone ABCI recordings

For v9 and v10 genesis with a capability, IBC or interchain accounts
section, `abci-signed` mounts the SDK stores and derives the initial state.
Only initialized IBC applications bind ports. Run `python tests/genesis_ports.py`
to compare the capability indexes and roots after omitting individual
modules or skipping genesis validator transactions. Genesis also accepts
authz grants, fee allowances, equivocation records, imported channels
and Hyperlane state. Migrations from before v9 are outside its scope.
Validator signals accumulate bonded voting power by version. At the
threshold, MsgTryUpgrade schedules a version change and a software plan.
The v10 handler updates evidence limits, replaces the Fibre module account,
and mounts Fibre and valaddr when upgrading from v9. Governance can schedule
or cancel software plans. Missing handlers stop block execution, as in
the v11 halt at height 100 of the upgrade recording.

Run `python3 tests/standalone.py` after building the signed executable and
Rust oracle. All 32 pinned devnets start from InitChain with no reference
state or per-block writes supplied to the signed executable. The comparison
covers 2,295 commits and 841 transaction results, including proposal
responses, validator updates, app hashes, transaction events and all 29,299
block-level module events. All 25,504 replies are compared byte for byte,
including 2,044 Query and 1,228 CheckTx responses.

### Signed ABCI recordings

After building the Rust oracle and running `./build-signed.sh`, run
`python3 tests/signed_replay.py --all` or pass individual devnet names.
The offline `abci-signed-replay` stream uses a single zero byte in place
of a mutation batch to run the standalone state machine. It rejects any
extra writes in that frame. Never accept this stream from peers. The
harness selects whole blocks by message type, signature mode
and the absence of changes in other modules. It compares all 2,295 app
hashes, validator updates, consensus parameters and timeouts. In the
pinned recordings, 1,454 empty blocks and 808 signed blocks run without
any supplied mutations. State at earlier heights can include reference
effects. All 841 selected signed transaction results match byte for byte,
including gas, signer addresses, data, events and errors.

### Fibre

Rattle derives Fibre parameters from empty-account genesis and advances
the promise freshness floor in BeginBlock using nanosecond precision.
The floor cannot decrease when governance increases the withdrawal delay.
Run `python3 tests/test_fibre.py` for 38 historical parameter, floor and escrow
queries.

The standalone router supports utia deposits and delayed withdrawal requests,
including lazy module account creation, vesting locks, duplicate rejection
and atomic rollback. BeginBlock releases matured withdrawals and prunes
old processed payment records. The signed binary verifies payment promises
against the escrow public key and uses ed25519-dalek strict verification
for historical validator signatures. PrepareProposal and ProcessProposal
verify certificates. FinalizeBlock assumes prior proposal verification and
checks the signed payment promise and settlement state.
Noncanonical keys or signatures may therefore behave differently.
Settlements debit available escrow before reducing pending withdrawals,
pay the fee collector and record the hash and processing time. Timeouts
use the same settlement and replay protection after expiry. Genesis can load
utia escrow balances, pending withdrawals, processed payment hashes and
the promise freshness floor. Run `python3 tests/import_fibre.py` for payouts
and pruning at the first two heights, followed by a signed withdrawal.

The valaddr keeper stores Fibre provider hosts under consensus addresses.
MsgSetFibreProviderInfo requires an operator signer and a valid host and port.
EndBlock removes stale records for missing validators or jailed, unbonded
validators after the seven-day grace period. Run `python3 tests/test_valaddr.py`
to compare historical provider and bonded-provider queries.

Run `python3 tests/signed_fibre.py
python3 tests/signed_promises.py` after rebuilding the Rust oracle to
compare signed escrow execution at, above and below the gas limit.

### Governance

The v1 keeper derives empty governance genesis, including the proposal
counter, constitution and deposit, voting and tally parameters. It handles
MsgVote and MsgVoteWeighted in v1 and v1beta1 on active proposals, including replacement
votes, fixed-point weights and metadata. Both versions of MsgDeposit track utia deposits,
update proposal totals, and start voting when the threshold is reached.
MsgSubmitProposal verifies authority for known proposal message types, assigns
proposal IDs, queues deadlines and applies initial utia deposits. Embedded
message validation is partial. JSON title and summary checks decode
escaped keys, strings and surrogate pairs. Opaque metadata is accepted.
An empty initial deposit must satisfy both configured deposit ratios.
Run `python tests/signed_gov.py` for signed v9 and v10 submissions. MsgCancelProposal checks
the proposer, refunds deposits and burns cancellation fees for the default
empty destination. A configured destination can receive the fee as a bank
transfer or as a contribution to the distribution community pool.

EndBlock tallies bonded validator power with delegator overrides, weighted
options, abstentions, quorum and veto checks. It settles deposits, converts
unsuccessful expedited proposals to regular voting, and processes blob,
Fibre, consensus and governance parameter changes. Parameter events follow
the order of the messages in a successful proposal. Imported voting
proposals can deposit into Fibre escrow, request withdrawals and settle signed
payment promises or timeouts. Run `python tests/gov_promises.py` to check
escrow settlement, duplicate payments and rollback. A failed
proposal discards the staged balances, parameters, withdrawals and events.
The ante handler still rejects new proposals that embed those escrow
operations. Run `python tests/gov_escrow.py` for imported voting deadlines
and the rollback cases. Voted messages for the governance account can
register and edit a validator, request unjailing, signal a version,
attempt an upgrade or register a Fibre provider. They can also deposit,
vote, vote with weights and request cancellation on another proposal.
Imported MsgExec proposals can use grant-authorized bank sends, staking
delegations, validator updates, version signals, provider registration,
deposits, votes, cancellation, vesting, distribution and escrow operations, and
grant mutations. Run `python tests/gov_exec.py` to check v9 and v10 grant
consumption, nested event indexes and rollback after a later action fails.
Run `python tests/gov_exec_routes.py` for delegated validator, voting, Hyperlane,
Warp, ICS-20, safe query and circuit breaker cases. Run
`python tests/gov_promises.py` for direct and grant-authorized Fibre payments
and timeout claims.
Proposal execution uses an explicit stack for nested MsgExec actions.
The tests cover ten levels with grant checks, event indexing and rollback.
`tests/nested_signers.py` checks invalid UTF-8 during signer extraction in
delegated actions and proposal submissions. Privileged actions still require the module authority.
V9 accepts MsgExec inside new governance proposals. V10 restricts new
submissions in ante, but can execute previously imported actions.
Run `python tests/gov_payouts.py --delegated` for 37 signed v9 histories,
including signed IBC handshakes, ICA packet delivery, blob declarations and
evidence errors.
Run `python tests/gov_payouts.py` and `python tests/gov_actions.py` for
v9 and v10 comparisons. The application stops at a passed message that it
cannot execute as Go does, because a wrong result would fork the chain.
Run `python3 tests/test_gov.py` for 44 historical v9 and v10 queries.

### Validator registration and edits

MsgEditValidator applies byte-length limits and the SDK keep-field sentinel
to validator descriptions. It accepts increases to minimum self-delegation
within the validator token balance. Commission edits enforce the 24-hour
interval, governance floor, Celestia ceiling and validator limits. Run
`python3 tests/signed_edit.py` to check the signed replies and state roots.
The utf8 and v9-utf8 recordings cover invalid bytes and oversized fields.

MsgCreateValidator checks the consensus key allowlist, commission rates,
description, operator and public key uniqueness, denomination and minimum
self-delegation. The signed binary supports Ed25519 and secp256k1 validator
addresses in the staking and slashing indexes. Registration sets up
initial reward periods and promotion into the active set.
`python tests/signed_registration.py` compares 70 v9/v10 registrations,
including SDK and staking rejection codes, logs and gas.

MsgCancelUnbondingDelegation restores shares by creation height, adjusts
both balances on partial cancellation and transfers funds between staking
pools when the validator is bonded.

MsgBeginRedelegate moves stake between validators, closes both reward
periods and queues pending entries under both validator indexes. It checks
for transitive redelegations. When evidence covers a redelegation, the
keeper debits eligible destination unbondings before removing live shares.
It closes the destination reward period using the exchange rate before
the validator token count changes.

### Equivocation

The signed application processes CometBFT duplicate votes and light client
attacks for bonded and unbonding validators. It checks age, slashes stake, tombstones the
signing record and stores the equivocation by hash. It skips repeat reports
and ignores missing validators on v10. The differential test
`python3 tests/signed_redelegation.py` injects reports into eight staking
histories and compares all 400 commits, including burns and later failed
transactions. Imported queues and entries on external hold remain outside
the tested scope. Run
`python3 tests/signed_evidence.py` to compare 13 historical queries,
including uppercase and lowercase hashes and reverse pagination.

Genesis accepts equivocation records with UTC timestamps. The signed
`MsgSubmitEvidence` path reproduces the SDK validation and duplicate errors.
For a valid new report the reference recovers from its unset evidence router.
Rattle returns the same code 111222 without raising a runtime exception.
Only consensus misbehavior triggers the slashing path described above.
Run `python3 tests/submit_evidence.py` for imported records, signed
submissions, fee effects and missing or malformed evidence hashes.

### Delegated execution

MsgGrant and MsgRevoke manage authorization records and expiration queues.
MsgExec handles generic grants for supported routes, multi-denomination send limits,
staking limits and validator lists. Nested MsgExec is disallowed. Executed
messages share the transaction rollback boundary. Indexed nested events
and empty response values are included in the signed comparisons.
Fees can include additional sorted denominations alongside utia.

Run `python3 tests/import_grants.py` to exercise authorization replacement,
expiration, recipient restrictions and staking limits from genesis.

Fee sponsorship supports basic, periodic and message-restricted
allowances. CheckTx tracks its own reservations, proposal checks discard
theirs, and a successful ante commits allowance use even if a message
fails. Expiration queues are pruned at the module's block boundary.
Run `python3 tests/signed_grants.py` for historical authorization and
allowance queries compared against both celestia-rs networks.
Run `python3 tests/import_allowances.py` for sponsorship from the first
block, grantee account creation, expiration and periodic resets.

### Hyperlane and Warp

The signed app supports fresh Hyperlane and Warp state, mailbox ownership,
no-op and routing security modules, no-op and Merkle hooks, gas paymasters
and fee claims. The collateral path handles enrolled routers, required
Merkle hooks, default gas payments, inbound message IDs and replay checks.
The verifier library provides Keccak-256. No-op security modules are for
test networks only. Message ID and Merkle Root multisig ISMs check ordered
checkpoint signatures with RustCrypto k256. Version 10 governance can create
native synthetic tokens and enroll remote routers. Failed proposals revert
Warp data and shared router counters. Version 9 rejects the native token
message during decoding. Required and selected hooks run in order against a
shared cap. Built-in hooks accept opaque metadata, which also binds the
forwarding address. Run `python tests/signed_hooks.py` for signed dispatch,
synthetic forwarding, metadata errors, alternate fees and rollback tests.

Forwarding derives the address from the destination, recipient, token and
optional hook. The forwarding transaction accepts 32-byte hexadecimal
addresses with or without the `0x` prefix and preserves the token spelling
in the event. The relayer covers quoted gas. The zkISM keeper tracks
trusted states, membership submissions and single-use message IDs.
For SP1 proof verification, the signed build includes the celestia-rs
Groth16 verifier under the MIT license in `verifier/LICENSE-celestia-rs`.
The source revision and changes are recorded in `verifier/src/groth16.rs`.
The Rust comparisons share this verifier, so they test integration and
state transitions without independently checking the underlying library.

### IBC in the signed runtime

Governance can update client, connection, channel, transfer and ICA host
parameters. Their ABCI queries read the selected committed height.
A voted proposal can create solo-machine and Tendermint clients, complete
connection handshakes, open transfer channels and send ICS-20 transfers. Proposals
can rotate solo-machine keys and freeze clients on verified misbehaviour
through either client message route. They can upgrade a Tendermint client
using proofs of both the new client and consensus records. The voted
upgrade tests check each proof separately, a failing second action,
successful retry and replay. Proposals can settle packets by
acknowledgement, timeout or timeout on close. The tests retry settlement
after an invalid proof and after a later message fails, then replay the
settled packet to check duplicate handling.

Run `python tests/connection_handshake.py` for both sides of the connection
handshake, including missing connections, failed proofs, retry, replay and
gas limits. `python tests/gov_payouts.py` checks execution by proposal and
rollback after a later message fails.
`python tests/connection_versions.py` checks multiple offers, feature
subsets, failed negotiation and signed proofs of the original offer.
`python tests/connection_conditions.py` checks state transitions, missing
and frozen clients, and connection sequence wraparound.

Run `python tests/channel_handshake.py` for signed OpenInit, OpenTry,
OpenAck and OpenConfirm transactions. The test compares both sides of
the handshake, including proof failures, retries and gas charges.
Run `python tests/channel_versions.py` for ordering and version negotiation.
OpenTry verifies the proposed remote version and returns the local ICS-20
version. OpenAck rejects an incompatible version after proof verification.
Run `python tests/channel_conditions.py` for connection features and states,
client availability, remote port names, ignored upgrade sequences in open
requests and the channel sequence limit.
`tests/send_conditions.py` checks outgoing packet construction and escrow
rollback across imported channel states, missing sequences and uint64 wrap.
`tests/receive_conditions.py` covers ordered and unordered receives,
duplicate acknowledgements and the counterparty sequence boundary
during a channel upgrade restored from a snapshot.
`tests/settlement_conditions.py` checks ordered acknowledgement sequences,
next-receive proofs and channel closure on timeout. It restores pending
upgrades to test the event order and state changes when the last packet
settles, another commitment remains or the counterparty timeout expires.
Run `python tests/signed_close.py` to compare gas charges, failed proofs,
missing capabilities and attempts to close the same channel twice.

When the client allowlist includes `09-localhost`, a pair of transfer
channels can relay over `connection-localhost`. The sentinel proof selects
a lookup of the current IBC store. A receipt prevents timeout refunds.
Run `python tests/localhost_packets.py` for a signed voucher round trip,
missing and mismatched commitments, timeouts, rollback, duplicate relays
and a single transaction that both opens the channels and settles a packet.
Run `python tests/localhost_check.py` for relay admission, rechecks and both
simulation endpoints. `tests/local_forward.py` follows a packet through a
timeout and retry until the delayed acknowledgement reaches the sender.
`tests/forward_time.py` checks numeric nanoseconds, fractional Go durations,
signed bounds and invalid timeout metadata.
`tests/forward_metadata.py` covers field names, duplicates, null values,
unknown keys and errors in the forwarding object.
`tests/forward_next.py` checks how forwarded memos preserve object key
order, compact raw JSON and report malformed next-hop payloads.
The forwarding parser uses an explicit stack. `tests/forward_depth.py`
checks that 10,000 levels still forward and that deeper memos fall back
to ordinary transfers, including when the nesting is in a next-hop object.
Governance proposals can receive ICS-20 and ICA packets and write
acknowledgements during proposal execution. ICA packets run through the
same host message checks as direct packet delivery.

A failed message rolls back the proposal's packet commitments, sequence
numbers, capabilities, client records and token movements. The vote tally
and deposit settlement survive. Run `python3 tests/gov_payouts.py` to
compare these transitions on both application versions.
`python3 tests/signed_spend.py` compares both app versions against Rust,
including invalid allowlists, timeout heights, unauthorized updates, empty
parameter records and rollback after a later proposal message fails.
Run `python3 tests/transfer_queries.py` to compare denom traces, escrow
addresses and totals against Rust at every height of both ICS-20 networks.
Run `python3 tests/packet_queries.py` for individual connections and channels,
packet commitments, acknowledgements, receipts, next sequences and ordered
ICA upgrade records. The ICA run uses the expanded fixture limit.
Run `python3 tests/client_queries.py` for client status, consensus state
heights, connection and channel lookups and filtered pagination.
Run `python3 tests/membership_queries.py` for upgrade lookups and read-only
ICS-23 membership checks against stored Tendermint clients. The query uses
the same two-layer ICS-23 verifier as packet execution.
Run `python3 tests/ibc_pages.py` to compare list cursors and unreceived
sequence queries for ordered and unordered channels.

Fresh chains can create Tendermint and solo-machine clients, apply Ed25519
Tendermint headers, rotate solo keys, freeze solo clients on signed conflicting
messages and execute all four steps of the connection handshake. Rattle assembles signed
messages and checks validator power and trusted state. `src/ics23.rt`
follows the Go ics23 rules for any proof specs that a client holds, such as
sparse Merkle and Jellyfish specs. This is a subset of the client and
handshake protocols. It does not support a complete relayer workflow.
`python3 tests/ics23_specs.py` and `python3 tests/tendermint_proofs.py`
compare proofs and packet relays under unusual specs with recorded Go replies.

Run `python tests/signed_replay.py ibc v9-ibc ibc-edge ibc-upgrades` after
building the signed executable and Rust oracle. This compares selected
blocks and uses reference writes elsewhere. The default Rust application
rejects headers with 10,000 block parts in the edge recordings. Matching
those errors does not exercise the successful interop path with raised limits.

Run `python3 tests/ibc_interop.py` to exercise the successful paths. It uses
the separate stdio command `abci-signed-ibc-fixture` and sets the equivalent
10,000-part test override in Rust. Normal servers keep the 2,049-part limit.
The comparison covers all 1,001 replies across the 171 heights of ibc-edge
and 237 heights of ibc-upgrades. These recordings exercise both ends of the
connection handshake, channel closure, replay protection, conflicting
headers, client recovery and ICS-27 host registration.

The host checks the message allowlist and account owner before routing
sends, community pool funding, staking changes, transfers, fee grants and
selected queries against staged state. Failed callbacks roll back their
writes and return an error acknowledgement. The tests exercise a switch
from ordered protobuf to unordered proto3 JSON, upgrade cancellation,
timeout, governance circuit resets and the consensus state written before
a planned software upgrade. The recording ends before that software
upgrade activates. JSON decoding and upgrade negotiation cover a subset
of the upstream types.

The signed mempool evaluates packet relays against staged channel state.
It rejects a batch of redundant packets with channel code 22. Block execution
returns no-op results for previously settled commitments. Receive rechecks
apply ordered or unordered replay protection without re-verifying proofs.
The v9-to-v10 switch clears in-memory capabilities at Commit. BeginBlock
restores them before the next Commit replaces the zero CheckTx header.
Run the upgrade_check, relay_check, packet_noop, receive_recheck, packet_time
and packet_gas Python tests in tests/ for the Rust comparisons.

`tests/receive_tokens.py` and `tests/receive_errors.py` submit signed
solo-machine proofs. They check duplicate receipts, voucher metadata,
invalid transfer payloads, blocked recipients and insufficient escrow.
`tests/settlement_proofs.py` tests rollback after either proof fails on a
closed channel. `tests/transfer_ack.py` checks binary result events and
refunds. `tests/settlement_data.py` compares escaped transfer data, invalid
JSON, refund validation and recovered CheckTx panics across acknowledgements,
timeouts and timeouts on close. `tests/settlement_gas.py` walks successive gas limits through
acknowledgements, forwarding and timeouts.

The two standard IBC networks exercise unordered ICS-20 channel creation,
native token escrow, voucher mint and burn, proof verification, acknowledgements,
timeouts, and single-hop packet forwarding. `tests/forward_failures.py` checks
rollback and error acknowledgements for missing or closed channels, missing
capabilities, sequences and connections, and disabled transfers. It also
checks transfer capability ownership on custom ports and the ICA host port.
ICS20 packet data and ICS27 channel metadata apply the Rust adapter's
128-level conversion limit and finite number checks before resolving
duplicate fields. Run `python tests/packet_fields.py` for receipts,
acknowledgements and timeouts with a shadowed field, and
`python tests/ica_metadata.py` for the channel upgrade path.

Run `python tests/packet_unicode.py` for signed ICS20 packets containing
UTF-16 escape pairs, isolated surrogates and truncated UTF-8 in the memo,
receiver, sender and denomination. The JSON decoder emits a replacement
character for each invalid byte, as in Go's encoding/json.

Forwarding includes retries, refunds, ordered next-hop JSON and selected
metadata error acknowledgements. `tests/forward_retry.py` compares timeout
and timeout-on-close callbacks for malformed memos, insufficient escrow,
refund amounts and recovery after a failed transfer. `tests/forward_refund.py`
checks final refunds, recovery addresses, channel capabilities and voucher
traces for error acknowledgements and timeouts.


Governance can recover frozen or expired Tendermint clients using a higher
active substitute. Recovery copies the new consensus state, processed time
and height, and iteration index. Solo-machine recovery requires a new key.
`tests/gov_recovery.py` compares proposal outcomes, rollback, client queries
and committed roots against celestia-rs on v9 and v10.

The edge and upgrade IBC fixtures default to app version 10 when consensus
parameters omit it. The runtime only schedules IBC software upgrades via
governance. Direct transactions of that type are rejected during ante.
Imported proposals run message validation before the circuit breaker and
check module authority on direct and delegated actions. `tests/gov_upgrades.py`
covers software upgrade scheduling and rollback, channel capabilities,
connection checks and the ICA host's rejection of local initiation.

### Proof retention and query simulation

The default signed server retains proof access at historical heights.
The test harness uses `abci-signed-latest` to match the Rust in-memory
store's latest-height proof behavior. This option limits proof requests
without reclaiming IAVL nodes. Queries include IBC relayer lists, packet
sequences, signal tallies, upgrade plans, and missing account and proposal
responses. At the latest committed height the transaction simulation service
accepts mixed signers for bank sends, staking creation and delegation,
distribution, ICS-20 transfers, Fibre, authz and feegrant messages. It
discards simulated writes and skips signature verification. Run
`python tests/simulate_grants.py` to check sponsored fees, allowance
exhaustion, message restrictions and rollback after failed sends.

Run `python tests/signed_mixed.py` to simulate each mixed transaction
twice, then commit the signed transaction. The suite compares gas, message
responses, events and application hashes against celestia-rs. It also tests
failed simulations followed by execution at the original account sequence.
The ABCI router checks IBC messages before running the ante handler.
The standalone ante vectors exercise the handler independently.

### Block inclusion proofs

Query `/custom/txInclusionProof/<index>` or
`/custom/shareInclusionProof/<begin>/<end>` with a protobuf Tendermint Block
in the ABCI request data. The share interval excludes the end index and must
stay within one namespace. These stateless queries reconstruct the supplied
block, so the caller must check the proof against a trusted data root.
They use the same ordered lanes and maximum ODS width of 128 as the builder.
Run `python3 tests/inclusion.py` after building both executables and the Rust
oracle to compare full ShareProof values and query errors.

### Transaction wire validation

The signed server checks the TxRaw envelope, nested protobuf fields, Any
interfaces and v9/v10 wrapper rules before admission or execution. The
registry covers 391 message descriptors. To regenerate it from the reference
checkout, run `python3 tests/generate_registry.py ../celestia-rs`.
The verifier uses RustCrypto p256 for compressed P-256 public key parsing.

After running `tests/oracle.sh` and `./build-signed.sh`, run
`python3 tests/decoder.py`. This compares acceptance and complete decoder
error strings on 4,968 vectors with live celestia-rs. The command
`target/celestia-signed tx-wire` reads length-prefixed transactions and writes
one length-prefixed diagnostic per input. Empty diagnostics mean wire
validation succeeded. The test does not compare re-encoded transactions or
establish that the ante handler accepts the transaction. The numeric validator
caps the reported bit length at 321 for larger out-of-range integers.

Run `python3 tests/ante_errors.py` to compare CheckTx and FinalizeBlock for
23 malformed transactions on each of the v9 and v10 empty networks. These
cover decoder exceptions, missing fee fields, signer counts, timeouts,
memo length and early gas exhaustion.

`python3 tests/signed_invalid.py` submits five signature mutations before
the original valid transaction on seven recorded networks. It compares
both CheckTx and FinalizeBlock responses, including signer addresses,
failure gas and the state root after recovery.

### Threshold accounts

The signed application verifies LegacyAminoPubKey accounts with secp256k1
leaves. It derives the address from the Amino public key tree and checks
the threshold and bit array at each nested level. Members can mix direct,
legacy Amino and auxiliary signatures for supported messages. A DirectAux
member signs the complete threshold public key and the owning account's
sequence. The fee payer cannot use an auxiliary signature. Run
`python3 tests/multisig_aux.py` for mixed modes with a separate payer in
CheckTx and FinalizeBlock. Run `python3 tests/signed_multisig.py` for nested
thresholds, nonconsecutive keys, aggregate events, gas and rejection tests.

### Ante gas boundaries

Run `python3 tests/ante_vectors.py` with zstd installed to exercise the
1,633 gas vectors, 21 key cases, 120 Amino signing vectors and 412 Celestia cases in the celestia-rs conformance fixtures. The offline
`ante-vectors` command loads account and balance records into isolated
caches. Tests compare gas wanted and consumed, priority, error codes and
text, events, and the changed key-value pairs. Reads and writes charge the
flat fee, key bytes and value bytes separately. Sponsored fees meter both
allowance reads, allowed-message checks and the final write or revocation.
Run `python tests/feegrant_gas.py` for v9 and v10 rollback comparisons. Fibre
signature gas includes a fixed charge plus a charge for each validator slot.
The escrow and signature checks use an independent meter in CheckTx.

The Celestia vectors exercise genesis account numbers, transaction wrapper
sizes, rechecking blob shares against governance limits, nested messages,
and parameter restrictions. The fixture runner models the SDK harness's
outer panic reports separately from the ABCI server. It also preserves
the Go spelling of the unsupported textual signing mode error. The
signed ABCI server reports the celestia-rs wording. Rechecking a transaction
still requires a valid signature in the server.

The same command runs 184 basic SDK cases. The Go-generated fixtures
include coin amounts in negative-fee errors and replace each invalid
UTF-8 byte in binary address diagnostics. The offline adapter reproduces
that formatting. ABCI keeps the live celestia-rs error format, which
omits the negative amount. Run `python3 tests/ante_errors.py` to check
the live behavior.

The 526 execution-mode vectors include node fee minimums, multi-signer
simulation, and rechecks of previously admitted transactions. Only the
offline vector runner assumes prior admission on recheck. It has no
connection to a live chain or journal.

The complete suite includes 48 multisignature cases and 1,200 randomized
transactions for a total of 4,144 vectors. A multisignature account may
contain an unselected Ed25519 member. Selecting it consumes the Ed25519
gas charge and fails with the SDK unsupported-key error. Mixed messages
share the ordered signer list. The app checks every selected signature
before persisting any signer updates.

The Fibre certificate tests compare CheckTx responses for altered signatures,
missing escrow, insufficient voting power, excess signature slots and gas
exhaustion. Run `python tests/signed_promises.py`, `python tests/fibre_admission.py`
and `python tests/proposal_fibre.py` to check admission, proposal validation
and settlement against Rust.

### Historical mainnet transactions

Run `tests/oracle.sh` and `python3 tests/mainnet_ante.py` to execute all
1,062 signed transactions in the celestia-rs mainnet ante corpus. The
Rust harness initializes each case from the recorded accounts and balances
and exports the pre-transaction keeper bytes. Rattle independently computes
the result. The test checks current SDK acceptance, gas, priority, event
names and attributes, account records and balances, plus the original v6
signer sequences and balances. This checks authorization and fee handling
only. It does not reconstruct historical blocks or compare v6 gas.

## ABCI state sync

Use the signed executable with a trusted chain ID and a fresh optional journal.
The regular ABCI commands keep snapshot import disabled.

```sh
target/celestia-signed abci-signed-snapshots CHAIN_ID [JOURNAL]
target/celestia-signed abci-signed-snapshots-tcp CHAIN_ID PORT [JOURNAL]
python3 tests/snapshots.py
python3 tests/snapshot_retry.py
python3 tests/snapshots.py --tcp
```

ListSnapshots builds one format-3 image at the latest committed height.
LoadSnapshotChunk serves up to 10,000,000 bytes per chunk. The receiver
requires an empty application and a trusted app hash from the caller.
On a digest mismatch it returns the submitted chunk index and sender
for retry. The ordered digests determine the position of each chunk.
It checks chunk digests, the compressed stream digest, IAVL structure,
the reconstructed multistore root and, when present, the staking history
header. Chunks have the same bytes as those of a Go node of the same height,
as long as Go 1.26 builds it. celestia-rs compresses the same items differently.
An import works on one chunk at a time, so it can load a Mainnet snapshot.
An export with a home directory has no size limit. Without one it stays in
memory, up to 128 MiB of compressed data.

Only a completed restore enters the chain-specific journal. Restarting
during transfer requires a fresh offer. The restored height is the oldest
available state. After building the Rust oracles with tests/oracle.sh,
the snapshot tests round-trip each devnet through the celestia-rs importer,
recompress and split the stream, exercise retries and restarts, and compare
the remaining FinalizeBlock and Commit replies byte for byte.

Check a snapshot directory of a Go node, with files named `0`, `1` and so on:

```sh
target/celestia-signed snapshot-check DIRECTORY HEIGHT CHAIN_ID APP_HASH
```

### State database

`--state=DIRECTORY` keeps the state on disk, so that a restart does not
replay the journal:

```sh
target/celestia-signed abci-signed-snapshots CHAIN_ID --state=DIRECTORY
python3 tests/state_database.py
```

All of the state stays in memory: about 4.4 GB for Mainnet. The directory
holds a checkpoint of the tree and a log of the later changes. Each block
appends one hashed record and syncs it before the commit returns. When the
log passes `--state-log-bytes`, the node writes a new checkpoint in small
parts, one for each block, and then removes the old files. A torn last record
is dropped, and the block runs again. Any other damage stops the node.

### Peer state sync

The signed binary serves SDK snapshots on CometBFT channels 0x60 and
0x61 over authenticated loopback connections. Use an independently
trusted app hash for the exact committed height being restored.

```sh
target/celestia-signed snapshot-listen CHAIN_ID SOURCE_JOURNAL PORT [COUNT]
target/celestia-signed snapshot-fetch CHAIN_ID PEER HEIGHT APP_HASH_HEX DEST_JOURNAL
target/celestia-signed abci-signed-snapshots CHAIN_ID DEST_JOURNAL
```

The listener replays a closed chain-specific snapshot journal and prints
its temporary peer address. It prepares the latest committed snapshot by
default. COUNT can request up to ten recent heights within a combined
128 MiB compressed limit. For a running application, add
`--snapshot-port=0` to `abci-signed-snapshots-tcp`. Its peer address goes to
stderr. The ABCI socket address stays on stdout. The peer serves the latest
ten retained snapshots, respecting the same schedule and pruning as ABCI.
A snapshot pruned during download can return a missing chunk.

The client pins the peer and chain, selects the requested height and
format, and retries each digest mismatch up to twice. It applies the
chunks through the ABCI restore path. It opens the destination journal
only after verifying the reconstructed commitment. Existing initialized
journals cannot be replaced. This command restores the application only.
The caller still needs a trusted consensus state and block history to
resume a validator.

Build both oracles with `tests/oracle.sh` and `tests/peer_oracle.sh`.
Run `python tests/state_peer.py --all` to test both sides of the wire
against celestia-rs transport and protobufs on 32 devnets. The test also
compares post-restore ABCI replies with the Rust application.
`python tests/live_snapshots.py` covers pending blocks, retention and restart.

### State-sync consensus checkpoint

```sh
target/celestia-signed snapshot-state CHAIN_ID HEADER_HASH_HEX
target/celestia-signed snapshot-bootstrap CHAIN_ID HEADER_HASH_HEX PEER DEST_JOURNAL
```

To build the request from a trusted Celestia HTTP RPC server, run

```sh
target/celestia-signed snapshot-request CHAIN_ID HEADER_HASH_HEX HOST:PORT H TRUST_NS DRIFT_NS > checkpoint.bin
```

This reads `signed_block` at H through H+2 and `consensus_params` at
H+1, then verifies the checkpoint before emitting its framed request.
It uses the system clock by default. For historical tests only, append
a UTC timestamp such as `2025-01-01T00:00:00Z`. Use a trusted network
or a local tunnel for this plaintext endpoint. The validator priorities
come from the server. Obtain the pinned header hash independently.
Refresh the request when starting the observer to recheck expiration.

For an independent cross-check, supply two distinct RPC addresses separated
by a comma in either `snapshot-request` or `--checkpoint-rpc`, for example
`127.0.0.1:26657,127.0.0.1:36657`. Both providers must answer and pass
verification against the pin and the same clock reading. All three headers
and the reconstructed state, including validator priorities, must agree.
The two commits can contain different valid signature subsets. Choose
independently operated sources. Different addresses alone do not ensure
independence.

Supply a trusted block header hash at snapshot height H. The state and bootstrap commands
read one varint-framed protobuf request from stdin.

| Field | Value |
|---|---|
| 1, 2, 3 | Tendermint LightBlock at H, H+1 and H+2 respectively |
| 4 | ConsensusParams for H+1 |
| 5 | Trusting period in nanoseconds |
| 6 | Current time as a protobuf Timestamp |
| 7 | Maximum clock drift in nanoseconds |

The verifier checks the trust window, chain, signatures, validator roots,
parent links and consensus hash. It uses the app hash and last results
from H+1. The output contains three frames in order, the consensus State,
its state-store export, and the block-store export containing the seen
commit. This assumes initial height one. Supply trusted validator priority
metadata and time inputs. The validator hash covers public keys and power.

The offline command checks the block limits covered by ConsensusHash.
The network command also fetches the application snapshot and compares
all five consensus parameter groups to the restored keeper before
publishing the journal. The exports do not include historical block bodies.
Run `python tests/snapshot_bootstrap.py` to compare the serialized state
and both database exports to the Rust node stores, then replay later blocks
on the restored app.

Run `snapshot-catchup CHAIN_ID HEADER_HASH_HEX BLOCK_PEER SOURCE_JOURNAL TARGET_HEIGHT`
with the same request and the journal restored at H. The peer must also
have the child of the target block to verify its commit. The command
leaves the source journal unchanged and emits four varint-framed records
in order — updated consensus State, state-store export, block-store export
and a new snapshot journal. The block store starts at H+1. Verification
fails if evidence requires unavailable history before the checkpoint.

Use `--snapshot-chain=CHAIN_ID` on archive RPC, REST and gRPC commands
when opening the new journal. Pass frame three as BLOCKS and frame two
as STATE where required. The application has a root at H, while block
queries and searches begin at H+1. Run `python tests/snapshot_bootstrap.py --grpc`
with grpcio installed to compare the recovered archive to a full replay.

### Serve snapshots from an observer

Use `observe-http PORT LOG --sync-port=0 --snapshot-port=0` to expose
block and snapshot peers alongside RPC. With these flags the observer
prints the RPC address, block peer ID and address, then snapshot peer ID
and address to stderr. The defaults serve the latest ten application
heights. Set `--snapshot-interval=N --snapshot-keep-recent=K` to change
the schedule. A light checkpoint at H also needs blocks H+1 and H+2.

Add `--home=DIR` for persistent chunks in `DIR/data/snapshots`. The
observer checks the hashes of saved chunks, makes the missing snapshots
of retained heights, and makes new ones in the background, as described
for the snapshot server below. In-memory images are generated on demand,
which holds the app lock and can delay RPC and block processing. Use `python tests/observer_snapshots.py`
to test both modes through restart and a retention change.

### Resume a live observer

Pass `--checkpoint=CHAIN_ID/HEADER_HASH_HEX/SOURCE_JOURNAL` to
`observe-stream LOG` or `observe-http PORT LOG` with the original
snapshot journal at H. Supply the same framed light-block request as
`snapshot-state` on each startup. The initial reply is ABCI Info at H.
The observer verifies the checkpoint, replays its separate log, and then
applies new decisions. A changed checkpoint requires a separate log.
Use a current trusted clock reading on restart.

For automatic startup, use a trusted loopback RPC provider and an
independently pinned header. The observer uses the system clock and
fetches the checkpoint on each start, leaving stdin available for commands.

```sh
target/celestia-signed observe-http 26657 observer.log \
  --checkpoint="$CHAIN/$PIN/app.journal" \
  --checkpoint-rpc="$RPC_ADDR/$HEIGHT/$TRUST_NS/$DRIFT_NS" \
  --snapshot-from="$SNAPSHOT_PEER" --follow="$BLOCK_PEER"
```

Use HOST:PORT for RPC_ADDR and nanoseconds for the trust period
and maximum clock drift. With `--snapshot-from`, the observer downloads
the snapshot only if the journal path is absent. It verifies the restored
app hash and consensus parameters against the checkpoint. Existing journals
must already match. Either option can be used independently with `--checkpoint`.

Before serving HTTP or signing, the observer needs at least one
post-checkpoint decision from the log, `--sync-from=PEER/TARGET_HEIGHT`
or `--follow=PEER`. Continuous following waits for the first block
and its child before serving. Keep the original journal for restart.

For a stopped observer, run
`checkpoint-store CHAIN_ID HEADER_HASH_HEX SOURCE_JOURNAL LOG` with
the framed checkpoint request on stdin. It checks that the log starts
with the verified state, replays the decisions and emits the same four
frames as `snapshot-catchup` (consensus state, state database, block
database and updated journal). Both source files remain unchanged.
Genesis logs use `observe-store` instead.

## Consensus write-ahead log tools

With `--solo=HOME` or `--validator=HOME`, pass `--consensus-wal=on` on
each start to record local signed proposals and votes in
`HOME/consensus.wal`. Each record is synced before the signed message
leaves the signer. EndHeight markers follow the durable observer log.
Startup checks checksums, message order, chain-bound signatures and the
last signing position. It can restore a missing final marker from the
observer log. Signed messages must follow the marker for the preceding
height. Startup rejects interior gaps between signed heights, damaged
records and signer state behind the WAL.

The file grows without rotation. It omits inbound peer traffic and timer
events. Recovery still needs the observer log, validator state and round
checkpoint. Run `python tests/signer_wal.py` after rebuilding the nodestore
oracle to compare the records with the Rust WAL codec.

These offline commands use the CometBFT consensus WAL format, separate
from the signed ABCI journal. They read stdin and never edit log files.

- `wal-encode` adds big-endian CRC32C and length headers to varint-framed
  TimedWALMessage protobufs.
- `wal-prefix` extracts complete records up to the first damaged record.
- `wal-search HEIGHT [SIZE_LIMIT]` takes varint-framed segments, oldest
  first, ending with the active head. A positive limit models repeated
  pruning without deleting files. Its protobuf response contains a found
  flag (1), raw following records (2), corruption text (3), number of
  discarded segments (4), and retained bytes (5).

Run `python3 tests/wal.py` for the celestia-rs corpus. These tools check
framing and message envelopes. Full consensus message validation and
replay into a running consensus engine are still outstanding.

## Block propagation

The signed build includes offline block-part commands. These operate on
64 KiB consensus parts. The GF(256) path uses Rattle interpolation in
the polynomial basis for up to 128 original parts. Larger sets use
reed-solomon-simd via the Rust adapter, with a cap of 2,049 original parts.

- `parts-encode` reads block bytes. The output protobuf contains final
  part length (1), original and parity proof sets (2 and 3), and repeated
  parity bytes (4). A proof set contains root (1) and repeated proofs (2).
- `parts-decode LAST_LENGTH ORIGINAL_ROOT PARITY_ROOT` accepts trusted
  hex roots and varint-framed original then parity parts. Empty frames
  indicate missing parts. Output is the recovered block after checking
  both roots.
- `parts-proofs` builds a proof set from concatenated 32-byte leaf hashes.
- `parts-compact CHAIN_ID PUBLIC_KEY_HEX` verifies the outer compact
  block signature and returns the domain-separated document. Consensus
  proposal authentication and part root checks are separate steps.
- `parts-txs BLOCK_LENGTH` accepts repeated field 1 messages containing
  start offset (1), exclusive end (2) and transaction bytes (3). It emits
  fully covered parts as repeated field 1 with index (1) and bytes (2).

Run `python3 tests/propagation.py` for the reference propagation corpus.
These commands do not connect to peers.

## Validator transcript checks

The signed build's `canonical CHAIN_ID` and `canonical-extension CHAIN_ID`
read an encoded consensus vote or, for the first command, a proposal.
They return the length-delimited CometBFT signing document.

`validator-audit CHAIN_ID ED25519_PUBLIC_KEY_HEX` reads varint-framed votes
and proposals in signing order. It verifies public signatures, including
extensions on non-nil precommits, rejects regressions and conflicts, and
reuses the original timestamp on retries. Each framed result contains
an error if applicable (1), followed by last accepted height, round,
step, document, signature and timestamp (2 through 7). State is scoped
to the input stream. The checker cannot sign or protect a live validator
against double signing. Run `python3 tests/validator.py` for recorded
transitions and signature rejection tests.

### Local test validator

Run `target/celestia-signed validator-init DIR CHAIN_ID` once with a new
directory on a local filesystem. It writes the 32-byte Ed25519 public key
to stdout. Keep the directory private. The signing key is unencrypted.
Use disposable test networks only.

`target/celestia-signed validator-sign DIR CHAIN_ID` accepts varint-framed
`tendermint.privval.Message` over trusted stdin and returns framed replies.
It supports public key, ping, vote and proposal requests. Raw signing is
disabled. The caller controls consensus decisions. The service checks the
chain and signing order, restores timestamps for retries and signs vote
extensions independently. Rattle implements the protocol and state machine.
The Rust adapter calls ed25519-dalek for key derivation and signing.

The service holds an exclusive directory lock, checks the saved signature
and atomically replaces and syncs the last signed message before replying.
The directory format is specific to this build. Never copy a key to another
signer or roll the directory back. Local checks cannot detect a restored
older valid state. Run `tests/privval_oracle.sh` then `python3 tests/privval.py`
to compare with Rust FilePv and exercise lock contention and write failures.

### Single-validator development chain

Start `target/celestia-signed observe-stream LOG --solo=DIR` or
`observe-http PORT LOG --solo=DIR` with the validator directory above.
Use a genesis with exactly that validator. The usual observer initialization,
queries, mempool and draft commands are available. In this mode a framed
field 8 containing a protobuf Timestamp requests one height. Supply a vote
time later than genesis and increase it on every height. External decisions
and peer traces are disabled.

For timed production, run the signed executable with
`observe-http 26657 LOG --solo=DIR --genesis=FILE --block-ms=1000`.
The server binds to loopback and produces blocks until stopped. With these
flags it needs no stdin and sends no ABCI output to stdout. RPC broadcasts
use the same pool as block production. Vote times use the later of the
system clock and the preceding vote time plus the configured interval,
starting at genesis. This may put test blocks ahead of wall time.
The default status reports the local validator. A supplied public config
must match that key. Run `python3 tests/solo_http.py` for a loopback
broadcast and restart test.

Each step prepares a proposal from the pool, runs ProcessProposal before
signing, signs the round-zero proposal, prevote and precommit and feeds
the parts and votes into the observer. A successful height returns the
usual three framed ABCI replies. The log holds the signed transcript and
can be replayed with `observe-chain`. Restart with the same genesis, log
and directory. If a signing round was interrupted, the next step resumes
its saved block and timestamp. A torn observer log fails closed. This mode
does not implement a multi-validator reactor. `python3 tests/solo.py`
checks interrupted heights and compares execution with the Rust node
store and application oracles.

## Independent validators

`target/celestia-signed observe-stream LOG --validator=DIR` runs one
participant with its own validator-init directory, application, pool and
synced decision log. Use a separate process, directory and log per key.
The same flag works with `observe-http PORT LOG`.

### Direct validator mesh

Run `tests/consensus_cases.sh` after building both executables and
the ABCI, RPC, peer and nodestore oracles. The suite starts loopback validators
with temporary identities and compares signed votes, decisions and ABCI
results with celestia-rs.

For a local group of 2 to 33 nodes, choose a fixed loopback port and a
private home directory per node. Generate or read each transport identity
with `target/celestia-signed round-id HOME`. This uses the same persistent
peer key as a round listener. Each validator still needs its own consensus
key and signing state. For example, with two existing validator directories
and an agreed genesis, create a roster with

```sh
printf '%s@127.0.0.1:27701\n' "$(target/celestia-signed round-id first)" > mesh.txt
printf '%s@127.0.0.1:27702\n' "$(target/celestia-signed round-id second)" >> mesh.txt
```

Start one process per terminal with the same roster, including the local
endpoint in each copy.

```sh
target/celestia-signed observe-http 26657 first.log --genesis=genesis.json --validator=first --home=first --round-port=27701 --round-mesh=mesh.txt
target/celestia-signed observe-http 26658 second.log --genesis=genesis.json --validator=second --home=second --round-port=27702 --round-mesh=mesh.txt
```

Each pair establishes one authenticated connection. The higher ID dials
the lower ID. Startup waits for every listed peer, by default for 30 seconds
plus any handshake already in progress. Set `--round-start-ms=N` to change
the wait. A node behind its neighbors fetches missing decisions from the lowest
ID at the greatest advertised height. During startup each node shares its
direct links on mesh channel 0x24. Nodes calculate the graph diameter and
use that many exchange passes, with a minimum of two for interrupted
delivery. The announcements never add addresses or confer voting power.
A newly caught-up neighbor can serve the history to another peer. Each decision goes through the same
signature checks and ABCI execution as relay catch-up. The mesh exchanges
round proofs, proposals, block parts and signed votes concurrently across
links. Before forwarding, validators verify signatures against the current
committee, check active vote extensions and require a signed quorum for
prior-round proofs. After direct delivery, peers announce the validator indexes they
have seen using Comet HasVote messages and send missing votes to each
other. Peers with a proposal also forward its signed header, parts and
proof to neighbors that missed it. A four-node ring test exercises both
paths by omitting the link between each pair of opposite validators.
A four-node line also exercises three-hop history, block and vote delivery.
For sparse tests each roster must include its own node and its direct
neighbors. Use reciprocal links and keep the graph connected. Topology is measured at startup and after a group reforms.
Losing a link can increase the distance
beyond the number of forwarding passes or partition the group.
Each node checks voting power against the on-chain committee,
including validators omitted from the roster.

Use `--round-timeout-ms=N` to bound socket idle time after synchronization.
With `--round-reconnect-ms=N` on every node, loss of quorum triggers
another connection attempt to the roster. The mesh waits up to N
milliseconds for all configured links, then repeats topology discovery,
history synchronization and round recovery. Handshake timeouts apply
separately. The group stops if the roster remains unavailable. Run
`python tests/round_regroup.py` for recovery after half the validators
go offline.

The same reconnect option keeps mesh listeners open while the connected
validators still have quorum. Between heights, nodes check for returning
peers on their pinned endpoints. They announce a return on channel 0x25
across the surviving links, wait up to N milliseconds for the full roster,
then measure the topology and synchronize history before voting again.
All peers must agree on enabling this option. A partial return can still
time out if other missing endpoints remain offline. Run
`python tests/round_rejoin.py` for full and ring meshes with a validator
returning as either the dialer or the listener.
A connected observer can start voting at the height a staking update
takes effect. A retired voter continues following without signing.
Mesh mode uses fixed membership for connections and cannot be combined
with `--round-peer` or `--round-size`. Run
`python tests/round_mesh.py` for restart, missed proposers, weighted
quorum and Rust comparisons with and without vote extensions.

### Networked test group

Start the relay with one validator and an agreed genesis. Each remaining
validator uses its own key directory and log and the relay address from
stderr. For example, with two validators and the same genesis file, run
one command per terminal, substituting the printed ID and port.

```sh
target/celestia-signed observe-http 26657 first.log --genesis=genesis.json --validator=first --round-port=0
target/celestia-signed observe-http 26658 second.log --genesis=genesis.json --validator=second --round-peer=ID@127.0.0.1:PORT
```

The relay waits for one connection from each other participant. By default
every validator participates. To run three of four validators, pass
`--round-size=3` to all three nodes. The group size includes the relay.
Alternatively set `--round-start-ms=N` only on the relay to begin the
first round after a positive discovery window, or sooner if every signer
connects. This bounds waiting for new connections. An in-progress handshake
has its own timeout. Unfilled slots stay available for late signers.
Quorum still requires more than two thirds of the full committee's voting
power. At startup the relay compares the next height requested by each
peer with its local height. If behind, it fetches decisions from the most
advanced peer first. It can switch sources on a transport failure. The
relay then serves missing decisions to the other validators. A returning
validator fetches missing blocks on channel 0x40 before signing. It verifies
the extended commit when active and otherwise reconstructs the commit from
signed precommits. Each accepted decision goes through the usual ABCI and
log append path. A signer several rounds behind can recover from the latest saved
precommit timeout at the same height. It checks the certificate round,
signatures and full committee quorum before rotating the proposer across
the gap (up to one million steps). The original round of a local lock
is preserved. Only use trusted local peers. The relay forwards CometBFT proposals, 64 KiB parts, prevotes and
precommits on channels 0x20 through 0x22. Each validator checks the parts,
committee, signed votes, parent and ProcessProposal before advancing.
If the elected proposal is missing, each validator prevotes its locked block
or nil when unlocked. A split or a nil majority permits a nil precommit.
After the precommit timeout, a quorum can advance to the next round
with a nil majority or a split vote. A majority for a block requires a
decision. Validators retain their local locks across the transition.
A locked proposer can repropose its block and send the prior prevotes
after the block parts.
Every recipient verifies the earlier round, signatures, voting power and
block ID. To switch its prevote to a different proposal, a locked signer
requires a verified prevote majority from a later round than the lock and
earlier than the current round. Otherwise it prevotes the lock. A current
prevote majority can then renew the lock or authorize a precommit for
the different proposal after validation. A newer
nil prevote majority also releases the lock, even if the validator already
precommitted nil on a split. A late prevote majority for an accepted
proposal updates the valid block while preserving the signed nil precommit.
An unlocked proposer can reuse that block after restart by presenting the
saved prevotes. A display-only checkpoint from an older build lacks this
proof and cannot authorize a reproposal.
Before the next proposal, participants share their locked blocks or newer
valid blocks, including certificates held by unlocked voters, over the
block sync channel and the associated signed prevotes on the vote channel.
The relay forwards the highest reported proof round. The proposer
validates this candidate before signing. Without a proposer, a validator
renews its lock if the current prevotes certify that same block. A fresh
precommit majority can then decide the block supplied over the sync channel.
If the proposer disconnects, any recipient with the signed proposal,
block and required proof can retransmit them on restart in the same round.
The relay accepts identical copies and stops on conflicting proposals.
If a restart finds a saved nil vote, the signer replays that vote and
checks any late proposal against the current prevote majority. Split votes
with quorum permit a nil precommit or a round transition. Run
`python tests/round_split.py` to check these paths with a late proposal,
a timed-out proposer and split prevotes or precommits. These tests and
the disconnect and membership tests reconstruct the signed precommits
and compare voting power and majority IDs with Rust's HeightVoteSet.

A group can still stall on conflicting checkpoints or missing block data.
After startup the relay reads votes, proposals and round proofs concurrently
in groups of up to 32 connections. It drops connections on socket read
or write failure. Set `--round-timeout-ms=N` on the relay to bound the
wait for a stalled validator, or on each spoke to bound the wait for a
stalled relay. This positive per-socket idle timeout
applies after initial synchronization. Allow time for block production,
proposal validation and signing. It is independent of the block interval.
The relay authenticates the first proposal and runs its local prevote
step before forwarding the block to waiting peers. Other peers receive
the block as they request it. A second, conflicting proposal stops the
round even if some participants have already persisted a prevote.
The relay verifies each arriving vote and sends it to connected validators
that have already voted. New arrivals receive the earlier votes. Each
validator assembles the batch in committee order. A round step marker
still ends each phase after the reads finish or time out. Run
`python tests/round_stream.py` with the Rust peer oracle to check delivery
while one peer delays its proposal request or prevote. The test covers
both relay and spoke proposers.
Use the same protocol version on every participant. Each signer checks
the collected votes against the full committee. By default, losing quorum stops
the group. Invalid messages still stop the exchange. The schedule is
synchronous. Peer selection can use a pinned address or a trusted seed.

For a restartable relay, give it a fixed port and `--home=DIR`. On each
spoke use `--round-reconnect-ms=10000` with the pinned `--round-peer`
address. This optional retry window covers initial dialing and redialing
after a transport failure or insufficient voting power. Each connection attempt has its own socket
timeouts. Restart the relay with its original home, signer and log.
Run `python tests/round_net.py` for both sync directions, including
a relay six blocks behind and a signed blob transaction. Each spoke checks
the pinned identity and synchronizes again before voting. Run
`python tests/round_reconnect.py` for two relay restarts during one run.

To recover from quorum loss in place, set `--round-reconnect-ms=N` on
the relay and all spokes. The relay drops incomplete exchanges, keeps
its listening endpoint and waits up to N milliseconds per attempt for
the group to reform. Attempts repeat while power is insufficient. Signers
replay their saved votes and verify all decisions against the full set.
Run `python tests/round_regroup.py` to take half the committee offline,
check that the chain stops and restore the same validators with and
without the elected proposer among the returning signers.

If the other validators retain quorum, restart a disconnected signer
with its original key, log and relay address. The relay checks for
replacements between heights, up to the configured group size. It sends
missing decisions before the group exchanges round certificates. This
catch-up is synchronous, so a returning peer can delay the next proposal.
The network follows committed staking updates. Without an explicit
`--round-size`, the number of available signer slots follows the active
validator set. Start the added validator with the same genesis and relay
address when its membership takes effect, two heights after the staking
transaction. A removed validator stops signing at the new height. A departing spoke
exits, while a departing relay continues forwarding proposals and votes
and verifying decisions. A relay can also start with a validator-init key
outside the committee. In that case the relay waits for all configured
signers, without counting itself toward `--round-size`.
Run `python tests/round_membership.py` to compare both transitions against
the Rust nodestore and application.
Run `python tests/round_disconnect.py` for proposer loss, live rejoining
and quorum loss with and without vote extensions. This includes paused processes that keep
their sockets open. Run `python tests/round_power.py` to check unequal
power, including the exact two-thirds boundary, against Rust.

Use `--block-ms=1000` for the default delay and `--stop-height=HEIGHT`
for an inclusive stop after commit. Start every validator again with its
original log and key and the new relay address. Use the separate CAT
options for transaction relay. Run `python tests/round_net.py` with the
nodestore and application oracles to check full and partial groups, missing
proposers, minority refusal, restart and a returning validator. Run
`python tests/round_recovery.py` to interrupt a nil round after only one
participant has persisted the next proposal and then reconnect the group.
The test includes split prevotes and precommits, a locked proposer acting as relay or
spoke, a different validator sharing its lock with the new proposer,
Rust verification of the reproposal and its prevote certificate,
and ABCI comparisons after restart. Two-round cases exercise lock release
by a nil majority and by a newer block certificate at the proposer or a peer.
A three-round gap tests a lagging relay or spoke that supplies the locked
block after catching up, with and without vote extensions. Another case
accumulates three locks on the same block over three rounds and commits it
after the fourth validator goes offline as proposer. Additional cases
restart with a competing proposal and either one or three locked voters.
A recipient can also recover a signed reproposal and its proof when the
proposer goes offline. Both consensus RPC views retain the supporting
prevotes at their original round after restart.

### Coordinated stdin

Without round networking, a trusted coordinator drives the signer over
stdin.

After InitChain, send a framed message with nested field 9. Its fields are
height (1), stage (2), vote Timestamp (3), proposed Block (4), signed
Proposal (5), repeated signed Votes (6), round (7, default zero) and
repeated prevotes for the proposal’s proof-of-lock round (8).
Each call returns one frame.
An error in a step returns text in field 15.

| Stage | Input and result |
| --- | --- |
| 0 | Return current height (1), ValidatorSet including proposer (2), local public key (3), round (4), saved precommit quorum (5), a carried lock (6), a newer valid block certificate (7) and a received signed proposal with its block and proof (8) when present. |
| 32 | Elected proposer prepares a block at this height. Returns signed proposal (1), block (2) and prior prevotes (3) for reproposals. |
| 1 | Check the signed proposal, block, parent commit and ProcessProposal. Return prevote (1). |
| 2 | Verify the proposal again and require prevotes for this block exceeding two thirds of voting power. Return precommit (1). |
| 3 | Supply the block and precommits. Return the decision with block (1), commit (2) and extended commit (3) when active. |
| 4 | When a proposal is missing, prevote the carried block or nil if unlocked. |
| 5 | After a local prevote and timeout, supply more than two thirds of prevote power. Without a proposal, a majority for the locked block renews the lock. Return the signed precommit (1) and flag a newly released lock (4) or a late valid block (5). |
| 6 | On timeout, require precommits exceeding two thirds of voting power in the specified current or later round, with no block majority. Persist the next round and return its rotated ValidatorSet (2). |

A block prevote can be followed by a nil precommit after a split.
A proposal received after stage 4 can still reach stage 2 if the current
round has a verified prevote majority for that block and the validator
has yet to precommit. This preserves the original local prevote and
rechecks the proposal signature, block, and ProcessProposal. A carried
lock contains the block (1), prior round (2) and repeated prevotes (3).
A proposer can use stage 32 with this block in field 4 and its
prevotes in field 8. If a
proposal has a nonnegative proof-of-lock round, pass each stage 32
response field 3 as field 8 in both stages 1 and 2. For signing, supply
a timestamp later than the block time. A restart reuses the checkpointed
timestamp and block. Stage 3 only assembles a
decision. Send that decision in outer field 7 to each process to verify,
execute and commit it. Deliver the same commit to all participants.
Run `python tests/participants.py` for a four-process example, including
incomplete quorums, interrupted rounds and Rust ABCI comparisons.

## Commit verification

`target/celestia-signed verify-commit CHAIN_ID VALIDATOR_ROOT_HEX` accepts
a protobuf with a validator set (1), commit (2), expected height (3) and
expected block ID (4). Supply the root and target from trusted inputs.
It checks every non-absent Ed25519 or secp256k1 precommit, including nil votes, and
requires strictly more than two thirds of total voting power for the target.
It returns the commit hash. This command does not establish a trust anchor.

The same binary accepts `consensus TYPE` for structural checks on encoded
block_id, header, validator, validator_set, commit, vote and proposal
messages. These checks alone do not authenticate the messages.
`python3 tests/consensus.py` exercises the Tendermint reference vectors
and uses Python cryptography for independent signed quorum tests.

`python3 tests/commit_vectors.py` needs zstd on PATH. It compares 600
header hashes and both validation diagnostics, then checks 900 commit
hashes, structural validity and acceptance in five verification modes
against the celestia-rs corpus. The batch diagnostics commands
`consensus headers` and `consensus commits` take framed test records.
The latter deliberately runs verification independently of structural
validation to match the reference tests. Use `verify-commit` with a
trusted root and target to authenticate a commit.

## Light-block verification

`target/celestia-signed verify-light TRUSTED_HEADER_HASH_HEX` verifies a
candidate against a pinned header and returns its hash. Supply a protobuf
request with the following field numbers.

| Field | Meaning |
| --- | --- |
| 1 | Mode, 0 automatic, 1 adjacent, 2 non-adjacent, 3 backwards |
| 2, 3 | Trusted and candidate LightBlock messages |
| 4 | Trusted ValidatorSet for a non-adjacent jump |
| 5 | Trust period in nanoseconds |
| 6 | Current time as a protobuf Timestamp |
| 7 | Maximum clock drift in nanoseconds |
| 8, 9 | Trust numerator and denominator |

The caller must control the pinned root, current time, mode and trust
parameters. Forward checks enforce expiry, time ordering, drift, commit
target and quorum. Non-adjacent jumps also check voting power overlap.
Backwards verification checks a direct parent link. It establishes no
freshness guarantee. The separate `consensus light` diagnostic accepts
reference harness inputs without pinning. Run `python3 tests/light_verify.py`
to compare verification decisions, expiry flags and trust level diagnostics.

## Complete block checks

`target/celestia-signed verify-block CHAIN_ID VALIDATOR_ROOT_HEX HEIGHT`
reads a protobuf with Block (1), ValidatorSet (2) and the commit for this
block (3). It checks the signed target against the expected chain, height
and root, recomputes the 64 KiB part set, rebuilds the data square with
threshold 64 and maximum width 128, and compares the DA commitment and
square size. It returns the encoded BlockID. This checks a single block.
It does not execute transactions, verify evidence against chain history,
or authenticate the previous block.

`python3 tests/blocks.py` checks 475 block codec vectors and 50 complete
devnet blocks, plus a freshly signed pair with matching and mismatched DA
roots. The framed `consensus blocks` command reports structural errors,
hashes, part metadata and transaction byte positions for codec tests.

## Transaction and result proofs

The signed binary provides `consensus txs` and `consensus results` for
varint-framed requests. Field 1 repeats transactions or ExecTxResult
messages. Transactions take a maximum encoded size in field 2. Responses
contain the Merkle root (1) and repeated proofs (2). Transaction responses
also include transaction hashes and wrapper kinds (3), encoded size (4)
and a size error when applicable (5). Deterministic results include
only code, data, gas wanted and gas used.

`consensus tx-proof ROOT_HEX` verifies a single TxProof and emits the
transaction hash. A transaction list root is distinct from the DA hash
in a block header. For a valid blob or index wrapper the proof commits
to the inner transaction, so it cannot authenticate attached blob bytes.
Run `python3 tests/txproof.py` for the reference corpus.

## Offline light client

`python3 tests/light_client.py` replays 196 scenarios using supplied
primary and witness responses, including sequential and skipping
verification, backwards links, failover, store restore and pruning. It
compares success or rejection, returned heights and hashes, trusted store
contents, provider roles, every requested height and the exact encoded
evidence recorded by the simulated providers. Error strings are local.
The signed binary's `consensus client` reads the framed scenario schema
in that test. Provider replies, clock values and preloaded trusted blocks
are supplied locally. There is no network transport, persistent client
store, timed witness retry or external evidence broadcast.

## Proposer rotation and consensus parameters

Run `python3 tests/proposer.py` for the recorded validator-set operations.
The weighted scheduler applies changes atomically, tracks the previous
proposer across copies, rescales and centers priorities, and breaks ties
by address. The replay compares full serialized state hashes, proposer,
power and priority commitments at each step. The signed executable takes
framed scenarios via `consensus valsets`. The diagnostic caps a single
increment operation at one million rounds.

`python3 tests/parameters.py` covers parameter validation, section updates
and vote-extension activation. The governance handler shares consensus
validation and activation-height transition rules while retaining the SDK
restrictions on changing block gas limits. The `consensus parameters`
command takes framed requests as encoded by the test.

## Signed vote collection

`consensus votes` reports structural validation, canonical bytes, signature
checks and normal and extended commit signatures. `consensus vote-set`
collects votes for one height, round and type against a trusted validator
root. Peer majority claims allow tracking alternative votes from a signer
who already voted. Claims do not contribute power. The collector emits a
commit only for a non-nil precommit majority.

Run `python3 tests/votes.py` and `python3 tests/vote_set.py` for the vote
and proposal corpus, reconstruction of 50 recorded commits, signed split
votes, peer claims, duplicate votes and extension activation. These are
offline framed commands, with request encoders in the two tests.

### Votes across rounds

`target/celestia-signed consensus height-votes` tracks both types of votes
across rounds at one height. A peer can introduce two untracked catch-up
rounds. The latest round with a two-thirds prevote majority becomes
available as the proof of lock when the local round reaches it.
The tracker allocates vote slots only for rounds with activity.

Each framed input supplies chain ID (1), height (2), validator set (5),
trusted validator root (6), extension activation height (7) and repeated
operations (8). Each operation has action (1), round (2), vote type (3),
peer (4), signed vote (5) or block ID (6). Actions 1–4 advance the
tracked round, add a vote, record a peer majority claim or read a set.
Each result contains repeated steps (1). A step reports the current
round, status, proof-of-lock round plus one and block ID (1–4), then
tracking status, power, quorum, full participation, majority ID and the
two bit arrays for all votes and the selected block (5–11).
Status bit 0 means a vote was added and bit 1 indicates an error.
Both can be set for a conflicting vote retained after a peer claim.

Run `tests/nodestore_oracle.sh` and `python tests/height_votes.py` to
compare 3,192 operations with the Rust consensus tracker, including
63-, 64-, 65- and 130-validator sets.

## ABCI chain audit

`target/celestia-signed abci-audit` takes framed InitChain followed by
pairs of ProcessProposal and FinalizeBlock. It requires consensus headers
and compares proposal metadata and the delivered transactions after blob
unwrapping. It checks data roots, previous block, app hash, deterministic
result hash, validator changes delayed by two heights, proposer membership,
commit flags and voting power, and consensus parameter commitments. It
runs the signed application and inserts Commit after each successful
FinalizeBlock. Output contains the framed replies, including Commit.
This is a consistency check on a trusted recording. ABCI does not carry
the validator signatures needed to authenticate the chain.

`python3 tests/chain.py` compares 1,866 commits to the live Rust oracle.
The synthetic evidence trace injects misbehavior only into FinalizeBlock
at height 20. The audit rejects that pair. The ibc-edge and ibc-upgrades
recordings omit headers and matching proposals and are rejected on their
first block. The ordinary standalone test still covers all 2,295 commits
because it checks application behavior without requiring a consistent
consensus transcript.

`./celestia abci-check TYPE` inspects an individual unframed request,
response or supported nested ABCI message, returning its kind or a
validation error. It checks selected semantics separately from server
dispatch, including vote extension messages. The application does not
generate vote extensions. Run `python3 tests/abci_types.py` for the
69 reference cases. `python tests/vote_requests.py` compares the full
exceptions returned by celestia-rs for both disabled vote extension methods
and verifies subsequent commits and journal restarts.

## Evidence verification

`target/celestia-signed consensus evidence` accepts framed protobuf requests.
Field 1 carries a CometBFT Evidence envelope. The response contains its hash,
height and repeated ABCI Misbehavior records in fields 1–3. Fields 4 and 5
report structural and historical errors. Treat the projection as untrusted
until both checks succeed.

Historical verification requires the chain ID in field 2, current height and
Unix nanoseconds in 3–4, age limits in blocks and nanoseconds in 5–6, and
store height in 7. Supply trusted records in repeated field 8 (height,
header, commit) and field 9 (height, validator set). Without a chain ID only
structural validation runs. This tool does not maintain an evidence pool.
`python tests/evidence.py` checks decisions, hashes, list roots and ABCI bytes.

## Part sets

`target/celestia-signed consensus parts` takes framed requests. Set field 1
to the part size (1–65,536). With block bytes in field 2 the response gives
the root in field 1 and repeated protobuf Parts in field 2. Empty blocks
return an error in field 6.

To assemble, supply the trusted total and root in fields 3 and 4 and repeated
Parts in field 5. Response field 3 gives each insertion outcome (1 added,
2 duplicate, 3 rejected). Fields 4 and 5 count accepted parts and bytes.
Only complete sets return block bytes in field 7. Omitting the total selects
structural checks alone. Run `python tests/partsets.py` for the differential
construction, corruption and reconstruction cases.

The framed `consensus metadata` command covers block IDs, durations, block
capacity, weighted median time and UTC timestamps. See `tests/metadata.py`
for request encodings and comparison with the five ctypes fixture sets.

## Linked block verification

`target/celestia-signed verify-chain CHAIN_ID GENESIS_VALIDATORS_HEX` takes
a framed sequence of `verify-block` requests from height one. Pin the
initial validator **root** from trusted genesis. The command advances trust
through each signed next-validator root and independently verifies the
commit carried by the child, including median time and the previous part
set. It returns framed block IDs only after the whole input succeeds.
This checks consensus links and DA commitments. It does not execute SDK
transactions or establish that the application roots are correct.
`python tests/linked_blocks.py` runs both recorded chains and negative cases.

### Execute a signed chain

`target/celestia-signed block-requests CHAIN_ID GENESIS_VALIDATORS_HEX`
takes the same signed records and returns framed ProcessProposal and
FinalizeBlock requests. It uses the previous validator set for commit
power, projects evidence into ABCI misbehavior and unwraps blob payments
for delivery. This conversion alone does not verify evidence history.

`target/celestia-signed apply-chain` takes one framed trusted InitChain
request followed by those signed records from height one. It derives the
validator root from the application, checks evidence against prior records,
executes proposals and checks subsequent headers against committed SDK
state, result hashes, validator changes and consensus parameters. On success
it emits the InitChain response and a ProcessProposal, FinalizeBlock and
Commit response for each height, all framed. The last result and app hash
need the next header to authenticate them. This offline command buffers
the chain, skips live wall-clock checks and leaves no persistent store.

After building both executables and the ABCI oracle, run
`tests/nodestore_oracle.sh`, `tests/mempool_oracle.sh` and `python tests/apply_chain.py`.
The test compares 100 requests from 50 signed blocks with the Rust
node store and executes six-block chains with fresh Ed25519 and secp256k1 test keys, bank
sends and a blob payment. It also checks rejection of changed signatures,
wrong roots, versions and timestamps, and invalid or repeated evidence.

### Prepare the next block

`target/celestia-signed propose-chain` reads a framed trusted InitChain,
one framed candidate message and zero or more signed records in the
`apply-chain` format. Candidate fields are proposer address (1), repeated
raw transactions (2), optional EvidenceList (3) and repeated extensions
(4). Supply transactions in mempool selection order. When vote extensions
are active at the last committed height, include one extension message per
validator in commit order. Each contains payload (1) and validator signature
(2), or is empty for a non-commit vote.

The command replays the prefix, calculates proposal time and capacity,
verifies extensions and evidence and runs PrepareProposal. It returns
three frames containing the ABCI request, response and unsigned protobuf
Block. The caller chooses a proposer from the current set. No validator
keys or live consensus round are involved. `tests/apply_chain.py` checks
both extension modes, authenticated double-vote evidence, corrupted
extension signatures, duplicate candidates and the resulting block bytes.

### Consensus state records

`target/celestia-signed state-chain` accepts the same input as
`apply-chain` and emits framed CometBFT State protobufs after InitChain
and each commit. The records include three generations of validator sets,
proposer priorities, parameter and validator change heights, timeouts,
block IDs and application and result hashes. Genesis uses height one.
Consensus validator updates support Ed25519 and secp256k1 keys.

For trusted transition tests, `target/celestia-signed consensus state`
instead reads framed RequestInitChain and ResponseInitChain bodies,
then one framed BlockID, Header and ResponseFinalizeBlock per height.
This mode trusts application results and skips commit verification.

`python tests/node_state.py` compares 1,917 state records with
`nodestore::state::update_state` across 30 devnets. The last part-set
hash of each recording uses a placeholder because no child header is
available. Two IBC recordings lack headers entirely. The signed tests
in `tests/apply_chain.py` also compare the actual final block IDs.

### Offline block store

`target/celestia-signed block-store CHAIN_ID GENESIS_VALIDATORS_HEX`
verifies the same records as `verify-chain` and exports sorted, alternating
key and value frames with the CometBFT block-store layout. For full
execution and transaction indexes use `store-chain` with the same input
as `apply-chain`. Both commands save seen commits and parent commits
separately. The export is an in-memory snapshot with no database engine.

`target/celestia-signed store-read` reads the trusted export inside one
frame followed by framed operations. Each operation is a single protobuf
bytes field. Responses are framed messages containing bytes field 1 for
a hit, or an empty message for a miss or successful mutation.

| Field | Payload | Effect |
|---|---|---|
| 1 | Raw database key | Read the stored value |
| 2 | Message with height in integer field 1 | Reassemble a block and verify part proofs |
| 3 | Block hash | Resolve the height and reassemble the block |
| 4 | Height in integer field 1 and trusted tip State in field 2 | Prune below height, retaining evidence history |
| 5 | Empty | Remove the latest block |
| 6 | Empty | Return a new export |

Changes affect the in-memory copy only. Rollback follows Rust and leaves
transaction indexes intact. It does not roll back the application.
`tests/apply_chain.py` compares all database entries, reads by height
and hash, checks corrupted parts and compares rollback and evidence
retention against the Rust BlockStore.

### Consensus state database

`target/celestia-signed node-store` replays the `apply-chain` input
and emits two frames, the block database followed by the consensus state
database. Each contains sorted alternating key and value frames. The
latter includes the tip State, sparse validator and consensus parameter
indexes, per-height FinalizeBlock responses and the last response record.
The application journal and SDK stores remain separate.

`target/celestia-signed state-store` exercises these indexes with trusted
records. Start with a framed options message (integer field 1 discards
per-height responses, field 2 enables bootstrap), then the framed initial
State. Each subsequent frame selects an operation in integer field 1.

| Operation | Remaining fields |
|---|---|
| 1 | State (2) and corresponding ResponseFinalizeBlock (3) |
| 2 | Validator height (2), reconstructed from the nearest change or 100,000-height checkpoint |
| 3 | Consensus parameters at height (2) |
| 4 | Database key (2) |
| 5 | Prune from height (2) up to exclusive height (3) with evidence threshold (4) |
| 6 | Export the database |

Each operation returns a framed message with the result in bytes field 1,
or an empty message on mutation or missing key. The bootstrap operation
matches Rust's sparse parameter references, which can require older
records when the change predates the supplied State.
`tests/node_state.py` compares all five modes of the Rust StateStore
test adapter, including lookups at every recorded height.

### Rebuild a journal from node databases

`target/celestia-signed node-recover` takes a framed trusted InitChain
request followed by the two frames from `node-store`. The block store
may be one height ahead if a write was interrupted. The command requires
the full history from genesis, checks stored part proofs, reconstructs
validator sets and re-executes the signed blocks. It compares the saved
consensus tip and available FinalizeBlock responses before returning
rebuilt block and state exports followed by a third frame containing
a signed ABCI journal. Extract the journal payload without its length
prefix to use with `abci-signed`. No input files are changed.

This is offline recovery from complete block history. A pruned block
store needs a snapshot. The command does not reconcile a live app or
repair a database in place. The signed chain tests compare journal bytes
with normal ABCI execution, reopen the journal and check rejection of
corrupted data and incompatible heights.

### Node identity

`target/celestia-signed node-id FILE` prints the peer ID of a CometBFT
`node_key.json`. It creates the file, readable only by its owner, if it is
missing. Go and Rattle nodes can use the same file.

### Peer network

`target/celestia-signed p2p-probe HOME CHAIN_ID [--option=value]...` joins
the peer network of a chain without running the chain. It prints its own
address and then `net_info` every ten seconds. The node key and address
book are `HOME/config/node_key.json` and `HOME/config/addrbook.json`, in
the formats of a Go node.

`target/celestia-signed gossip-probe HOME GENESIS VALIDATOR_KEY
[--option=value]...` follows a chain with one validator by block propagation
and exchanges transactions with the CAT mempool. It takes transactions in hex
from its input, does not vote, and is only for tests
(`tests/gossip_go.py`).

| Option | Meaning |
| --- | --- |
| `--p2p-laddr=HOST:PORT` | Accept peers here. Without it, only dial. |
| `--external-address=HOST:PORT` | The address to tell peers |
| `--persistent-peers=ID@HOST:PORT,...` | Always stay connected to these |
| `--seeds=ID@HOST:PORT,...` | Ask these for peers when none are known |
| `--max-inbound-peers=40`, `--max-outbound-peers=10` | Connection limits |
| `--private-peer-ids=ID,...` | Never tell others about these |
| `--unconditional-peer-ids=ID,...` | Accept these above the limit |
| `--allow-duplicate-ip=false` | Accept several peers from one IP |
| `--addr-book-strict=true` | Learn only publicly routable addresses |
| `--moniker=NAME`, `--seconds=N`, `--report=N` | Name, run time, interval |

Host names are looked up on each dial. Run
`CELESTIA_APPD=/path/to/celestia-appd python3 tests/p2p_probe.py 300` to
check both dial directions and peer exchange against a Go node.

`observe-http PORT LOG --genesis=FILE --p2p-home=HOME` takes the same
options. It fetches blocks from all its peers, checks their commits before
execution and keeps up with new blocks. It serves up to 256 MiB of recent
blocks to other nodes. Run
`CELESTIA_APPD=/path/to/celestia-appd python3 tests/p2p_sync.py` to compare
the result with a Go validator.

`bft-follow` runs the consensus and evidence reactors without the
application, to test them alone. Run
`CELESTIA_APPD=/path/to/celestia-appd python3 tests/bft_go.py` to follow a Go
validator with it, and to serve a Go full node.

To start from a peer's snapshot instead of genesis, replace `--genesis` with
a recent header that you trust and at least two independent RPC servers.

```sh
target/celestia-signed observe-http 26657 observer.log --p2p-home="$HOME_DIR" \
  --persistent-peers="$PEERS" --chain-id="$CHAIN" --rpc-servers="$HOST1:26657,$HOST2:26657" \
  --trust-height="$HEIGHT" --trust-hash="$HASH" --trust-period=168h
```

The servers must speak plain HTTP. For an HTTPS server, run a local TLS
tunnel. The node verifies the snapshot against light blocks from the servers
and saves the result in `HOME/data`, so a restart does not sync again. Add
`--snapshot-interval=N` to serve snapshots to other nodes. Run
`CELESTIA_APPD=/path/to/celestia-appd python3 tests/p2p_state_sync.py` to
restore snapshots from Go and serve them to Go.

### Run a node or a validator

`start` is the node command for a real network. It keeps the chain in
`HOME/data` and continues there after a crash at any point. It fetches old
blocks, then follows consensus, and it exchanges blocks, votes, evidence and
transactions with its peers.

```sh
target/celestia-signed start --home="$HOME_DIR" --rpc-port=26657 \
  --persistent-peers="$PEERS" --seeds="$SEEDS" --chain-id=celestia \
  --rpc-servers="$HOST1:26657,$HOST2:26657" --trust-height="$HEIGHT" --trust-hash="$HASH"
```

Without the state sync options it reads `HOME/config/genesis.json`, or the
file in `--genesis`. All options for peers above work here too.

| Option | Default | Meaning |
| --- | --- | --- |
| `--min-retain-blocks` | 3000 | Blocks on disk for other nodes. 0 keeps all. |
| `--rpc-blocks`, `--rpc-bytes` | 1000, 512 MiB | Blocks in memory, with their results, for searches, subscriptions and proofs. The RPC server reads older blocks from disk by height. |
| `--keep-versions` | 100 | Application versions for queries |
| `--verify-data` | false | Compare the transactions with the data root during block sync, and ask the application about each block. As in Go, two thirds of the validators vouch for the block already. |
| `--validator=DIR` | off | Vote and propose with the key in this directory |
| `--double-sign-check-height` | 0 | Do not start if the key signed one of this many last blocks |
| `--minimum-gas-price` | network minimum | For transactions from peers and clients |
| `--snapshot-interval`, `--snapshot-keep-recent` | off, 2 | Snapshots for other nodes |
| `--snapshot-dir=DIR` | off | Start from the chunks in this directory, not from the snapshot of a peer. They must be the snapshot of `--trust-height`. For an old snapshot, make `--trust-period` longer than its age. |
| `--state-log-bytes` | 1 GiB | Size of the state log that starts a checkpoint |
| `--rest-port`, `--grpc-port` | off | The other servers. All of them listen on loopback. |

`validator-init DIR CHAIN_ID` makes a new key for `--validator`. To move a
validator from a Go node, stop that node for good and import its files:

```sh
target/celestia-signed validator-import "$DIR" celestia \
  "$GO_HOME/config/priv_validator_key.json" "$GO_HOME/data/priv_validator_state.json"
```

The second file holds the last signature. The command checks that it fits the
key and the chain, and the signer then refuses to sign against it. Never run
two nodes with one key: that gets the validator slashed and removed for good.
`DIR` holds the key and the last signature together. Do not restore an old copy
of it.

These tests need `CELESTIA_APPD`, the path of a `celestia-appd` v11 binary.
`tests/start_node.py` stops a node at 25 random moments and compares it with a
Go validator. `tests/start_validator.py` runs a chain with one Rattle validator
and a Go follower, then a chain with two validators of each kind where the
Rattle ones crash again and again. `tests/start_snapshot.py` compares
snapshots with those of Go.

Known limits:

- By hash, in searches and for share proofs, the RPC server finds only the
  blocks in memory. An RPC request can have 16 MiB, and 432 MiB in Go.
- The largest tested blocks have squares of 512. A block of 128 MiB is untested.
- Keep `--snapshot-interval` times `--snapshot-keep-recent` below
  `--min-retain-blocks`. Else a node that restores a snapshot lacks blocks.
- `CheckTx` can refuse a transaction with another code or text than Go.
- Early v10 releases (v10.4 and v10.5) accept other recovery IDs in signatures.
  This code follows v10.6.0.

### Loopback peer exchange

`target/celestia-signed peer-seed CHAIN_ID PORT` reads up to 250 numeric
loopback peers from stdin, one `ID@IP:PORT` per line, until EOF. It prints
its own temporary address, then answers one CometBFT PEX request per
connection on channel 0. Use port 0 for an automatically assigned port.
The list is fixed for the lifetime of the seed.

The seed also accepts a CometBFT `addrbook.json` on stdin, up to 16 MiB.
It filters to loopback addresses and samples fresh entries on each request
with a 30 percent bias toward new addresses. The sample size is 23 percent
of known peers, with a minimum of 32 when available and a maximum of 250.
`target/celestia-signed peer-book` reads the same JSON and prints all
known addresses offline. It uses identity, address and bucket type and
ignores retry and ban timestamps.

`target/celestia-signed peer-discover-book CHAIN_ID SEED_ADDRESS` writes a
new address book as JSON on stdout. Each candidate records its source
and starts in a new-address bucket. A crowded bucket retains up to 65
entries. The export is a single discovery result. It does not merge
previous attempts, successes, or bans.

`target/celestia-signed peer-discover CHAIN_ID SEED_ADDRESS` pins the seed
identity and prints unique loopback candidates. For block sync, follow,
CAT and round peers, replace a direct address with
`DESTINATION_ID@pex:SEED_ID@127.0.0.1:PORT` to look up a specific identity.
The client authenticates both nodes and checks the chain on both connections.
It never selects an alternative ID if the requested peer is absent.

For consensus, `--round-peer=pex:SEED_ID@127.0.0.1:PORT` lets the
authenticated seed supply relay identities. Use a trusted seed with the
same small relay list for every validator. Each signer sorts by node ID,
tries up to eight loopback candidates and chooses the first authenticated
peer on this chain advertising all four round and sync channels. With
`--round-reconnect-ms=N`, signers repeat discovery after disconnection.
After a socket failure or timeout, the last relay moves to the end of
the candidate list. A pinned destination always retains its original ID.
Different seed answers or partial connectivity can split the group and
halt progress. Run `python tests/round_selection.py` for failover from
one nonvoting relay to another starting at genesis, both when the first
relay exits and when it stops responding with open sockets.

For block sync and following, use `pex:SEED_ID@127.0.0.1:PORT` to let
a trusted seed supply candidate IDs. The client authenticates up to eight
loopback candidates, checks their block ranges, and picks the highest tip
that covers the required heights. On connection loss it tries the other
eligible candidates, resuming at the first unread height. A disconnected
candidate is dropped for this run. Invalid consensus decisions still
stop execution. While waiting for another block, a follower probes one
alternate peer every two seconds. If that peer has the next unread block,
the follower switches and keeps the previous source as a fallback.
Run `python tests/peer_selection.py` to exercise a live peer switch with
and without vote extensions.

For offline encoding, `./celestia peer pex` accepts framed requests.
Set field 1 to 1 for PexRequest or supply addresses in repeated field 2
for PexAddrs. Run `tests/peer_oracle.sh` followed by
`python tests/peer_exchange.py` and `python tests/peer_link.py` to compare
wire bytes and exchange messages with celestia-rs.

### Loopback block-sync peer

`target/celestia-signed sync-listen BLOCKS PORT` opens a loopback
CometBFT peer serving a trusted block export on channel 0x40. It prints
`ID@127.0.0.1:PORT` and accepts up to 16 simultaneous connections. Use
port 0 to allocate a free port. The node creates a new Ed25519 identity
for each run, independent of the validator. It authenticates peers,
validates their node info against the archive chain, answers status
and block requests, and responds to pings. Any compatible local peer
can request the archived blocks.

`target/celestia-signed sync-fetch ID@127.0.0.1:PORT HEIGHT` reads a
framed trusted InitChain request from stdin. It pins the remote identity,
checks the chain and available range, then downloads through HEIGHT + 1
to authenticate and execute blocks 1 through HEIGHT. It writes the same
two framed database exports as `block-sync`.

Use `--sync-from=ID@127.0.0.1:PORT/HEIGHT` with `observe-stream` or
`observe-http` to catch up before accepting live input. The observer
replays its log first and skips the connection when already caught up.
With a log path, each verified decision is synced to disk before fetching
the next block. The peer must have the first missing block through
HEIGHT + 1. Run `python3 tests/peer_resume.py` to check restart and
vote extension handling.

Use `observe-http PORT LOG --follow=ID@127.0.0.1:PORT` with trusted
InitChain input or `--genesis=FILE` for continuous replication. The node
waits for a child before executing its parent and polls every 500 ms
when caught up. This mode replaces stdin control and cannot be combined
with local signing or `--sync-from`. If the connection fails, restart
with the same log and the producer’s current peer address. Run
`python3 tests/follow_peer.py` to compare two nodes across restarts.
Combine `--follow` with `--cat-peer` to submit transactions at the replica
and wait for verified inclusion. `--stop-height` also caps initial sync.
A log already at the requested height needs no peer connection. Run
`python3 tests/replica_commit.py` for transfer and blob examples.

Add `--sync-port=0` to `observe-http` to serve the running observer’s
committed blocks. Its temporary peer address appears on stderr after the
HTTP, gRPC and REST addresses. The peer shares the observer’s block
store and releases the application lock before writing to the socket.
Run `python3 tests/live_peer.py` with the Rust peer oracle installed.

Rattle handles the SecretConnection exchange and stream, NodeInfo,
MConnection packets and block lookup. The signed adapter uses
x25519-dalek, Merlin, HKDF-SHA256, ed25519-dalek and ChaCha20-Poly1305.
Run `tests/peer_oracle.sh` and `python3 tests/peer_link.py` to exercise
the connection with the Rust Transport, MConnection and block-sync reactor.
The Rust reactor opens the exported block and state stores, advertises
its current range and serves requested heights, including extended commits.

### Offline block sync

`target/celestia-signed block-sync` reads a framed trusted InitChain
request followed by at least two framed channel 0x40 BlockResponse
messages. It derives validator sets from ABCI, authenticates each parent
with the child's LastCommit and emits the same two database frames as
`node-store`. The last block provides the final commit and is not applied.
The implementation checks the child link and verifies individual
extension signatures in addition to the Rust reactor's commit checks.
It requires an extended commit at each applied height where extensions
are active. The signed-record commands also accept an optional protobuf
ExtendedCommit in field 6 corresponding to the seen commit in field 3.

`sync-serve` takes a framed trusted block database export and framed
channel 0x40 status and block requests. It returns a framed reply per
request and includes stored extended commits when present. Exports made
without extensions cannot supply them to a syncing node.
`sync-check` takes framed channel messages and returns a framed byte
per message (1 for success, 0 for failure) for envelope, height, size
and signature-count checks. Full verification requires `block-sync`.
These commands use stdio and do not connect to peers.

Run `python tests/blocksync.py` to compare 153 message and count
boundaries with the Rust blocksync crate. The three signed histories in
`tests/apply_chain.py` compare the synced databases against the Rust
node store and exercise block serving and journal recovery.

## Historical state reads

`./celestia state-query` takes one frame containing the existing `state`
input, followed by framed protobuf queries. Specify version (1) and store
name (2). Range requests accept inclusive start (3), exclusive end (4) and
a reverse flag (5). For a single-key proof, supply key (6) alone alongside
version and store. Replies contain app and store roots (1–2), a value when
present (3) and ICS23 ProofOps (4) for single-key reads, or repeated
key/value pairs (5) for ranges. Range results carry no completeness proof.

`python tests/state_history.py` checks historical bounds, membership and
absence proofs, synthetic writes and the two-store mainnet sample at heights
11,350,567–11,350,568. Its app hash covers only those mounted stores.

## Offline P2P packets

`./celestia packets encode LIMIT` fragments a stream of delimited CometBFT
Packets. Mark each complete input message with EOF. `decode` reassembles
per channel in completion order and preserves ping and pong. `canonical`
re-encodes individual packets and `size` emits the maximum packet size as
a varint. LIMIT is the payload size in bytes. Total pending data is capped
at 128 MiB. No peer connections are opened. `python tests/packets.py`
checks encodings, fragmentation and interleaving.

`./celestia peer address` parses framed numeric peer addresses and reports
canonical socket strings, validity, locality, routability and NetAddress
protobuf. `./celestia peer info` accepts framed requests with a local
DefaultNodeInfo in field 1 and optional comparison records in repeated
field 2. Replies give the canonical encoding, validation diagnostic and
directed compatibility diagnostics. The address parser performs no DNS
lookups. See `tests/peer.py` for the Go interoperability cases.

Bank genesis accepts per-denomination send overrides. Top-level entries take
precedence over legacy parameter entries. The historical SendEnabled query
supports ordered denomination lists and collection pagination in field 99.
`python tests/send_enabled.py` checks migration, query replies and signed
disabled sends with the live v9 and v10 Rust application.

Historical distribution queries calculate delegator rewards, totals and
validator self-bond rewards with a temporary period close against the
selected root. The historical cache cannot flush into live state.
`tests/distribution_queries.py` compares those queries, validator lists
and slash pagination to Rust at each commit. `tests/module_accounts.py`
checks read-only module account creation and versioned permissions.

`python tests/redelegation_queries.py` checks indexed and exact
Redelegations lookups, including historical destination share conversion,
pagination and absent records.

Governance supports historical v1 and v1beta1 tally queries. Open proposals
use the selected staking and bank roots. Completed proposals use the stored
tally. Legacy votes use integer-scaled weights. Run
`python tests/governance_queries.py` to compare the v9 and v10 voting,
deposit, query error and final tally responses.

Genesis imports circuit permission levels and URL lists. Historical reads
include circuit accounts and disabled URLs, upgrade authority, module
versions, upgraded consensus state and parameter subspaces. Run
`python tests/sdk_queries.py` for fresh and upgraded network comparisons.

The signed circuit keeper supports MsgAuthorizeCircuitBreaker,
MsgTripCircuitBreaker and MsgResetCircuitBreaker. Permissions and disabled
URLs participate in message rollback. `python tests/signed_circuit.py`
compares signed v9 and v10 permission grants, URL restrictions, duplicate
operations and intra-block visibility against the live Rust app.
`python tests/exec_circuit.py` and `python tests/ica_execution.py` cover
changes across blocks, including a paused delegated send, a reset rolled
back by a later failure, and a reset followed by a successful send.

Fee allowances retain separate balances per denomination. V9 can sponsor
mixed fees. V10 requires fees in utia even when other allowance balances
remain. `python tests/signed_allowances.py` checks basic, periodic and
message-restricted grants, failed deductions and subsequent successful use.

`tests/signal_queries.py` covers historical mint rates, provisions,
genesis time, scheduled upgrades, version tallies and missing validator
monikers, including the v9 to v10 transition.

The signed ValidatePaymentPromise query reads block time from the historical
mint record. It checks chain, timing, height, payment status, escrow and
signature without committing a payment. `python tests/promise_queries.py`
covers four recorded promises, changed signatures and empty requests.

`python tests/hyper_queries.py` compares Hyperlane mailbox, delivery,
security module, gas configuration and hook reads, Warp collateral tokens
and routers, and zkISM records. Hyperlane reverse cursors are exclusive.
It also compares recipient security modules, remote transfer and gas quotes,
forwarding fees and address derivation with optional hooks and metadata.
The signed executable uses the Keccak backend to derive Merkle hook roots.
Synthetic token supply is read from the bank store at the requested height.

`python tests/signed_warp.py` creates a mailbox and hooks together at
height one and checks synthetic token creation, custom recipient ISM,
issuance, partial and full burns, ownership transfer and renunciation,
and router removal against v9 and v10. It checks rollback on a duplicate
removal and compares every ABCI response, including bridged supply.

The same test exercises direct gas payments, transfer and renunciation
of paymaster ownership, and claims. App v9 pays the submitted coins and
can accumulate multiple denominations. App v10 uses the submitted amount
as a cap on the destination quote.

Routing ISMs support nested origin-domain selection, route edits and
ownership changes. A cycle stops verification. The signed Warp suite checks
v9 and v10 domain replacement, failed authorization and a missing nested
route followed by a successful retry of the same inbound message.

`python tests/signed_checkpoints.py` also requires `coincurve` and
`pycryptodome`. It builds both checkpoint formats with fresh keys and a
32-level Merkle branch, compares failed registrations and deliveries, and
checks successful delivery with two of three validators in order.

Hyperlane discovery queries list registered apps, hooks and ISMs.
`VerifyDryRun` uses the historical store and a temporary cache. Its gas
meter uses the default query context even at v9 heights. The two zkISM
recordings contain rejected deliveries. `python tests/zk_dry_run.py`
separately checks repeated successful verification of a seeded authorization
in the offline replay harness. This last check requires `pycryptodome`.

The checkpoint suite also signs validator storage announcements, compares
location history and latest-location queries, and checks duplicate handling
and rollback. The latest query follows the SDK's reverse scan across the
collection, which can return a different validator's location.

`python tests/signed_spend.py` delegates at height one and votes on
community-pool spending and bank transfers. It compares successful execution,
insufficient funds, a transfer disabled by an earlier proposal message,
and rollback across the bank, auth and distribution stores.

The same test covers auth, distribution and slashing parameter proposals,
including post-vote validation failures, rollback of a multi-message update,
and rejection of direct calls by ordinary accounts.

Voted minimum gas prices take effect after EndBlock. The signed spending
suite checks the update event, both minfee query paths and fee rejection
after a price increase.

`python tests/import_staking.py` restores unbonding and redelegation
queues on v9 and v10. It compares four blocks of bank and staking queries,
completion events and roots with the Rust app. Held entries remain in the
delegation after their time bucket expires. Unbonding releases the remaining
balance after slashing, while redelegation reports the initial balance.

`python tests/import_validators.py` compares exported voting powers,
jailed and held validators, commission timestamps, fresh elections and
both staking pool balance errors on v9 and v10. The validator queue
checks both completion time and height. When no shares remain,
EndBlock removes the validator and its indexes, pays whole commission
coins and credits the community pool with the remaining rewards.

`python tests/import_gov.py` compares 160 queries across two versions,
signed voting on an imported proposal, deposit expiry, tally deadlines,
module backing and total supply errors. Imported proposal messages use
the protobuf JSON decoder shared with IBC. It handles registered messages
with supported field kinds. Unknown types and unsupported enum names can
still prevent a governance history from loading.

`python tests/import_transfer.py` compares eight genesis histories with
existing ICS20 denomination traces, bank metadata, escrow totals, ICA
host registrations and all four combinations of existing port bindings.
The controller is ignored as in the Rust app.

`python tests/import_channels.py` checks imported connection paths, client
metadata, channel ends, packet commitments, acknowledgement hashes, receipts
and send, receive and acknowledgement sequences. The SDK resets the upgrade
sequence when rebuilding channel ends.

`python tests/import_clients.py` restores Tendermint and solo-machine
clients, consensus heights, nested public keys and ICS23 proof specifications.
It compares linked channel and connection queries, client expiry and rejection
of invalid allowlists and upgrade timeouts against the Rust app.

`python tests/import_hyper.py` imports mailboxes, delivery receipts, validator
locations, gas configurations, Merkle and noop hooks, Warp assets, routers
and zkISM authorizations. The test signs a mailbox creation against an
imported zkISM and compares 14 rejection cases. The pinned Rust app's
JSON registry rejects expanded NoopIsm, RoutingIsm and both multisig ISM
state types at genesis. Rattle preserves those errors.

`python tests/signed_prune.py` signs MsgPruneAcknowledgements against
both apps on v9 and v10. A synthetic format-3 snapshot sets the ICA
pruning range to [1, 15) and includes sparse packet receipts and
acknowledgements. Both servers restore the same state before comparing
gas, events, response counts, query results and roots after each batch.
Voted pruning uses the same range. The first proposal rolls back a
partial batch, and subsequent votes drain the range while preserving
the receipt at sequence 15.
The Rust oracle opens a temporary database for the state-sync tests.

`python tests/import_forwarding.py` imports packet-forward middleware
records with signed retry counts and checks inclusion and absence proofs
before and after a format-3 restore on both implementations.

`python tests/signed_forwarding.py` uses an ephemeral Ed25519 solo-machine
client to sign acknowledgement and timeout proofs on v9 and v10.
Sixteen histories compare escrow refunds, local recovery, fallback to the
original sender, signed retry counts, successful resends and rollback when
the client timestamp already exceeds the retry deadline.

Run `python tests/signed_transfer_auth.py` to compare delegated ICS20 transfers
with celestia-rs on v9 and v10. The cases cover imported and signed grants,
channel allocations, receiver and memo restrictions, partial spending,
exhaustion and rollback across messages in the same transaction.

`python tests/staking_errors.py` checks SDK address decoding and error
responses for staking records, invalid parameters and missing historical
information. Query addresses use the Cosmos SDK limit of 1,023 characters.
The BIP-173 decoder used by transaction processing retains its 90-character
limit.

`python tests/auth_errors.py` and `python tests/bank_errors.py` compare
800 signed-app query replies on v9 and v10. They cover account ID lookup,
address conversion, uppercase accounts, invalid denominations, missing
metadata, conflicting page options and the order of validation for balance
and spendable balance queries.

`python tests/reward_errors.py` checks 218 ABCI replies for slashing,
rewards and pagination errors. The address checks include missing validators
and the distinction between validator operator and consensus addresses.

`python tests/signed_legacy.py` exercises all six registered legacy
governance content types. The v1beta1 submission wrapper validates the
abstract before invoking v1 checks. Like celestia-rs, the application
has no legacy proposal handlers and reports the missing route after
checking authority and deposit requirements.

`python tests/ica_upgrade.py` follows signed ICA host channel upgrades from
Open through Try and Confirm, with both automatic and explicit reopening.
It also checks the controller-only acknowledgement callback and its error
receipt. Voted upgrade actions use the same keeper, with rollback if a
later proposal action fails. `python tests/ica_upgrade_errors.py` checks
rejected channel and upgrade proofs, state errors and successful retries.
`python tests/ica_receipts.py` runs consecutive upgrades to check stale
sequence receipts, duplicate receipts and retry with the next proof.
Run `python tests/ica_crossing.py` for simultaneous upgrade offers from both
channel ends and `python tests/ica_conditions.py` for connection versions,
feature validation and rollback.

`python tests/ica_registration.py` and `python tests/ica_metadata.py` compare
signed ICA registrations and upgrades. They cover protobuf and proto3json,
fallback on malformed registration metadata, disabled hosts, existing active
channels and immutable account and connection IDs.
`python tests/ica_cancel.py` and `python tests/ica_timeout.py` compare receipt
sequences, signed counterparty timestamps before and after the deadline,
proof failures, retries and restoration of the original channel.

`python tests/ica_weight.py` compares CheckTx, PrepareProposal and
ProcessProposal at the 600-message boundary. It covers protobuf tags up
to MaxInt32, JSON key folding, duplicate fields, malformed escapes and
Go's 10,000-level JSON nesting limit.

`target/celestia-signed ica-decode 10` accepts varint-framed CosmosTx
JSON and returns framed decoder results. Use `9` for the earlier schema.
The first byte is 0 for success, 1 for a decoding error or 2 for a
recovered SDK panic. Successful results contain the protobuf CosmosTx
after the status byte. A nil message is represented by type URL `/`.
The decoder uses the SDK registry, accepts original and camel-case field
names, and applies the version-specific forwarding and Hyperlane schemas.
The message decoder limits recursive descent to 100 levels.

After rebuilding `tests/oracle.sh`, run `python tests/ica_decoder.py`
for 3,520 cases per version across all 128 registered SDK message types
and nested fields. Run `python tests/ica_json_fields.py` for the signed
transfer cases with duplicate fields, escaped keys and null defaults.

`python tests/ica_packets.py` delivers ordered packets with signed commitments
and compares receive sequences and acknowledgements. The cases include
malformed JSON, duplicate fields, base64 and byte arrays, disabled hosts
and missing account mappings. Unsupported encodings produce error
acknowledgements. Protobuf cases cover unknown groups, wrong
wire types, invalid lengths and the version-specific SDK message registry.
`python tests/ica_execution.py` runs protobuf and proto3json packets through
the same scenarios to check signer validation, allow lists and
rollback of multi-message payments, staking operations, validator creation
and edits, unjailing, validator commission withdrawals, reward pool deposits,
continuous and delayed vesting, grant pruning, basic, periodic and
message-restricted fee allowances, grant and revoke
operations, delegated MsgExec batches, community pool contributions, transfers, governance deposits
and simple or weighted votes. Administrative cases compare the gas and
acknowledgements for unauthorized SDK, Celestia and IBC changes, including
invalid parameters and rollback of a preceding transfer. Other cases cover
legacy governance content, duplicate evidence and blob payment declarations
without attached blob data. Registered controller messages without a handler
return an invalid route acknowledgement after signer checks and validation.
An SDK panic instead aborts the receive, allowing the same packet and proof
sequence to be retried. The suite verifies both paths against celestia-rs.
Run `python tests/ica_envelopes.py` to compare FinalizeBlock with packets
above the admission limit, the ten-level and 100-call interface unpacking
budgets per top-level message, and a retry after a recovered SDK panic.
Run `python tests/ica_relay.py` to compare IBC
client creation, connection and channel opens, acknowledgement pruning and
nested receives across both packet encodings. An outer packet failure rolls
back nested state, including receipts. The test retries the signed packets
after rollback through eleven protobuf or ten JSON receives. Long chains
run in synchronously joined stack segments, preserving execution order
and the transaction gas meter. Grant cases compare timezone offsets,
fractional timestamps, null coins and invalid dates. Proposal cases cover submission, cancellation,
legacy deposits and votes, and rollback of proposal IDs. The wildcard configuration
also checks all multisend input signers before execution. Celestia cases cover
version signals, upgrade attempts and, on v10, provider registration and Fibre
escrow deposits, withdrawal requests, payment promises and timeouts. Payment
cases check invalid certificates, replays and rollback on a failed bank send.
Hyperlane cases create a mailbox,
enroll a Warp router, mint and burn synthetic tokens, and reject replayed
deliveries. Batch cases compare
gas charges when a later invalid payment rolls back earlier writes.

`python tests/safe_wire.py` compares 100 signed transactions through all 39
allowed query paths. The ICA host checks the allowlist before decoding and
preserves the SDK field names in errors from nested requests.
`python tests/safe_queries.py` exercises SDK queries through signed
`MsgModuleQuerySafe` messages. It checks account and module lookups,
bank metadata, spendable balances, owner indexes, pagination and circuit
permissions. The transaction cache exposes earlier writes and discards them
when a later query fails.
`python tests/safe_staking.py` compares staking queries with the keeper before
and after signed delegation, unbonding and redelegation messages.
`python tests/safe_clients.py` sends ICS23 membership and upgrade queries
through the same router, including a client upgraded within the transaction.
`python tests/safe_query_gas.py` checks 565 gas limits across v9 and v10,
including iterator advances, keeper reads and module account creation.

`python tests/ica_handshake.py` compares controller-only callbacks, channel
ordering, permission checks and signed proof retries on the ICA host.
`python tests/ica_reopen.py` verifies account reuse on closed channels and
errors for inconsistent owner or channel mappings.
`python tests/ica_close.py` compares host channel closure before and during
upgrades, including proof retries and repeated close confirmations.

`python tests/signed_upgrade_ack.py` restores ICA host channel states and
authenticates the channel and upgrade proofs with an ephemeral solo-machine
key. It compares 34 v9 and v10 histories, including acknowledgement error
receipts, incompatible upgrades, timeouts, pending sends, ordering changes,
opening during confirmation and proofs from an already-open peer.

`python tests/signed_misbehaviour.py` checks both MsgSubmitMisbehaviour
and MsgUpdateClient with signed solo-machine evidence. Basic validation
precedes the transaction meter. Signature failures leave the client active,
while valid conflicting messages freeze it and prevent subsequent updates.

`python tests/client_headers.py` compares 58 Tendermint header and evidence
cases on both SDK versions before keeper lookup. Use `--corpus` to run
720 light verifier inputs through CheckTx and both simulation endpoints.
`python tests/client_trust.py` compares signed CheckTx and delivery across
28 v9 and v10 histories. These cover validator rotation, voting power
thresholds, trusted state lookup order, client freezes, expiry, duplicate
updates and pruning after genesis import. A standalone Recheck request
still authenticates the header in Rattle. The reference assumes prior
admission and skips this verification.
`python tests/client_status.py` compares signed updates, misbehaviour reports
and upgrades after governance changes the client allowlist, with frozen
clients, missing consensus states and foreign message types.
`python tests/signed_client_upgrade.py` compares 66 signed v9 and v10
client upgrade transactions. Rattle builds IAVL and multistore proofs and
both apps verify them against the trusted consensus root. Rattle verifies both proof paths, retains the previous client's trust
settings and records the sentinel consensus root. Tests include one-level
and two-level paths, disabled upgrades, invalid chain parameters, malformed
proofs and valid proofs for a different root.

Read-only VerifyMembership follows the proof specifications of the selected
client at query time. The upgrade suite queries both sides of an upgrade
from one proof level to two and checks that the historical proof stops
verifying under the new specifications.

Run `python tests/signed_upgrade_errors.py` to compare v9 and v10 rejection
of malformed upgrade requests. These cases reuse the same account sequence
to check that invalid channel identifiers, states, fields and missing proofs
fail before fee collection.

`python tests/signed_channel_errors.py` covers packet identifiers, timeouts,
proof fields and open/close handshakes with multiple simultaneous errors.

`python tests/signed_connection_errors.py` checks all four connection
handshake steps, including version presence, feature lists, counterparty
identifiers, prefixes and proof requirements.

`python tests/signed_client_errors.py` compares 100 signed transactions
and 216 client queries across v9 and v10. Client creation checks parameters
and consensus data before fees. Execution checks the allowlist, frozen or
expired status and matching solo-machine consensus state. Failures roll
back the client sequence. BeginBlock advances the localhost client when
the allowlist includes it explicitly or via the wildcard.

`python tests/signed_transfer_errors.py` checks 56 signed ICS-20 transfers
against celestia-rs. The maximum SDK integer requests the sender's entire
balance after fees, including a zero balance. Other amounts larger than a
local u128 balance fail with the SDK insufficient funds error. Cases include
invalid trace hashes, both send switches, missing capabilities, packet
timeouts, closed channels and frozen clients.

`python tests/tx_queries.py` compares the protobuf TxEncode and TxDecode
service methods with celestia-rs on both v9 and v10. TxDecode checks
ADR-027, applies the versioned SDK registry and normalizes decoded
integers while retaining Any payloads. The encoder uses the protobuf
request recursion limit. The decoder walks deep multisig trees on a
heap stack. The suite includes invalid Go strings and raw error bytes.

`python tests/node_queries.py` checks SDK node Config and Status before
and after commits, at the version switch and on snapshot restoration.
Status carries the previous commit hash and next validator hash in the
normal case. Switching binaries or restoring a snapshot initializes a
fresh query header until the next commit. The node configuration reports
the Rust reference pruning settings for the in-memory and snapshot-backed
profiles. Rattle still retains IAVL nodes in memory.

The same simulation branch backs `/app/simulate` JSON and the protobuf
transaction service, including the legacy embedded Tx request. The JSON
route uses SDK error codes and modules. The gRPC route reports errors
with the gas used. Simulated messages use the committed height, including
nested authorization execution. `tests/signed_mixed.py` compares both
response formats for withdrawals, undelegations, transfers and other
mixed transactions.

`python tests/store_queries.py` covers ABCI store, app, custom and P2P
filter paths before and after Commit. The SDK subspace route echoes the
requested height but iterates the latest committed tree. Use the key route
for historical lookups or proofs. The unconfigured P2P filter returns the
default reply and does not establish any peer connections.

`python tests/legacy_queries.py` compares 612 TxEncodeAmino and
TxDecodeAmino replies with the live Rust application across v9 and v10.
These services use legacy binary StdTx and its registered JSON wrappers.
The suite covers the Go corpus, empty messages for every registered
StdTx message type and malformed service envelopes. It does not exhaust
nested message combinations or malformed inputs. Regenerate the type
tables with `python tests/generate_legacy.py` using the same celestia-rs
checkout as the oracle. The codec limits nesting to 64 levels.

## Export a committed application state

The signed executable accepts a stream of length-delimited ABCI Request
messages or a closed journal. It reconstructs the application, selects
the requested committed height and emits the SDK export. For a snapshot
journal, supply the chain ID used for restoration.

```sh
target/celestia-signed export latest <requests.bin >export.bin
target/celestia-signed export 5 state.journal >height-5.bin
target/celestia-signed export latest restored.journal my-chain >restored.bin
```

The output uses unsigned varint lengths. The first three frames contain
the next initial height in decimal ASCII, the CometBFT validator array
as JSON and consensus parameters as JSON. Each subsequent pair holds
the module name and its serialized GenesisState packed as protobuf Any.
The four modules with raw JSON exports are genutil, forwarding, upgrade
and vesting. See `tests/export.py` for the reader. A separate conversion
to genesis JSON is still required for a node's genesis file.

The exporter includes all 27 modules from celestia-rs export_app_state.
Pre-upgrade v9 states lack the Fibre store and fail export like the Rust
app. Journal reads verify the checksum chain and application hashes and
never create files. An uncommitted FinalizeBlock is excluded. Run
`python tests/export.py` for the 32 devnet histories and four historical
exports, `python tests/export_imports.py` for six imported states and
`python tests/export_journal.py` for journal and snapshot recovery.

## Loopback transaction gossip

On `observe-http`, use `--home=DIR` to retain the identities advertised by
`--sync-port`, `--snapshot-port`, `--round-port` and `--cat-port`. Each enabled listener
stores a separate 64-byte Ed25519 key in `DIR/config/peers` with mode
0600. Keep that directory private. Reuse the same ports to keep the
complete pinned addresses stable. Without a home directory the listeners
generate fresh identities at startup. Outbound connections still use
temporary identities.

On `observe-http`, add `--cat-port=0` to print a temporary authenticated
address on stderr after the other listeners. Connect a second observer
with `--cat-peer=ID@127.0.0.1:PORT` using that address. A node can use
both options to relay transactions. CAT uses its own connection and peer
identity, separate from block sync and the consensus signer. Any compatible
loopback peer on the same chain can receive pending transactions.

The Rattle node sends SeenTx and Txs on channel 0x31 and WantTx on 0x32.
It asks ABCI QuerySequence before requesting a transaction, queues future
sequences, drops unsolicited payloads and runs CheckTx on requested ones.
Each peer tracks up to 1,024 queued announcements and 30 outstanding requests.
Only one peer is asked for a transaction at a time. A second source can
take over after 60 seconds or when the first disconnects. The first
connection retains its slot for late replies for up to an hour.
Each signer uses the top 15 eligible peers by the default celestia-rs
sticky score. The node uses authenticated peer IDs and skips known sources.
Loopback peers have no persistent designation or consensus height filter.

Run `tests/peer_oracle.sh` and `python tests/cat_peer.py` for a three-node
relay and Rust MConnection peers using celestia-rs transaction keys.
Pass `--timeout` to the Python test to exercise the full 60-second delay.

## Local signed mempool

`target/celestia-signed mempool [BYTES MAX_TX_BYTES TTL_BLOCKS COUNT CACHE]`
runs the CAT pool and signed ABCI app in one process. The defaults match
the v10 app profile. Build the comparison program with
`tests/mempool_oracle.sh`. Run `python tests/mempool.py` for 2,650
signed operations with different capacity and retention settings, and
`python tests/mempool_devnets.py` for 19,152 operations from 32 devnets.
Both tests use the Rust TxPool attached to the reference application.

Each command and reply is a varint-length frame. Commands start with one
opcode byte. Limits use signed 64-bit big-endian integers, with negative
limits meaning unlimited. Lists contain individually framed transactions.

| Opcode | Command payload | Reply |
| --- | --- | --- |
| 0 | ABCI Request | ABCI Response, updating the pool after Commit |
| 1 | Raw transaction | ABCI CheckTx response or exception |
| 2 | Byte limit and gas limit | Candidate list |
| 3 | Raw transaction to remove | Empty |
| 4 | Empty | Empty after flushing pool and caches |
| 5 | Raw transaction | Present, evicted and rejected flag bytes, big-endian u32 rejection code and log |
| 6 | Count limit | Ordered transaction list |
| 7 | Empty | Height, count and bytes as three big-endian u64 values |
| 8 | Byte and gas limits followed by a RequestPrepareProposal without txs | ABCI response after selecting candidates and running PrepareProposal |

CAT groups transactions by signer and orders each group by sequence.
It ranks groups by gas-weighted priority. Partial groups follow the Rust
pool's per-transaction comparison against the remaining budget, which can
exceed a cumulative limit. Reaping alone does not validate a proposal.
The application separately checks proposal size, using raw transaction
lengths on v9 and protobuf sizes on v10. This local driver uses arrival
order and block TTL. Peer gossip and concurrent admissions are separate
work.

Proposal admission tracks separate budgets for 600 SDK messages, 200
blob payments and 200 Fibre payments. Preparation orders the lanes before
ante checks. V10 counts nested authorization and ICA actions. Deposits,
timeouts and Fibre settlements run in temporary state so a second payment
cannot settle the same promise. The proposal state is discarded before
delivery. The square budget reserves space for share indexes before
changing account sequences.

Run `python tests/block_gas.py` to compare finite v9 block gas, ante charges,
message rollback, exact exhaustion and unlimited execution with celestia-rs.

Run `python tests/simulation_decoder.py` for 19,872 JSON and protobuf
simulations on the wire corpus, including blob and index envelopes.

Run `python tests/validator_reports.py` and `python tests/evidence_age.py`
for missing validators and evidence expiry at duration and height limits.

Run `python tests/consensus_wire.py` and `python tests/commit_wire.py` for
InitChain parameter encoding, split validator votes, and evidence delivery.

Run `python tests/check_types.py` for signed CheckTx enum narrowing and
error ordering for unknown request types.

Run `python tests/check_decoder.py` for 19,872 admission and recheck replies
using the complete v9 and v10 wire corpus and a following commit.

Run `python tests/finalize_decoder.py` to compare all 4,968 decoder fixtures
inside FinalizeBlock on v9 and v10. The test checks complete transaction
results, block events, app hashes and the following block.

Run `python tests/controller_validation.py` for registered ICA controller
messages. As in celestia-rs, a valid message reaches the missing-handler
error after basic validation. The application only runs the host keeper.

Run `python tests/finalize_wrappers.py` for signed blob and index wrappers
across five payload sizes and a subsequent bank transfer on v9 and v10.

Run `python tests/finalize_ante.py` for 6,298 transaction results across
two mixed-failure blocks, including signer lists and subsequent commits.

Run `python tests/simulation_ante.py` for 12,596 JSON and protobuf
simulations, including recursive multisig decoding and incomplete keys.

Run `python tests/check_ante.py` to compare 12,596 CheckTx and ReCheckTx
replies against the live Rust app, plus funded timeout and short signer cases.

Run `python tests/proposal_heights.py` to compare transaction timeouts
with independent proposal, check and delivery headers.

Run `python tests/proposal_encoding.py` for v9 blob re-encoding and v10
canonical wire checks with signed transactions.

Run `python tests/proposal_decoder.py` for 9,936 wire vectors and signed
index and blob envelopes across preparation and processing. Run
`python tests/proposal_gas.py` for the v9 square parameter read boundary.

Run `python tests/proposal_ante.py` to compare PrepareProposal for 3,149
distinct transactions from the Rust ante fixtures on each version.

Run `python tests/proposal_fallback.py` for proposal decoder and ante panic
fallbacks, with signed transfers before and after malformed transactions.

Run `python tests/proposal_limits.py`, `python tests/proposal_blobs.py`,
`python tests/proposal_square.py` and `python tests/proposal_fibre.py`
for differential boundary checks, lane ordering, duplicate settlement
and fee rollback. The signed boundary cases cover 600/601 SDK messages
and 200/201 blob payments. Fibre coverage uses a recorded certificate
with two fresh outer signatures.

### Peer vote and proposal tracking

`target/celestia-signed consensus peer-state` runs one offline peer per
frame. Each repeated field 1 contains an operation with action, height,
round, step or vote type, size, index, related round, commit flag, peer
bits, optional local bits, part root, elapsed seconds and current Unix
seconds (fields 1–13). Actions 1–7 advance the round step, allocate vote
sets, mark a proposal, initialize parts, mark a part, apply a valid block
or install a proof of lock. Actions 8–11 apply HasVote, mark a sent vote,
merge VoteSetBits or list votes eligible for transmission. Actions 12–13
count votes and parts.

Each output step (field 1) contains height, round, step, start second,
proposal flag, part count, lock round, last commit round, catch-up round,
vote and part counters and part root (1–12). Repeated field 13 contains
bit arrays for parts, lock, prevotes, precommits, last commit, catch-up
and eligible votes. The caller chooses which eligible vote to send.
Run `tests/nodestore_oracle.sh` then `python tests/peer_state.py` to
compare the transitions against the Rust consensus library.

### Consensus timeout scheduling

`target/celestia-signed consensus ticker` uses a caller-supplied clock.
Each frame contains repeated events (1) with a protobuf Timestamp (1)
and an optional consensus TimeoutInfo (2). Omitting TimeoutInfo polls
the clock. Each output event (1) reports a fired TimeoutInfo (1), an
invalid timeout flag (2) and any pending deadline (3). A newer height,
round or step supersedes the pending timer. Polling fires a timer once.
Run `python tests/ticker.py` after rebuilding the nodestore oracle.

### Receiving consensus messages offline

`target/celestia-signed consensus receive` accepts one peer history per
frame. Repeated events (1) contain channel, encoded consensus.Message,
initial height, local height, validator count, last commit size, sync
flag, current Unix second and optional local BitArray for the message's
block (1–9). Channels 0x20 through 0x23 carry state, data, votes and
vote bit arrays. Each peer-state output step adds status (14) and
the original message for downstream consensus processing (15).

Status 0 ignores a message, 1 handles peer metadata, 2 forwards a
proposal, part or vote, 3 forwards a majority claim and 4 rejects
invalid input. Receipt checks structure. Downstream consensus must
still verify signatures, voting power and part inclusion. The decoder
requires known fields and rejects duplicate singular fields.
`python tests/receive.py` compares routing and state after each message
with a test adapter using Rust's decoder, validation and PeerState.
The adapter mirrors the private reactor dispatch and runs without sockets.

### Consensus observer

`target/celestia-signed consensus observer` runs a first-height observer
with a logical clock and no local signer. The caller
supplies the trusted validator set including proposer and priorities.
The validator root authenticates keys and powers only. The observer
checks proposal signatures, rotates proposers, tracks signed prevotes
and precommits, enforces vote extension activation and schedules round
timeouts. A decision on a nonempty block enters Commit and waits for
the data. This command does not apply a block to the application.

Each input frame contains chain ID, initial height, start Unix second,
ABCI TimeoutInfo, validator set, trusted root, extension activation and
repeated events (1–8). Each event advances the clock by nanoseconds (1)
and optionally supplies a vote (2), peer ID (3) or proposal (4). With
no message the event polls the timeout. A block part (5) carries its
height (6) and round (7). The observer checks the Merkle proof and
assembles the parts in index order. Input messages
are expected to have passed structural validation. The block limit is
128 MiB. Each output step (1) gives round, step, clock and deadline in
Unix nanoseconds, commit round, precommit timeout flag, cumulative
accepted votes, proposer address and accepted proposal block ID (1–9).
Fields 10–13 report the part header, received bitmap, decoded block
hash and valid round. The observer checks block structure. Application
execution and final validation happen separately in `apply-chain`.
Run `tests/nodestore_oracle.sh` then `python tests/observer.py` to compare
each transition with the Rust ConsensusState on the same logical clock.
`python tests/observer_parts.py` adds out-of-order parts and bad proofs.

### Executing observed decisions

`target/celestia-signed observe-chain` takes a framed ABCI InitChain
request followed by one frame per height, starting at 1. Supply just
the observer start second (3) and repeated events (8) for each height.
The application supplies validator sets, consensus parameters and
timeouts. Each height uses a fresh logical clock. The first complete
decision ends the height, ignoring trailing events in that frame.
A signed proposal alone cannot authorize execution. The observer must
assemble the block and verify over two thirds of the voting power in
matching precommits. It reconstructs the commit and any extensions,
checks ancestry, time, data availability, evidence and prior application
roots, then executes ProcessProposal, FinalizeBlock and Commit.

Output uses the same framed ABCI responses as `apply-chain`. A failed or
incomplete transcript returns no output. This is offline replay without
a signing key or persistent store. `python tests/apply_chain.py` compares
the responses to Rust for Ed25519 and secp256k1 chains, alternating
whether block data arrives before or after the deciding precommit.

The same command accepts decrypted CometBFT MConnection traffic. Set
the maximum packet payload in height field 10 (default 1,024). Each
packet event carries elapsed nanoseconds (1), a nonempty peer ID (3)
and a stream of length-delimited Packet messages (9). Packet boundaries
must be intact. Consensus messages may span events. Separate buffers
per peer and channel preserve ordering through interleaving. Packet
events advance the clock without polling it. Use a clock event to fire
a due timeout. Complete messages pass through the channel checks from
`consensus receive`, including majority claims. A partial message at
the end of the input fails replay. The packet stream has no network
authentication, live transport or outbound gossip.

`python tests/weighted_chain.py` uses four validators with powers
4, 3, 3 and 2. It compares four consecutive commits with the Rust
application, alternating nil votes and absent validators. Eight of
twelve power fails to decide even with duplicates. Nine succeeds.
The test also covers invalid signatures and conflicting peer claims.

`target/celestia-signed observe-store` consumes the same transcript as
`observe-chain` and outputs three frames. They contain the indexed
block store (including extended commits after activation), consensus
state store and ABCI application journal, in the same order as
`node-recover`. The command writes no files. The signed-chain test
compares both stores with Rust and the journal with recovery from those
stores, including secp256k1 extension signatures.

### Streaming observed heights

`target/celestia-signed observe-stream [LOG]` reads framed InitChain
and height transcripts from stdin. It flushes the genesis response and
each height's three ABCI replies without waiting for EOF. Between heights,
send a frame containing a single field 1 with an ABCI Echo, Flush, Info or
Query request to receive one framed reply. All fragmented messages must
finish within their height.

A complete signed decision can replace any height transcript. Put one
message in field 7 containing the CometBFT Block in field 1, Commit in
field 2 and ExtendedCommit in field 3 when vote extensions are enabled.
The observer derives its validator set locally. Signatures, state links,
data commitments and the extension policy are checked on both input paths.
`observe-chain` and `observe-store` accept the same mixed inputs. Run
`python tests/rpc_chain.py` for 163 signed Go blocks and
`python tests/apply_chain.py` for mixed heights and extension checks.

An optional exclusive append log stores the original InitChain and
validated height transcripts. Each append is synced before replying.
Restart with the same InitChain bytes. The command replays the whole
log, returns the original InitChain reply, then accepts queries or the
next height. Queries are transient. A malformed or truncated log stops
startup and requires external repair. The log is a trusted local replay
file, with no rollback protection. It can also feed `observe-store`.
The weighted and signed chain tests kill and reopen the process after
each commit and compare Info and bank parameter queries with Rust.

The stream also accepts three transient mempool operations between
heights. Each frame contains one of the following fields.

| Field | Input | Output |
| --- | --- | --- |
| 2 | Raw signed transaction | CAT admission result as ABCI CheckTx or exception |
| 4 | Proposal options, optionally containing proposer address (1) and evidence (3) | Three frames with PrepareProposal request, response and unsigned block |
| 5 | Raw transaction | Pool status in the format of mempool opcode 5 |

Empty proposal options use the elected proposer. The pool selects
candidates with the consensus gas limit and the Rust block executor's
25% byte allowance above the data budget. PrepareProposal applies the
actual budget. Drafting uses previously observed commit extensions
and leaves the pool intact. Committing removes included transactions
and rechecks pending ones. Uncommitted transactions are held in memory
and must be resubmitted after restart. Build both the nodestore and
mempool test oracles before running the signed or weighted chain tests.

### Live observer RPC

`target/celestia-signed observe-http 0 [LOG]` accepts the same inputs as
`observe-stream`. Send InitChain first. After replaying the log it prints
its loopback address to stderr and keeps stdout for framed ABCI replies.
HTTP and WebSocket clients query the same app and submit to the same local
pool used when drafting proposals. The caller still supplies the signed
consensus messages for each height.

Use `--genesis=FILE` on either observer stream command to derive InitChain
from a genesis JSON file. The first stdout frame remains the InitChain
reply. In this mode stdin starts with a height or query. With
`observe-http` the same file supplies the genesis RPC document.
Pass `--public-config=FILE` to expose node status and validator power
starting at height zero. The format matches the archive's
PUBLIC_CONFIG. The network must match the genesis chain ID.
`python tests/observer_genesis.py` checks three recorded chains over
HTTP and gRPC, including restarts and a mismatched network.

Add `--grpc-port=0` to bind a second loopback listener for plaintext
gRPC. Its address is the second line on stderr. SDK reads and block
streams use the same committed view as HTTP. Block data is available
after the first commit. Run `python tests/observer_grpc.py` with grpcio
installed to compare SDK responses and reconstructed block streams,
including a restart halfway through the six-block chain.

Subscribe on `/websocket` with a JSON-RPC request such as
`{"id":42,"method":"subscribe","params":{"query":"tm.event='Tx'"}}`.
The observer publishes after Commit, pool recheck and any log sync.
It emits NewBlock, NewSignedBlock, NewBlockHeader, NewBlockEvents,
NewEvidence, Tx and ValidatorSetUpdates when applicable. Replaying the log
does not resend old events. Each client has a separate writer with a
64-frame queue. An event that cannot be queued drops its subscription.
Reconnect and resubscribe after a disconnect. The observer builds block, consensus and
transaction indexes in memory as blocks commit, before sending events or
broadcast results. On restart it rebuilds the indexes from LOG. Historical
block queries and transaction proofs become available after height one.
ABCI state queries retain the live node’s pruning policy. Peer networking
is opt-in via the loopback sync options.

The live `broadcast_evidence` route accepts CometBFT JSON
`tendermint/DuplicateVoteEvidence`. It verifies both votes against the
historical committee, checks age, power and timestamp, and returns the
base64 evidence hash. Local proposals select pending reports by height
and hash up to the evidence byte limit. A draft with an explicit evidence
list uses that list. Committed hashes are rebuilt from the log. Pending
reports are capped at 10,000. HTTP observers with a log atomically save
them to `LOG.evidence` before acknowledging admission. Startup verifies the
checksum, rechecks each pending report against replayed history and drops
committed and expired reports. After catching up, mesh
and relay validators exchange up to 1 MiB of pending evidence per
pass using EvidenceList messages on channel 0x38. This binary path supports
duplicate votes and light-client attacks. Each validator checks
the reports before forwarding them or proposing a block. All participants
must support this synchronized exchange. Run `python tests/live_evidence.py`
and `python tests/round_evidence.py` with the RPC and nodestore oracles.

Live HTTP and WebSocket clients can use `broadcast_tx_commit`. The server
admits the transaction to its local pool and waits up to ten seconds for
the corresponding signed block. A timeout leaves the transaction in the
pool. Other clients and the consensus input remain active during the wait.
Run `python tests/broadcast_commit.py` with the mempool, nodestore and RPC
oracles for admission errors, duplicate requests, timeouts, normal transfers
and blob inclusion.

Build the RPC and nodestore oracles and run `python tests/observer_http.py`
to compare live frames against the Rust event bus across a restart.
The test uses six signed blocks including a blob transaction and compares
the live indexes with separately reconstructed archives after every commit.

### Signed block archives

`target/celestia-signed apply-blocks` reads a framed ABCI InitChain
followed by alternating framed Block and seen Commit messages, as in
the decompressed Go RPC fixtures. It derives validator sets at each
height from application updates. Standard commits authenticate the
block and these archives omit separate vote extension signatures.
Output follows `apply-chain`. `import-blocks` takes the same input and
returns the three store and journal frames described for `observe-store`.

Run `python tests/rpc_chain.py` to check the 163 signed blocks in the
staking, IBC and blob recordings against Rust ABCI and nodestore. The
test compares all 492 ABCI replies and both databases, and rejects
missing commits, damaged signatures and skipped heights.

### ABCI query RPC bodies

`target/celestia-signed rpc JOURNAL` loads a closed signed application
journal and reads length-delimited requests. Supply a URI beginning
with a slash or a JSON-RPC 2.0 request body. The response frame contains
compact JSON, or is empty for a notification. Supported methods are
`health`, `abci_info` and `abci_query`. For the same queries on the
current observer state, send the URI or JSON in field 6 of an
`observe-stream` command. Both interfaces use stdio.

For HTTP, run `target/celestia-signed rpc-http JOURNAL 0` and use the
printed loopback address. Replace 0 with a fixed port if needed.
Open `/` to list active methods and arguments. Links use the bound loopback
address. Both RPC interfaces serve historical queries from retained journal
roots. Run `python tests/rpc_index.py` after building the RPC oracle to
compare the index with Rust route definitions.
Send GET requests such as `/abci_info` or POST JSON-RPC to `/` with
Content-Length or HTTP/1.1 chunked encoding. The server loads the journal once, closes each ordinary HTTP connection
after one request, limits headers to 16 KiB and bodies to 16 MiB
of decoded data, and serves plaintext on loopback. Oversized bodies return
HTTP 400 with the celestia-rs JSON-RPC error. Run
`python tests/rpc_http.py` for the three-chain HTTP replay.

Connect to `ws://127.0.0.1:PORT/websocket` for persistent JSON-RPC.
The archive accepts up to 100 WebSocket sessions and five subscriptions per
session. Subscription state is connection-local. A static journal has no
new commits to publish. The signed build uses RustCrypto SHA-1 for the
RFC 6455 opening handshake. Frame parsing, RPC dispatch and subscription
handling run in Rattle. Run `python tests/rpc_websocket.py` for three
recorded Go sessions, fragmented messages, notification handling and
parallel HTTP and WebSocket clients.

Run `tests/rpc_oracle.sh`, `python tests/rpc_queries.py` and
`python tests/rpc.py` after building the ABCI and nodestore oracles.
These tests check Rust RPC encoding on live ABCI results and recorded
Go responses from three signed chains. Regenerate the module query
list with `python tests/generate_routes.py` after `tests/oracle.sh`.
The list distinguishes unregistered methods from argument errors
before opening a module store. Run `python tests/unknown_queries.py`
for v9 and v10 routing. Registration alone does not imply that a
method's implementation is complete.

The same generator derives request field types from the reflection descriptors.
Run `python tests/query_wire.py` for 16,800 requests covering Go byte strings, wrong wire types,
truncated data, nested field errors, repeated pagination, groups and unknown
fields. The decoder preserves the inner-to-outer field order in SDK errors.

Run `python tests/service_wire.py` for 528 protobuf encoding cases on the
node and transaction services, including embedded transactions.

Run `python tests/query_routes.py` to compare all 175 registered paths
with empty arguments, each advertised interface, and selected malformed
and absent records against both v9 and v10. The interface list and
v10 protobuf descriptor response are generated from the celestia-rs
gRPC query tables with `python tests/generate_reflection.py`. The
generated file embeds base64 because Rattle lacks Rust's include_bytes
macro. See `verifier/LICENSE-celestia-rs` for the upstream license.

### Data commitments and proofs

Supply the block store as an additional argument to either
`rpc JOURNAL BLOCKS` or `rpc-http JOURNAL PORT BLOCKS`. Use the contents
of the first and third frames from the same `import-blocks` output for
BLOCKS and JOURNAL respectively. These are trusted local exports. The
server checks chain ID and tip height at startup. It does not establish
that two separately supplied files share the same full history.

`/data_commitment?start=1&end=4` commits to heights 1 through 3.
`/data_root_inclusion_proof?height=2&start=1&end=4` returns the Merkle
branch for height 2. Ranges use an exclusive end and span at most
10,000 blocks. JSON-RPC integer arguments use decimal strings. Rebuild
`tests/rpc_oracle.sh` and run `python tests/data_roots.py` for live
Rust proof comparisons and recorded Go responses.

The same block store enables `prove_shares` and `prove_shares_v2`.
For example, `/prove_shares_v2?height=1&startShare=0&endShare=1`
returns the first share, its namespace proof and the row Merkle proof.
The server loads and checks block parts before running the local ABCI
share query. Both methods require a single namespace across the range.
The v2 response wraps the proof in a `share_proof` field.

### Local transaction RPC

A block store also enables `tx_status` and `tx_status_batch` on the
read-only RPC interfaces. Single hashes can use 0x-prefixed hex in a
GET request. JSON-RPC hashes and transactions use base64, with up to
20 hashes per batch. Without a pool, a missing transaction is UNKNOWN.

`target/celestia-signed rpc-pool JOURNAL [BLOCKS]` adds a fresh,
in-memory CAT pool to the stdio interface. It implements `check_tx`,
`broadcast_tx_sync`, `broadcast_tx_async`, `num_unconfirmed_txs` and
`unconfirmed_txs`. The broadcast methods only submit to this process.
No peers receive transactions. Closing the process discards the pool.
As in the Rust RPC restart fixture, the check context starts at height
zero, using account number zero for signing and an unlimited gas meter.
The committed account numbers and state remain unchanged. This mode
does not run the next block or mirror a live validator's check context.

After building both oracles, `python tests/rpc_restart.py` reopens a
Rust SDK database and checks signatures and RPC results with fresh
keys. `python tests/tx_rpc.py` replays recorded Go calls in order. It
uses the upstream normalization for the Go protobuf error separator
and decoder source location on malformed transactions.

With BLOCKS loaded, `block`, `header` and `commit` default to the
latest committed height. `block_by_hash` and `header_by_hash` accept a
0x-prefixed hash in a GET request. `blockchain` returns up to 20 block
metadata entries in descending order. The tip uses the locally seen
commit. Earlier heights use the next block's last commit.
`python tests/block_rpc.py` compares the complete block JSON with the
Rust encoder and checks both evidence types via `consensus evidence-json`.

### Historical consensus and execution results

Supply the second frame from `import-blocks` as STATE after BLOCKS, e.g.
`target/celestia-signed rpc-http JOURNAL 0 BLOCKS STATE`. This enables
`validators`, `consensus_params`, `signed_block` and `block_results` on
all three RPC commands. Closed archives default to their last committed
height. Startup checks the state's height, block ID and application hash.
Validator pagination supports `page` and `per_page`. The signed block
uses the locally seen commit even on historical heights.

Run `python tests/state_rpc.py` after rebuilding the Rust RPC oracle.
It compares every height against reconstructed Rust validator and
parameter histories, checks ABCI result encoding and exercises startup
with a mismatched state store.

`tx` also requires BLOCKS and STATE. Pass the transaction hash and
optionally `prove=true`. It returns the indexed inner transaction and
its FinalizeBlock result. The inclusion proof uses the original block,
including the wrapper needed to locate a blob payment's shares.

### Event searches

With BLOCKS and STATE, the server builds a local index of transaction
and block events on startup. `tx_search` and `block_search` accept
CometBFT query strings, `page`, `per_page` and `order_by`. Transaction
search also accepts `prove`. For example, use JSON-RPC parameters
`{"query":"message.sender EXISTS AND tx.height>=2","per_page":"5"}`.
The server scans the in-memory index and caches up to 32 MiB of encoded
results. This design targets small local archives. It needs memory for
the index as well as the stores. Numeric matching handles ordinary
nonnegative decimals. Timezone offsets, scientific notation and
unusual timestamp syntax have incomplete coverage.

After rebuilding the RPC oracle, run `python tests/search_rpc.py` for
recorded Go replies and live Rust index comparisons. The live checks
compare ordered transaction positions and block heights with counts.

### CometBFT gRPC payloads

`target/celestia-signed block-api BLOCKS STATE` accepts length-delimited
local requests. Each request has the full gRPC method path in field 1,
the protobuf request bytes in field 2 and optional public Status settings
in field 3. A response contains one field 1 per protobuf reply in stream
order, or gRPC status code and message in fields 2 and 3. This command
uses stdio.

Supported methods are BlockAPI BlockByHeight, BlockByHash, Commit,
ValidatorSet and Status, BlobstreamAPI DataRootInclusionProof and
BroadcastAPI Ping. The height stream uses the seen commit. Hash lookup
requires the canonical commit from the next height. The optional Status
settings are DefaultNodeInfo in field 1, the public validator key in
field 2 and a catching-up flag in field 3. Without settings, Status only
reports the archive's sync information. `python tests/block_api.py`
checks recorded calls, including errors and proof options.

### Genesis RPC

Append a genesis file to the archive arguments, for example
`target/celestia-signed rpc-http JOURNAL 0 BLOCKS STATE genesis.json`.
The same order works with `rpc` and `rpc-pool` without the port.
Supply the original trusted file. The server checks the chain ID and
validates genesis fields, but cannot authenticate the file from the
journal. Both SDK AppGenesis and CometBFT GenesisDoc are accepted.

`genesis` returns documents up to 16 MiB. For larger documents, read
`genesis_chunked` starting at chunk 0 and concatenate the base64-decoded
bytes. `python tests/genesis_rpc.py` checks document bytes against Rust
GenesisData at the size boundary. `python tests/rpc_http.py` also checks
Go responses over loopback.

### Node services on ABCI

The application recognizes the reference node service methods for
Tendermint, transaction lookup, status and gas estimation. Standalone
ABCI uses offline node behavior. It checks query context and request
encoding, supports nested ABCIQuery for app, store, p2p and custom paths,
and rejects transaction broadcasts through ABCI. Methods that require
an RPC client return the offline status. `python3 tests/node_services.py`
checks v9 and v10 against the in-memory Rust application.

The live observer also answers SDK block, validator-set, sync and
transaction-status queries through REST and gRPC after a commit. GetTx,
GetTxsEvent and GetBlockWithTxs use the same block and transaction
indexes as JSON-RPC. The SDK returns decoded transactions, paginated
results and the block timestamp at whole-second precision.
GetNodeInfo uses the configured public identity and identifies this
build as celestia-rattle. The SDK block projection omits Data.hash,
as in Rust's JSON-RPC conversion. The CometBFT BlockAPI stream retains
the original bytes. Run `python3 tests/live_services.py` with grpcio to
compare against Rust's SDK client reading the same loopback RPC server.

The live SDK BroadcastTx method accepts sync and async modes over gRPC
and POST `/cosmos/tx/v1beta1/txs` after the first commit. Both share the
local JSON-RPC admission queue. The gas estimator uses the network and
node price floors, samples pending transactions at 70% square occupancy
and simulates usage on a reversible CheckTx branch. Run
`python3 tests/live_admission.py` with grpcio to compare the Rust SDK
and Rattle on independent observers, including a one-share square,
a pending transfer, duplicate submissions and a blob transaction.

### SDK REST gateway

`target/celestia-signed rest-http JOURNAL PORT` serves the SDK REST API
on loopback. Port 0 selects a free port and the server prints its address
on stdout. For a live view add `--rest-port=0` to `observe-http`. The
REST listener address appears on stderr after the RPC and optional gRPC
addresses. For example, GET `/cosmos/bank/v1beta1/supply` queries the
latest committed token supply. Set `x-cosmos-block-height` for a historical
read. The HTTP adapter accepts fixed-length and chunked requests up to
64 MiB with one request per connection. `python3 tests/rest_http.py`
compares HTTP status and JSON bytes with Rust.

`target/celestia-signed rest JOURNAL` loads the committed application and
accepts framed requests with method (1), URL path and query (2), optional
`x-cosmos-block-height` text (3) and optional JSON body (4). Replies
contain HTTP status (1) and JSON bytes (2). The gateway follows 190
bindings in declaration order, with nested pagination, named parameters
and IBC wildcard paths. Calls use the SDK query path. Services requiring
an external CometBFT client return the Rust offline errors.

Run `tests/oracle.sh`, `tests/rest_oracle.sh` and `python3 tests/rest.py`
with the reference checkout. The REST oracle compiles the Rust gateway
source against the in-memory app. `tests/generate_rest.py` regenerates
the HTTP bindings and message tables. The tests cover all route templates
on three chains. `python3 tests/rest_devnets.py` runs all 181 GET bindings
against the 32 devnet histories with validator and account addresses
derived from each genesis. `python3 tests/rest_posts.py` covers all nine
POST bindings including recorded signed transactions, type checking and
malformed JSON. JSON conversion is partial, especially for arbitrary
nested transaction bodies, maps, enums and malformed input.

### Local gRPC server

Run `target/celestia-signed grpc JOURNAL BLOCKS STATE PORT [PUBLIC_CONFIG]`
with matching archive files. Port 0 prints an automatically assigned
loopback address. PUBLIC_CONFIG contains the optional binary Status
settings described above. The server checks the chain, committed height,
block ID and app hash on startup and serves a fixed view of the archive.

The signed build uses Rust tonic and Tokio for plaintext HTTP/2 on
127.0.0.1. Rattle dispatches the block services above and SDK queries
including historical reads via `x-cosmos-block-height`. Requests are
limited to 4 MiB. Execution is serialized and streaming replies are
buffered. There is no live subscription or transaction submission here.
Use `python tests/grpc_server.py` with grpcio installed and the ABCI
oracle built to compare wire responses with Go recordings and live
celestia-rs queries. The 5,952 calls cover malformed metadata, missing
heights and protobuf request errors across module and application services.

### Archive status

With BLOCKS and STATE, `consensus_state` and `dump_consensus_state` reconstruct
the initial round after a restart at the archive tip. The logical clock is
the final block time and the default startup timeout is one second. Both
methods verify the seen commit, including vote extensions when enabled.
Archive views contain no peers. On live observers, `dump_consensus_state`
also lists connected peers, with observed proposals, parts and vote bitmaps
for round connections. Other transports have null peer state. On a live
`--validator` node both methods also show the current proposer, accepted
proposal, local votes, validated quorums, block lock, valid block and decision, including
before the first commit. The view retains up to 64 rounds per height.
The last valid proposal survives a lock release. Renewing a lock without
a proposal only advances the locked round. Restart restores both views,
the current signed checkpoint, its prevote certificate
when available and the preceding precommit quorum. Other observed votes are
transient. Start times use the archive clock. Run `python tests/participant_rpc.py`
to compare vote strings and power totals with the Rust height vote set
through a proposer change and restart. Run `tests/nodestore_oracle.sh`
and `python tests/round_rpc.py` to compare the reconstruction with Rust
ConsensusState at the same clock.

Append PUBLIC_CONFIG after genesis.json for `rpc`, `rpc-pool` or
`rpc-http` to enable `status`. Use the same binary Status settings as
gRPC with both DefaultNodeInfo and the public validator key. The app
version comes from consensus parameters at the tip. Voting power uses
the tip's validator set during sync and the next set otherwise.
`python tests/status_rpc.py` exercises a power change against Rust.

For archives, `net_info` reports zero peers. Repeated strings in field 4
of PUBLIC_CONFIG describe the archived node's listeners. Live observers
also report their block sync, round and CAT listeners and authenticated
connections. Each connection has its own ID, direction, channels, duration
and MConnection byte counts. Direct writes have zero send queue capacity.
Run `python tests/net_info.py` to check all three transports and disconnects.

### Local transaction admission over HTTP

`target/celestia-signed rpc-pool-http JOURNAL PORT [BLOCKS [STATE [GENESIS [PUBLIC_CONFIG]]]]`
uses the same transient pool and restarted CheckTx context as `rpc-pool`.
Requests share a single admission queue on loopback. There is no peer
broadcast, block production or durable queue. Use only in a trusted
local environment. `rpc-http` remains read-only.

`python tests/pool_http.py` compares signed checks against a reopened
Rust app, races identical submissions, verifies restart behavior and
replays Go pool requests. Nine decoder messages use the reference
suite's formatting normalization. The separate gRPC service follows
celestia-rs in returning UNIMPLEMENTED for BroadcastAPI BroadcastTx.

JSON-RPC batches accept up to ten requests, including notifications.
The server validates the envelopes before running any calls, then
executes them in order. Notifications produce no replies. A batch
does not roll back earlier calls if a later handler fails.
`python tests/rpc_requests.py` compares parsing and dispatch with the
Rust server. The local JSON reader still limits nesting to 64 levels
and some syntax diagnostics differ. The HTTP adapter accepts form
arguments on POST paths as well as GET query strings.

### Bank delivery errors and vesting creation

`python tests/signed_bank_errors.py` exercises v9 and v10 transfers with
malformed recipients, module accounts, missing and unsorted coins,
invalid multisends, vesting dates, disabled transfers, account creation
and rollback. It compares complete ABCI replies with Rust at successive
gas boundaries through a vesting payment.

`python tests/wide_bank.py` imports a non-staking denomination at the
SDK maximum of 2^256 − 1, then checks signed sends, multisends, output
overflow, insufficient funds, balance and supply queries, and every
commit. Bank balances use decimal digits. Other keepers still use
128-bit amounts for operations such as staking.

### Simulation coverage

The signed server uses the delivery message router for
`/cosmos.tx.v1beta1.Service/Simulate` and `/app/simulate` at the latest
committed height. It discards message and ante writes. Simulation
does not authenticate signatures or guarantee admission. Blob gas
estimates use the signed message's declarations without a DA wrapper.
Non-empty response types still require explicit JSON encoding support.

`python tests/simulate_ica.py` compares repeated gRPC and JSON simulations
of module queries and channel upgrades. It verifies that later transactions
can still consume each simulated proof.

`python tests/simulate_devnets.py` inserts both queries before recorded
transactions and compares every reply and subsequent commit with the
Rust app. It exercises 841 transactions in the devnet corpus.
`python tests/simulation_routes.py` repeats identical requests before
committing a transfer and vesting creation. It covers both successful
and failing circuit changes, blob payments and mixed transactions.

`python tests/check_shapes.py` compares initial and repeated CheckTx
rejections for oversized SDK batches, unwrapped blob payments and
malformed Fibre promises. `python tests/fibre_basic.py` checks escrow
coins, payment promises, timeouts and validator signature lengths through
CheckTx, both simulation endpoints and FinalizeBlock, followed by a
signed payment using the original sequence.

Run `python tests/blob_basic.py` to compare stripped blob payment validation, mixed message execution and rollback against celestia-rs on v9 and v10. Proposal processing still requires attachments.

### Signed application regression tests

After building both binaries and running `tests/oracle.sh` against the sibling
`celestia-rs` checkout, run `tests/application_cases.sh`. It signs new
transactions with temporary keys and compares ABCI responses against Rust.
The tests cover the following behavior.

- CheckTx validates blob attachments on admission. Recheck expects an
  already admitted envelope and repeats structural decoding and SDK checks.
  Keep Recheck on the trusted consensus interface.
- Both simulation endpoints begin with CheckTx reservations. They roll
  back their own writes. Commit clears reservations before rechecking
  the remaining mempool.
- Validator reward deposits transfer coins to distribution, split the
  commission and shared rewards, and increase outstanding rewards. The
  signed tests check rollback, store writes, events and gas exhaustion.
- Generic authorization tests try all 391 descriptor types as grant targets.
  Matching a registered target does not establish full execution coverage
  for that message. Delegated execution tests separately exercise the
  single-signer rule and validation of the complete action list.
- Explicit grant pruning stops at 75 queue entries. Automatic processing
  handles up to 200 entries in each module, before transaction execution
  for authz and after it for feegrant.

Run `python tests/standalone.py` separately for the 32 recorded devnets.

### Authorization gas and error logs

`python tests/grant_gas.py` retries signed transactions at the gas used
by the previous failure. It checks account creation, allowance grants and
revocations, expiration queue replacement and two delegated bank sends.
The second send consumes the remaining grant. Failures must match the
SDK's first exhausted operation and leave the same committed state.

`python tests/exec_errors.py` compares failed delegated actions and
simulations. `python tests/compact_text.py` separately checks message
formatting against the Rust router's gogoproto printer. Rebuild the
reference binaries with `tests/oracle.sh` first. The signed executable's
`tx-text 9` and `tx-text 10` commands read alternating varint-framed
type URLs and protobuf payloads and emit one framed message string per
pair. The renderer falls back to the type URL for unsupported oneofs.
Regenerate the field metadata with `python tests/generate_text.py`
after building the reference.

`python tests/grant_encoding.py` checks re-encoding of reordered fields,
validator policies, expiration timestamps and SDK integer literals.
`python tests/wide_grants.py` exercises authorization and fee allowance
limits up to 2^256 − 1, duplicate denominations, overflow and unsorted
spend limits. An allowance can exceed the balance held by the account.

### Requests during block finalization

On the signed server, `InitChain` populates the finalize cache. Before
the first flush, the SDK check state cannot read the minimum fee
parameters. After `FinalizeBlock`, CheckTx reads its own reservations
over the flushed stores and retains the prior header. At height zero
it verifies signatures with account number zero. Commit installs the
new time and clears reservations. Regular historical queries continue
to read committed roots.

`python tests/pending_check.py` compares interleaved CheckTx, rechecks,
QuerySequence, Info, simulation and proposal calls against celestia-rs.
It covers both versions with and without existing reservations.
`python tests/wide_mint.py` compares annual provisions, coin creation
and supply through three commits with larger initial allocations.
Initial allocations through 2^254 utia exercise amounts above 128 bits
in a single block. The standalone mint calculator can also project beyond
the SDK storage range. Application execution checks the LegacyDec bound
before truncating the provision to whole tokens.

`python tests/wide_rewards.py` exercises reward ratios, the community
pool, commission, historical distribution queries and repeated claims.
`tests/claim_gas.py` compares full ABCI replies at 312 gas limits across v9 and v10 for zero and nonzero reward payouts and validator commissions.
`tests/delegate_gas.py` checks new and repeated delegations, exhausted balances, rejected debits and validator address normalization against the Rust application.
`python tests/wide_deposits.py` funds the community pool and a validator
from a 256-bit non-staking balance, including an overdrawn transaction
and a signed withdrawal. Distribution uses 18-place scaled amounts.
Staking tokens still have a 128-bit limit. `tests/wide_staking.py` uses
shares above 128 bits for validator registration, delegation, unbonding,
cancellation, redelegation, reward claims and queries on both versions.
`tests/wide_votes.py` checks the same precision in weighted governance
votes, including a delegator overriding a validator on two proposals.

The signed staking tests in `tests/application_cases.sh` retry each
operation at the gas used by the previous failed attempt. They compare
the complete ABCI response and commitment with celestia-rs, including
failed multi-message transactions. They exercise both versions across
delegation, partial and full undelegation, cancellation, redelegation,
validator registration, edits, unjailing, and validator removal with and
without a commission payout.

### Cosmos SDK arithmetic

`./celestia sdk-math` evaluates length-delimited protobuf calls, each
with an operation name in field 1 and repeated string arguments in
field 2. Results are framed ASCII values. Invalid arguments, arithmetic
errors and recovered panics are reported as `error` by this comparison
interface. The operation names follow the celestia-rs math corpus.
The implementation uses signed magnitudes, a 256-bit integer bound,
and 18 decimal places for LegacyDec. Wider intermediate products are
rounded before range checking.

Run `python tests/sdk_math.py` against the 12,446 Go-generated vectors.
After `tests/oracle.sh`, run `python tests/math_reference.py` for 6,906
additional deterministic inputs. The latter compiles the evaluator
from the sibling celestia-rs checkout and links its math crate.

`python tests/wide_fees.py` compares simulation, CheckTx and delivery
with fees above 128 bits. V9 recovers an integer overflow when scaling
a fee by one million exceeds the SDK integer bound. V10 gives the same
fee zero priority and proceeds to the balance check.

`python tests/gov_gas.py` compares complete signed ABCI replies at
successive gas limits for submission, an overdrawn initial deposit,
voting period activation and both ordinary and weighted ballots.
`tests/gov_cancel.py` covers cancellation with outstanding votes and
multiple deposits, burning the fee, paying another account or crediting
the community pool. It also checks missing and closed proposals.
`tests/wide_gov.py` repeats the deposit and cancellation paths with
250-bit amounts. It compares proposals, deposits, both account balances,
total supply and community pool queries after each commit.
`tests/gov_payouts.py` executes approved single and multi-recipient
transfers, including a proposal that funds the governance account and
then pays two recipients. It checks rollback when a later community
pool spend fails. `tests/gov_errors.py` compares signed rejection
responses for malformed deposits, metadata and nested signers.
`tests/gov_params.py` checks 30 rejected governance parameter changes
and a successful update under each application version. Rejections
retain the SDK error wording in the proposal's stored failure reason.
The same suite votes on blob pricing and square size changes. Invalid
updates fail the proposal while the block commits. `tests/blob_genesis.py`
checks the corresponding parameter limits and missing fields at InitChain.
Staking proposal tests distinguish ante restrictions on the bond
denomination and unbonding period from EndBlock checks on validator
limits, entry limits and minimum commission.
`tests/gov_circuit.py` checks grants, multi-message trip and reset
actions, and rollback of a failed proposal in the same EndBlock tally.
The grantee exercises the new permission in subsequent signed blocks.

`tests/circuit_gas.py`, `tests/signal_gas.py` and `tests/escrow_gas.py`
walk individual SDK gas charges for circuit permissions, validator
version signals, upgrade voting power, provider registration and Fibre
escrow. Tests include partial rollback, pending withdrawals, missing
accounts and exhausted balances.
`tests/wide_escrow.py` deposits 245-bit amounts in a second denomination,
requests two withdrawals and checks their maturity. It also checks
rollback of mixed-denomination requests against the Rust app.

### ABCI execution and recovery checks

Run `python tests/before_init.py` to compare 170 startup replies with
celestia-rs. Before InitChain, signed CheckTx runs the SDK checks against
empty stores. PrepareProposal returns the candidates unchanged and
ProcessProposal rejects the proposal. The tests also reopen both journals.

Run `python tests/query_heights.py` to compare all 175 SDK routes across
startup, InitChain and the first two blocks. The signed server distinguishes
uncommitted IAVL stores from unknown stores before initialization.

Run `python tests/simulation_stages.py` to compare both simulation endpoints
through the first two blocks. The app route reads current CheckTx state
even when the query specifies a different height. The SDK service applies
its height checks first. Genesis writes become visible after FinalizeBlock.

Run `python tests/init_chain.py` to compare signed initial heights,
omitted consensus parameters, module versions and journal restarts.
Run `python tests/genesis_json.py` for JSON syntax errors, nesting limits,
escaped keys and duplicate sections. The signed decoder compares decoded
keys and passes the last value of a duplicate key to the keeper.
Run `python tests/genesis_defaults.py` for omitted auth, bank, distribution,
staking and slashing parameters. These cases check the first committed
root, including the waiting pool balance when no validator is elected.

Run `python tests/genesis_types.py` to check module type errors against
the SDK genesis schemas for both application versions.
The application treats initial heights below one as one. An absent
consensus record leaves its store mounted and its query returns the SDK
error. When a current-version genesis omits Fibre, the keeper uses
default parameters without inserting a parameter record.
Run `python tests/genesis_sections.py` to check absent and null module
sections, including missing parameters and errors during validator
creation or the first BeginBlock.

The signed ABCI server uses the request header height for transaction
timeouts, validator updates, IBC and upgrade processing. Store versions
advance once per successful Commit. The verified chain commands still
require contiguous signed blocks. Run `python tests/abci_heights.py`
to compare negative, skipped and repeated heights, a failed block followed by a
later header, CheckTx timeouts and journal recovery against celestia-rs.

Run `python tests/block_time.py` for signed timestamps from year 1 through
9999, including staking, governance and Fibre deadlines across the Unix
epoch. These tests compare commits against celestia-rs, reopen the journal
and restore snapshots with outstanding requests.

The signed server can also commit directly after InitChain. This saves
the initial validator updates, module balances and minter before any
block hooks run. The journal stores an explicit Commit request for this
case. Earlier readers cannot replay that record. Run
`python tests/genesis_commit.py` to compare the initial state and two
following blocks, including a restart after the genesis commit.

If multiple FinalizeBlock requests succeed before Commit, their writes
share a single working version. The journal saves the requests together
in one checksummed record at Commit. Restarting before Commit discards
the entire group. The existing record format still applies to a single
FinalizeBlock. Older readers cannot open journals containing grouped
records. The 128 MiB record limit applies to the whole group.
A repeated InitChain can write consensus parameters and the module version
map before the capability keeper rejects it. The signed server records
these requests with the working block at Commit. Replaying such a batch
requires a reader that understands rejected initialization requests.
Run `python tests/repeat_init.py` for 56 v9 and v10 histories that place
the repeated request before or after FinalizeBlock on either side of the
first commit. The tests compare exception replies, app hashes, consensus
queries and journal restarts. Changing SDK versions this way can leave a
partially initialized store. Use the upgrade handler for migrations.

`python tests/gov_payouts.py` exercises voting, execution and rollback
for distribution withdrawals, delegations, unbonding, cancellation,
redelegation, vesting creation, Hyperlane configuration, ICA upgrades and
ICA packet delivery. Voted packets use the same nested message dispatcher
as signed relayer transactions, including payment and staking rollback.
It checks authority cancellation before flushing completes, proof requirements
afterward, and rollback when a later proposal message fails. The test
checks proposal events and queries as well as the resulting app hashes.

`python tests/ibc_gas.py` and `python tests/hyper_gas.py` resubmit
signed transactions at each successive failing gas charge. These tests
cover IBC clients, channel initialization, native and voucher transfers,
Warp collateral, gas payments and claims. The signed delivery tests in
`tests/signed_process.py` and `tests/collateral_receive.py` also exercise
the v9 and v10 differences in payload length and recipient handling.

### Local ABCI options

The signed server accepts these flags after the command name in stdio,
TCP and snapshot modes. Replaying a journal ignores local halt settings.
The default behavior is unchanged when flags are omitted.

| Flag | Effect |
| --- | --- |
| `--halt-height=N` | Reject FinalizeBlock at height N and above. Zero disables it. |
| `--halt-time=N` | Reject FinalizeBlock at or after Unix second N. Zero disables it. |
| `--min-retain-blocks=N` | Report a retention height in Commit. Zero requests no block pruning. The journal remains intact. |
| `--minimum-gas-price=0.005` | Set the local CheckTx floor in utia per gas and report it in Config. The network fee rule still applies. |
| `--home=DIR` | Write `DIR/data/upgrade-info.json` when an upgrade requires another binary. |

Run `python tests/node_options.py` after rebuilding the oracle to compare
the local settings, restart behavior and upgrade plan with celestia-rs.

The RPC, RPC pool, HTTP, gRPC, observe-stream and observe-http commands also accept
`--minimum-gas-price=PRICE`. They apply it after replaying the journal.
The Config query reports the chosen price, and pool admission applies it
without changing the saved blocks. Run `python tests/rpc_restart.py` for
checks on either side of the fee rounding boundary, including a rejected
broadcast that leaves the pool empty.

The two snapshot server commands also accept `--snapshot-interval=N`
and `--snapshot-keep-recent=K`. With an interval, they advertise format-3
snapshots at multiples of N and keep the most recent K successful snapshots
(default 2, zero keeps all). An explicit interval of zero disables creation.
Omitting both flags keeps the original latest-height behavior.

When both `--home=DIR` and `--snapshot-interval=N` are present the snapshot
server publishes format-3 images under `DIR/data/snapshots/HEIGHT/3`.
Use a dedicated home with the same journal and chain on restart.
The TCP server, observers and the start command make a snapshot on a
thread while blocks continue. It reads a retained version in steps of
about a millisecond, so it appears some time after the commit. If two are
still in progress, the next one is skipped. Files stay in a hidden directory
until the snapshot is complete, and a restart removes unfinished ones. The
stdio server makes it before the reply to Commit. Existing images survive
a schedule change, even when N becomes zero. On startup the server verifies
all chunk hashes and ignores heights above the state. It prunes only
snapshots written by Rattle. Run `python tests/snapshot_disk.py` to compare
the contents with Rust and test both readers. With a Go node in
`CELESTIA_APPD`, `python tests/start_snapshot.py` compares the bytes of all
chunks, also after a crash.

Without that combination the server builds snapshots on demand from historical
roots, including after journal replay. It caches metadata and one
compressed image. Changing the schedule on restart changes the snapshots
available from that history. The v9 to v10 transition skips the version
where the newly mounted stores have no committed roots. Run
`python tests/snapshot_schedule.py` to check the list, chunk contents,
retention heights and journal recovery against celestia-rs.

## Older app versions

`src/release.rt` holds the rules that depend on the app version,
`src/v046_to_v4.rt` the upgrade to version 4, and `src/upgrades.rt` the upgrades
to versions 5, 6, 8 and 9. For versions before 9 the program only executes
blocks: it does not propose blocks or check proposals like the old releases.

App versions 1 to 3 used cosmos-sdk v0.46. `src/v046_app.rt` executes their
blocks with modules of their own (`src/v046_*.rt`) and presents them as
FinalizeBlock. It answers no module queries of that SDK, and CheckTx rejects
every transaction. State sync takes the snapshots of those versions (format
2) too. The first version 2 height is not in the state: the program knows it
for the public networks.

Run `python3 tests/go_replay.py` to execute recorded Go blocks of versions 1
to 11, with each upgrade, and compare the results, events, validator updates,
parameters and the content of every store. Set `CELESTIA_REPLAYS` to a
checkout of celestia-rs. The recordings that go back to a genesis also compare
the root of each store and the app hash. The others start from the pairs of a
state, whose trees do not have the shape of the trees in Go. A name with `@5`
starts from the snapshot that Go wrote at height 5, and `--restart` starts a new
application from the database after each block. `python3 tests/old_state.py`
kills the application at random moments instead, from version 1 to 5.

`segment` executes a range of blocks from Mainnet without a network. It takes
a Go snapshot or a genesis file, and reads the chain state and block sync
responses from standard input, each with a length prefix:

```sh
target/celestia-signed segment --snapshot="$DIR" --debug="$OUT" < blocks
```

It verifies the commit of every block and compares each app hash and result
hash with the next header. At the first difference it stops. With `--debug` it
then writes the results of the last block, the root of each store and the
pairs that the block wrote. With `--home=DIR --snapshot-interval=N` it saves the
state every N blocks, and keeps the last two. A later run can start there.
