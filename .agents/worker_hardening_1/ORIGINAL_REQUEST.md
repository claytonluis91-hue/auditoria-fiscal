## 2026-07-12T21:52:51Z

Your task is to fix the 6 bugs identified in Challenger 1's Gap Report (Milestone 5) and verify them using the test suites.
Please run as a Worker subagent in working directory: c:\Users\Clayton\Documents\PROGRAMAS PYTHON\AUDITORIA-FISCAL - v2\.agents\worker_hardening_1.
Read worker_hardening_1/BRIEFING.md and worker_hardening_1/progress.md for context.

Your tasks:
1. In `motor.py`:
   - Fix ADV-01: In `to_float`, if the string contains both a dot and a comma, or if it has a thousands separator (e.g. "1.234,56"), replace or remove the dots before replacing the comma with a dot. A robust way is to strip whitespace, check if the string format looks like European format, remove dots, and replace commas. E.g.:
     ```python
     def to_float(val):
         if val is None:
             return 0.0
         val_str = str(val).strip()
         try:
             # Remove thousands separator dots if it looks like "1.234,56" or "123.456,78"
             if ',' in val_str and '.' in val_str:
                 # Check if comma is after dot (European style)
                 if val_str.rfind(',') > val_str.rfind('.'):
                     val_str = val_str.replace('.', '')
             val_str = val_str.replace(',', '.')
             return float(val_str)
         except (ValueError, TypeError):
             return 0.0
     ```
   - Fix ADV-03: In `simular_calculadora_rtc_lote`, when building the payload list for the items, make sure that `to_float` is called safely on each item's value, and if it fails or if the value is malformed, handle it gracefully on a per-item level rather than failing the entire batch calculation.
   - Fix ADV-04: In `verificar_obrigatoriedade_ibs_cbs`, parse the date first. If it's valid, check the tags. Do not let `TypeError` on float conversion of `xml_vIBS` fall back into the date error block. E.g.:
     ```python
     def verificar_obrigatoriedade_ibs_cbs(dh_emi, xml_cClass, xml_vIBS, xml_vCBS):
         if not dh_emi: return "🟢 Antes da Reforma"
         try:
             from datetime import datetime
             dt_emi = datetime.fromisoformat(dh_emi[:19])
             corte = datetime(2026, 8, 3)
         except Exception:
             return "⚠️ Data Inválida"
             
         if dt_emi >= corte:
             try:
                 vibs_val = float(xml_vIBS) if xml_vIBS is not None and str(xml_vIBS).strip() != "" else 0.0
             except (ValueError, TypeError):
                 vibs_val = 0.0
             if not xml_cClass or vibs_val == 0.0:
                 return "🚨 Faltam Tags IBS/CBS (NT 2025.002)"
             return "✅ Tags Presentes"
         return "🟢 Antes da Reforma"
     ```
   - Fix ADV-06: Remove the duplicate definitions of `extrair_regras` (lines 118-139), `carregar_base_legal` (lines 141-147), `verificar_seletivo` (lines 149-151), and `obter_cst_final` (lines 153-160) to keep the file clean.
2. In `app.py`:
   - Fix ADV-02: In `exibir_dataframe_paginado` (lines 281-293), add `regex=False` inside `str.contains(...)` call.
   - Fix ADV-05: In `auditar_df`, check if the input DataFrame has the `"NCM"` column. If it doesn't, write an error message to the log, display a warning or error to the user, and return `df` cleanly without starting the calculation loops.
3. Run all unit tests (`.\.venv\Scripts\python -m unittest discover -s tests -v`), E2E tests (`.\.venv\Scripts\python -m unittest tests/test_e2e.py -v`), and adversarial tests (`.\.venv\Scripts\python -m unittest tests/test_adversarial.py -v`). Verify that all tests pass.
4. Record all modified files, test outputs, and issues in c:\Users\Clayton\Documents\PROGRAMAS PYTHON\AUDITORIA-FISCAL - v2\.agents\worker_hardening_1\progress.md.
5. Report back when finished by writing a handoff.md and sending a message to parent (Conversation ID: 8a36189f-ebd3-4af6-8c44-6b54060e51d6).

MANDATORY INTEGRITY WARNING:
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A Forensic Auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.
