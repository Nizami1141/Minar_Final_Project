"""Unit tests for the AI feature: validator rules, fallback behaviour and request validation.
Run from the backend folder:  .venv\\Scripts\\python -m pytest -q
No database or API key needed: the repository and the model are replaced by fakes."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain import AreaFacts, AssetFact, BBox, DistrictFact, RiskLevel, Summary, ZoneFact  # noqa: E402
from services.analysis_service import AnalysisService  # noqa: E402
from services.output_validator import OutputValidator, ValidationFailed  # noqa: E402
from services.repository import HazardRepository, RepositoryUnavailable  # noqa: E402
from services.summarizers import RiskSummarizer, RuleBasedSummarizer, baseline_risk  # noqa: E402

BOX = BBox(47.0, 39.55, 47.2, 39.7)


def make_facts(zones=True) -> AreaFacts:
    z = [
        ZoneFact(5, "Minefield H1", "Fuzuli", RiskLevel.CRITICAL, 0.98, "confirmed", 0.78),
        ZoneFact(16, "Fuzuli suspected area 1", "Fuzuli", RiskLevel.HIGH, 0.75, "suspected", 0.413),
        ZoneFact(3, "Fuzuli Int. Airport Sector", "Fuzuli", RiskLevel.LOW, 0.05, "cleared", 0.0),
    ] if zones else []
    return AreaFacts(
        bbox=BOX, zones=z, zone_count_total=len(z),
        districts=[DistrictFact("Fuzuli", 85.0, "Chestnut / Semi-arid", "Foothills / Steppe", 15.2)],
        assets=[AssetFact("R31 (Shusha - Fuzuli)", "highway", 4)],
    )


GOOD = {
    "risk_level": "CRITICAL",
    "summary": "This area is critical risk because Minefield H1 is a confirmed zone with a risk score of 0.98. "
               "Fuzuli has 85 UXO per km² and the R31 road runs nearby, so survey Minefield H1 first.",
    "priority_zone_ids": [5, 16],
}


def raw(**overrides):
    return json.dumps({**GOOD, **overrides})


# ---------------- OutputValidator ----------------

def test_valid_reply_passes():
    s = OutputValidator().validate(raw(), make_facts(), RiskLevel.CRITICAL)
    assert s.risk_level is RiskLevel.CRITICAL and s.priority_zone_ids == [5, 16] and s.source == "gemini"


def test_code_fenced_json_is_accepted():
    s = OutputValidator().validate("```json\n" + raw() + "\n```", make_facts(), RiskLevel.CRITICAL)
    assert s.risk_level is RiskLevel.CRITICAL


@pytest.mark.parametrize("reply, expected", [
    ("not json at all", "not valid JSON"),
    ("[1, 2]", "not a JSON object"),
    (raw(risk_level="EXTREME"), "risk_level not one of"),
    (raw(summary="Too short."), "minimum"),
    (raw(summary="word " * 90), "maximum"),
    (raw(priority_zone_ids=[999]), "not among the open zones"),
    (raw(priority_zone_ids=[3]), "not among the open zones"),          # cleared zone may not be prioritised
    (raw(priority_zone_ids=[5, 16, 5, 16]), "more than 3"),
    (raw(priority_zone_ids="5"), "list of integers"),
    (raw(risk_level="LOW"), "more than one step away"),
    (json.dumps({"risk_level": "HIGH", "summary": GOOD["summary"]}), "missing keys"),
    (raw(confidence=0.9), "unexpected keys"),
])
def test_invalid_replies_are_rejected(reply, expected):
    with pytest.raises(ValidationFailed) as exc:
        OutputValidator().validate(reply, make_facts(), RiskLevel.CRITICAL)
    assert any(expected in e for e in exc.value.errors), exc.value.errors


def test_unsupported_data_source_claim_is_rejected():
    summary = GOOD["summary"] + " L-band SAR interferometry confirms subsurface disturbance."
    with pytest.raises(ValidationFailed) as exc:
        OutputValidator().validate(raw(summary=summary), make_facts(), RiskLevel.CRITICAL)
    assert any("unsupported claim" in e for e in exc.value.errors)


def test_invented_number_is_rejected():
    summary = GOOD["summary"].replace("85 UXO", "430 UXO")
    with pytest.raises(ValidationFailed) as exc:
        OutputValidator().validate(raw(summary=summary), make_facts(), RiskLevel.CRITICAL)
    assert any("430" in e for e in exc.value.errors)


def test_score_written_as_percent_is_allowed():
    summary = GOOD["summary"].replace("risk score of 0.98", "risk score of 98%")
    OutputValidator().validate(raw(summary=summary), make_facts(), RiskLevel.CRITICAL)


# ---------------- baseline + rule-based fallback ----------------

def test_baseline_uses_highest_open_zone_and_density():
    assert baseline_risk(make_facts()) is RiskLevel.CRITICAL
    assert baseline_risk(make_facts(zones=False)) is RiskLevel.HIGH  # density 85 -> HIGH


def test_rule_based_summary_never_prioritises_cleared_zones():
    s = RuleBasedSummarizer().summarize(make_facts())
    assert s.source == "rule_based" and 3 not in s.priority_zone_ids and s.priority_zone_ids[0] == 5


# ---------------- AnalysisService ----------------

class FakeRepo(HazardRepository):
    def __init__(self, facts=None, fail=False):
        self.facts, self.fail, self.saved = facts or make_facts(), fail, []

    def area_facts(self, bbox):
        if self.fail:
            raise RepositoryUnavailable("down")
        return self.facts

    def save_analysis(self, **kwargs):
        self.saved.append(kwargs)
        return len(self.saved)


class FakeModel(RiskSummarizer):
    name = "fake-model"

    def __init__(self, reply=None, error=None):
        self.reply, self.error = reply, error

    def summarize(self, facts):
        if self.error:
            raise self.error
        return self.reply


def test_valid_model_reply_is_used_and_logged():
    repo = FakeRepo()
    r = AnalysisService(repo, FakeModel(raw())).analyze_area(BOX)
    assert r.status == "ok" and r.summary.source == "gemini"
    assert repo.saved[0]["status"] == "ok" and repo.saved[0]["validation_errors"] == []


def test_invalid_reply_falls_back_and_logs_reasons():
    repo = FakeRepo()
    r = AnalysisService(repo, FakeModel(raw(risk_level="EXTREME"))).analyze_area(BOX)
    assert r.status == "fallback" and r.summary.source == "rule_based"
    assert repo.saved[0]["status"] == "fallback" and repo.saved[0]["validation_errors"]


def test_timeout_falls_back():
    r = AnalysisService(FakeRepo(), FakeModel(error=TimeoutError("30 s"))).analyze_area(BOX)
    assert r.status == "fallback" and "TimeoutError" in r.validation_errors[0]


def test_missing_model_falls_back():
    r = AnalysisService(FakeRepo(), None).analyze_area(BOX)
    assert r.status == "fallback" and r.summary.risk_level is RiskLevel.CRITICAL


def test_database_down_raises():
    with pytest.raises(RepositoryUnavailable):
        AnalysisService(FakeRepo(fail=True), FakeModel(raw())).analyze_area(BOX)


def test_trusted_summary_skips_validator():
    trusted = Summary(RiskLevel.HIGH, "x", [], "rule_based")
    r = AnalysisService(FakeRepo(), FakeModel(trusted)).analyze_area(BOX)
    assert r.status == "ok" and r.summary is trusted


# ---------------- HTTP layer ----------------

@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient

    import api.analyze_routes as routes
    import main

    monkeypatch.setattr(routes, "get_service", lambda: AnalysisService(FakeRepo(), FakeModel(raw())))
    return TestClient(main.app)


def test_api_returns_summary_and_zones(client):
    res = client.post("/api/analyze", json={"bbox": {"west": 47.0, "south": 39.55, "east": 47.2, "north": 39.7}})
    body = res.json()
    assert res.status_code == 200 and body["risk_level"] == "CRITICAL" and body["status"] == "ok"
    assert {z["id"] for z in body["zones"]} == {5, 16, 3}


@pytest.mark.parametrize("bbox", [
    {"west": 47.2, "south": 39.55, "east": 47.0, "north": 39.7},   # west > east
    {"west": 45.0, "south": 39.0, "east": 47.5, "north": 40.5},    # far larger than 2,500 km²
    {"west": 47.0, "south": 95.0, "east": 47.2, "north": 96.0},    # latitude out of range
])
def test_api_rejects_bad_bbox(client, bbox):
    assert client.post("/api/analyze", json={"bbox": bbox}).status_code == 422


def test_api_returns_503_when_database_down(client, monkeypatch):
    import api.analyze_routes as routes

    monkeypatch.setattr(routes, "get_service", lambda: AnalysisService(FakeRepo(fail=True), None))
    res = client.post("/api/analyze", json={"bbox": {"west": 47.0, "south": 39.55, "east": 47.2, "north": 39.7}})
    assert res.status_code == 503
