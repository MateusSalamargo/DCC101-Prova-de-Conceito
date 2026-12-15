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


# ---------------------------------------------------------------- dashboard
def test_dashboard_data_matches_pipeline_outputs(out):
    root, _, _, res = out
    dash = json.loads((root / "features" / "dashboard_data.json").read_text(encoding="utf-8"))
    assert len(dash["history"]) == len(res["hourly"])
    assert len(dash["future"]) == 24
    assert dash["evaluation"] == json.loads((root / "features" / "evaluation.json").read_text(encoding="utf-8"))
    det = res["detections"]
    flagged_hours = sum(o["hours"] for o in dash["occurrences"])
    assert flagged_hours == int(det["anomaly"].sum())
    assert dash["meta"]["last_hour"] == res["hourly"].index[-1].strftime("%Y-%m-%d %H:%M")
    # a previsão começa na hora seguinte à última observada
    assert dash["future"][0]["hour"][:13] == (res["hourly"].index[-1] + pd.Timedelta(hours=1)).strftime("%Y-%m-%d %H")


def test_new_reports_are_reflected(out, tmp_path):
    """Um dia novo de relatórios entra no eixo, desloca a previsão e não altera as métricas de detecção (sem rótulos)."""
    import copy
    import datetime as dt
    import shutil

    root, raw, reports, res = out
    cfg = load_scenario()
    ext = copy.deepcopy(cfg)
    ext["period"]["end"] = "2026-12-14"
    reps = tmp_path / "raw" / "reports" / "rede-alfa"
    shutil.copytree(reports, reps)
    shutil.copy(raw / "anomaly_labels.csv", tmp_path / "raw" / "anomaly_labels.csv")
    simulate(ext, tmp_path / "novo_dia", days=[dt.date(2026, 12, 14)])
    for f in (tmp_path / "novo_dia").glob("*.jsonl"):
        shutil.copy(f, reps / f.name)

    new = run(cfg, reps, tmp_path / "raw", tmp_path / "features", tmp_path / "models", validate=False)
    old_meta, new_meta = res["dashboard"]["meta"], new["dashboard"]["meta"]
    assert new_meta["end"] == "2026-12-14" and new_meta["total_days"] == old_meta["total_days"] + 1
    assert len(new["dashboard"]["history"]) == len(res["dashboard"]["history"]) + 24
    assert new_meta["forecast_start"] > old_meta["forecast_start"]
    key = "teste (fora da amostra)"
    assert new["evaluation"]["deteccao_por_hora"][key] == res["evaluation"]["deteccao_por_hora"][key]
