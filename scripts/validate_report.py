"""Uso: python scripts/validate_report.py caminho/relatorio.json [...]"""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from amm_poc.validate import load_validator, validate_report

v, bad = load_validator(), 0
for p in sys.argv[1:]:
    errs = validate_report(json.loads(Path(p).read_text(encoding="utf-8")), v)
    print(("OK   " if not errs else "ERRO ") + p)
    for e in errs:
        print("   -", e)
    bad += bool(errs)
sys.exit(1 if bad else 0)
