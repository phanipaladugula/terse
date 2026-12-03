#!/usr/bin/env python3
"""Generate the deterministic benchmark project ("shopkit") into a target dir.

shopkit is a small Python commerce backend with:
  * 4 planted bugs (fixed in task `bugfix`) and noisy test logging,
  * 5 functions that write to the cache with a TTL config key (asked in task `explore`),
    plus decoys that look similar but don't write to the cache,
  * an orders module that gets CSV then JSON export (task `twophase`).
"""
import os, sys, textwrap

FILES = {}

FILES["shopkit/__init__.py"] = ""

FILES["shopkit/config.py"] = '''
"""Runtime configuration. TTLs are in seconds."""
_DEFAULTS = {
    "PRICE_TTL": 300,
    "STOCK_TTL": 30,
    "SHIP_QUOTE_TTL": 900,
    "REPORT_TTL": 3600,
    "TAX_RATE_TTL": 86400,
    "SESSION_TTL": 1800,      # used by auth, not by the cache
    "LEGACY_HINT_TTL": 60,    # dead setting, kept for compatibility
}
_overrides = {}


def get(key):
    if key in _overrides:
        return _overrides[key]
    return _DEFAULTS[key]


def override(key, value):
    _overrides[key] = value
'''

FILES["shopkit/cache.py"] = '''
"""Tiny in-process TTL cache."""
import time
import logging

log = logging.getLogger("shopkit.cache")
_store = {}


def get(key):
    item = _store.get(key)
    if item is None:
        log.debug("cache miss %s", key)
        return None
    value, expires = item
    if expires < time.time():
        log.debug("cache expired %s", key)
        del _store[key]
        return None
    log.debug("cache hit %s", key)
    return value


def set(key, value, ttl):
    log.debug("cache set %s ttl=%s", key, ttl)
    _store[key] = (value, time.time() + ttl)


def clear():
    _store.clear()
'''

FILES["shopkit/money.py"] = '''
"""Money helpers. All amounts are Decimal."""
from decimal import Decimal, ROUND_HALF_UP


def to_money(value):
    return Decimal(str(value))


def round_money(amount):
    """Round to cents, half-up (0.125 -> 0.13)."""
    # BUG: truncates instead of rounding half-up
    return Decimal(int(amount * 100)) / Decimal(100)


def fmt(amount):
    return f"{round_money(amount):.2f}"
'''

FILES["shopkit/pricing.py"] = '''
"""Product prices and discounts."""
import logging
from . import cache, config
from .money import to_money, round_money

log = logging.getLogger("shopkit.pricing")

CATALOG = {
    "SKU-1": "19.99",
    "SKU-2": "5.00",
    "SKU-3": "120.00",
    "SKU-4": "0.99",
}


def base_price(sku):
    return to_money(CATALOG[sku])


def get_price_cached(sku):
    key = f"price:{sku}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    price = base_price(sku)
    cache.set(key, price, ttl=config.get("PRICE_TTL"))
    return price


def apply_discount(price, percent):
    """Return price reduced by `percent` (e.g. 10 -> 10% off)."""
    log.debug("discount %s%% on %s", percent, price)
    # BUG: multiplies by the percentage instead of reducing by it
    return round_money(price * to_money(percent) / 100)
'''

FILES["shopkit/tax.py"] = '''
"""Sales tax by region."""
from . import cache, config
from .money import round_money, to_money

RATES = {"CA": "0.0725", "NY": "0.04", "TX": "0.0625", "OR": "0"}


def rate_for(region):
    key = f"tax:{region}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    rate = to_money(RATES[region])
    cache.set(key, rate, ttl=config.get("TAX_RATE_TTL"))
    return rate


def tax_on(amount, region):
    return round_money(amount * rate_for(region))
'''

