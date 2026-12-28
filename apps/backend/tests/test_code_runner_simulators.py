import os
import tempfile
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.code_runner import MAX_OUTPUT_BYTES, _subprocess_environment, detect_environment, run_code
from app.services.simulators import SIMULATORS, run_simulator

HEADERS = {"x-session-token": "test-token"}


def test_python_runner_success_timeout_output_limit_and_cleanup() -> None:
    before = set(Path(tempfile.gettempdir()).glob("yantu-code-*"))
    success = run_code("python", "print(input().strip().upper())", "hello\n", 2)
    assert success.status == "success"
    assert success.stdout.strip() == "HELLO"

    timeout = run_code("python", "while True:\n    pass", timeout_seconds=.2)
    assert timeout.status == "timeout"
    assert timeout.timed_out is True

    output = run_code("python", "print('x' * 2000000)", timeout_seconds=2)
    assert output.output_truncated is True
    assert len(output.stdout.encode("utf-8")) <= MAX_OUTPUT_BYTES
    after = set(Path(tempfile.gettempdir()).glob("yantu-code-*"))
    assert after == before


def test_runner_rejects_language_outside_whitelist() -> None:
    with pytest.raises(ValueError, match="白名单"):
        run_code("shell", "echo unsafe")


def test_runner_environment_does_not_forward_service_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("YANTU_DEEPSEEK_API_KEY", "secret")
    monkeypatch.setenv("YANTU_XFYUN_SPARK_API_KEY", "secret")
    environment = _subprocess_environment()
    assert "YANTU_DEEPSEEK_API_KEY" not in environment
    assert "YANTU_XFYUN_SPARK_API_KEY" not in environment


def test_c_and_cpp_toolchain_compile_and_run() -> None:
    before = set(Path(tempfile.gettempdir()).glob("yantu-code-*"))
    environment = detect_environment()
    if not environment["c"]["available"] or not environment["cpp"]["available"]:
        pytest.skip("Optional C/C++ toolchain is not installed")

    c_result = run_code(
        "c",
        '#include <stdio.h>\nint main(void){int a,b;scanf("%d%d",&a,&b);printf("%d\\n",a+b);return 0;}',
        "7 8\n",
        3,
    )
    assert c_result.status == "success"
    assert c_result.stdout.strip() == "15"

    cpp_result = run_code(
        "cpp",
        '#include <algorithm>\n#include <iostream>\n#include <vector>\nint main(){std::vector<int> v{3,1,2};std::sort(v.begin(),v.end());for(int x:v)std::cout<<x;}',
        timeout_seconds=3,
    )
    assert cpp_result.status == "success"
    assert cpp_result.stdout == "123"
    after = set(Path(tempfile.gettempdir()).glob("yantu-code-*"))
    assert after == before


def test_code_lab_run_and_test_submission_are_recorded() -> None:
    with TestClient(app) as client:
        labs = client.get("/api/v1/code-labs", headers=HEADERS).json()
        assert len(labs) >= 8
        source = "import sys\nvalues = list(map(int, sys.stdin.read().split()))\nprint(*sorted(values[1:1 + values[0]]))\n"
        run = client.post("/api/v1/code/run", headers=HEADERS, json={
            "language": "python", "source": source, "stdin": "3\n3 1 2\n", "lab_id": labs[0]["id"],
        })
        assert run.status_code == 200
        assert run.json()["stdout"].strip() == "1 2 3"
        assert run.json()["submission_id"]
        submit = client.post("/api/v1/code/submit", headers=HEADERS, json={
            "lab_id": labs[0]["id"], "language": "python", "source": source,
        })
        assert submit.status_code == 200
        assert submit.json()["passed"] == submit.json()["total"]


def test_all_eight_simulators_produce_visible_steps() -> None:
    inputs = {
        "quick_sort": {"values": [5, 2, 8, 1]},
        "merge_sort": {"values": [5, 2, 8, 1]},
        "bfs": {"graph": {"A": ["B", "C"], "B": ["D"], "C": [], "D": []}, "start": "A"},
        "dijkstra": {"graph": {"A": [["B", 2], ["C", 5]], "B": [["C", 1]], "C": []}, "start": "A"},
        "round_robin": {"bursts": [5, 3, 4], "quantum": 2},
        "lru": {"reference": [1, 2, 3, 1, 4, 2], "frames": 3},
        "cache_mapping": {"addresses": [0, 4, 16, 20], "block_size": 4, "sets": 4},
        "tcp_handshake": {},
    }
    assert len(SIMULATORS) == 8
    for simulator_type, parameters in inputs.items():
        result = run_simulator(simulator_type, parameters)
        assert result["steps"]
        assert result["pseudocode"]
