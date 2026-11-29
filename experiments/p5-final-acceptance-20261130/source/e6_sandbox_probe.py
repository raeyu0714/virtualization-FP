#!/usr/bin/env python3
"""Safely probe whether Claude agents can run inside a private local sandbox."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

IMAGE = "python:3.12.8-slim@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0"
WHEELHOUSE = "/workspace/projects/agent-resource-sandbox/.goal/e4-independent-v1/artifacts/20261126T174707Z-637462/wheels"


def record(path: Path, event: str, **fields: object) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"timestamp": time.time(), "event": event, **fields}, sort_keys=True) + "\n")


def run_probe(log: Path, workspace: Path) -> dict[str, object]:
    cli = shutil.which("claude")
    if not cli:
        result = {"available": False, "reason": "Claude CLI is not installed"}
        record(log, "sandbox_probe", **result)
        return result

    # Only the executable and a private empty HOME enter the container. In
    # particular, OAuth stores, host homes, and environment credentials do not.
    command = [
        "sudo", "-n", "docker", "run", "--rm", "--network=none",
        "--user", "21001:21001", "--memory=512m", "--memory-swap=512m",
        "--cpus", "1", "--pids-limit", "64",
        "--mount", f"type=bind,src={workspace},dst=/workspace",
        "--mount", f"type=bind,src={cli},dst=/usr/local/bin/claude,readonly",
        "--mount", f"type=bind,src={WHEELHOUSE},dst=/wheelhouse,readonly",
        "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=64m",
        "--tmpfs", "/home/agent:rw,exec,nosuid,nodev,size=8m",
        "-e", "HOME=/home/agent", "-e", "PATH=/usr/local/bin:/usr/bin:/bin",
        IMAGE, "sh", "-ceu", "claude auth status",
    ]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    probe = {
        "available": True,
        "exit_code": result.returncode,
        "stdout": result.stdout[-2000:],
        "stderr": result.stderr[-2000:],
        "network": "none",
        "credential_mounts": [],
        "image": IMAGE,
        "resource_limits": {"memory": "512m", "cpus": 1, "pids": 64},
    }
    record(log, "sandbox_probe", **probe)
    return probe


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    log = args.output / "events.jsonl"
    workspace = args.output / "private-workspace"
    workspace.mkdir(mode=0o700)
    record(log, "run_started", mode="docker-private-agent-probe", credentials="none mounted or copied")
    probe = run_probe(log, workspace)
    summary = {
        "sandboxed_agent_run": False,
        "status": "blocked",
        "blocker": "The authenticated host OAuth session is intentionally not exposed to the container; with network disabled and no credential mount, the container cannot authenticate a Claude model agent.",
        "bwrap": "unavailable: unprivileged user namespace setup denied by host",
        "probe": probe,
        "next_safe_options": [
            "provide an approved short-lived credential injection broker that never reveals the token to the agent",
            "enable a host API broker with an allowlisted model endpoint and no filesystem credential exposure",
            "enable an approved rootless sandbox policy for bwrap/user namespaces",
        ],
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    record(log, "run_finished", **summary)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
