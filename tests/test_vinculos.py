from datetime import date
import io
import zipfile

import pandas as pd
import pytest

import auditoria_xml as auditoria
import motor
import simulador_fiscal as fiscal


@pytest.fixture(scope="module")
def tipi():
    return motor.carregar_tipi()


def test_referencia_oficial_e_anexos(tipi):
    tabela = motor.carregar_json_regras()
    assert len(auditoria.referencia()["cfop"]) == 619
    assert len(auditoria.referencia()["classificacoes"]) == 173
    pendencias = auditoria.verificar_bases(tabela, tipi)
    assert set(pendencias["Código"]) == {"90219089", "28273998"}
    tabela.loc[0, auditoria.CST] = "410"
    assert "000001" in auditoria.verificar_bases(tabela, tipi)["Código"].values


def test_vinculo_nao_confunde_natureza_e_cst(tipi):
    dados = pd.DataFrame([
        ["5.102", "1006.30.21", "000", "200003"],
        ["5102", "10063021", "200", "200003"],
        ["5910", "10063021", "410", "410001"],
        ["5102", "85171300", "200", "200003"],
    ], columns=["CFOP", "NCM", "CST", "cClassTrib"])
    saida = auditoria.revisar_cadastro(dados, tipi, date(2026, 12, 12))
    assert saida["Resultado"].tolist() == ["Divergência", "Atenção", "Atenção", "Atenção"]
    assert saida.iloc[0]["CST da tabela"] == "200"
    assert "Mais de um par" in saida.iloc[1]["Achados"]
    assert "Bonificação" in saida.iloc[2]["Achados"]
    assert "sem correspondência" in saida.iloc[3]["Achados"]
    assert auditoria.planilha({"Vínculos": saida}).startswith(b"PK")


def test_nao_usa_entrada_do_comprador_como_sentido_xml(tipi):
    args = ("5102", "85171300", "000", "000001", date(2026, 12, 12), "55", tipi)
    assert not auditoria.conferir_vinculo(*args, "1")[0]
    assert auditoria.conferir_vinculo(*args, "0")[0]


def test_zip_com_evento_e_duplicidade():
    estado = fiscal.estado_inicial()
    nota = fiscal.criar_documento(*estado["empresas"][:2], {"quantidade": 1, "valor_unitario": 100},
                                   emissao=date(2026, 12, 10))
    xml = fiscal.gerar_xml_rtc(nota).replace(b"</ide>", b"<tpAmb>2</tpAmb></ide>")
    chave = nota["chave"]
    campos = f"<chNFe>{chave}</chNFe><tpAmb>2</tpAmb><tpEvento>110111</tpEvento><nSeqEvento>1</nSeqEvento>"
    evento = f"""<procEventoNFe xmlns="http://www.portalfiscal.inf.br/nfe">
    <evento><infEvento Id="ID110111{chave}01">{campos}</infEvento></evento>
    <retEvento><infEvento>{campos}<cStat>135</cStat><nProt>123456789012345</nProt>
    <dhRegEvento>2026-12-11T10:00:00-03:00</dhRegEvento></infEvento></retEvento></procEventoNFe>"""
    arq = io.BytesIO()
    arq.name = "notas.zip"
    with zipfile.ZipFile(arq, "w") as z:
        z.writestr("nota.xml", xml)
        z.writestr("copia.xml", xml)
        z.writestr("evento.xml", evento)
        z.writestr("falha.xml", "<xml")
    dados, eventos, erros = auditoria.ler_documentos([arq], "ENTRADA")
    assert len(erros) == 1 and len(eventos) == 1
    ativos, fora = auditoria.separar_documentos(dados, [])
    assert len(ativos) == len(fora) == 1
    assert auditoria.separar_documentos(dados, eventos)[0].empty
    assert len(auditoria.separar_documentos(dados, [dict(eventos[0], ambiente="1")])[0]) == 1
    dados.loc[0, "Valor"] += 5
    assert auditoria.separar_documentos(dados, [])[0].empty


def test_cruzamento_itens_nao_compensa_diferencas():
    xml = pd.DataFrame({"Chave NFe": ["A","A"], "Item do DF-e": ["1","2"],
                        "NCM": ["10063021","10063021"], "CFOP": ["5102","5102"],
                        "Valor": [30,70], "Tipo": ["ENTRADA","ENTRADA"]})
    sped = xml.assign(CFOP="1102")
    assert auditoria.cruzar_itens(xml, sped).empty
    sped["Valor"] = [40,60]
    assert auditoria.cruzar(xml, sped).empty
    assert len(auditoria.cruzar_itens(xml, sped)) == 2
