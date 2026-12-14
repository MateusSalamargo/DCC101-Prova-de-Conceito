# PoC AMM — previsão de audiência e detecção de anomalias (TV 3.0)

PoC de Seminários 3 (DCC101): gera relatórios no formato AMM (ABNT NBR 25608:2025, 7.10) a partir de um cenário simulado
e usa IA para prever audiência e detectar anomalias. O modelo é de **uma emissora só** (`rede-alfa`), pois cada emissora
só acessa os relatórios das próprias sessões.

## Estrutura

```
config/scenario.yaml    cenário simulado (serviços, telespectadores, período, anomalias)
schema/                 JSON Schema do relatório, derivado da Tabela 4 (gerado)
src/amm_poc/            catálogo da Tabela 4, schema, cenário, simulador, pipeline e validador
scripts/                schema, cenário, simulação, pipeline e relatório de exemplo
data/                   cenário resolvido, relatórios simulados, features e modelos
examples/, tests/       relatório de exemplo e testes
docs/notas.md           resumo do cenário, mapeamento da Tabela 4 e decisões
```

## Uso

```bash
pip install -r requirements.txt
python scripts/build_schema.py
python scripts/build_scenario.py
python scripts/run_simulation.py --validate   # gera data/raw/reports/rede-alfa/*.jsonl
python scripts/run_pipeline.py                # audiência, previsão e anomalias em data/features/
python scripts/validate_report.py examples/example_report.json
pytest
```
