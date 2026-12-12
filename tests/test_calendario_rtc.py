from datetime import date

from calendario_rtc import MARCOS, selecionar_marcos, situacao
from rtc_validacao import FASES_RTC


def test_virada_de_ano():
    agenda = selecionar_marcos(date(2026, 12, 12), "Próximos")
    assert [m.dia for m in agenda] == [FASES_RTC[0], date(2026, 12, 20), date(2027, 1, 1)]
    assert selecionar_marcos(date(2026, 12, 20), "Próximos")[0].dia == date(2026, 12, 20)
    assert not selecionar_marcos(date(2033, 1, 2), "Próximos")


def test_periodos_e_fontes():
    hoje = date(2026, 12, 12)
    lista = [m for p in ("2026", "2027", "2029–2033") for m in selecionar_marcos(hoje, p)]
    assert lista == list(MARCOS)
    assert [m.dia for m in lista] == sorted({m.dia for m in lista})
    assert set(FASES_RTC).issubset(m.dia for m in lista)
    assert all(m.fonte.startswith("https://") for m in lista)


def test_contagem():
    hoje = date(2026, 12, 14)
    assert [situacao(date(2026, 12, d), hoje) for d in range(13, 17)] == [
        "Passado", "Hoje", "Amanhã", "Em 2 dias",
    ]
