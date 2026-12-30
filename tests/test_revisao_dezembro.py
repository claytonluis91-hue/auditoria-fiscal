from datetime import date
from decimal import Decimal
from xml.etree import ElementTree as ET

import pandas as pd
import pytest

import auditoria_xml as au
import rtc_validacao as rtc
import nota_fiscal
import transicao_rtc as tr


@pytest.mark.parametrize("data,amb,risco", [
    ("2026-12-31","1",105), ("2027-01-01","1",105), ("2027-02-28","1",105),
    ("2027-03-01","1",None), ("2027-02-28","2",None)])
def test_conciliacao_por_nota(data,amb,risco):
    inf = ET.fromstring("""<infNFe xmlns="http://www.portalfiscal.inf.br/nfe">
    <ide><finNFe>1</finNFe></ide><total><ICMSTot><vNF>1000</vNF></ICMSTot>
    <IBSCBSTot><gIBS><vIBS>1</vIBS></gIBS><gCBS><vCBS>104</vCBS></gCBS></IBSCBSTot></total>
    <pag><detPag><vPag>1107</vPag></detPag><vTroco>2</vTroco></pag>
    <cobr><dup><vDup>1105</vDup></dup></cobr></infNFe>""")
    d = {}
    tr.documento(inf,[],date.fromisoformat(data),amb,d)
    assert d["XML_possivelRepasse"] == risco
    row = {"Chave NF-e":"1"*44,"Ambiente":amb,"Número NF-e":"1","Emissão":data,
           "Fluxo":"ENTRADA","CNPJ/CPF emitente":"x","Emitente":"A",**d}
    nf,forn = tr.financeiro(pd.DataFrame([row,row]))
    assert len(nf)==1
    if risco:
        assert forn["Possível repasse"].sum()==105
    elif amb=="2":
        assert forn.empty


def test_preco_final():
    c = dict(XML_vProdFinal=101,XML_vProd=100,XML_qCom=2,XML_vUnComFinal="50.505",XML_finNFe="1",XML_vFrete=5)
    assert not tr.finais_item(c,date(2027,3,15),"1")
    assert tr.finais_item(c,date(2027,4,5),"1")==["Preço final: vFreteFinal ausente"]
    c.update(XML_vFreteFinal=4,XML_vUnComFinal=51)
    assert len(tr.finais_item(c,date(2027,4,5),"1"))==2
    inf=ET.fromstring('<infNFe xmlns="http://www.portalfiscal.inf.br/nfe"><total><vProdFinalTot>200</vProdFinalTot></total></infNFe>')
    assert tr.documento(inf,[c,c],date(2027,3,15),"1",{})[0].startswith("W01b-20")


def test_is_grupo_novo_e_tabela():
    det=ET.fromstring("""<det xmlns="http://www.portalfiscal.inf.br/nfe"><prod><EXTIPI>01</EXTIPI></prod>
    <imposto><IS><CSTIS>000</CSTIS><cClassTribIS>000001</cClassTribIS><gIS>
    <vBCIS>100</vBCIS><pIS>2.60</pIS><vIS>2.60</vIS></gIS></IS></imposto></det>""")
    c=rtc.campos_item(det,det.find(tr.NS+"imposto"))
    c.update({"NCM":"22021000","Ambiente DF-e":"1","Modelo DF-e":"55"})
    assert c["XML_vIS"]==Decimal("2.60")
    assert not tr.seletivo(c,date(2027,3,15))
    assert not rtc.conferir_seletivo(c)
    c["XML_EXTIPI"]="03"
    assert tr.seletivo(c,date(2027,3,15))
    assert [len(t) for t in tr.tabelas().values()]==[149,39,5]


def test_modelo_por_versao():
    tipi=pd.DataFrame(index=["85171300"])
    def conferir(cod,mod,dia):
        return au.conferir_vinculo("5102","85171300",cod[:3],cod,dia,mod,tipi)[0]
    assert conferir("550024","55",date(2026,11,10))
    assert not conferir("550024","55",tr.TABELA)
    assert conferir("510002","55",tr.TABELA)
    assert conferir("200015","65",tr.TABELA)


