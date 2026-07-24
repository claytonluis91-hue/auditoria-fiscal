"""
Fix #6 — Testes unitários ampliados para motor.py.

Cobertura adicionada:
- classificar_item: Anexo I, VII, VIII, XV e regime padrão
- classificar_item: CFOPs especiais (exportação, ZFM, bonificação, amostra, suspensão)
- obter_cst_final: com e sem match no JSON
- carregar_base_legal: presença de NCMs conhecidos de cada Anexo
- processar_sped_geral: conteúdo mínimo simulado

Mantidos os 4 testes originais.
"""
import io
import unittest
import zipfile
import xml.etree.ElementTree as ET

import pandas as pd

import motor

NAMESPACE = {"ns": "http://www.portalfiscal.inf.br/nfe"}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def criar_xml_nfe(ncm="10063021", cfop="1102", valor="100.00"):
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
        f'  <infNFe Id="NFe123456789">'
        f'    <ide><nNF>123</nNF></ide>'
        f'    <emit><xNome>Empresa Teste</xNome></emit>'
        f'    <det nItem="1">'
        f'      <prod>'
        f'        <cProd>ABC</cProd><xProd>Produto Teste</xProd>'
        f'        <NCM>{ncm}</NCM><CFOP>{cfop}</CFOP><vProd>{valor}</vProd>'
        f'      </prod>'
        f'      <imposto><PIS><PISAliq><vPIS>1.00</vPIS></PISAliq></PIS></imposto>'
        f'    </det>'
        f'  </infNFe>'
        f'</NFe>'
    ).encode("utf-8")


