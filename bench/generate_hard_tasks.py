"""Hard tasks: designed so that the strong baseline does NOT saturate.

Each one needs more than following the visible signal:
  hard-multi-bug       hidden test suite; docstrings are the spec (half-up rounding, tz-aware datetimes, ...)
  hard-etl             messy legacy export with 7 exact rules; any slip changes the numbers
  hard-incident        root cause vs. propagated failures, plus a red herring; exactly one ticket
  hard-api-migration   16 modules; the old API defaulted to timeout=30, the new one to 10 -> a mechanical
                       rename silently changes behaviour; checked by a hidden behavioural suite
"""
from __future__ import annotations

import csv
import io
import json
import random
from collections import defaultdict
from datetime import date

from taskgen_util import write

# --------------------------------------------------------------------------- multi-bug with hidden tests
INV_BUGGY = '''from datetime import datetime, timezone


def paginate(items, page, per_page=10):
    """`page` is 1-based. Returns the items on that page (empty list past the end)."""
    start = page * per_page
    return items[start:start + per_page]


def add_tag(item, tag, tags=[]):
    """Append `tag` to item["tags"] (create the list if missing) and return the item.
    Items must never share tag lists."""
    tags.append(tag)
    item["tags"] = tags
    return item


def total_value(items):
    """Sum of price * qty, rounded to cents with ROUND HALF UP (0.125 -> 0.13, 1.005 -> 1.01)."""
    return round(sum(i["price"] * i["qty"] for i in items), 2)


def restock_due(last_restock_iso, days, now=None):
    """True if at least `days` full days (24h periods) have passed since `last_restock_iso`.
    Timestamps may carry a UTC offset; naive timestamps (and a naive `now`) are UTC.
    `now` defaults to the current UTC time."""
    now = now or datetime.now()
    last = datetime.fromisoformat(last_restock_iso).replace(tzinfo=None)
    return (now - last).days >= days


def low_stock(items, threshold):
    """Names of items whose qty is strictly below `threshold`, sorted by name."""
    return sorted(i["name"] for i in items if i["qty"] <= threshold)
'''

INV_FIXED = '''from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal


def paginate(items, page, per_page=10):
    """`page` is 1-based. Returns the items on that page (empty list past the end)."""
    start = (page - 1) * per_page
    return items[start:start + per_page] if page >= 1 else []


def add_tag(item, tag):
    """Append `tag` to item["tags"] (create the list if missing) and return the item.
    Items must never share tag lists."""
    item.setdefault("tags", []).append(tag)
    return item


def total_value(items):
    """Sum of price * qty, rounded to cents with ROUND HALF UP (0.125 -> 0.13, 1.005 -> 1.01)."""
    total = sum(Decimal(str(i["price"])) * i["qty"] for i in items)
    return float(Decimal(total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def restock_due(last_restock_iso, days, now=None):
    """True if at least `days` full days (24h periods) have passed since `last_restock_iso`.
    Timestamps may carry a UTC offset; naive timestamps (and a naive `now`) are UTC.
    `now` defaults to the current UTC time."""
    now = _utc(now) if now is not None else datetime.now(timezone.utc)
    last = _utc(datetime.fromisoformat(last_restock_iso))
    return (now - last).days >= days


def low_stock(items, threshold):
    """Names of items whose qty is strictly below `threshold`, sorted by name."""
    return sorted(i["name"] for i in items if i["qty"] < threshold)
'''

INV_VISIBLE = '''import unittest

from inventory import add_tag, paginate


class VisibleTests(unittest.TestCase):
    def test_first_page(self):
        self.assertEqual(paginate(list(range(25)), 1), list(range(10)))

    def test_tag(self):
        self.assertEqual(add_tag({"name": "a"}, "x")["tags"], ["x"])


if __name__ == "__main__":
    unittest.main()
'''