def test_evento_referencia_temporal():
    e={"chave":"x","tipo":"211122","ambiente":"1"}
    row={"Chave NFe":"x","Ambiente DF-e":"1","XML_finNFe":"4","XML_refs_cab":"2703"}
    assert "2P21-70" in tr.validar_eventos([e],pd.DataFrame([row]))[0]["Conferência local"]
    row["XML_refs_cab"]="2702"
    assert "2P21-70" not in tr.validar_eventos([e],pd.DataFrame([row]))[0]["Conferência local"]


def test_antecipacao_e_monofasia():
    c={"Modelo DF-e":"55","Ambiente DF-e":"1","dhEmi":"2027-02-28","XML_finNFe":"6",
       "XML_tpNFDebito":"06","XML_gruposAntigos":"PIS,COFINS,IPI"}
    assert not rtc.conferir_item(c)
    c["dhEmi"]="2027-03-01"
    assert any("B25-80" in a for a in rtc.conferir_item(c))
    c.update(XML_CBSAdValorem=True,XML_finNFe="4")
    assert len(tr.monofasia(c,{"Tributação Monofásica Normal":"Sim"}))==2
    c["XML_refs_cab"]="2611"
    assert not tr.monofasia(c,{})


def test_espelho_teste_sem_repasse():
    df=pd.DataFrame([{"Descrição":"A","Qtd.":1,"Valor unitário":1000,"IBS (%)":0.1,"CBS (%)":10.4}])
    itens,totais=nota_fiscal.calcular_itens_nota(df,teste=True)
    assert totais["nota"]==1000 and totais["tributos"]==105
    assert itens.iloc[0]["Total item"]==1000


def test_versao_schema_e_evento():
    assert rtc.selecionar_xsd("2026-12-20","1")=="010i-v1.02"
    assert rtc.selecionar_xsd("2026-12-21","1")=="010i-v1.03"
    raiz=ET.fromstring('<procEventoNFe xmlns="http://www.portalfiscal.inf.br/nfe"><evento><infEvento><detEvento/></infEvento></evento></procEventoNFe>')
    assert rtc.validar_evento_rtc(raiz,"211122").startswith("Conferir detEvento")


@pytest.mark.parametrize("pago", ["100.01", "109.99", "110.01"])
def test_financeiro_nao_certifica_diferenca_de_centavo(pago):
    inf = ET.fromstring(f'''<infNFe xmlns="http://www.portalfiscal.inf.br/nfe">
    <ide><finNFe>1</finNFe></ide><total><ICMSTot><vNF>100</vNF></ICMSTot>
    <IBSCBSTot><gIBS><vIBS>1</vIBS></gIBS><gCBS><vCBS>9</vCBS></gCBS></IBSCBSTot></total>
    <pag><detPag><vPag>{pago}</vPag></detPag></pag></infNFe>''')
    d = {}
    tr.documento(inf, [], date(2027,1,1), "1", d)
    assert d["XML_possivelRepasse"] is None
    assert d["XML_conciliacao"] == "Diferença a conciliar"


def test_tolerancia_de_taxa_nao_oculta_divergencia_de_outro_tributo():
    row = {"NCM": "85171300", "CFOP": "5102", "Tipo": "SAIDA", "Valor": 100,
           "dhEmi":"2027-01-15","Modelo DF-e":"55","CRT XML":"3",
           "XML_grupo_IBSCBS":True,"XML_vBC_RTC":100,"XML_cClass":"000001",
           "XML_CST_RTC":"000","XML_vIBS":0.10,"XML_vCBS":0.9,
           "XML_pCBS":0.9,"XML_pIBSUF":0.05,"XML_pIBSMun":0.05,
           "Decisão de cálculo":True,"Base IBS/CBS Sistema":100,
           "Carga Projetada":10.5,"Fonte Classificação":"API Primária",
           "cClassTrib enviado ao RTC":"000001","cClassTrib":"000001",
           "Origem da base consultada":"vBC declarada no XML","vIBS":0.14,"vCBS":10.40}
    linha = au.relatorio_itens(pd.DataFrame([row]), pd.DataFrame(),
                               pd.DataFrame(index=["85171300"]), None, None, ()).iloc[0]
    assert "IBS difere do retorno RTC" in linha["Divergências fiscais"]
    assert "CBS difere do retorno RTC" in linha["Avisos e pendências"]
