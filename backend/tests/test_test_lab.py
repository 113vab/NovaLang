"""Automated tests for the Integrated Six-Phase Compiler Test Lab service and endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_list_test_lab_suites_metadata_and_counts() -> None:
    resp = client.get("/api/test-lab/suites")
    assert resp.status_code == 200
    data = resp.json()

    assert data["total_suites"] == 7
    assert data["total_tests"] >= 60
    suite_ids = [s["id"] for s in data["suites"]]
    assert suite_ids == [
        "suite-lexical",
        "suite-syntax",
        "suite-semantic",
        "suite-ir",
        "suite-optimization",
        "suite-codegen-vm",
        "suite-integration",
    ]
    assert sum(s["test_count"] for s in data["suites"]) == data["total_tests"]


def test_run_all_test_lab_suites_end_to_end() -> None:
    resp = client.post("/api/test-lab/run", json={})
    assert resp.status_code == 200
    data = resp.json()

    assert data["success"] is True, f"Failing tests: {[r for r in data['results'] if r['status'] != 'passed']}"
    assert data["failed"] == 0
    assert data["passed"] == data["total"]
    assert data["total"] >= 60
    assert len(data["suite_summaries"]) == 7
    assert all(s["failed"] == 0 and s["passed"] == s["total"] for s in data["suite_summaries"])

    # Verify both cross-phase valid execution outputs and phase-gating diagnostics exist
    by_id = {r["id"]: r for r in data["results"]}
    assert by_id["int-showcase"]["output"] == "x = 10 sum = 12 5! = 120 half = 60.0\n"
    assert by_id["int-factorial"]["exit_code"] == 120
    assert by_id["int-gate-lexical"]["diagnostic_code"] == "LEX001"
    assert by_id["int-gate-syntax"]["diagnostic_code"] == "SYN001"
    assert by_id["int-gate-semantic"]["diagnostic_code"] == "SEM003"
    assert by_id["int-gate-nesting"]["diagnostic_code"] == "SYN009"


def test_run_selected_suite_and_unknown_target_404() -> None:
    resp = client.post("/api/test-lab/run", json={"suite_ids": ["suite-optimization"]})
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["total"] == 7
    assert len(data["suite_summaries"]) == 1
    assert data["suite_summaries"][0]["suite_id"] == "suite-optimization"
    assert all(r["suite_id"] == "suite-optimization" for r in data["results"])

    r_bad_suite = client.post("/api/test-lab/run", json={"suite_ids": ["suite-missing"]})
    assert r_bad_suite.status_code == 404
    assert r_bad_suite.json()["detail"]["error"] == "TestTargetNotFound"

    r_bad_test = client.post("/api/test-lab/run", json={"test_ids": ["unknown-case"]})
    assert r_bad_test.status_code == 404
    assert r_bad_test.json()["detail"]["error"] == "TestTargetNotFound"
