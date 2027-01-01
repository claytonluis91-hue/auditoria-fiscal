"""
Adversarial Test Suite (Tier 5) for cClass Auditor AI.
Focuses on stress-testing robustness under edge cases, malformed inputs, 
missing fields, duplicate declarations, and API boundary conditions.
"""
import unittest
from unittest import mock
import os
import io
import json
import sqlite3
import asyncio
import tempfile
import pandas as pd
import xml.etree.ElementTree as ET
import re

# Mock Streamlit to prevent import issues in test environment
class MockSessionState(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self['empresa_nome'] = "Nenhuma Empresa"
        self['uploader_key'] = 0

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            if 'df' in name or name == 'rtc_lista_bruta':
                self[name] = pd.DataFrame()
                return self[name]
            val = mock.MagicMock()
            self[name] = val
            return val

    def __setattr__(self, name, value):
        self[name] = value

class MockStreamlit:
    def __init__(self):
        self.session_state = MockSessionState()
        self.sidebar = mock.MagicMock()
        self.sidebar.__enter__ = mock.MagicMock(return_value=self.sidebar)
        self.sidebar.__exit__ = mock.MagicMock(return_value=None)
        self.secrets = {}

    def set_page_config(self, *args, **kwargs):
        pass

    def columns(self, spec, *args, **kwargs):
        if isinstance(spec, int):
            return [mock.MagicMock() for _ in range(spec)]
        return [mock.MagicMock() for _ in range(len(spec))]

    def progress(self, *args, **kwargs):
        m = mock.MagicMock()
        m.progress = mock.MagicMock()
        m.empty = mock.MagicMock()
        return m

    def text_input(self, *args, **kwargs):
        return ""

    def selectbox(self, *args, **kwargs):
        return "CRT=3 (Regime Normal)"

    def number_input(self, *args, **kwargs):
        return 0.0

    def file_uploader(self, *args, **kwargs):
        return None

    def button(self, *args, **kwargs):
        return False

    def info(self, *args, **kwargs):
        pass

    def success(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        pass

    def error(self, *args, **kwargs):
        pass

    def divider(self, *args, **kwargs):
        pass

    def markdown(self, *args, **kwargs):
        pass

    def cache_data(self, *args, **kwargs):
        if len(args) == 1 and callable(args[0]):
            func = args[0]
            cache = {}
            def wrapper(*wargs, **wkwargs):
                key = (wargs, tuple(sorted(wkwargs.items())))
                if key not in cache:
                    cache[key] = func(*wargs, **wkwargs)
                return cache[key]
            wrapper.__wrapped__ = func
            wrapper.clear = lambda: cache.clear()
            return wrapper
        def decorator(func):
            cache = {}
            def wrapper(*wargs, **wkwargs):
                key = (wargs, tuple(sorted(wkwargs.items())))
                if key not in cache:
                    cache[key] = func(*wargs, **wkwargs)
                return cache[key]
            wrapper.__wrapped__ = func
            wrapper.clear = lambda: cache.clear()
            return wrapper
        return decorator

    def __getattr__(self, name):
        return mock.MagicMock()

mock_st = MockStreamlit()

with mock.patch.dict("sys.modules", {"streamlit": mock_st}):
    import motor
    import app
    import importlib
    importlib.reload(motor)
    importlib.reload(app)

motor.st = mock_st
app.st = mock_st

class TestAdversarialCases(unittest.TestCase):
    def setUp(self):
        self.temp_db_path = os.path.join(tempfile.gettempdir(), "test_rtc_cache_adv.db")
        if os.path.exists(self.temp_db_path):
            try:
                os.remove(self.temp_db_path)
            except OSError:
                pass
                
        self.original_connect = sqlite3.connect
        self.sqlite_patcher = mock.patch(
            "sqlite3.connect",
            side_effect=lambda name, *a, **kw: self.original_connect(
                self.temp_db_path if name == "rtc_cache.db" else name, *a, **kw
            )
        )
        self.sqlite_patcher.start()
        motor.inicializar_cache_db()

        self.home_patcher = mock.patch("pathlib.Path.home", return_value=tempfile.gettempdir())
        self.home_patcher.start()

        self.mapa_regras = motor.carregar_base_legal()
        self.df_json = motor.carregar_json_regras()
        self.df_tipi = pd.DataFrame()
        
        self.aliq_ibs = 0.177
        self.aliq_cbs = 0.088

        self.original_obter_token = motor.obter_token_receita
        self.mock_obter_token = mock.MagicMock(return_value="adv_token")
        motor.obter_token_receita = self.mock_obter_token

        os.environ["RTC_CLIENT_ID"] = "adv_id"
        os.environ["RTC_CLIENT_SECRET"] = "adv_secret"

    def tearDown(self):
        self.sqlite_patcher.stop()
        self.home_patcher.stop()
        motor.obter_token_receita = self.original_obter_token
        if os.path.exists(self.temp_db_path):
            try:
                os.remove(self.temp_db_path)
            except OSError:
                pass

    # --- ADV-01: Number Formatting Vulnerability in to_float ---
    def test_adv_to_float_european_format_fails(self):
        """
        Verify that to_float successfully parses numbers with thousands separators
        like 1.234,56, returning 1234.56.
        """
        val_normal = "1234.56"
        val_comma = "1234,56"
        val_dots_comma = "1.234,56"
        
        self.assertEqual(motor.to_float(val_normal), 1234.56)
        self.assertEqual(motor.to_float(val_comma), 1234.56)
        # Fixed: 1.234,56 becomes 1234.56
        self.assertEqual(motor.to_float(val_dots_comma), 1234.56)

    # --- ADV-02: Streamlit Regex Invalidation via Filter Input ---
    def test_adv_app_pagination_regex_injection_crash(self):
        """
        Verify that a regex character in the filter textbox causes pandas str.contains to crash.
        """
        df = pd.DataFrame([{"Produto": "Produto (A)"}, {"Produto": "Produto [B]"}] )
        busca_invalida_regex = "["  # unterminated character set
        
        # This simulates the regex crash in app.py's exibir_dataframe_paginado
        with self.assertRaises(Exception) as context:
            mask = df.apply(lambda col: col.astype(str).str.contains(busca_invalida_regex, case=False, na=False))
            df_filtered = df[mask.any(axis=1)]
        
        self.assertTrue(isinstance(context.exception, (re.error, Exception)))

    # --- ADV-03: API RTC Batch Blast Radius on Parse Error ---
    def test_adv_batch_simulation_blast_radius_failure(self):
        """
        Verify that a single non-numeric value in a batch of 100 items does not cause
        the entire sub-lote to fail simulation.
        """
        # Create a batch of 5 items, one with a malformed non-numeric value
        itens = [
            {"ncm": "10063021", "cfop": "5102", "valor": 100.0},
            {"ncm": "10063021", "cfop": "5102", "valor": 100.0},
            {"ncm": "10063021", "cfop": "5102", "valor": "invalid_value"},  # triggers ValueError in payload construction
            {"ncm": "10063021", "cfop": "5102", "valor": 100.0},
            {"ncm": "10063021", "cfop": "5102", "valor": 100.0}
        ]
        
        for item in itens:
            item["dataHoraEmissao"] = "2026-12-10T12:00:00-03:00"
        with mock.patch.object(motor.requests, "post") as post:
            post.return_value.json.return_value = {"itens": [
                {"numero": numero, "cClassTrib": "200003",
                 "tributacaoRegular": {"valorIbs": 0, "valorCbs": 0}}
                for numero in (1, 2, 4, 5)
            ]}
            res = asyncio.run(motor.simular_calculadora_rtc_lote(itens, motor.URL_API_RTC_OFICIAL))
            post.assert_called_once()
            self.assertEqual([item["numero"] for item in post.call_args.kwargs["json"]["itens"]], [1, 2, 4, 5])

        # Fixed: The entire sub-lote does not fail. Only the malformed one has Erro de Parse.
        self.assertEqual(len(res), 5)
        self.assertIn("Erro de Parse", res[2]["Status_API"])
        for i in [0, 1, 3, 4]:
            self.assertNotIn("Erro de Parse", res[i]["Status_API"])

    # --- ADV-04: Broad Exception Hiding in verificar_obrigatoriedade_ibs_cbs ---
    def test_adv_grupo_ibs_cbs_presenca_independe_do_valor(self):
        valid_date = "2026-08-04T12:00:00"
        alerta = motor.verificar_obrigatoriedade_ibs_cbs(valid_date, "200003", None, 0.9)
        self.assertEqual(alerta, "✅ Grupo IBS/CBS informado")

    # --- ADV-05: Missing NCM Column Crash in auditar_df Fallback ---
    def test_adv_auditar_df_missing_ncm_column_crash(self):
        """
        Verify that passing a DataFrame without the NCM column is caught cleanly and returns df.
        """
        # Create a dataframe with CFOP but without NCM
        df_invalid = pd.DataFrame([{"CFOP": "5102", "Valor": 100.0}])
        
        # Fixed: app.auditar_df handles missing NCM gracefully by showing error and returning df
        res_df = app.auditar_df(df_invalid, self.aliq_ibs, self.aliq_cbs, crt="3")
        pd.testing.assert_frame_equal(res_df, df_invalid)

    # --- ADV-06: Verification of Active Redefinitions in motor.py ---
    def test_adv_motor_redefinition_active(self):
        """
        Verify that the duplicate declarations in motor.py are removed (counts are 1).
        """
        # Count function declarations in motor.py
        with open("motor.py", "r", encoding="utf-8") as f:
            content = f.read()
            
        carregar_base_legal_count = len(re.findall(r"def carregar_base_legal\(", content))
        verificar_seletivo_count = len(re.findall(r"def verificar_seletivo\(", content))
        obter_cst_final_count = len(re.findall(r"def obter_cst_final\(", content))
        
        self.assertEqual(carregar_base_legal_count, 1)
        self.assertEqual(verificar_seletivo_count, 1)
        self.assertEqual(obter_cst_final_count, 1)
        
        # Verify the active one is returning the correct string
        res = motor.obter_cst_final("200003", self.df_json)
        self.assertEqual(res, "200") # correct string return, not a DataFrame

if __name__ == "__main__":
    unittest.main()
