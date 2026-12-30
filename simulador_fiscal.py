"""Motor didático para simulação de DF-e, DANFE e apuração IBS/CBS.

Este módulo não transmite, assina ou autoriza documentos fiscais. Ele mantém as
regras de simulação separadas da interface Streamlit para permitir testes e
auditoria do comportamento.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from copy import deepcopy
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable
from xml.etree import ElementTree as ET

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring as parse_xml_seguro
from fpdf import FPDF


CENTAVOS = Decimal("0.01")
NAMESPACE_NFE = "http://www.portalfiscal.inf.br/nfe"


def decimal(valor: Any) -> Decimal:
    if valor is None:
        return Decimal("0")
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if not texto:
        return Decimal("0")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    else:
        texto = texto.replace(",", ".")
    try:
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return Decimal("0")


def centavos(valor: Any) -> Decimal:
    return decimal(valor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def moeda(valor: Any) -> str:
    numero = centavos(valor)
    texto = f"{numero:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {texto}"


def normalizar_cnpj(valor: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(valor or "").upper())[:14]


def formatar_cnpj(valor: Any) -> str:
    numero = normalizar_cnpj(valor)
    if len(numero) != 14:
        return numero or "—"
    return f"{numero[:2]}.{numero[2:5]}.{numero[5:8]}/{numero[8:12]}-{numero[12:]}"


def empresas_exemplo() -> list[dict[str, str]]:
    return [
        {
            "cnpj": "12345678000190", "razao": "Indústria Alfa Ltda",
            "ie": "110042490114", "uf": "SP", "municipio": "São Paulo",
            "cMun": "3550308", "logradouro": "Av. Industrial, 1000",
            "cep": "01310930", "regime": "Regime Regular",
        },
        {
            "cnpj": "98765432000110", "razao": "Supermercado Beta S/A",
            "ie": "096371440", "uf": "RS", "municipio": "Porto Alegre",
            "cMun": "4314902", "logradouro": "Rua do Comércio, 250",
            "cep": "90010150", "regime": "Regime Regular",
        },
        {
            "cnpj": "11222333000181", "razao": "Compliance Contadores Ltda",
            "ie": "ISENTO", "uf": "PR", "municipio": "Curitiba",
            "cMun": "4106902", "logradouro": "Rua da Contabilidade, 80",
            "cep": "80010000", "regime": "Regime Regular",
        },
    ]


def estado_inicial() -> dict[str, Any]:
    return {
        "empresas": empresas_exemplo(),
        "documentos": [],
        "ajustes": [],
        "auditoria": [],
        "competencia": date.today().replace(day=1).strftime("%m/%Y"),
        "regra_transitoria": False,
        "xml_visualizador": None,
        "importacao_preview": None,
    }


def empresa_por_cnpj(empresas: Iterable[dict[str, Any]], cnpj: str) -> dict[str, Any] | None:
    alvo = normalizar_cnpj(cnpj)
    return next((e for e in empresas if normalizar_cnpj(e.get("cnpj")) == alvo), None)


def cadastrar_empresa(empresas: list[dict[str, Any]], dados: dict[str, Any]) -> dict[str, Any]:
    cnpj = normalizar_cnpj(dados.get("cnpj"))
    existente = empresa_por_cnpj(empresas, cnpj)
    if existente:
        for chave, valor in dados.items():
            if valor and not existente.get(chave):
                existente[chave] = valor
        return existente
    empresa = {
        "cnpj": cnpj,
        "razao": str(dados.get("razao") or "Empresa importada"),
        "ie": str(dados.get("ie") or ""),
        "uf": str(dados.get("uf") or "").upper(),
        "municipio": str(dados.get("municipio") or ""),
        "cMun": str(dados.get("cMun") or ""),
        "logradouro": str(dados.get("logradouro") or ""),
        "cep": str(dados.get("cep") or ""),
        "regime": str(dados.get("regime") or "Regime Regular"),
    }
    empresas.append(empresa)
    return empresa


def calcular_item(item: dict[str, Any]) -> dict[str, Any]:
    quantidade = max(decimal(item.get("quantidade", 1)), Decimal("0"))
    unitario = max(decimal(item.get("valor_unitario", item.get("base", 0))), Decimal("0"))
    base = centavos(quantidade * unitario)
    p_uf = max(decimal(item.get("p_ibs_uf", 0)), Decimal("0"))
    p_mun = max(decimal(item.get("p_ibs_mun", 0)), Decimal("0"))
    p_cbs = max(decimal(item.get("p_cbs", 0)), Decimal("0"))
    v_uf = centavos(base * p_uf / Decimal("100"))
    v_mun = centavos(base * p_mun / Decimal("100"))
    v_ibs = v_uf + v_mun
    v_cbs = centavos(base * p_cbs / Decimal("100"))
    resultado = dict(item)
    resultado.update({
        "quantidade": float(quantidade), "valor_unitario": float(unitario),
        "base": float(base), "p_ibs_uf": float(p_uf), "p_ibs_mun": float(p_mun),
        "p_cbs": float(p_cbs), "v_ibs_uf": float(v_uf), "v_ibs_mun": float(v_mun),
        "v_ibs": float(v_ibs), "v_cbs": float(v_cbs),
        "tributos": float(v_ibs + v_cbs), "total": float(base + v_ibs + v_cbs),
    })
    return resultado


def _dv_chave(base43: str) -> str:
    peso = 2
    soma = 0
    for digito in reversed(base43):
        soma += (ord(digito) - 48) * peso
        peso = 2 if peso == 9 else peso + 1
    resto = soma % 11
    dv = 11 - resto
    return "0" if dv >= 10 else str(dv)


def gerar_chave(emitente: dict[str, Any], numero: int, serie: int, emissao: date, modelo: str = "55") -> str:
    codigos_uf = {
        "RO": "11", "AC": "12", "AM": "13", "RR": "14", "PA": "15", "AP": "16",
        "TO": "17", "MA": "21", "PI": "22", "CE": "23", "RN": "24", "PB": "25",
        "PE": "26", "AL": "27", "SE": "28", "BA": "29", "MG": "31", "ES": "32",
        "RJ": "33", "SP": "35", "PR": "41", "SC": "42", "RS": "43", "MS": "50",
        "MT": "51", "GO": "52", "DF": "53",
    }
    cuf = codigos_uf.get(str(emitente.get("uf", "SP")).upper(), "35")
    cnpj = normalizar_cnpj(emitente.get("cnpj")).zfill(14)
    cnf = f"{numero:08d}"[-8:]
    base = f"{cuf}{emissao:%y%m}{cnpj}{modelo}{serie:03d}{numero:09d}1{cnf}"
    return base + _dv_chave(base)


def criar_documento(
    emitente: dict[str, Any], destinatario: dict[str, Any], item: dict[str, Any],
    *, numero: int = 1, serie: int = 1, emissao: date | None = None,
    tipo_operacao: str = "Venda de Mercadoria (NF-e)", condicao: str = "À vista",
    competencia: str | None = None, origem: str = "Emitido no simulador",
) -> dict[str, Any]:
    emissao = emissao or date.today()
    calculado = calcular_item(item)
    if date(2026,1,1) <= emissao < date(2027,3,1):
        calculado["total"] = calculado["base"]
    modelo = "56" if "NFS-e" in tipo_operacao or "Serviço" in tipo_operacao else "55"
    chave = gerar_chave(emitente, numero, serie, emissao, "55" if modelo == "56" else modelo)
    prazo = 0
    if condicao.startswith("A prazo"):
        achado = re.search(r"(30|60|90)", condicao)
        prazo = int(achado.group(1)) if achado else 30
    parcelas = []
    if prazo:
        quantidade_parcelas = max(1, prazo // 30)
        valor_parcela = centavos(decimal(calculado["total"]) / quantidade_parcelas)
        restante = centavos(calculado["total"])
        for indice in range(quantidade_parcelas):
            valor = restante if indice == quantidade_parcelas - 1 else valor_parcela
            restante -= valor
            parcelas.append({
                "numero": f"{indice + 1:03d}",
                "vencimento": (emissao + timedelta(days=30 * (indice + 1))).isoformat(),
                "valor": float(valor),
            })
    else:
        parcelas.append({"numero": "001", "vencimento": emissao.isoformat(), "valor": calculado["total"]})

    natureza = tipo_operacao.replace(" (NF-e)", "").replace(" (NFS-e)", "")
    doc = {
        "id": hashlib.sha256(f"{chave}:{origem}".encode()).hexdigest()[:12],
        "chave": chave, "numero": str(numero), "serie": str(serie), "modelo": modelo,
        "emissao": emissao.isoformat(), "competencia": competencia or emissao.strftime("%m/%Y"),
        "natureza": natureza, "tipo_operacao": tipo_operacao,
        "tpNFDebito": "1" if "Débito" in tipo_operacao else "",
        "tpNFCredito": "1" if "Crédito" in tipo_operacao else "",
        "finNFe": "1", "emitente": deepcopy(emitente), "destinatario": deepcopy(destinatario),
        "itens": [calculado], "base": calculado["base"],
        "v_ibs_uf": calculado["v_ibs_uf"], "v_ibs_mun": calculado["v_ibs_mun"],
        "v_ibs": calculado["v_ibs"], "v_cbs": calculado["v_cbs"],
        "tributos": calculado["tributos"], "total": calculado["total"],
        "parcelas": parcelas, "pagamento": "01" if prazo == 0 else "15",
        "status_debito": "Em aberto", "status_credito": "A Apropriar",
        "modalidade_extincao": "", "origem": origem, "protocolo": "SIMULACAO-SEM-VALOR-FISCAL",
        "infAdFisco": "Simulação educacional da RTC. Sem valor fiscal.",
        "alertas": [],
    }
    if "Crédito" in tipo_operacao:
        doc["efeito"] = "reduz_debito"
    elif "Débito" in tipo_operacao:
        doc["efeito"] = "aumenta_debito"
    else:
        doc["efeito"] = "normal"
    return doc


def log_evento(estado: dict[str, Any], evento: str, detalhe: str, documento_id: str = "") -> None:
    estado.setdefault("auditoria", []).append({
        "quando": datetime.now().isoformat(timespec="seconds"), "evento": evento,
        "documento": documento_id, "detalhe": detalhe,
    })


def carregar_cenario_exemplo(estado: dict[str, Any]) -> None:
    empresas = estado["empresas"]
    alfa, beta, compliance = empresas[:3]
    docs = [
        criar_documento(alfa, beta, {
            "codigo": "MAT-001", "descricao": "Insumos industriais", "ncm": "39269090",
            "cfop": "5102", "cst": "000", "cClassTrib": "000001", "unidade": "UN",
            "quantidade": 10, "valor_unitario": 250, "p_ibs_uf": .1, "p_ibs_mun": 0, "p_cbs": .9,
        }, numero=1001, condicao="A prazo (30 dias)", competencia=estado["competencia"]),
        criar_documento(compliance, alfa, {
            "codigo": "SERV-001", "descricao": "Serviços contábeis", "ncm": "00000000",
            "cfop": "5933", "cst": "000", "cClassTrib": "000001", "unidade": "SV",
            "quantidade": 1, "valor_unitario": 1800, "p_ibs_uf": .1, "p_ibs_mun": 0, "p_cbs": .9,
        }, numero=2001, tipo_operacao="Prestação de Serviço (NFS-e)", competencia=estado["competencia"]),
        criar_documento(beta, alfa, {
            "codigo": "EMB-010", "descricao": "Embalagens", "ncm": "48191000",
            "cfop": "6102", "cst": "000", "cClassTrib": "000001", "unidade": "CX",
            "quantidade": 5, "valor_unitario": 120, "p_ibs_uf": .1, "p_ibs_mun": 0, "p_cbs": .9,
        }, numero=3001, competencia=estado["competencia"]),
    ]
    estado["documentos"] = docs
    estado["ajustes"] = []
    estado["auditoria"] = []
    for doc in docs:
        log_evento(estado, "Cenário de exemplo", f"Documento {doc['numero']} carregado", doc["id"])


def _sub(parent: ET.Element, nome: str, texto: Any | None = None) -> ET.Element:
    elemento = ET.SubElement(parent, nome)
    if texto is not None:
        elemento.text = str(texto)
    return elemento


def _numero(valor: Any) -> str:
    return f"{centavos(valor):.2f}"


def gerar_xml_rtc(doc: dict[str, Any]) -> bytes:
    """Gera XML didático aderente aos grupos centrais da NT 2025.002-RTC."""
    ET.register_namespace("", NAMESPACE_NFE)
    proc = ET.Element(f"{{{NAMESPACE_NFE}}}nfeProc", {"versao": "4.00"})
    nfe = _sub(proc, f"{{{NAMESPACE_NFE}}}NFe")
    inf = _sub(nfe, f"{{{NAMESPACE_NFE}}}infNFe")
    inf.set("Id", f"NFe{doc['chave']}")
    inf.set("versao", "4.00")
    ide = _sub(inf, f"{{{NAMESPACE_NFE}}}ide")
    _sub(ide, f"{{{NAMESPACE_NFE}}}cUF", doc["chave"][:2])
    _sub(ide, f"{{{NAMESPACE_NFE}}}natOp", doc.get("natureza", "Venda"))
    _sub(ide, f"{{{NAMESPACE_NFE}}}mod", "55")
    _sub(ide, f"{{{NAMESPACE_NFE}}}serie", doc.get("serie", "1"))
    _sub(ide, f"{{{NAMESPACE_NFE}}}nNF", doc.get("numero", "1"))
    _sub(ide, f"{{{NAMESPACE_NFE}}}dhEmi", f"{doc['emissao']}T10:00:00-03:00")
    _sub(ide, f"{{{NAMESPACE_NFE}}}tpNF", "1")
    _sub(ide, f"{{{NAMESPACE_NFE}}}tpAmb", "2")
    _sub(ide, f"{{{NAMESPACE_NFE}}}finNFe", doc.get("finNFe", "1"))
    _sub(ide, f"{{{NAMESPACE_NFE}}}cMunFGIBS", doc["destinatario"].get("cMun", "3550308"))
    if doc.get("tpNFDebito"):
        _sub(ide, f"{{{NAMESPACE_NFE}}}tpNFDebito", doc["tpNFDebito"])
    if doc.get("tpNFCredito"):
        _sub(ide, f"{{{NAMESPACE_NFE}}}tpNFCredito", doc["tpNFCredito"])

    def adicionar_parte(nome: str, parte: dict[str, Any]) -> None:
        grupo = _sub(inf, f"{{{NAMESPACE_NFE}}}{nome}")
        _sub(grupo, f"{{{NAMESPACE_NFE}}}CNPJ", normalizar_cnpj(parte.get("cnpj")))
        _sub(grupo, f"{{{NAMESPACE_NFE}}}xNome", parte.get("razao", ""))
        endereco = _sub(grupo, f"{{{NAMESPACE_NFE}}}{'enderEmit' if nome == 'emit' else 'enderDest'}")
        _sub(endereco, f"{{{NAMESPACE_NFE}}}xLgr", parte.get("logradouro", ""))
        _sub(endereco, f"{{{NAMESPACE_NFE}}}nro", "S/N")
        _sub(endereco, f"{{{NAMESPACE_NFE}}}cMun", parte.get("cMun", ""))
        _sub(endereco, f"{{{NAMESPACE_NFE}}}xMun", parte.get("municipio", ""))
        _sub(endereco, f"{{{NAMESPACE_NFE}}}UF", parte.get("uf", ""))
        _sub(endereco, f"{{{NAMESPACE_NFE}}}CEP", re.sub(r"\D", "", parte.get("cep", "")))
        _sub(grupo, f"{{{NAMESPACE_NFE}}}IE", parte.get("ie", ""))

    adicionar_parte("emit", doc["emitente"])
    adicionar_parte("dest", doc["destinatario"])
    for indice, item in enumerate(doc.get("itens", []), 1):
        det = _sub(inf, f"{{{NAMESPACE_NFE}}}det")
        det.set("nItem", str(indice))
        prod = _sub(det, f"{{{NAMESPACE_NFE}}}prod")
        for tag, valor in (
            ("cProd", item.get("codigo", indice)), ("xProd", item.get("descricao", "Item")),
            ("NCM", item.get("ncm", "00000000")), ("CFOP", item.get("cfop", "5102")),
            ("uCom", item.get("unidade", "UN")), ("qCom", f"{decimal(item.get('quantidade', 1)):.4f}"),
            ("vUnCom", f"{decimal(item.get('valor_unitario', 0)):.4f}"), ("vProd", _numero(item.get("base"))),
        ):
            _sub(prod, f"{{{NAMESPACE_NFE}}}{tag}", valor)
        imposto = _sub(det, f"{{{NAMESPACE_NFE}}}imposto")
        for legado in ("ICMS", "IPI", "PIS", "COFINS"):
            grupo = _sub(imposto, f"{{{NAMESPACE_NFE}}}{legado}")
            _sub(grupo, f"{{{NAMESPACE_NFE}}}v{legado if legado != 'ICMS' else 'ICMS'}", "0.00")
        ibscbs = _sub(imposto, f"{{{NAMESPACE_NFE}}}IBSCBS")
        _sub(ibscbs, f"{{{NAMESPACE_NFE}}}CST", item.get("cst", "000"))
        _sub(ibscbs, f"{{{NAMESPACE_NFE}}}cClassTrib", item.get("cClassTrib", "000001"))
        _sub(ibscbs, f"{{{NAMESPACE_NFE}}}vBC", _numero(item.get("base")))
        guf = _sub(ibscbs, f"{{{NAMESPACE_NFE}}}gIBSUF")
        _sub(guf, f"{{{NAMESPACE_NFE}}}pIBSUF", f"{decimal(item.get('p_ibs_uf')):.4f}")
        _sub(guf, f"{{{NAMESPACE_NFE}}}vIBSUF", _numero(item.get("v_ibs_uf")))
        gmun = _sub(ibscbs, f"{{{NAMESPACE_NFE}}}gIBSMun")
        _sub(gmun, f"{{{NAMESPACE_NFE}}}pIBSMun", f"{decimal(item.get('p_ibs_mun')):.4f}")
        _sub(gmun, f"{{{NAMESPACE_NFE}}}vIBSMun", _numero(item.get("v_ibs_mun")))
        _sub(ibscbs, f"{{{NAMESPACE_NFE}}}vIBS", _numero(item.get("v_ibs")))
        gcbs = _sub(ibscbs, f"{{{NAMESPACE_NFE}}}gCBS")
        _sub(gcbs, f"{{{NAMESPACE_NFE}}}pCBS", f"{decimal(item.get('p_cbs')):.4f}")
        _sub(gcbs, f"{{{NAMESPACE_NFE}}}vCBS", _numero(item.get("v_cbs")))

    total = _sub(inf, f"{{{NAMESPACE_NFE}}}total")
    icms_tot = _sub(total, f"{{{NAMESPACE_NFE}}}ICMSTot")
    for tag, valor in (("vBC", 0), ("vICMS", 0), ("vProd", doc["base"]), ("vIPI", 0), ("vNF", doc["base"])):
        _sub(icms_tot, f"{{{NAMESPACE_NFE}}}{tag}", _numero(valor))
    rtc_tot = _sub(total, f"{{{NAMESPACE_NFE}}}IBSCBSTot")
    _sub(rtc_tot, f"{{{NAMESPACE_NFE}}}vBCIBSCBS", _numero(doc["base"]))
    gibs = _sub(rtc_tot, f"{{{NAMESPACE_NFE}}}gIBS")
    _sub(gibs, f"{{{NAMESPACE_NFE}}}vIBSUF", _numero(doc["v_ibs_uf"]))
    _sub(gibs, f"{{{NAMESPACE_NFE}}}vIBSMun", _numero(doc["v_ibs_mun"]))
    _sub(gibs, f"{{{NAMESPACE_NFE}}}vIBS", _numero(doc["v_ibs"]))
    gcbs_total = _sub(rtc_tot, f"{{{NAMESPACE_NFE}}}gCBS")
    _sub(gcbs_total, f"{{{NAMESPACE_NFE}}}vCBS", _numero(doc["v_cbs"]))
    _sub(rtc_tot, f"{{{NAMESPACE_NFE}}}vCredPres", "0.00")
    _sub(total, f"{{{NAMESPACE_NFE}}}vNFTot", _numero(doc["total"]))

    cobr = _sub(inf, f"{{{NAMESPACE_NFE}}}cobr")
    fat = _sub(cobr, f"{{{NAMESPACE_NFE}}}fat")
    _sub(fat, f"{{{NAMESPACE_NFE}}}nFat", doc["numero"])
    _sub(fat, f"{{{NAMESPACE_NFE}}}vOrig", _numero(doc["total"]))
    _sub(fat, f"{{{NAMESPACE_NFE}}}vLiq", _numero(doc["total"]))
    for parcela in doc.get("parcelas", []):
        dup = _sub(cobr, f"{{{NAMESPACE_NFE}}}dup")
        _sub(dup, f"{{{NAMESPACE_NFE}}}nDup", parcela["numero"])
        _sub(dup, f"{{{NAMESPACE_NFE}}}dVenc", parcela["vencimento"])
        _sub(dup, f"{{{NAMESPACE_NFE}}}vDup", _numero(parcela["valor"]))
    pag = _sub(inf, f"{{{NAMESPACE_NFE}}}pag")
    det_pag = _sub(pag, f"{{{NAMESPACE_NFE}}}detPag")
    _sub(det_pag, f"{{{NAMESPACE_NFE}}}tPag", doc.get("pagamento", "01"))
    _sub(det_pag, f"{{{NAMESPACE_NFE}}}vPag", _numero(doc["total"]))
    inf_adic = _sub(inf, f"{{{NAMESPACE_NFE}}}infAdic")
    _sub(inf_adic, f"{{{NAMESPACE_NFE}}}infAdFisco", doc.get("infAdFisco", ""))
    prot = _sub(proc, f"{{{NAMESPACE_NFE}}}protNFe")
    prot.set("versao", "4.00")
    inf_prot = _sub(prot, f"{{{NAMESPACE_NFE}}}infProt")
    _sub(inf_prot, f"{{{NAMESPACE_NFE}}}tpAmb", "2")
    _sub(inf_prot, f"{{{NAMESPACE_NFE}}}chNFe", doc["chave"])
    _sub(inf_prot, f"{{{NAMESPACE_NFE}}}nProt", doc.get("protocolo", "SEM-PROTOCOLO"))
    _sub(inf_prot, f"{{{NAMESPACE_NFE}}}cStat", "100")
    _sub(inf_prot, f"{{{NAMESPACE_NFE}}}xMotivo", "Autorizado apenas para simulação")
    ET.indent(proc, space="  ")
    return ET.tostring(proc, encoding="utf-8", xml_declaration=True)


def _local(elemento: ET.Element) -> str:
    return elemento.tag.split("}")[-1]


def _desc(elemento: ET.Element | None, nome: str, padrao: str = "") -> str:
    if elemento is None:
        return padrao
    for filho in elemento.iter():
        if _local(filho) == nome and filho.text is not None:
            return filho.text.strip()
    return padrao


def _filho(elemento: ET.Element | None, nome: str) -> ET.Element | None:
    if elemento is None:
        return None
    return next((e for e in elemento.iter() if _local(e) == nome), None)


def _parte_xml(root: ET.Element, nome: str) -> dict[str, str]:
    grupo = _filho(root, nome)
    endereco = _filho(grupo, "enderEmit" if nome == "emit" else "enderDest")
    if grupo is None and nome == "emit":
        grupo = _filho(root, "prestador")
        if grupo is None:
            grupo = _filho(root, "PrestadorServico")
    if grupo is None and nome == "dest":
        grupo = _filho(root, "tomador")
        if grupo is None:
            grupo = _filho(root, "TomadorServico")
    alvo_endereco = endereco if endereco is not None else grupo
    documento = _desc(grupo, "CNPJ") or _desc(grupo, "CPF")
    return {
        "cnpj": normalizar_cnpj(documento), "razao": _desc(grupo, "xNome") or _desc(grupo, "RazaoSocial"),
        "ie": _desc(grupo, "IE"), "uf": _desc(alvo_endereco, "UF"),
        "municipio": _desc(alvo_endereco, "xMun") or _desc(alvo_endereco, "Municipio"),
        "cMun": _desc(alvo_endereco, "cMun"), "logradouro": _desc(alvo_endereco, "xLgr"),
        "cep": _desc(alvo_endereco, "CEP"), "regime": "Regime Regular",
    }


def parse_xml_documento(conteudo: bytes | str, nome_arquivo: str = "documento.xml") -> dict[str, Any]:
    try:
        root = parse_xml_seguro(conteudo, forbid_dtd=True)
    except (ET.ParseError, DefusedXmlException, LookupError) as exc:
        raise ValueError(f"XML inválido ou com declaração DTD em {nome_arquivo}.") from exc
    if "evento" in _local(root).lower():
        raise ValueError(f"{nome_arquivo}: vincule o XML na seção Eventos fiscais.")
    return _parse_documento(root, conteudo, nome_arquivo)


def _parse_documento(root: ET.Element, conteudo: bytes | str, nome_arquivo: str) -> dict[str, Any]:
    inf_encontrado = _filho(root, "infNFe")
    inf = inf_encontrado if inf_encontrado is not None else root
    ide_encontrado = _filho(inf, "ide")
    ide = ide_encontrado if ide_encontrado is not None else inf
    emitente = _parte_xml(root, "emit")
    destinatario = _parte_xml(root, "dest")
    chave = (inf.attrib.get("Id", "") if inf is not root else "").replace("NFe", "") or _desc(root, "chNFe")
    numero = _desc(ide, "nNF") or _desc(root, "Numero") or "0"
    serie = _desc(ide, "serie") or "1"
    emissao_texto = (_desc(ide, "dhEmi") or _desc(ide, "dEmi") or date.today().isoformat())[:10]
    try:
        emissao = date.fromisoformat(emissao_texto)
    except ValueError:
        emissao = date.today()
    teste = date(2026, 1, 1) <= emissao < date(2027, 3, 1)
    itens: list[dict[str, Any]] = []
    for det in [e for e in root.iter() if _local(e) == "det"]:
        prod_encontrado = _filho(det, "prod")
        prod = prod_encontrado if prod_encontrado is not None else det
        imposto_encontrado = _filho(det, "imposto")
        imposto = imposto_encontrado if imposto_encontrado is not None else det
        ibscbs = _filho(imposto, "IBSCBS")
        base = decimal(_desc(ibscbs, "vBC") or _desc(prod, "vProd"))
        quantidade = decimal(_desc(prod, "qCom") or 1)
        unitario = decimal(_desc(prod, "vUnCom")) or (base / quantidade if quantidade else base)
        v_uf = decimal(_desc(ibscbs, "vIBSUF"))
        v_mun = decimal(_desc(ibscbs, "vIBSMun"))
        valor_ibs = _desc(ibscbs, "vIBS")
        v_ibs = decimal(valor_ibs) if valor_ibs else v_uf + v_mun
        valor_item = _desc(det, "vItem")
        v_cbs = decimal(_desc(ibscbs, "vCBS"))
        itens.append({
            "codigo": _desc(prod, "cProd"), "descricao": _desc(prod, "xProd") or "Item importado",
            "ncm": _desc(prod, "NCM"), "cfop": _desc(prod, "CFOP"),
            "unidade": _desc(prod, "uCom") or "UN", "quantidade": float(quantidade),
            "valor_unitario": float(unitario), "base": float(base),
            "cst": _desc(ibscbs, "CST"), "cClassTrib": _desc(ibscbs, "cClassTrib"),
            "p_ibs_uf": float(decimal(_desc(ibscbs, "pIBSUF"))),
            "v_ibs_uf": float(v_uf), "p_ibs_mun": float(decimal(_desc(ibscbs, "pIBSMun"))),
            "v_ibs_mun": float(v_mun), "v_ibs": float(v_ibs),
            "p_cbs": float(decimal(_desc(ibscbs, "pCBS"))), "v_cbs": float(v_cbs),
            "tributos": float(v_ibs + v_cbs),
            "total": float(decimal(valor_item) if valor_item else (base if teste else base + v_ibs + v_cbs)),
            "v_icms": float(decimal(_desc(imposto, "vICMS"))), "v_ipi": float(decimal(_desc(imposto, "vIPI"))),
            "v_pis": float(decimal(_desc(imposto, "vPIS"))), "v_cofins": float(decimal(_desc(imposto, "vCOFINS"))),
            "reducao": _desc(ibscbs, "pRedAliq"), "diferimento": _desc(ibscbs, "pDif"),
        })
    if not itens:
        base = decimal(_desc(root, "ValorServicos") or _desc(root, "vServ"))
        itens.append({
            "codigo": "SERV", "descricao": _desc(root, "Discriminacao") or "Serviço importado",
            "ncm": "00000000", "cfop": "5933", "unidade": "SV", "quantidade": 1,
            "valor_unitario": float(base), "base": float(base), "cst": _desc(root, "CST"),
            "cClassTrib": _desc(root, "cClassTrib"), "p_ibs_uf": 0, "v_ibs_uf": 0,
            "p_ibs_mun": 0, "v_ibs_mun": 0, "v_ibs": float(decimal(_desc(root, "vIBS"))),
            "p_cbs": 0, "v_cbs": float(decimal(_desc(root, "vCBS"))),
        })
    base = sum(decimal(i.get("base")) for i in itens)
    # Converter a ausência para zero antes do fallback apaga vNF e os totais dos itens.
    grupo_total = _filho(inf, "total")
    grupo_rtc = _filho(grupo_total, "IBSCBSTot")

    def total_tributo(tag, soma):
        informado = _desc(grupo_rtc, tag)
        return decimal(informado) if informado else soma

    v_uf = total_tributo("vIBSUF", sum(decimal(i.get("v_ibs_uf")) for i in itens))
    v_mun = total_tributo("vIBSMun", sum(decimal(i.get("v_ibs_mun")) for i in itens))
    v_ibs = total_tributo("vIBS", sum(decimal(i.get("v_ibs")) for i in itens))
    v_cbs = total_tributo("vCBS", sum(decimal(i.get("v_cbs")) for i in itens))
    valor_nota = _desc(grupo_total, "vNFTot") or _desc(grupo_total, "vNF")
    if valor_nota:
        total = decimal(valor_nota)
    else:
        total = sum(decimal(i["total"]) for i in itens) if all("total" in i for i in itens) else (
            base if teste else base + v_ibs + v_cbs)
    parcelas = []
    for dup in [e for e in root.iter() if _local(e) == "dup"]:
        parcelas.append({"numero": _desc(dup, "nDup"), "vencimento": _desc(dup, "dVenc"), "valor": float(decimal(_desc(dup, "vDup")))})
    if not parcelas:
        parcelas = [{"numero": "001", "vencimento": emissao.isoformat(), "valor": float(total)}]
    alertas = []
    if not any(i.get("cst") or i.get("cClassTrib") or i.get("v_ibs") or i.get("v_cbs") for i in itens):
        alertas.append("XML sem grupo IBS/CBS destacado")
    modelo = _desc(ide, "mod") or ("56" if "nfse" in _local(root).lower() else "55")
    bruto = conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo
    if not re.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", chave):
        chave = hashlib.sha256(bruto).hexdigest()[:44]
    return {
        "id": hashlib.sha256(f"{modelo}:{chave}".encode()).hexdigest()[:12], "chave": chave,
        "numero": numero, "serie": serie, "modelo": modelo, "emissao": emissao.isoformat(),
        "ambiente": _desc(ide, "tpAmb"),
        "competencia": emissao.strftime("%m/%Y"), "natureza": _desc(ide, "natOp") or "Documento importado",
        "tipo_operacao": "NFS-e" if modelo == "56" else "NF-e", "tpNFDebito": _desc(ide, "tpNFDebito"),
        "tpNFCredito": _desc(ide, "tpNFCredito"), "finNFe": _desc(ide, "finNFe") or "1",
        "emitente": emitente, "destinatario": destinatario, "itens": itens,
        "base": float(centavos(base)), "v_ibs_uf": float(centavos(v_uf)), "v_ibs_mun": float(centavos(v_mun)),
        "v_ibs": float(centavos(v_ibs)), "v_cbs": float(centavos(v_cbs)),
        "tributos": float(centavos(v_ibs + v_cbs)), "total": float(centavos(total)),
        "parcelas": parcelas, "pagamento": _desc(root, "tPag"),
        "status_debito": "Em aberto", "status_credito": "A Apropriar",
        "modalidade_extincao": "", "origem": f"XML Importado: {nome_arquivo}",
        "protocolo": _desc(root, "nProt"), "infAdFisco": _desc(root, "infAdFisco") or _desc(root, "infCpl"),
        "alertas": alertas,
        "efeito": (
            "devolucao" if _desc(ide, "finNFe") == "4"
            else "reduz_debito" if _desc(ide, "tpNFCredito")
            else "aumenta_debito" if _desc(ide, "tpNFDebito")
            else "normal"
        ),
    }


def documentos_de_uploads(arquivos: Iterable[tuple[str, bytes]]) -> tuple[list[dict[str, Any]], list[str]]:
    documentos: list[dict[str, Any]] = []
    erros: list[str] = []
    for nome, conteudo in arquivos:
        if nome.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
                    internos = [(n, pacote.read(n)) for n in pacote.namelist() if n.lower().endswith(".xml")]
                docs, falhas = documentos_de_uploads(internos)
                documentos.extend(docs)
                erros.extend(falhas)
            except (zipfile.BadZipFile, OSError) as exc:
                erros.append(f"{nome}: ZIP inválido ({exc})")
        elif nome.lower().endswith(".xml"):
            try:
                doc = parse_xml_documento(conteudo, nome)
                if doc["modelo"] == "55":
                    doc["xml_original"] = conteudo
                documentos.append(doc)
            except (ValueError, TypeError) as exc:
                erros.append(str(exc))
    return documentos, erros


def classificar_importacao(documentos: list[dict[str, Any]], cnpj_titular: str) -> dict[str, Any]:
    titular = normalizar_cnpj(cnpj_titular)
    saidas, entradas, fora = [], [], []
    for doc in documentos:
        if normalizar_cnpj(doc["emitente"].get("cnpj")) == titular:
            doc["direcao"] = "Saída / Débito"
            saidas.append(doc)
        elif normalizar_cnpj(doc["destinatario"].get("cnpj")) == titular:
            doc["direcao"] = "Entrada / Crédito"
            entradas.append(doc)
        else:
            doc["direcao"] = "Fora da titularidade"
            fora.append(doc)
    def valor_com_sinal(doc: dict[str, Any]) -> Decimal:
        negativo = doc.get("efeito") in {"devolucao", "reduz_debito"}
        return decimal(doc["tributos"]) * (Decimal("-1") if negativo else Decimal("1"))

    return {
        "saidas": saidas, "entradas": entradas, "fora": fora,
        "debitos": float(sum(valor_com_sinal(d) for d in saidas)),
        "creditos": float(sum(valor_com_sinal(d) for d in entradas)),
        "alertas": sum(bool(d.get("alertas")) for d in documentos),
    }


def apuracao(estado: dict[str, Any], cnpj: str, competencia: str | None = None) -> dict[str, Any]:
    titular = normalizar_cnpj(cnpj)
    competencia = competencia or estado.get("competencia")
    docs = [d for d in estado.get("documentos", []) if d.get("competencia") == competencia]
    saidas = [d for d in docs if normalizar_cnpj(d["emitente"].get("cnpj")) == titular]
    entradas = [d for d in docs if normalizar_cnpj(d["destinatario"].get("cnpj")) == titular]
    def sinal(doc: dict[str, Any]) -> Decimal:
        return Decimal("-1") if doc.get("efeito") in {"devolucao", "reduz_debito"} else Decimal("1")
    deb_ibs = sum(decimal(d["v_ibs"]) * sinal(d) for d in saidas)
    deb_cbs = sum(decimal(d["v_cbs"]) * sinal(d) for d in saidas)
    simuladas = [doc for doc in entradas if not documento_importado(doc)]
    aproveitaveis = [
        doc for doc in simuladas if estado.get("regra_transitoria") or doc.get("status_credito") == "Disponível"
    ]
    pendentes_simuladas = [doc for doc in simuladas if doc.get("status_credito") == "A Apropriar"]
    mes, ano = map(int, competencia.split("/"))
    prefixo = f"{ano:04d}-{mes:02d}"
    importadas_titular = [
        doc for doc in estado.get("documentos", [])
        if documento_importado(doc) and normalizar_cnpj(doc["destinatario"].get("cnpj")) == titular
    ]

    def credito_conciliado(tributo):
        return sum(
            decimal(registro[tributo])
            for doc in importadas_titular for registro in doc.get("extincoes_conciliadas", [])
            if registro["data"][:7] == prefixo
        )

    def pendencia_importada(tributo):
        return sum(
            decimal(doc[f"v_{tributo}"]) - sum(
                decimal(registro[tributo]) for registro in doc.get("extincoes_conciliadas", [])
                if registro["data"][:7] <= prefixo
            )
            for doc in entradas if documento_importado(doc) and sinal(doc) > 0
        )

    cred_ibs = sum(decimal(d["v_ibs"]) * sinal(d) for d in aproveitaveis) + credito_conciliado("ibs")
    cred_cbs = sum(decimal(d["v_cbs"]) * sinal(d) for d in aproveitaveis) + credito_conciliado("cbs")
    pend_ibs = sum(decimal(d["v_ibs"]) * sinal(d) for d in pendentes_simuladas) + pendencia_importada("ibs")
    pend_cbs = sum(decimal(d["v_cbs"]) * sinal(d) for d in pendentes_simuladas) + pendencia_importada("cbs")
    ajustes = [a for a in estado.get("ajustes", []) if normalizar_cnpj(a.get("cnpj_empresa")) == titular and a.get("competencia") == competencia]
    aj_ibs = sum(decimal(a["valor_assinado"]) for a in ajustes if a["tributo"] == "IBS")
    aj_cbs = sum(decimal(a["valor_assinado"]) for a in ajustes if a["tributo"] == "CBS")
    saldo_ibs = deb_ibs - cred_ibs + aj_ibs
    saldo_cbs = deb_cbs - cred_cbs + aj_cbs
    return {
        "saidas": saidas, "entradas": entradas, "ajustes": ajustes,
        "debitos_ibs": float(centavos(deb_ibs)), "debitos_cbs": float(centavos(deb_cbs)),
        "creditos_ibs": float(centavos(cred_ibs)), "creditos_cbs": float(centavos(cred_cbs)),
        "pendentes_ibs": float(centavos(pend_ibs)), "pendentes_cbs": float(centavos(pend_cbs)),
        "ajustes_ibs": float(centavos(aj_ibs)), "ajustes_cbs": float(centavos(aj_cbs)),
        "saldo_ibs": float(centavos(saldo_ibs)), "saldo_cbs": float(centavos(saldo_cbs)),
        "saldo_total": float(centavos(saldo_ibs + saldo_cbs)),
    }


MODALIDADES = {
    "compensacao": "Compensação com créditos do fornecedor",
    "fornecedor": "Quitado pelo Fornecedor",
    "split": "Extinto via Split",
    "rad": "Extinto via RAD",
}


def documento_importado(doc):
    return str(doc.get("origem", "")).startswith("XML Importado:")


EVENTOS_FISCAIS = {
    "211122": "Crédito de CBS em devolução ou recusa",
    "211134": "Aceite de crédito por nota de débito",
    "412150": "Apresentação para desembaraço em área incentivada",
    "412154": "Conclusão do desembaraço em área incentivada",
    "112124": "Tributo de bem não internalizado em área incentivada",
    "112160": "Informação de pagamento antecipado",
    "211114": "Estorno de crédito presumido via nota",
    "211118": "Estorno de crédito presumido via evento",
    "211144": "Estorno de crédito de combustível",
    "211154": "Estorno de crédito conforme atividade do adquirente",
    "211158": "Estorno de crédito conforme atividade do adquirente",
    "211170": "IBS sobre entrada em área incentivada",
    "211180": "Participação na aquisição de consórcio",
    "211190": "Estorno de crédito genérico",
    "110001": "Cancelamento de evento RTC",
    "110111": "Cancelamento da NF-e/NFC-e",
    "110112": "Cancelamento por substituição",
    "112110": "Pagamento integral para crédito presumido",
    "211110": "Solicitação de crédito presumido",
    "211150": "Solicitação de crédito dependente da atividade",
}


def ler_evento_fiscal(conteudo: bytes, nome_arquivo: str) -> dict[str, Any]:
    """Lê o evento processado e confronta os dados da solicitação e do retorno."""
    if len(conteudo) > 10 * 1024 * 1024:
        raise ValueError("O XML de evento excede 10 MB.")
    try:
        raiz = parse_xml_seguro(conteudo, forbid_dtd=True)
    except (ET.ParseError, DefusedXmlException, LookupError) as exc:
        raise ValueError("XML de evento inválido ou com declaração DTD.") from exc
    ns = {"n": NAMESPACE_NFE}
    pedido = raiz.find("./n:evento/n:infEvento", ns)
    retorno = raiz.find("./n:retEvento/n:infEvento", ns)
    if raiz.tag != f"{{{NAMESPACE_NFE}}}procEventoNFe" or pedido is None or retorno is None:
        raise ValueError("Envie o procEventoNFe com o pedido e o retorno da SEFAZ.")

    dados = {campo: pedido.findtext(f"n:{campo}", "", ns) for campo in ("chNFe", "tpAmb", "tpEvento", "nSeqEvento")}
    chave, ambiente, tipo, sequencia = (dados[campo] for campo in ("chNFe", "tpAmb", "tpEvento", "nSeqEvento"))
    if not re.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", chave) or _dv_chave(chave[:-1]) != chave[-1]:
        raise ValueError("A chave do documento no evento é inválida.")
    if ambiente not in {"1", "2"} or chave[20:22] not in {"55", "65"}:
        raise ValueError("O evento exige NF-e/NFC-e e um ambiente válido.")
    if not re.fullmatch(r"[0-9]{6}", tipo) or not re.fullmatch(r"[0-9]{1,2}", sequencia) or not int(sequencia):
        raise ValueError("Código ou sequência de evento inválido.")
    if pedido.get("Id") != f"ID{tipo}{chave}{int(sequencia):02d}":
        raise ValueError("Identificador do evento incompatível com o pedido.")
    if any(retorno.findtext(f"n:{campo}", "", ns) != valor for campo, valor in dados.items()):
        raise ValueError("O retorno diverge da chave, do ambiente, do tipo ou da sequência do pedido.")
    protocolo = retorno.findtext("n:nProt", "", ns)
    status = retorno.findtext("n:cStat", "", ns)
    registrado = status == "135" or (status == "155" and tipo in {"110111", "110112"})
    if not registrado or not re.fullmatch(r"[0-9]{15,17}", protocolo):
        raise ValueError("O retorno não demonstra evento registrado e vinculado à nota.")
    try:
        data_registro = datetime.fromisoformat(retorno.findtext("n:dhRegEvento", "", ns))
    except ValueError as exc:
        raise ValueError("Data de registro do evento inválida.") from exc
    return {
        "chave": chave, "ambiente": ambiente, "tipo": tipo,
        "descricao": EVENTOS_FISCAIS.get(tipo, f"Evento fiscal {tipo}"),
        "sequencia": int(sequencia), "protocolo": protocolo, "status": status,
        "registro": data_registro.isoformat(), "arquivo": nome_arquivo,
        "sha256": hashlib.sha256(conteudo).hexdigest(),
        "protocolo_nota": pedido.findtext("n:detEvento/n:nProt", "", ns) if tipo in {"110111", "110112"} else "",
    }


def vincular_evento_fiscal(estado, evento):
    candidatos = [
        doc for doc in estado["documentos"]
        if documento_importado(doc) and doc["chave"] == evento["chave"]
    ]
    if not candidatos:
        raise ValueError("Importe primeiro a nota com a chave referenciada.")
    doc = next((doc for doc in candidatos if doc.get("ambiente") == evento["ambiente"]), None)
    if doc is None:
        raise ValueError("O ambiente do evento não corresponde ao ambiente da nota importada.")
    if evento["registro"][:10] < doc["emissao"]:
        raise ValueError("A data do evento antecede a emissão da nota.")
    if evento["protocolo_nota"] and doc.get("protocolo") and evento["protocolo_nota"] != doc["protocolo"]:
        raise ValueError("O protocolo de autorização indicado no evento diverge do protocolo da nota.")
    registros = doc.setdefault("eventos_fiscais", [])
    if any(registro["protocolo"] == evento["protocolo"] for registro in registros):
        return False
    registros.append(evento)
    log_evento(estado, "Evento fiscal vinculado", f"{evento['tipo']} · protocolo {evento['protocolo']}", doc["id"])
    return True


def registrar_extincao_conciliada(
    estado, documento_id, *, referencia, data_evento, modalidade, ibs, cbs, comprovante=None,
):
    """Registra conciliação manual e limita cada tributo ao saldo do documento."""
    doc = next((d for d in estado["documentos"] if d["id"] == documento_id), None)
    if doc is None or not documento_importado(doc):
        raise ValueError("Selecione um documento importado.")
    if modalidade not in MODALIDADES or not referencia.strip():
        raise ValueError("Informe a modalidade e a referência do comprovante ou evento.")
    try:
        emissao = date.fromisoformat(doc["emissao"])
    except (TypeError, ValueError) as exc:
        raise ValueError("O documento não tem data de emissão válida.") from exc
    if not isinstance(data_evento, date) or data_evento < emissao:
        raise ValueError("A data da conciliação deve ser igual ou posterior à emissão.")
    try:
        valores = {tributo: centavos(valor) for tributo, valor in (("ibs", ibs), ("cbs", cbs))}
    except InvalidOperation as exc:
        raise ValueError("Informe valores monetários válidos para IBS e CBS.") from exc
    if any(not valor.is_finite() or valor < 0 for valor in valores.values()) or not any(valores.values()):
        raise ValueError("Informe um valor positivo de IBS ou CBS, sem valores negativos.")
    if doc.get("efeito") in {"devolucao", "reduz_debito"}:
        raise ValueError("Concilie a devolução ou o crédito com o documento de origem.")
    registros = doc.get("extincoes_conciliadas", [])
    if any(r["referencia"] == referencia.strip() for r in registros):
        raise ValueError("Esta referência já foi conciliada no documento.")
    acumulados = {
        tributo: sum((decimal(r[tributo]) for r in registros), Decimal("0")) + valor
        for tributo, valor in valores.items()
    }
    if any(valor > decimal(doc[f"v_{tributo}"]) for tributo, valor in acumulados.items()):
        raise ValueError("O valor conciliado ultrapassa o saldo de IBS ou CBS do documento.")
    registro = {
        "referencia": referencia.strip(), "data": data_evento.isoformat(), "modalidade": modalidade,
        **{tributo: str(valor) for tributo, valor in valores.items()},
    }
    if comprovante is not None:
        nome, conteudo = comprovante
        if not nome or not conteudo or len(conteudo) > 10 * 1024 * 1024:
            raise ValueError("Envie um comprovante de até 10 MB.")
        registro["comprovante"] = {"nome": nome, "sha256": hashlib.sha256(conteudo).hexdigest()}
    doc.setdefault("extincoes_conciliadas", []).append(registro)
    integral = all(valor == decimal(doc[f"v_{tributo}"]) for tributo, valor in acumulados.items())
    doc["status_debito"] = "Extinto" if integral else "Parcial"
    doc["status_credito"] = "Disponível" if integral else "Parcial"
    doc["modalidade_extincao"] = MODALIDADES[modalidade]
    log_evento(estado, "Conciliação manual", f"Referência {referencia.strip()}", doc["id"])


CABECALHO_SPLIT = "chave;ambiente;referencia;data;ibs;cbs"


def conciliar_split_csv(estado, nome, conteudo):
    """Confere o lote em cópia isolada antes de aplicar os registros à simulação."""
    if not conteudo or len(conteudo) > 5 * 1024 * 1024:
        raise ValueError("Selecione um CSV de até 5 MB.")
    leitor = csv.DictReader(io.StringIO(conteudo.decode("utf-8-sig")), delimiter=";", strict=True)
    if leitor.fieldnames != CABECALHO_SPLIT.split(";"):
        raise ValueError("Use o cabeçalho do modelo de split.")
    copia = deepcopy(estado)
    documentos = {}
    for doc in copia["documentos"]:
        if documento_importado(doc):
            documentos.setdefault((doc["chave"], doc.get("ambiente")), []).append(doc)
    total = 0
    digest = hashlib.sha256(conteudo).hexdigest()
    for linha in leitor:
        total += 1
        try:
            if None in linha or not all(linha.values()):
                raise ValueError("Colunas incompletas ou excedentes.")
            chave = linha["chave"].strip()
            ambiente = linha["ambiente"].strip()
            candidatos = documentos.get((chave, ambiente), [])
            if not re.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", chave):
                raise ValueError("Use uma chave de acesso de 44 caracteres.")
            if ambiente not in ("1", "2") or len(candidatos) != 1:
                raise ValueError("Confira a chave e o ambiente do XML importado.")
            doc = candidatos[0]
            if any(e["tipo"] in ("110111", "110112") for e in doc.get("eventos_fiscais", [])):
                raise ValueError("Nota com evento de cancelamento.")
            valores = [linha[c].strip() for c in ("ibs", "cbs")]
            if not all(re.fullmatch(r"[0-9]{1,13}([.,][0-9]{1,2})?", v) for v in valores):
                raise ValueError("Use valores positivos ou zero, sem separador de milhar.")
            registrar_extincao_conciliada(
                copia, doc["id"], referencia=linha["referencia"], modalidade="split",
                data_evento=date.fromisoformat(linha["data"]), ibs=valores[0], cbs=valores[1],
            )
            doc["extincoes_conciliadas"][-1]["comprovante"] = {"nome": nome, "sha256": digest}
        except ValueError as erro:
            raise ValueError(f"Linha {leitor.line_num}: {erro}") from erro
    if not total:
        raise ValueError("O arquivo não contém registros.")
    estado.update(copia)
    return total


def extinguir_debito(estado: dict[str, Any], documento_id: str, modalidade: str) -> dict[str, Any]:
    doc = next((d for d in estado.get("documentos", []) if d["id"] == documento_id), None)
    if not doc:
        raise ValueError("Documento não encontrado")
    if documento_importado(doc):
        raise ValueError("Documentos importados exigem conciliação com referência e valores por tributo.")
    if doc.get("status_debito") == "Extinto":
        return doc
    if modalidade == "compensacao":
        resumo = apuracao(estado, doc["emitente"]["cnpj"], doc["competencia"])
        saldo_credor = max(Decimal("0"), -decimal(resumo["saldo_total"]))
        if saldo_credor < decimal(doc["tributos"]):
            raise ValueError(f"Saldo credor do fornecedor insuficiente ({moeda(saldo_credor)}).")
    doc["status_debito"] = "Extinto"
    doc["status_credito"] = "Disponível"
    doc["modalidade_extincao"] = MODALIDADES.get(modalidade, modalidade)
    if modalidade == "rad":
        descontar = 0 if "2026-01-01" <= doc["emissao"] < "2027-03-01" else doc["tributos"]
        doc["rad"] = {
            "valor_bruto": doc["total"], "tributo": descontar,
            "liquido_fornecedor": float(centavos(decimal(doc["total"]) - decimal(descontar))),
        }
    log_evento(estado, doc["modalidade_extincao"], f"Crédito liberado no valor de {moeda(doc['tributos'])}", doc["id"])
    return doc


def adicionar_ajuste(estado: dict[str, Any], *, cnpj: str, competencia: str, tributo: str,
                     tipo: str, valor: Any, justificativa: str, origem: str = "Manual") -> dict[str, Any]:
    tributo = tributo.upper()
    if tributo not in {"IBS", "CBS"}:
        raise ValueError("Tributo deve ser IBS ou CBS")
    if not justificativa.strip():
        raise ValueError("A justificativa é obrigatória")
    valor_decimal = abs(centavos(valor))
    positivo = tipo.lower().startswith("positivo") or tipo.lower() in {"aumenta debito", "estorna credito"}
    ajuste = {
        "id": hashlib.sha256(f"{cnpj}{competencia}{tributo}{tipo}{valor}{datetime.now()}".encode()).hexdigest()[:12],
        "cnpj_empresa": normalizar_cnpj(cnpj), "competencia": competencia, "tributo": tributo,
        "tipo_ajuste": tipo, "valor": float(valor_decimal),
        "valor_assinado": float(valor_decimal if positivo else -valor_decimal),
        "justificativa": justificativa.strip(), "origem": origem,
        "quando": datetime.now().isoformat(timespec="seconds"),
    }
    estado.setdefault("ajustes", []).append(ajuste)
    log_evento(estado, f"Ajuste {origem}", f"{tributo} {tipo}: {moeda(valor_decimal)} — {justificativa}", ajuste["id"])
    return ajuste


def importar_ajustes_csv(estado: dict[str, Any], conteudo: bytes | str) -> tuple[int, list[str]]:
    texto = conteudo.decode("utf-8-sig") if isinstance(conteudo, bytes) else conteudo
    leitor = csv.DictReader(io.StringIO(texto), delimiter=";")
    obrigatorias = {"cnpj_empresa", "competencia", "tributo", "tipo_ajuste", "valor", "justificativa"}
    if not leitor.fieldnames or not obrigatorias.issubset(leitor.fieldnames):
        raise ValueError("CSV deve conter: " + ";".join(sorted(obrigatorias)))
    total, erros = 0, []
    for linha, dados in enumerate(leitor, 2):
        try:
            adicionar_ajuste(
                estado, cnpj=dados["cnpj_empresa"], competencia=dados["competencia"],
                tributo=dados["tributo"], tipo=dados["tipo_ajuste"], valor=dados["valor"],
                justificativa=dados["justificativa"], origem="CSV",
            )
            total += 1
        except ValueError as exc:
            erros.append(f"Linha {linha}: {exc}")
    return total, erros


def modelo_csv() -> bytes:
    return (
        "cnpj_empresa;competencia;tributo;tipo_ajuste;valor;justificativa\n"
        "12345678000190;01/2026;IBS;Positivo - aumenta débito;125,50;Correção de base de cálculo\n"
        "12345678000190;01/2026;CBS;Negativo - adiciona crédito;80,00;Ajuste transição Simples Nacional\n"
    ).encode("utf-8-sig")


def avancar_competencia(estado: dict[str, Any], cnpj: str) -> tuple[str, int]:
    mes, ano = map(int, estado["competencia"].split("/"))
    nova_data = date(ano + (mes == 12), 1 if mes == 12 else mes + 1, 1)
    antiga = estado["competencia"]
    gerados = 0
    if estado.get("regra_transitoria"):
        resumo = apuracao(estado, cnpj, antiga)
        existentes = {a.get("documento_origem") for a in estado.get("ajustes", [])}
        for doc in resumo["entradas"]:
            if (
                documento_importado(doc)
                or doc.get("status_credito") != "A Apropriar"
                or doc["id"] in existentes
                or doc.get("efeito") in {"devolucao", "reduz_debito"}
            ):
                continue
            for tributo, valor in (("IBS", doc["v_ibs"]), ("CBS", doc["v_cbs"])):
                if decimal(valor) <= 0:
                    continue
                ajuste = adicionar_ajuste(
                    estado, cnpj=cnpj, competencia=nova_data.strftime("%m/%Y"), tributo=tributo,
                    tipo="Positivo - estorna crédito", valor=valor,
                    justificativa=f"Estorno de crédito não quitado da nota {doc['numero']}", origem="Conciliação automática",
                )
                ajuste["documento_origem"] = doc["id"]
                gerados += 1
    estado["competencia"] = nova_data.strftime("%m/%Y")
    log_evento(estado, "Avanço de competência", f"{antiga} → {estado['competencia']}; {gerados} ajuste(s) gerado(s)")
    return estado["competencia"], gerados


# Padrões Code-128. A chave de acesso usa o subconjunto C (pares numéricos).
_CODE128 = [
    "212222","222122","222221","121223","121322","131222","122213","122312","132212","221213","221312","231212",
    "112232","122132","122231","113222","123122","123221","223211","221132","221231","213212","223112","312131",
    "311222","321122","321221","312212","322112","322211","212123","212321","232121","111323","131123","131321",
    "112313","132113","132311","211313","231113","231311","112133","112331","132131","113123","113321","133121",
    "313121","211331","231131","213113","213311","213131","311123","311321","331121","312113","312311","332111",
    "314111","221411","431111","111224","111422","121124","121421","141122","141221","112214","112412","122114",
    "122411","142112","142211","241211","221114","413111","241112","134111","111242","121142","121241","114212",
    "124112","124211","411212","421112","421211","212141","214121","412121","111143","111341","131141","114113",
    "114311","411113","411311","113141","114131","311141","411131","211412","211214","211232","2331112",
]


def _desenhar_code128(pdf: FPDF, chave: str, x: float, y: float, largura: float, altura: float) -> None:
    if not re.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", chave):
        return
    if chave.isascii() and chave.isdecimal():
        valores = [int(chave[i:i + 2]) for i in range(0, len(chave), 2)]
    else:
        # As bordas são numéricas e a seção do CNPJ pode conter letras.
        valores = [int(chave[i:i + 2]) for i in range(0, 6, 2)]
        valores += [101, *(ord(caractere) - 32 for caractere in chave[6:20]), 99]
        valores += [int(chave[i:i + 2]) for i in range(20, len(chave), 2)]
    checksum = (105 + sum((i + 1) * valor for i, valor in enumerate(valores))) % 103
    codigos = [105, *valores, checksum, 106]
    total_modulos = sum(sum(int(n) for n in _CODE128[codigo]) for codigo in codigos) + 20
    modulo = largura / total_modulos
    pdf.set_fill_color(0, 0, 0)
    cursor = x + 10 * modulo
    for codigo in codigos:
        barra = True
        for trecho in _CODE128[codigo]:
            medida = int(trecho) * modulo
            if barra:
                pdf.rect(cursor, y, medida, altura, style="F")
            cursor += medida
            barra = not barra
    pdf.set_fill_color(239, 243, 248)


def _pdf_texto(valor: Any) -> str:
    return str(valor or "").encode("latin-1", "replace").decode("latin-1")


def gerar_danfe_pdf(doc: dict[str, Any]) -> bytes:
    """Gera o espelho DANFE RTC em A4 retrato, com quebra entre itens."""
    pdf = FPDF("P", "mm", "A4")
    pdf.set_auto_page_break(True, 12)
    pdf.alias_nb_pages()
    pdf.set_title(f"DANFE RTC - NF-e {doc['numero']}")
    pdf.set_draw_color(94, 104, 119)
    pdf.set_fill_color(239, 243, 248)

    def secao(titulo: str) -> None:
        pdf.set_font("Helvetica", "B", 8)
        pdf.cell(190, 5, _pdf_texto(titulo), border=1, fill=True, new_x="LMARGIN", new_y="NEXT")

    def campos(valores: list, colunas: int = 4) -> None:
        if not valores:
            return
        largura = 190 / colunas
        pdf.set_font("Helvetica", "", 7)
        for inicio in range(0, len(valores), colunas):
            textos = [_pdf_texto(f"{rotulo}\n{valor}") for rotulo, valor in valores[inicio:inicio + colunas]]
            altura = max(pdf.multi_cell(largura, 3.7, texto, dry_run=True, output="HEIGHT") for texto in textos) + 1
            if pdf.will_page_break(altura):
                pagina()
            y = pdf.get_y()
            for coluna, texto in enumerate(textos):
                x = 10 + coluna * largura
                pdf.rect(x, y, largura, altura)
                pdf.set_xy(x, y + .5)
                pdf.multi_cell(largura, 3.7, texto)
            pdf.set_y(y + altura)

    def pagina() -> None:
        pdf.add_page()
        inicio = pdf.get_y()
        emitente = doc["emitente"]
        pdf.rect(10, inicio, 92, 29)
        pdf.set_xy(12, inicio + 2)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(88, 5, "DANFE RTC", new_x="LEFT", new_y="NEXT")
        pdf.set_font("Helvetica", "", 7)
        pdf.multi_cell(88, 3.6, _pdf_texto(
            f"Documento Auxiliar da Nota Fiscal Eletrônica\n"
            f"NF-e {doc['numero']} / Série {doc['serie']} / {doc.get('tipo_operacao', '')}\n"
            f"Emitente: {emitente.get('razao', '')}"
        ), max_line_height=3.6)
        pdf.rect(102, inicio, 98, 29)
        _desenhar_code128(pdf, doc["chave"], 105, inicio + 2, 92, 9)
        pdf.set_xy(104, inicio + 12)
        pdf.set_font("Courier", "", 8)
        chave = doc["chave"]
        pdf.cell(94, 4, " ".join(chave[i:i + 4] for i in range(0, len(chave), 4)), align="C")
        pdf.set_xy(104, inicio + 17)
        pdf.set_font("Helvetica", "", 7)
        pdf.multi_cell(94, 4, _pdf_texto(f"Protocolo: {doc.get('protocolo') or '-'}\nPágina {pdf.page_no()}/{{nb}}"), align="C")
        pdf.set_y(inicio + 31)

    pagina()
    aviso = doc.get("aviso_danfe", "SIMULAÇÃO DIDÁTICA - SEM VALOR FISCAL")
    if aviso:
        secao(aviso)
    else:
        secao("CANHOTO DE RECEBIMENTO")
        campos([
            ("Data de recebimento", "_________________"),
            ("Identificação e assinatura do recebedor", "________________________________________"),
        ], 2)
    campos([
        ("Natureza da operação", doc.get("natureza") or "-"),
        ("Data de emissão", doc.get("emissao") or "-"),
        ("CRT", doc.get("crt") or "-"),
        ("Município de ocorrência IBS (código)", doc.get("municipio_ibs") or "-"),
    ])
    for parte, titulo in (("emitente", "EMITENTE"), ("destinatario", "DESTINATÁRIO / REMETENTE")):
        dados = doc[parte]
        secao(titulo)
        campos([
            ("Nome / razão social", dados.get("razao") or "-"),
            ("CPF/CNPJ", dados.get("documento") or formatar_cnpj(dados.get("cnpj"))),
            ("Endereço", dados.get("logradouro") or "-"),
            ("Município / UF", " / ".join(filter(None, (dados.get("municipio"), dados.get("uf")))) or "-"),
            *[(rotulo, dados[tag]) for tag, rotulo in (("ie", "Inscrição Estadual"), ("cep", "CEP")) if dados.get(tag)],
        ])
    if doc.get("parcelas"):
        secao("FATURA / DUPLICATAS")
        campos([(f"Duplicata {p['numero']} / {p['vencimento']}", moeda(p["valor"])) for p in doc["parcelas"]])

    if doc.get("totais_icms"):
        secao("TOTAL DO ICMS/IPI")
        campos(doc["totais_icms"])
    secao("TOTAL DO IBS/CBS/IS")
    campos(doc.get("totais_rtc", [
        ("IBS UF", moeda(doc.get("v_ibs_uf"))), ("IBS Município", moeda(doc.get("v_ibs_mun"))),
        ("IBS total", moeda(doc.get("v_ibs"))), ("CBS", moeda(doc.get("v_cbs"))),
    ]))
    rotulo_total = f"Total da nota ({doc['tag_total']})" if doc.get("tag_total") else "Total da nota"
    campos([(rotulo_total, doc.get("total_danfe", moeda(doc.get("total"))) or "-")], 1)
    if doc.get("transporte"):
        secao("TRANSPORTADOR / VOLUMES")
        campos(doc["transporte"])

    pdf.ln(2)
    secao("DADOS DOS PRODUTOS / SERVIÇOS")
    pdf.set_font("Helvetica", "", 7)
    pdf.multi_cell(
        190, 4, "Valores unitários e de produtos conforme o XML (vUnCom e vProd).",
        new_x="LMARGIN", new_y="NEXT",
    )
    for numero, item in enumerate(doc.get("itens", []), 1):
        pdf.set_font("Helvetica", "B", 8)
        titulo = _pdf_texto(f"{numero}. {item.get('codigo', '')} - {item.get('descricao', '')}")
        altura_titulo = pdf.multi_cell(190, 4, titulo, dry_run=True, output="HEIGHT")
        tributos = item.get("tributos_danfe", [
            ("BC IBS/CBS", moeda(item.get("base"))), ("IBS UF", moeda(item.get("v_ibs_uf"))),
            ("IBS Município", moeda(item.get("v_ibs_mun"))), ("CBS", moeda(item.get("v_cbs"))),
        ])
        if pdf.will_page_break(altura_titulo + (24 if tributos else 17)):
            pagina()
            secao("DADOS DOS PRODUTOS / SERVIÇOS (CONTINUAÇÃO)")
            pdf.set_font("Helvetica", "B", 8)
        pdf.multi_cell(190, 4, titulo, border=1, fill=True, new_x="LMARGIN", new_y="NEXT")
        campos([
            ("NCM / CFOP", f"{item.get('ncm', '')} / {item.get('cfop', '')}"),
            ("CST / cClassTrib", f"{item.get('cst') or '-'} / {item.get('cClassTrib') or '-'}"),
            ("Quantidade", item.get("quantidade_danfe", item.get("quantidade", "")) or "-"),
            ("Unitário / produto", f"{item.get('unitario_danfe', '-') or '-'} / {item.get('produto_danfe', '-') or '-'}"),
        ])
        campos(tributos)
        pdf.ln(1)
    if doc.get("infAdFisco"):
        if pdf.will_page_break(10):
            pagina()
        secao("INFORMAÇÕES COMPLEMENTARES")
        pdf.set_font("Helvetica", "", 7)
        pdf.multi_cell(190, 4, _pdf_texto(doc["infAdFisco"]), border=1)
    return bytes(pdf.output())
