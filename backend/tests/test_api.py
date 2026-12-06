"""Comprehensive FastAPI integration tests and sample verification."""

import pytest
from fastapi.testclient import TestClient

from compiler.parser import DEFAULT_MAX_NESTING_DEPTH

from app.main import app
from app.samples import (
    CURATED_SAMPLES,
    get_all_samples,
    get_sample_by_id,
    get_samples_by_category,
)

client = TestClient(app)


def test_health_endpoint_contract() -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "engine": "NovaLang",
        "language": "LensC",
        "version": "0.1.0",
    }


def test_sample_registry_helpers_and_counts() -> None:
    all_samples = get_all_samples()
    assert len(all_samples) == 25
    assert len({s.id for s in all_samples}) == 25
    assert len(get_all_samples(valid=True)) == 15
    assert len(get_all_samples(valid=False)) == 10
    assert len(get_samples_by_category("lexical_error")) == 1
    assert len(get_samples_by_category("syntax_error")) == 2
    assert len(get_samples_by_category("semantic_error")) == 4
    assert len(get_samples_by_category("runtime_error")) == 3
    assert get_sample_by_id("hello-world") is not None
    assert get_sample_by_id("does-not-exist") is None


def test_list_and_get_samples_endpoints_and_filters() -> None:
    # Unfiltered list
    resp = client.get("/api/samples")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["total"] == 25
    assert len(payload["samples"]) == 25

    # Filter by valid=true / valid=false
    r_valid = client.get("/api/samples", params={"valid": "true"})
    assert r_valid.status_code == 200
    assert r_valid.json()["total"] == 15
    assert all(s["is_valid"] is True for s in r_valid.json()["samples"])

    r_invalid = client.get("/api/samples", params={"valid": "false"})
    assert r_invalid.status_code == 200
    assert r_invalid.json()["total"] == 10
    assert all(s["is_valid"] is False for s in r_invalid.json()["samples"])

    # Filter by category and difficulty
    r_sem = client.get("/api/samples", params={"category": "semantic_error"})
    assert r_sem.status_code == 200
    assert r_sem.json()["total"] == 4

    r_adv = client.get("/api/samples", params={"difficulty": "advanced"})
    assert r_adv.status_code == 200
    assert r_adv.json()["total"] >= 3
    assert all(s["difficulty"] == "advanced" for s in r_adv.json()["samples"])

    # Get single sample by ID
    r_one = client.get("/api/samples/integrated-demo")
    assert r_one.status_code == 200
    assert r_one.json()["id"] == "integrated-demo"

    # Unknown sample ID returns structured 404
    r_404 = client.get("/api/samples/non-existent-sample")
    assert r_404.status_code == 404
    detail = r_404.json()["detail"]
    assert detail["error"] == "SampleNotFound"
    assert detail["sample_id"] == "non-existent-sample"


def test_list_samples_does_not_compile_or_execute_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_if_compiled(*args: object, **kwargs: object) -> object:
        raise AssertionError("Listing or retrieving samples must never invoke CompilerPipeline")

    monkeypatch.setattr("app.main.CompilerPipeline.create_default", fail_if_compiled)
    assert client.get("/api/samples").status_code == 200
    assert client.get("/api/samples/runtime-infinite-loop").status_code == 200


