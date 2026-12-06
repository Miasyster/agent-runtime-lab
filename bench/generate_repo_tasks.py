"""Repository-level tasks (SWE-bench style, offline).

A real open-source library is vendored into the workspace with ONE subtle, realistic bug planted.
The agent only gets a user-style issue (symptom + repro, no file or line). Hidden tests check the
reported behaviour *and* neighbouring behaviour, so over-broad "fixes" fail too.

Libraries are copied from the local environment at pinned versions (deterministic):
  h11 0.16.0 (MIT), click 8.5.1 (BSD-3-Clause). Their LICENSE files are vendored alongside.
Real-model runs must use the docker sandbox: on the host, an agent could copy the unmodified
library from site-packages instead of fixing the bug.
"""
from __future__ import annotations

import importlib
import importlib.metadata as md
from pathlib import Path

from taskgen_util import write

PINS = {"h11": "0.16.0", "click": "8.5.1"}


def vendor(pkg: str) -> dict[str, str]:
    if md.version(pkg) != PINS[pkg]:
        raise SystemExit(f"{pkg} {md.version(pkg)} installed, tasks are pinned to {PINS[pkg]}")
    root = Path(importlib.import_module(pkg).__file__).parent
    files = {f"{pkg}/{p.relative_to(root)}": p.read_text() for p in sorted(root.rglob("*.py"))}
    lic = next(f for f in md.distribution(pkg).files if "LICENSE" in str(f))
    files[f"LICENSE-{pkg}.txt"] = Path(md.distribution(pkg).locate_file(lic)).read_text()
    return files


def plant(files: dict[str, str], path: str, old: str, new: str) -> dict[str, str]:
    assert files[path].count(old) == 1, f"mutation anchor not unique in {path}"
    return {**files, path: files[path].replace(old, new)}


RUN = "python3 -m unittest -q test_hidden"

# --------------------------------------------------------------------------- h11: case-insensitive transfer coding
H11 = vendor("h11")
TE_OLD = '''            # "All transfer-coding names are case-insensitive"
            # -- https://tools.ietf.org/html/rfc7230#section-4
            value = value.lower()
            if value != b"chunked":'''
