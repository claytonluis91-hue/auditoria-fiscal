## 2026-07-12T16:53:23Z
Act as the E2E Testing Worker. Your mission is to implement Milestone 1: E2E Test Suite & Infra. You are replacing a previously stalled worker.

Your tasks:
1. Create a new test suite file `tests/test_e2e.py` containing at least 49 test cases matching the 4-tier methodology (N = 4 main features):
   - Feature 1 (F1): API RTC Batching & Async Clients.
   - Feature 2 (F2): Offline Fallback matching (`classificacao_tributaria.json` and `EXCECOES_LC214`).
   - Feature 3 (F3): Credentials management and warning logging.
   - Feature 4 (F4): Tax Reform Tags compliance and date rules (Alerts for XML >= 03/Aug/2026).
   - Tier 1 (Feature Coverage): at least 20 tests (5 per feature).
   - Tier 2 (Boundary & Corner cases): at least 20 tests (5 per feature).
   - Tier 3 (Cross-Feature combinations): at least 4 tests.
   - Tier 4 (Real-world Workloads): at least 5 application scenarios.
   
2. Ensure the tests are opaque-box, requirement-driven, and test the API integration and rules using public APIs of `motor.py` and `app.py` helper functions. You can mock or patch remote network requests to `consumo.tributos.gov.br`.
3. Verify that the tests run using the virtual environment command:
   `.\.venv\Scripts\python -m unittest tests/test_e2e.py -v`
   Document the test runner execution and output.
4. Create `TEST_INFRA.md` at the project root following the template in AGENTS.md.
5. Publish `TEST_READY.md` at the project root.
6. Verify layout compliance: no project code or test files are written to `.agents/`.

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A Forensic Auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Your working directory is `c:\Users\Clayton\Documents\PROGRAMAS PYTHON\AUDITORIA-FISCAL - v2\.agents\worker_e2e_2`. Write your `progress.md` after each step and write a soft handoff report in `handoff.md` in your folder.
