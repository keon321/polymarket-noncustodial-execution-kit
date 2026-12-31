# Polymarket Non-Custodial Execution Kit

Minimal, zero-dependency Python 3.10+ reference implementation for **bilateral zero-trust verification and non-custodial execution** on Polymarket short-horizon BTC-5m markets (`btc-updown-5m-*`).

- **Zero custody**: The execution partner retains 100% custody of wallets, funds, and private keys on their own node.
- **Zero strategy disclosure**: The signal publisher keeps all research and signal generation servers private and pushes only raw single-order execution intents.
- **Zero copy-trading risk during verification**: Pre-settlement `SHA-256 Commit-Reveal` proves live edge mathematically without exposing active wallets or live timestamps before expiry.

> **Scope & Safety Notice**: This repository is an offline, dry-run audit and verification kit using only the Python standard library. It performs **no** network I/O, **no** wallet access, and **no** live order submission. Production deployment requires durable state storage, authenticated ledger reconciliation, clock synchronization, token-to-market verification, and an independent security audit.
>
> **Jurisdiction Notice**: Eligible non-US jurisdictions only. Each execution partner retains sole custody of funds, private keys, and local regulatory compliance.

---

## Architecture Overview

```text
+--------------------------------------------------+
|          Signal Publisher (Private Node)         |
|  - Research models & live signal generation      |
|  - Central $500/window Round-Robin allocator     |
+------------------------+-------------------------+
                         |
     Shadow Mode (7d):   |   SHA-256 commitment during window
                         |   Plaintext reveal at settlement + 10s
                         |
     Live Mode:          |   HMAC-signed raw single-order intent
                         |   (window_slug, token_id, BUY, price, size, ttl)
                         v
+--------------------------------------------------+
|      Execution Partner (Client-Owned Node)       |
|  - Audits & runs this minimal open-source signer |
|  - Enforces 6 local Fail-Closed risk guards      |
|  - Signs EIP-712 locally (keys never leave node) |
+--------------------------------------------------+
```

---

## Repository Contents

| File | Purpose | Dependencies |
| :--- | :--- | :--- |
| `commit_reveal.py` | Canonical `SHA-256` commitment generator, window-bound timestamp validator, and standalone verification CLI | Python stdlib only |
| `dumb_signer.py` | Local Fail-Closed intent validator (`Signer`), dry-run `PyClobV2Adapter` interface, and `$500/window` `RoundRobinAllocator` | Python stdlib only |
| `PROTOCOL.md` | Full specification covering trust boundaries, 7-day shadow verification, controlled execution, and bi-weekly HWM settlement | Documentation |
| `examples/` | Pre-generated `sample_commit.json` and `sample_reveal.json` pair for instant CLI testing | JSON fixtures |
| `tests_mvp/test_mvp_closed_loop.py` | Closed-loop unit tests covering tampering, replay, risk caps, circuit-breaker halt, and 100-window fair allocation | `unittest` |

---

## Local Fail-Closed Risk Guards (`dumb_signer.py`)

Before any signing backend is invoked, the client node enforces six non-bypassable checks in memory under a thread lock:

1. **HMAC Authentication**: Constant-time `hmac.compare_digest` verification over canonical JSON payload.
2. **Replay Protection**: Strictly monotone integer `seq` and unique `intent_id` tracking.
3. **Market & Side Whitelist**: Hardlocked to `^btc-updown-5m-[0-9]+$` and `side == "BUY"`.
4. **Price & Order Size Caps**: Bounded by `0.01 <= limit_price <= hard_max_price` (default `0.85`) and `size_usd <= max_order_usd`.
5. **TTL Expiry & Clock Check**: Rejects stale or future-dated intents (`0 < ttl_ms <= 5000` and `0 <= now_ms - sent_ts_ms <= ttl_ms`).
6. **Window Cap & Daily Loss Circuit Breaker**: Enforces per-window aggregate cap (`max_window_usd`) and halts all execution immediately once `daily_pnl <= daily_loss_limit_usd` (default `-$150`) or upon any backend exception until explicit operator review.

---

## Audit in Three Minutes

Requires Python 3.10+. No `pip install` needed.

```bash
# 1. Run the full closed-loop unit test suite
python -B -m unittest discover -s tests_mvp -v

# 2. Verify the bundled Commit-Reveal sample pair via CLI
python -B commit_reveal.py verify examples/sample_commit.json examples/sample_reveal.json
```

Expected CLI output:

```json
{"valid": true, "reason": "OK"}
```

The CLI exits with code `0` only when the canonical preimage (`v1|window_slug|side|max_price_4dp|commit_ts_ms|salt_hex`), window timestamp bounds, and digest match strictly. When verifying against real markets, retain an independently timestamped publication receipt and pass `settlement_ts_ms` to `verify_reveal()`.

---

## Protocol & Contact

See [`PROTOCOL.md`](PROTOCOL.md) for the complete shadow verification, anti-crowding `$500/window` round-robin allocation, and bi-weekly (14-day) high-water mark settlement rules.

- **Research & Updates (X / Twitter)**: `@stzhyzh` (`KK | Polymarket Microstructure`)
- **License**: [MIT](LICENSE)
