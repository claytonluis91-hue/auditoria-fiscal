# Progress — 2026-07-12

## Heartbeat
Last visited: 2026-07-12T21:50:00Z

## Current Milestone
- Milestone 5: Verification & Hardening (Challenger 1 Run)

## Status Summary
- Created `tests/test_adversarial.py` containing Tier 5 adversarial cases.
- Completed white-box code-coverage review of `motor.py` and `app.py`.
- Identified 5 critical bug vectors and 1 code duplication issue.
- Documented findings in the Gap Report below.

---

## Gap Report (Milestone 5)

### ADV-01: Number Formatting Vulnerability in `to_float`
- **Location**: `motor.py` (lines 76-80)
- **Vulnerability**: 
  ```python
  def to_float(val):
      try:
          return float(str(val).replace(',', '.'))
      except (ValueError, TypeError):
          return 0.0
  ```
- **Analysis**: If the input string contains thousands separators (e.g., `"1.234,56"`), replacing only `","` with `"."` transforms it into `"1.234.56"`. This is not a valid float string, causing the parsing to raise a `ValueError` and silently fall back to `0.0`. This leads to incorrect tax calculations and missing revenues.
- **Severity**: High (financial calculations impact).
- **Mitigation**: Implement a robust number formatter that removes thousands separator dots before replacing commas.

### ADV-02: Streamlit Regex Invalidation via Filter Input
- **Location**: `app.py` (line 276)
- **Vulnerability**: 
  ```python
  mask = df.apply(lambda col: col.astype(str).str.contains(busca, case=False, na=False))
  ```
- **Analysis**: The `pandas.Series.str.contains` function defaults to regular expression matching (`regex=True`). If a user inputs standard characters that double as regex metacharacters (e.g., `[`, `(`, `*`, `+`) in the page-level filter input box, compilation fails with `re.error` (e.g., *unterminated character set*), resulting in a full Streamlit application crash.
- **Severity**: Medium (denial of service/usability).
- **Mitigation**: Pass `regex=False` inside the `str.contains` call.

### ADV-03: API RTC Batch Blast Radius on Parse Error
- **Location**: `motor.py` (lines 797, 854-857)
- **Vulnerability**: 
  ```python
  "baseCalculo": float(item['valor']) if pd.notna(item['valor']) else 0.0
  ```
- **Analysis**: If a single item in a batch of 100 has a malformed string value (e.g., `"invalid_value"`) for the `valor` field, `simular_calculadora_rtc_lote` raises a `ValueError` during payload construction. The broad `except (ValueError, KeyError, TypeError) as err:` block catches the error at the chunk level and returns `"❌ Erro de Parse"` for *every* item in that chunk, failing the entire batch due to a single bad item.
- **Severity**: High (unnecessary failures under volume).
- **Mitigation**: Sanitize or isolate item parsing inside the list comprehension using a safe parse function so a single bad value does not fail the entire batch.

### ADV-04: Broad Exception Hiding in `verificar_obrigatoriedade_ibs_cbs`
- **Location**: `motor.py` (lines 348-360)
- **Vulnerability**: 
  ```python
  def verificar_obrigatoriedade_ibs_cbs(dh_emi, xml_cClass, xml_vIBS, xml_vCBS):
      if not dh_emi: return "🟢 Antes da Reforma"
      try:
          from datetime import datetime
          dt_emi = datetime.fromisoformat(dh_emi[:19])
          corte = datetime(2026, 8, 3)
          if dt_emi >= corte:
              if not xml_cClass or float(xml_vIBS) == 0.0:
                  return "🚨 Faltam Tags IBS/CBS (NT 2025.002)"
              return "✅ Tags Presentes"
          return "🟢 Antes da Reforma"
      except:
          return "⚠️ Data Inválida"
  ```
- **Analysis**: When `xml_vIBS` is `None` (a missing tag scenario), `float(None)` raises a `TypeError` inside the `try:` block. This error is caught by the broad `except:`, returning `"⚠️ Data Inválida"` even if the date is perfectly valid (e.g., `"2026-08-04T12:00:00"`). This hides a critical missing-tag error under a date warning.
- **Severity**: Medium (incorrect compliance classification).
- **Mitigation**: Isolate float conversions from date parsing or catch specific errors (`ValueError`, `TypeError`) for each step separately.

### ADV-05: Missing NCM Column Crash in `auditar_df` Fallback
- **Location**: `app.py` (lines 228-230)
- **Vulnerability**: 
  ```python
  cClassTrib, desc, status, cst, origem, val_tipi, imposto_atual, imposto_futuro, v_ibs, v_cbs = motor.classificar_item(
      row, mapa_lei, df_regras_json, df_tipi, a_ibs, a_cbs, crt
  )
  ```
- **Analysis**: If a DataFrame is processed without the `"NCM"` column (e.g. from a file import with missing headers), `motor.classificar_itens_lote` throws a `KeyError`. The outer `try...except` block in `app.py` catches this, but then immediately calls `motor.classificar_item` inside a loop on the same rows, raising `KeyError: 'NCM'` again without handling, crashing the Streamlit page.
- **Severity**: High (unhandled exception crash).
- **Mitigation**: Pre-validate the existence of required columns like `"NCM"` before starting the audit, or catch exceptions within the fallback loop.

### ADV-06: Redundant Function Declarations in `motor.py`
- **Location**: `motor.py` (lines 118-208)
- **Vulnerability**: Duplicate function declarations.
  - `extrair_regras`: defined twice (lines 118-139 and lines 162-183)
  - `carregar_base_legal`: defined twice (lines 141-147 and lines 185-191)
  - `verificar_seletivo`: defined twice (lines 149-151 and lines 193-195)
  - `obter_cst_final`: defined twice (lines 153-160 and lines 197-208)
- **Analysis**: While Python's import system resolves duplicates by using the latest definition, the first definition of `obter_cst_final` (lines 153-160) contains a logic bug where it returns a DataFrame (`return pd.DataFrame(columns=['Busca'])`) instead of a string. Redundancies make the code difficult to maintain and audit.
- **Severity**: Low (code quality).
- **Mitigation**: Remove the duplicate blocks from `motor.py`.

---

## Adversarial Test Suite Details
We created `tests/test_adversarial.py` containing 6 unit test cases directly testing these vulnerabilities:
1. `test_adv_to_float_european_format_fails`: Asserts `to_float("1.234,56")` returns `0.0` (failing behavior).
2. `test_adv_app_pagination_regex_injection_crash`: Asserts that pandas `str.contains` with search pattern `[` throws a regex compiling error.
3. `test_adv_batch_simulation_blast_radius_failure`: Asserts that one non-numeric value in a batch causes all items in the batch to fail simulation.
4. `test_adv_verificar_obrigatoriedade_xml_vIBS_none_hides_error`: Asserts that `verificar_obrigatoriedade_ibs_cbs` returns `"⚠️ Data Inválida"` when `xml_vIBS` is `None` (hiding the tag error).
5. `test_adv_auditar_df_missing_ncm_column_crash`: Asserts that `app.auditar_df` raises an unhandled `KeyError` when missing the `"NCM"` column.
6. `test_adv_motor_redefinition_active`: Verifies duplicate function occurrences in `motor.py`.
