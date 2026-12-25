#!/usr/bin/env bash
# Requires both Rattle binaries and the sibling celestia-rs oracle.
set -euo pipefail
cd "$(dirname "$0")/.."
for suite in \
    mint_time mint_denom before_init first_check abci_wire consensus_wire validator_reports evidence_age commit_wire block_gas simulation_decoder check_types multisig_aux check_decoder controller_validation finalize_decoder finalize_wrappers finalize_ante simulation_ante check_ante fee_addresses proposal_heights proposal_encoding proposal_gas proposal_decoder proposal_ante proposal_fallback query_heights query_wire service_wire simulation_stages vote_requests simulate_ica init_chain genesis_json genesis_fields genesis_types genesis_defaults genesis_signatures genesis_validators genesis_delegations genesis_election genesis_governance genesis_circuit genesis_queries genesis_clients genesis_channels genesis_upgrades genesis_packets refund_balance genesis_signals genesis_fibre genesis_hyper genesis_blobs genesis_promises genesis_order genesis_transfers genesis_vesting genesis_multiple genesis_rewards genesis_exec genesis_commit genesis_sections genesis_ports abci_heights reopen_check upgrade_check relay_check packet_noop receive_recheck receive_tokens packet_fields packet_unicode receive_errors packet_time packet_ack transfer_ack packet_gas settlement_gas settlement_proofs node_options snapshot_retry snapshot_disk snapshot_schedule genesis_duration blob_genesis blob_basic blob_check check_shapes check_simulation pending_check \
    provider_basic signal_gas escrow_gas wide_escrow promise_gas promise_window fibre_admission fibre_basic fibre_params bridge_basic signed_hooks wide_igp wide_warp hyper_gas signed_process staged_ism ism_values signed_remote collateral_receive admin_routes \
    client_headers client_status client_trust \
    ibc_admin ica_upgrade ica_upgrade_errors ica_receipts ica_conditions ica_crossing ica_metadata ica_handshake ica_reopen ica_registration ica_cancel ica_timeout ica_close ica_packets ica_execution safe_wire safe_queries safe_staking safe_clients safe_query_gas settlement_conditions receive_conditions send_conditions localhost_packets localhost_check local_forward forward_metadata forward_depth forward_next forward_time channel_conditions channel_versions connection_handshake connection_conditions connection_versions channel_handshake signed_close signed_prune ibc_gas wide_ibc ibc_software ibc_signers \
    delegate_gas undelegate_gas cancel_gas redelegate_gas validator_exit edit_gas register_gas unjail_gas \
    withdraw_address claim_errors claim_gas validator_deposit community_deposit deposit_gas \
    circuit_gas gov_circuit gov_grants gov_errors gov_denoms gov_params gov_payouts gov_escrow gov_actions gov_gas gov_cancel grant_errors wide_bank wide_vesting wide_fees wide_staking wide_gov wide_votes wide_mint wide_rewards wide_deposits wide_grants grant_encoding grant_routes exec_actions exec_coins exec_errors compact_text grant_gas \
    feegrant_gas allowance_errors allowance_reset allowance_expiry prune_grants
do
    printf '\nRunning %s\n' "$suite"
    python -u "tests/$suite.py"
done