@pytest.mark.parametrize("sample", CURATED_SAMPLES, ids=[s.id for s in CURATED_SAMPLES])
def test_every_curated_sample_matches_expected_outcomes(sample) -> None:
    resp = client.post(f"/api/samples/{sample.id}/run")
    assert resp.status_code == 200
    data = resp.json()

    actual_statuses = {p["phase"]: p["status"] for p in data["phases"]}
    expected_statuses = {k.value: v.value for k, v in sample.expected_phase_status.items()}
    assert actual_statuses == expected_statuses

    expected_failed = sample.expected_failed_phase.value if sample.expected_failed_phase else None
    assert data["failed_phase"] == expected_failed
    assert data["execution"]["status"] == sample.expected_execution_status

    if sample.is_valid:
        assert data["success"] is True
        assert data["diagnostics"] == []
        assert data["execution"]["output"] == sample.expected_stdout
        assert data["execution"]["exit_code"] == sample.expected_exit_code
        # Verify all 6 artifact payloads are serialized
        assert data["phases"][0]["data"]["token_count"] > 0
        assert data["phases"][1]["data"]["ast"]["node_type"] == "Program"
        assert data["phases"][2]["data"]["symbol_count"] >= 1
        assert data["phases"][3]["data"]["instruction_count"] >= 1
        assert "original_instructions" in data["phases"][4]["data"]
        assert "instructions" in data["phases"][4]["data"]
        assert "pass_history" in data["phases"][4]["data"]
        assert data["phases"][5]["data"]["instruction_count"] >= 1
    else:
        if sample.category == "runtime_error":
            assert data["success"] is True
            assert data["diagnostics"] == []
            assert data["execution"]["runtime_error"]["code"] == sample.expected_error_code
        else:
            assert data["success"] is False
            assert len(data["diagnostics"]) >= 1
            assert data["diagnostics"][0]["code"] == sample.expected_error_code


def test_run_sample_404_and_compile_validation_errors() -> None:
    r_missing = client.post("/api/samples/unknown-id/run")
    assert r_missing.status_code == 404
    assert r_missing.json()["detail"]["error"] == "SampleNotFound"

    # Malformed / out-of-range compile payload returns 422 validation error
    r_bad = client.post("/api/compile", json={"source": "int main() { return 0; }", "max_steps": 0})
    assert r_bad.status_code == 422

    # Run sample with optimization_enabled=False produces identical output for integrated-demo
    r_unopt = client.post(
        "/api/samples/integrated-demo/run",
        json={"execute": True, "optimization_enabled": False},
    )
    assert r_unopt.status_code == 200
    d_unopt = r_unopt.json()
    assert d_unopt["phases"][4]["data"]["enabled"] is False
    assert d_unopt["execution"]["output"] == "x = 10 sum = 12 5! = 120 half = 60.0\n"


def test_compile_api_handles_excessive_nesting_without_500() -> None:
    max_inner = DEFAULT_MAX_NESTING_DEPTH - 1

    # Close-to-limit valid programs succeed end-to-end and serialize AST cleanly via FastAPI
    valid_cases = [
        (f"int main() {{ int x = {'(' * max_inner}42{')' * max_inner}; return x; }}", 42),
        (f"int main() {{ {'{' * max_inner}int x = 7;{'}' * max_inner} return 7; }}", 7),
        (f"int main() {{ int x = {'-' * max_inner}5; return x; }}", 5 if max_inner % 2 == 0 else -5),
    ]
    for src, expected_exit in valid_cases:
        resp = client.post("/api/compile", json={"source": src, "execute": True})
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        assert body["execution"]["status"] == "completed"
        assert body["execution"]["exit_code"] == expected_exit

    # Deeply nested inputs (600 parens, 500 blocks, 150 unary) return structured SYN009 (never 500)
    excessive_cases = [
        f"int main() {{ int x = {'(' * 600}1{')' * 600}; return x; }}",
        f"int main() {{ {'{' * 500}int x = 1;{'}' * 500} return 0; }}",
        f"int main() {{ int x = {'-' * 150}1; return x; }}",
    ]
    for src in excessive_cases:
        resp = client.post("/api/compile", json={"source": src, "execute": True})
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is False
        assert body["failed_phase"] == "syntax"
        assert body["diagnostics"][0]["code"] == "SYN009"
        assert body["execution"]["status"] == "skipped"
        assert [p["status"] for p in body["phases"]] == [
            "passed",
            "failed",
            "skipped",
            "skipped",
            "skipped",
            "skipped",
        ]