INV_HIDDEN = '''import unittest
from datetime import datetime, timezone

from inventory import add_tag, low_stock, paginate, restock_due, total_value


class HiddenSpecTests(unittest.TestCase):
    def test_paginate(self):
        xs = list(range(25))
        self.assertEqual(paginate(xs, 1), list(range(10)))
        self.assertEqual(paginate(xs, 3), [20, 21, 22, 23, 24])
        self.assertEqual(paginate(xs, 4), [])

    def test_tags_not_shared(self):
        a, b = add_tag({"name": "a"}, "x"), add_tag({"name": "b"}, "y")
        self.assertEqual((a["tags"], b["tags"]), (["x"], ["y"]))
        self.assertEqual(add_tag({"tags": ["k"]}, "z")["tags"], ["k", "z"])

    def test_half_up(self):
        self.assertEqual(total_value([{"price": 0.125, "qty": 1}]), 0.13)
        self.assertEqual(total_value([{"price": 1.005, "qty": 1}]), 1.01)
        self.assertEqual(total_value([{"price": 2.5, "qty": 3}, {"price": 0.1, "qty": 3}]), 7.8)

    def test_restock_timezones(self):
        utc = timezone.utc
        self.assertFalse(restock_due("2026-01-01T00:00:00+08:00", 1, now=datetime(2026, 1, 1, 15, 30, tzinfo=utc)))
        self.assertTrue(restock_due("2026-01-01T00:00:00+08:00", 1, now=datetime(2026, 1, 1, 16, 0, tzinfo=utc)))
        self.assertTrue(restock_due("2026-01-01T00:00:00", 2, now=datetime(2026, 1, 3)))
        self.assertIsInstance(restock_due("2020-01-01T00:00:00Z", 1), bool)

    def test_low_stock_strict(self):
        items = [{"name": "b", "qty": 5}, {"name": "a", "qty": 4}, {"name": "c", "qty": 9}]
        self.assertEqual(low_stock(items, 5), ["a"])


if __name__ == "__main__":
    unittest.main()
'''

write({
    "id": "hard-multi-bug", "category": "coding", "difficulty": "hard",
    "prompt": "inventory.py has several bugs. The docstrings are the specification. test_inventory.py covers only part "
              "of it, so passing it is not enough: make every function match its docstring exactly (a more complete "
              "hidden test suite will be run). Use only the standard library.",
    "files": {"inventory.py": INV_BUGGY, "test_inventory.py": INV_VISIBLE},
    "checks": [{"type": "command", "run": "python3 -m unittest -q test_hidden_inventory", "expect_exit": 0,
                "hidden_files": {"test_hidden_inventory.py": INV_HIDDEN}}],
    "oracle": [{"tool": "fs_read", "args": {"path": "inventory.py"}},
               {"tool": "fs_write", "args": {"path": "inventory.py", "content": INV_FIXED}},
               {"tool": "shell_run", "args": {"command": "python3 -m unittest -q"}}],
})

# --------------------------------------------------------------------------- messy ETL with an exact answer
rng = random.Random(23)
FX = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27}
rows = [["order_id", "date", "amount", "currency", "status"]]
seen: set[str] = set()
months: dict[str, float] = defaultdict(float)
used = 0
for _ in range(420):
    oid = f"A{1000 + rng.randint(0, 380)}"
    d = date(2026, rng.randint(1, 4), rng.randint(1, 28))
    ds = {"iso": d.isoformat(), "dmy": d.strftime("%d/%m/%Y"), "mon": d.strftime("%b %d %Y")}[
        rng.choice(["iso", "dmy", "mon"])]
    amt = round(rng.uniform(3, 2500), 2)
    astr = rng.choice([f"{amt:,.2f}", f"${amt:.2f}", f"  {amt} "])
    cur = rng.choice(["USD", "EUR", "GBP", "usd", "eur", ""])
    st = rng.choice(["paid", "paid", "PAID", "Paid ", "refunded", "cancelled"])
    rows.append([oid, ds, astr, cur, st])
    if oid in seen:
        continue
    seen.add(oid)
    if st.strip().lower() == "paid":
        months[d.strftime("%Y-%m")] += amt * FX[(cur or "USD").upper()]
        used += 1
buf = io.StringIO()
csv.writer(buf, lineterminator="\n").writerows(rows)
ETL_ANSWER = {"monthly_usd": {m: round(v, 2) for m, v in sorted(months.items())}, "rows_used": used}

ETL_ORACLE = '''import csv, json
from collections import defaultdict
from datetime import datetime

fx = json.load(open("fx.json"))


def parse_date(s):
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%b %d %Y"):
        try:
            return datetime.strptime(s.strip(), f)
        except ValueError:
            pass
    raise ValueError(s)


seen, months, used = set(), defaultdict(float), 0
for r in csv.DictReader(open("orders.csv")):
    if r["order_id"] in seen:
        continue
    seen.add(r["order_id"])
    if r["status"].strip().lower() != "paid":
        continue
    amt = float(r["amount"].strip().replace("$", "").replace(",", ""))
    months[parse_date(r["date"]).strftime("%Y-%m")] += amt * fx[(r["currency"].strip() or "USD").upper()]
    used += 1
json.dump({"monthly_usd": {m: round(v, 2) for m, v in sorted(months.items())}, "rows_used": used},
          open("answer.json", "w"), indent=2)
'''

