import io
from decimal import Decimal

import pandas as pd
import pytest

import consulta_2027 as consulta


@pytest.fixture(scope="module")
def base():
    return consulta.montar_indice()


def test_cbs_e_sobreposicao():
    import motor

    linha = consulta.padrao_2027(3550308)
    regra, = motor.carregar_aliquotas_nominais_rtc([linha])
    assert regra.cbs == Decimal("10.4")
    assert regra.ibs_estadual == regra.ibs_municipal == Decimal("0.05")
    with pytest.raises(ValueError, match="sobrepostos"):
        motor.carregar_aliquotas_nominais_rtc([linha, linha])


def test_zeramento_conservador(base):
    assert len(base) == 11327
    assert not base.duplicated(["NCM", "Ex"]).any()
    assert len(consulta.filtrar(base, "", consulta.MANTIDA)) == 64
    assert len(consulta.filtrar(base, "", consulta.NOVO)) == 224
    possiveis = consulta.filtrar(base, "", consulta.ZERO)
    assert len(possiveis) == 3156
    assert not possiveis["IPI na TIPI"].isin(["NT", "0%"]).any()
    assert not possiveis["NCM"].isin(base.loc[base["Ex"] != "Geral", "NCM"]).any()
    assert consulta.filtrar(base, "00000000").empty
    assert consulta.filtrar(base, "03054100").iloc[0]["Situação"] == consulta.ZERO


def test_ex_e_exportacao(base):
    registros = consulta.filtrar(base, "3304.99.90").set_index("Ex")
    assert registros.loc["Geral", "Situação"] == consulta.CONFERIR
    assert registros.loc["Ex 02", "Situação"] == consulta.JA_ZERO
    assert registros.loc["Ex 03", "Situação"] == consulta.NOVO
    assert registros.loc["Ex 03", "IPI 2027 (preliminar)"] == "7,8%"
    assert consulta.filtrar(base, "sALmOes").shape[0] > 0
    saida = consulta.exportar(consulta.filtrar(base, "21069010"))
    linhas = pd.read_excel(io.BytesIO(saida), dtype=str)
    assert linhas.loc[linhas["Ex"] == "Ex 01", "Situação"].item() == consulta.MANTIDA
    assert consulta.resumo_lote(base)["33049990"] == consulta.CONFERIR
