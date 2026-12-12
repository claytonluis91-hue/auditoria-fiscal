import pandas as pd

import auditoria_xml
import motor


def auditar(**campos):
    item = {"NCM": "85171300", "CFOP": "5102", "Tipo": "SAIDA", "Valor": 100,
            "dhEmi": "2026-12-10", "Modelo DF-e": "55", "CRT XML": "3",
            "XML_grupo_IBSCBS": True, "XML_gIBSCBS": True, "XML_cClass": "000001",
            "XML_CST_RTC": "000", "XML_vBC_RTC": 100, "XML_vIBS": .1, "XML_vCBS": .9,
            "Validação XSD": "Válido", **campos}
    tabela = motor.carregar_json_regras()
    tipi = pd.DataFrame({"descricao": ["Telefone"]}, index=["85171300"])
    lote = motor.classificar_itens_lote(pd.DataFrame([item]), motor.carregar_base_legal(),
        tabela, tipi, .001, .009, "3", 4314902, "RS", url_api=None)
    return auditoria_xml.relatorio_itens(lote, tabela, tipi, None, None, ()).iloc[0]


def test_divergencia_de_um_centavo_na_base_recomposta():
    linha = auditar(vFrete=5, vDesc=2, XML_vBC_RTC=102.99)
    assert linha["Base IBS/CBS Sistema"] == 103
    assert linha["Diferença Base"] == .01
    assert linha["Resultado"] == "Divergência"


def test_hipotese_nao_confirmada_permanece_em_revisao():
    linha = auditar(CFOP="5911", XML_cClass="410003", XML_CST_RTC="410",
                    XML_vBC_RTC=None, XML_vIBS=None, XML_vCBS=None)
    assert linha["Hipótese para revisão"] == "410003"
    assert linha["Resultado"] == "Atenção"
    assert linha["Requer Revisão Fiscal"]


def test_operacao_comprovada_com_valor_indevido():
    linha = auditar(CFOP="5911", XML_cClass="410003", XML_CST_RTC="410",
                    AmostraAtendeRequisitos=True, CreditoAnterior=False,
                    XML_vBC_RTC=None, XML_vIBS=.01, XML_vCBS=0)
    assert linha["Resultado"] == "Divergência"
    assert "indevido" in linha["Achados"].lower()
