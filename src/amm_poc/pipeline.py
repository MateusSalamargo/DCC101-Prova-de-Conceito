"""Pipeline: relatórios AMM -> audiência por hora -> previsão 24 h à frente -> anomalias.

1. Ingestão: lê os .jsonl do coletor e valida cada relatório contra o schema.
2. Audiência: reconstrói os espectadores simultâneos médios por hora a partir dos eventos do player
   (playing/stopped) e extrai sinais técnicos por hora (CNR, potência, bitrate, conectividade, atraso de entrega).
3. Modelos: baseline sazonal (média por dia da semana e hora) e regressão Ridge (hora, dia da semana, audiência
   de 24 h e de 168 h antes). O treino se limpa sozinho (horas muito fora do padrão são descartadas), sem usar rótulos.
4. Detecção: avaliação "walk-forward" dia a dia; hora anômala = desvio forte da previsão, dois desvios moderados seguidos
   OU sinal técnico fora do normal (CNR, bitrate, atraso de entrega, queda de internet).
5. Avaliação: compara com anomaly_labels.csv (usado apenas aqui, nunca no treino).
"""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

from .dashboard_data import build_dashboard_data
from .scenario import ROOT, load_scenario
from .validate import load_validator

RAW, FEAT, MODELS = ROOT / "data" / "raw", ROOT / "data" / "features", ROOT / "data" / "models"
TZ = "America/Sao_Paulo"
ALPHA = 1.0          # regularização da regressão
K_AUDIENCE = 3.0     # desvio forte: uma hora com |z| acima disso já é anômala
K_PAIR = 2.0         # desvio moderado: |z| acima disso por 2 horas seguidas, com o mesmo sinal, também é anômalo
K_TECH = 6.0         # limite dos sinais técnicos (em "sigmas" robustos)
TECH = {  # coluna -> (direção, piso do sigma)
    "cnr_mean": ("low", 0.5), "bitrate_mean": ("low", 100.0), "delivery_delay_mean_s": ("high", 60.0),
}


# ---------------------------------------------------------------- 1. ingestão
def read_reports(reports_dir: Path, validate: bool = True):
    validator = load_validator() if validate else None
    good, bad = [], []
    for f in sorted(Path(reports_dir).glob("*.jsonl")):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            env = json.loads(line)
            if validator is not None:
                errs = list(validator.iter_errors(env["report"]))
                if errs:
                    bad.append((f.name, n, errs[0].message[:120]))
                    continue
            good.append(env)
    return good, bad


def _local(iso) -> pd.Series:
    return pd.to_datetime(pd.Series(list(iso)), utc=True).dt.tz_convert(TZ).dt.tz_localize(None)


def _events_frame(envs):
    rows, finish = [], {}
    for env in envs:
        rep = env["report"]
        h = rep["am-session-header"]
        finish[h["session-reportId"]] = h["session-finishTime"]
        for e in rep["am-session-event"]:
            rows.append((h["session-reportId"], e["timestamp"], e["category"], e["object"], e["newvalue"]))
    ev = pd.DataFrame(rows, columns=["session", "timestamp", "category", "object", "newvalue"])
    ev["ts"] = _local(ev["timestamp"])
    ids = list(finish)
    fin = pd.Series(_local(finish[i] for i in ids).to_numpy(), index=ids)
    return ev, fin


# ---------------------------------------------------------------- 2. audiência e sinais técnicos
def _audience(ev, finish, index) -> pd.Series:
    secs = dict.fromkeys(index, 0.0)

    def add(a, b):
        h = a.floor("h")
        while h < b:
            nxt = h + pd.Timedelta(hours=1)
            if h in secs:
                secs[h] += (min(b, nxt) - max(a, h)).total_seconds()
            h = nxt

    pm = ev[ev["object"] == "TV30AoP-pmplayer"].sort_values(["session", "ts"])
    for sid, g in pm.groupby("session"):
        opened = None
        for ts, val in zip(g["ts"], g["newvalue"]):
            if val["state"] == "playing" and opened is None:
                opened = ts
            elif val["state"] == "stopped" and opened is not None:
                add(opened, ts)
                opened = None
        if opened is not None:                              # sessão terminou com o player ativo
            add(opened, finish[sid] + pd.Timedelta(seconds=1))
    return pd.Series(secs).sort_index() / 3600.0


