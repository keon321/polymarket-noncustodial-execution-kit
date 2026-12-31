"""Commit to a window intent without disclosing its contents."""
import argparse
import hashlib
import hmac
import json
import re
import secrets
from decimal import Decimal, InvalidOperation

SLUG = re.compile(r"btc-updown-5m-[0-9]+", re.ASCII)
SALT = re.compile(r"[0-9a-f]{64}", re.ASCII)


def _validate(slug, side, price, stamp, salt):
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise ValueError("invalid window")
    if side not in ("UP", "DOWN") or type(stamp) is not int:
        raise ValueError("invalid side or timestamp")
    start = int(slug.rsplit("-", 1)[1]) * 1000
    if not start <= stamp < start + 300000:
        raise ValueError("timestamp outside window")
    if not isinstance(salt, str) or not SALT.fullmatch(salt):
        raise ValueError("invalid salt")
    try:
        p = Decimal(str(price))
        if not p.is_finite() or not 0 < p < 1 or p != p.quantize(Decimal("0.0001")):
            raise ValueError("invalid price precision")
    except InvalidOperation as exc:
        raise ValueError("invalid price") from exc
    return p


def _digest(slug, side, price, stamp, salt):
    p = _validate(slug, side, price, stamp, salt)
    raw = f"v1|{slug}|{side}|{p:.4f}|{stamp}|{salt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_commitment(window_slug, side, max_price, commit_ts_ms, salt_hex=None):
    salt = secrets.token_hex(32) if salt_hex is None else salt_hex
    digest = _digest(window_slug, side, max_price, commit_ts_ms, salt)
    public = dict(version=1, commit_id=digest, window_slug=window_slug,
                  commit_ts_ms=commit_ts_ms, sha256_hex=digest)
    return public, dict(side=side, max_price=f"{Decimal(str(max_price)):.4f}", salt_hex=salt)


def verify_reveal(commit_record, reveal_record, settlement_ts_ms=None):
    try:
        c, r = commit_record, reveal_record
        if c["version"] != 1 or set(c) != {"version", "commit_id", "window_slug", "commit_ts_ms", "sha256_hex"}:
            raise ValueError("invalid commitment")
        stamp = c["commit_ts_ms"]
        if settlement_ts_ms is not None and (type(settlement_ts_ms) is not int or stamp >= settlement_ts_ms):
            raise ValueError("not before settlement")
        digest = _digest(c["window_slug"], r["side"], r["max_price"], stamp, r["salt_hex"])
        ok = hmac.compare_digest(digest, c["sha256_hex"]) and hmac.compare_digest(digest, c["commit_id"])
        return dict(valid=ok, reason="OK" if ok else "digest mismatch")
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return dict(valid=False, reason="invalid reveal")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["verify"])
    parser.add_argument("commit")
    parser.add_argument("reveal")
    args = parser.parse_args()
    with open(args.commit, encoding="utf-8") as f:
        commit = json.load(f)
    with open(args.reveal, encoding="utf-8") as f:
        reveal = json.load(f)
    result = verify_reveal(commit, reveal)
    print(json.dumps(result))
    raise SystemExit(0 if result["valid"] else 1)
