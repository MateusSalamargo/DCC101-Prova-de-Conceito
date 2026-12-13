"""Uso: python scripts/run_simulation.py [--validate]"""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from amm_poc.simulator import OUT_DIR, simulate

t0 = time.time()
stats = simulate(validate="--validate" in sys.argv)
print(f"{stats['sessions']} sessões, {stats['reports']} relatórios, {stats['events']} eventos em {OUT_DIR} ({time.time() - t0:.0f}s)")
