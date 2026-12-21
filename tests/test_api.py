from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.tools import ToolContext


def context(tmp_path, rag=None):
    cars = pd.DataFrame({"make": ["bmw", "bmw", "audi"], "fuel_type": ["diesel", "petrol", "electric"],
                         "age_years": [1.5, 4.0, 2.2], "price": [30000, 20000, 40000], "mileage_km": [20000, 60000, 15000]})
    watch = pd.DataFrame({"model_key": ["BMW 3 SERIES"], "powertrain": ["combustion"], "defect_score": [0.7],
                          "retention_36m": [0.54], "watch": [True]})
    o = SimpleNamespace(cfg=SimpleNamespace(currency="EUR"), tables={"service_risk/watch_list": watch}, dir=tmp_path,
                        findings={m: ("intro", []) for m in ("residual_value", "service_risk", "insurance", "powertrain")})
    return ToolContext(o, cars, rag)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(lambda: context(tmp_path))) as c:
        yield c


def test_health_tools_and_docs(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["listings"] == 3 and "ask_documents" in h["tools"] and not h["document_search_loaded"]
    assert [t["function"]["name"] for t in client.get("/tools").json()] == h["tools"]
    paths = client.get("/openapi.json").json()["paths"]
    assert "topic" in paths["/tools/findings"]["post"]["requestBody"]["content"]["application/json"]["schema"]["properties"]


def test_tool_results(client):
    r = client.post("/tools/listing_stats", json={"makes": "bmw"})
    assert r.status_code == 200 and r.json()["median_asking_price"] == 25000 and "X-Tool-Seconds" in r.headers
    assert client.post("/tools/watch_list").json()["models"][0]["watch"] is True


def test_missing_and_invalid_fields_give_422(client):
    r = client.post("/tools/findings", json={"bad": 1})
    assert r.status_code == 422 and r.json()["missing_fields"] == ["topic"] and r.json()["invalid_fields"] == ["bad"]
    r = client.post("/tools/listing_stats", json={"makes": ["bwm"]})
    assert r.status_code == 422 and r.json()["invalid_fields"] == ["makes"] and "Close: bmw" in r.json()["error"]
    r = client.post("/tools/findings", content=b"not json")
    assert r.status_code == 422 and r.json()["invalid_fields"] == ["body"]
    assert client.post("/tools/set_dashboard", json={"current": {"makes": []}}).json()["invalid_fields"] == ["current"]


def test_set_dashboard_is_stateless(client):
    current = {"makes": ["bmw"], "fuel_types": [], "age_min": 0, "age_max": 5}
    r = client.post("/tools/set_dashboard", json={"fuel_types": ["diesel"], "current": current}).json()
    assert r["filters"] == {**current, "fuel_types": ["diesel"]} and r["listings_shown"] == 1
    assert client.post("/tools/set_dashboard", json={"fuel_types": ["diesel"]}).json()["filters"]["makes"] == []


def test_unavailable_gives_503(client, tmp_path):
    assert client.post("/tools/ask_documents", json={"question": "recall?"}).status_code == 503
    assert client.post("/tools/findings", json={"topic": "document_questions"}).status_code == 503  # stage not run here

    def down():
        raise ConnectionError("Ollama is not running")
    with TestClient(create_app(lambda: context(tmp_path, rag=down))) as c:
        r = c.post("/tools/ask_documents", json={"question": "recall?"})
        assert r.status_code == 503 and "Ollama" in r.json()["error"]


def test_body_must_be_an_object(client):
    r = client.post("/tools/listing_stats", json=["bmw"])
    assert r.status_code == 422 and r.json()["invalid_fields"] == ["body"]
