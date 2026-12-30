"""Adaptador entre a aplicação Django e as regras fiscais comuns às duas interfaces."""
from decimal import Decimal
from functools import lru_cache
from io import BytesIO
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pandas as pd
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Lote, Item

MB = 1024 * 1024
TIPOS = ("Artigo", "NCM", "CFOP", "CST", "cClassTrib")


class LoteInvalido(ValueError):
    """Mensagem sem dados pessoais que pode ser apresentada ao usuário."""


def documentos(arquivos):
    if not 1 <= len(arquivos) <= 20 or sum(a.size for a in arquivos) > 25 * MB:
        raise LoteInvalido("Selecione de 1 a 20 arquivos, com até 25 MB no total.")
    quantidade = tamanho = 0

    def adicionar(nome, conteudo):
        nonlocal quantidade, tamanho
        quantidade += 1
        tamanho += len(conteudo)
        if quantidade > 250 or tamanho > 50 * MB or len(conteudo) > 5 * MB:
            raise LoteInvalido("Limites por lote: 250 XMLs, 5 MB por XML e 50 MB descompactados.")
        arquivo = BytesIO(conteudo)
        arquivo.name = Path(nome.replace("\\", "/")).name[:255]
        return arquivo

    for arquivo in arquivos:
        if arquivo.name.lower().endswith(".xml"):
            yield adicionar(arquivo.name, arquivo.read(5 * MB + 1))
        elif arquivo.name.lower().endswith(".zip"):
            with ZipFile(arquivo) as pacote:
                candidatos = [m for m in pacote.infolist() if m.filename.lower().endswith(".xml") and not m.is_dir()]
                if not candidatos:
                    raise LoteInvalido("Um dos arquivos ZIP está sem XMLs.")
                for membro in candidatos:
                    if membro.flag_bits & 1 or membro.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                        raise LoteInvalido("Use ZIP sem senha com compactação padrão.")
                    with pacote.open(membro) as entrada:
                        yield adicionar(membro.filename, entrada.read(5 * MB + 1))
        else:
            raise LoteInvalido("Somente XML e ZIP são aceitos.")


@lru_cache(maxsize=1)
def bases():
    import motor

    registros = json.loads((settings.MOTOR_DIR / "classificacao_tributaria.json").read_text("utf-8-sig"))
    regras = pd.DataFrame(registros, dtype=str)
    regras["Busca"] = regras["Descrição do Código da Classificação Tributária"].str.lower()
    tipi = motor.carregar_tipi(settings.MOTOR_DIR / "tipi.csv")
    if regras.empty or tipi.empty:
        raise OSError("Base fiscal indisponível")
    return regras, tipi


def _texto(valor, limite=255):
    return "" if pd.isna(valor) else str(valor)[:limite]


def _moeda(valor):
    if pd.isna(valor):
        return None
    numero = Decimal(str(valor))
    if not numero.is_finite() or abs(numero) >= 10**16:
        raise LoteInvalido("Há valores monetários fora do limite aceito.")
    return numero