def _delivery_delay(envs) -> pd.Series:
    rows = [(max(e["timestamp"] for e in env["report"]["am-session-event"]), env["receivedAt"])
            for env in envs if env["report"]["am-session-event"]]
    d = pd.DataFrame(rows, columns=["last", "received"])
    sched = _local(d["last"]).dt.floor("h") + pd.Timedelta(hours=1)   # hora em que a entrega estava prevista
    delay = (_local(d["received"]) - sched).dt.total_seconds().clip(lower=0)
    return delay.groupby(sched).mean()


def observed_index(ev: pd.DataFrame) -> pd.DatetimeIndex:
    """Eixo horário coberto pelos relatórios: do início do 1º dia até a última hora com eventos.
    Relatórios de dias novos ampliam o eixo sozinhos (o período do cenário só vale para a simulação)."""
    return pd.date_range(ev["ts"].min().floor("D"), ev["ts"].max().floor("h"), freq="h")


def hourly_table(envs, cfg=None) -> pd.DataFrame:
    ev, finish = _events_frame(envs)
    index = observed_index(ev)
    hour = ev["ts"].dt.floor("h")
    is_pm = ev["object"] == "TV30AoP-pmplayer"
    pm_play = ev[is_pm & ev["newvalue"].map(lambda v: isinstance(v, dict) and v.get("state") == "playing")]

    def mean_of(mask_obj):
        sel = ev[ev["object"] == mask_obj]
        return sel["newvalue"].astype(float).groupby(hour[sel.index]).mean()

    off = ev[(ev["object"] == "device-hasInternetConnectivity") & (ev["newvalue"] == False)]  # noqa: E712
    t = pd.DataFrame(index=index)
    t["audience"] = _audience(ev, finish, index)
    t["cnr_mean"] = mean_of("phy-dttPol1CNR")
    t["power_mean"] = mean_of("phy-dttPol1Power")
    t["bitrate_mean"] = pm_play["newvalue"].map(lambda v: v.get("videoAvgBitrate")).astype(float).groupby(hour[pm_play.index]).mean()
    t["offline_events"] = off.groupby(hour[off.index]).size()
    t["offline_events"] = t["offline_events"].fillna(0)
    t["delivery_delay_mean_s"] = _delivery_delay(envs)
    return t


# ---------------------------------------------------------------- 3. modelos
def make_X(idx, clean: pd.Series) -> pd.DataFrame:
    X = pd.DataFrame(index=idx)
    for h in range(24):
        X[f"h{h}"] = (idx.hour == h).astype(float)
    for d in range(7):
        X[f"d{d}"] = (idx.dayofweek == d).astype(float)
    X["lag24"] = clean.reindex(idx - pd.Timedelta(hours=24)).to_numpy()
    X["lag168"] = clean.reindex(idx - pd.Timedelta(hours=168)).to_numpy()
    return X


def _z(y, p, noise):
    """Resíduo padronizado. O ruído da audiência cresce com o nível: variância = a + b * previsto (estimada no treino)."""
    return (y - p) / np.sqrt(noise["a"] + noise["b"] * p) / noise["sigma"]


def _fit_noise(y, p, keep):
    b, a = np.polyfit(p[keep], (y - p)[keep] ** 2, 1)
    noise = {"a": max(float(a), 0.5), "b": max(float(b), 0.2), "sigma": 1.0}
    z = _z(y, p, noise)
    noise["sigma"] = float(1.4826 * np.median(np.abs(z[keep] - np.median(z[keep]))))
    return noise


