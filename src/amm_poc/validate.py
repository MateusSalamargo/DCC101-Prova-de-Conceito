import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from .schema_gen import DEFAULT_OUT


def load_validator(schema_path: Path = DEFAULT_OUT) -> Draft202012Validator:
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate_report(report: dict, validator: Draft202012Validator | None = None) -> list[str]:
    """Retorna a lista de erros (vazia = relatório válido)."""
    v = validator or load_validator()
    return [f"{'/'.join(map(str, e.absolute_path)) or '<raiz>'}: {e.message[:200]}"
            for e in sorted(v.iter_errors(report), key=lambda e: list(map(str, e.absolute_path)))]