def processar(usuario, arquivos, fluxo, sped=None):
    import auditoria_xml as auditor
    import consulta_2027
    import correcoes_xml
    import motor
    import transicao_rtc

    if fluxo not in ("ENTRADA", "SAIDA"):
        raise LoteInvalido("Selecione entrada ou saída.")
    partes, eventos, n_itens = [], [], 0
    for arquivo in documentos(arquivos):
        parte, encontrados, erros = auditor.ler_documentos([arquivo], fluxo)
        if erros:
            raise LoteInvalido("Confira os documentos. Há XML inválido ou fora do padrão NF-e/NFC-e. Nada foi salvo.")
        eventos.extend(encontrados)
        if not parte.empty:
            n_itens += len(parte)
            if n_itens > 2500:
                raise LoteInvalido("O limite é de 2.500 itens por lote. Divida os documentos.")
            partes.append(parte)
    if not partes:
        raise LoteInvalido("Inclua os documentos fiscais junto com os eventos.")
    todos = pd.concat(partes, ignore_index=True)
    eventos = transicao_rtc.validar_eventos(eventos, todos)
    ativos, excluidos = auditor.separar_documentos(todos, eventos)
    if ativos.empty:
        raise LoteInvalido("Todos os itens estão cancelados ou em conflito. Verifique o lote.")
    regras, tipi = bases()
    # Fora dos municípios informados não se presume uma alíquota local de 2027.
    municipios = {
        int(m) for m in ativos["Município IBS informado"].dropna().astype(str)
        if re.fullmatch(r"[0-9]{7}", m) and m[:2] in motor.UF_POR_IBGE
    }
    taxas = motor.carregar_aliquotas_nominais_rtc([consulta_2027.padrao_2027(m) for m in municipios])
    lote = motor.classificar_itens_lote(
        ativos, motor.carregar_base_legal(), regras, tipi, .001, .009, "3", 0, "",
        url_api=None, aliquotas_nominais=taxas,
    )
    revisao = auditor.relatorio_itens(lote, regras, tipi, None, None, ())
    abas = correcoes_xml.relatorios_com_resumo(revisao)
    if sped is not None:
        if not sped.name.lower().endswith(".txt") or sped.size>10*MB:
            raise LoteInvalido("O SPED deve ser um TXT de até 10 MB.")
        _, vendas, compras = motor.processar_sped_geral(BytesIO(sped.read()))
        linhas_sped = pd.DataFrame(vendas if fluxo=="SAIDA" else compras)
        if linhas_sped.empty or not {"Chave NFe","Valor","NCM","CFOP","Item do DF-e"}.issubset(linhas_sped):
            raise LoteInvalido("Não há itens SPED comparáveis no fluxo escolhido.")
        if len(linhas_sped)>20000 or linhas_sped.duplicated(["Chave NFe","Item do DF-e"]).any():
            raise LoteInvalido("Confira itens duplicados no SPED e limite de 20 mil itens.")
        abas["SPED por nota"] = auditor.cruzar(ativos,linhas_sped)
        abas["SPED por item"] = auditor.cruzar_itens(ativos,linhas_sped)
    if eventos:
        abas["Eventos"] = pd.DataFrame(eventos)
    if not excluidos.empty:
        abas["Excluídos"] = excluidos
    resumo = [
        {"controle": r["Controle"], "registros": int(r["Registros"]),
         "notas": int(r["Notas"]), "orientacao": r["Orientação"]}
        for r in abas["Resumo"].to_dict("records")
    ]
    itens = [
        Item(nota=_texto(r.get("Número NF-e"), 20), item=_texto(r["Item"], 10),
             produto=_texto(r["Produto"]), ncm=_texto(r["NCM"], 16), cfop=_texto(r["CFOP"], 8),
             cst=_texto(r["XML_CST_RTC"], 6), classe=_texto(r["XML_cClass"], 12),
             ibs=_moeda(r.get("XML_vIBS")), cbs=_moeda(r.get("XML_vCBS")),
             resultado=r["Resultado"], achados=_texto(r["Achados"], 8000))
        for r in revisao.to_dict("records")
    ]
    planilha = auditor.planilha(abas, correcoes=True)
    nome = arquivos[0].name if len(arquivos) == 1 else f"{len(arquivos)} arquivos · {timezone.localdate():%d/%m/%Y}"
    with transaction.atomic():
        registro = Lote.objects.create(
            usuario=usuario, nome=nome, fluxo=fluxo, notas=revisao["Chave NF-e"].nunique(),
            itens=len(itens), divergencias=int(revisao["Resultado"].eq("Divergência").sum()),
            alertas=int(revisao["Resultado"].eq("Atenção").sum()), resumo=resumo, planilha=planilha,
        )
        for item in itens:
            item.lote = registro
        Item.objects.bulk_create(itens, batch_size=75)
    return registro


def agenda():
    import calendario_rtc
    hoje = timezone.localdate()
    return [dict(m._asdict(), situacao=calendario_rtc.situacao(m.dia, hoje)) for m in calendario_rtc.MARCOS]


def pesquisar(q, tipo):
    import auditoria_xml
    import biblioteca_rtc as bib
    import consulta_2027

    indice = bib.indice()
    numeros = bib.buscar(q, tipo) if q else list(bib.FICHAS)
    regras, tipi = bases()
    contexto = {"indicadores": {"artigos": len(indice), "classes": len(regras)}, "codigos": []}
    chave = re.sub(r"[^0-9]", "", q)
    if q and tipo == "CFOP":
        op = auditoria_xml.referencia()["cfop"].get(chave)
        if op:
            contexto["operacao"] = {"cfop": chave, "titulo": op["titulo"]}
    if q and tipo == "NCM" and chave in tipi.index and len(chave) == 8:
        desc = tipi.loc[[chave], "Descricao_TIPI"].iloc[0]
        ipi = consulta_2027.resumo_lote(consulta_2027.indice()).get(chave, "Consultar TIPI")
        contexto["produto"] = {"ncm": chave, "descricao": desc, "ipi": ipi}
    if q and tipo in ("CST", "cClassTrib") and len(chave) == (3 if tipo == "CST" else 6):
        for r in regras.to_dict("records"):
            codigo = r["Código da Classificação Tributária"]
            if codigo.startswith(chave):
                contexto["codigos"].append({
                    "classe": codigo, "cst": r["Código da Situação Tributária"],
                    "descricao": r["Descrição do Código da Classificação Tributária"],
                    "ibs": r["Percentual Redução IBS"], "cbs": r["Percentual Redução CBS"],
                })
    contexto["resultados"] = []
    for numero in numeros:
        ref = indice[numero]
        ficha = bib.FICHAS.get(numero)
        contexto["resultados"].append({
            "numero": numero, "titulo": ficha[0] if ficha else ref["tema"],
            "texto": ref["inicio"], "url": bib.fonte(numero),
            "comentario": " ".join(ficha[3:5]) if ficha else "",
        })
    return contexto
