"""Leitura dos campos impressos no DANFE da NF-e modelo 55."""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

import simulador_fiscal as fiscal


MAX_XML = 10 * 1024 * 1024


def validar_chave(texto: str) -> str:
    chave = re.sub(r"\s+", "", texto).upper()
    if not re.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", chave):
        raise ValueError("Informe os 44 caracteres da chave de acesso da NF-e.")
    if chave[20:22] != "55":
        raise ValueError("O DANFE RTC deste visualizador é para a NF-e modelo 55.")
    if fiscal._dv_chave(chave[:-1]) != chave[-1]:
        raise ValueError("O dígito verificador da chave de acesso é inválido.")
    return chave


def ler_xml(conteudo: bytes) -> ET.Element:
    if len(conteudo) > MAX_XML:
        raise ValueError("O XML excede o limite de 10 MB.")
    try:
        return fromstring(conteudo, forbid_dtd=True)
    except (ET.ParseError, DefusedXmlException, LookupError) as exc:
        raise ValueError("Arquivo XML inválido ou com declaração DTD.") from exc


def _direto(elemento: ET.Element | None, tag: str) -> ET.Element | None:
    if elemento is None:
        return None
    return next((filho for filho in elemento if fiscal._local(filho) == tag), None)


def _texto(elemento: ET.Element | None, tag: str) -> str:
    filho = _direto(elemento, tag)
    return (filho.text or "").strip() if filho is not None else ""


def _campos(grupo: ET.Element | None, definicoes: tuple, unidade: str = "") -> list:
    campos = []
    for tag, rotulo, formato in definicoes:
        valor = _texto(grupo, tag)
        if not valor:
            continue
        if formato == "moeda":
            valor = fiscal.moeda(valor)
        elif formato == "percentual":
            valor = f"{valor.replace('.', ',')}%"
        elif formato == "quantidade":
            valor = f"{valor.replace('.', ',')} {unidade}".strip()
        elif formato == "adrem":
            valor = f"R$ {valor.replace('.', ',')}" + (f"/{unidade}" if unidade else "/un. trib.")
        campos.append((rotulo, valor))
    return campos


def _aliquota(grupo: ET.Element | None, tag: str) -> str:
    reducao = _direto(grupo, "gRed")
    return _texto(reducao, "pAliqEfet") if reducao is not None else _texto(grupo, tag)


def _tributos_item(det: ET.Element) -> list[tuple[str, str]]:
    imposto = _direto(det, "imposto")
    rtc = _direto(imposto, "IBSCBS")
    regular = _direto(rtc, "gIBSCBS")
    if regular is None:
        regular = rtc  # XML do emissor didático
    monofasico = _direto(rtc, "gIBSCBSMono")
    campos = _campos(regular, (("vBC", "BC IBS/CBS", "moeda"),))
    for grupo, sufixo, rotulo in (
        ("gIBSUF", "IBSUF", "IBS UF"),
        ("gIBSMun", "IBSMun", "IBS Município"),
        ("gCBS", "CBS", "CBS"),
    ):
        ramo = _direto(regular, grupo)
        aliquota = _aliquota(ramo, f"p{sufixo}")
        if aliquota:
            campos.append((f"Alíq. {rotulo}", f"{aliquota.replace('.', ',')}%"))
        campos.extend(_campos(ramo, ((f"v{sufixo}", rotulo, "moeda"),)))
    unidade = _texto(_direto(det, "prod"), "uTrib")
    for tributo in ("IBS", "CBS"):
        for modalidade, base_tag, formato, prefixo in (
            ("AdValorem", "vBCMono", "percentual", "pAliqMono"),
            ("AdRem", "qBCMono", "adrem", f"adRem{tributo}"),
        ):
            grupo_mono = _direto(monofasico, f"g{tributo}Mono{modalidade}")
            if grupo_mono is None and modalidade == "AdRem":
                grupo_mono = monofasico  # estrutura anterior à separação por tributo
            for grupo, sufixo, rotulo in (
                ("gMonoPadrao", "", "monofásico"),
                ("gMonoReten", "Reten", "por retenção"),
                ("gMonoRet", "Ret", "retido anteriormente"),
            ):
                ramo = _direto(grupo_mono, grupo)
                if ramo is None and not sufixo and grupo_mono is monofasico:
                    ramo = monofasico
                aliquotas = ((f"{prefixo}{sufixo}", f"Alíq. {tributo} {rotulo}", formato),)
                if modalidade == "AdValorem" and not sufixo:
                    aliquotas = (
                        (("pAliqMonoUF", "Alíq. IBS UF monofásico", formato),
                         ("pAliqMonoMun", "Alíq. IBS Município monofásico", formato),
                         ("vIBSMonoUF", "IBS UF monofásico", "moeda"),
                         ("vIBSMonoMun", "IBS Município monofásico", "moeda"))
                        if tributo == "IBS" else (("pAliqMonoCBS", "Alíq. CBS monofásica", formato),)
                    )
                base_formato = "moeda" if modalidade == "AdValorem" else "quantidade"
                base_rotulo = "BC" if modalidade == "AdValorem" else "Qtd."
                campos.extend(_campos(ramo, (
                    (f"{base_tag}{sufixo}", f"{base_rotulo} {tributo} {rotulo}", base_formato),
                    *aliquotas, (f"v{tributo}Mono{sufixo}", f"{tributo} {rotulo}", "moeda"),
                ), unidade))
            campos.extend(_campos(_direto(grupo_mono, "gpBioDiferenca"), (
                ("qBCBioComb", f"Qtd. biocombustível {tributo}", "quantidade"),
                (f"v{tributo}Diferenca", f"Diferença {tributo} biocombustível", "moeda"),
            ), unidade))
    campos.extend(_campos(_direto(monofasico, "gMonoDif"), (
        ("pDifIBS", "Dif. IBS monofásico", "percentual"),
        ("vIBSMonoDif", "IBS monofásico diferido", "moeda"),
        ("pDifCBS", "Dif. CBS monofásica", "percentual"),
        ("vCBSMonoDif", "CBS monofásica diferida", "moeda"),
    )))
    seletivo = _direto(imposto, "IS")
    campos.extend(_campos(seletivo, (
        ("CSTIS", "CST IS", ""), ("cClassTribIS", "cClassTrib IS", ""),
        ("vBCIS", "BC IS", "moeda"), ("pIS", "Alíq. IS", "percentual"),
        ("qTrib", "Qtd. tributável IS", "quantidade"),
        ("pISEspec", "Alíq. específica IS", "adrem"),
        ("adRemIS", "Alíq. específica IS", "adrem"),
        ("vIS", "IS", "moeda"),
    ), _texto(seletivo, "uTrib")))
    return campos