TE_NEW = '''            if value != b"chunked":'''
TE_HIDDEN = '''import unittest

import h11


def drain(conn):
    out = []
    while True:
        ev = conn.next_event()
        if ev is h11.NEED_DATA or ev is h11.PAUSED:
            return out
        out.append(ev)
        if type(ev) is h11.EndOfMessage:
            return out


def client():
    c = h11.Connection(h11.CLIENT)
    c.send(h11.Request(method="GET", target="/", headers=[("Host", "x")]))
    c.send(h11.EndOfMessage())
    return c


class TransferCoding(unittest.TestCase):
    def test_capitalised_chunked_response(self):
        c = client()
        c.receive_data(b"HTTP/1.1 200 OK\\r\\nTransfer-Encoding: Chunked\\r\\n\\r\\n5\\r\\nhello\\r\\n0\\r\\n\\r\\n")
        evs = drain(c)
        self.assertEqual(b"".join(e.data for e in evs if type(e) is h11.Data), b"hello")
        self.assertIs(type(evs[-1]), h11.EndOfMessage)

    def test_uppercase_chunked_request_on_server(self):
        s = h11.Connection(h11.SERVER)
        s.receive_data(b"POST / HTTP/1.1\\r\\nHost: x\\r\\nTransfer-Encoding: CHUNKED\\r\\n\\r\\n3\\r\\nabc\\r\\n0\\r\\n\\r\\n")
        evs = drain(s)
        self.assertEqual(b"".join(e.data for e in evs if type(e) is h11.Data), b"abc")

    def test_lowercase_still_works(self):
        c = client()
        c.receive_data(b"HTTP/1.1 200 OK\\r\\nTransfer-Encoding: chunked\\r\\n\\r\\n2\\r\\nhi\\r\\n0\\r\\n\\r\\n")
        self.assertEqual(b"".join(e.data for e in drain(c) if type(e) is h11.Data), b"hi")

    def test_unsupported_codings_still_rejected(self):
        for te in (b"gzip", b"GZIP", b"gzip, chunked"):
            c = client()
            c.receive_data(b"HTTP/1.1 200 OK\\r\\nTransfer-Encoding: " + te + b"\\r\\n\\r\\n")
            with self.assertRaises(h11.RemoteProtocolError, msg=te):
                drain(c)

    def test_sending_mixed_case_is_normalised(self):
        s = h11.Connection(h11.SERVER)
        s.receive_data(b"GET / HTTP/1.1\\r\\nHost: x\\r\\n\\r\\n")
        drain(s)
        data = s.send(h11.Response(status_code=200, headers=[("Transfer-Encoding", "Chunked")]))
        self.assertIn(b"chunked", data.lower())
        self.assertEqual(s.send(h11.Data(data=b"xy")), b"2\\r\\nxy\\r\\n")


if __name__ == "__main__":
    unittest.main()
'''
write({
    "id": "repo-h11-te-case", "category": "repo", "difficulty": "hard",
    "prompt": "Bug report from our platform team. We use the vendored `h11` package in this repo (do not replace it; "
              "fix it in place). One legacy upstream replies with `Transfer-Encoding: Chunked` (capital C) and our "
              "client crashes:\n\n    h11._util.RemoteProtocolError: Only Transfer-Encoding: chunked is supported\n\n"
              "Transfer codings are case-insensitive per RFC 7230, so this should just work. Please find the root "
              "cause and fix it with a minimal change. Unsupported codings (e.g. gzip) must still be rejected. "
              "Add a regression test.",
    "files": plant(H11, "h11/_headers.py", TE_OLD, TE_NEW),
    "max_steps": 60,
    "checks": [{"type": "command", "run": RUN, "expect_exit": 0, "hidden_files": {"test_hidden.py": TE_HIDDEN}}],
    "oracle": [{"tool": "shell_run", "args": {"command": "grep -rn 'Only Transfer-Encoding' h11/"}},
               {"tool": "fs_edit", "args": {"path": "h11/_headers.py", "old_string": TE_NEW,
                                            "new_string": "            value = value.lower()\n" + TE_NEW}}],
})

