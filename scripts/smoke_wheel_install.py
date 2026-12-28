#!/usr/bin/env python3
"""Packaging smoke test: install the built wheel into a throwaway environment,
lock-file-free, and make it speak MCP.

Why this exists
---------------
The `mcp` upper bound was missing for several releases, so `uvx
garmin-mcp-lite` resolved mcp 2.x (which removed ``mcp.server.fastmcp``) and the
server died at import.  CI never caught it because it installed with
``uv sync``, which honours ``uv.lock`` -- and the lock pinned a working mcp.
Only lock-ignoring installers (uvx, plain pip) resolved the published metadata
and hit the breakage.

So this script deliberately reproduces the *lock-ignoring* path:

1. build a wheel from the working tree (or, with `SMOKE_WHEEL` set, take a
   prebuilt one so the release pipeline tests the artifact it will publish);
2. create a clean venv and install **that wheel** with no lock and no
   ``--with`` override, so dependency resolution comes only from the wheel
   metadata;
3. assert the resolved ``mcp`` satisfies the declared constraint;
4. run a real MCP ``initialize`` + ``tools/list`` handshake in the child.

It runs in CI and is safe to run locally:  python3 scripts/smoke_wheel_install.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 300


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, **kw)


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def build_wheel(workdir: Path) -> Path:
    """Build sdist+wheel into an isolated dist dir so the repo's dist/ is untouched."""
    dist = workdir / "dist"
    p = run(["uv", "build", "--out-dir", str(dist)], cwd=ROOT)
    if p.returncode != 0:
        fail(f"uv build failed:\n{p.stdout[-1500:]}\n{p.stderr[-1500:]}")
    wheels = sorted(dist.glob("*.whl"))
    if len(wheels) != 1:
        fail(f"expected exactly one wheel, got {[w.name for w in wheels]}")
    return wheels[0]


def parse_requires_dist(wheel: Path) -> dict[str, str]:
    """Read Requires-Dist out of the wheel's METADATA without importing it."""
    import zipfile

    with zipfile.ZipFile(wheel) as zf:
        names = [n for n in zf.namelist() if n.endswith(".dist-info/METADATA")]
        if not names:
            fail("wheel has no .dist-info/METADATA")
        raw = zf.read(names[0]).decode("utf-8", "replace")
    out: dict[str, str] = {}
    for line in raw.splitlines():
        if line.startswith("Requires-Dist:"):
            spec = line.split(":", 1)[1].strip()
            m = re.match(r"^([A-Za-z0-9._-]+)", spec)
            if m:
                out[m.group(1).lower()] = spec
    return out