def _totais_rtc(total: ET.Element | None) -> list[tuple[str, str]]:
    rtc = _direto(total, "IBSCBSTot")
    ibs = _direto(rtc, "gIBS")
    cbs = _direto(rtc, "gCBS")
    campos = _campos(rtc, (("vBCIBSCBS", "BC IBS/CBS", "moeda"),))
    for grupo, tag, rotulo in (
        ("gIBSUF", "vIBSUF", "IBS UF"), ("gIBSMun", "vIBSMun", "IBS Município")
    ):
        ramo = _direto(ibs, grupo)
        campos.extend(_campos(ramo if ramo is not None else ibs, ((tag, rotulo, "moeda"),)))
    campos.extend(_campos(ibs, (("vIBS", "IBS total", "moeda"),)))
    campos.extend(_campos(cbs if cbs is not None else rtc, (("vCBS", "CBS", "moeda"),)))
    campos.extend(_campos(_direto(total, "ISTot"), (("vIS", "Imposto Seletivo", "moeda"),)))
    campos.extend(_campos(_direto(rtc, "gMono"), (
        ("vIBSMono", "IBS monofásico", "moeda"), ("vCBSMono", "CBS monofásica", "moeda"),
        ("vIBSMonoReten", "IBS por retenção", "moeda"), ("vCBSMonoReten", "CBS por retenção", "moeda"),
        ("vIBSMonoRet", "IBS retido anteriormente", "moeda"), ("vCBSMonoRet", "CBS retida anteriormente", "moeda"),
    )))
    return campos


