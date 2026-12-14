"""Uso: python scripts/run_pipeline.py [--skip-validation] [--k 3.0]"""
import json
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from amm_poc.pipeline import K_AUDIENCE, run

k = float(sys.argv[sys.argv.index("--k") + 1]) if "--k" in sys.argv else K_AUDIENCE
t0 = time.time()
out = run(validate="--skip-validation" not in sys.argv, k=k)
print(json.dumps(out["evaluation"], indent=2, ensure_ascii=False))
print(f"({time.time() - t0:.0f}s) saídas em data/features/ e data/models/")
