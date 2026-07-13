# Testing Infrastructure — cClass Auditor AI

This document details the testing architecture, methodology, and execution instructions for the `cClass Auditor AI` E2E test suite.

## 1. Testing Methodology

The test suite is structured following a **4-Feature / 4-Tier matrix** to ensure high coverage of critical business logic, edge cases, cross-feature integrations, and real-world scalability.

### Features Under Test
*   **Feature 1 (F1): API RTC Batching & Async Clients**
    *   Simulates interaction with the Receita Federal's Calculator API (`consumo.tributos.gov.br`).
    *   Verifies async request handling, client-side batching/chunking, and performance optimization.
*   **Feature 2 (F2): Offline Fallback & Exceptions (LC 214)**
    *   Tests prefix-matching NCM rules mapped to Tax Reform Annexes when the API is offline.
    *   Enforces standard taxation on explicit NCM exceptions registered under `EXCECOES_LC214` (e.g. `34013000` for liquid soap).
*   **Feature 3 (F3): Credentials Management & Warning Logs**
    *   Ensures credentials (Client ID & Client Secret) are securely loaded from env variables, `.streamlit/secrets.toml`, or home directory files.
    *   Validates fallback logging behaviors when JSON/TIPI resources fail to load.
*   **Feature 4 (F4): Tax Reform Tags Compliance & Date Rules**
    *   Validates compliance with Note Technical NT 2025.002 version 1.60.
    *   Alerts the user when transactions post-reform (on or after `03/Aug/2026`) miss the required `IBS`/`CBS` tags.

---

## 2. Test Suite Tiers

The test suite contains **50 comprehensive E2E tests** organized into four tiers:

### Tier 1: Feature Coverage (20 Tests — 5 per Feature)
Ensures basic functional correctness of each feature in isolation (e.g., successful API chunk processing, NCM matching, reading credentials, and date parsing).

### Tier 2: Boundary & Corner Cases (20 Tests — 5 per Feature)
Pushes boundaries and validates robustness under error/unusual conditions:
*   Large batches requiring multi-chunk requests (e.g., 250 items).
*   API connection timeouts, HTTP 500 errors, and missing credentials.
*   Weird NCM formats, Simples Nacional (CRT=1) rules, and ZFM CFOP overrides.
*   Crossover date boundaries (exact date `03/Aug/2026` or missing date tags).

### Tier 3: Cross-Feature Combinations (5 Tests)
Validates interactions when multiple systems operate concurrently:
*   **Hybrid fallback:** API timeout forces offline fallback mid-process.
*   **API precedence:** Cache matches exception NCM but API overrides it with a different classification (API is source of truth).
*   **Date + Simples Nacional:** Checks that Simples Nacional (CRT=1) still triggers date warnings post-reform.
*   **Auth Failure + Cache:** Token request fails but the system operates successfully via SQLite cached items.

### Tier 4: Real-world Workloads (5 Tests)
Validates high-level E2E integration using production-like scenarios:
*   **Scenario 1:** Complete processing of SPED Fiscal/Contribuições files containing mixed NCMs.
*   **Scenario 2:** Batch deduplication of duplicated items before invoking API simulation.
*   **Scenario 3:** Processing a mixed batch of XMLs (pre and post-reform) checking compliance alerts.
*   **Scenario 4:** Cache performance check (100 repeating items trigger exactly 1 API call; 99 served from cache).
*   **Scenario 5:** Streamlit `app.auditar_df` full integration flow from upload to result.

---

## 3. Mocking & Sandboxing Strategy

To run completely offline (`CODE_ONLY` mode) and prevent side-effects on the production system, the test suite implements a robust mocking architecture:

1.  **Streamlit Sandbox (`sys.modules` patch):**
    *   Mocks `streamlit` during import to prevent page-config initialization or UI component errors.
    *   Provides mock `st.session_state`, `st.sidebar`, and a custom implementation of `st.cache_data` which mimics standard Streamlit caching behaviour.
2.  **SQLite Cache Isolation:**
    *   Intercepts `sqlite3.connect` calls. If a connection to the production cache (`rtc_cache.db`) is requested, it redirects it to a temporary, isolated test database (`test_rtc_cache.db`) which is wiped clean before and after each test.
3.  **Environment Variable Isolation:**
    *   Uses `mock.patch.dict` to clear `os.environ` during `setUp` to prevent local development keys from leaking into the E2E environment.
4.  **Path.home() Sandbox:**
    *   Mocks `pathlib.Path.home()` to return a dummy directory, avoiding `RuntimeError: Could not determine home directory` in sandboxed shell environments.
5.  **Direct Module Mocking for OAuth:**
    *   Instead of standard `mock.patch("motor.obter_token_receita")` which can be bypassed during reloading and thread execution in `asyncio.to_thread`, the test suite directly overrides the `motor.obter_token_receita` global function attribute, ensuring robust and bulletproof OAuth mocking.

---

## 4. Run Instructions

To execute the E2E test suite in the project virtual environment, run the following command from the project root:

```powershell
.\.venv\Scripts\python -m unittest tests/test_e2e.py -v
```
