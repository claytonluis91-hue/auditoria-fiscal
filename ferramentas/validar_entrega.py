"""Testa uma cópia isolada do índice Git antes da publicação do Auditor Nascel."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git") or "C:/Program Files/Git/cmd/git.exe"
PROIBIDOS = {".local", ".env", ".venv", ".rotinas", "media", "uploads", "__pycache__", "repo_temp"}
DADOS = {".pdf", ".xml", ".xlsx", ".xls", ".xlsm", ".txt", ".zip", ".db", ".sqlite", ".sqlite3",
         ".log", ".key", ".crt", ".pem", ".pfx", ".p12", ".parquet", ".bak"}


def git(*args):
    return subprocess.check_output([GIT, *args], cwd=ROOT)


def verificar_arquivos():
    for raw in git("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z").split(b"\0"):
        if not raw:
            continue
        name = raw.decode("utf-8")
        p = Path(name.lower())
        if (PROIBIDOS.intersection(p.parts) or p.name.startswith((".env", "secrets.", "credentials."))
                or (p.suffix in DADOS and p.name != "requirements.txt")
                or (p.suffix == ".csv" and p.as_posix() not in {"tipi.csv", "ipi_2027.csv", "vinculos_rtc_20261212.csv"})):
            raise SystemExit(f"Arquivo fora da política de publicação: {name}")
        conteudo = git("show", ":"+name)
        if re.search(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY|github_pat_[\w]{30,}|gh[pousr]_[A-Za-z0-9]{30,}|<nfeProc\b.{0,300}<NFe\b.{0,300}Id=\"NFe\d{44}", conteudo, re.S):
            raise SystemExit(f"Possível dado sensível em {name}. Revise o arquivo.")


def bases(raiz):
    def ler(nome):
        return json.loads((raiz / nome).read_text(encoding="utf-8"))
    agentes = [tomllib.loads(f.read_text(encoding="utf-8")) for f in (raiz/".codex/agents").glob("*.toml")]
    esperados = {"nexus","especialista_tributario","auditor_fiscal","desenvolvedor","qualidade","interface","seguranca_deploy"}
    ativos = {a["name"] for a in agentes if a["description"] and a["developer_instructions"]}
    if not esperados <= ativos:
        raise SystemExit("Perfis incompletos")
    classes = ler("classificacao_tributaria.json")
    ref = ler("referencia_nfe.json")["classificacoes"]
    if len(classes) != len(ref) or len({r["Código da Classificação Tributária"] for r in classes}) != len(ref):
        raise SystemExit("Quantidade de classificações inconsistente")
    for r in classes:
        k = r["Código da Classificação Tributária"]
        if any(r[c] != v for c,v in ref[k].items()):
            raise SystemExit(f"Divergência de referência em {k}")
    print(f"{len(agentes)} perfis e {len(classes)} classificações conferidos", flush=True)


def testar(raiz):
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("NASCEL_", "DJANGO_", "RTC_", "CCLASS_", "PYTHONPATH"))}
    env["PYTHONUTF8"] = "1"
    def executar(cwd, *args):
        subprocess.run(["uv","run","--no-project","--python",sys.executable,"--with-requirements","requirements.txt",
                        "--with","pytest","python","-B",*args], cwd=cwd, env=env, check=True)
    bases(raiz)
    executar(raiz, "-m", "pytest", "-q", "tests", "--tb=short")
    django = raiz/"portal_django"
    executar(django, "manage.py", "check")
    executar(django, "manage.py", "makemigrations", "--check", "--dry-run")
    executar(django, "manage.py", "test", "painel", "--verbosity", "1")


def main():
    pai = git("rev-parse","HEAD").strip()
    arvore = git("write-tree").strip()
    verificar_arquivos()
    with tempfile.TemporaryDirectory(prefix="nascel-test-") as pasta:
        saida = Path(pasta)
        # O índice é exportado sem incluir arquivos locais não rastreados.
        git("checkout-index", "--all", "--prefix="+saida.as_posix()+"/")
        testar(saida)
    if git("write-tree").strip()!=arvore or git("rev-parse","HEAD").strip()!=pai:
        raise SystemExit("O pai ou o índice mudou durante os testes. Repita a revisão.")
    print("Aprovado", pai.decode(), arvore.decode())


if __name__ == "__main__":
    main()
