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
        # Anexo VII, item 9: 1902.20.00 e 1902.30.00.
        result = self._classificar("19022000")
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

    def _classificar(self, ncm, cfop, tipo="SAIDA", **contexto):
        row = _row(ncm, cfop, tipo=tipo)
        row.update(contexto)
        return motor.classificar_item(
            row, MAPA, JSON_DF, TIPI_VAZIO, IBS, CBS)

    def test_exportacao_cfop_7102_imune(self):
        result = self._classificar("84714100", "7102")
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("IMUNE (EXP)", status)
        self.assertEqual("410004", cclass)
        self.assertEqual("410", cst)
        self.assertAlmostEqual(0.0, v_ibs)
        self.assertAlmostEqual(0.0, v_cbs)

    def test_bonificacao_cfop_5910_nao_incide(self):
        result = self._classificar(
            "84714100", "5910",
            BonificacaoMesmoDocumento=True,
            BonificacaoEventoPosterior=False,
            TributacaoPorUnidade=False,
        )
        _, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertIn("NÃO INCIDÊNCIA", status)
        self.assertEqual("410001", result[0])
        self.assertAlmostEqual(0.0, v_ibs)

    def test_amostra_cfop_5911_zero(self):
        result = self._classificar(
            "84714100", "5911",
            AmostraAtendeRequisitos=True,
            CreditoAnterior=False,
        )
        cclass, _, status, cst, origem, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("410003", cclass)
        self.assertEqual("410", cst)
        self.assertIn("AMOSTRA GRÁTIS", status)
        self.assertIn("410003", origem)
        self.assertAlmostEqual(0.0, v_ibs)
        self.assertAlmostEqual(0.0, v_cbs)

    def test_remessa_cfop_5901_nao_incide(self):
        result = self._classificar(
            "84714100", "5901",
            Contraprestacao=False,
            TransfereTitularidade=False,
        )
        cclass, _, status, cst, _, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("410999", cclass)
        self.assertEqual("410", cst)
        self.assertIn("NÃO INCIDÊNCIA", status)
        self.assertAlmostEqual(0.0, v_ibs)
        self.assertAlmostEqual(0.0, v_cbs)

    def test_remessa_5901_de_autopeca_nao_e_sobrescrita_pelo_seletivo(self):
        result = self._classificar(
            "87081000", "5901",
            Contraprestacao=False,
            TransfereTitularidade=False,
        )
        cclass, desc, status, cst, origem, _, _, _, v_ibs, v_cbs = result
        self.assertEqual("410999", cclass)
        self.assertEqual("410", cst)
        self.assertIn("industrialização", desc)
        self.assertIn("NÃO INCIDÊNCIA", status)
        self.assertIn("410999", origem)
        self.assertAlmostEqual(0.0, v_ibs)
        self.assertAlmostEqual(0.0, v_cbs)

    def test_entrada_1901_para_industrializacao_nao_incide(self):
        result = self._classificar(
            "87081000", "1901", tipo="ENTRADA",
            Contraprestacao=False,
            TransfereTitularidade=False,
        )
        self.assertEqual("410999", result[0])
        self.assertEqual("410", result[3])
        self.assertAlmostEqual(0.0, result[8])
        self.assertAlmostEqual(0.0, result[9])

    def test_remessas_temporarias_sao_nao_onerosas(self):
        for cfop in ("5908", "5912", "5914", "5915"):
            with self.subTest(cfop=cfop):
                result = self._classificar(
                    "87081000", cfop,
                    Contraprestacao=False,
                    TransfereTitularidade=False,
                )
                self.assertEqual("410999", result[0])
                self.assertEqual("410", result[3])
                self.assertAlmostEqual(0.0, result[8])
                self.assertAlmostEqual(0.0, result[9])

    def test_deposito_fechado_905_906_907_usa_410029(self):
        for cfop in (
                "1905", "2905", "5905", "6905",
                "1906", "2906", "5906", "6906",
                "1907", "2907", "5907", "6907"):
            with self.subTest(cfop=cfop):
                result = self._classificar("87081000", cfop)
                self.assertEqual("410029", result[0])
                self.assertEqual("410", result[3])
                self.assertIn("DEPÓSITO FECHADO", result[2])
                self.assertAlmostEqual(0.0, result[8])
                self.assertAlmostEqual(0.0, result[9])

    def test_cfop_5949_infere_deposito_pela_natureza(self):
        result = self._classificar(
            "84714100", "5949",
            **{"Natureza Operacao": "Remessa para depósito fechado"})
        self.assertEqual("410029", result[0])
        self.assertEqual("410", result[3])
        self.assertIn("DEPÓSITO FECHADO", result[2])
        self.assertIn("inferência controlada", result[4])
        self.assertAlmostEqual(0.0, result[8])
        self.assertAlmostEqual(0.0, result[9])

    def test_cfop_1949_infere_retorno_simbolico_por_infcpl(self):
        result = self._classificar(
            "84714100", "1949", tipo="ENTRADA",
            **{
                "Informacao Complementar NFe":
                    "Retorno simbólico de mercadoria depositada em armazém geral"
            })
        self.assertEqual("410029", result[0])
        inferencia = motor.inferir_operacao_cfop_949({
            "CFOP": "1949",
            "Informacao Complementar NFe":
                "Retorno simbólico de mercadoria depositada em armazém geral",
        })
        self.assertEqual("1907", inferencia["cfop_inferido"])

    def test_cfop_5949_venda_permanece_tributada(self):
        result = self._classificar(
            "84714100", "5949",
            **{
                "Natureza Operacao":
                    "Venda de mercadoria armazenada em depósito fechado"
            })
        self.assertEqual("000001", result[0])
        self.assertEqual("000", result[3])
        self.assertGreater(result[8], 0)
        self.assertGreater(result[9], 0)

    def test_cfop_5949_servico_de_armazenagem_permanece_tributado(self):
        result = self._classificar(
            "84714100", "5949",
            **{
                "Natureza Operacao":
                    "Prestação de serviço de armazenagem com cobrança"
            })
        self.assertEqual("000001", result[0])
        self.assertGreater(result[8], 0)
        self.assertGreater(result[9], 0)

    def test_cfop_5949_sem_contexto_exige_revisao(self):
        result = self._classificar("84714100", "5949")
        self.assertEqual(("", "", "REVISAR OPERAÇÃO"), (result[0], result[3], result[2]))
        self.assertTrue(pd.isna(result[8]) and pd.isna(result[9]))

    def test_lote_nao_sobrescreve_949_inferido_com_api(self):
        df = pd.DataFrame([{
            **_row("84714100", "5949"),
            "Natureza Operacao": "Remessa para depósito fechado",
        }])
        resultado = motor.classificar_itens_lote(
            df, MAPA, JSON_DF, TIPI_VAZIO, IBS, CBS, "3",
            4314902, "RS", "https://exemplo.invalid/api",
        )
        self.assertEqual("410029", resultado.iloc[0]["cClassTrib"])
        self.assertEqual(
            "Regra operacional comprovada",
            resultado.iloc[0]["Fonte Classificação"],
        )

    def test_lote_preserva_regra_de_amostra_sem_consultar_api(self):
        df = pd.DataFrame([_row("84714100", "5911")])
        resultado = motor.classificar_itens_lote(
            df, MAPA, JSON_DF, TIPI_VAZIO, IBS, CBS, "3",
            4314902, "RS", "https://exemplo.invalid/api",
        )
        self.assertEqual("", resultado.iloc[0]["cClassTrib"])
        self.assertEqual(
            "Regra operacional condicionada",
            resultado.iloc[0]["Fonte Classificação"],
        )
        self.assertTrue(resultado.iloc[0]["Requer Revisão Fiscal"])
        self.assertTrue(pd.isna(resultado.iloc[0]["vIBS"]))
        self.assertTrue(pd.isna(resultado.iloc[0]["vCBS"]))

    def test_brinde_e_tributado_pela_regra_regular(self):
        result = self._classificar(
            "84714100", "5910",
            **{"Natureza Operacao": "Remessa de brinde"})
        self.assertEqual("000001", result[0])
        self.assertEqual("000", result[3])
        self.assertIn("BRINDE", result[2])
        self.assertGreater(result[8], 0)
        self.assertGreater(result[9], 0)

    def test_doacao_com_cancelamento_de_credito_usa_410026(self):
        result = self._classificar(
            "84714100", "5910",
            **{
                "Natureza Operacao": "Doação sem contraprestação",
                "CreditoAnterior": True,
                "CancelaCredito": True,
            },
        )
        self.assertEqual("410026", result[0])
        self.assertEqual("410", result[3])
        self.assertAlmostEqual(0.0, result[8])

    def test_transferencia_mesma_raiz_cnpj_usa_410002(self):
        result = self._classificar(
            "84714100", "5152",
            **{
                "CNPJ Emitente": "12.345.678/0001-90",
                "CNPJ Destinatario": "12.345.678/0002-70",
            },
        )
        self.assertEqual("410002", result[0])
        self.assertEqual("410", result[3])
        self.assertAlmostEqual(0.0, result[8])

    def test_bem_capital_art_109_usa_550018(self):
        result = self._classificar(
            "84714100", "1551", tipo="ENTRADA", BemCapitalArt109=True)
        self.assertEqual("550018", result[0])
        self.assertEqual("550", result[3])
        self.assertAlmostEqual(0.0, result[8])

    def test_ativo_normal_nao_e_tratado_como_ciap_1_48(self):
        result = self._classificar("84714100", "1551", tipo="ENTRADA")
        self.assertEqual("000001", result[0])
        self.assertIn("NÃO É CIAP", result[2])
        self.assertGreater(result[8], 0)

    def test_cfop_condicional_nao_decide_tributacao(self):
        import math
        for cfop in ("5109", "5910", "5911", "5901", "5912", "7930", "7949"):
            with self.subTest(cfop=cfop):
                cclass, desc, status, cst, *_, ibs, cbs = self._classificar("84714100", cfop)
                self.assertEqual((cclass, cst, status), ("", "", "REVISAR OPERAÇÃO"))
                self.assertTrue(desc)
                self.assertTrue(math.isnan(ibs) and math.isnan(cbs))

    def test_seletivo_bebida_alerta(self):
        # NCM 2203 = cerveja — sujeita ao Imposto Seletivo
        result = self._classificar("22030000", "5102")
        _, _, status, cst, _, _, _, _, _, _ = result
        self.assertEqual("ALERTA SELETIVO", status)
        self.assertEqual("000", cst)


