"""Sincroniza dependências já carregadas quando o Cloud troca apenas o script."""
from importlib import invalidate_caches, reload
import sys
from threading import Lock


_trava = Lock()
# Ordem de dependência, antes dos imports da interface. Só inclui código do portal.
_MODULOS = ("rtc_validacao", "consulta_2027", "motor", "utils", "biblioteca_rtc",
            "calendario_rtc", "auditoria_xml")


def sincronizar_modulos():
    """Execute uma vez por processo ao encontrar uma versão anterior do motor."""
    with _trava:
        motor = sys.modules.get("motor")
        if motor is None or hasattr(motor, "testar_dados_abertos_rtc"):
            return
        invalidate_caches()
        for nome in _MODULOS:
            modulo = sys.modules.get(nome)
            if modulo is not None:
                reload(modulo)
