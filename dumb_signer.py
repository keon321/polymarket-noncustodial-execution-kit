"""Fail-closed, in-memory intent validation. No network or wallet access."""
import hashlib
import hmac
import json
import math
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Protocol

SLUG = re.compile(r"btc-updown-5m-[0-9]+", re.ASCII)
FIELDS = {"v", "intent_id", "seq", "window_slug", "token_id", "side",
          "limit_price", "size_usd", "ttl_ms", "sent_ts_ms", "hmac_sig"}


class ExecutionBackend(Protocol):
    def execute(self, intent: dict) -> dict: ...


class MockDryRunBackend:
    def execute(self, intent):
        return {"dry_run": True, "intent_id": intent["intent_id"], "accepted": True}


class PyClobV2Adapter:
    """Dry-run OrderArgs-shaped adapter; never signs or submits an order."""
    def __init__(self, dry_run=True):
        if not dry_run:
            raise ValueError("live execution is not available")

    def execute(self, intent):
        return {"dry_run": True, "order_args": {
            "token_id": intent["token_id"], "price": intent["limit_price"],
            "size": float(Decimal(str(intent["size_usd"])) / Decimal(str(intent["limit_price"]))),
            "side": "BUY"}}


@dataclass(frozen=True)
class Config:
    hard_max_price: Decimal = Decimal("0.85")
    max_order_usd: Decimal = Decimal("100")
    max_window_usd: Decimal = Decimal("500")
    daily_loss_limit_usd: Decimal = Decimal("-150")


def intent_mac(intent, secret):
    payload = {k: v for k, v in intent.items() if k != "hmac_sig"}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hmac.new(secret, raw, hashlib.sha256).hexdigest()


def amount(v):
    if isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v):
        raise ValueError("invalid numeric field")
    return Decimal(str(v))


@dataclass
class Signer:
    secret: bytes = field(repr=False)
    config: Config = field(default_factory=Config)
    backend: ExecutionBackend = field(default_factory=MockDryRunBackend)
    last_seq: int = -1
    seen: set = field(default_factory=set)
    windows: dict = field(default_factory=dict)
    daily_pnl: dict = field(default_factory=dict)
    halted: bool = False
    lock: object = field(default_factory=threading.Lock, repr=False)

    def record_pnl(self, day, pnl):
        with self.lock:
            value = Decimal(str(pnl))
            if not value.is_finite():
                raise ValueError("invalid pnl")
            self.daily_pnl[day] = self.daily_pnl.get(day, Decimal(0)) + value
            if self.daily_pnl[day] <= self.config.daily_loss_limit_usd:
                self.halted = True

    def reset_halt(self):
        """Explicit operator action; requires a new instance or external review."""
        with self.lock:
            day = datetime.now(timezone.utc).date().isoformat()
            if self.daily_pnl.get(day, Decimal(0)) <= self.config.daily_loss_limit_usd:
                raise ValueError("daily limit still breached")
            self.halted = False

    def execute(self, intent, now_ms):
        with self.lock:
            if not isinstance(intent, dict) or set(intent) != FIELDS:
                raise ValueError("invalid fields")
            if not self.secret or not hmac.compare_digest(intent_mac(intent, self.secret), str(intent["hmac_sig"])):
                raise ValueError("authentication")
            seq, ident = intent["seq"], intent["intent_id"]
            if type(seq) is not int or seq <= self.last_seq or not isinstance(ident, str) or not ident or ident in self.seen:
                raise ValueError("replay")
            if type(intent["v"]) is not int or intent["v"] != 1 or not isinstance(intent["window_slug"], str) or not SLUG.fullmatch(intent["window_slug"]) or intent["side"] != "BUY":
                raise ValueError("market or side")
            if not isinstance(intent["token_id"], str) or not intent["token_id"]:
                raise ValueError("invalid token")
            price, size = amount(intent["limit_price"]), amount(intent["size_usd"])
            if not Decimal("0.01") <= price <= self.config.hard_max_price or not 0 < size <= self.config.max_order_usd:
                raise ValueError("price or order limit")
            ttl, sent = intent["ttl_ms"], intent["sent_ts_ms"]
            if type(ttl) is not int or type(sent) is not int or type(now_ms) is not int or not 0 < ttl <= 5000 or not 0 <= now_ms - sent <= ttl:
                raise ValueError("expired or future")
            slug = intent["window_slug"]
            total = self.windows.get(slug, Decimal(0)) + size
            if self.halted or total > self.config.max_window_usd:
                raise ValueError("halted or window limit")
            self.last_seq = seq
            self.seen.add(ident)
            self.windows[slug] = total
            try:
                return self.backend.execute(dict(intent))
            except Exception:
                self.halted = True
                raise


class RoundRobinAllocator:
    """Allocate each window once, with a fixed aggregate cap."""
    def __init__(self, partners, cap=Decimal("500")):
        self.partners = tuple(partners)
        if not self.partners or len(set(self.partners)) != len(self.partners) or cap <= 0:
            raise ValueError("invalid allocation config")
        self.cap, self.cursor, self.used = cap, 0, set()
        self.lock = threading.Lock()

    def allocate(self, window, requested):
        with self.lock:
            if window in self.used:
                raise ValueError("window already allocated")
            left = self.cap
            result = {}
            order = self.partners[self.cursor:] + self.partners[:self.cursor]
            for partner in order:
                value = Decimal(str(requested.get(partner, 0)))
                if not value.is_finite() or value < 0:
                    raise ValueError("invalid allocation")
                result[partner] = min(value, left)
                left -= result[partner]
            self.used.add(window)
            self.cursor = (self.cursor + 1) % len(self.partners)
            return result
