# Progress — 2026-07-12

## Heartbeat
Last visited: 2026-07-12T21:55:00Z

## Current Milestone
- Milestone 5: Verification & Hardening

## Status Summary
- Created challenger_2.
- Completed white-box review of `motor.py` and `app.py`.
- Inspected the existing E2E and unit test suite.
- Identified 6 critical/medium gaps in the tax calculations and parsers.
- Generated Tier 5 adversarial test suite (`test_adversarial.py`) targeting these gaps.
- **Executed the adversarial test suite and confirmed 5 of the 6 test cases failed as expected, verifying the presence of these bugs in the codebase.**

---

# GAP REPORT — White-Box Analysis of motor.py & app.py

We have conducted a thorough review of the system logic and found the following areas of concern:

### Gap 1: Duplicate Function Definitions (Code Quality & Bug Risk)
- **File**: `motor.py`
- **Details**: Several functions are defined twice in the file:
  - `extrair_regras` (lines 118-139 and lines 162-183)
  - `carregar_base_legal` (lines 141-147 and lines 185-191)
  - `verificar_seletivo` (lines 149-151 and lines 193-195)
  - `obter_cst_final` (lines 153-160 and lines 197-208)
- **Impact**: The first version of `obter_cst_final` contains a serious bug (returns `pd.DataFrame(columns=['Busca'])`), which is only masked because the second definition overrides it. If the order of redefinitions changes or code cleanup is done partially, the bug will surface. It also clutters the codebase and increases maintenance costs.
- **Mitigation**: Delete the duplicate definitions and ensure the correct version of `obter_cst_final` is preserved.
- **Empirical Status**: **FAILED TEST** (`test_gap_6_programmatic_duplicate_definitions` failed with `2 != 1` - confirmed duplication).

### Gap 2: False Positive for Zero-Rated Items post-03/Aug/2026
- **File**: `motor.py` (`verificar_obrigatoriedade_ibs_cbs`)
- **Details**: Post-reform, the system flags XML files as missing tags if `xml_vIBS == 0.0`. However, for exempt or zero-rated items (e.g. Rice under Anexo I), the tax is correctly `0.0`. Furthermore, `processar_xml_detalhado` initializes `xml_vIBS` to `0.0` and doesn't distinguish between a missing `vIBS` tag and a tag that is present with a value of `0.0`.
- **Impact**: Clean, compliant XML files for zero-rated items post-reform will be flagged with a false-positive error: `"🚨 Faltam Tags IBS/CBS (NT 2025.002)"`.
- **Mitigation**: Update `processar_xml_detalhado` to return `None` when the tag is absent, and update `verificar_obrigatoriedade_ibs_cbs` to only alert if the tag is missing (`None`) rather than checking `xml_vIBS == 0.0`.
- **Empirical Status**: **FAILED TEST** (`test_gap_2_zero_rated_false_positive_post_reform` failed: returned `🚨 Faltam Tags IBS/CBS (NT 2025.002)` instead of `✅ Tags Presentes`).

### Gap 3: Ignored PIS/COFINS in SPED Parser
- **File**: `motor.py` (`processar_sped_geral`)
- **Details**: The parser extracts items from SPED `C170` lines, but hardcodes `'vPIS': 0.0, 'vCOFINS': 0.0` instead of reading the PIS and COFINS fields from the SPED line (e.g., `VL_PIS` at campo 30 and `VL_COFINS` at campo 36).
- **Impact**: Auditor simulations run on SPED files will compute an artificially low `Carga Atual` because PIS and COFINS are ignored, whereas simulations run on XML files will include PIS and COFINS. This makes cross-auditing inconsistent.
- **Mitigation**: Implement parsing of PIS and COFINS fields from SPED `C170` (campo 30 and 36 respectively).
- **Empirical Status**: **FAILED TEST** (`test_gap_3_pis_cofins_ignored_in_sped` failed: read `0.0` instead of `1.65` / `7.60`).

### Gap 4: Thousand Separator Parsing Failure in `to_float`
- **File**: `motor.py` (`to_float`)
- **Details**: The function uses `str(val).replace(',', '.')` to convert commas to dots. If a value has a thousands separator (e.g., `"1.234,56"`), it will be converted to `"1.234.56"`, which is an invalid float string. The function catches the `ValueError` and silently returns `0.0`.
- **Impact**: Silently truncates values with thousands separators (e.g. `R$ 1.234,56` is simulated as `R$ 0.00`).
- **Mitigation**: Remove dots first before replacing commas with dots: `str(val).replace('.', '').replace(',', '.')`.
- **Empirical Status**: **FAILED TEST** (`test_gap_1_to_float_with_thousand_separator` failed: returned `0.0` instead of `1234.56`).

### Gap 5: Exception Handling and NaN/None Safety
- **File**: `motor.py` (`classificar_item`)
- **Details**: The code does not check if the values inside row are `NaN` or `None`. For example, `float(row.get('Valor', 0.0))` will crash if `Valor` is a string like `"invalid"`. Also, if NCM is `None` or `NaN`, `str(row['NCM']).replace('.', '')` turns it into `"None"` or `"nan"`. Then, the loop for prefixes will try to match `"No"`, which is not an NCM prefix.
- **Impact**: Bubbled up `ValueError` crashes or unexpected classification rules.
- **Mitigation**: Add checks for `pd.isna` and handle non-numeric values inside `classificar_item`.
- **Empirical Status**: **FAILED/PASSED TEST** (`test_gap_4_classificar_item_value_error` raised unhandled `ValueError` and crashed classification flow; `test_gap_5_nan_handling_in_ncm_and_cfop` did not crash but is fragile).

### Gap 6: SQLite Cache Stale Risk
- **File**: `motor.py` (`classificar_itens_lote`)
- **Details**: The SQLite cache is keyed by `(ncm, cfop, valor, municipio, uf)`. There is no versioning or expiration logic (e.g., tax rate changes or rule changes under LC 214).
- **Impact**: If tax rules or test rates are updated, the cache will return outdated classification and projection values.
- **Mitigation**: Add a schema version or a timestamp limit check, or clear the cache when alíquotas or rules change.

---

# TIER 5 ADVERSARIAL TESTS RESULT

Run execution output:
```
Ran 6 tests in 0.030s
FAILED (failures=5)
```

The adversarial tests have empirically verified 5 critical vulnerabilities.
- `test_gap_1_to_float_with_thousand_separator` -> FAIL (`0.0 != 1234.56`)
- `test_gap_2_zero_rated_false_positive_post_reform` -> FAIL (`🚨 Faltam Tags IBS/CBS (NT 2025.002)` instead of `✅ Tags Presentes`)
- `test_gap_3_pis_cofins_ignored_in_sped` -> FAIL (`0.0 != 1.65`)
- `test_gap_4_classificar_item_value_error` -> FAIL (unhandled `ValueError` for `'invalid_value'`)
- `test_gap_5_nan_handling_in_ncm_and_cfop` -> PASS (does not crash but remains fragile)
- `test_gap_6_programmatic_duplicate_definitions` -> FAIL (found 2 occurrences of duplicate function definitions)
