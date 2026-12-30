"""Primeiro acesso e inicialização local. Os dados ficam no perfil do Windows."""
import os
from pathlib import Path
from threading import Timer
import webbrowser


def iniciar():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "nascel.settings")
    if os.environ.get("LOCALAPPDATA"):
        os.environ.setdefault("NASCEL_DATA_DIR", str(Path(os.environ["LOCALAPPDATA"]) / "Nascel" / "AuditorDjango"))
    import django
    django.setup()
    from django.core.management import call_command
    from django.contrib.auth import get_user_model

    call_command("check")
    call_command("migrate", interactive=False, verbosity=0)
    if not get_user_model().objects.filter(is_active=True).exists():
        print("Cadastre o primeiro usuário do portal. A senha não aparece ao digitar.")
        call_command("createsuperuser")
        if not get_user_model().objects.filter(is_active=True).exists():
            raise SystemExit("Nenhum usuário cadastrado. Execute o iniciador novamente.")
    endereco = "127.0.0.1:8050"
    print(f"Portal em http://{endereco}/. Mantenha esta janela aberta. Para encerrar, pressione Ctrl+C.")
    if os.environ.get("NASCEL_ABRIR_NAVEGADOR", "1") == "1":
        Timer(2, webbrowser.open_new_tab, args=[f"http://{endereco}/"]).start()
    call_command("runserver", endereco, use_reloader=False)


if __name__ == "__main__":
    iniciar()
