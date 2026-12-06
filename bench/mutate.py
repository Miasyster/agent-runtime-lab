"""Generate repository-level bug-fix tasks by mutating real libraries (SWE-smith style, offline).

  python bench/mutate.py vendor --sdists DIR     copy library sources + upstream test suites into bench/vendor/
  python bench/mutate.py scan   --lib click      run the upstream suite against sampled mutants (docker, no network)
  python bench/mutate.py emit   --lib click -n 14   keep subtle mutants (1..8 failing tests), write bench/tasks/mut-*.yaml

A mutant becomes a task only if the unmodified library passes the suite and the mutant fails 1..MAX_FAIL tests.
The agent sees the library with the bug and an issue built from ONE failing test (its source and failure message);
the grader runs the whole upstream suite, so overfitting to that test or breaking neighbours fails the task.
Mutation operators: comparison/boolean/arithmetic flips, dropped `not`, swapped bool returns, dropped
case/whitespace normalisation, shifted integer subscripts.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENDOR, TASKS, SCANS = ROOT / "vendor", ROOT / "tasks", ROOT / "results" / "mutants"
IMAGE = "agentrt-bench-py:3.12"
MAX_FAIL = 8
# Repo tasks are offline: with web access, models were seen fetching the pristine upstream source/tests from GitHub.
OFFLINE_TOOLS = ["fs_*", "shell_run", "todo_write", "memory_*", "skill_*", "tool_search"]

LIBS = {
    "h11": {"version": "0.16.0", "src": {"h11-0.16.0/h11": "h11"}, "license": "h11-0.16.0/LICENSE.txt",
            "tests": ("h11-0.16.0/h11/tests", "h11/tests"), "license_name": "MIT"},
    "click": {"version": "8.5.1", "src": {"click-8.5.1/src/click": "click"}, "license": "click-8.5.1/LICENSE.txt",
              "tests": ("click-8.5.1/tests", "tests"), "license_name": "BSD-3-Clause",
              # needs installed package metadata (importlib.metadata.version("click")), which a vendored copy lacks
              "ignore": ["tests/test_deprecations.py"],
              # three GC/thread stress tests parametrized 10_000x each: minutes of CPU, nothing about behaviour
              "select": "not test_stress_"},
    "attrs": {"version": "26.1.0", "src": {"attrs-26.1.0/src/attr": "attr", "attrs-26.1.0/src/attrs": "attrs"},
              "license": "attrs-26.1.0/LICENSE", "tests": ("attrs-26.1.0/tests", "tests"), "license_name": "MIT"},
}


def lib_dir(lib: str) -> Path:
    return VENDOR / f"{lib}-{LIBS[lib]['version']}"


def tests_dir(lib: str) -> Path:
    return VENDOR / f"{lib}-{LIBS[lib]['version']}-tests"


# ----------------------------------------------------------------------------------------------- vendor
def cmd_vendor(a) -> None:
    sd = Path(a.sdists)
    for lib, cfg in LIBS.items():
        top = next(sd.glob(f"x-{lib}-{cfg['version']}"))
        out, tout = lib_dir(lib), tests_dir(lib)
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(tout, ignore_errors=True)
        for src, dst in cfg["src"].items():
            for p in sorted((top / src).rglob("*.py")):
                rel = p.relative_to(top / src)
                if rel.parts[0] == "tests":
                    continue
                (out / dst / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(p, out / dst / rel)
        shutil.copy(top / cfg["license"], out / f"LICENSE-{lib}.txt")
        shutil.copy(top / cfg["license"], tout / f"LICENSE-{lib}.txt")  # the tests are theirs too
        tsrc, tdst = cfg["tests"]
        for p in sorted((top / tsrc).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".yml", ".toml"):
                (tout / tdst / p.relative_to(top / tsrc)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(p, tout / tdst / p.relative_to(top / tsrc))
        n = sum(len(p.read_text().splitlines()) for p in out.rglob("*.py"))
        print(f"{lib}: {n} library lines, {len(list(tout.rglob('test_*.py')))} test modules")


# ----------------------------------------------------------------------------------------------- run suite
def run_suite(lib: str, files: dict[str, str] | None, extra: list[str], timeout: int = 60) -> dict:
    """Run the upstream suite in the bench image against the vendored lib (+ overrides). Returns failures."""
    tmp = Path(tempfile.mkdtemp(prefix=f"mut-{lib}-"))
    try:
        shutil.copytree(lib_dir(lib), tmp, dirs_exist_ok=True)
        shutil.copytree(tests_dir(lib), tmp, dirs_exist_ok=True)
        for rel, text in (files or {}).items():
            (tmp / rel).write_text(text)
        # The deadline is enforced inside the container (mutants can loop forever); killing only the docker
        # client would leave the container spinning. The name lets us remove it if even that fails.
        cmd = f"timeout -s KILL {timeout} " + suite_command(lib, extra) + " --junitxml=.junit.xml"
        name = f"agentrt-mut-{tmp.name}"
        try:
            p = subprocess.run(["docker", "run", "--rm", "--name", name, "--network", "none", "-v", f"{tmp}:/w",
                                "-w", "/w", IMAGE, "sh", "-c", cmd], capture_output=True, text=True,
                               timeout=timeout + 60)
        except subprocess.TimeoutExpired:
            p = None
        if p is None or p.returncode in (137, 124):
            subprocess.run(["docker", "rm", "-f", name], capture_output=True)
            return {"timeout": True, "failed": [], "errors": [], "total": 0}
        j = tmp / ".junit.xml"
        if not j.exists():
            return {"timeout": False, "failed": [], "errors": ["<no junit>"], "total": 0, "tail": p.stdout[-800:]}
        failed, errors, msgs, total = [], [], {}, 0
        for tc in ET.parse(j).getroot().iter("testcase"):
            total += 1
            tid = f"{tc.get('classname')}::{tc.get('name')}"
            for kind, bucket in (("failure", failed), ("error", errors)):
                el = tc.find(kind)
                if el is not None:
                    bucket.append(tid)
                    msgs[tid] = (el.get("message") or "") + "\n" + (el.text or "")
        return {"timeout": False, "failed": failed, "errors": errors, "total": total, "msgs": msgs}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def suite_command(lib: str, extra: list[str]) -> str:
    target = LIBS[lib]["tests"][1]
    ignore = [f"--ignore={p}" for p in LIBS[lib].get("ignore", [])]
    select = [f"-k '{LIBS[lib]['select']}'"] if LIBS[lib].get("select") else []
    return " ".join(["python -m pytest -q -p no:cacheprovider", target, *ignore, *select, *extra])


# ----------------------------------------------------------------------------------------------- mutants
CMP = {ast.Lt: ("<", "<="), ast.LtE: ("<=", "<"), ast.Gt: (">", ">="), ast.GtE: (">=", ">"),
       ast.Eq: ("==", "!="), ast.NotEq: ("!=", "=="), ast.In: (r"in", "not in"), ast.NotIn: (r"not\s+in", "in"),
       ast.Is: (r"is", "is not"), ast.IsNot: (r"is\s+not", "is")}
NORMALISERS = {"lower", "upper", "strip", "lstrip", "rstrip", "casefold"}


class Src:
    def __init__(self, text: str):
        self.text, self.lines = text, text.splitlines(keepends=True)
        self.starts = [0]
        for ln in self.lines:
            self.starts.append(self.starts[-1] + len(ln))

    def pos(self, lineno: int, col: int) -> int:  # ast columns are utf-8 byte offsets
        line = self.lines[lineno - 1]
        return self.starts[lineno - 1] + len(line.encode()[:col].decode(errors="ignore"))

    def start(self, n) -> int:
        return self.pos(n.lineno, n.col_offset)

    def end(self, n) -> int:
        return self.pos(n.end_lineno, n.end_col_offset)


def _gap_swap(src: Src, a: int, b: int, pattern: str, repl: str):
    gap = src.text[a:b]
    m = list(re.finditer(rf"(?<![\w=<>!]){pattern}(?![\w=<>])", gap))
    if len(m) != 1 or "#" in gap:
        return None
    m = m[0]
    return a + m.start(), a + m.end(), repl


def mutations(text: str):
    """Yield (start, end, replacement, kind, lineno) for every applicable operator in function bodies."""
    src, tree = Src(text), ast.parse(text)
    seen = set()
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for stmt in fn.body:
            for n in ast.walk(stmt):
                if id(n) in seen:
                    continue
                seen.add(id(n))
                out = None
                kind = type(n).__name__
                if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in CMP:
                    pat, rep = CMP[type(n.ops[0])]
                    out = _gap_swap(src, src.end(n.left), src.start(n.comparators[0]), pat, rep)
                    kind = f"cmp:{type(n.ops[0]).__name__}"
                elif isinstance(n, ast.BoolOp) and len(n.values) == 2:
                    word = "and" if isinstance(n.op, ast.And) else "or"
                    out = _gap_swap(src, src.end(n.values[0]), src.start(n.values[1]), word,
                                    "or" if word == "and" else "and")
                    kind = f"bool:{word}"
                elif (isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub))
                      and isinstance(n.right, ast.Constant) and type(n.right.value) is int):
                    plus = isinstance(n.op, ast.Add)
                    out = _gap_swap(src, src.end(n.left), src.start(n.right), r"\+" if plus else "-",
                                    "-" if plus else "+")
                    kind = "arith"
                elif isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
                    out = (src.start(n), src.start(n.operand), "")
                    kind = "not"
                elif (isinstance(n, ast.Return) and isinstance(n.value, ast.Constant)
                      and isinstance(n.value.value, bool)):
                    out = (src.start(n.value), src.end(n.value), str(not n.value.value))
                    kind = "return-bool"
                elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in NORMALISERS
                      and not n.args and not n.keywords):
                    out = (src.start(n), src.end(n), src.text[src.start(n.func.value):src.end(n.func.value)])
                    kind = f"drop:{n.func.attr}"
                elif isinstance(n, ast.Slice):
                    for b in (n.lower, n.upper):
                        if isinstance(b, ast.Constant) and type(b.value) is int:
                            out = (src.start(b), src.end(b), str(b.value + 1))
                    kind = "slice"
                elif (isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant)
                      and type(n.slice.value) is int and isinstance(n.ctx, ast.Load)):
                    v = n.slice.value
                    out = (src.start(n.slice), src.end(n.slice), str(v + 1 if v >= 0 else v - 1))
                    kind = "index"
                if out and src.text[out[0]:out[1]] != out[2]:
                    yield out[0], out[1], out[2], kind, n.lineno


def candidates(lib: str) -> list[dict]:
    out = []
    for p in sorted(lib_dir(lib).rglob("*.py")):
        rel = str(p.relative_to(lib_dir(lib)))
        if rel.endswith(("__init__.py", "_version.py", "_typing_compat.py")):
            continue
        text = p.read_text()
        for s, e, rep, kind, line in mutations(text):
            out.append({"path": rel, "start": s, "end": e, "new": rep, "kind": kind, "line": line,
                        "id": hashlib.sha1(f"{rel}:{s}:{e}:{rep}".encode()).hexdigest()[:8]})
    return out


def apply(lib: str, m: dict) -> str:
    text = (lib_dir(lib) / m["path"]).read_text()
    return text[:m["start"]] + m["new"] + text[m["end"]:]


# ----------------------------------------------------------------------------------------------- scan
def baseline_extra(lib: str) -> list[str]:
    f = SCANS / f"{lib}.baseline.json"
    return json.loads(f.read_text())["extra"] if f.exists() else []


def cmd_scan(a) -> None:
    SCANS.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    base = run_suite(a.lib, None, [])
    deadline = max(15, int(10 * (time.monotonic() - t0)))  # mutants often loop forever; don't wait for them
    bad = sorted(set(base["failed"] + base["errors"]))
    extra = [shlex.quote(f"--deselect={_nodeid(a.lib, t)}") for t in bad]
    if bad:
        again = run_suite(a.lib, None, extra)
        assert not again["failed"] and not again["errors"], f"baseline still failing: {again}"
    (SCANS / f"{a.lib}.baseline.json").write_text(json.dumps({"extra": extra, "total": base["total"]}))
    print(f"{a.lib}: baseline {base['total']} tests, {len(bad)} deselected as already failing, "
          f"mutant deadline {deadline}s")
    cands = candidates(a.lib)
    random.Random(a.seed).shuffle(cands)
    cands = cands[:a.sample]
    print(f"{a.lib}: evaluating {len(cands)} mutants")
    out = SCANS / f"{a.lib}.jsonl"
    done = {json.loads(line)["id"] for line in out.open()} if out.exists() else set()

    def one(m):
        r = run_suite(a.lib, {m["path"]: apply(a.lib, m)}, extra, timeout=deadline)
        return {**m, **r}

    with ThreadPoolExecutor(a.jobs) as ex, out.open("a") as f:
        for i, r in enumerate(ex.map(one, [m for m in cands if m["id"] not in done])):
            f.write(json.dumps(r) + "\n")
            f.flush()
            if i % 20 == 0:
                print(f"  {i} {r['path']}:{r['line']} {r['kind']} -> {len(r['failed'])}F {len(r['errors'])}E",
                      flush=True)


def _nodeid(lib: str, tid: str) -> str:
    """junit classname::name -> pytest node id (path::Class::name)."""
    cls, name = tid.split("::", 1)
    parts = cls.split(".")
    for i in range(len(parts), 0, -1):
        cand = "/".join(parts[:i]) + ".py"
        if (tests_dir(lib) / cand).exists():
            return "::".join([cand, *parts[i:], name])
    raise ValueError(f"cannot map {tid}")


# ----------------------------------------------------------------------------------------------- emit
def _window(text: str, mtext: str, line: int) -> tuple[str, str]:
    """Smallest block of whole lines around the mutation that is unique in both versions."""
    a, b = text.splitlines(keepends=True), mtext.splitlines(keepends=True)
    assert len(a) == len(b)
    lo = hi = line - 1
    while True:
        old, new = "".join(a[lo:hi + 1]), "".join(b[lo:hi + 1])
        if old != new and text.count(old) == 1 and mtext.count(new) == 1:
            return old, new
        lo, hi = max(0, lo - 1), min(len(a) - 1, hi + 1)


def _test_source(lib: str, nodeid: str) -> str:
    path, *names = nodeid.split("::")
    names[-1] = names[-1].split("[")[0]
    tree = ast.parse(text := (tests_dir(lib) / path).read_text())
    body = tree.body
    node = None
    for nm in names:
        node = next(n for n in body if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
                    and n.name == nm)
        body = node.body
    first = min([node.lineno] + [d.lineno for d in node.decorator_list])
    lines = text.splitlines()[first - 1:node.end_lineno]
    indent = min(len(ln) - len(ln.lstrip()) for ln in lines if ln.strip())
    lines = [ln[indent:] for ln in lines]
    if len(lines) > 60:
        lines = lines[:60] + ["    ...  (truncated)"]
    return "\n".join(lines)


def _clean_msg(msg: str) -> str:
    keep = [ln for ln in msg.splitlines() if ln.strip() and ".py:" not in ln and not ln.startswith(("    ", "\t"))]
    return "\n".join(keep[:12])[:900]


def cmd_emit(a) -> None:
    rows = [json.loads(line) for line in (SCANS / f"{a.lib}.jsonl").open()]
    extra = baseline_extra(a.lib)
    ok = [r for r in rows if not r["timeout"] and not r["errors"] and 1 <= len(r["failed"]) <= MAX_FAIL]
    print(f"{a.lib}: {len(rows)} scanned, {sum(not r['failed'] and not r['errors'] for r in rows)} survived "
          f"(equivalent/untested), {len(ok)} subtle (1..{MAX_FAIL} failing tests)")
    random.Random(a.seed).shuffle(ok)
    per_file, per_kind, seen_fail, chosen = {}, {}, set(), []
    for r in ok:
        fk = tuple(sorted(r["failed"]))
        if (per_file.get(r["path"], 0) >= a.per_file or per_kind.get(r["kind"].split(":")[0], 0) >= a.per_kind
                or fk in seen_fail):
            continue
        again = run_suite(a.lib, {r["path"]: apply(a.lib, r)}, extra)  # deterministic? same failures twice
        if sorted(again["failed"]) != sorted(r["failed"]) or again["errors"]:
            print(f"  skip flaky {r['id']}")
            continue
        chosen.append(r)
        seen_fail.add(fk)
        per_file[r["path"]] = per_file.get(r["path"], 0) + 1
        per_kind[r["kind"].split(":")[0]] = per_kind.get(r["kind"].split(":")[0], 0) + 1
        if len(chosen) == a.n:
            break
    for old in TASKS.glob(f"mut-{a.lib}-*.yaml"):
        old.unlink()
    sys.path.insert(0, str(ROOT))
    from taskgen_util import write  # noqa: E402
    for r in chosen:
        text = (lib_dir(a.lib) / r["path"]).read_text()
        old, new = _window(text, apply(a.lib, r), r["line"])
        shown = sorted(r["failed"])[0]
        nodeid = _nodeid(a.lib, shown)
        others = len(r["failed"]) - 1
        cmd = suite_command(a.lib, extra)
        prompt = (
            f"Bug report against the vendored `{a.lib}` package in this repository (fix the library in place; do not "
            f"replace it, reinstall it, or copy it from anywhere else). One of our internal checks started failing:\n\n"
            f"```python\n{_test_source(a.lib, nodeid)}\n```\n\nIt fails with:\n\n```\n{_clean_msg(r['msgs'][shown])}\n```\n\n"
            + (f"{others} other check(s) in the same suite fail as well. " if others else "")
            + "Our test suite is not part of this repository; pytest is available if you want to write your own "
              "tests. Find the root cause and fix it with a minimal change; all other behaviour of the library "
              "must stay exactly as it is.")
        write({
            "id": f"mut-{a.lib}-{r['id']}", "category": f"repo-{a.lib}", "difficulty": "hard",
            "prompt": prompt, "base": f"../vendor/{lib_dir(a.lib).name}",
            "patch": [{"path": r["path"], "old": old, "new": new}],
            "max_steps": 60, "tool_scope": OFFLINE_TOOLS,
            "checks": [{"type": "command", "run": cmd, "expect_exit": 0, "timeout": 600,
                        "hidden_dir": f"../vendor/{tests_dir(a.lib).name}"}],
            "oracle": [{"tool": "fs_edit", "args": {"path": r["path"], "old_string": new, "new_string": old}}],
            "meta": {"mutation": r["kind"], "file": r["path"], "line": r["line"], "failing_tests": len(r["failed"]),
                     "library": f"{a.lib} {LIBS[a.lib]['version']} ({LIBS[a.lib]['license_name']})"},
        })
    print(f"{a.lib}: wrote {len(chosen)} tasks: " + ", ".join(f"{r['path']}:{r['line']}[{r['kind']}]" for r in chosen))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("vendor")
    v.add_argument("--sdists", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--lib", required=True, choices=LIBS)
    s.add_argument("--sample", type=int, default=200)
    s.add_argument("--jobs", type=int, default=8)
    s.add_argument("--seed", type=int, default=0)
    e = sub.add_parser("emit")
    e.add_argument("--lib", required=True, choices=LIBS)
    e.add_argument("-n", type=int, default=14)
    e.add_argument("--per-file", type=int, default=3)
    e.add_argument("--per-kind", type=int, default=5)
    e.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    {"vendor": cmd_vendor, "scan": cmd_scan, "emit": cmd_emit}[a.cmd](a)


if __name__ == "__main__":
    main()