# --------------------------------------------------------------------------- h11: HEAD responses have no body
HEAD_OLD = 'or request_method == b"HEAD"'
HEAD_NEW = 'or request_method == b"head"'
HEAD_HIDDEN = '''import unittest

import h11


def events(conn):
    out = []
    while True:
        ev = conn.next_event()
        if ev is h11.NEED_DATA or ev is h11.PAUSED:
            return out
        out.append(ev)
        if type(ev) is h11.EndOfMessage:
            return out


class HeadHandling(unittest.TestCase):
    def test_client_head_response_ends_without_body(self):
        c = h11.Connection(h11.CLIENT)
        c.send(h11.Request(method="HEAD", target="/big", headers=[("Host", "x")]))
        c.send(h11.EndOfMessage())
        c.receive_data(b"HTTP/1.1 200 OK\\r\\nContent-Length: 1234\\r\\n\\r\\n")
        evs = events(c)
        self.assertEqual([type(e) for e in evs], [h11.Response, h11.EndOfMessage])
        self.assertIs(c.their_state, h11.DONE)
        c.start_next_cycle()  # connection is reusable

    def test_server_can_answer_head(self):
        s = h11.Connection(h11.SERVER)
        s.receive_data(b"HEAD / HTTP/1.1\\r\\nHost: x\\r\\n\\r\\n")
        events(s)
        s.send(h11.Response(status_code=200, headers=[("Content-Length", "10")]))
        self.assertEqual(s.send(h11.EndOfMessage()), b"")
        self.assertIs(s.our_state, h11.DONE)

    def test_get_body_still_read(self):
        c = h11.Connection(h11.CLIENT)
        c.send(h11.Request(method="GET", target="/", headers=[("Host", "x")]))
        c.send(h11.EndOfMessage())
        c.receive_data(b"HTTP/1.1 200 OK\\r\\nContent-Length: 5\\r\\n\\r\\nhello")
        evs = events(c)
        self.assertEqual(b"".join(e.data for e in evs if type(e) is h11.Data), b"hello")

    def test_204_still_bodyless(self):
        c = h11.Connection(h11.CLIENT)
        c.send(h11.Request(method="GET", target="/", headers=[("Host", "x")]))
        c.send(h11.EndOfMessage())
        c.receive_data(b"HTTP/1.1 204 No Content\\r\\n\\r\\n")
        self.assertEqual([type(e) for e in events(c)], [h11.Response, h11.EndOfMessage])


if __name__ == "__main__":
    unittest.main()
'''
write({
    "id": "repo-h11-head", "category": "repo", "difficulty": "hard",
    "prompt": "Two related bug reports against our vendored `h11` package (fix it in place, do not replace it):\n"
              "1. Our HTTP client hangs after sending a HEAD request. The server answers `HTTP/1.1 200 OK` with "
              "`Content-Length: 1234` and no body (which is correct for HEAD), but h11 keeps returning NEED_DATA, "
              "waiting for 1234 body bytes that will never come.\n"
              "2. Our h11-based server cannot answer HEAD requests: after sending a Response with a Content-Length "
              "header, sending EndOfMessage raises `LocalProtocolError: Too little data for declared Content-Length`.\n"
              "Find the root cause and fix it minimally. Normal GET bodies must keep working. Add a regression test.",
    "files": plant(H11, "h11/_connection.py", HEAD_OLD, HEAD_NEW),
    "max_steps": 60,
    "checks": [{"type": "command", "run": RUN, "expect_exit": 0, "hidden_files": {"test_hidden.py": HEAD_HIDDEN}}],
    "oracle": [{"tool": "shell_run", "args": {"command": "grep -rn 'HEAD\\|head\"' h11/_connection.py"}},
               {"tool": "fs_edit", "args": {"path": "h11/_connection.py", "old_string": HEAD_NEW, "new_string": HEAD_OLD}}],
})

# --------------------------------------------------------------------------- click: --opt=value containing '='
CLICK = vendor("click")
EQ_OLD = 'long_opt, explicit_value = arg.split("=", 1)'
EQ_NEW = 'long_opt, explicit_value = arg.rsplit("=", 1)'
EQ_HIDDEN = '''import unittest

import click
from click.testing import CliRunner


@click.command()
@click.option("--define", "-D", multiple=True)
@click.option("--name", default="anon")
def cli(define, name):
    click.echo(f"{name}|{','.join(define)}")


def run(*args):
    r = CliRunner().invoke(cli, list(args))
    return r.exit_code, r.output.strip()


class EqualsInValues(unittest.TestCase):
    def test_value_with_equals(self):
        self.assertEqual(run("--define=KEY=VALUE"), (0, "anon|KEY=VALUE"))
        self.assertEqual(run("--define=a=b=c", "--define=x=1"), (0, "anon|a=b=c,x=1"))

    def test_plain_forms_still_work(self):
        self.assertEqual(run("--name=bob"), (0, "bob|"))
        self.assertEqual(run("--define", "K=V"), (0, "anon|K=V"))
        self.assertEqual(run("-D", "K=V"), (0, "anon|K=V"))
        self.assertEqual(run("--name="), (0, "|"))

    def test_unknown_option_still_errors(self):
        code, out = run("--nope=1")
        self.assertNotEqual(code, 0)
        self.assertIn("No such option", out)


if __name__ == "__main__":
    unittest.main()
'''
write({
    "id": "repo-click-eq", "category": "repo", "difficulty": "hard",
    "prompt": "Bug report: our CLI is built on the vendored `click` package in this repo (fix it in place, do not "
              "replace it). Passing an option value that itself contains '=' with the attached form fails:\n\n"
              "    $ tool --define=KEY=VALUE\n    Error: No such option: --define=KEY\n\n"
              "while `tool --define KEY=VALUE` works. Find the root cause and fix it with a minimal change; unknown "
              "options must still be reported. Add a regression test.",
    "files": plant(CLICK, "click/parser.py", EQ_OLD, EQ_NEW),
    "max_steps": 60,
    "checks": [{"type": "command", "run": RUN, "expect_exit": 0, "hidden_files": {"test_hidden.py": EQ_HIDDEN}}],
    "oracle": [{"tool": "shell_run", "args": {"command": "grep -n 'explicit_value' click/parser.py | head"}},
               {"tool": "fs_edit", "args": {"path": "click/parser.py", "old_string": EQ_NEW, "new_string": EQ_OLD}}],
})

