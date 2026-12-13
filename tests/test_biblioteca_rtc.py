from decimal import Decimal
from xml.etree import ElementTree as ET

import pandas as pd
import biblioteca_rtc as bib
import correcoes_xml
import rtc_validacao as rtc


def test_indice_e_busca():
    assert set(map(str, range(1, 545))) <= bib.indice().keys()
    assert len(bib.indice()) == 580
    assert "Revogado" in bib.indice()["217"]["inicio"]
    assert bib.buscar("Art. 7º-A") == ["7-A"]
    assert "12" in bib.buscar("base de calculo")
    assert "125" in bib.buscar("1006.30.21", "NCM")
    assert "47" in bib.buscar("1.604", "CFOP")
    assert bib.buscar("000001", "cClassTrib") == ["4"]
    assert bib.buscar("999999", "cClassTrib") == []
    assert set(bib.FICHAS) <= bib.indice().keys()


def campos(data="2026-12-14", ambiente="1", **kw):
    return {"Modelo DF-e":"55", "Ambiente DF-e":ambiente, "dhEmi":data, **kw}


def test_liquido_e_cronograma():
    item = dict(XML_finNFe="1", XML_vProdLiq=9, Conferência_vProdLiq=10)
    assert not rtc.conferir_item(campos("2026-12-13", **item))
    assert rtc.conferir_item(campos(**item))[0].startswith("I11c-20")
    item["XML_vProdLiq"] = "9.99"
    assert not rtc.conferir_item(campos(**item))
    item["XML_finNFe"] = "4"
    item["XML_vProdLiq"] = 8
    assert not rtc.conferir_item(campos(**item))


def test_total_liquido_por_documento():
    raiz = ET.fromstring('<infNFe xmlns="http://www.portalfiscal.inf.br/nfe"><total/></infNFe>')
    itens = [{"XML_vProdLiq": 14}, {"XML_vProdLiq": 0}]
    def erros():
        return rtc.conferir_documento(raiz, itens, "2026-12-14","55","1")
    assert erros()[0].startswith("W01a-10")
    tag = ET.SubElement(raiz[0], "{" + rtc.NS["n"] + "}vProdLiqTot")
    tag.text = "15"
    assert erros()[0].startswith("W01a-20")
    tag.text = "14"
    assert not erros()


def test_reducao_independente_do_ibs_e_governo():
    det = ET.fromstring("""<det xmlns="http://www.portalfiscal.inf.br/nfe">
    <prod><qCom>2</qCom><vUnComLiq>8.125</vUnComLiq><vProdLiq>16.25</vProdLiq></prod>
    <imposto><IBSCBS><gIBSCBS><vBC>100</vBC><gRedBC><vRedBCIBS>10</vRedBCIBS></gRedBC>
    <gIBSUF><pIBSUF>1</pIBSUF><vIBSUF>0.90</vIBSUF></gIBSUF>
    <gCBS><pCBS>10</pCBS><gRed><pRedAliq>40</pRedAliq><pAliqEfet>5.7</pAliqEfet></gRed>
    <vCBS>5.70</vCBS></gCBS></gIBSCBS></IBSCBS></imposto></det>""")
    ide = ET.fromstring('<ide xmlns="http://www.portalfiscal.inf.br/nfe"><gCompraGov><pRedutor>5</pRedutor></gCompraGov></ide>')
    item = rtc.campos_item(det,det[1],ide)
    assert item["Conferência_vCBS"] == Decimal("5.70")
    assert item["Conferência_vIBSUF"] == Decimal(".90")
    assert item["Conferência_vProdLiq"] == Decimal("16.25")
    assert rtc.matematica_xml(item)[2]["Alíquota efetiva local CBS (%)"] == Decimal("5.7000")


def test_ativacao_pagamento_reducao_credito():
    item = dict(XML_tpNFDebito="06")
    assert not rtc.conferir_item(campos("2027-02-28", **item))
    assert rtc.conferir_item(campos("2027-03-01", **item))[0].startswith("NB01-30")
    assert rtc.conferir_item(campos("2027-02-01","2", **item))[0].startswith("NB01-30")
    item = dict(XML_gRedBC=True, XML_vBC_RTC=10, XML_vRedBCCBS=11, XML_indBemMovelUsado="2")
    assert not rtc.conferir_item(campos("2027-03-21", **item))
    assert rtc.conferir_item(campos("2027-03-22", **item))[0].startswith("UB16c-10")
    assert rtc.conferir_item(campos(XML_cCredPres="01"))[0].startswith("UB122-12")
    assert not rtc.conferir_item(campos("2026-12-08",XML_cCredPres="01"))


def test_previa_nao_altera_passado_e_deduplica_nota():
    item = {"Número NF-e":"1","Item":"1","Fluxo":"SAIDA","Emissão":"2026-11-10","Ambiente":"1",
            "Chave NF-e":"a","Arquivo":"nota.xml","XML_vItem":None,"XML_gIBSCBS":True,
            "XML_grupoTotalRTC":"Presente","XML_vNFTot":None}
    df = pd.DataFrame([item,{**item,"Item":"2","XML_vItem":0},{**item,"Emissão":"2027-04-26"}])
    assert correcoes_xml.previa_totais(df)["Campo XML"].tolist() == ["det/vItem","total/vNFTot"]
    assert "Campo XML" not in df
