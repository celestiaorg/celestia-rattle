#!/usr/bin/env bash
# Requires the signed build, the ABCI, RPC and nodestore oracles, and loopback.
set -euo pipefail
cd "$(dirname "$0")/.."
for suite in \
    votes vote_set height_votes participants round_rpc wal signer_wal \
    evidence live_evidence round_evidence \
    round_net round_stream round_power round_disconnect round_membership \
    round_recovery round_split round_regroup round_reconnect round_selection \
    round_mesh round_rejoin
do
    printf '\nRunning %s\n' "$suite"
    python3 -u "tests/$suite.py"
done