# --------------------------------------------------------------------------- click: clamping open integer ranges
IR_OLD = '''        if not open:
            return bound

        return bound + dir'''
IR_NEW = '''        if not open:
            return bound

        return bound - dir'''
IR_HIDDEN = '''import unittest

import click
from click.testing import CliRunner


def value(rng, arg):
    @click.command()
    @click.option("--n", type=rng)
    def cli(n):
        click.echo(n)
    r = CliRunner().invoke(cli, ["--n", str(arg)])
    return r.exit_code, r.output.strip()


class IntRangeClamp(unittest.TestCase):
    def test_open_bounds_clamp_inside(self):
        self.assertEqual(value(click.IntRange(1, 100, max_open=True, clamp=True), 500), (0, "99"))
        self.assertEqual(value(click.IntRange(1, 100, min_open=True, clamp=True), -7), (0, "2"))
        self.assertEqual(value(click.IntRange(0, 10, min_open=True, max_open=True, clamp=True), 10), (0, "9"))

    def test_closed_bounds_unchanged(self):
        self.assertEqual(value(click.IntRange(1, 100, clamp=True), 500), (0, "100"))
        self.assertEqual(value(click.IntRange(1, 100, clamp=True), 0), (0, "1"))
        self.assertEqual(value(click.IntRange(1, 100, max_open=True, clamp=True), 50), (0, "50"))

    def test_no_clamp_still_rejects(self):
        code, out = value(click.IntRange(1, 100, max_open=True), 100)
        self.assertNotEqual(code, 0)
        self.assertIn("100", out)

    def test_float_open_clamp_still_unsupported(self):
        with self.assertRaises(TypeError):
            click.FloatRange(0, 1, max_open=True, clamp=True)


if __name__ == "__main__":
    unittest.main()
'''
write({
    "id": "repo-click-intrange", "category": "repo", "difficulty": "hard",
    "prompt": "Bug report against the vendored `click` package (fix it in place, do not replace it). With\n\n"
              "    @click.option('--workers', type=click.IntRange(1, 100, max_open=True, clamp=True))\n\n"
              "passing `--workers 500` yields 101, which is outside the range; we expected the largest allowed value. "
              "`min_open=True` with clamping looks wrong in the same way. Closed ranges clamp correctly. Find the root "
              "cause and fix it minimally; add a regression test.",
    "files": plant(CLICK, "click/types.py", IR_OLD, IR_NEW),
    "max_steps": 60,
    "checks": [{"type": "command", "run": RUN, "expect_exit": 0, "hidden_files": {"test_hidden.py": IR_HIDDEN}}],
    "oracle": [{"tool": "shell_run", "args": {"command": "grep -n '_clamp' click/types.py"}},
               {"tool": "fs_edit", "args": {"path": "click/types.py", "old_string": IR_NEW, "new_string": IR_OLD}}],
})