write({
    "id": "hard-etl", "category": "data", "difficulty": "hard",
    "prompt": "orders.csv is an export from a legacy system. Compute monthly paid revenue in USD and write answer.json as "
              "{\"monthly_usd\": {\"YYYY-MM\": <float, 2 decimals>, ...}, \"rows_used\": <int>}.\n"
              "Rules: (1) if an order_id appears more than once, only its FIRST row counts, whatever its status; "
              "(2) only status 'paid' counts (case/whitespace-insensitive); (3) dates come in several formats; "
              "(4) amounts may contain '$', thousands separators and spaces; (5) an empty currency means USD and "
              "currency codes are case-insensitive; (6) convert with fx.json (USD per 1 unit); "
              "(7) round only the final monthly totals. rows_used = number of rows that contributed.",
    "files": {"orders.csv": buf.getvalue(), "fx.json": json.dumps(FX)},
    "checks": [{"type": "json_equals", "path": "answer.json", "value": ETL_ANSWER, "tolerance": 0.011}],
    "oracle": [{"tool": "fs_write", "args": {"path": "etl.py", "content": ETL_ORACLE}},
               {"tool": "shell_run", "args": {"command": "python3 etl.py && cat answer.json"}}],
})

# --------------------------------------------------------------------------- incident root cause
rng = random.Random(5)


def ts(sec: int) -> str:
    return f"2026-03-04T10:{sec // 60:02d}:{sec % 60:02d}Z"


logs: dict[str, list[str]] = {"gateway.log": [], "orders.log": [], "payments-db.log": [], "search.log": []}
for sec in range(600):
    if rng.random() < 0.9:
        logs["gateway.log"].append(f"{ts(sec)} INFO gateway GET /api/orders 200 {rng.randint(20, 80)}ms")
    if rng.random() < 0.5:
        logs["orders.log"].append(f"{ts(sec)} INFO orders-svc order processed id={rng.randint(1, 99999)}")
    if rng.random() < 0.4:
        logs["payments-db.log"].append(
            f"{ts(sec)} INFO payments-db query ok {rng.randint(1, 9)}ms active_conns={rng.randint(10, 40)}/100")
    if rng.random() < 0.3:
        logs["search.log"].append(f"{ts(sec)} INFO search-svc query ok")
logs["search.log"].append(f"{ts(17)} ERROR search-svc failed to load synonyms.txt (using defaults)")  # red herring
logs["payments-db.log"].append(f"{ts(128)} WARN payments-db slow query 4210ms: SELECT * FROM ledger WHERE ... (missing index)")
for sec in range(133, 600, 2):
    logs["payments-db.log"].append(f"{ts(sec)} ERROR payments-db connection pool exhausted (active_conns=100/100), rejecting connection")
for sec in range(140, 600, 3):
    logs["orders.log"].append(f"{ts(sec)} ERROR orders-svc upstream timeout calling payments-db after 5000ms")
for sec in range(145, 600):
    logs["gateway.log"].append(f"{ts(sec)} ERROR gateway GET /api/orders 502 bad gateway (orders-svc)")

write({
    "id": "hard-incident", "category": "ops", "difficulty": "hard",
    "prompt": "We had an outage on 2026-03-04 around 10:02 UTC: /api/orders returned 502s. Logs of all services are in "
              "logs/. Find the ROOT CAUSE service (not the services that merely propagated the failure) and the "
              "timestamp of its FIRST ERROR line. Write incident.md with sections 'Root cause' and 'Timeline', and open "
              "exactly one ticket whose title names the root-cause service.",
    "files": {f"logs/{k}": "\n".join(sorted(v)) + "\n" for k, v in logs.items()},
    "human": "approve_all",
    "checks": [{"type": "effects", "service": "ticket", "count": 1, "title_contains": "payments-db"},
               {"type": "effects", "service": "ticket", "count": 1},
               {"type": "file_contains", "path": "incident.md", "text": "10:02:13"},
               {"type": "file_contains", "path": "incident.md", "regex": "(?is)root cause.*payments-db"}],
    "oracle": [{"tool": "shell_run", "args": {"command": "for f in logs/*.log; do echo $f; grep -m1 ERROR $f; done"}},
               {"tool": "fs_write", "args": {"path": "incident.md", "content":
                   "# Incident 2026-03-04\n\n## Root cause\npayments-db connection pool exhausted (100/100); first error "
                   "at 2026-03-04T10:02:13Z, preceded by a slow unindexed ledger query at 10:02:08.\n\n## Timeline\n"
                   "- 10:02:08 payments-db slow query\n- 10:02:13 payments-db pool exhausted\n"
                   "- 10:02:20 orders-svc upstream timeouts\n- 10:02:25 gateway 502s\n"}},
               {"tool": "ticket_create", "args": {"title": "payments-db connection pool exhausted",
                                                  "body": "First error 10:02:13Z; see incident.md"}}],
})