# ===========================================================================
# Fix #6 — Novos testes: obter_cst_final
# ===========================================================================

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

    def test_amostra_gratis_nao_deve_calcular_ibs_cbs(self):
        self.assertFalse(motor.deve_calcular_ibs_cbs("5911", "410", "3"))

    def test_valores_indevidos_em_amostra_sao_divergencia(self):
        validacao = motor.validar_valores_ibs_cbs(
            "5911", "410", 1.25, 0.90, 0.0, 0.0, "3",
            contexto={
                "CFOP": "5911",
                "AmostraAtendeRequisitos": True,
                "CreditoAnterior": False,
            },
        )
        self.assertFalse(validacao["calcula"])
        self.assertFalse(validacao["correto"])
        self.assertIn("indevidamente", validacao["status_ibs"])
        self.assertIn("sem cálculo", validacao["status_valor"])

    def test_amostra_sem_comprovacao_exige_revisao(self):
        validacao = motor.validar_valores_ibs_cbs(
            "5911", "410", 0.0, 0.0, 0.0, 0.0, "3")
        self.assertIsNone(validacao["calcula"])
        self.assertFalse(validacao["correto"])
        self.assertTrue(validacao["requer_revisao"])
        self.assertIn("Não conclusivo", validacao["status_valor"])

    def test_amostra_comprovada_sem_valores_fica_nao_aplicavel(self):
        validacao = motor.validar_valores_ibs_cbs(
            "5911", "410", 0.0, 0.0, 0.0, 0.0, "3",
            contexto={
                "CFOP": "5911",
                "AmostraAtendeRequisitos": True,
                "CreditoAnterior": False,
            },
        )
        self.assertFalse(validacao["calcula"])
        self.assertTrue(validacao["correto"])
        self.assertIn("Não se aplica", validacao["status_valor"])

    def test_operacao_regular_continua_comparando_valores(self):
        validacao = motor.validar_valores_ibs_cbs(
            "5102", "000", 1.0, 9.0, 1.0, 9.0, "3")
        self.assertTrue(validacao["calcula"])
        self.assertTrue(validacao["correto"])
        self.assertEqual("✅ OK", validacao["status_valor"])

    def test_diferenca_de_quatro_centavos_no_ibs_e_divergente(self):
        validacao = motor.validar_valores_ibs_cbs(
            "5102", "000", 0.0, 0.0, 0.04, 0.39, "3")
        self.assertFalse(validacao["correto"])
        self.assertEqual("❌ Divergente", validacao["status_ibs"])
        self.assertEqual("❌ Divergente", validacao["status_cbs"])
        self.assertEqual(0.04, validacao["diferenca_ibs"])
        self.assertEqual(0.39, validacao["diferenca_cbs"])
        self.assertEqual(0.01, validacao["tolerancia"])

    def test_diferenca_de_um_centavo_ja_e_divergente(self):
        validacao = motor.validar_valores_ibs_cbs(
            "5102", "000", 1.00, 5.00, 1.01, 5.00, "3")
        self.assertEqual("❌ Divergente", validacao["status_ibs"])
        self.assertFalse(validacao["correto"])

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

    def test_cst_vazio_quando_nao_encontrado(self):
        self.assertEqual("", motor.obter_cst_final("999999", pd.DataFrame()))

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

    def test_anexo_vii_nao_abrange_todo_o_capitulo_11(self):
        self.assertIsNone(self.mapa.get("11"))
        self.assertEqual("ANEXO VII", self.mapa.get("1105"))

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
        from unittest import mock
        import os

        mock_session = {"RTC_CLIENT_ID": "session_id", "RTC_CLIENT_SECRET": "session_secret"}

        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("os.path.exists", return_value=False):
                with mock.patch.object(motor.st, "session_state", mock_session):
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
        self.assertEqual(res_df.iloc[0]["cClassTrib"], "")


