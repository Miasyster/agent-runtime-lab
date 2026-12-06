"""Built-in sandbox tools: file system, shell, todo list."""
from __future__ import annotations

from ..types import Effect
from ..workspace import WorkspaceError
from .base import Tool, ToolContext, ToolError, ToolOutput, obj

MAX_READ_LINES = 400


def _fs_list(ctx: ToolContext, a: dict) -> str:
    root = ctx.workspace.resolve(a.get("path", "."))
    if not root.is_dir():
        raise ToolError(f"not a directory: {a.get('path')}")
    out = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(ctx.workspace.root)
        if any(part.startswith(".") for part in rel.parts) and not a.get("all"):
            continue
        out.append(f"{rel}{'/' if p.is_dir() else ''}")
        if len(out) >= 500:
            out.append("... (truncated)")
            break
    return "\n".join(out) or "(empty)"


def _fs_read(ctx: ToolContext, a: dict) -> str:
    try:
        f = ctx.workspace.resolve(a["path"])
    except WorkspaceError as e:
        raise ToolError(str(e)) from e
    if not f.is_file():
        raise ToolError(f"no such file: {a['path']}")
    lines = f.read_text(errors="replace").splitlines()
    start = max(int(a.get("offset", 1)), 1)
    limit = min(int(a.get("limit", MAX_READ_LINES)), MAX_READ_LINES)
    chunk = lines[start - 1:start - 1 + limit]
    body = "\n".join(f"{i:5d}\t{l}" for i, l in enumerate(chunk, start))
    if start - 1 + limit < len(lines):
        body += f"\n... ({len(lines)} lines total; continue with offset={start + limit})"
    return body or "(empty file)"


def _fs_write(ctx: ToolContext, a: dict) -> str:
    try:
        f = ctx.workspace.resolve(a["path"])
    except WorkspaceError as e:
        raise ToolError(str(e)) from e
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(a["content"])
    return f"wrote {len(a['content'])} chars to {a['path']}"


def _fs_edit(ctx: ToolContext, a: dict) -> str:
    try:
        f = ctx.workspace.resolve(a["path"])
    except WorkspaceError as e:
        raise ToolError(str(e)) from e
    if not f.is_file():
        raise ToolError(f"no such file: {a['path']}")
    text = f.read_text()
    old, new = a["old_string"], a["new_string"]
    n = text.count(old)
    if n == 1:
        f.write_text(text.replace(old, new))
        return f"edited {a['path']}"
    if n == 0 and new and new in text and ctx.recovering:
        # Only when re-executing a call that was in flight during a crash: then the edit most likely landed
        # before the crash. On a first execution this would be a false success (new_string may simply
        # already exist elsewhere in the file), so it is an error like any other missing anchor.
        return f"edit already applied to {a['path']}"
    raise ToolError(f"old_string occurs {n} times in {a['path']}; it must occur exactly once")


def _shell(ctx: ToolContext, a: dict) -> ToolOutput:
    r = ctx.sandbox().run(a["command"], timeout=float(a.get("timeout", 120)))
    head = f"exit_code={r.exit_code}" + (" (timed out)" if r.timed_out else "")
    return ToolOutput(f"{head}\n{r.output}", is_error=r.exit_code != 0)


def _todo(ctx: ToolContext, a: dict) -> str:
    items = a["items"]
    lines = [f"- [{'x' if i.get('done') else ' '}] {i['text']}" for i in items]
    f = ctx.workspace.resolve(".agent/todo.md")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines) + "\n")
    left = sum(1 for i in items if not i.get("done"))
    return f"todo saved ({left} open / {len(items)} total)"


def builtin_tools() -> list[Tool]:
    return [
        Tool("fs_list", "List files under a workspace directory (recursive).",
             obj({"path": {"type": "string"}, "all": {"type": "boolean"}}, []), Effect.READ, _fs_list),
        Tool("fs_read", "Read a text file from the workspace with line numbers. Use offset/limit for large files.",
             obj({"path": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, ["path"]),
             Effect.READ, _fs_read),
        Tool("fs_write", "Create or overwrite a file in the workspace.",
             obj({"path": {"type": "string"}, "content": {"type": "string"}}), Effect.IDEMPOTENT, _fs_write,
             replay_on_restore=True),
        Tool("fs_edit", "Replace an exact, unique string in a workspace file.",
             obj({"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}}),
             Effect.IDEMPOTENT, _fs_edit, replay_on_restore=True),
        # Sandbox-local side effects: at-least-once semantics on crash recovery (network disabled).
        Tool("shell_run", "Run a shell command in the task sandbox (cwd = workspace, no network). "
             "Returns exit code and combined output.",
             obj({"command": {"type": "string"}, "timeout": {"type": "integer"}}, ["command"]),
             Effect.SANDBOX, _shell, replay_on_restore=True, timeout=600),
        Tool("todo_write", "Persist your plan / progress as a checklist (survives context compaction). "
             "Send the full list every time.",
             obj({"items": {"type": "array", "items": obj({"text": {"type": "string"}, "done": {"type": "boolean"}})}}),
             Effect.IDEMPOTENT, _todo, replay_on_restore=True),
    ]
