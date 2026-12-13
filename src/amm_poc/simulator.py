"""Simulador de receptores e sessões AMM da emissora dona da campanha (rede-alfa).

Para cada telespectador que concordou e cada dia do período, simula o uso da TV (liga/desliga, zapping entre
serviços) em resolução de 1 minuto e converte o que aconteceu na rede-alfa em relatórios AMM (7.10.3):
sessão diária, entrega progressiva a cada 60 min, sessão `paused` quando o contexto muda (zapping/desligar).
Nível enxuto: player, teclas (zapping), camada física e conectividade. Cada linha dos arquivos .jsonl é o
envelope do coletor: {"receivedAt": ..., "report": <relatório AMM>}.
"""
import csv
import datetime as dt
import json
import uuid
from pathlib import Path

import numpy as np

from .scenario import NAMESPACE, ROOT, build_population, load_scenario, owner_service, period_days

OUT_DIR = ROOT / "data" / "raw" / "reports" / "rede-alfa"
DOW_FACTOR = [1.0, 1.0, 1.0, 1.0, 1.05, 1.2, 1.25]   # segunda a domingo
TICK = 10                                             # min entre atualizações de player/camada física
CHANNEL_KEYS = ["CHANNEL_UP", "CHANNEL_DOWN"]


def _hm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def _profile(svc: dict, hour: int) -> float:
    base = 0.25 + (1.0 if any(a <= hour < b for a, b in svc["peaks"]) else 0.0)
    return base * (0.1 if hour < 5 else 1.0)


def _windows(cfg: dict, date: dt.date) -> list[dict]:
    return [{**a, "start": _hm(a["from"]), "end": _hm(a["to"])} for a in cfg["anomalies"] if str(a["date"]) == date.isoformat()]


def _in(a: dict, minute: int) -> bool:
    return a["start"] <= minute < a["end"]


