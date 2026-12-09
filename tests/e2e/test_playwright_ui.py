"""Pytest wrapper that runs live-browser Playwright E2E UI tests against Uvicorn."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER_SCRIPT = Path(__file__).resolve().parent / "run_playwright_ui_tests.mjs"
PLAYWRIGHT_DIR = REPO_ROOT / "src" / "refast-client" / "node_modules" / "playwright"
STATIC_BUNDLE = REPO_ROOT / "src" / "refast" / "static" / "refast-client.js"


def _check_e2e_prerequisites() -> None:
    """Verify Node.js, Playwright, and compiled static assets are available.

    Skips cleanly in Python-only environments unless ``REFAST_REQUIRE_E2E=1`` is set,
    in which case missing prerequisites fail the test immediately so CI never
    silently skips browser coverage.
    """
    missing: list[str] = []
    if shutil.which("node") is None:
        missing.append("Node.js (`node`) on PATH")
    if not PLAYWRIGHT_DIR.is_dir():
        missing.append(f"Playwright package at {PLAYWRIGHT_DIR}")
    if not STATIC_BUNDLE.is_file():
        missing.append(f"compiled frontend bundle at {STATIC_BUNDLE}")

    if not missing:
        return

    detail = (
        "Live-browser Playwright E2E prerequisites missing: "
        + "; ".join(missing)
        + ". Run `uv sync` (with Node.js installed and without REFAST_SKIP_FRONTEND_BUILD) "
        + "or build `src/refast-client` before running E2E tests."
    )
    require_e2e = os.environ.get("REFAST_REQUIRE_E2E", "").strip().lower() in ("1", "true", "yes")
    if require_e2e:
        pytest.fail(detail)
    pytest.skip(detail)


def _find_free_port() -> int:
    """Bind an ephemeral localhost port and return its number."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        return int(sock.getsockname()[1])


def _wait_for_server(base_url: str, proc: subprocess.Popen[str], timeout: float = 20.0) -> None:
    """Poll the live Uvicorn server until it responds with HTTP 200 or fails."""
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            stdout, stderr = proc.communicate(timeout=5)
            raise RuntimeError(
                f"Uvicorn exited prematurely with code {proc.returncode}.\n"
                f"STDOUT:\n{stdout}\nSTDERR:\n{stderr}"
            )
        try:
            with urllib.request.urlopen(f"{base_url}/", timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
        time.sleep(0.2)
    raise TimeoutError(f"Timed out waiting for Uvicorn at {base_url} (last error: {last_error})")


def _terminate_process(proc: subprocess.Popen[str]) -> None:
    """Cleanly terminate a subprocess with a kill fallback."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


@pytest.mark.e2e
def test_playwright_live_browser_ui_suite() -> None:
    """Spawn a live Uvicorn Refast server and run all Chromium Playwright E2E scenarios."""
    _check_e2e_prerequisites()

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    env["REFAST_SKIP_FRONTEND_BUILD"] = "1"
    # Ensure repo root is on PYTHONPATH so `tests.e2e.demo_app:app` imports cleanly
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{REPO_ROOT}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else str(REPO_ROOT)
    )

    server_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "tests.e2e.demo_app:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--log-level",
        "warning",
    ]

    server_proc = subprocess.Popen(
        server_cmd,
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        _wait_for_server(base_url, server_proc)

        result = subprocess.run(
            ["node", str(RUNNER_SCRIPT), base_url],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)

        assert result.returncode == 0, (
            f"Playwright live-browser E2E suite failed with exit code {result.returncode}.\n"
            f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
    finally:
        _terminate_process(server_proc)
