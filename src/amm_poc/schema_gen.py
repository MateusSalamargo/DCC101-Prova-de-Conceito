"""Gera o JSON Schema próprio do relatório AMM a partir do catálogo (Tabela 4 + 7.10.3)."""
import json
from pathlib import Path

from .catalog import (ALL_CATEGORIES, BROADCASTER_ATTR_PATTERN, BROADCASTER_CATEGORY,
                      CATEGORIES, HEADER, RFC9557)

SCHEMA_ID = "https://poc.local/schemas/ammReport-1.0-poc.schema.json"
DEFAULT_OUT = Path(__file__).resolve().parents[2] / "schema" / "amm_report.schema.json"


def build_schema() -> dict:
    # am-session-initstatus: pares identificador-valor (somente na primeira entrega)
    init_props = {ident: sch for ids in CATEGORIES.values() for ident, sch in ids.items()}

    # am-session-event: lista de modificações de valor
    pair_rules = [{
        "properties": {"category": {"const": cat}, "object": {"enum": list(ids)}},
    } for cat, ids in CATEGORIES.items()]
    pair_rules.append({"properties": {
        "category": {"const": BROADCASTER_CATEGORY},
        "object": {"type": "string", "pattern": BROADCASTER_ATTR_PATTERN}}})

    typed_rules = [{
        "if": {"properties": {"category": {"const": cat}, "object": {"const": ident}},
               "required": ["category", "object"]},
        "then": {"properties": {"newvalue": sch}},
    } for cat, ids in CATEGORIES.items() for ident, sch in ids.items()]

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID,
        "title": "Relatório de medição de audiência (AMM) - schema derivado da Tabela 4 da ABNT NBR 25608:2025",
        "description": "Schema próprio da PoC (o JSON Schema oficial AMM/ammReport-1.0-202511.schema.json não estava disponível).",
        "type": "object",
        "properties": {
            "am-session-header": {
                "type": "object", "properties": HEADER,
                "required": list(HEADER), "additionalProperties": False,
            },
            "am-session-initstatus": {
                "type": "object", "properties": init_props,
                "patternProperties": {BROADCASTER_ATTR_PATTERN: {}},
                "additionalProperties": False,
            },
            "am-session-event": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "timestamp": RFC9557,
                        "category": {"type": "string", "enum": ALL_CATEGORIES},
                        "object": {"type": "string"},
                        "newvalue": {},
                    },
                    "required": ["timestamp", "category", "object", "newvalue"],
                    "additionalProperties": False,
                    "anyOf": pair_rules,
                    "allOf": typed_rules,
                },
            },
        },
        "required": ["am-session-header"],   # header em toda entrega; initstatus só na 1ª; events opcional
        "additionalProperties": False,
    }


def write_schema(path: Path = DEFAULT_OUT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(build_schema(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