FILES["shopkit/inventory.py"] = '''
"""Stock levels and reservations."""
import logging
from . import cache, config

log = logging.getLogger("shopkit.inventory")

_stock = {"SKU-1": 10, "SKU-2": 0, "SKU-3": 3, "SKU-4": 250}
_reserved = {}


class OutOfStock(Exception):
    pass


def stock_level(sku):
    key = f"stock:{sku}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    level = _stock.get(sku, 0) - _reserved.get(sku, 0)
    cache.set(key, level, ttl=config.get("STOCK_TTL"))
    return level


def reserve(sku, qty):
    available = _stock.get(sku, 0) - _reserved.get(sku, 0)
    log.debug("reserve %s x%s (available %s)", sku, qty, available)
    # BUG: rejects reserving exactly the remaining quantity
    if qty >= available:
        raise OutOfStock(f"{sku}: wanted {qty}, have {available}")
    _reserved[sku] = _reserved.get(sku, 0) + qty
    return available - qty


def reset():
    _reserved.clear()
'''

FILES["shopkit/shipping.py"] = '''
"""Shipping quotes by zone."""
from . import cache, config
from .money import to_money

ZONES = {"US-WEST": "4.99", "US-EAST": "6.49", "INTL": "24.00"}


def zone_for(region_code):
    west = {"ca", "or", "wa", "nv"}
    return "US-WEST" if region_code.lower() in west else ("US-EAST" if len(region_code) == 2 else "INTL")


def quote(zone):
    key = f"ship:{zone}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    # BUG: zone keys are upper-case but callers may pass lower-case
    price = to_money(ZONES[zone])
    cache.set(key, price, ttl=config.get("SHIP_QUOTE_TTL"))
    return price
'''

FILES["shopkit/orders.py"] = '''
"""Orders."""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import List

from . import pricing, tax, shipping
from .money import round_money


@dataclass
class Line:
    sku: str
    qty: int


@dataclass
class Order:
    order_id: str
    region: str
    lines: List[Line] = field(default_factory=list)
    discount_percent: int = 0

    def subtotal(self):
        total = Decimal(0)
        for line in self.lines:
            total += pricing.get_price_cached(line.sku) * line.qty
        if self.discount_percent:
            total = pricing.apply_discount(total, self.discount_percent)
        return round_money(total)

    def shipping(self):
        return shipping.quote(shipping.zone_for(self.region).lower())

    def tax(self):
        return tax.tax_on(self.subtotal(), self.region)

    def total(self):
        return round_money(self.subtotal() + self.tax() + self.shipping())
'''

FILES["shopkit/reports.py"] = '''
"""Reporting."""
from . import cache, config
from .money import fmt


def daily_summary(orders, day):
    key = f"report:{day}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    summary = {
        "day": day,
        "orders": len(orders),
        "revenue": fmt(sum((o.total() for o in orders), 0)),
    }
    cache.set(key, summary, ttl=config.get("REPORT_TTL"))
    return summary


def set_cache_hint(name):
    """Decoy: records a hint name, does NOT write to the cache."""
    return {"hint": name, "ttl": config.get("LEGACY_HINT_TTL")}
'''

FILES["shopkit/auth.py"] = '''
"""Sessions (not cached; uses its own store)."""
import time
from . import config

_sessions = {}


def login(user):
    token = f"tok-{user}-{int(time.time())}"
    _sessions[token] = time.time() + config.get("SESSION_TTL")
    return token


def valid(token):
    return _sessions.get(token, 0) > time.time()
'''


def _legacy():
    out = ['"""Legacy report formatters kept for old dashboards. Large and mostly unused."""',
           "from . import config", "", ""]
    for i in range(1, 61):
        out.append(textwrap.dedent(f'''
        def legacy_format_{i:02d}(rows):
            """Old formatter #{i}. Kept for dashboard v{i % 7 + 1}."""
            out = []
            for r in rows:
                label = str(r.get("label", "")).strip().title()
                value = r.get("value", 0)
                if value is None:
                    value = 0
                # cache.set("legacy:{i}", out, ttl=config.get("LEGACY_HINT_TTL"))  # disabled in 2023
                out.append(f"{{label:<20}}{{value:>10}}")
            return "\\n".join(out)
        '''))
    return "\n".join(out)


FILES["shopkit/legacy_reports.py"] = _legacy()

FILES["tests/__init__.py"] = ""

