from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree as ET

import pandas as pd
from openpyxl import load_workbook

import auditoria_xml
import correcoes_xml
import rtc_validacao


def gerar(*linhas):
    return correcoes_xml.relatorios_com_resumo(pd.DataFrame([
        {"Chave NF-e": "0" * 44, "Número NF-e": "001", "Item": str(i),
         "Ambiente": "2", **linha} for i, linha in enumerate(linhas, 1)
    ]))


def test_excel_preserva_codigo_zero_ausencia_e_texto():
    abas = gerar({"Divergências fiscais": "CST incompatível com 000001 · tabela indica 000 | Base de cálculo · ❌ Ausente",
                  "Produto": "=2+2", "CST da tabela": "000", "XML_CST_RTC": "410",
                  "XML_vBC_RTC": None, "Base IBS/CBS Sistema": 0})
    wb = load_workbook(BytesIO(auditoria_xml.planilha(abas, correcoes=True)))
    aba = wb["Correções"]
    assert aba["E6"].value == "410" and aba["F6"].value == "000"
    assert aba["E7"].value == "Ausente ou inválido" and aba["F7"].value == 0
    assert aba["P6"].value == "0" * 44
    assert aba["M6"].data_type == "s" and aba["M6"].value == "=2+2"
    assert aba.freeze_panes == "D6"


def test_separa_referencias_do_mesmo_campo():
    abas = gerar({"Divergências fiscais": "vCBS · XML 1.00, cálculo local 0.90 | CBS difere do retorno RTC",
                  "XML_vCBS": 1, "Conferência_vCBS": Decimal(".90"), "CBS esperado (RTC)": .88})
    df = abas["Correções"]
    assert df["Esperado"].tolist() == [.90, .88]
    assert df["Origem"].tolist() == ["Matemática local", "Calculadora RTC"]
    assert set(df["Campo XML"]) == {"IBSCBS/gIBSCBS/gCBS/vCBS"}


def test_revisao_sem_sugestao_nem_falso_erro():
    abas = gerar({"Requer Revisão Fiscal": True, "Motivo Fiscal": "Conferir CIAP", "CFOP": "1604",
                  "XML_cClass": "410999", "Avisos e pendências": "Conferir CIAP | XSD não conferido"})
    assert abas["Correções"].empty
    assert abas["Revisão fiscal"].iloc[0]["Esperado"] == "A confirmar"
    assert abas["Pendências"].iloc[0]["Detalhe"] == "XSD não conferido"


def test_total_uma_vez_por_nota_sem_perder_itens():
    raiz = ET.fromstring('<infNFe xmlns="http://www.portalfiscal.inf.br/nfe"><total>'
                         '<IBSCBSTot><gCBS><vCBS>3</vCBS></gCBS></IBSCBSTot></total></infNFe>')
    totais = {}
    itens = [{"XML_vCBS": Decimal("1")}] * 2
    erros = rtc_validacao.conferir_documento(raiz, itens, "2026-11-20", "55", "1", detalhes=totais)
    linha = {"Divergências fiscais": erros[0] + " | IBSCBS/cClassTrib ausente", "Alertas RTC do DF-e": erros[0], **totais}
    df = gerar(linha, linha, {**linha, "Chave NF-e": "1" * 44})["Correções"]
    notas = df.loc[df.Item == "Nota"]
    assert len(notas) == 2 and len(df) == 5
    assert notas.Encontrado.eq(3).all() and notas.Esperado.eq(2).all()


def test_sem_ocorrencias():
    abas = gerar({})
    assert abas["Correções"].empty and abas["Pendências"].empty
    assert abas["Resumo"]["Registros"].tolist() == [1, 0, 0, 0]


def test_campo_is_e_valor_de_referencia():
    linha = {"XML_vIS": 10, "Divergências fiscais":
             "Conferência informativa do IS: vIS difere do cálculo pelos campos declarados (11.22)"}
    registro = gerar(linha)["Correções"].iloc[0]
    assert registro["Campo XML"] == "IS/vIS"
    assert registro["Encontrado"] == 10 and registro["Esperado"] == 11.22
