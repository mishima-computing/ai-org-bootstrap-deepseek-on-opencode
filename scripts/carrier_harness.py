#!/usr/bin/env python3
"""Deterministic OpenCode carrier harness for the DeepSeek edition.

DeepSeek is the model provider, not the agent runtime. The agent runtime for this
pack is OpenCode, configured through project-local `.opencode/agents/*.md` files
and an OpenAI-compatible provider entry in `opencode.json`.

The harness owns the mechanical launch boundary:

* close stdin so a carrier cannot wait for terminal input
* pin `opencode run` flags
* prepend carrier discipline to every prompt
* bound runtime with timeout/retry
* record stdout/stderr, changed files, diff hash, and scope deviations

CLI:
  carrier_harness.py run --repo R --agent implementer --sandbox workspace-write \
      --prompt-file F [--model deepseek/deepseek-v4-pro] [--timeout 600]
  carrier_harness.py --self-test
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import subprocess
import sys
from pathlib import Path


SANDBOX_POLICIES = {"read-only", "workspace-write", "danger-full-access"}
DEFAULT_MODEL = "deepseek/deepseek-v4-pro"


def repo_carrier_discipline(repo: Path) -> str:
    path = repo / "bootstrap" / "carrier-discipline.md"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def validate_sandbox_policy(sandbox: str) -> str:
    if sandbox not in SANDBOX_POLICIES:
        raise ValueError(f"invalid sandbox policy: {sandbox}")
    return sandbox


def build_opencode_argv(
    repo: Path,
    agent: str,
    model: str | None = None,
    *,
    output_format: str = "json",
) -> list[str]:
    """Build the single supported OpenCode invocation.

    OpenCode uses `--dir` instead of a process-wide `-C`, and the repo-local
    `opencode.json` plus `.opencode/agents/*.md` select provider and agent
    permissions. The prompt is appended by `run_carrier`.
    """
    if not agent:
        raise ValueError("agent is required")
    argv = [
        "opencode",
        "run",
        "--dir",
        str(Path(repo).resolve()),
        "--agent",
        agent,
        "--format",
        output_format,
    ]
    if model:
        argv += ["--model", model]
    return argv


def compose_prompt(prompt: str, discipline: str, prepend_discipline: bool) -> str:
    if prepend_discipline and discipline:
        return discipline.rstrip() + "\n\n---\n\n" + prompt
    return prompt


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
    ).stdout


def changed_files(repo: Path) -> list[str]:
    out = _git(repo, "status", "--porcelain")
    files: list[str] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if path == ".agent-runs" or path.startswith(".agent-runs/"):
            continue
        files.append(path)
    return files


def scope_deviations(changed: list[str], allowed_globs: list[str]) -> list[str]:
    if not allowed_globs:
        return []
    return [path for path in changed if not any(fnmatch.fnmatch(path, glob) for glob in allowed_globs)]


def diff_artifact(repo: Path, out_path: Path) -> dict:
    repo = Path(repo)
    diff = _git(repo, "diff")
    untracked = [
        line[3:].strip()
        for line in _git(repo, "status", "--porcelain").splitlines()
        if line.startswith("??")
    ]
    untracked = [p for p in untracked if not (p == ".agent-runs" or p.startswith(".agent-runs/"))]

    manifest_lines: list[str] = []
    for rel in sorted(untracked):
        path = repo / rel
        if path.is_file():
            manifest_lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {rel}")
        elif path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file():
                    child_rel = child.relative_to(repo).as_posix()
                    manifest_lines.append(f"{hashlib.sha256(child.read_bytes()).hexdigest()}  {child_rel}")

    body = diff
    if manifest_lines:
        body += "\n--UNTRACKED (sha256  path)--\n" + "\n".join(manifest_lines) + "\n"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(body, encoding="utf-8")
    return {
        "path": str(out_path),
        "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "bytes": len(body.encode("utf-8")),
        "untracked_count": len(manifest_lines),
    }


def extract_result_text(stdout: str) -> str:
    """Best-effort extraction of final assistant text from `opencode run --format json`.

    OpenCode emits machine-readable events. The exact event envelope can evolve, so
    this parser accepts either a single JSON object, newline-delimited JSON events,
    or plain text. It only prefers text attached to assistant-shaped objects.
    """
    candidates: list[object] = []
    try:
        candidates.append(json.loads(stdout))
    except json.JSONDecodeError:
        for line in stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                candidates.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    texts: list[str] = []
    for obj in candidates:
        _collect_assistant_text(obj, texts)
    return "\n".join(text for text in texts if text).strip()


def _collect_assistant_text(obj: object, texts: list[str], assistant_context: bool = False) -> None:
    if isinstance(obj, list):
        for item in obj:
            _collect_assistant_text(item, texts, assistant_context)
        return
    if not isinstance(obj, dict):
        return

    role = obj.get("role")
    typ = obj.get("type")
    assistant_here = assistant_context or role == "assistant" or typ in {"assistant", "assistant_message"}

    if assistant_here:
        for key in ("content", "text", "message", "result"):
            value = obj.get(key)
            if isinstance(value, str):
                texts.append(value)
        parts = obj.get("parts")
        if isinstance(parts, list):
            for part in parts:
                if isinstance(part, dict):
                    value = part.get("text") or part.get("content")
                    if isinstance(value, str):
                        texts.append(value)

    for value in obj.values():
        if isinstance(value, (dict, list)):
            _collect_assistant_text(value, texts, assistant_here)


def run_carrier(
    repo,
    prompt,
    sandbox="workspace-write",
    *,
    agent=None,
    model=None,
    timeout=600,
    retries=1,
    prepend_discipline=True,
    out_dir=None,
    output_file=None,
) -> dict:
    """Run one OpenCode carrier.

    `sandbox` remains a controller policy field so existing contracts keep their
    shape. OpenCode permissions are defined by the selected agent file; this
    harness still enforces scope after the run.
    """
    validate_sandbox_policy(sandbox)
    repo = Path(repo).resolve()
    out_dir = Path(out_dir) if out_dir else repo / ".agent-runs" / "carrier"
    out_dir.mkdir(parents=True, exist_ok=True)

    selected_agent = agent or "implementer"
    selected_model = model or DEFAULT_MODEL
    full_prompt = compose_prompt(prompt, repo_carrier_discipline(repo), prepend_discipline)
    argv = build_opencode_argv(repo, selected_agent, selected_model)
    argv.append(full_prompt)

    attempts = []
    for attempt in range(retries + 1):
        try:
            cp = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                cwd=str(repo),
            )
            stdout, stderr, code, timed_out = cp.stdout, cp.stderr, cp.returncode, False
        except subprocess.TimeoutExpired as exc:
            stdout, stderr, code, timed_out = exc.stdout or "", exc.stderr or "", None, True
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")

        log = out_dir / f"carrier-attempt{attempt}.log"
        log.write_text(stdout + ("\n--STDERR--\n" + (stderr or "")), encoding="utf-8")
        if output_file:
            Path(output_file).write_text(extract_result_text(stdout) or stdout, encoding="utf-8")

        attempts.append(
            {
                "attempt": attempt,
                "exit": code,
                "timed_out": timed_out,
                "log": str(log),
                "agent": selected_agent,
                "model": selected_model,
            }
        )
        if code == 0 and not timed_out:
            return {"ok": True, "attempts": attempts, "log": str(log)}

    return {"ok": False, "attempts": attempts, "log": attempts[-1]["log"]}


def cmd_run(args) -> int:
    repo = Path(args.repo).resolve()
    prompt = Path(args.prompt_file).read_text(encoding="utf-8") if args.prompt_file else args.prompt
    if not prompt:
        print("no prompt (--prompt or --prompt-file)", file=sys.stderr)
        return 2

    result = run_carrier(
        repo,
        prompt,
        args.sandbox,
        agent=args.agent,
        model=args.model,
        timeout=args.timeout,
        retries=args.retries,
        out_dir=args.out,
        output_file=args.output_file,
    )
    changed = changed_files(repo)
    deviations = scope_deviations(changed, args.allowed or [])
    out_dir = Path(args.out) if args.out else repo / ".agent-runs" / "carrier"
    artifact = diff_artifact(repo, out_dir / "diff.patch") if changed else None
    report = {
        "ok": result["ok"],
        "carrier": "opencode",
        "agent": args.agent,
        "sandbox_policy": args.sandbox,
        "changed_files": changed,
        "scope_allowed": args.allowed or [],
        "scope_deviations": deviations,
        "scope_ok": not deviations,
        "diff_artifact": artifact,
        "attempts": result["attempts"],
    }
    (out_dir / "carrier-report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    for attempt in result["attempts"]:
        print(f"  attempt {attempt['attempt']}: exit={attempt['exit']} timed_out={attempt['timed_out']}")
    print(f"  changed: {len(changed)} files; scope deviations: {deviations or 'none'}")
    print(f"  carrier {'OK' if result['ok'] else 'FAILED'}; scope {'OK' if not deviations else 'VIOLATED'}")
    return 0 if result["ok"] and not deviations else 1


def self_test() -> int:
    fails: list[str] = []
    import inspect

    src = inspect.getsource(run_carrier)
    if "stdin=subprocess.DEVNULL" not in src:
        fails.append("run_carrier must pass stdin=subprocess.DEVNULL")

    argv = build_opencode_argv(Path("/tmp/x"), "implementer", model="deepseek/mock-deepseek")
    if argv[:2] != ["opencode", "run"]:
        fails.append("argv must use opencode run")
    expected_dir = str(Path("/tmp/x").resolve())
    for expected in ["--dir", expected_dir, "--agent", "implementer", "--format", "json", "--model", "deepseek/mock-deepseek"]:
        if expected not in argv:
            fails.append(f"argv missing {expected}")
    try:
        validate_sandbox_policy("yolo")
        fails.append("invalid sandbox policy must raise")
    except ValueError:
        pass

    composed = compose_prompt("DO X", "GUARD", True)
    if not composed.startswith("GUARD") or "DO X" not in composed:
        fails.append("compose_prompt must prepend discipline")
    if compose_prompt("DO X", "GUARD", False) != "DO X":
        fails.append("compose_prompt must skip discipline when disabled")

    dev = scope_deviations(["demos/a.html", "roles/x.md", "scripts/y.py"], ["demos/**", "scripts/*.py"])
    if dev != ["roles/x.md"]:
        fails.append(f"scope_deviations mismatch: {dev}")

    extracted = extract_result_text('{"role":"assistant","content":"{\\"ok\\":true}"}')
    if extracted != '{"ok":true}':
        fails.append(f"extract_result_text mismatch: {extracted}")

    if fails:
        for fail in fails:
            print("FAIL " + fail, file=sys.stderr)
        return 1
    print("carrier_harness self-test passed (OpenCode argv pinned, stdin closed, scope checked).")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="cmd")
    run = sub.add_parser("run")
    run.add_argument("--repo", required=True)
    run.add_argument("--agent", required=True)
    run.add_argument("--sandbox", default="workspace-write")
    run.add_argument("--prompt")
    run.add_argument("--prompt-file")
    run.add_argument("--model", default=DEFAULT_MODEL)
    run.add_argument("--timeout", type=int, default=600)
    run.add_argument("--retries", type=int, default=1)
    run.add_argument("--allowed", action="append")
    run.add_argument("--out")
    run.add_argument("--output-file")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.cmd == "run":
        return cmd_run(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
