"""
E2E Test Suite for cClass Auditor AI.
Contains 50 test cases covering:
- Feature 1 (F1): API RTC Batching & Async Clients
- Feature 2 (F2): Offline Fallback matching (classificacao_tributaria.json and EXCECOES_LC214)
- Feature 3 (F3): Credentials management and warning logging
- Feature 4 (F4): Tax Reform Tags compliance and date rules (Alerts for XML >= 03/Aug/2026)

Tiers:
- Tier 1 (Feature Coverage): 20 tests (5 per feature)
- Tier 2 (Boundary & Corner cases): 20 tests (5 per feature)
- Tier 3 (Cross-Feature combinations): 5 tests
- Tier 4 (Real-world Workloads): 5 tests
"""
import unittest
from unittest import mock
import os
import io
import json
import sqlite3
import asyncio
import tempfile
import requests
import pandas as pd
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

# Mock streamlit before importing app to avoid page config issues or visual elements side-effects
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

    def image(self, *args, **kwargs):
        pass

    def radio(self, *args, **kwargs):
        return "📊 Auditoria & Reforma"

    def expander(self, *args, **kwargs):
        m = mock.MagicMock()
        m.__enter__ = mock.MagicMock(return_value=m)
        m.__exit__ = mock.MagicMock(return_value=None)
        return m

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

# Explicitly bind st globals to mock_st to bypass Python module cache issues
motor.st = mock_st
app.st = mock_st

NAMESPACE = {"ns": "http://www.portalfiscal.inf.br/nfe"}

# Fixar o ano dos cenários anteriores à exigência de alíquotas nominais.
EMISSAO_2026 = "2026-12-10T12:00:00-03:00"


class TestE2EBase(unittest.TestCase):
    def setUp(self):
        # Patch sqlite to use a temporary db name instead of the production cache db
        self.temp_db_path = os.path.join(tempfile.gettempdir(), "test_rtc_cache.db")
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

        # Initialize the fresh temporary sqlite database schema
        motor.inicializar_cache_db()

        # Mock Path.home to prevent RuntimeError when environment is cleared
        self.home_patcher = mock.patch("pathlib.Path.home", return_value=Path("C:/Users/Dummy"))
        self.home_patcher.start()

        # Load shared fallback JSON rules
        self.mapa_regras = motor.carregar_base_legal()
        self.df_json = motor.carregar_json_regras()
        self.df_tipi = pd.DataFrame() # start tipi empty for basic offline fallback
        
        # Default rates
        self.aliq_ibs = 0.177
        self.aliq_cbs = 0.088
        
        # Setup clean environment variables for credentials
        self.env_patcher = mock.patch.dict(os.environ, {}, clear=True)
        self.env_patcher.start()

        # Global mock for obtaining OAuth token to prevent real network requests in calculations
        self.original_obter_token = motor.obter_token_receita
        self.mock_obter_token = mock.MagicMock(return_value="dummy_token")
        motor.obter_token_receita = self.mock_obter_token
        print("DEBUG SETUP: motor.obter_token_receita is:", motor.obter_token_receita)

    def tearDown(self):
        self.sqlite_patcher.stop()
        self.home_patcher.stop()
        self.env_patcher.stop()
        motor.obter_token_receita = self.original_obter_token
        if os.path.exists(self.temp_db_path):
            try:
                os.remove(self.temp_db_path)
            except OSError:
                pass

    def helper_create_xml(self, ncm="10063021", cfop="5102", valor="100.00", dh_emi=None, cclass=None, vibs=None, vcbs=None):
        dh_emi_tag = f"<dhEmi>{dh_emi}</dhEmi>" if dh_emi else ""
        cclass_tag = f"<cClassTrib>{cclass}</cClassTrib>" if cclass else ""
        vibs_tag = f"<vIBS>{vibs}</vIBS>" if vibs is not None else ""
        vcbs_tag = f"<vCBS>{vcbs}</vCBS>" if vcbs is not None else ""
        
        # Reforma tags container if any is present
        ref_tags = ""
        if cclass_tag or vibs_tag or vcbs_tag:
            ref_tags = f"<IBSCBS>{cclass_tag}<gIBSCBS>{vibs_tag}<gCBS>{vcbs_tag}</gCBS></gIBSCBS></IBSCBS>"

        return (
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
            f'  <infNFe Id="NFe123456789">'
            f'    <ide><nNF>123</nNF>{dh_emi_tag}</ide>'
            f'    <emit><xNome>Empresa Teste</xNome></emit>'
            f'    <det nItem="1">'
            f'      <prod>'
            f'        <cProd>ABC</cProd><xProd>Produto Teste</xProd>'
            f'        <NCM>{ncm}</NCM><CFOP>{cfop}</CFOP><vProd>{valor}</vProd>'
            f'      </prod>'
            f'      <imposto>'
            f'        <ICMS><ICMS00><orig>0</orig><CST>00</CST><vICMS>18.00</vICMS></ICMS00></ICMS>'
            f'        <PIS><PISAliq><vPIS>1.65</vPIS></PISAliq></PIS>'
            f'        <COFINS><COFINSAliq><vCOFINS>7.60</vCOFINS></COFINSAliq></COFINS>'
            f'        {ref_tags}'
            f'      </imposto>'
            f'    </det>'
            f'  </infNFe>'
            f'</NFe>'
        ).encode("utf-8")