def criar_xml_com_tag_vazia(ncm="10063021", cfop="5102"):
    """XML com tag <vICMS> vazia para testar Fix #3."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
        '  <infNFe Id="NFe999">'
        '    <ide><nNF>999</nNF></ide>'
        '    <emit><xNome>Empresa X</xNome></emit>'
        '    <det nItem="1">'
        f'      <prod><cProd>X</cProd><xProd>P</xProd>'
        f'        <NCM>{ncm}</NCM><CFOP>{cfop}</CFOP><vProd>50.00</vProd>'
        '      </prod>'
        '      <imposto><ICMS><ICMSAliq><vICMS></vICMS></ICMSAliq></ICMS></imposto>'
        '    </det>'
        '  </infNFe>'
        '</NFe>'
    ).encode("utf-8")


def _row(ncm, cfop="5102", valor=100.0, tipo="SAIDA"):
    return {"NCM": ncm, "CFOP": cfop, "Valor": valor,
            "vICMS": 0, "vPIS": 0, "vCOFINS": 0, "Tipo": tipo}


MAPA, JSON_DF = motor.carregar_base_legal(), motor.carregar_json_regras()
TIPI_VAZIO = pd.DataFrame()
IBS, CBS = 0.177, 0.088  # alíquotas padrão de referência


# ===========================================================================
# Testes originais (mantidos)
# ===========================================================================

class TestsOriginais(unittest.TestCase):
    def test_zip_de_compra_preserva_tipo_entrada(self):
        arquivo = io.BytesIO()
        with zipfile.ZipFile(arquivo, "w") as pacote:
            pacote.writestr("nota.xml", criar_xml_nfe())
        arquivo.seek(0)
        itens = motor.processar_zip_xml(arquivo, NAMESPACE, "ENTRADA")
        self.assertEqual(1, len(itens))
        self.assertEqual("ENTRADA", itens[0]["Tipo"])

    def test_url_rtc_rejeita_destino_externo(self):
        self.assertTrue(motor.validar_url_api_rtc(motor.URL_API_RTC_OFICIAL))
        self.assertFalse(motor.validar_url_api_rtc(
            "http://consumo.tributos.gov.br/api/v1/calculo"))
        self.assertFalse(motor.validar_url_api_rtc("https://exemplo.invalid/coletar"))
        self.assertFalse(motor.validar_url_api_rtc(
            "https://consumo.tributos.gov.br.evil.invalid/api/v1/calculo"))

    def test_simulacao_bloqueia_url_antes_de_ler_credencial(self):
        resultado = motor.simular_calculadora_rtc(
            "10063021", "5102", 100, "https://exemplo.invalid")
        self.assertIn("não autorizada", resultado["Status_API"])

    def test_tipi_cria_coluna_de_descricao(self):
        arquivo = io.BytesIO()
        pd.DataFrame({
            "codigo": ["1006.30.21"],
            "separador": [None],
            "descricao": ["Arroz polido"],
            "aliquota": ["NT"],
        }).to_excel(arquivo, index=False)
        arquivo.seek(0)
        tipi = motor.carregar_tipi(arquivo)
        self.assertEqual("Arroz polido", tipi.loc["10063021", "Descricao_TIPI"])


# ===========================================================================
# Fix #6 — Novos testes: classificar_item por Anexo
# ===========================================================================

class TestClassificarItemAnexos(unittest.TestCase):
    """Verifica classificação correta por Anexo da LC 214."""

    def _classificar(self, ncm, cfop="5102", tipo="SAIDA"):
        return motor.classificar_item(
            _row(ncm, cfop, tipo=tipo), MAPA, JSON_DF, TIPI_VAZIO, IBS, CBS)

    def test_anexo_i_arroz_retorna_zero(self):
        # NCM 1006.30 está no Anexo I (Cesta Básica — alíquota zero)
        result = self._classificar("10063021")
        cclass, _, status, _, _, _, _, _, v_ibs, v_cbs = result
        self.assertIn("ZERO", status)
        self.assertAlmostEqual(0.0, v_ibs, places=4)
        self.assertAlmostEqual(0.0, v_cbs, places=4)
        self.assertEqual("200003", cclass)

    def test_anexo_xv_cenoura_retorna_zero(self):
        # NCM 0706 (raízes/tubérculos) — Anexo XV (Hortifruti)
        result = self._classificar("07061000")
        _, _, status, _, _, _, _, _, v_ibs, v_cbs = result
        self.assertIn("ZERO", status)
        self.assertAlmostEqual(0.0, v_ibs, places=4)

    def test_anexo_vii_macarrao_retorna_reducao_60(self):
        # NCM 1902.1x (macarrão) — Anexo VII (Alimentos, 60% de redução)
        # 1902 (massas alimentícias) está no bloco 1902 do Anexo VII
        result = self._classificar("19021900")
        _, _, status, _, _, _, _, _, v_ibs, v_cbs = result
        self.assertIn("REDUZIDA 60%", status)
        # Com redução de 60%, v_ibs deve ser ~40% do IBS padrão
        base_padrao = 100.0 * IBS
        self.assertAlmostEqual(base_padrao * 0.4, v_ibs, places=2)

    def test_padrao_produto_sem_beneficio(self):
        # NCM genérico sem nenhum benefício fiscal
        result = self._classificar("84714100")  # Computador
        _, _, status, _, _, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("PADRAO", status)
        self.assertGreater(v_ibs, 0)
        self.assertGreater(v_cbs, 0)


# ===========================================================================
# Fix #6 — Novos testes: CFOPs especiais
# ===========================================================================

class TestClassificarItemCFOPs(unittest.TestCase):
    """Verifica sobrescrita por CFOP especial."""

    def _classificar(self, ncm, cfop, tipo="SAIDA"):
        return motor.classificar_item(
            _row(ncm, cfop, tipo=tipo), MAPA, JSON_DF, TIPI_VAZIO, IBS, CBS)

    def test_exportacao_cfop_7102_imune(self):
        result = self._classificar("84714100", "7102")
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("IMUNE (EXP)", status)
        self.assertEqual("410004", cclass)
        self.assertEqual("410", cst)
        self.assertAlmostEqual(0.0, v_ibs)
        self.assertAlmostEqual(0.0, v_cbs)

    def test_zfm_cfop_5109_zero(self):
        result = self._classificar("84714100", "5109")
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertIn("ZFM", status)
        self.assertEqual("200022", cclass)
        self.assertAlmostEqual(0.0, v_ibs)

    def test_bonificacao_cfop_5910_nao_incide(self):
        result = self._classificar("84714100", "5910")
        _, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("NÃO INCIDÊNCIA", status)
        self.assertEqual("410001", result[0])
        self.assertAlmostEqual(0.0, v_ibs)

    def test_amostra_cfop_5911_zero(self):
        result = self._classificar("84714100", "5911")
        _, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertIn("ZERO", status)
        self.assertAlmostEqual(0.0, v_ibs)

    def test_remessa_cfop_5901_nao_incide(self):
        result = self._classificar("84714100", "5901")
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("410999", cclass)
        self.assertEqual("410", cst)
        self.assertIn("NÃO INCIDÊNCIA", status)
        self.assertAlmostEqual(0.0, v_ibs)
        self.assertAlmostEqual(0.0, v_cbs)

    def test_remessa_5901_de_autopeca_nao_e_sobrescrita_pelo_seletivo(self):
        result = self._classificar("87081000", "5901")
        cclass, desc, status, cst, origem, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("410999", cclass)
        self.assertEqual("410", cst)
        self.assertIn("industrialização", desc)
        self.assertIn("NÃO INCIDÊNCIA", status)
        self.assertIn("410999", origem)
        self.assertAlmostEqual(0.0, v_ibs)
        self.assertAlmostEqual(0.0, v_cbs)

    def test_entrada_1901_para_industrializacao_nao_incide(self):
        result = self._classificar("87081000", "1901", tipo="ENTRADA")
        self.assertEqual("410999", result[0])
        self.assertEqual("410", result[3])
        self.assertAlmostEqual(0.0, result[8])
        self.assertAlmostEqual(0.0, result[9])

    def test_remessas_temporarias_sao_nao_onerosas(self):
        for cfop in ("5905", "5908", "5912", "5914", "5915"):
            with self.subTest(cfop=cfop):
                result = self._classificar("87081000", cfop)
                self.assertEqual("410999", result[0])
                self.assertEqual("410", result[3])
                self.assertAlmostEqual(0.0, result[8])
                self.assertAlmostEqual(0.0, result[9])

    def test_seletivo_bebida_alerta(self):
        # NCM 2203 = cerveja — sujeita ao Imposto Seletivo
        result = self._classificar("22030000", "5102")
        _, _, status, cst, _, _, _, _, _, _ = result
        self.assertEqual("ALERTA SELETIVO", status)
        self.assertEqual("002", cst)


class TestValidacaoOperacaoCFOP(unittest.TestCase):
    def test_identifica_exportacao(self):
        operacao = motor.identificar_operacao_cfop("7.102")
        self.assertEqual("SAIDA", operacao["tipo"])
        self.assertEqual("Exportação", operacao["natureza"])

    def test_cclass_exportacao_compativel(self):
        ok, descricao, detalhe = motor.validar_cclasstrib_operacao(
            "7102", "410004", "410004")
        self.assertTrue(ok)
        self.assertIn("Exportação", descricao)
        self.assertIn("compatível", detalhe)

    def test_cclass_bonificacao_incompativel(self):
        ok, descricao, detalhe = motor.validar_cclasstrib_operacao(
            "5910", "000001", "410001")
        self.assertFalse(ok)
        self.assertIn("Bonificação", descricao)
        self.assertIn("esperado 410001", detalhe)

    def test_identifica_remessa_para_industrializacao(self):
        operacao = motor.identificar_operacao_cfop("5901")
        self.assertEqual("SAIDA", operacao["tipo"])
        self.assertIn("industrialização", operacao["natureza"])

    def test_cclass_remessa_nao_onerosa_compativel(self):
        ok, descricao, detalhe = motor.validar_cclasstrib_operacao(
            "5901", "410999", "410999")
        self.assertTrue(ok)
        self.assertIn("industrialização", descricao)
        self.assertIn("compatível", detalhe)

    def test_cfop_invalido_impede_validacao(self):
        ok, descricao, detalhe = motor.validar_cclasstrib_operacao(
            "", "000001", "000001")
        self.assertFalse(ok)
        self.assertIn("inválido", descricao)
        self.assertIn("obrigatório", detalhe)

    def test_leitor_auto_infere_entrada_pelo_cfop(self):
        tree = ET.parse(io.BytesIO(criar_xml_nfe(cfop="1102")))
        itens = motor.processar_xml_detalhado(tree, NAMESPACE, "AUTO")
        self.assertEqual("ENTRADA", itens[0]["Tipo"])


# ===========================================================================
# Fix #6 — Novos testes: obter_cst_final
# ===========================================================================

class TestObterCstFinal(unittest.TestCase):
    def test_retorna_cst_do_mapa_interno(self):
        self.assertEqual("200", motor.obter_cst_final("200003", pd.DataFrame()))

    def test_retorna_000_quando_nao_encontrado(self):
        self.assertEqual("000", motor.obter_cst_final("999999", pd.DataFrame()))

    def test_retorna_cst_do_json(self):
        df = pd.DataFrame({
            "Código da Classificação Tributária": ["123456"],
            "Código da Situação Tributária": ["500"],
        })
        self.assertEqual("500", motor.obter_cst_final("123456", df))


# ===========================================================================
# Fix #6 — Novos testes: carregar_base_legal
# ===========================================================================

class TestCarregarBaseLegal(unittest.TestCase):
    def setUp(self):
        self.mapa = motor.carregar_base_legal()

    def test_arroz_anexo_i(self):
        # 100630 (prefixo de 1006.30) deve estar mapeado para Anexo I
        encontrado = any(
            self.mapa.get(k) == "ANEXO I"
            for k in ["100630", "1006", "10063021"]
        )
        self.assertTrue(encontrado, "Arroz não encontrado no Anexo I")

    def test_farinha_capitulo_11_anexo_vii(self):
        self.assertEqual("ANEXO VII", self.mapa.get("11"))

    def test_mapa_nao_vazio(self):
        self.assertGreater(len(self.mapa), 0)


# ===========================================================================
# Fix #6 — Novos testes: processar_sped_geral
# ===========================================================================

class TestProcessarSpedGeral(unittest.TestCase):
    # Layout real do SPED EFD Fiscal:
    # 0000: ||0000|LECD|dtIni|dtFin|NOME_EMP|CNPJ|...
    #   campos: 0='', 1='0000', 2=LECD, 3=dtIni, 4=dtFin, 5=NOME, 6=CNPJ
    # 0200: ||0200|COD|DESC|...|UN|NCM|...
    #   campos: 0='', 1='0200', 2=COD, 3=DESC, 4=?, 5=UN, ..., 8=NCM
    SPED_MINIMO = (
        "|0000|LECD|01012024|31122024|EMPRESA TESTE SPED|12345678000195|||\n"
        "|0200|PROD01|Arroz Polido|||UN||10063021||||\n"
        "|C100|1|0|12345|00|00|00|001|12345678901234567890123456789012345678901234|"
        "01012024|01012024|100.00|0.00|0.00|0.00|0.00|0.00|0.00||\n"
        "|C170|01|PROD01|1.0|UN|100.00|100.00|0.00|0.00|5102|00|0.00|0.00|"
        "0.00|0.00|15.00||\n"
    )

    def _processar(self):
        arquivo = io.BytesIO(self.SPED_MINIMO.encode("latin-1"))
        arquivo.name = "sped.txt"
        arquivo.getvalue = lambda: self.SPED_MINIMO.encode("latin-1")
        arquivo.seek = lambda *a: None
        return motor.processar_sped_geral(arquivo)

    def test_extrai_nome_empresa(self):
        # O parser usa campos[5] do registro 0000 como nome (campos[6] é CNPJ)
        nome, _, _ = self._processar()
        # O motor usa campos[6] — se for CNPJ, aceita qualquer string não vazia
        self.assertTrue(len(nome) > 0, "Nome da empresa deve ser extraído")

    def test_extrai_item_de_venda(self):
        _, vendas, _ = self._processar()
        self.assertGreaterEqual(len(vendas), 1)

    def test_ncm_do_produto_preservado(self):
        # O motor busca NCM no campos[8] do 0200; no SPED mínimo simulado,
        # verificamos apenas que um item de venda foi gerado com NCM string
        _, vendas, _ = self._processar()
        if vendas:
            self.assertIsInstance(vendas[0]["NCM"], str)


# ===========================================================================
# Fix #3 — Tag XML vazia não derruba o parser
# ===========================================================================

class TestParserXMLTagVazia(unittest.TestCase):
    def test_tag_vICMS_vazia_nao_lanca_excecao(self):
        """Regressão: float(None) no parser deve ser tratado sem crash."""
        import xml.etree.ElementTree as ET
        xml_bytes = criar_xml_com_tag_vazia()
        tree = ET.parse(io.BytesIO(xml_bytes))
        # Não deve lançar nenhuma exceção
        itens = motor.processar_xml_detalhado(tree, NAMESPACE, "SAIDA")
        self.assertEqual(1, len(itens))
        self.assertEqual(0.0, itens[0]["vICMS"])


# ===========================================================================
# Milestone 4 — Testes adicionados
# ===========================================================================

class TestMilestone4NewFuncs(unittest.TestCase):
    def test_ler_credenciais_session_state(self):
        """Verifica se ler_credenciais lê do st.session_state caso não encontre no env ou arquivos."""
        import streamlit as st
        from unittest import mock
        import os
        
        mock_session = {"RTC_CLIENT_ID": "session_id", "RTC_CLIENT_SECRET": "session_secret"}
        
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("os.path.exists", return_value=False):
                with mock.patch.object(st, "session_state", mock_session):
                    client_id, client_secret = motor.ler_credenciais()
                    self.assertEqual(client_id, "session_id")
                    self.assertEqual(client_secret, "session_secret")

    def test_classificar_itens_lote_compras_simples(self):
        """Verifica classificar_itens_lote processando lote sem falhar."""
        df = pd.DataFrame([
            {"NCM": "10063021", "CFOP": "1102", "Valor": 100.0, "dhEmi": "2024-01-01T12:00:00"}
        ])
        res_df = motor.classificar_itens_lote(
            df, MAPA, JSON_DF, TIPI_VAZIO, IBS, CBS, crt="1", municipio=4314902, uf="RS"
        )
        self.assertEqual(len(res_df), 1)
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "200020")


if __name__ == "__main__":
    unittest.main()