def fit_regression(aud: pd.Series, train_idx, k: float, iters: int = 4):
    """Ridge com autolimpeza: descarta (e substitui nos lags) as horas muito fora do previsto. Não usa rótulos."""
    clean, drop = aud.copy(), pd.Series(False, index=train_idx)
    for _ in range(iters):
        X, y = make_X(train_idx, clean), aud[train_idx].to_numpy()
        keep = ~drop.to_numpy()
        model = Ridge(alpha=ALPHA).fit(X[keep], y[keep])
        p = np.maximum(model.predict(X), 0)
        noise = _fit_noise(y, p, keep)
        mask = np.abs(_z(y, p, noise)) > k
        drop = pd.Series(mask, index=train_idx)
        clean.loc[train_idx[mask]] = p[mask]
    return model, list(X.columns), noise, clean


def baseline_table(clean: pd.Series, train_end) -> pd.Series:
    tr = clean[:train_end]
    return tr.groupby([tr.index.dayofweek, tr.index.hour]).mean()


def walk_forward(aud, model, cols, noise, k, first_day, last_day, baseline, return_clean=False):
    """Prevê cada dia com 24 h de antecedência usando só o que já foi observado (horas anômalas entram como previstas)."""
    clean = aud.copy()
    out = pd.DataFrame(index=aud.index, columns=["pred_regression", "pred_baseline", "z"], dtype=float)
    for day in pd.date_range(first_day, last_day, freq="D"):
        idx = pd.date_range(day, periods=24, freq="h")
        idx = idx[idx.isin(aud.index)]                      # o último dia pode estar incompleto
        if not len(idx):
            continue
        p = np.maximum(model.predict(make_X(idx, clean)[cols]), 0)
        z = _z(aud[idx].to_numpy(), p, noise)
        out.loc[idx, "pred_regression"] = p
        out.loc[idx, "z"] = z
        out.loc[idx, "pred_baseline"] = [baseline.get((i.dayofweek, i.hour), np.nan) for i in idx]
        mask = np.abs(z) > k
        clean.loc[idx[mask]] = p[mask]
    return (out, clean) if return_clean else out


def forecast_next(clean: pd.Series, model, cols, baseline, hours: int = 24) -> pd.DataFrame:
    """Previsão das `hours` horas seguintes à última hora observada (lags vêm da série já observada)."""
    idx = pd.date_range(clean.index[-1] + pd.Timedelta(hours=1), periods=hours, freq="h")
    ext = pd.concat([clean, pd.Series(np.nan, index=idx)])
    p = np.maximum(model.predict(make_X(idx, ext)[cols]), 0)
    return pd.DataFrame({"pred_regression": p,
                         "pred_baseline": [baseline.get((i.dayofweek, i.hour), np.nan) for i in idx]}, index=idx)


def tech_thresholds(hourly: pd.DataFrame, train_idx) -> dict:
    th = {}
    for col, (direction, floor) in TECH.items():
        x = hourly.loc[train_idx, col].dropna()
        med = float(x.median())
        sigma = max(1.4826 * float((x - med).abs().median()), floor)
        th[col] = {"direction": direction, "limit": med - K_TECH * sigma if direction == "low" else med + K_TECH * sigma,
                   "median": med, "sigma": sigma}
    return th


