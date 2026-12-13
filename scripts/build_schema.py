import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from amm_poc.schema_gen import write_schema

print("schema gerado em", write_schema())
