import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from amm_poc.scenario import build_population, load_scenario, period_days
from amm_poc.schema_gen import build_schema
from amm_poc.validate import load_validator, validate_report

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def validator():
    from jsonschema import Draft202012Validator, FormatChecker
    return Draft202012Validator(build_schema(), format_checker=FormatChecker())


@pytest.fixture()
def example():
    return json.loads((ROOT / "examples" / "example_report.json").read_text(encoding="utf-8"))


def test_schema_is_valid():
    from jsonschema import Draft202012Validator
    Draft202012Validator.check_schema(build_schema())


def test_example_valid(validator, example):
    assert validate_report(example, validator) == []


def test_header_required(validator, example):
    del example["am-session-header"]["session-handle"]
    assert validate_report(example, validator)


def test_event_wrong_category_pair(validator, example):
    example["am-session-event"][0]["category"] = "phyStatus"
    assert validate_report(example, validator)


def test_event_wrong_type(validator, example):
    example["am-session-event"][2]["newvalue"] = "alto"
    assert validate_report(example, validator)


def test_unknown_initstatus_key(validator, example):
    example["am-session-initstatus"]["foo-bar"] = 1
    assert validate_report(example, validator)


def test_broadcaster_attr_accepted(validator, example):
    example["am-session-initstatus"]["viewer-planoAssinatura"] = "premium"
    example["am-session-event"].append({"timestamp": "2026-11-16T20:00:00-03:00",
        "category": "viewerBroadcasterAttr", "object": "viewer-planoAssinatura", "newvalue": "basico"})
    assert validate_report(example, validator) == []


def test_scenario_and_population():
    cfg = load_scenario()
    assert len(period_days(cfg)) == 28
    pop = build_population(cfg)
    assert len(pop["viewers"]) == 120 and len(pop["households"]) == 60
    assert len({v["viewer-id"] for v in pop["viewers"]}) == 120
    assert pop == build_population(copy.deepcopy(cfg))   # determinístico


def test_single_broadcaster_model():
    from amm_poc.scenario import owner_service
    cfg = load_scenario()
    own = owner_service(cfg)
    assert own["id"] == cfg["broadcaster"] == cfg["campaign"]["broadcaster"]
    assert [s["id"] for s in cfg["services"] if s["role"] == "propria"] == [own["id"]]
    assert all("phy" not in s for s in cfg["services"] if s["role"] == "concorrente")
    assert all(a.get("service", own["id"]) == own["id"] for a in cfg["anomalies"])


def test_consent_in_population():
    cfg = load_scenario()
    viewers = build_population(cfg)["viewers"]
    consenting = sum(v["consent-ServiceUsageAnalytics"] for v in viewers)
    assert 0 < consenting < len(viewers)


def test_invalid_scenario_rejected():
    from amm_poc.scenario import check_scenario
    cfg = load_scenario()
    bad = copy.deepcopy(cfg)
    bad["anomalies"][1]["service"] = "rede-gama"   # anomalia em serviço de outra emissora
    with pytest.raises(ValueError):
        check_scenario(bad)