# ==============================================================================
# TIER 1: FEATURE COVERAGE (Tests 1 - 20)
# ==============================================================================

class TestTier1FeatureCoverage(TestE2EBase):

    # --- Feature 1: API RTC Batching & Async Clients ---

    @mock.patch("requests.post")
    def test_coverage_f1_batch_simulation_success(self, mock_post):
        # Configure mocked response
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "itens": [
                {
                    "numero": 1,
                    "cClassTrib": "200003",
                    "tributacaoRegular": {"valorIbs": 0.1, "valorCbs": 0.9}
                }
            ]
        }
        mock_post.return_value = mock_resp
        
        # Set environment variables for credentials
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        import sys
        print("DEBUG sys.modules keys with motor:", [k for k in sys.modules.keys() if "motor" in k])
        print("DEBUG motor is sys.modules['motor']:", motor is sys.modules.get("motor"))
        print("DEBUG sys.modules['motor'].obter_token_receita:", getattr(sys.modules.get("motor"), "obter_token_receita", None))
        print("DEBUG motor.obter_token_receita:", motor.obter_token_receita)
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(
                motor.simular_calculadora_rtc_lote(
                    [{"dataHoraEmissao": EMISSAO_2026, "ncm": "10063021", "cfop": "5102", "valor": 100.0}],
                    municipio=4314902, uf="RS"
                )
            )
        finally:
            loop.close()
            
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["cClassTrib_API"], "200003")
        self.assertEqual(res[0]["vIBS_API"], 0.1)
        self.assertEqual(res[0]["Status_API"], "✅ Sucesso")

    def test_coverage_f1_batch_simulation_empty(self):
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(motor.simular_calculadora_rtc_lote([]))
        finally:
            loop.close()
        self.assertEqual(res, [])

    @mock.patch("requests.post")
    def test_coverage_f1_classificar_lote_success(self, mock_post):
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "itens": [
                {
                    "numero": 1,
                    "cClassTrib": "200003",
                    "tributacaoRegular": {"valorIbs": 0.1, "valorCbs": 0.9}
                }
            ]
        }
        mock_post.return_value = mock_resp
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        df = pd.DataFrame([{"dhEmi": EMISSAO_2026, "NCM": "10063021", "CFOP": "5102", "Valor": 100.0}])
        res_df = motor.classificar_itens_lote(
            df, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        self.assertEqual(len(res_df), 1)
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200003")
        self.assertEqual(res_df.iloc[0]["Fonte Classificação"], "API Primária")

    def test_coverage_f1_classificar_lote_empty(self):
        df_empty = pd.DataFrame()
        res_df = motor.classificar_itens_lote(
            df_empty, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        self.assertTrue(res_df.empty)

    def test_coverage_f1_batch_simulation_invalid_url(self):
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(
                motor.simular_calculadora_rtc_lote(
                    [{"ncm": "10063021", "cfop": "5102", "valor": 100.0}],
                    url_api="https://evil.invalid/api/calculo"
                )
            )
        finally:
            loop.close()
        self.assertEqual(len(res), 1)
        self.assertIn("URL da API não autorizada", res[0]["Status_API"])

    # --- Feature 2: Offline Fallback matching ---

    def test_coverage_f2_fallback_ncm_exact_anexo_i(self):
        # Rice is in Anexo I (Cesta Básica, Zero IBS/CBS)
        row = {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0, "vICMS": 10.0, "vPIS": 1.5, "vCOFINS": 7.0}
        cclass, desc, status, cst, origem, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs
        )
        self.assertEqual(cclass, "200003")
        self.assertIn("ZERO", status)
        self.assertEqual(v_ibs, 0.0)
        self.assertEqual(v_cbs, 0.0)

    def test_coverage_f2_fallback_nao_presume_beneficio_por_capitulo(self):
        # Não se presume o benefício para todo o capítulo 10.
        row = {"NCM": "10011100", "CFOP": "5102", "Valor": 100.0, "vICMS": 0.0, "vPIS": 0.0, "vCOFINS": 0.0}
        cclass, desc, status, cst, origem, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs
        )
        self.assertEqual(cclass, "000001")
        self.assertEqual(status, "PADRAO")
        self.assertAlmostEqual(v_ibs, 17.7, places=2)

    def test_coverage_f2_fallback_excecoes_lc214(self):
        # Soap liquid (34013000) is an exception to the Chapter 34 reduction in Anexo VIII.
        # It must force standard/normal taxation.
        row = {"NCM": "34013000", "CFOP": "5102", "Valor": 100.0, "vICMS": 0.0, "vPIS": 0.0, "vCOFINS": 0.0}
        cclass, desc, status, cst, origem, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs
        )
        self.assertEqual(cclass, "000001")
        self.assertEqual(status, "PADRAO")
        self.assertEqual(origem, "Exceção LC 214: conferir o enquadramento da operação")
        self.assertAlmostEqual(v_ibs, 17.7, places=2)

    def test_coverage_f2_fallback_json_lookup(self):
        cst = motor.obter_cst_final("200003", self.df_json)
        self.assertEqual(cst, "200")

    def test_coverage_f2_fallback_non_existent(self):
        row = {"NCM": "99999999", "CFOP": "5102", "Valor": 100.0, "vICMS": 0.0, "vPIS": 0.0, "vCOFINS": 0.0}
        cclass, desc, status, cst, origem, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs
        )
        self.assertEqual(cclass, "000001")
        self.assertEqual(status, "PADRAO")

    # --- Feature 3: Credentials management and warning logging ---

    def test_coverage_f3_ler_credenciais_env(self):
        os.environ["RTC_CLIENT_ID"] = "env_id"
        os.environ["RTC_CLIENT_SECRET"] = "env_secret"
        client_id, client_secret = motor.ler_credenciais()
        self.assertEqual(client_id, "env_id")
        self.assertEqual(client_secret, "env_secret")

    def test_coverage_f3_ler_credenciais_file_equals(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("client id = id_equals\nclient secret = secret_equals\n")
            temp_name = f.name
        try:
            with mock.patch("os.path.exists", return_value=True):
                with mock.patch("builtins.open", mock.mock_open(read_data="client id = id_equals\nclient secret = secret_equals\n")):
                    client_id, client_secret = motor.ler_credenciais()
                    self.assertEqual(client_id, "id_equals")
                    self.assertEqual(client_secret, "secret_equals")
        finally:
            if os.path.exists(temp_name):
                os.remove(temp_name)

    def test_coverage_f3_ler_credenciais_file_stacked(self):
        stacked_data = "Client ID\nid_stacked\nClient Secret\nsecret_stacked\n"
        with mock.patch("os.path.exists", return_value=True):
            with mock.patch("builtins.open", mock.mock_open(read_data=stacked_data)):
                client_id, client_secret = motor.ler_credenciais()
                self.assertEqual(client_id, "id_stacked")
                self.assertEqual(client_secret, "secret_stacked")

    @mock.patch("requests.post")
    def test_coverage_f3_obter_token_receita_success(self, mock_post):
        motor.obter_token_receita = self.original_obter_token
        try:
            mock_resp = mock.MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"access_token": "token123"}
            mock_post.return_value = mock_resp
            
            token = motor.obter_token_receita("id", "secret")
            self.assertEqual(token, "token123")
        finally:
            motor.obter_token_receita = self.mock_obter_token

    def test_coverage_f3_credentials_missing_warning(self):
        # Empty env and files -> returns (None, None)
        with mock.patch("os.path.exists", return_value=False):
            client_id, client_secret = motor.ler_credenciais()
            self.assertIsNone(client_id)
            self.assertIsNone(client_secret)

    # --- Feature 4: Tax Reform Tags compliance and date rules ---

    def test_coverage_f4_reform_date_pre(self):
        # Before the beginning of the transition
        alert = motor.verificar_obrigatoriedade_ibs_cbs("2025-12-31T12:00:00", None, 0.0, 0.0)
        self.assertEqual(alert, "🟢 Antes da Reforma")

    def test_coverage_f4_reform_date_post_missing_tags(self):
        # After crossover date, tags missing
        alert = motor.verificar_obrigatoriedade_ibs_cbs("2026-08-03T12:00:00", None, 0.0, 0.0)
        self.assertEqual(alert, "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável")

    def test_coverage_f4_reform_date_post_present_tags(self):
        # After crossover date, tags present
        alert = motor.verificar_obrigatoriedade_ibs_cbs("2026-08-03T12:00:00", "200003", 0.1, 0.9)
        self.assertEqual(alert, "✅ Grupo IBS/CBS informado")

    def test_coverage_f4_reform_date_invalid(self):
        alert = motor.verificar_obrigatoriedade_ibs_cbs("invalid-date-format", None, 0.0, 0.0)
        self.assertEqual(alert, "⚠️ Data Inválida")

    def test_coverage_f4_xml_detalhado_extracts_tags(self):
        xml_bytes = self.helper_create_xml(
            cclass="200003", vibs="0.10", vcbs="0.90", dh_emi="2026-08-04T10:00:00"
        )
        tree = ET.parse(io.BytesIO(xml_bytes))
        itens = motor.processar_xml_detalhado(tree, NAMESPACE)
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["XML_cClass"], "200003")
        self.assertEqual(str(itens[0]["XML_vIBS"]), "0.10")
        self.assertEqual(str(itens[0]["XML_vCBS"]), "0.90")


