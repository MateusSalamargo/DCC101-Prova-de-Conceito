"""Monta o JSON consumido pelo dashboard (dashboard/) a partir das saídas do pipeline.

Tudo é derivado dos dados: período, última hora, previsão das próximas 24 h e ocorrências.
Nada fica escrito à mão no dashboard, então novos relatórios aparecem após rodar o pipeline.
"""
import datetime as dt

import numpy as np
import pandas as pd

HOURLY_FMT = "%Y-%m-%d %H:%M:%S"
MIN_FMT = "%Y-%m-%d %H:%M"


def _num(v, nd):
    return None if v is None or pd.isna(v) else round(float(v), nd)


def build_occurrences(det: pd.DataFrame, hourly: pd.DataFrame, labels: pd.DataFrame | None) -> list[dict]:
    """Agrupa horas anômalas consecutivas com a mesma origem em uma ocorrência.
    Id: o da anomalia injetada (A01...), quando a simulação rotulou a hora; senão OC-<ordem>."""
    flagged = det[det["anomaly"]].sort_index()
    label_of = {}
    if labels is not None and len(labels):
        label_of = dict(zip(pd.to_datetime(labels["hour"]), labels["anomaly_id"]))
    groups, cur = [], []
    for h, row in flagged.iterrows():
        if cur and (h - cur[-1][0] != pd.Timedelta(hours=1) or row["origin"] != cur[-1][1]["origin"]):
            groups.append(cur)
            cur = []
        cur.append((h, row))
    if cur:
        groups.append(cur)

    out = []
    for n, g in enumerate(groups, 1):
        hrs = [h for h, _ in g]
        rows = flagged.loc[hrs]
        hv = hourly.reindex(hrs)
        reasons = sorted({r for s in rows["reasons"] for r in str(s).split(",") if r})
        ids = [label_of[h] for h in hrs if h in label_of]
        out.append({
            "id": ids[0] if ids else f"OC-{n:02d}",
            "origin": rows["origin"].iloc[0],
            "start": hrs[0].strftime(MIN_FMT),
            "end": (hrs[-1] + pd.Timedelta(hours=1)).strftime(MIN_FMT),
            "hours": len(hrs),
            "reasons": reasons,
            "audience": _num(rows["audience"].mean(), 2),
            "prediction": _num(rows["pred_regression"].mean(), 2),
            "z": _num(rows["z"].mean(), 2),
            "cnr": _num(hv["cnr_mean"].mean(), 2),
            "bitrate": _num(hv["bitrate_mean"].mean(), 1),
            "offline": int(hv["offline_events"].fillna(0).sum()),
            "delay": _num(hv["delivery_delay_mean_s"].mean(), 1),
        })
    return out


def build_dashboard_data(hourly, det, evaluation, future, labels, cfg, train_until) -> dict:
    cols = ["pred_regression", "pred_baseline", "anomaly", "origin", "reasons"]
    h = hourly.join(det[cols], how="left")
    history = []
    for ts, r in h.iterrows():
        history.append({
            "hour": ts.strftime(HOURLY_FMT),
            "audience": _num(r["audience"], 4),
            "pred_regression": _num(r["pred_regression"], 4),
            "pred_baseline": _num(r["pred_baseline"], 4),
            "anomaly": bool(r["anomaly"]) if not pd.isna(r["anomaly"]) else False,
            "origin": (r["origin"] or None) if isinstance(r["origin"], str) else None,
            "reasons": [x for x in str(r["reasons"]).split(",") if x] if isinstance(r["reasons"], str) else [],
            "cnr_mean": _num(r["cnr_mean"], 2),
            "bitrate_mean": _num(r["bitrate_mean"], 1),
            "offline_events": int(r["offline_events"]) if not pd.isna(r["offline_events"]) else 0,
            "delivery_delay_mean_s": _num(r["delivery_delay_mean_s"], 1),
        })
    fut = [{"hour": ts.strftime(HOURLY_FMT), "pred_regression": _num(r["pred_regression"], 4),
            "pred_baseline": _num(r["pred_baseline"], 4)} for ts, r in future.iterrows()]
    first, last = hourly.index[0], hourly.index[-1]
    meta = {
        "start": first.strftime("%Y-%m-%d"), "end": last.strftime("%Y-%m-%d"),
        "last_hour": last.strftime(MIN_FMT),
        "forecast_start": future.index[0].strftime(MIN_FMT), "forecast_end": future.index[-1].strftime(MIN_FMT),
        "total_days": int(np.ceil(len(hourly) / 24)),
        "train_until": pd.Timestamp(train_until).strftime("%Y-%m-%d"),
        "labels_until": str(cfg["period"]["end"]),
        "utc_offset": cfg["scenario"]["utc_offset"],
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    return {"history": history, "future": fut, "occurrences": build_occurrences(det, hourly, labels),
            "evaluation": evaluation, "meta": meta}
