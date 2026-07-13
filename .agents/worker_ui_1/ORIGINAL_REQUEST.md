## 2026-07-12T21:35:56Z
Your task is to implement Milestone 4: UI Integration & Error Handling.
Please run as a Worker subagent in working directory: c:\Users\Clayton\Documents\PROGRAMAS PYTHON\AUDITORIA-FISCAL - v2\.agents\worker_ui_1.
Read worker_ui_1/BRIEFING.md and worker_ui_1/progress.md for context.

Your tasks:
1. In `app.py`:
   - Refactor `auditar_df(df, a_ibs, a_cbs, crt="3")` (lines 198-259) to replace the sequential `for i, row in df.iterrows()` loop with a single optimized call to `motor.classificar_itens_lote(...)`.
   - Wrap the call in a Streamlit spinner `with st.spinner("🤖 Analisando regras (API Primária + Offline Fallback)..."):` instead of the old progress bar (since classificar_itens_lote runs all items concurrently/offline cache and doesn't support sequential step updating in app).
   - Refactor Mode 4 (Calculadora Online RTC, lines 841-865) to compile all items into a list of dicts, call `motor.simular_calculadora_rtc_lote(...)` inside a nested event loop:
     ```python
     import asyncio
     itens_lote = [
         {"ncm": row['NCM'], "cfop": row['CFOP'], "valor": row.get('Valor', 100.0)}
         for _, row in df_unicos.iterrows()
     ]
     loop = asyncio.new_event_loop()
     try:
         resultados_api = loop.run_until_complete(
             motor.simular_calculadora_rtc_lote(
                 itens_lote, url_api,
                 municipio=int(municipio_rtc), uf=uf_rtc
             )
         )
     finally:
         loop.close()
     for idx, resp in enumerate(resultados_api):
         resp['NCM'] = itens_lote[idx]['ncm']
         resp['CFOP'] = itens_lote[idx]['cfop']
         resp['Valor'] = itens_lote[idx]['valor']
     ```
     This completely replaces the slow sequential loop.
2. Run existing unit tests (`.\.venv\Scripts\python -m unittest discover -s tests -v`) and E2E tests (`.\.venv\Scripts\python -m unittest tests/test_e2e.py -v`) to verify that the UI integration works perfectly and passes all tests.
3. Record all modified files, test outputs, and issues in c:\Users\Clayton\Documents\PROGRAMAS PYTHON\AUDITORIA-FISCAL - v2\.agents\worker_ui_1\progress.md.
4. Report back when finished by writing a handoff.md and sending a message to parent (Conversation ID: 8a36189f-ebd3-4af6-8c44-6b54060e51d6).

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A Forensic Auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.