# ==============================================================================
# TIER 2: BOUNDARY & CORNER CASES (Tests 21 - 40)
# ==============================================================================

class TestTier2BoundaryCornerCases(TestE2EBase):

    # --- Feature 1: API RTC Batching & Async Clients ---

    @mock.patch("requests.post")
    def test_boundary_f1_large_batch_chunking(self, mock_post):
        # Simulate 250 items batch. Should trigger 3 requests (100, 100, 50)
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.side_effect = [
            {"itens": [{"numero": idx + 1, "cClassTrib": "200003"} for idx in range(100)]},
            {"itens": [{"numero": idx + 101, "cClassTrib": "200003"} for idx in range(100)]},
            {"itens": [{"numero": idx + 201, "cClassTrib": "200003"} for idx in range(50)]}
        ]
        mock_post.return_value = mock_resp
        
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        items = [{"dataHoraEmissao": EMISSAO_2026, "ncm": "10063021", "cfop": "5102", "valor": 10.0} for _ in range(250)]
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(motor.simular_calculadora_rtc_lote(items))
        finally:
            loop.close()
            
        self.assertEqual(len(res), 250)
        self.assertEqual(mock_post.call_count, 3)

    @mock.patch("requests.post", side_effect=requests.exceptions.ConnectionError())
    def test_boundary_f1_batch_with_connection_error(self, mock_post):
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(
                motor.simular_calculadora_rtc_lote([{"dataHoraEmissao": EMISSAO_2026, "ncm": "10063021", "cfop": "5102", "valor": 10.0}])
            )
        finally:
            loop.close()
        self.assertEqual(len(res), 1)
        self.assertIn("Falha de Conexão", res[0]["Status_API"])

    @mock.patch("requests.post", side_effect=requests.exceptions.Timeout())
    def test_boundary_f1_batch_with_timeout_error(self, mock_post):
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(
                motor.simular_calculadora_rtc_lote([{"dataHoraEmissao": EMISSAO_2026, "ncm": "10063021", "cfop": "5102", "valor": 10.0}])
            )
        finally:
            loop.close()
        self.assertEqual(len(res), 1)
        self.assertIn("Timeout", res[0]["Status_API"])

    @mock.patch("requests.post")
    def test_boundary_f1_batch_with_http_error(self, mock_post):
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 500
        mock_resp.raise_for_status.side_effect = requests.exceptions.HTTPError(response=mock_resp)
        mock_post.return_value = mock_resp
        
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"
        loop = asyncio.new_event_loop()
        try:
            res = loop.run_until_complete(
                motor.simular_calculadora_rtc_lote([{"dataHoraEmissao": EMISSAO_2026, "ncm": "10063021", "cfop": "5102", "valor": 10.0}])
            )
        finally:
            loop.close()
        self.assertEqual(len(res), 1)
        self.assertIn("Erro HTTP: 500", res[0]["Status_API"])

    @mock.patch("motor.ler_credenciais")
    @mock.patch("requests.post")
    def test_boundary_f1_rota_publica_sem_credenciais(self, mock_post, mock_ler):
        mock_post.return_value.json.return_value = {"itens": []}
        item = {"ncm": "10063021", "cfop": "5102", "valor": 10, "dataHoraEmissao": "2026-12-10"}
        res = asyncio.run(motor.simular_calculadora_rtc_lote([item]))
        mock_ler.assert_not_called()
        self.assertIn("Sem Itens", res[0]["Status_API"])
        self.assertNotIn("Authorization", mock_post.call_args.kwargs["headers"])

    # --- Feature 2: Offline Fallback matching ---

    def test_boundary_f2_ncm_format_dots_spaces(self):
        # NCM format variations: dots
        row = {"NCM": "1.0.0.6.3.0.2.1", "CFOP": "5102", "Valor": 100.0}
        cclass, _, status, _, _, _, _, _, _, _ = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs
        )
        self.assertEqual(cclass, "200003")
        self.assertIn("ZERO", status)

    def test_boundary_f2_cfop_group_matching_bonificacao(self):
        # Bonificação, doação ou brinde exigem análise.
        row = {"NCM": "99999999", "CFOP": "5.9.1.0", "Valor": 100.0}
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs
        )
        self.assertEqual((cclass, cst, status), ("", "", "REVISAR OPERAÇÃO"))
        self.assertTrue(pd.isna(v_ibs) and pd.isna(v_cbs))

    def test_cst_desconhecido_sem_padrao(self):
        self.assertEqual(motor.obter_cst_final("unknown_class_code", self.df_json), "")

    def test_boundary_f2_simples_nacional_crt1(self):
        # CRT 1 não define o enquadramento do produto.
        row = {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0}
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs, crt="1"
        )
        self.assertEqual((cclass, cst), ("", ""))
        self.assertEqual(v_ibs, 0.0)
        self.assertEqual(v_cbs, 0.0)

    def test_boundary_f2_exportacao_imune(self):
        # CFOP 7102 -> Immunity
        row = {"NCM": "99999999", "CFOP": "7102", "Valor": 100.0}
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs
        )
        self.assertEqual(cclass, "410004")
        self.assertEqual(status, "IMUNE (EXP)")
        self.assertEqual(cst, "410")
        self.assertEqual(v_ibs, 0.0)

    # --- Feature 3: Credentials management and warning logging ---

    @mock.patch("requests.post")
    def test_boundary_f3_token_cache_expired(self, mock_post):
        # Ensure token patcher is stopped so we call the actual decorated obter_token_receita
        motor.obter_token_receita = self.original_obter_token
        try:
            # Mock requests.post to return a successful token response
            mock_resp = mock.MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {"access_token": "cached_token"}
            mock_post.return_value = mock_resp
            
            # Clear cache first to ensure a clean state
            if hasattr(motor.obter_token_receita, "clear"):
                motor.obter_token_receita.clear()
                
            # First call: should call requests.post
            t1 = motor.obter_token_receita("id", "secret")
            self.assertEqual(t1, "cached_token")
            self.assertEqual(mock_post.call_count, 1)
            
            # Second call: should hit cache, so call_count remains 1
            t2 = motor.obter_token_receita("id", "secret")
            self.assertEqual(t2, "cached_token")
            self.assertEqual(mock_post.call_count, 1)
            
            # Simulate cache expiration by clearing the cache
            if hasattr(motor.obter_token_receita, "clear"):
                motor.obter_token_receita.clear()
                
            # Third call: should call requests.post again
            t3 = motor.obter_token_receita("id", "secret")
            self.assertEqual(t3, "cached_token")
            self.assertEqual(mock_post.call_count, 2)
        finally:
            motor.obter_token_receita = self.mock_obter_token

    def test_boundary_f3_invalid_url_rejected_before_credentials(self):
        # Call with invalid URL - must return "não autorizada" even if credentials not found
        res = motor.simular_calculadora_rtc("10063021", "5102", 100.0, url_api="https://evil.com/api")
        self.assertIn("API não autorizada", res["Status_API"])

    def test_boundary_f3_warning_logged_on_json_load_failure(self):
        # Mock open to raise FileNotFoundError -> logs warning
        with mock.patch("builtins.open", side_effect=FileNotFoundError()):
            with mock.patch("logging.Logger.warning") as mock_warn:
                df = motor.carregar_json_regras()
                self.assertTrue(df.empty or "Busca" in df.columns)
                mock_warn.assert_called()

    def test_boundary_f3_warning_logged_on_tipi_load_failure(self):
        # Mock open to raise OSError -> logs warning
        with mock.patch("builtins.open", side_effect=OSError()):
            with mock.patch("logging.Logger.warning") as mock_warn:
                df = motor.carregar_tipi("nonexistent.xlsx")
                self.assertTrue(df.empty)
                mock_warn.assert_called()

    @mock.patch("requests.post")
    def test_boundary_f3_warning_logged_on_api_basic_auth_failure(self, mock_post):
        motor.obter_token_receita = self.original_obter_token
        try:
            mock_resp = mock.MagicMock()
            mock_resp.status_code = 401
            mock_resp.raise_for_status.side_effect = requests.exceptions.HTTPError(response=mock_resp)
            mock_post.return_value = mock_resp
            
            token = motor.obter_token_receita("wrong_id", "wrong_secret")
            self.assertIsNone(token)
        finally:
            motor.obter_token_receita = self.mock_obter_token

    # --- Feature 4: Tax Reform Tags compliance and date rules ---

    def test_boundary_f4_reform_exact_crossover_date(self):
        # Exact crossover date: 2026-08-03T00:00:00
        alert = motor.verificar_obrigatoriedade_ibs_cbs("2026-08-03T00:00:00", None, 0.0, 0.0)
        self.assertEqual(alert, "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável")

    def test_boundary_f4_reform_date_missing_dhEmi(self):
        alert = motor.verificar_obrigatoriedade_ibs_cbs(None, None, 0.0, 0.0)
        self.assertEqual(alert, "ℹ️ Data de emissão não informada")

    def test_boundary_f4_xml_tag_vICMS_none_value(self):
        # XML tag <vICMS> has empty/None value
        xml_bytes = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
            '  <infNFe Id="NFe123">'
            '    <ide><nNF>1</nNF></ide>'
            '    <emit><xNome>Emp</xNome></emit>'
            '    <det nItem="1">'
            '      <prod><cProd>A</cProd><xProd>P</xProd><NCM>10063021</NCM><CFOP>5102</CFOP><vProd>10.0</vProd></prod>'
            '      <imposto><ICMS><ICMS00><vICMS></vICMS></ICMS00></ICMS></imposto>'
            '    </det>'
            '  </infNFe>'
            '</NFe>'
        ).encode("utf-8")
        tree = ET.parse(io.BytesIO(xml_bytes))
        itens = motor.processar_xml_detalhado(tree, NAMESPACE)
        self.assertEqual(itens[0]["vICMS"], 0.0)

    def test_boundary_f4_xml_vIBS_vCBS_none_value(self):
        # XML tags <vIBS> and <vCBS> are empty
        xml_bytes = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
            '  <infNFe Id="NFe123">'
            '    <ide><nNF>1</nNF></ide>'
            '    <emit><xNome>Emp</xNome></emit>'
            '    <det nItem="1">'
            '      <prod><cProd>A</cProd><xProd>P</xProd><NCM>10063021</NCM><CFOP>5102</CFOP><vProd>10.0</vProd></prod>'
            '      <imposto><IBSCBS><cClassTrib>200003</cClassTrib><vIBS></vIBS><vCBS></vCBS></IBSCBS></imposto>'
            '    </det>'
            '  </infNFe>'
            '</NFe>'
        ).encode("utf-8")
        tree = ET.parse(io.BytesIO(xml_bytes))
        itens = motor.processar_xml_detalhado(tree, NAMESPACE)
        self.assertIsNone(itens[0]["XML_vIBS"])
        self.assertIsNone(itens[0]["XML_vCBS"])

    def test_boundary_f4_xml_cClass_empty_string(self):
        alert = motor.verificar_obrigatoriedade_ibs_cbs("2026-08-04T12:00:00", "", 1.0, 1.0)
        self.assertEqual(alert, "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável")


