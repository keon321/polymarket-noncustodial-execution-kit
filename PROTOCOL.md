# Protocol

## Trust and custody

The publisher supplies commitments and execution intentions. Each client retains custody of its funds and keys. The client validates every intent locally and may refuse it. The publisher does not receive wallet keys; clients do not need the publisher's internal implementation. This kit is an offline demonstration, not a live trading service.

Eligible non-US jurisdictions only; client retains full custody of wallet, keys, and local compliance.

## Shadow verification

For seven days in SHADOW_COMMIT_REVEAL mode, publish only the commitment record and an independently timestamped receipt during the window. Keep the reveal private until official settlement plus ten seconds. The canonical UTF-8 preimage is:

    v1|window_slug|side|max_price_4dp|commit_ts_ms|salt_hex

Use a fresh cryptographically random 32-byte salt. Compare the revealed digest, window bounds and official settlement time. A digest is not a timestamp, an attestation of execution, or proof of zero information leakage. Never publish the salt or reveal early.

## Controlled execution

LIVE_EXECUTION is a separately approved integration, not enabled here. Authenticate the entire intent with HMAC, enforce monotone sequence and unique IDs, validate the market and token, enforce a price cap, TTL, per-order and per-window caps, and a daily loss halt. A halt requires explicit operator review and reset. Reserve capacity before invoking a backend; uncertain execution must halt pending reconciliation. Persist state atomically across restarts in any production integration.

A central allocator reserves at most USD 500 in total per window across clients. Rotate first priority per window, allocate against remaining capacity, and publish allocation receipts. The included allocator demonstrates this in one process; distributed operation needs a shared transactional ledger and idempotent reservations.

## Settlement and suspension

Reconcile official results and costs against client receipts. Every 14 days, calculate eligible gains against the agreed high-water mark and request client-approved on-chain settlement. Record the transaction receipt and carry the new high-water mark forward only after reconciliation. Allow a 72-hour grace period for discrepancies; after that, suspend the client's signal access until resolved. No transfer or token service is implemented by this kit.