FILES["tests/test_shopkit.py"] = '''
import logging
import sys
import unittest
from decimal import Decimal

# Noisy debug logging on purpose (like real projects).
logging.basicConfig(stream=sys.stderr, level=logging.DEBUG, format="%(asctime)s %(name)s %(levelname)s %(message)s")
NOISE = logging.getLogger("shopkit.noise")

from shopkit import cache, inventory, money, pricing, shipping, tax, reports
from shopkit.orders import Line, Order


def chatter(n=80):
    for i in range(n):
        NOISE.debug("warming fixture step %d/%d payload=%s", i, n, "x" * 40)


class MoneyTests(unittest.TestCase):
    def setUp(self):
        chatter()

    def test_round_half_up(self):
        self.assertEqual(money.round_money(Decimal("0.125")), Decimal("0.13"))
        self.assertEqual(money.round_money(Decimal("2.675")), Decimal("2.68"))

    def test_fmt(self):
        self.assertEqual(money.fmt(Decimal("3")), "3.00")


class PricingTests(unittest.TestCase):
    def setUp(self):
        cache.clear(); chatter()

    def test_discount(self):
        self.assertEqual(pricing.apply_discount(Decimal("200.00"), 10), Decimal("180.00"))

    def test_cached_price(self):
        self.assertEqual(pricing.get_price_cached("SKU-1"), Decimal("19.99"))


class InventoryTests(unittest.TestCase):
    def setUp(self):
        cache.clear(); inventory.reset(); chatter()

    def test_reserve_exact_remaining(self):
        self.assertEqual(inventory.reserve("SKU-3", 3), 0)

    def test_reserve_too_many(self):
        with self.assertRaises(inventory.OutOfStock):
            inventory.reserve("SKU-3", 4)


class ShippingTests(unittest.TestCase):
    def setUp(self):
        cache.clear(); chatter()

    def test_quote_lowercase_zone(self):
        self.assertEqual(shipping.quote("us-west"), Decimal("4.99"))


class OrderTests(unittest.TestCase):
    def setUp(self):
        cache.clear(); inventory.reset(); chatter()

    def test_total(self):
        o = Order("A1", "CA", [Line("SKU-1", 2), Line("SKU-4", 1)], discount_percent=10)
        # subtotal 40.97 -> 10% off = 36.873 -> 36.87 ; tax 7.25% = 2.673 -> 2.67 ; ship 4.99
        self.assertEqual(o.subtotal(), Decimal("36.87"))
        self.assertEqual(o.total(), Decimal("44.53"))

    def test_report(self):
        o = Order("A2", "OR", [Line("SKU-2", 3)])
        self.assertEqual(reports.daily_summary([o], "2026-01-01")["revenue"], "19.99")


if __name__ == "__main__":
    unittest.main()
'''

FILES["README.md"] = '''
# shopkit

Small commerce backend. Run tests with:

    python3 -m unittest -v
'''


def incidents_log():
    """~140k-token incident log (deterministic). 7 incidents have root cause in shopkit.pricing."""
    import random
    rnd = random.Random(7)
    mods = ["shopkit.tax", "shopkit.inventory", "shopkit.shipping", "shopkit.reports", "shopkit.auth", "shopkit.cache"]
    pricing_ids = {417, 1203, 1999, 2650, 3311, 3402, 3555}
    out = []
    for i in range(1, 3601):
        cause = "shopkit.pricing" if i in pricing_ids else rnd.choice(mods)
        dur = rnd.randint(1, 240)
        host = f"web-{rnd.randint(1, 40):02d}"
        out.append(f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}T{i % 24:02d}:{i % 60:02d}:00Z INC-{i:04d} sev={rnd.choice('1234')} "
                   f"host={host} duration={dur}m root_cause={cause} note=\"{rnd.choice(['retry storm', 'stale read', 'timeout', 'bad deploy', 'config drift', 'rounding'])} "
                   f"observed by on-call, mitigated by {rnd.choice(['rollback', 'restart', 'flag off', 'hotfix'])}\"")
    return "\n".join(out) + "\n"


def main(dst, big=False):
    for rel, body in FILES.items():
        p = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(body.lstrip("\n"))
    if big:
        os.makedirs(os.path.join(dst, "docs"), exist_ok=True)
        open(os.path.join(dst, "docs", "incidents.log"), "w").write(incidents_log())


if __name__ == "__main__":
    main(sys.argv[1])
