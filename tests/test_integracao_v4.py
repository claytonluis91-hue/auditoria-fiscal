from decimal import Decimal
from xml.etree import ElementTree as ET

import rtc_validacao as rtc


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


def campos_reduzidos():
    det = ET.fromstring("""<det xmlns="http://www.portalfiscal.inf.br/nfe">
    <imposto><IBSCBS><CST>000</CST><cClassTrib>000001</cClassTrib><gIBSCBS>
    <vBC>100</vBC><gIBSUF><pIBSUF>0.1</pIBSUF><vIBSUF>0.10</vIBSUF></gIBSUF>
    <gIBSMun><pIBSMun>0</pIBSMun><vIBSMun>0</vIBSMun></gIBSMun><vIBS>0.10</vIBS>
    <gCBS><pCBS>0.9</pCBS><gRed><pRedAliq>60</pRedAliq><pAliqEfet>0.36</pAliqEfet></gRed>
    <gDif><vDif>0.02</vDif></gDif><gDevTrib><vDevTrib>0.01</vDevTrib></gDevTrib>
    <vCBS>0.33</vCBS></gCBS></gIBSCBS></IBSCBS></imposto></det>""")
    return rtc.campos_item(det, det[0])


def test_matematica_independente_do_rtc():
    campos = campos_reduzidos()
    linha = auditar(**campos)
    assert linha["Matemática local"] == "Conferida"
    assert linha["Comparação RTC"] == "Estimativa local selecionada"
    assert linha["Resultado"] == "Atenção"
    assert not linha["Divergências fiscais"]
    assert linha["Conferência_vCBS"] == Decimal("0.33")
    assert linha["CBS esperado (RTC)"] is None


def test_divergencia_local_sem_api_e_tolerancia():
    campos = campos_reduzidos()
    campos["XML_vCBS"] = .34
    assert rtc.matematica_xml(campos)[0] == "Conferida"
    campos["XML_vCBS"] = .35
    linha = auditar(**campos)
    assert linha["Resultado"] == "Divergência"
    assert "vCBS" in linha["Divergências fiscais"]
    assert linha["Diferença local CBS"] == Decimal("0.02")


def test_reducao_inconsistente_e_ausencia_nao_equivale_a_zero():
    campos = campos_reduzidos()
    campos["XML_pRedAliqCBS"] = 50
    assert "alíquota efetiva" in rtc.matematica_xml(campos)[1][0]
    campos["XML_pRedAliqCBS"] = None
    assert "pRedAliq" in rtc.matematica_xml(campos)[0]
    campos["XML_vIBSMun"] = None
    assert "vIBSMun" in rtc.matematica_xml(campos)[0]


def test_motivos_de_pendencia_rtc():
    from datetime import date
    dados = {"XML_grupo_IBSCBS": True, "XML_vBC_RTC": 100, "Cálculo RTC habilitado": True,
             "Situação da consulta RTC": "Erro de conexão", "cClassTrib enviado ao RTC": "000001",
             "cClassTrib": "000001", "Origem da base consultada": "vBC declarada no XML"}
    def motivo(api=True, calcula=True):
        return auditoria_xml.impedimento_rtc(dados, calcula, date(2026, 12, 10), "000001", api)
    assert motivo() is None
    assert motivo(False) == "Erro de conexão"
    assert "Não aplicável" in motivo(False, False)
    dados["cClassTrib enviado ao RTC"] = "200001"
    assert "difere do XML" in motivo()
    dados["XML_vBC_RTC"] = None
    assert "vBC" in motivo()
    dados["XML_gIBSCBSMono"] = True
    assert "monofásico" in motivo()

def test_retorno_incompleto_nao_vira_zero():
    regular = {"valorIbs": 0}
    dados = {"itens": [{"numero": 1, "cClassTrib": "000001", "tributacaoRegular": regular}]}
    assert not list(motor.interpretar_resposta_rtc(dados))
    regular["valorCbs"] = 0
    assert list(motor.interpretar_resposta_rtc(dados)) == [(1, "000001", 0, 0)]


def test_ciap_sem_base_nao_e_venda_nem_aprovacao_automatica():
    linha = auditar(CFOP="1604", Tipo="ENTRADA", NCM="00000000", Valor=0,
                    XML_CST_RTC="410", XML_cClass="410999", XML_gIBSCBS=False,
                    XML_vBC_RTC=None, XML_vIBS=None, XML_vCBS=None)
    assert linha["Resultado"] == "Atenção"
    assert "CIAP" in linha["Motivo Fiscal"]
    assert linha["Requer Revisão Fiscal"]
    assert "Ausente" not in linha["Status Base"]
    assert not linha["Divergências fiscais"]
    assert not linha["cClassTrib sugerido (estimativa)"]


def test_ciap_nao_esconde_erro_de_codigo():
    linha = auditar(CFOP="1604", XML_CST_RTC="000", XML_cClass="410999")
    assert "CST incompatível" in linha["Divergências fiscais"]


def test_distribuicao_de_cesta_nao_presume_nao_incidencia():
    linha = auditar(CFOP="5949", **{"Natureza Operacao": "DISTRIBUIÇÃO DE CESTA BÁSICA"})
    assert "beneficiários" in linha["Motivo Fiscal"]
    assert linha["Requer Revisão Fiscal"]
    assert not linha["Hipótese para revisão"]


def test_separacao_de_emissao_propria_preserva_origem():
    df = pd.DataFrame({"CNPJ Emitente": ["11111111000111"] * 3, "tpNF": ["0", "1", "1"],
                       "Tipo": ["SAIDA"] * 3, "Item": [1, 2, 3]})
    saidas, entradas = auditoria_xml.separar_emissao_propria(df)
    assert saidas.Item.tolist() == [2, 3]
    assert entradas.Item.tolist() == [1] and entradas.Tipo.tolist() == ["ENTRADA"]
    assert df.Tipo.eq("SAIDA").all()
    assert not auditoria_xml.lote_misto_proprio(saidas)
    assert not auditoria_xml.lote_misto_proprio(df.assign(tpNF=["0", "1", None]))
    df.loc[0, "CNPJ Emitente"] = "22222222000122"
    assert not auditoria_xml.lote_misto_proprio(df)


def test_filtro_revisao_independe_da_severidade():
    dados = pd.DataFrame({"Resultado": ["Conferido", "Atenção", "Atenção", "Divergência"],
                          "Requer Revisão Fiscal": [False, False, True, True]})
    filtrar = auditoria_xml.filtrar_pendencias
    assert filtrar(dados, "Revisão fiscal").index.tolist() == [2, 3]
    assert filtrar(dados, "Todas as pendências").index.tolist() == [1, 2, 3]
    assert filtrar(dados, "Divergência").index.tolist() == [3]
    assert filtrar(pd.DataFrame(), "Revisão fiscal").empty
