from datetime import date

import pandas as pd

from calendario_rtc import MARCOS
from orientacoes_2027 import ATO_30, anotar_relatorio, orientar_item


def test_simples_limites_sem_criar_divergencia():
    regime = "Simples com opção regular confirmada"
    dados = pd.DataFrame({
        "Emissão": ["2026-12-31", "2027-01-01", "2027-02-28", "2027-03-01", None],
        "Regime IBS/CBS": regime, "Resultado": "Conferido", "XML_vCBS": 1.25,
    })
    antes = dados.copy()
    anotar_relatorio(dados)
    assert dados["Orientação de transição"].str.contains("CGSN 200").tolist() == [False, True, True, False, False]
    pd.testing.assert_frame_equal(dados[antes.columns], antes)
    assert not orientar_item("2027-01-01", "CRT 1", False, "L")


def test_combustiveis_exigem_contexto():
    assert "20 °C" in orientar_item("2027-01-01", "CRT 3", True, " l ")
    for data, grupo, unidade in [("2026-12-31", True, "L"), ("2027-01-01", True, "KG"),
                                 ("2027-01-01", False, "L"), ("2027-01-01", None, "L")]:
        assert not orientar_item(data, "CRT 3", grupo, unidade)


def test_cnpj_preserva_demais_prazos():
    marco, = [m for m in MARCOS if m.dia == date(2027, 3, 1)]
    assert marco.fonte == ATO_30 and "pessoa física" in marco.acao and "NB01-30" in marco.acao