# ---------------------------------------------------------------- 4. detecção
def detect(result: pd.DataFrame, hourly: pd.DataFrame, th: dict, k: float) -> pd.DataFrame:
    r = result.join(hourly).dropna(subset=["pred_regression"]).copy()
    mod, sign = r["z"].abs() > K_PAIR, np.sign(r["z"])
    pair = mod & ((mod.shift(1, fill_value=False) & (sign == sign.shift(1))) | (mod.shift(-1, fill_value=False) & (sign == sign.shift(-1))))
    r["flag_audience"] = (r["z"].abs() > k) | pair
    reasons = pd.DataFrame(index=r.index)
    reasons["audiencia_queda"] = r["flag_audience"] & (r["z"] < 0)
    reasons["audiencia_pico"] = r["flag_audience"] & (r["z"] > 0)
    for col, t in th.items():
        name = {"cnr_mean": "sinal_fraco", "bitrate_mean": "bitrate_baixo", "delivery_delay_mean_s": "entrega_atrasada"}[col]
        reasons[name] = (r[col] < t["limit"]) if t["direction"] == "low" else (r[col] > t["limit"])
    reasons["sem_internet"] = r["offline_events"] > 0
    tech_cols = ["sinal_fraco", "bitrate_baixo", "entrega_atrasada", "sem_internet"]
    r["flag_tech"] = reasons[tech_cols].any(axis=1)
    r["anomaly"] = r["flag_audience"] | r["flag_tech"]
    r["origin"] = np.where(r["flag_tech"], "technical", np.where(r["flag_audience"], "audience", ""))
    r["reasons"] = reasons.apply(lambda row: ",".join(c for c in reasons.columns if row[c]), axis=1)
    return r


# ---------------------------------------------------------------- 5. avaliação
def _err(y, p):
    d = (y - p).to_numpy()
    return {"mae": float(np.mean(np.abs(d))), "rmse": float(np.sqrt(np.mean(d ** 2)))}


def evaluate(det: pd.DataFrame, labels: pd.DataFrame, train_until, labels_until=None) -> dict:
    """labels_until: última data com rótulos (anomaly_labels.csv). Precisão/revocação só contam horas até ela;
    o erro de previsão usa todo o período de teste, inclusive dias novos sem rótulo."""
    lab = labels.assign(hour=pd.to_datetime(labels["hour"])).groupby("hour").agg(
        ids=("anomaly_id", list), origin=("origin", "first"))
    det = det.copy()
    det["labeled"] = det.index.isin(lab.index)
    cut = pd.Timestamp(train_until) + pd.Timedelta(hours=23)
    parts = {"treino (dentro da amostra)": det[det.index <= cut], "teste (fora da amostra)": det[det.index > cut]}
    res = {"erro_previsao": {}, "deteccao_por_hora": {}}
    for name, d in parts.items():
        normal = d[~d["labeled"]]
        res["erro_previsao"][name] = {
            "baseline_sazonal": _err(d["audience"], d["pred_baseline"]),
            "regressao": _err(d["audience"], d["pred_regression"]),
            "baseline_sazonal_horas_normais": _err(normal["audience"], normal["pred_baseline"]),
            "regressao_horas_normais": _err(normal["audience"], normal["pred_regression"]),
        }
        if labels_until is not None:
            d = d[d.index <= pd.Timestamp(labels_until) + pd.Timedelta(hours=23)]
        tp, fp, fn = int((d.anomaly & d.labeled).sum()), int((d.anomaly & ~d.labeled).sum()), int((~d.anomaly & d.labeled).sum())
        res["deteccao_por_hora"][name] = {"verdadeiros_positivos": tp, "falsos_positivos": fp, "falsos_negativos": fn,
                                          "precisao": tp / (tp + fp) if tp + fp else None,
                                          "revocacao": tp / (tp + fn) if tp + fn else None}
    per = []
    for aid, g in labels.assign(hour=pd.to_datetime(labels["hour"])).groupby("anomaly_id"):
        hrs = [h for h in g["hour"] if h in det.index]
        flagged = det.loc[hrs][det.loc[hrs, "anomaly"]]
        origin_pred = ("technical" if (flagged["origin"] == "technical").any() else "audience") if len(flagged) else None
        per.append({"id": aid, "tipo": g["type"].iloc[0], "origem_real": g["origin"].iloc[0], "horas": len(hrs),
                    "horas_detectadas": len(flagged), "detectada": bool(len(flagged)),
                    "origem_prevista": origin_pred, "origem_correta": origin_pred == g["origin"].iloc[0] if len(flagged) else None,
                    "periodo": "treino" if g["hour"].iloc[0] <= cut else "teste"})
    res["por_anomalia"] = per
    return res