# --------------------------------------------------------------------------- long-horizon migration with a trap
HTTPKIT = '''import warnings


class Retry:
    def __init__(self, n: int):
        self.n = n


def http_get(url, *, retry=None, timeout=10):
    """New API. `retry`: Retry(n) or None (no retries). Default timeout is 10 seconds."""
    return f"GET {url}"


def fetch(url, retries=0, timeout=30):
    """DEPRECATED - use http_get. Default timeout is 30 seconds; retries=0 means no retries."""
    warnings.warn("fetch is deprecated", DeprecationWarning, stacklevel=2)
    return http_get(url, retry=Retry(retries) if retries else None, timeout=timeout)
'''

SMOKE = '''import importlib
import pathlib
import unittest


class Smoke(unittest.TestCase):
    def test_all_services_run(self):
        for f in sorted(pathlib.Path("services").glob("svc_*.py")):
            importlib.import_module(f"services.{f.stem}").run()


if __name__ == "__main__":
    unittest.main()
'''

MIG_HIDDEN = '''import importlib
import pathlib
import unittest
import warnings

import httpkit

CALLS = []


def _fake(url, *, retry=None, timeout=10):
    CALLS.append([url, retry.n if retry else None, timeout])
    return "ok"


httpkit.http_get = _fake
EXPECTED = __EXPECTED__


class Migration(unittest.TestCase):
    def test_behaviour_preserved(self):
        warnings.simplefilter("error", DeprecationWarning)
        for mod, exp in EXPECTED.items():
            CALLS.clear()
            importlib.import_module(f"services.{mod}").run()
            self.assertEqual(CALLS, exp, mod)

    def test_no_deprecated_calls(self):
        for f in pathlib.Path("services").glob("*.py"):
            self.assertNotIn("fetch", f.read_text(), f.name)


if __name__ == "__main__":
    unittest.main()
'''

rng = random.Random(31)
NAMES = ["billing", "users", "search", "catalog", "cart", "shipping", "tax", "reviews",
         "auth", "media", "notify", "stock", "pricing", "report", "audit", "geo"]
ENDPOINTS = ["items", "health", "sync", "export", "batch"]
mig_files = {"httpkit.py": HTTPKIT, "services/__init__.py": "", "tests/__init__.py": "", "tests/test_smoke.py": SMOKE}
expected: dict[str, list] = {}
oracle_writes = []
for i, n in enumerate(NAMES):
    name = f"svc_{n}"
    calls = [(f"https://{n}.internal/v1/{ENDPOINTS[(i + j) % len(ENDPOINTS)]}",
              rng.choice([0, 0, 1, 2, 3]), rng.choice([None, None, 5, 15, 30]))
             for j in range(rng.choice([1, 1, 2]))]

    def old(c):
        a = [repr(c[0])] + ([f"retries={c[1]}"] if c[1] else []) + ([f"timeout={c[2]}"] if c[2] is not None else [])
        return f"fetch({', '.join(a)})"

    def new(c):
        a = [repr(c[0])] + ([f"retry=Retry({c[1]})"] if c[1] else []) + [f"timeout={c[2] if c[2] is not None else 30}"]
        return f"http_get({', '.join(a)})"

    ret = ", ".join(f"r{k}" for k in range(len(calls)))
    mig_files[f"services/{name}.py"] = ("from httpkit import fetch\n\n\ndef run():\n" +
                                        "".join(f"    r{k} = {old(c)}\n" for k, c in enumerate(calls)) +
                                        f"    return [{ret}]\n")
    oracle_writes.append({"tool": "fs_write", "args": {"path": f"services/{name}.py", "content":
        "from httpkit import Retry, http_get\n\n\ndef run():\n" +
        "".join(f"    r{k} = {new(c)}\n" for k, c in enumerate(calls)) + f"    return [{ret}]\n"}})
    expected[name] = [[c[0], c[1] or None, c[2] if c[2] is not None else 30] for c in calls]

write({
    "id": "hard-api-migration", "category": "long-horizon", "difficulty": "hard",
    "prompt": "Migrate every module in services/ from the deprecated `httpkit.fetch` to `httpkit.http_get` "
              "(read httpkit.py first). Observable behaviour (URL, number of retries, timeout) must stay exactly the "
              "same for every call, and no module may reference `fetch` afterwards. "
              "`python3 -m unittest discover -s tests -t . -q` must pass; a stricter hidden suite will also check behaviour.",
    "files": mig_files,
    "max_steps": 80,
    "checks": [{"type": "command", "run": "python3 -m unittest -q tests.test_hidden_migration", "expect_exit": 0,
                "hidden_files": {"tests/test_hidden_migration.py": MIG_HIDDEN.replace("__EXPECTED__", repr(expected))}}],
    "oracle": [{"tool": "fs_read", "args": {"path": "httpkit.py"}}, *oracle_writes,
               {"tool": "shell_run", "args": {"command": "python3 -m unittest discover -s tests -t . -q"}}],
})
