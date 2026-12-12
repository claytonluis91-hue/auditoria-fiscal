# Project: cClass Auditor AI Optimization and Reforma Tributaria Integration

## Architecture
The application consists of four main modules:
1. `app.py` (Streamlit Frontend): Entry point, user interface, file uploading, pagination, tab rendering, and high-level orchestration of the audit/validation modes.
2. `motor.py` (Core Calculations & API Client): Performs rule-based classification, fallback mapping, and communicates with the official Receita Federal API RTC (`consumo.tributos.gov.br`).
3. `utils.py` (Utility Functions): Formats NCM strings, computes hashes, creates hyperlinks, and exports data to Excel files.
4. `nota_fiscal.py` (NF-e Preview): Calculates item totals with IBS/CBS outside the product price and renders the educational invoice preview.
5. `simulador_fiscal.py` (RTC Domain Engine): Generates/parses RTC XML, calculates assisted assessment, controls credit release and renders the vector DANFE PDF.
6. `simulador_ui.py` (Integrated Streamlit Workspace): Connects issuer, viewer, batch import, settlement events, adjustments and audit log.

```
+---------------------------------------------------------------------------------------------------+
|                                      app.py (Streamlit Frontend)                                  |
|  - Mode 1: Auditoria (Calls motor.py)       - Mode 2: Consultor (Interactive/Lote NCM classification)|
|  - Mode 3: Validador XML (Compares tags)    - Mode 4: Prévia de emissão de NF-e (IBS/CBS por fora) |
+---------------------------------------------------------------------------------------------------+
                                                 │
                                                 ▼
+---------------------------------------------------------------------------------------------------+
|                                      motor.py (Calculation Engine)                                |
|  - classificar_item: Local rules / Fallback json / API RTC integration                            |
|  - simular_calculadora_rtc: RFB API Client (To be optimized to support batches + async)            |
|  - rtc_cache.db (SQLite Local Database): Persistent cache for NCM / CFOP classification           |
+---------------------------------------------------------------------------------------------------+
                                                 │
                                                 ▼
+---------------------------------------------------------------------------------------------------+
|                                      utils.py (Helper Utilities)                                  |
|  - Excel/PDF exporters, NCM formatters, upload fingerprint hashing                                |
+---------------------------------------------------------------------------------------------------+
```

## Milestones
| # | Name | Scope | Dependencies | Status |
|---|---|---|---|---|
| 1 | E2E Test Suite & Infra | Create E2E tests, write `TEST_INFRA.md`, publish `TEST_READY.md`. | None | DONE |
| 2 | API RTC Client & Caching | Implement batching, async, memory cache, and SQLite persistent cache in `motor.py`. | M1 | DONE |
| 3 | Offline Fallback & LC 214 | Implement exceptions list, prefix overrides, and 03/Aug/2026 tags validation. | M2 | DONE |
| 4 | UI Integration & Error Handling | Integrate batch client in `app.py` (Mode 1 & 4), capture credentials issues, avoid freezes. | M3 | DONE |
| 5 | Verification & Hardening | Run all tests, perform Challenger adversarial hardening (Tier 5), and run Forensic Audit. | M4 | DONE |

## Interface Contracts
### `motor.py` ↔ `app.py`
- `async def simular_calculadora_rtc_lote(itens: list, url_api: str, municipio: int, uf: str) -> list[dict]`:
  Processes a list of items asynchronously. Each item contains `ncm`, `cfop`, and `valor`.
- `def classificar_itens_lote(df: pd.DataFrame, mapa_regras: dict, df_json: pd.DataFrame, df_tipi: pd.DataFrame, aliq_ibs: float, aliq_cbs: float, crt: str, municipio: int, uf: str) -> pd.DataFrame`:
  Optimized entry point for auditing multiple items in bulk. Uses the batch async API client with a persistent local SQLite cache.

## Code Layout
- `app.py`: Streamlit frontend application.
- `motor.py`: Tax engine rules, XML/SPED parsing, and API client.
- `nota_fiscal.py`: Educational NF-e preview calculations and safe HTML rendering.
- `simulador_fiscal.py`: Pure simulation rules, XML/PDF generation and batch import.
- `simulador_ui.py`: Streamlit interface for DF-e, DANFE and assisted assessment.
- `utils.py`: Common helpers (Excel exports, hashes, string manipulation).
- `tests/test_motor.py`: Existing unit tests.
- `tests/test_e2e.py`: New E2E tests (to be added in Milestone 1).
