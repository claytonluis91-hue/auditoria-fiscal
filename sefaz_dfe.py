"""Consulta pontual consChNFe no Ambiente Nacional com certificado do interessado."""

from __future__ import annotations

import base64
import gzip
import io
import logging
import os
import re
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

import requests

import danfe_rtc
from simulador_fiscal import NAMESPACE_NFE


URL_DISTRIBUICAO = "https://www1.nfe.fazenda.gov.br/NFeDistribuicaoDFe/NFeDistribuicaoDFe.asmx"
SOAP = "http://www.w3.org/2003/05/soap-envelope"
SERVICO = f"{NAMESPACE_NFE}/wsdl/NFeDistribuicaoDFe"
VARIAVEIS = ("DANFE_CERT_PEM", "DANFE_KEY_PEM", "DANFE_INTERESSADO", "DANFE_CUF")
logger = logging.getLogger(__name__)


class ConsultaDFeError(ValueError):
    def __init__(self, mensagem: str, status: str = ""):
        super().__init__(mensagem)
        self.status = status


def configurada() -> bool:
    return all(os.environ.get(nome, "").strip() for nome in VARIAVEIS)


def _mensagem(chave: str, interessado: str, uf: str) -> bytes:
    envelope = ET.Element(f"{{{SOAP}}}Envelope")
    body = ET.SubElement(envelope, f"{{{SOAP}}}Body")
    consulta = ET.SubElement(body, f"{{{SERVICO}}}nfeDistDFeInteresse")
    dados = ET.SubElement(consulta, f"{{{SERVICO}}}nfeDadosMsg")
    dist = ET.SubElement(dados, f"{{{NAMESPACE_NFE}}}distDFeInt", versao="1.01")
    for tag, valor in (("tpAmb", "1"), ("cUFAutor", uf), ("CPF" if len(interessado) == 11 else "CNPJ", interessado)):
        ET.SubElement(dist, f"{{{NAMESPACE_NFE}}}{tag}").text = valor
    por_chave = ET.SubElement(dist, f"{{{NAMESPACE_NFE}}}consChNFe")
    ET.SubElement(por_chave, f"{{{NAMESPACE_NFE}}}chNFe").text = chave
    return ET.tostring(envelope, encoding="utf-8", xml_declaration=True)


def _xml_distribuido(resposta: bytes, chave: str) -> bytes:
    raiz = danfe_rtc.ler_xml(resposta)
    ns = {"nfe": NAMESPACE_NFE}
    retorno = raiz.find(".//nfe:retDistDFeInt", ns)
    if retorno is None:
        raise ConsultaDFeError("O serviço não retornou uma resposta de distribuição válida.")
    status = retorno.findtext("nfe:cStat", namespaces=ns)
    if status == "656":
        raise ConsultaDFeError("A SEFAZ limitou as consultas. Aguarde uma hora antes de tentar de novo.", status)
    if status != "138":
        motivo = retorno.findtext("nfe:xMotivo", default="XML indisponível", namespaces=ns)
        raise ConsultaDFeError(f"SEFAZ {status or ''}: {motivo}. Você também pode enviar o XML.", status or "")
    for pacote in retorno.findall("nfe:loteDistDFeInt/nfe:docZip", ns):
        if not pacote.get("schema", "").startswith("procNFe_"):
            continue
        try:
            comprimido = base64.b64decode("".join((pacote.text or "").split()), validate=True)
            with gzip.GzipFile(fileobj=io.BytesIO(comprimido)) as arquivo:
                xml = arquivo.read(danfe_rtc.MAX_XML + 1)
            doc = danfe_rtc.ler_nfe(xml)
        except (ValueError, OSError, EOFError, zlib.error) as exc:
            logger.warning("XML distribuído rejeitado (%s)", type(exc).__name__)
            raise ConsultaDFeError("A SEFAZ devolveu um XML de NF-e inválido.") from exc
        if doc["chave"] == chave:
            return xml
    raise ConsultaDFeError(
        "O serviço não retornou a NF-e completa para esta chave. O resumo não contém os itens e tributos. "
        "Use o XML completo ou verifique o vínculo e a disponibilidade do documento no Ambiente Nacional."
    )


def consultar_xml(chave: str) -> bytes:
    chave = danfe_rtc.validar_chave(chave)
    if not configurada():
        raise ConsultaDFeError("Configure o certificado e o interessado para consultar a SEFAZ.")
    cert, key, interessado, uf = (os.environ[nome].strip() for nome in VARIAVEIS)
    interessado = re.sub(r"[./\s-]", "", interessado).upper()
    if not re.fullmatch(r"(?:[0-9]{11}|[A-Z0-9]{12}[0-9]{2})", interessado):
        raise ConsultaDFeError("O CPF ou CNPJ configurado para a consulta é inválido.")
    if uf not in {
        "11", "12", "13", "14", "15", "16", "17", "21", "22", "23", "24", "25", "26", "27",
        "28", "29", "31", "32", "33", "35", "41", "42", "43", "50", "51", "52", "53",
    }:
        raise ConsultaDFeError("Configure DANFE_CUF com o código IBGE da UF do interessado.")
    if not (Path(cert).is_file() and Path(key).is_file()):
        raise ConsultaDFeError("Os arquivos PEM do certificado configurado não estão disponíveis.")
    resposta = bytearray()
    try:
        with requests.post(
            URL_DISTRIBUICAO, data=_mensagem(chave, interessado, uf), cert=(cert, key),
            headers={"Content-Type": f'application/soap+xml; charset=utf-8; action="{SERVICO}/nfeDistDFeInteresse"'},
            timeout=(5, 20), stream=True, allow_redirects=False,
        ) as retorno:
            if retorno.status_code != 200:
                raise ConsultaDFeError(f"O serviço de distribuição respondeu com HTTP {retorno.status_code}.")
            for trecho in retorno.iter_content(chunk_size=64 * 1024):
                resposta.extend(trecho)
                if len(resposta) > danfe_rtc.MAX_XML:
                    raise ConsultaDFeError("A resposta da SEFAZ excede o limite de tamanho.")
    except (requests.RequestException, OSError) as exc:
        logger.warning("Falha de transporte na consulta DF-e (%s)", type(exc).__name__)
        raise ConsultaDFeError("Falha na conexão com a SEFAZ. Verifique o certificado e tente novamente.") from exc
    return _xml_distribuido(bytes(resposta), chave)
