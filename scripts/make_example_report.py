"""Gera examples/example_report.json (1ª entrega de uma sessão) a partir do cenário."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from amm_poc.scenario import build_population, load_scenario, owner_service

ROOT = Path(__file__).resolve().parents[1]
cfg = load_scenario()
pop = build_population(cfg)
svc = owner_service(cfg)
viewer = next(v for v in pop["viewers"] if v["consent-ServiceUsageAnalytics"])
hh = next(h for h in pop["households"] if h["device-receiverUUID"] == viewer["receiver"])
tz = cfg["scenario"]["utc_offset"]
t = lambda hms: f"2026-11-16T{hms}{tz}"

init = {k: v for k, v in viewer.items() if k.startswith("viewer-") and k != "viewer-id"}
init.update({k: v for k, v in hh.items() if k.startswith(("device-", "TV30AoP-"))})
init.update({
    "service-bsid": svc["bsid"], "service-serviceId": svc["serviceId"], "service-appName": svc["appName"],
    "phy-dttSystem": svc["phy"]["system"], "phy-dttFrequency": svc["phy"]["frequency_mhz"],
    "phy-dttBandwidth": svc["phy"]["bandwidth_mhz"], "phy-dttPol1CNR": 22.4, "phy-dttPLPs": svc["phy"]["plps"],
    "device-hasInternetConnectivity": True, "device-hasNetworkConnectivity": True, "device-audioMixerVolume": 40,
    "TV30AoP-pmplayer": {"state": "playing", "contentID": "novela-cap-001", "vol": 40,
                         "videoResolution": [1920, 1080], "videoAvgBitrate": 6500, "audioAvgBitRate": 192},
})
report = {
    "am-session-header": {
        "service-globalServiceID": svc["globalServiceID"],
        "viewer-id": viewer["viewer-id"],
        "session-handle": 1,
        "session-reportId": "3f2b8c1e-8a47-4f0e-9d55-0c6a1e2b7d10",
        "session-campaignId": cfg["campaign"]["campaignId"],
        "session-startTime": t("19:00:00"),
        "session-finishTime": t("23:59:59"),
        "session-state": "collecting",
        "session-deliveryURLs": cfg["campaign"]["deliveryURLs"],
    },
    "am-session-initstatus": init,
    "am-session-event": [
        {"timestamp": t("19:00:05"), "category": "viewer", "object": "viewer-keyPressed", "newvalue": "CHANNEL_UP"},
        {"timestamp": t("19:12:40"), "category": "TV30AoPStatus", "object": "TV30AoP-pmplayer",
         "newvalue": {"state": "paused"}},
        {"timestamp": t("19:13:10"), "category": "phyStatus", "object": "phy-dttPol1CNR", "newvalue": 21.9},
    ],
}
out = ROOT / "examples" / "example_report.json"
out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("exemplo em", out)