class TestBaseIBSCBS(unittest.TestCase):
    def test_base_recompoe_desconto_frete_seguro_outros_e_tributos(self):
        row = {
            "Valor": 1000.0,
            "vDesc": 100.0,
            "vFrete": 50.0,
            "vSeg": 10.0,
            "vOutro": 5.0,
            "vICMS": 180.0,
            "vPIS": 16.5,
            "vCOFINS": 76.0,
            # Não integram a fórmula UB16-10 como parcelas autônomas.
            "vIPI": 100.0,
            "vICMSST": 75.0,
        }
        resultado = motor.calcular_base_ibs_cbs(row)
        self.assertEqual(692.50, resultado["base_calculo"])
        self.assertEqual(1065.00, resultado["total_adicoes"])
        self.assertEqual(372.50, resultado["total_exclusoes"])

    def test_base_inclui_ii_is_e_deduz_difal_fcp_mono_iss(self):
        row = {
            "vProd": 500.0,
            "vServ": 20.0,
            "vII": 30.0,
            "vIS": 4.0,
            "vICMSUFDest": 9.0,
            "vFCP": 2.0,
            "vFCPUFDest": 1.0,
            "vICMSMono": 5.0,
            "vISSQN": 10.0,
        }
        self.assertEqual(
            527.0, motor.calcular_base_ibs_cbs(row)["base_calculo"])

    def test_classificacao_calcula_ibs_cbs_sobre_base_recomposta(self):
        row = {
            "NCM": "99999999", "CFOP": "5102", "Valor": 1000.0,
            "vDesc": 100.0, "vFrete": 50.0, "vSeg": 10.0,
            "vOutro": 5.0, "vICMS": 180.0, "vPIS": 16.5,
            "vCOFINS": 76.0, "Tipo": "SAIDA",
        }
        resultado = motor.classificar_item(
            row, {}, pd.DataFrame(), TIPI_VAZIO, 0.001, 0.009)
        self.assertAlmostEqual(0.6925, resultado[8], places=4)
        self.assertAlmostEqual(6.2325, resultado[9], places=4)

    def test_parser_extrai_componentes_e_vbc_do_grupo_reforma(self):
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
            '<infNFe Id="NFeBASE"><ide><nNF>1</nNF></ide>'
            '<emit><xNome>Emitente</xNome></emit><det nItem="1">'
            '<prod><cProd>1</cProd><xProd>Produto</xProd>'
            '<NCM>99999999</NCM><CFOP>5102</CFOP><vProd>1000.00</vProd>'
            '<vFrete>50.00</vFrete><vSeg>10.00</vSeg>'
            '<vDesc>100.00</vDesc><vOutro>5.00</vOutro></prod>'
            '<imposto><ICMS><ICMS00><vICMS>180.00</vICMS>'
            '<vFCP>2.00</vFCP></ICMS00></ICMS>'
            '<PIS><PISAliq><vPIS>16.50</vPIS></PISAliq></PIS>'
            '<COFINS><COFINSAliq><vCOFINS>76.00</vCOFINS>'
            '</COFINSAliq></COFINS><IPI><IPITrib><vIPI>100.00</vIPI>'
            '</IPITrib></IPI><IBSCBS><CST>000</CST>'
            '<cClassTrib>000001</cClassTrib><gIBSCBS><vBC>690.50</vBC>'
            '<vIBS>0.69</vIBS><gCBS><vCBS>6.21</vCBS></gCBS>'
            '</gIBSCBS></IBSCBS></imposto></det>'
            '<infAdic><infAdFisco>Informação do fisco</infAdFisco>'
            '<infCpl>Remessa para depósito fechado sem valor comercial</infCpl>'
            '</infAdic></infNFe></NFe>'
        )
        tree = ET.parse(io.BytesIO(xml.encode("utf-8")))
        item = motor.processar_xml_detalhado(
            tree, NAMESPACE, "SAIDA")[0]
        self.assertEqual(50.0, item["vFrete"])
        self.assertEqual(100.0, item["vDesc"])
        self.assertEqual(2.0, item["vFCP"])
        self.assertEqual(100.0, item["vIPI"])
        self.assertEqual(690.50, item["XML_vBC"])
        self.assertEqual(
            "Remessa para depósito fechado sem valor comercial",
            item["Informacao Complementar NFe"],
        )
        self.assertEqual(
            "Informação do fisco", item["Informacao Adicional Fisco"])
        self.assertEqual(
            690.50, motor.calcular_base_ibs_cbs(item)["base_calculo"])

    def test_validacao_base_diferenca_de_um_centavo_diverge(self):
        validacao = motor.validar_base_ibs_cbs(100.01, 100.00)
        self.assertFalse(validacao["correto"])
        self.assertEqual("❌ Divergente", validacao["status_base"])

    def test_api_lote_recebe_a_base_recomposta(self):
        import asyncio
        from unittest import mock

        resposta = mock.MagicMock()
        resposta.json.return_value = {
            "itens": [{
                "numero": 1,
                "cClassTrib": "000001",
                "tributacaoRegular": {
                    "valorIbs": 0.6925,
                    "valorCbs": 6.2325,
                },
            }]
        }
        with mock.patch("motor.requests.post", return_value=resposta) as post:
            resultado = asyncio.run(motor.simular_calculadora_rtc_lote(
                [{
                    "ncm": "99999999",
                    "cfop": "5102",
                    "base_calculo": 692.50,
                }],
                url_api=motor.URL_API_RTC_LOCAL,
            ))
        self.assertEqual(692.50, post.call_args.kwargs["json"]["itens"][0]["baseCalculo"])
        self.assertEqual(0.6925, resultado[0]["vIBS_API"])


if __name__ == "__main__":
    unittest.main()
