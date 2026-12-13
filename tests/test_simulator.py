import csv
import datetime as dt
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pytest
from amm_poc.scenario import build_population, load_scenario
from amm_poc.simulator import simulate

DAYS = [dt.date(2026, 11, 18), dt.date(2026, 11, 25), dt.date(2026, 12, 8)]


def read_lines(out, date):
    return [json.loads(l) for l in (out / f"{date}.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.fixture(scope="module")
def sim(tmp_path_factory):
    root = tmp_path_factory.mktemp("raw")
    out = root / "reports" / "rede-alfa"
    cfg = load_scenario()
    stats = simulate(cfg, out, DAYS, validate=True)   # levanta erro se algum relatório violar o schema
    return cfg, out, root, stats


def test_generates_sessions(sim):
    _, _, _, stats = sim
    assert stats["sessions"] > 100 and stats["reports"] > stats["sessions"]


def test_only_consenting_viewers(sim):
    cfg, out, _, _ = sim
    ok = {v["viewer-id"] for v in build_population(cfg)["viewers"] if v["consent-ServiceUsageAnalytics"]}
    seen = {l["report"]["am-session-header"]["viewer-id"] for d in DAYS for l in read_lines(out, d)}
    assert seen and seen <= ok


def test_session_structure(sim):
    _, out, _, _ = sim
    by_report = defaultdict(list)
    for d in DAYS:
        for l in read_lines(out, d):
            by_report[l["report"]["am-session-header"]["session-reportId"]].append(l["report"])
    for reps in by_report.values():
        assert sum("am-session-initstatus" in r for r in reps) == 1          # só na 1ª entrega
        assert sum(r["am-session-header"]["session-state"] == "delivering" for r in reps) == 1   # entrega final
        assert len({r["am-session-header"]["session-handle"] for r in reps}) == 1


def test_signal_loss_visible(sim):
    _, out, root, _ = sim
    truth = {r["hour"]: int(r["viewer_minutes"]) for r in csv.DictReader(open(root / "_debug_truth_hourly.csv"))}
    assert truth["2026-11-25T20:00:00"] < 0.6 * truth["2026-11-18T20:00:00"]
    cnr = [(e["timestamp"], e["newvalue"]) for l in read_lines(out, DAYS[1]) for e in l["report"]["am-session-event"]
           if e["object"] == "phy-dttPol1CNR"]
    minute = lambda t: int(t[11:13]) * 60 + int(t[14:16])
    inside = [v for t, v in cnr if 1200 <= minute(t) < 1290]      # janela A01: 20:00 a 21:30
    outside = [v for t, v in cnr if not 1200 <= minute(t) < 1290]
    assert inside and outside and max(inside) < min(outside)


def test_internet_outage_delays_delivery(sim):
    cfg, out, _, _ = sim
    pop = build_population(cfg)
    hh_city = {h["device-receiverUUID"]: h["city"] for h in pop["households"]}
    curitiba = {v["viewer-id"] for v in pop["viewers"] if hh_city[v["receiver"]] == "Curitiba"}
    lines = [l for l in read_lines(out, DAYS[2]) if l["report"]["am-session-header"]["viewer-id"] in curitiba]
    offline = [e for l in lines for e in l["report"]["am-session-event"]
               if e["object"] == "device-hasInternetConnectivity" and e["newvalue"] is False]
    assert offline
    delayed = [l for l in lines if l["report"]["am-session-header"]["session-state"] != "delivering"
               and l["report"]["am-session-event"]
               and {int(e["timestamp"][11:13]) for e in l["report"]["am-session-event"]} <= {13, 14, 15}]
    assert delayed and all(l["receivedAt"][11:16] >= "16:30" for l in delayed)


def test_deterministic(sim, tmp_path):
    cfg, out, _, _ = sim
    out2 = tmp_path / "reports" / "rede-alfa"
    simulate(cfg, out2, [DAYS[0]])
    assert (out / f"{DAYS[0]}.jsonl").read_bytes() == (out2 / f"{DAYS[0]}.jsonl").read_bytes()
