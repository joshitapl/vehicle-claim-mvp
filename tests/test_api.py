"""
Basic API tests. Uses pytest + Flask's test client.
DB and AI calls are mocked so tests run without a live MySQL/Gemini connection —
run `pytest` after `pip install -r requirements.txt`.

For a true integration test against a real MySQL instance, set env vars and
run tests/test_integration.py (not included in this MVP) against a test DB.
"""
import io
import json
import sys
import os
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json()["status"] == "ok"


def test_index_page_loads(client):
    res = client.get("/")
    assert res.status_code == 200


def test_upload_missing_fields(client):
    res = client.post("/api/claims/upload", data={}, content_type="multipart/form-data")
    assert res.status_code == 400
    body = res.get_json()
    assert "error" in body


def _fake_jpeg_bytes():
    # Minimal valid JPEG magic bytes header, enough to pass signature check.
    return b"\xff\xd8\xff\xe0" + b"\x00" * 100


@patch("app.execute")
@patch("app.ai_service.analyze_damage")
@patch("app.fraud_service.find_duplicate")
@patch("app.fraud_service.analyze_metadata")
@patch("app.fraud_service.compute_hashes")
def test_upload_success_flow(mock_hashes, mock_meta, mock_dup, mock_ai, mock_execute, client):
    mock_hashes.return_value = ("fakesha256", "fakephash")
    mock_dup.return_value = (None, None)
    mock_meta.return_value = {"exif": {}, "flags": []}
    mock_ai.return_value = {
        "vehicle_visible": True,
        "damaged_parts": [
            {"part_name": "Front Bumper", "severity": "moderate", "description": "Dent", "confidence": 88}
        ],
        "overall_confidence": 90,
        "notes": "clear image",
    }
    # execute() is called many times (inserts + lookups); return a lastrowid-like value.
    mock_execute.side_effect = lambda *a, **kw: 1

    data = {
        "policy_number": "POL-2024-0001",
        "claimant_name": "Test User",
        "vehicle_reg_number": "TN01AB1234",
        "image": (io.BytesIO(_fake_jpeg_bytes()), "damage.jpg"),
    }
    res = client.post("/api/claims/upload", data=data, content_type="multipart/form-data")
    assert res.status_code == 201
    body = res.get_json()
    assert body["decision"] in ("APPROVE", "REVIEW", "REJECT")
    assert body["total_estimated_cost"] > 0


def test_upload_invalid_file_type(client):
    data = {
        "policy_number": "POL-2024-0001",
        "claimant_name": "Test User",
        "vehicle_reg_number": "TN01AB1234",
        "image": (io.BytesIO(b"not an image"), "damage.txt"),
    }
    res = client.post("/api/claims/upload", data=data, content_type="multipart/form-data")
    assert res.status_code == 400


def test_pricing_service_lookup():
    from services import pricing_service
    with patch("services.pricing_service.execute") as mock_exec:
        mock_exec.return_value = {"min_cost": 100, "max_cost": 300}
        cost = pricing_service.estimate_part_cost("Hood", "moderate")
        assert cost == 200.0


def test_decision_logic_fraud_reject():
    from services import decision_service
    decision = decision_service.recommend_decision(
        confidence_score=90, fraud_score=75, total_cost=200, vehicle_visible=True
    )
    assert decision == "REJECT"


def test_decision_logic_approve():
    from services import decision_service
    decision = decision_service.recommend_decision(
        confidence_score=85, fraud_score=5, total_cost=300, vehicle_visible=True
    )
    assert decision == "APPROVE"
