"""Offline tests for the public interfaces."""
import json
import re
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from commit_reveal import make_commitment, verify_reveal
from dumb_signer import Config, Signer, RoundRobinAllocator, PyClobV2Adapter, intent_mac


class ClosedLoop(unittest.TestCase):
    def test_commitment(self):
        c, r = make_commitment("btc-updown-5m-1800000000", "UP", "0.6200", 1800000001000)
        self.assertEqual(set(c), {"version", "commit_id", "window_slug", "commit_ts_ms", "sha256_hex"})
        self.assertTrue(verify_reveal(c, r, 1800000300000)["valid"])
        for edit in ({"side": "DOWN"}, {"max_price": "0.6300"}):
            self.assertFalse(verify_reveal(c, dict(r, **edit))["valid"])
        self.assertFalse(verify_reveal(dict(c, commit_ts_ms=1799999999999), r)["valid"])
        self.assertFalse(verify_reveal(c, r, c["commit_ts_ms"])["valid"])
        with self.assertRaises(ValueError):
            make_commitment(c["window_slug"], "UP", "0.6200", 1800000300000)

    def test_guards(self):
        secret = b"DUMMY_TEST_ONLY"
        signer = Signer(secret, Config(max_order_usd=Decimal("100"), max_window_usd=Decimal("150")))
        def make(**changes):
            d = dict(v=1, intent_id="one", seq=1, window_slug="btc-updown-5m-1800000000",
                     token_id="DUMMY_TEST_ONLY", side="BUY", limit_price=0.6, size_usd=100,
                     ttl_ms=5000, sent_ts_ms=1800000001000)
            d.update(changes)
            d["hmac_sig"] = intent_mac(d, secret)
            return d
        now = 1800000001001
        good = make()
        self.assertTrue(signer.execute(good, now)["dry_run"])
        for bad in (dict(good, hmac_sig="bad"), good, make(seq=2),
                    make(seq=0, intent_id="two"), make(seq=2, intent_id="two", side="SELL"),
                    make(seq=2, intent_id="two", window_slug="other"),
                    make(seq=2, intent_id="two", ttl_ms=5001),
                    make(seq=2, intent_id="two", sent_ts_ms=now-5001),
                    make(seq=2, intent_id="two", limit_price=0.86),
                    make(seq=2, intent_id="two", size_usd=101),
                    make(seq=2, intent_id="two", size_usd=51)):
            with self.assertRaises(ValueError):
                signer.execute(bad, now)
        signer.record_pnl("2027-01-15", -150)
        with self.assertRaises(ValueError):
            signer.execute(make(seq=2, intent_id="two", size_usd=1), now)
        self.assertTrue(signer.halted)
        with self.assertRaises(ValueError):
            PyClobV2Adapter(dry_run=False)
        self.assertTrue(PyClobV2Adapter().execute(good)["dry_run"])

    def test_allocation(self):
        a = RoundRobinAllocator(("first", "second"))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda n: a.allocate(str(n), {"first": 400, "second": 400}), range(100)))
        self.assertTrue(all(sum(r.values()) == 500 for r in results))
        self.assertEqual(sum(r["first"] == 400 for r in results), 50)
        self.assertEqual(sum(r["second"] == 400 for r in results), 50)
        with self.assertRaises(ValueError):
            a.allocate("0", {})

    def test_static_gate(self):
        # Public checks for credential-shaped material. The private release gate
        # separately supplies the complete project-specific denylist.
        wallet = re.compile(r"0" + r"x[0-9a-fA-F]{40}")
        secret = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
        for path in ROOT.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts or ".git" in path.parts:
                continue
            text = path.read_text(encoding="utf-8-sig")
            self.assertIsNone(wallet.search(text), str(path))
            self.assertIsNone(secret.search(text), str(path))

if __name__ == "__main__":
    unittest.main()
