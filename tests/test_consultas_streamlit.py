from io import BytesIO
from unittest.mock import Mock, patch

import pandas as pd
from openpyxl import load_workbook

import motor
import utils


def test_consulta_e_saneamento_com_links_controlados():
    coluna = "Base Legal (Clique Aqui)"
    url = utils.criar_link_lei("10063021")
    assert url.endswith("text=1006.30.21")
    assert not utils.criar_link_lei("10..063021")
    df = pd.DataFrame({"NCM": [" 1006.30.21 ", "=1+2"], "Produto": ["=2+3", "https://example.org"],
                       coluna: [url, "https://example.org"]})
    for arquivo in (utils.gerar_excel_final_com_links(df.rename(columns={"NCM": "NCM Original"})),
                    utils.gerar_excel_saneamento(df, df)):
        for aba in load_workbook(BytesIO(arquivo)):
            assert aba["A3"].data_type == aba["B2"].data_type == "s"
            assert aba["B3"].hyperlink is None
            assert aba["C2"].hyperlink.target + "#" + aba["C2"].hyperlink.location == url
            assert aba["C3"].hyperlink is None


def test_regra_nao_aceita_sufixos_invalidos():
    def classificar(codigo):
        return motor.classificar_item({"NCM": codigo, "CFOP": "5102", "vProd": 100},
                                      motor.carregar_base_legal(), motor.carregar_json_regras(), pd.DataFrame(), 0.001, 0.009)
    assert classificar(" 1006.30.21 ")[0] == "200003"
    assert classificar(" 1006.30.21 ") == classificar("10063021")
    assert not classificar("10063021a")[0]


def test_rtc_interrompe_lote_e_permite_nova_tentativa():
    linhas = pd.DataFrame([{"NCM": str(10063000+i), "XML_cClass": "200003", "dhEmi": "2026-12-10"}
                           for i in range(50)])
    motor.consultar_vinculo_ncm_rtc.clear()
    with patch.object(motor.requests, "get", return_value=Mock(headers={"Content-Type": "text/html"})) as get:
        assert motor.conferir_vinculos_ncm_rtc(linhas, motor.URL_API_RTC_OFICIAL) == ["Consulta indisponível"] * 50
        assert get.call_count == 1
        get.side_effect = motor.requests.Timeout()
        motor.conferir_vinculos_ncm_rtc(linhas, motor.URL_API_RTC_OFICIAL)
        assert get.call_count == 2
