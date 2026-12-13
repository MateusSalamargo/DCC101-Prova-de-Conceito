import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from amm_poc.scenario import load_scenario, write_resolved

cfg = load_scenario()
print("cenário resolvido em", write_resolved(cfg))
