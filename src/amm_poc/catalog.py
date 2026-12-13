"""Catálogo de identificadores da Tabela 4 (ABNT NBR 25608:2025, 7.10.2).

Única fonte de verdade para o schema e para o simulador. Cada categoria mapeia
identificador -> trecho de JSON Schema.
"""

UINT = {"type": "integer", "minimum": 0}
USHORT = {"type": "integer", "minimum": 0, "maximum": 65535}
SHORT = {"type": "integer", "minimum": -32768, "maximum": 32767}
PCT = {"type": "integer", "minimum": 0, "maximum": 100}
FLOAT = {"type": "number"}
STR = {"type": "string"}
BOOL = {"type": "boolean"}
UUID = {"type": "string", "format": "uuid"}
URI = {"type": "string", "format": "uri"}
APPNAME = {"type": "string", "pattern": "^[A-Za-z0-9]{1,20}$"}  # até 20 alfanuméricos
# Data/hora conforme IETF RFC 9557 (RFC 3339 + sufixos opcionais entre colchetes)
RFC9557 = {
    "type": "string",
    "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})(\[[^\]]+\])*$",
}


def obj(props, required=None):
    req = list(props) if required is None else list(required)
    return {"type": "object", "properties": props, "required": req, "additionalProperties": False}


def arr(items, n=None):
    s = {"type": "array", "items": items}
    if n is not None:
        s["minItems"] = s["maxItems"] = n
    return s


# --- Categoria <sem nome> (sempre reportada) -> objeto "am-session-header" -------------
SESSION_STATES = ["initializing", "collecting", "paused", "halted", "finished",
                  "authenticating", "delivering", "delivered", "failed"]

HEADER = {
    "service-globalServiceID": STR,   # URN, sem o prefixo "service-" no valor
    "viewer-id": UUID,
    "session-handle": USHORT,
    "session-reportId": UUID,
    "session-campaignId": STR,
    "session-startTime": RFC9557,
    "session-finishTime": RFC9557,
    "session-state": {"type": "string", "enum": SESSION_STATES},
    "session-deliveryURLs": {"type": "array", "items": URI, "minItems": 1},
}

# --- Eventos de aplicação (tvappStatus) ----------------------------------------------
def _tvapp_event(extra=None, optional=()):
    props = {"transition": STR, "occurrences": {"type": "integer"}, "component": STR, "interface": STR}
    props.update(extra or {})
    return obj(props, [k for k in props if k not in optional])


MULTIMODAL_TYPES = ["voice", "faceExpression", "handPose", "eyeGaze", "touch"]

# --- Demais categorias (objeto "am-session-initstatus" e "am-session-event") ---------
CATEGORIES = {
    "service": {
        "service-bsid": USHORT,
        "service-serviceId": USHORT,
        "service-appName": APPNAME,
    },
    "phyStatus": {
        "phy-dttSystem": STR,
        "phy-dttFrequency": FLOAT,
        "phy-dttBandwidth": FLOAT,
        "phy-dttPol1Power": FLOAT,
        "phy-dttPol2Power": FLOAT,
        "phy-dttPol1CNR": FLOAT,
        "phy-dttPol2CNR": FLOAT,
        "phy-dttPLPs": arr(USHORT),
        "phy-dttPol1TxID": SHORT,
        "phy-dttPol2TxID": SHORT,
    },
    "device": {
        "device-manufacturer": STR,
        "device-model": STR,
        "device-operatingSystem": STR,
        "device-operatingSystemVersion": STR,
        "device-versionPRP": STR,
        "device-versionTV30AoP": STR,
        "device-receiverUUID": UUID,
        "device-receiverProfile": STR,
    },
    "deviceStatus": {
        "device-availableNonVolatileMemory": UINT,
        "device-availableVolatileMemory": UINT,
        "device-hasNetworkConnectivity": BOOL,
        "device-hasInternetConnectivity": BOOL,
        "device-audioMixerVolume": UINT,
    },
    "TV30AoPConfig": {
        "TV30AoP-zipCode": STR,
    },
    "TV30AoPStatus": {
        "TV30AoP-pmplayer": obj({
            "state": {"type": "string", "enum": ["preparing", "prepared", "playing", "paused", "stopped", "idle"]},
            "currentMedia": URI,
            "contentID": STR,
            "pos": arr(UINT, 5),               # x, y, w, h, zIndex
            "vol": PCT,                        # 0 - 100
            "videoResolution": arr(UINT, 2),   # w, h (pixels)
            "videoAvgBitrate": UINT,           # kbps
            "audioPreset": {"type": "object"},
            "audioAvgBitRate": UINT,           # kbps
        }, required=["state"]),
        "TV30AoP-foregroundAppId": STR,
        "TV30AoP-geolocation": arr(FLOAT, 3),  # latitude, longitude, accuracy
        # Eventos que podem ocorrer conforme a sinalização do DASH MPD
        "mpdEventStream": obj({
            "schemeIdURI": URI, "value": STR, "timescale": UINT, "presentationTimeOffset": UINT,
            "event-presentationTime": UINT, "event-duration": UINT, "event-id": UINT, "event-xml": STR,
        }, required=["schemeIdURI", "timescale", "event-presentationTime", "event-id"]),
        "inbandEventStream": obj({
            "schemeIdURI": URI, "value": STR, "timescale": UINT, "event-emsg": STR,
        }, required=["schemeIdURI", "timescale", "event-emsg"]),
        "mpdRemoteContent": obj({"periodId": STR, "alternativeMpdUri": URI}),
    },
    "tvappStatus": {
        "tvapp-availableApps": arr(obj({
            "appId": STR, "appName": APPNAME, "appType": STR,
            "controlCode": STR, "state": STR, "entryPoint": URI,
        })),
        # Eventos que podem ocorrer conforme a lógica da aplicação (Anexo A)
        "tvapp-preparationEvent": _tvapp_event(),
        "tvapp-presentationEvent": _tvapp_event(),
        "tvapp-attributionEvent": _tvapp_event(),
        "tvapp-selectionEvent": _tvapp_event({"key": STR}),
        "tvapp-multimodalRecognitionEvent": obj(
            {"type": STR, "transition": STR, "occurrences": {"type": "integer"}, "key": STR},
            required=["type", "transition", "occurrences"]),
    },
    "viewer": {
        "viewer-nickname": STR,
        "viewer-parentalControl": BOOL,
        "viewer-maxContentRating": STR,
        "viewer-audioLanguage": STR,
        "viewer-closedCaptioningLanguage": STR,
        "viewer-userInterfaceLanguage": STR,
        "viewer-closedCaptioning": BOOL,
        "viewer-closedSigning": BOOL,
        "viewer-closedSigningSide": STR,
        "viewer-closedSigningWidth": USHORT,
        "viewer-audioDescription": BOOL,
        "viewer-dialogEnhancement": BOOL,
        "viewer-voiceGuidance": BOOL,
        # Eventos de comportamento do telespectador
        "viewer-keyPressed": STR,
        "viewer-multimodalRecognized": obj(
            {"type": {"type": "string", "enum": MULTIMODAL_TYPES}, "key": STR}, required=["type"]),
    },
}

# viewerBroadcasterAttr: viewer-<xxx>, qualquer tipo (atributos definidos pela emissora)
BROADCASTER_ATTR_PATTERN = "^viewer-.+"
BROADCASTER_CATEGORY = "viewerBroadcasterAttr"

ALL_CATEGORIES = list(CATEGORIES) + [BROADCASTER_CATEGORY]