def _plot(det: pd.DataFrame, labels: pd.DataFrame, path: Path, train_until):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(15, 4.5))
    ax.plot(det.index, det["audience"], lw=1, label="audiência real", color="#1f4e79")
    ax.plot(det.index, det["pred_regression"], lw=1, label="previsto (regressão, 24 h antes)", color="#e69f00")
    fl = det[det["anomaly"]]
    ax.scatter(fl.index, fl["audience"], s=22, color="#d62728", zorder=3, label="hora anômala detectada")
    for h in pd.to_datetime(labels["hour"]):
        ax.axvspan(h, h + pd.Timedelta(hours=1), color="#999999", alpha=0.25, lw=0)
    ax.axvline(pd.Timestamp(train_until) + pd.Timedelta(days=1), color="k", ls="--", lw=0.8)
    ax.set_ylabel("espectadores simultâneos médios")
    ax.set_title("rede-alfa: audiência real x prevista (faixas cinzas = anomalias injetadas; linha tracejada = início do teste)")
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------- orquestração
def run(cfg=None, reports_dir=None, raw_dir=RAW, feat_dir=FEAT, models_dir=MODELS, validate=True, k=K_AUDIENCE) -> dict:
    cfg = cfg or load_scenario()
    reports_dir = Path(reports_dir or Path(raw_dir) / "reports" / "rede-alfa")
    envs, bad = read_reports(reports_dir, validate)
    hourly = hourly_table(envs)
    start, train_until = hourly.index[0].floor("D"), pd.Timestamp(str(cfg["period"]["train_until"]))
    last_day = hourly.index[-1].floor("D")
    first_eval = start + pd.Timedelta(days=7)          # a 1ª semana só serve de histórico (lag de 168 h)
    train_idx = pd.date_range(first_eval, train_until + pd.Timedelta(hours=23), freq="h")

    model, cols, noise, clean = fit_regression(hourly["audience"], train_idx, k)
    baseline = baseline_table(clean, train_until + pd.Timedelta(hours=23))
    wf, clean_obs = walk_forward(hourly["audience"], model, cols, noise, k, first_eval, last_day, baseline, return_clean=True)
    future = forecast_next(clean_obs, model, cols, baseline)
    th = tech_thresholds(hourly, train_idx)
    det = detect(wf, hourly, th, k)
    labels = pd.read_csv(Path(raw_dir) / "anomaly_labels.csv")
    ev = evaluate(det, labels, train_until, labels_until=cfg["period"]["end"])
    ev["ingestao"] = {"relatorios_validos": len(envs), "relatorios_invalidos": len(bad)}

    feat_dir, models_dir = Path(feat_dir), Path(models_dir)
    feat_dir.mkdir(parents=True, exist_ok=True)
    models_dir.mkdir(parents=True, exist_ok=True)
    hourly.to_csv(feat_dir / "hourly_audience.csv", index_label="hour")
    det.round(4).to_csv(feat_dir / "predictions.csv", index_label="hour")
    det[det["anomaly"]][["audience", "pred_regression", "z", "origin", "reasons"]].round(3).to_csv(feat_dir / "anomalies.csv", index_label="hour")
    (feat_dir / "evaluation.json").write_text(json.dumps(ev, indent=2, ensure_ascii=False), encoding="utf-8")
    joblib.dump({"regression": model, "columns": cols, "noise": noise, "baseline": baseline, "tech_thresholds": th,
                 "k_audience": k, "k_tech": K_TECH}, models_dir / "audience_model.joblib")
    _plot(det, labels, feat_dir / "audiencia_prevista.png", train_until)
    dash = build_dashboard_data(hourly, det, ev, future, labels, cfg, train_until)
    (feat_dir / "dashboard_data.json").write_text(json.dumps(dash, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return {"hourly": hourly, "detections": det, "evaluation": ev, "invalid": bad, "future": future, "dashboard": dash}
