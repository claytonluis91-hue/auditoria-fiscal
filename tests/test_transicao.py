from datetime import date

import pandas as pd
import pytest

import calendario_rtc
import motor
import relatorio
import rtc_validacao
import simulador_fiscal as fiscal


def lote(itens, **opcoes):
    regras = motor.carregar_aliquotas_nominais_rtc([dict(
        municipio=3550308, inicio="2027-01-01", fim="2027-12-31",
        ibs_estadual="0.05", ibs_municipal="0.05", cbs="8", referencia="Cenário de teste",
    )])
    base = dict(NCM="85171300", CFOP="5102", Valor=100, Produto="Telefone", Tipo="SAIDA")
    return motor.classificar_itens_lote(
        pd.DataFrame([{**base, **item} for item in itens]), motor.carregar_base_legal(),
        motor.carregar_json_regras(), pd.DataFrame(), .001, .009, "3", 3550308, "SP",
        url_api=None, aliquotas_nominais=regras, **opcoes,
    )


def test_vigencia_local_e_pdf():
    dados = lote([
        dict(dhEmi="31122026"), dict(dhEmi="01012027"), dict(dhEmi="31/12/2027"),
        dict(dhEmi="2028-01-01"), dict(dhEmi="inválida"),
        {"dhEmi": "2027-06-10", "Município IBS informado": "4314902"},
    ])
    assert dados.vCBS[:3].tolist() == pytest.approx([.9, 8, 8])
    assert dados.vIBS[:3].tolist() == pytest.approx([.1, .1, .1])
    assert dados["Carga Projetada"][3:].isna().all()
    assert dados["Split simulado"][3:].isna().all()
    for amostra in (dados, dados.iloc[:3]):
        assert relatorio.gerar_pdf_bytes("Teste", amostra, pd.DataFrame()).startswith(b"%PDF")


def test_opcao_por_empresa_semestre_e_tipo():
    cnpj = "12345678000190"
    item = {"CRT XML": "1", "Chave NFe": "352701" + cnpj + "0"*24, "dhEmi": "2027-06-30"}
    dados = lote([item, {**item, "dhEmi": "2027-07-01"}, {**item, "Tipo": "ENTRADA"},
                  {**item, "Chave NFe": "0"*44}], semestre_hibrido=(2027, 1, cnpj))
    assert dados.vCBS[0] == 8
    assert dados.vCBS[1:].isna().all()


def test_seletivo_misto():
    campos = dict(XML_grupo_IS=True, XML_vBCIS=100, XML_pIS=10,
                  XML_adRemIS=2, XML_qTribIS=3, XML_uTribIS="L", XML_vIS=16)
    assert not rtc_validacao.conferir_seletivo(campos)
    assert rtc_validacao.conferir_seletivo({**campos, "XML_vIS": 10})
    assert rtc_validacao.conferir_seletivo({**campos, "XML_qTribIS": None})


def test_csv_atomico():
    estado = fiscal.estado_inicial()
    nota = fiscal.criar_documento(*estado["empresas"][:2],
        {"quantidade": 1, "valor_unitario": 1000, "p_ibs_uf": 0.1, "p_cbs": 0.9},
        emissao=date(2026, 12, 10))
    xml = fiscal.gerar_xml_rtc(nota).replace(b"</ide>", b"<tpAmb>2</tpAmb></ide>")
    doc = fiscal.parse_xml_documento(xml, "nota.xml")
    estado["documentos"].append(doc)
    linha = f"{doc['chave']};{doc['ambiente']};REF1;2026-12-12;0,50;3,00\n"
    csv = fiscal.CABECALHO_SPLIT + "\n" + linha
    with pytest.raises(ValueError, match="já foi conciliada"):
        fiscal.conciliar_split_csv(estado, "teste.csv", (csv + linha).encode())
    assert not doc.get("extincoes_conciliadas")
    assert fiscal.conciliar_split_csv(estado, "teste.csv", csv.encode()) == 1
    assert estado["documentos"][-1]["status_debito"] == "Parcial"


def test_svrs():
    html = "<time datetime=' 09/12/2026'></time><h2>NT 2025.002 RTC</h2>"
    assert calendario_rtc.publicacoes_rtc(html)[0][0] == date(2026, 12, 9)
    with pytest.raises(ValueError):
        calendario_rtc.publicacoes_rtc("<html></html>")
