import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("p43_adapter", ROOT / "p43_workload_adapter_20261129.py")
adapter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(adapter)


def result(rc, stderr):
    return subprocess.CompletedProcess(["docker", "inspect", "worker"], rc, "", stderr)


def test_recognizes_actual_lowercase_docker_no_such_object():
    assert adapter.container_absent_result(result(1, "error: no such object: worker\n"))


def test_recognizes_uppercase_docker_missing_container():
    assert adapter.container_absent_result(result(1, "Error: No such container: worker\n"))


def test_success_means_container_is_present():
    assert not adapter.container_absent_result(result(0, "[]\n"))


def test_permission_and_daemon_failures_fail_closed():
    assert not adapter.container_absent_result(result(1, "permission denied while connecting to docker API"))
    assert not adapter.container_absent_result(result(1, "Cannot connect to the Docker daemon"))
