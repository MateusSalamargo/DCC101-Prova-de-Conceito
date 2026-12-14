import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd
import pytest
from amm_poc.pipeline import read_reports, run
from amm_poc.scenario import load_scenario
from amm_poc.simulator import simulate


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    root = tmp_path_factory.mktemp("poc")
    raw, reports = root / "raw", root / "raw" / "reports" / "rede-alfa"
    cfg = load_scenario()
    simulate(cfg, reports)                       # período completo, gera também rótulos e verdade de depuração
    res = run(cfg, reports, raw, root / "features", root / "models", validate=False)
    return root, raw, reports, res


def test_outputs_exist(out):
    root, *_ = out
    for f in ["features/hourly_audience.csv", "features/predictions.csv", "features/anomalies.csv",
              "features/evaluation.json", "features/audiencia_prevista.png", "models/audience_model.joblib"]:
        assert (root / f).exists(), f


def test_audience_reconstructed_from_reports(out):
    _, raw, _, res = out
    truth = {r["hour"]: int(r["viewer_minutes"]) / 60 for r in csv.DictReader(open(raw / "_debug_truth_hourly.csv"))}
    t = pd.Series(truth)
    t.index = pd.to_datetime(t.index)
    a = res["hourly"]["audience"]
    assert abs(a - t.reindex(a.index)).sum() / t.sum() < 0.03     # reconstrução a partir dos eventos ~ audiência real


def test_regression_not_worse_than_baseline(out):
    ev = out[3]["evaluation"]["erro_previsao"]["teste (fora da amostra)"]
    assert ev["regressao"]["mae"] <= 1.05 * ev["baseline_sazonal"]["mae"]


def test_all_anomalies_detected_with_right_origin(out):
    per = {a["id"]: a for a in out[3]["evaluation"]["por_anomalia"]}
    assert set(per) == {"A01", "A02", "A03", "A04", "A05"}
    for a in per.values():
        assert a["detectada"] and a["origem_correta"], a


def test_invalid_report_is_rejected(out, tmp_path):
    *_, reports, _ = out
    lines = (reports / "2026-11-18.jsonl").read_text(encoding="utf-8").splitlines()[:3]
    bad = json.loads(lines[0])
    bad["report"]["am-session-header"]["session-state"] = "inventado"
    (tmp_path / "x.jsonl").write_text("\n".join([json.dumps(bad), lines[1], lines[2]]), encoding="utf-8")
    good, rejected = read_reports(tmp_path, validate=True)
    assert len(good) == 2 and len(rejected) == 1