def _tv_on_hours(rng, seg, services, dow, windows) -> np.ndarray:
    act = np.array([sum(seg["prefs"][s["id"]] * _profile(s, h) for s in services) for h in range(24)])
    p = np.minimum(0.92, act / act.sum() * seg["hours_per_day"] * DOW_FACTOR[dow])
    for a in windows:   # picos aumentam a chance de ligar a TV
        f = a["effect"].get("audience_factor", 1.0)
        if f > 1:
            for h in range(a["start"] // 60, (a["end"] - 1) // 60 + 1):
                p[h] = min(0.95, p[h] * min(f, 1.5))
    on = np.zeros(24, bool)
    for h in range(24):
        if h == 0:
            on[h] = rng.random() < p[h]
        else:
            stay = min(0.8, 0.3 + 3 * p[h])
            start = min(1.0, p[h] * (1 - stay) / max(1e-9, 1 - p[h]))
            on[h] = rng.random() < (stay if on[h - 1] else start)
    return on


def _tv_on_minutes(rng, on: np.ndarray) -> np.ndarray:
    m = np.zeros(1440, bool)
    for h in range(24):
        if on[h]:
            a = 0 if (h > 0 and on[h - 1]) else int(rng.integers(0, 31))
            b = 60 if (h < 23 and on[h + 1]) else int(rng.integers(30, 61))
            m[h * 60 + a:h * 60 + b] = True
    return m


def _watch(rng, on_min, seg, services, windows, owner_idx) -> np.ndarray:
    """Serviço assistido a cada minuto (-1 = TV desligada). Trechos de ~35 min; zapping = troca de serviço.
    audience_factor das anomalias multiplica o peso da emissora dona (sinal, evento da concorrente, pico)."""
    cuts = {w["start"] for w in windows if "audience_factor" in w["effect"]} | \
           {w["end"] for w in windows if "audience_factor" in w["effect"]}
    watch = np.full(1440, -1, np.int8)
    t = 0
    while t < 1440:
        if not on_min[t]:
            t += 1
            continue
        length, end = max(3, int(rng.exponential(35))), t + 1
        while end < 1440 and on_min[end] and end - t < length and end not in cuts:
            end += 1
        w = np.array([seg["prefs"][s["id"]] * _profile(s, t // 60) for s in services])
        for a in windows:
            if "audience_factor" in a["effect"] and _in(a, t):
                w[owner_idx] *= a["effect"]["audience_factor"]
        watch[t:end] = rng.choice(len(services), p=w / w.sum())
        t = end
    return watch


def _runs(mask: np.ndarray):
    d = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return [(int(s), int(e)) for s, e in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1))]


def _events(rng, watch, windows, hh, base_phy, vol) -> list[tuple]:
    ev, state = [], {"inet": True}

    def jit(m):
        return int(m * 60 + rng.integers(0, 30))

    def sample(m, t):
        cnr, pw = base_phy[0] + rng.normal(0, 0.4), base_phy[1] + rng.normal(0, 0.5)
        br, res = 6500 * rng.normal(1, 0.03), [1920, 1080]
        for a in windows:
            if a["type"] == "signal_loss" and _in(a, m):
                cnr -= a["effect"]["cnr_drop_db"]
            if a["type"] == "quality_degradation" and _in(a, m):
                br, res = br * a["effect"]["videoAvgBitrate_factor"], list(a["effect"]["videoResolution"])
        offline = any(a["type"] == "regional_internet_outage" and a["city"] == hh["city"] and _in(a, m) for a in windows)
        if (not offline) != state["inet"]:
            state["inet"] = not offline
            ev.append((t, "deviceStatus", "device-hasInternetConnectivity", state["inet"]))
        ev.append((t + 1, "TV30AoPStatus", "TV30AoP-pmplayer", {
            "state": "playing", "contentID": f"alfa-prog-{m // 60:02d}", "vol": vol,
            "videoResolution": res, "videoAvgBitrate": int(br), "audioAvgBitRate": 192}))
        ev.append((t + 2, "phyStatus", "phy-dttPol1CNR", round(float(cnr), 1)))
        ev.append((t + 3, "phyStatus", "phy-dttPol1Power", round(float(pw), 1)))

    for s, e in _runs(watch == 0):
        t0 = jit(s)
        if s > 0:   # entrada: zapping vindo de outro serviço ou TV ligada
            key = "POWER" if watch[s - 1] == -1 else str(rng.choice(CHANNEL_KEYS))
            ev.append((t0, "viewer", "viewer-keyPressed", key))
        sample(s, t0 + 1 if s > 0 else t0)
        for m in range(s + TICK, e, TICK):
            sample(m, jit(m))
        if e < 1440:  # saída: zapping para outro serviço ou TV desligada
            te = jit(e)
            key = "POWER" if watch[e] == -1 else str(rng.choice(CHANNEL_KEYS))
            ev.append((te, "viewer", "viewer-keyPressed", key))
            ev.append((te + 1, "TV30AoPStatus", "TV30AoP-pmplayer", {"state": "stopped"}))
    return sorted(ev, key=lambda x: x[0])


def _initstatus(svc, viewer, hh, base_phy, rng) -> dict:
    phy = svc["phy"]
    init = {
        "service-bsid": svc["bsid"], "service-serviceId": svc["serviceId"], "service-appName": svc["appName"],
        "phy-dttSystem": phy["system"], "phy-dttFrequency": phy["frequency_mhz"], "phy-dttBandwidth": phy["bandwidth_mhz"],
        "phy-dttPol1CNR": round(base_phy[0], 1), "phy-dttPol1Power": round(base_phy[1], 1), "phy-dttPLPs": phy["plps"],
        "device-availableNonVolatileMemory": int(rng.integers(500_000, 2_000_000)),
        "device-availableVolatileMemory": int(rng.integers(200_000, 900_000)),
        "device-hasNetworkConnectivity": True, "device-hasInternetConnectivity": True, "device-audioMixerVolume": 40,
        "TV30AoP-pmplayer": {"state": "idle"}, "TV30AoP-foregroundAppId": f"br.{svc['id']}.bootstrap",
        "TV30AoP-geolocation": hh["TV30AoP-geolocation"],
        "viewer-closedSigning": False, "viewer-closedSigningSide": "right", "viewer-closedSigningWidth": 20,
        "viewer-dialogEnhancement": False, "viewer-voiceGuidance": False,
    }
    init.update({k: v for k, v in hh.items() if k.startswith("device-")})
    init.update({k: v for k, v in viewer.items() if k.startswith("viewer-") and k != "viewer-id"})
    return init


def _reports(cfg, svc, viewer, hh, date, events, watch, vidx, didx, tz, base_phy, windows, rng) -> list[dict]:
    if not events:
        return []
    base = dt.datetime.combine(date, dt.time(0), tzinfo=tz)
    iso = lambda sec: (base + dt.timedelta(seconds=int(sec))).isoformat(timespec="seconds")
    by_hour: dict[int, list] = {}
    for sec, cat, obj, val in events:
        by_hour.setdefault(sec // 3600, []).append({"timestamp": iso(sec), "category": cat, "object": obj, "newvalue": val})
    plan = [(h, False) for h in sorted(by_hour) if h < 23] + [(23, True)]   # entrega progressiva + entrega final
    camp = cfg["campaign"]
    out = []
    for i, (h, final) in enumerate(plan):
        m_sched = (h + 1) * 60
        state = "delivering" if final else ("collecting" if watch[m_sched] == 0 else "paused")
        received = base + dt.timedelta(seconds=(h + 1) * 3600 + int(rng.integers(1, 90)))
        for a in windows:   # sem internet o receptor não entrega: a entrega acumula e sai quando a conexão volta
            if a["type"] == "regional_internet_outage" and a["city"] == hh["city"] and _in(a, m_sched):
                received = base + dt.timedelta(seconds=a["end"] * 60 + int(rng.integers(30, 300)))
        report = {"am-session-header": {
            "service-globalServiceID": svc["globalServiceID"], "viewer-id": viewer["viewer-id"],
            "session-handle": vidx * 100 + didx + 1,
            "session-reportId": str(uuid.uuid5(NAMESPACE, f"report-{viewer['viewer-id']}-{date}")),
            "session-campaignId": camp["campaignId"], "session-startTime": iso(0), "session-finishTime": iso(86399),
            "session-state": state, "session-deliveryURLs": camp["deliveryURLs"]}}
        if i == 0:
            report["am-session-initstatus"] = _initstatus(svc, viewer, hh, base_phy, rng)
        report["am-session-event"] = by_hour.get(h, [])
        out.append({"receivedAt": received.isoformat(timespec="seconds"), "report": report})
    return out


def simulate(cfg: dict | None = None, out_dir: Path = OUT_DIR, days: list | None = None, validate: bool = False) -> dict:
    cfg = cfg or load_scenario()
    svc, services = owner_service(cfg), cfg["services"]
    owner_idx = [s["id"] for s in services].index(svc["id"])
    pop = build_population(cfg)
    households = {h["device-receiverUUID"]: h for h in pop["households"]}
    segs = {s["name"]: s for s in cfg["segments"]}
    seed = cfg["scenario"]["seed"]
    tz = dt.timezone(dt.timedelta(hours=int(cfg["scenario"]["utc_offset"][:3])))
    base_phy = {rid: (22 + 1.2 * np.random.default_rng([seed, 7, i]).standard_normal(),
                      -58 + 2 * np.random.default_rng([seed, 8, i]).standard_normal())
                for i, rid in enumerate(households)}
    all_days = period_days(cfg)
    days = days or all_days
    validator = None
    if validate:
        from .validate import load_validator
        validator = load_validator()
    out_dir.mkdir(parents=True, exist_ok=True)
    truth, stats = [], {"reports": 0, "events": 0, "sessions": 0}
    for date in days:
        didx, windows, lines = all_days.index(date), _windows(cfg, date), []
        vm = np.zeros(24)
        active = np.zeros(24)
        for vidx, v in enumerate(pop["viewers"]):
            if not v["consent-ServiceUsageAnalytics"]:
                continue
            rng = np.random.default_rng([seed, vidx, didx])
            hh, seg = households[v["receiver"]], segs[v["segment"]]
            on_h = _tv_on_hours(rng, seg, services, date.weekday(), windows)
            watch = _watch(rng, _tv_on_minutes(rng, on_h), seg, services, windows, owner_idx)
            per_hour = (watch == 0).reshape(24, 60).sum(axis=1)
            vm += per_hour
            active += per_hour > 0
            bp = base_phy[v["receiver"]]
            ev = _events(rng, watch, windows, hh, bp, 20 + (vidx * 7) % 41)
            reps = _reports(cfg, svc, v, hh, date, ev, watch, vidx, didx, tz, bp, windows, rng)
            stats["sessions"] += bool(reps)
            stats["events"] += len(ev)
            lines += reps
        lines.sort(key=lambda x: x["receivedAt"])
        with open(out_dir / f"{date}.jsonl", "w", encoding="utf-8") as f:
            for ln in lines:
                if validator is not None:
                    errs = list(validator.iter_errors(ln["report"]))
                    if errs:
                        raise ValueError(f"relatório inválido em {date}: {errs[0].message[:200]}")
                f.write(json.dumps(ln, ensure_ascii=False) + "\n")
        stats["reports"] += len(lines)
        for h in range(24):
            truth.append((f"{date}T{h:02d}:00:00", int(vm[h]), int(active[h])))
    raw = out_dir.parent.parent
    with open(raw / "_debug_truth_hourly.csv", "w", newline="", encoding="utf-8") as f:   # só para testes; o modelo não usa
        w = csv.writer(f)
        w.writerow(["hour", "viewer_minutes", "active_viewers"])
        w.writerows(truth)
    with open(raw / "anomaly_labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["hour", "anomaly_id", "origin", "type"])
        for a in cfg["anomalies"]:
            d, s, e = a["date"], _hm(a["from"]), _hm(a["to"])
            for h in range(s // 60, (e - 1) // 60 + 1):
                w.writerow([f"{d}T{h:02d}:00:00", a["id"], a["origin"], a["type"]])
    return stats