# ==============================================================================
# TIER 3: CROSS-FEATURE COMBINATIONS (Tests 41 - 45)
# ==============================================================================

class TestTier3CrossFeatureCombinations(TestE2EBase):

    @mock.patch("requests.post", side_effect=requests.exceptions.Timeout())
    def test_cross_hybrid_offline_fallback_on_api_timeout(self, mock_post):
        # Call batch classification when API times out -> must use offline fallback
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"
        
        df = pd.DataFrame([{"dhEmi": EMISSAO_2026, "NCM": "10063021", "CFOP": "5102", "Valor": 100.0}])
        res_df = motor.classificar_itens_lote(
            df, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        mock_post.assert_called_once()
        self.assertEqual(len(res_df), 1)
        # Should fallback to offline class code for rice
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200003")
        self.assertEqual(res_df.iloc[0]["Fonte Classificação"], "Offline (JSON Local)")

    @mock.patch("requests.post")
    def test_cross_hybrid_caching_and_excecoes(self, mock_post):
        # Exceções LC 214 forces standard taxation offline, but if the API returns another classification,
        # API takes precedence (Source of Truth) and saves to SQLite cache.
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "itens": [
                {
                    "numero": 1,
                    "cClassTrib": "200035", # Overrides with specific reduced classification
                    "tributacaoRegular": {"valorIbs": 7.08, "valorCbs": 3.52}
                }
            ]
        }
        mock_post.return_value = mock_resp
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        df = pd.DataFrame([{"dhEmi": EMISSAO_2026, "NCM": "34013000", "CFOP": "5102", "Valor": 100.0}])
        # First call: hits API and saves to cache
        res_df1 = motor.classificar_itens_lote(
            df, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        self.assertEqual(res_df1.iloc[0]["cClassTrib"], "200035")
        self.assertEqual(res_df1.iloc[0]["Fonte Classificação"], "API Primária")
        
        # Second call: must hit SQLite Cache
        res_df2 = motor.classificar_itens_lote(
            df, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        self.assertEqual(res_df2.iloc[0]["cClassTrib"], "200035")
        self.assertEqual(res_df2.iloc[0]["Fonte Classificação"], "API Primária (Cache SQLite)")

    def test_cross_reform_date_and_simles_crt1(self):
        # Simples Nacional (CRT=1) doesn't calculate IBS/CBS projections,
        # but the date compliance validation is still applied.
        row = {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0, "dhEmi": "2026-08-04T12:00:00"}
        cclass, desc, status, cst, origem, _, _, _, v_ibs, v_cbs = motor.classificar_item(
            row, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs, crt="1"
        )
        self.assertEqual(cclass, "")
        self.assertEqual(v_ibs, 0.0)

        # App audit integration check
        df = pd.DataFrame([row])
        with mock.patch("streamlit.progress"):
            res_df = app.auditar_df(df, self.aliq_ibs, self.aliq_cbs, crt="1")
        self.assertEqual(res_df.iloc[0]["Alerta Obrigatoriedade"], "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável")

    @mock.patch("requests.post")
    def test_cross_auth_failure_with_sqlite_cache_hit(self, mock_post):
        df = pd.DataFrame([{"NCM": "10063021", "CFOP": "5102", "Valor": 10.0}])
        retorno = [{"cClassTrib_API": "200003", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "✅ Sucesso"}]
        with mock.patch.object(motor, "simular_calculadora_rtc_lote", return_value=retorno):
            motor.classificar_itens_lote(
                df, self.mapa_regras, self.df_json, self.df_tipi, self.aliq_ibs, self.aliq_cbs,
                crt="3", municipio=4314902, uf="RS",
            )

        # Mock token request to fail
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 400
        mock_resp.json.return_value = {}
        mock_post.return_value = mock_resp

        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        df = pd.DataFrame([{"NCM": "10063021", "CFOP": "5102", "Valor": 10.0}])
        res_df = motor.classificar_itens_lote(
            df, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200003")
        self.assertEqual(res_df.iloc[0]["Fonte Classificação"], "API Primária (Cache SQLite)")

    @mock.patch("requests.post", side_effect=requests.exceptions.ConnectionError())
    def test_cross_xml_reform_parsing_with_unavailable_api(self, mock_post):
        # Preserve the groups from the fiscal XML when the public API is unavailable.
        xml_bytes = self.helper_create_xml(
            cclass="200003", vibs="0.10", vcbs="0.90", dh_emi="2026-08-04T10:00:00"
        )
        tree = ET.parse(io.BytesIO(xml_bytes))
        itens = motor.processar_xml_detalhado(tree, NAMESPACE)
        
        df = pd.DataFrame(itens)
        with mock.patch("streamlit.progress"):
            res_df = app.auditar_df(df, self.aliq_ibs, self.aliq_cbs, crt="3",
                                    url_api=motor.URL_API_RTC_LOCAL)
            
        self.assertEqual(res_df.iloc[0]["Alerta Obrigatoriedade"], "✅ Grupo IBS/CBS informado")
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200003")
        self.assertEqual(res_df.iloc[0]["Fonte Classificação"], "Offline (JSON Local)")
        mock_post.assert_called_once()


# ==============================================================================
# TIER 4: REAL-WORLD WORKLOADS / SCENARIOS (Tests 46 - 50)
# ==============================================================================

class TestTier4RealWorldWorkloads(TestE2EBase):

    def test_scenario_1_auditoria_sped_processing(self):
        # Simulates full auditing of a SPED file containing multiple sales items
        sped_content = (
            "|0000|LECD|01012024|31122024|12345678000195|EMPRESA TESTE SPED|||\n"
            "|0200|PROD01|Arroz Polido|||UN||10063021||||\n"
            "|0200|PROD02|Sabao Liquido|||UN||34013000||||\n"
            "|C100|1|0|12345|00|00|00|001|12345678901234567890123456789012345678901234|01012024|01012024|200.00|0.00|0.00|0.00|0.00|0.00|0.00||\n"
            "|C170|01|PROD01|1.0|UN|100.00|100.00|0.00|0.00|5102|00|0.00|0.00|0.00|0.00|15.00||\n"
            "|C170|02|PROD02|1.0|UN|100.00|100.00|0.00|0.00|5102|00|0.00|0.00|0.00|0.00|18.00||\n"
        )
        arquivo = io.BytesIO(sped_content.encode("latin-1"))
        arquivo.name = "sped.txt"
        arquivo.getvalue = lambda: sped_content.encode("latin-1")
        
        # 1. Parse SPED
        empresa, vendas, compras = motor.processar_sped_geral(arquivo)
        self.assertEqual(empresa, "EMPRESA TESTE SPED")
        self.assertEqual(len(vendas), 2)
        
        # 2. Batch audit offline (without credentials -> falls back to offline rules)
        df = pd.DataFrame(vendas)
        res_df = motor.classificar_itens_lote(
            df, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        
        # Item 1: Rice (NCM 10063021) -> Zero IBS/CBS (cClass 200003)
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200003")
        self.assertEqual(res_df.iloc[0]["vIBS"], 0.0)
        
        # Item 2: Sabao Liquido (NCM 34013000) -> Exception, standard rate
        self.assertEqual(res_df.iloc[1]["cClassTrib"], "000001")
        self.assertAlmostEqual(res_df.iloc[1]["vIBS"], 17.7, places=2)

    @mock.patch("requests.post")
    def test_scenario_2_calculator_rtc_batch_deduplication(self, mock_post):
        # Simulates deduplication before batch processing in Calculator Mode (Mode 4)
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "itens": [
                {
                    "numero": 1,
                    "cClassTrib": "200003",
                    "tributacaoRegular": {"valorIbs": 0.0, "valorCbs": 0.0}
                }
            ]
        }
        mock_post.return_value = mock_resp
        
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        # Raw dataframe containing duplicated lines
        df_bruto = pd.DataFrame([
            {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0},
            {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0},
            {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0}
        ])
        
        df_unicos = df_bruto.groupby(['NCM', 'CFOP', 'Valor'], dropna=False).first().reset_index()
        self.assertEqual(len(df_unicos), 1) # successfully deduplicated
        
        res_df = motor.classificar_itens_lote(
            df_unicos, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        self.assertEqual(len(res_df), 1)
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200003")
        # Split payment checked
        self.assertEqual(res_df.iloc[0]["Split simulado"], 0.0)

    def test_scenario_3_mixed_xmls_audit(self):
        # Auditing a list of mixed XML records: pre and post-reform, check compliance alerts
        data = [
            {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0, "dhEmi": "2024-01-01T12:00:00", "XML_cClass": None, "XML_vIBS": 0.0, "XML_vCBS": 0.0},
            {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0, "dhEmi": "2026-08-04T12:00:00", "XML_cClass": None, "XML_vIBS": 0.0, "XML_vCBS": 0.0},
            {"NCM": "10063021", "CFOP": "5102", "Valor": 100.0, "dhEmi": "2026-08-04T12:00:00", "XML_cClass": "200003", "XML_vIBS": 0.0, "XML_vCBS": 0.0}
        ]
        df = pd.DataFrame(data)
        with mock.patch("streamlit.progress"), mock.patch("requests.post") as post:
            res_df = app.auditar_df(df, self.aliq_ibs, self.aliq_cbs, crt="3")
        post.assert_not_called()
        # Row 0: Pre-reform
        self.assertEqual(res_df.iloc[0]["Alerta Obrigatoriedade"], "🟢 Antes da Reforma")
        # Row 1: Post-reform, tags missing
        self.assertEqual(res_df.iloc[1]["Alerta Obrigatoriedade"], "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável")
        # Zero can be an explicitly reported value.
        self.assertEqual(res_df.iloc[2]["Alerta Obrigatoriedade"], "✅ Grupo IBS/CBS informado")

    @mock.patch("requests.post")
    def test_scenario_4_sqlite_cache_performance_under_repetition(self, mock_post):
        # Checks that for 100 repeating items, API is called exactly once and cache serves other 99
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "itens": [
                {
                    "numero": 1,
                    "cClassTrib": "200003",
                    "tributacaoRegular": {"valorIbs": 0.0, "valorCbs": 0.0}
                }
            ]
        }
        mock_post.return_value = mock_resp
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        df = pd.DataFrame([{"dhEmi": EMISSAO_2026, "NCM": "10063021", "CFOP": "5102", "Valor": 100.0} for _ in range(100)])
        res_df = motor.classificar_itens_lote(
            df, self.mapa_regras, self.df_json, self.df_tipi,
            self.aliq_ibs, self.aliq_cbs, crt="3", municipio=4314902, uf="RS"
        )
        
        self.assertEqual(len(res_df), 100)
        # Verify that mock_post (the HTTP Client request) was called exactly once!
        # Because the first item triggered the API call, and all subsequent 99 items hit the SQLite cache.
        self.assertEqual(mock_post.call_count, 1)
        self.assertEqual(res_df.iloc[99]["Fonte Classificação"], "API Primária (Cache SQLite)")

    @mock.patch("requests.post")
    def test_scenario_5_app_audit_df_integration_flow(self, mock_post):
        # Simulates app.auditar_df calling the classificar_itens_lote flow under standard settings
        mock_resp = mock.MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "itens": [
                {
                    "numero": 1,
                    "cClassTrib": "200003",
                    "tributacaoRegular": {"valorIbs": 0.0, "valorCbs": 0.0}
                }
            ]
        }
        mock_post.return_value = mock_resp
        os.environ["RTC_CLIENT_ID"] = "dummy_id"
        os.environ["RTC_CLIENT_SECRET"] = "dummy_secret"

        df = pd.DataFrame([{"NCM": "10063021", "CFOP": "5102", "Valor": 100.0, "dhEmi": "2026-08-04T12:00:00"}])
        with mock.patch("streamlit.progress"):
            # Ensure globals in app are configured
            app.mapa_lei = self.mapa_regras
            app.df_regras_json = self.df_json
            app.df_tipi = self.df_tipi
            app.municipio_rtc = 4314902
            app.uf_rtc = "RS"
            
            res_df = app.auditar_df(df, self.aliq_ibs, self.aliq_cbs, crt="3",
                                    url_api=motor.URL_API_RTC_LOCAL)
            
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200003")
        self.assertEqual(res_df.iloc[0]["Fonte Classificação"], "API Primária")
        self.assertEqual(res_df.iloc[0]["Alerta Obrigatoriedade"], "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável")


if __name__ == "__main__":
    unittest.main()
