## 2026-07-12T21:33:06Z

Act as the Implementation Worker. Your mission is to implement Milestone 4: UI Integration & Error Handling.

Your tasks:
1. In `app.py`, refactor `auditar_df` to utilize `motor.classificar_itens_lote` instead of iterating sequentially over the dataframe calling `motor.classificar_item` and `motor.simular_calculadora_rtc`. This will allow the application to leverage the batch async and caching capabilities.
2. In `app.py` Mode 4 (Calculadora Online RTC), refactor the simulation loop to package all items and call `motor.simular_calculadora_rtc_lote` in bulk instead of running `motor.simular_calculadora_rtc` in a synchronous loop.
3. In `motor.py` (specifically `ler_credenciais` or dynamic settings) and `app.py`, support reading credentials from `st.session_state` if they are not present in variables of environment, secrets, or txt files.
4. In `app.py` sidebar, add a configuration input for the user to manually enter `RTC_CLIENT_ID` and `RTC_CLIENT_SECRET` if they are missing, and save them in `st.session_state` for immediate use.
5. In `app.py` and `motor.py`, ensure that all API exceptions are captured, logged via `logging.warning()`, and presented to the user viaStreamlit visual alerts, never silencing errors.
6. Verify layout and design rules from `AGENTS.md` (e.g. glassmorphism visual rules, badges for status, Inter font).
7. Run the test suites using the local virtual environment:
   `.\.venv\Scripts\python -m unittest discover -s tests -v`
   Make sure all unit and E2E tests pass.

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A Forensic Auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

Your working directory is `c:\Users\Clayton\Documents\PROGRAMAS PYTHON\AUDITORIA-FISCAL - v2\.agents\worker_impl`. Update your `progress.md` after each step and write a handoff report in `handoff.md` in your folder.