def resolve_mcp(env_python: Path) -> str:
    p = run(["uv", "pip", "show", "--python", str(env_python), "mcp"])
    if p.returncode != 0:
        fail(f"mcp was not installed into the clean environment:\n{p.stdout}\n{p.stderr}")
    m = re.search(r"^Version:\s*(\S+)", p.stdout, re.M)
    if not m:
        fail(f"could not parse installed mcp version from:\n{p.stdout}")
    return m.group(1)


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def _handshake_once(env_python: Path, payload: str) -> tuple[str, str, int, str, int, str]:
    """Run one handshake, keeping stdin open until tools/list has come back.

    subprocess.run(input=...) closes stdin right after writing it, and the MCP
    stdio server may tear down on EOF before the last response is flushed. That
    showed up in the release verify job as ``tools/list returned 0 tools`` even
    with retries. Closing stdin only after the id=2 response arrives removes the
    race instead of hoping a retry wins it.
    """
    proc = subprocess.Popen(
        [str(env_python), "-m", "garmin_mcp_lite.server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    timer = threading.Timer(TIMEOUT, proc.kill)
    timer.start()
    server_name, server_version, n_tools = "", "", 0
    stdout_lines: list[str] = []
    try:
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        proc.stdin.write(payload)
        proc.stdin.flush()
        for line in proc.stdout:
            stdout_lines.append(line)
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            result = msg.get("result")
            if msg.get("id") == 1 and isinstance(result, dict):
                info = result.get("serverInfo")
                if isinstance(info, dict):
                    server_name = info.get("name", "")
                    server_version = info.get("version", "")
            elif msg.get("id") == 2 and isinstance(result, dict):
                n_tools = len(result.get("tools") or [])
                break
        proc.stdin.close()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        stderr = proc.stderr.read()
        rc = proc.returncode if proc.returncode is not None else -1
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
    return server_name, server_version, n_tools, stderr, rc, "".join(stdout_lines)


def handshake(env_python: Path, attempts: int = 3) -> tuple[str, str, int]:
    """Drive the installed server over stdio: initialize, initialized, tools/list.

    Returns (server_name, server_version, tool_count), where server_version comes
    from ``serverInfo`` — the version the server reports for *itself*, which must
    be the package version rather than the version of the ``mcp`` dependency.
    """
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "smoke", "version": "1.0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    payload = "\n".join(json.dumps(m) for m in msgs) + "\n"
    last = ("", "", 0, "")

    for attempt in range(1, attempts + 1):
        server_name, server_version, n_tools, stderr, rc, stdout = _handshake_once(
            env_python, payload
        )
        last = (server_name, server_version, n_tools, stderr)
        if server_name and n_tools >= 1:
            if os.environ.get("SMOKE_DEBUG") and attempt > 1:
                print(f"  [debug] handshake succeeded on attempt {attempt}")
            return server_name, server_version, n_tools
        if os.environ.get("SMOKE_DEBUG"):
            print(f"  [debug] attempt {attempt}: rc={rc} name={server_name!r} "
                  f"version={server_version!r} tools={n_tools}")
            print("  [debug] stdout:", repr(stdout[:400]))
            print("  [debug] stderr:", repr(stderr[:300]))

    return last[0], last[1], last[2]


def main() -> None:
    if not shutil.which("uv"):
        fail("uv not on PATH")

    workdir = Path(tempfile.mkdtemp(prefix="gmcp-smoke-"))
    try:
        # A release pipeline must verify the artifact it is about to publish, not
        # rebuild an equivalent one: set SMOKE_WHEEL to a downloaded wheel and the
        # build step is skipped, so PyPI / Registry / the release all carry the
        # exact bytes that were tested here.
        prebuilt = os.environ.get("SMOKE_WHEEL")
        if prebuilt:
            wheel = Path(prebuilt).resolve()
            if not wheel.is_file() or wheel.suffix != ".whl":
                fail(f"SMOKE_WHEEL is not an existing .whl: {wheel}")
            print(f"[1/4] using prebuilt {wheel.name}")
        else:
            wheel = build_wheel(workdir)
            print(f"[1/4] built {wheel.name}")

        requires = parse_requires_dist(wheel)
        mcp_spec = requires.get("mcp", "")
        print(f"[2/4] wheel requires mcp{mcp_spec[len('mcp'):] if mcp_spec else ' <none>'}")
        if not mcp_spec:
            fail("wheel does not declare an mcp dependency at all")
        # A bare lower bound is what caused the 0.1.3 outage: the resolver is then free
        # to take a future major that removes the modules server.py imports.
        if "<" not in mcp_spec and "!=" not in mcp_spec:
            fail(
                f"mcp requirement {mcp_spec!r} has no upper bound. An unbounded "
                "major release can remove the modules garmin_mcp_lite.server "
                "imports, and lock-ignoring installers (uvx, pip) will break. "
                "Cap it, e.g. 'mcp>=1.6.0,<2.0'."
            )

        env_dir = workdir / "venv"
        p = run(["uv", "venv", "--python", "3.12", str(env_dir)])
        if p.returncode != 0:
            fail(f"uv venv failed:\n{p.stderr[-800:]}")
        env_python = env_dir / "bin" / "python"

        # No --with, no --no-cache, no lock: resolution comes only from wheel metadata.
        p = run(["uv", "pip", "install", "--python", str(env_python), str(wheel)])
        if p.returncode != 0:
            fail(f"clean install of the wheel failed:\n{p.stdout[-1200:]}\n{p.stderr[-1200:]}")

        mcp_version = resolve_mcp(env_python)
        print(f"[3/4] clean install resolved mcp {mcp_version}")

        upper = re.search(r"<\s*(\d+(?:\.\d+)*)", mcp_spec)
        if upper and version_tuple(mcp_version) >= version_tuple(upper.group(1)):
            fail(
                f"installed mcp {mcp_version} violates the declared bound {mcp_spec!r}; "
                "a lock-ignoring installer would break."
            )

        name, server_version, n_tools = handshake(env_python)
        if not name:
            fail("MCP initialize returned no serverInfo")
        if n_tools < 1:
            fail("tools/list returned 0 tools")
        # The server used to report the version of the `mcp` dependency here,
        # because FastMCP falls back to it when no version is supplied.
        expected_version = wheel.stem.split("-")[1]
        if server_version != expected_version:
            fail(
                f"serverInfo.version is {server_version!r}, expected the wheel version "
                f"{expected_version!r}. The server must report its own version, not the "
                "version of the `mcp` dependency."
            )
        print(f"[4/4] handshake OK: {name} v{server_version} (mcp {mcp_version}), {n_tools} tools")
        print("\nPASS: the published wheel installs lock-free and speaks MCP.")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    main()
