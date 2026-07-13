# E2E Test Suite Status: READY

This file serves as a marker indicating that the E2E test suite has been successfully verified, resolved, and is ready for integration.

## 1. Test Suite Summary

*   **Total Test Cases:** 50
*   **Passed:** 50
*   **Failed:** 0
*   **Errors:** 0

---

## 2. Test Runner Command

Run the E2E test suite using the virtual environment command below:

```powershell
.\.venv\Scripts\python -m unittest tests/test_e2e.py -v
```

---

## 3. Coverage Checklist

### Feature Coverage
- [x] **F1: API RTC Batching & Async Clients**
  - Chunk-processing (100-item chunks)
  - Async/gather calling logic
  - Timeout, Connection, and HTTP Error fallbacks
  - Cache integration during batch processing
- [x] **F2: Offline Fallback Matching & Exception NCMs**
  - Anexo I, VII, VIII, XV matching logic
  - Exception matching (`EXCECOES_LC214` - e.g. NCM `34013000` liquid soap)
  - CFOP/ZFM/Export overrides
  - CRT=1 (Simples Nacional) rules
- [x] **F3: Credentials Management & Fallback Logging**
  - Loading from environment variables
  - Loading from files with `=` or stacked formatting
  - Missing credentials logging warning
  - Database and TIPI file load failure logging warnings
- [x] **F4: Tax Reform Tags Compliance & Date Rules**
  - Crossover date rules (Pre vs. Post `03/Aug/2026`)
  - XML tag extraction (`cClassTrib`, `vIBS`, `vCBS`)
  - Validation alerts for missing tags

### Architectural Quality
- [x] **Tier 1 (Feature Coverage):** 20 tests (5 per feature) verifying functional logic.
- [x] **Tier 2 (Boundary & Corner cases):** 20 tests (5 per feature) verifying boundary safety.
- [x] **Tier 3 (Cross-Feature combinations):** 5 tests verifying inter-system behavior.
- [x] **Tier 4 (Real-world Workloads):** 5 tests verifying SPED, deduplication, and app integration workloads.
- [x] **Sandboxed Sandbox:** SQLite test cache DB redirects, cleared env patchers, and mocked Path.home/Streamlit.