def ler_nfe(conteudo: bytes, nome: str = "NF-e.xml") -> dict:
    raiz = ler_xml(conteudo)
    nfe = _direto(raiz, "NFe") if fiscal._local(raiz) == "nfeProc" else raiz
    inf = _direto(nfe, "infNFe")
    ide = _direto(inf, "ide")
    if nfe is None or fiscal._local(nfe) != "NFe" or _texto(ide, "mod") != "55":
        raise ValueError("Envie o XML completo de uma NF-e modelo 55.")
    identificador = inf.get("Id", "")
    if not identificador.startswith("NFe"):
        raise ValueError("O XML não contém uma chave de acesso em infNFe/Id.")
    chave = validar_chave(identificador[3:])
    protocolo = _direto(_direto(raiz, "protNFe"), "infProt")
    if protocolo is not None and _texto(protocolo, "chNFe") != chave:
        raise ValueError("A chave do protocolo difere da chave da NF-e.")
    itens = [det for det in inf if fiscal._local(det) == "det"]
    if not itens or any(_direto(det, "prod") is None for det in itens):
        raise ValueError("O XML da NF-e não contém os dados completos dos produtos.")

    try:
        doc = fiscal._parse_documento(raiz, conteudo, nome)
    except ArithmeticError as exc:
        raise ValueError("O XML contém valores numéricos inválidos.") from exc
    doc["chave"] = chave
    doc["emissao"] = (_texto(ide, "dhEmi") or _texto(ide, "dEmi"))[:10]
    doc["protocolo"] = _texto(protocolo, "nProt")
    doc["situacao_xml"] = _texto(protocolo, "cStat")
    doc["ambiente_xml"] = _texto(ide, "tpAmb")
    doc["simulacao"] = (
        "simulação" in _texto(protocolo, "xMotivo").lower()
        or str(doc["protocolo"]).startswith(("SIM-", "SEM-"))
    )
    doc["crt"] = _texto(_direto(inf, "emit"), "CRT")
    doc["tipo_operacao"] = {"0": "ENTRADA", "1": "SAÍDA"}.get(_texto(ide, "tpNF"), "")
    doc["municipio_ibs"] = _texto(ide, "cMunFGIBS")
    if _direto(_direto(inf, "cobr"), "dup") is None:
        doc["parcelas"] = []
    for parte in ("emitente", "destinatario"):
        grupo = _direto(inf, "emit" if parte == "emitente" else "dest")
        doc[parte]["documento"] = _texto(grupo, "CNPJ") or _texto(grupo, "CPF")
        endereco = _direto(grupo, "enderEmit" if parte == "emitente" else "enderDest")
        doc[parte]["logradouro"] = ", ".join(
            valor for tag in ("xLgr", "nro", "xCpl", "xBairro") if (valor := _texto(endereco, tag))
        )
    for item, det in zip(doc["itens"], itens, strict=True):
        prod = _direto(det, "prod")
        item["tributos_danfe"] = _tributos_item(det)
        item["quantidade_danfe"] = " ".join(filter(None, (
            _texto(prod, "qCom").replace(".", ","), _texto(prod, "uCom")
        )))
        item["unitario_danfe"] = _texto(prod, "vUnCom").replace(".", ",")
        valor_produto = _texto(prod, "vProd")
        item["produto_danfe"] = fiscal.moeda(valor_produto) if valor_produto else ""

    total = _direto(inf, "total")
    icms = _direto(total, "ICMSTot")
    doc["totais_icms"] = _campos(icms, (
        ("vBC", "BC ICMS", "moeda"), ("vICMS", "ICMS", "moeda"),
        ("vBCST", "BC ICMS ST", "moeda"), ("vST", "ICMS ST", "moeda"),
        ("vIPI", "IPI", "moeda"), ("vProd", "Produtos", "moeda"), ("vFrete", "Frete", "moeda"),
        ("vSeg", "Seguro", "moeda"), ("vDesc", "Desconto", "moeda"), ("vOutro", "Outras despesas", "moeda"),
    ))
    doc["totais_rtc"] = _totais_rtc(total)
    tag_total = "vNFTot" if _texto(total, "vNFTot") else "vNF"
    valor_total = _texto(total if tag_total == "vNFTot" else icms, tag_total)
    doc["total_danfe"] = fiscal.moeda(valor_total) if valor_total else ""
    doc["tag_total"] = tag_total if valor_total else ""
    doc["infAdFisco"] = "\n".join(
        texto for tag in ("infAdFisco", "infCpl") if (texto := _texto(_direto(inf, "infAdic"), tag))
    )
    transporte = _direto(inf, "transp")
    transportador = _direto(transporte, "transporta")
    doc["transporte"] = _campos(transportador, (
        ("xNome", "Transportador", ""), ("CNPJ", "CNPJ", ""), ("CPF", "CPF", ""),
        ("xEnder", "Endereço", ""), ("xMun", "Município", ""), ("UF", "UF", ""),
    ))
    doc["transporte"].extend(_campos(_direto(transporte, "vol"), (
        ("qVol", "Volumes", ""), ("esp", "Espécie", ""), ("pesoB", "Peso bruto", ""),
    )))
    doc["aviso_danfe"] = aviso_danfe(doc)
    return doc


def aviso_danfe(doc: dict) -> str:
    if doc.get("simulacao", True):
        return "SIMULAÇÃO DIDÁTICA - SEM VALOR FISCAL"
    if doc.get("ambiente_xml") == "2":
        return "AMBIENTE DE HOMOLOGAÇÃO - SEM VALOR FISCAL"
    if not doc.get("protocolo"):
        return "XML SEM PROTOCOLO DE AUTORIZAÇÃO INFORMADO"
    if doc.get("situacao_xml") not in {"100", "150"}:
        return "PROTOCOLO DO XML SEM STATUS DE AUTORIZAÇÃO"
    return ""
