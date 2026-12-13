"""Carrega e valida o cenário simulado e constrói a população (telespectadores/receptores)."""
import datetime as dt
import json
import random
import re
import uuid
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "scenario.yaml"
DEFAULT_OUT = ROOT / "data" / "scenario" / "scenario_resolved.json"
NAMESPACE = uuid.UUID("6f1c0c3e-0d0e-5b52-9a53-1a2f7e0c4d11")  # ids determinísticos (uuid5)


def _d(value) -> dt.date:
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))


def period_days(cfg: dict) -> list[dt.date]:
    start, end = _d(cfg["period"]["start"]), _d(cfg["period"]["end"])
    return [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]


def owner_service(cfg: dict) -> dict:
    """Serviço da emissora dona da campanha (único que gera relatórios AMM)."""
    return next(s for s in cfg["services"] if s["role"] == "propria")


def check_scenario(cfg: dict) -> None:
    errors = []
    services = {s["id"]: s for s in cfg["services"]}
    own = [s for s in cfg["services"] if s["role"] == "propria"]
    if len(own) != 1 or own[0]["id"] != cfg["broadcaster"] or cfg["campaign"]["broadcaster"] != cfg["broadcaster"]:
        errors.append("deve haver exatamente 1 serviço próprio, igual a broadcaster e a campaign.broadcaster")
    if any(s["role"] not in ("propria", "concorrente") for s in cfg["services"]):
        errors.append("role deve ser 'propria' ou 'concorrente'")
    if any("phy" in s for s in cfg["services"] if s["role"] == "concorrente"):
        errors.append("concorrentes não têm dados de camada física (a emissora não os recebe)")
    if not 0 < cfg["privacy"]["consent_rate"] <= 1:
        errors.append("consent_rate deve estar em (0, 1]")
    if len(services) != len(cfg["services"]):
        errors.append("ids de serviço duplicados")
    for s in own:
        if not re.fullmatch(r"[A-Za-z0-9]{1,20}", s["appName"]):
            errors.append(f"appName inválido em {s['id']}")
    if abs(sum(s["base_share"] for s in cfg["services"]) - 1.0) > 1e-9:
        errors.append("base_share dos serviços deve somar 1.0")
    for seg in cfg["segments"]:
        if set(seg["prefs"]) != set(services):
            errors.append(f"prefs do segmento {seg['name']} não cobre exatamente os serviços")
        if abs(sum(seg["prefs"].values()) - 1.0) > 1e-9:
            errors.append(f"prefs do segmento {seg['name']} deve somar 1.0")
    total = sum(seg["count"] for seg in cfg["segments"])
    if total != cfg["households"] * cfg["viewers_per_household"]:
        errors.append(f"segmentos somam {total} telespectadores, esperado {cfg['households'] * cfg['viewers_per_household']}")
    days = set(period_days(cfg))
    if _d(cfg["period"]["train_until"]) not in days:
        errors.append("train_until fora do período")
    cities = {c["name"] for c in cfg["cities"]}
    for a in cfg["anomalies"]:
        if _d(a["date"]) not in days:
            errors.append(f"{a['id']}: data fora do período")
        if a["origin"] not in ("technical", "audience"):
            errors.append(f"{a['id']}: origin inválido")
        if "service" in a and a["service"] != cfg["broadcaster"]:
            errors.append(f"{a['id']}: anomalia em serviço de outra emissora não aparece nos relatórios")
        if "competitor" in a and services.get(a["competitor"], {}).get("role") != "concorrente":
            errors.append(f"{a['id']}: competitor deve ser um serviço concorrente")
        if "city" in a and a["city"] not in cities:
            errors.append(f"{a['id']}: cidade inexistente")
    if errors:
        raise ValueError("Cenário inválido:\n- " + "\n- ".join(errors))


def load_scenario(path: Path = DEFAULT_CONFIG) -> dict:
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    check_scenario(cfg)
    return cfg


def build_population(cfg: dict) -> dict:
    """Gera receptores (domicílios) e telespectadores de forma determinística (seed do cenário)."""
    rng = random.Random(cfg["scenario"]["seed"])
    pool = [seg for seg in cfg["segments"] for _ in range(seg["count"])]
    rng.shuffle(pool)
    per = cfg["viewers_per_household"]
    households, viewers = [], []
    for h in range(cfg["households"]):
        city, dev = rng.choice(cfg["cities"]), rng.choice(cfg["devices"])
        receiver = str(uuid.uuid5(NAMESPACE, f"receiver-{h + 1:03d}"))
        households.append({
            "device-receiverUUID": receiver,
            "city": city["name"], "TV30AoP-zipCode": city["zipCode"],
            "TV30AoP-geolocation": [city["lat"], city["lon"], 500.0],
            "device-manufacturer": dev["manufacturer"], "device-model": dev["model"],
            "device-operatingSystem": dev["os"], "device-operatingSystemVersion": dev["os_version"],
            "device-versionPRP": dev["prp"], "device-versionTV30AoP": dev["aop"],
            "device-receiverProfile": dev["profile"],
        })
        for k in range(per):
            n = h * per + k + 1
            seg = pool[n - 1]
            viewers.append({
                "viewer-id": str(uuid.uuid5(NAMESPACE, f"viewer-{n:03d}")),
                "viewer-nickname": f"viewer{n:03d}",
                "consent-ServiceUsageAnalytics": rng.random() < cfg["privacy"]["consent_rate"],
                "segment": seg["name"],
                "receiver": receiver,
                "viewer-parentalControl": rng.random() < seg["parentalControl"],
                "viewer-maxContentRating": rng.choice(seg["maxContentRating"]),
                "viewer-audioLanguage": "por",
                "viewer-closedCaptioningLanguage": "por",
                "viewer-userInterfaceLanguage": "pt-BR",
                "viewer-closedCaptioning": rng.random() < seg["closedCaptioning"],
                "viewer-audioDescription": rng.random() < seg["audioDescription"],
            })
    return {"households": households, "viewers": viewers}


def resolve(cfg: dict) -> dict:
    pop = build_population(cfg)
    return {
        "scenario": cfg["scenario"], "broadcaster": cfg["broadcaster"], "privacy": cfg["privacy"],
        "period": {**cfg["period"], "days": [d.isoformat() for d in period_days(cfg)]},
        "campaign": cfg["campaign"], "services": cfg["services"], "segments": cfg["segments"],
        "anomalies": cfg["anomalies"], **pop,
    }


def write_resolved(cfg: dict, path: Path = DEFAULT_OUT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(resolve(cfg), indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return path
