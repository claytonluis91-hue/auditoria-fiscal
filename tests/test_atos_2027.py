"""Casos sintéticos dos Atos Conjuntos RFB/CGIBS 28 e 29 de 2026."""
from datetime import date
from decimal import Decimal

from calendario_rtc import MARCOS
from rtc_validacao import matematica_xml


def compra(**ajustes):
    campos = {"dhEmi": "2027-03-01", "XML_vBC_RTC": 100, "XML_gIBSCBS": True,
              "XML_compraGov": True, "XML_pRedutor": "39.7", "XML_vIBS": ".06"}
    for t, taxa, efetiva, valor in (("IBSUF", ".05", ".030", ".03"),
                                    ("IBSMun", ".05", ".030", ".03"),
                                    ("CBS", "10.4", "6.271", "6.27")):
        campos.update({f"XML_p{t}": taxa, f"XML_gRed{t}": True, f"XML_pRedAliq{t}": 0,
                       f"XML_pEfet{t}": efetiva, f"XML_v{t}": valor, f"Conferência_v{t}": valor})
    return matematica_xml({**campos, **ajustes})


def test_tres_componentes_e_precisao_tecnica():
    for taxa in ("6.271", "6.2712"):
        _, erros, detalhes = compra(XML_pEfetCBS=taxa)
        assert not erros
        assert detalhes["Alíquota efetiva local CBS (%)"] == Decimal("6.2712")
        assert detalhes["Alíquota Ato 29 CBS (%)"] == Decimal("6.271")
        for imposto in ("IBSUF", "IBSMun", "CBS"):
            assert imposto in detalhes["Revisão de arredondamento"]


def test_arredondamento_intermediario_com_empate():
    # 0,05 x 0,35 = 0,0175 → 0,018. Depois, 0,018 x 0,603 = 0,010854.
    _, erros, detalhes = compra(XML_pRedAliqIBSUF=65, XML_pEfetIBSUF=".011",
                                XML_vIBSUF=".01", Conferência_vIBSUF=".01", XML_vIBS=".04")
    assert not erros
    assert detalhes["Alíquota Ato 29 IBSUF (%)"] == Decimal(".011")


def test_preserva_divergencias_e_limites_de_vigencia():
    assert any("alíquota efetiva" in e for e in compra(XML_pEfetCBS="6.272")[1])
    assert any("vCBS" in e for e in compra(XML_vCBS="6.31")[1])
    for dia in (None, "2026-12-31", "2028-01-01"):
        _, erros, detalhes = compra(dhEmi=dia)
        assert erros and "Revisão de arredondamento" not in detalhes


def test_prazo_do_programa_de_conformidade():
    marco, = [m for m in MARCOS if m.dia == date(2027, 2, 28)]
    assert "comunicadas pelo Fisco" in marco.acao and "decisão judicial" in marco.acao
    assert "ato-conjunto-rfb-cgibs-28" in marco.fonte
