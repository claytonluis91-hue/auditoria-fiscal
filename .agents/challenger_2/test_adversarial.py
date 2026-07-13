import unittest
import sys
import os
import pandas as pd
import xml.etree.ElementTree as ET
import io
import sqlite3

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import motor
import app

class TestAdversarialGaps(unittest.TestCase):

    def test_gap_1_to_float_with_thousand_separator(self):
        """
        Adversarial Test: to_float should correctly parse Portuguese formatted numbers with thousand separators.
        e.g., '1.234,56' -> 1234.56.
        Currently, replace(',', '.') turns it into '1.234.56', which fails float conversion and silently returns 0.0.
        """
        val_str = "1.234,56"
        result = motor.to_float(val_str)
        # This will fail under the current implementation because it returns 0.0
        self.assertEqual(result, 1234.56, f"Expected 1234.56 but got {result}")

    def test_gap_2_zero_rated_false_positive_post_reform(self):
        """
        Adversarial Test: verificar_obrigatoriedade_ibs_cbs should not flag zero-rated products post-reform
        as missing tags if the cClass is present and vIBS/vCBS are correctly 0.0.
        Currently, it returns '🚨 Faltam Tags IBS/CBS (NT 2025.002)' if xml_vIBS == 0.0,
        which is a false positive for tax-exempt/zero-rated items post-reform.
        """
        dh_emi = "2026-08-04T12:00:00"
        xml_cclass = "200003" # Anexo I (Zero rate)
        xml_vibs = 0.0
        xml_vcbs = 0.0
        
        status = motor.verificar_obrigatoriedade_ibs_cbs(dh_emi, xml_cclass, xml_vibs, xml_vcbs)
        # This will fail under the current implementation because it returns '🚨 Faltam Tags IBS/CBS (NT 2025.002)'
        self.assertEqual(status, "✅ Tags Presentes", f"Expected '✅ Tags Presentes' but got '{status}'")

    def test_gap_3_pis_cofins_ignored_in_sped(self):
        """
        Adversarial Test: processar_sped_geral should extract PIS/COFINS values from SPED lines.
        Currently, it hardcodes 'vPIS': 0.0 and 'vCOFINS': 0.0, leading to tax computation discrepancies.
        """
        sped_content = (
            "|0000|LECD|01012026|31122026|EMPRESA TESTE SPED|12345678000195|||\n"
            "|0200|PROD01|Arroz Polido|||UN||10063021||||\n"
            "|C100|1|0|12345|00|00|00|001|12345678901234567890123456789012345678901234|01012026|01012026|100.00|0.00|0.00|0.00|0.00|0.00|0.00||\n"
            "|C170|01|PROD01|1.0|UN|100.00|100.00|0.00|0.00|5102|00|0.00|0.00|0.00|0.00|18.00|||||||||100.00|1.65||||1.65|100.00|7.60||||7.60|\n"
        )
        # In SPED Fiscal C170:
        # campos[25] = VL_BC_PIS = 100.00, campos[30] = VL_PIS = 1.65
        # campos[31] = VL_BC_COFINS = 100.00, campos[36] = VL_COFINS = 7.60
        
        arquivo = io.BytesIO(sped_content.encode("latin-1"))
        arquivo.name = "sped.txt"
        arquivo.getvalue = lambda: sped_content.encode("latin-1")
        
        _, vendas, _ = motor.processar_sped_geral(arquivo)
        self.assertEqual(len(vendas), 1)
        # These will fail under current implementation because they are hardcoded to 0.0
        self.assertEqual(vendas[0]["vPIS"], 1.65, f"Expected vPIS 1.65 but got {vendas[0]['vPIS']}")
        self.assertEqual(vendas[0]["vCOFINS"], 7.60, f"Expected vCOFINS 7.60 but got {vendas[0]['vCOFINS']}")

    def test_gap_4_classificar_item_value_error(self):
        """
        Adversarial Test: classificar_item should gracefully handle non-numeric values in row['Valor']
        rather than raising ValueError.
        """
        row = {'NCM': '10063021', 'CFOP': '5102', 'Valor': 'invalid_value'}
        mapa = motor.carregar_base_legal()
        df_json = motor.carregar_json_regras()
        
        try:
            res = motor.classificar_item(row, mapa, df_json, pd.DataFrame(), 0.177, 0.088)
            # Check if it fallback or defaults Valor to 0 without raising ValueError
            self.assertEqual(res[6], 0.0) # imposto_atual
        except ValueError as exc:
            self.fail(f"classificar_item raised ValueError: {exc}")

    def test_gap_5_nan_handling_in_ncm_and_cfop(self):
        """
        Adversarial Test: classificar_item should handle NaN/None values in NCM/CFOP without breaking
        or using literal 'nan' or 'None' strings.
        """
        row = {'NCM': float('nan'), 'CFOP': None, 'Valor': 100.0}
        mapa = motor.carregar_base_legal()
        df_json = motor.carregar_json_regras()
        
        cclass, _, status, _, origem, _, _, _, _, _ = motor.classificar_item(row, mapa, df_json, pd.DataFrame(), 0.177, 0.088)
        self.assertEqual(cclass, "000001")
        self.assertEqual(status, "PADRAO")
        # Ensure it doesn't process "nan" or "None" as a valid NCM prefix (e.g. matching "No" or something)
        self.assertNotIn("nan", origem.lower())
        self.assertNotIn("none", origem.lower())

    def test_gap_6_programmatic_duplicate_definitions(self):
        """
        Adversarial Test: Inspect motor.py to verify that duplicate functions are not defined.
        Duplicate definitions waste resources, confuse linting tools, and hide bugs.
        """
        with open(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "motor.py")), "r", encoding="utf-8") as f:
            code = f.read()
        
        # Count the occurrences of 'def obter_cst_final'
        cst_count = code.count("def obter_cst_final")
        self.assertEqual(cst_count, 1, f"Found {cst_count} occurrences of def obter_cst_final in motor.py")

        # Count the occurrences of 'def extrair_regras'
        regras_count = code.count("def extrair_regras")
        self.assertEqual(regras_count, 1, f"Found {regras_count} occurrences of def extrair_regras in motor.py")

if __name__ == "__main__":
    unittest.main()
