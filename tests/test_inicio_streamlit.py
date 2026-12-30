from types import SimpleNamespace
from unittest.mock import patch

import inicio_streamlit as inicio


def test_atualiza_dependencias_antigas_uma_vez():
    modulos = {nome: SimpleNamespace(nome=nome) for nome in inicio._MODULOS}
    chamadas = []

    def atualizar(modulo):
        chamadas.append(modulo.nome)
        if modulo.nome == "motor":
            modulo.testar_dados_abertos_rtc = lambda: False

    with patch.object(inicio, "sys", SimpleNamespace(modules=modulos)), patch.object(inicio, "reload", atualizar):
        inicio.sincronizar_modulos()
        inicio.sincronizar_modulos()
    assert chamadas == list(inicio._MODULOS)
    assert chamadas.index("motor") < chamadas.index("auditoria_xml")


def test_inicio_limpo_nao_recarrega():
    with patch.object(inicio, "sys", SimpleNamespace(modules={})), patch.object(inicio, "reload") as recarregar:
        inicio.sincronizar_modulos()
        recarregar.assert_not_called()
