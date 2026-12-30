import logging
import hashlib
import unicodedata
import pandas as pd
import json
import xml.etree.ElementTree as ET
import requests
import os
import re
import io
import zipfile
import streamlit as st
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
from defusedxml.ElementTree import parse as parse_xml_seguro
from defusedxml.common import DefusedXmlException

import rtc_validacao

logger = logging.getLogger(__name__)


URL_API_RTC_OFICIAL = (
    "https://consumo.tributos.gov.br/servico/calcular-tributos-consumo/"
    "api/calculadora/regime-geral"
)
URL_API_RTC_LOCAL = "http://localhost:8080/api/calculadora/regime-geral"
HOSTS_API_RTC_PERMITIDOS = {"consumo.tributos.gov.br"}

UF_POR_IBGE = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA",
    "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS",
    "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


INICIO_ALIQUOTAS_NOMINAIS_RTC = date(2027, 1, 1)


@dataclass(frozen=True)
class AliquotasNominaisRTC:
    municipio: int
    inicio: date
    fim: date
    cbs: Decimal
    ibs_estadual: Decimal
    ibs_municipal: Decimal
    referencia: str

    def para_api(self):
        return {"cbs": float(self.cbs), "ibsEstadual": float(self.ibs_estadual), "ibsMunicipal": float(self.ibs_municipal)}


def carregar_aliquotas_nominais_rtc(linhas):
    """Valida as alíquotas informadas e impede sobreposição para um município."""
    regras = []
    for numero_linha, linha in enumerate(linhas, 1):
        texto_municipio = str(linha.get("municipio", "")).strip()
        inicio = rtc_validacao.data_emissao(linha.get("inicio"))
        fim = rtc_validacao.data_emissao(linha.get("fim"))
        referencia = str(linha.get("referencia") or "").strip()
        valores = tuple(rtc_validacao.numero(linha.get(campo)) for campo in ("cbs", "ibs_estadual", "ibs_municipal"))
        identificador = f"Linha {numero_linha}"
        if not re.fullmatch(r"[0-9]{7}", texto_municipio) or texto_municipio[:2] not in UF_POR_IBGE:
            raise ValueError(f"{identificador} exige um código IBGE de município com sete dígitos.")
        if inicio is None or fim is None or not INICIO_ALIQUOTAS_NOMINAIS_RTC <= inicio <= fim:
            raise ValueError(f"{identificador} exige uma vigência válida a partir de 01/01/2027.")
        if any(valor is None or not Decimal("0") <= valor <= Decimal("100") for valor in valores):
            raise ValueError(f"{identificador} exige três percentuais entre 0 e 100.")
        if not referencia:
            raise ValueError(f"{identificador} exige a referência das alíquotas nominais.")
        regras.append(AliquotasNominaisRTC(int(texto_municipio), inicio, fim, *valores, referencia))

    regras.sort(key=lambda regra: (regra.municipio, regra.inicio))
    for anterior, atual in zip(regras, regras[1:]):
        if anterior.municipio == atual.municipio and atual.inicio <= anterior.fim:
            raise ValueError(f"O município {atual.municipio} tem períodos de vigência sobrepostos.")
    return tuple(regras)


# --- 1. MAPA DE INTELIGÊNCIA (CSTs) ---
# Fix #10: chave "400001" duplicada removida
MAPA_CST_CORRETO = {
    "200003": "200", "200004": "200", "200005": "200",
    "200010": "200", "200014": "200",
    "200022": "200", "200030": "200", "200032": "200",
    "200034": "200", "200035": "200",
    "000001": "000", "410004": "410",
    "000002": "000", "000003": "000", "010001": "010", "011001": "011",
    "200001": "200", "200002": "200", "400001": "400", "410001": "410",
    "550001": "550", "550020": "550",
    "510001": "510", "620001": "620"
}

# --- 2. CONFIGURAÇÃO TRIBUTÁRIA ---
# LC 214 compilada. Os dígitos abaixo preservam a posição ou subposição
# expressa no anexo, inclusive quando tem cinco dígitos.
NCM_ANEXOS = {
    "ANEXO I": """
        100620 100630 10064000 04011010 04011090 04012010 04012090 04014010 04015010
        04021010 04021090 04022110 04022120 04022910 04022920 19011010 19011090 21069090
        04051000 15171000 07133319 07133329 07133399 07133590 0901 21011 15132120
        11062000 19030000 11022000 11031300 11041900 11042300 11010010 11041200 11042200 11029000
        17011400 17019900 19021 19059090 19012010 19012090 19019090
        0201 0202 02061000 02062 02102000 0203 02063000 02064 020910 02101 0204
        02109920 02109990 02068000 02069000 0207 02099000 0210991 0302 0303 0304
        04061010 04061090 04062000 04069010 04069020 04069030 25010020 25010090 0903
    """,
    "ANEXO VII": """
        03061 03063 03073100 03073200 03074200 030743 03075100 03075200 03079100 03079200
        04032000 04039000 22029900 04090000 110100 1102 1105 1106 1208 11031100 11031900
        11041 11042 11081200 150790 1508 1511 1512 1513 1514 1515 19022000 19023000
        2009 2008 19059010 20029000 2004 2005 20021000
    """,
    "ANEXO VIII": "34011190 33061000 96032100 48181000 38089419 34011900 96190000",
    "ANEXO XV": """
        04072 0701 07020000 0703 0704 0705 0706 07070000 0708 0709 0710
        0803 0804 0805 0806 0807 0808 0809 0810 0811 0714 08011
    """,
}

# LC 214 compilada, Anexos IV, V, VI, XII e XIII. Um vínculo pelo NCM sinaliza
# a conferência da descrição e dos requisitos, sem conceder o benefício.
NCM_ANEXOS_CONDICIONAIS = {
    "IV": tuple("""
        28444390 30021221 30021222 30021223 30021229 30049099 30059090 300610 30061090 30063021
        30064012 30064020 30067000 30069110 30069190 37011010 37011029 37021010 37021020 38210000
        38221 38249989 391740 39269030 39269040 39269050 40141000 40151 84198110 84198999
        84199040 84212911 84212990 84798912 84798999 90182010 901831 901832 90183910 9018392
        90183929 90183930 9018399 90183991 90183999 9018491 90184920 90185090 90189010 90189021
        90189040 90189095 90189099 90211010 90211020 90212900 90215000 90219011 90219012 90219019
        90219080 90219089 90219091 90219099 90272012 90272021 90272029 902730 90275020 90275050
        90275090 90278100 90278999 90279010 9027909 940290
    """.split()),
    "V": tuple("""
        66020000 84253110 84289090 84433222 84701000 84702900 84716053 84716090 84718000 84729099
        85171 85437099 87082999 87089910 90172000 90251990 91021110 91021190 91029100 91031000
        91051100
    """.split()),
    "VI": tuple("""
        15131900 15132911 17023011 17025000 20021000 21069090 22029900 25010090 28111990 28272010
        28272090 28273110 28273190 28273993 28273995 28273998 28276012 28332100 28332970 28352200
        28352400 28363000 28429000 29054400 29152100 29152910 29152990 29181400 29181610 29181990
        29199090 29224110 29224190 29224210 29224910 29224990 29225039 29225099 29232000 29252919
        29304010 29304090 29309039 29332992 29362113 29362210 29362290 29362310 29362320 29362520
        29362610 29362710 29362811 29362812 29362911 29362921 29362929 29362931 29362940 29362952
        30021236 31042010 31042090 35051000
    """.split()),
    "XII": tuple("""
        90181100 901812 90181300 90181980 901820 90189010 90189099 90192040 90211010 90211020
        90213 90221200 902213 902214 902219 90222110 90222120 90222190 9025
    """.split()),
    "XIII": tuple("""
        83024100 87131000 87139000 87142000 90214000 90219019 90219092
    """.split()),
}

CONDICOES_ANEXOS = {
    "IV": "arts. 131 e 144, Anexo IV. Conferir descrição, requisitos da Anvisa e adquirente para alíquota zero",
    "V": "arts. 132 e 145, Anexo V. Conferir requisitos do órgão competente e adquirente para alíquota zero",
    "VI": "arts. 133 e 146, Anexo VI. Conferir composição, destinação nutricional e adquirente para alíquota zero",
    "XII": "art. 144, Anexo XII. Conferir descrição, exclusões e requisitos da Anvisa",
    "XIII": "art. 145, Anexo XIII. Conferir descrição e requisitos do órgão competente",
}


def condicoes_legais_rtc(ncm, url_fundamentacao=None):
    codigo = str(ncm).replace(".", "").strip()
    if not re.fullmatch(r"[0-9]{8}", codigo):
        return ""
    referencias = [
        condicao for anexo, condicao in CONDICOES_ANEXOS.items()
        if codigo.startswith(NCM_ANEXOS_CONDICIONAIS[anexo])
        and (anexo != "XII" or codigo not in {"90213991", "90213999", "90221991"})
    ]
    if codigo.startswith(("3003", "3004")) or str(url_fundamentacao).endswith("#art146"):
        referencias.append(
            "arts. 133 e 146, com redação da LC 227. Conferir registro sanitário, indicação, adquirente e a lista vigente"
        )
    return " | ".join(referencias)


EXCLUSOES_ANEXOS = {
    "ANEXO I": (
        "02074300", "02075300", "03021", "03023", "03025100", "03025200", "03025300", "03029",
        "03031", "03034", "03036300", "03036400", "03036500", "03039",
        "03044", "03045", "03047", "03048", "03049",
    ),
    "ANEXO VII": ("030611", "03061500", "03063100", "03063400", "03063910"),
    "ANEXO XV": ("07095", "07108000"),
}

ARTIGOS_ANEXOS = {"ANEXO I": 125, "ANEXO VII": 135, "ANEXO VIII": 136, "ANEXO XV": 148}


CONFIG_ANEXOS = {
    "ANEXO I":   {"Descricao": "Cesta Básica Nacional", "cClassTrib": "200003", "Reducao": 1.0, "CST_Default": "200", "Status": "ZERO (Anexo I)", "Caps": []},
    "ANEXO VII": {"Descricao": "Alimentos Reduzidos", "cClassTrib": "200034", "Reducao": 0.6, "CST_Default": "200", "Status": "REDUZIDA 60% (Anexo VII)", "Caps": ["03","04","07","08","10","11","12","15","16","19","20","21","22"]},
    "ANEXO VIII":{"Descricao": "Higiene Pessoal/Limp", "cClassTrib": "200035", "Reducao": 0.6, "CST_Default": "200", "Status": "REDUZIDA 60% (Anexo VIII)", "Caps": ["33","34","38","48","96"]},
    "ANEXO XV":  {"Descricao": "Hortifruti e Ovos", "cClassTrib": "200014", "Reducao": 1.0, "CST_Default": "200", "Status": "ZERO (Anexo XV)", "Caps": ["04","06","07","08"]}
}

EXCECOES_LC214 = {
    "34013000" # Sabão líquido (Exceção à redução do 3401 - Anexo VIII)
    # Adicione mais exceções aqui conforme a Reforma avança
}

def to_float(val):
    if val is None:
        return 0.0
    val_str = str(val).strip()
    try:
        # Remove thousands separator dots if it looks like "1.234,56" or "123.456,78"
        if ',' in val_str and '.' in val_str:
            # Check if comma is after dot (European style)
            if val_str.rfind(',') > val_str.rfind('.'):
                val_str = val_str.replace('.', '')
        val_str = val_str.replace(',', '.')
        return float(val_str)
    except (ValueError, TypeError):
        return 0.0

def carregar_tipi(uploaded_file=None):
    """Carrega a tabela TIPI de arquivo Excel ou CSV."""
    arquivo = uploaded_file or next(
        (nome for nome in ("tipi.csv", "tipi.xlsx") if os.path.isfile(nome)), None
    )
    if not arquivo:
        return pd.DataFrame()
    try:
        try:
            df = pd.read_excel(arquivo, dtype=str)
        except (ValueError, TypeError):
            # Fix #2: fallback para CSV com exceção específica
            df = pd.read_csv(arquivo, dtype=str, on_bad_lines='skip')
        df['NCM_Limpo'] = df.iloc[:, 0].apply(lambda x: re.sub(r'[^0-9]', '', str(x)))
        df = df[df['NCM_Limpo'].str.len().isin([4, 8])]
        col_descricao = df.columns[2] if len(df.columns) >= 3 else df.columns[-1]
        df['Descricao_TIPI'] = df[col_descricao].fillna('').astype(str).str.strip()
        return df.set_index('NCM_Limpo')
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        logger.warning("Falha ao carregar TIPI: %s", exc)
        return pd.DataFrame()

def carregar_json_regras():
    """Carrega o JSON de classificação tributária."""
    try:
        with open('classificacao_tributaria.json', 'r', encoding='utf-8') as f:
            dados = json.load(f)
        df = pd.DataFrame(dados, dtype=str)
        if 'Descrição do Código da Classificação Tributária' in df.columns:
            df['Busca'] = df['Descrição do Código da Classificação Tributária'].str.lower()
        else:
            df['Busca'] = ""
        return df
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        # Fix #2: log em vez de silenciar o erro
        logger.warning("Falha ao carregar JSON de regras: %s", exc)
        return pd.DataFrame(columns=['Busca'])

def carregar_base_legal():
    return {codigo: anexo for anexo, codigos in NCM_ANEXOS.items() for codigo in codigos.split()}


def verificar_seletivo(ncm):
    ncm = str(ncm).replace('.', '')
    from transicao_rtc import tabelas
    return any(r["NCM"] == ncm for r in tabelas()["produtos"])

def obter_cst_final(c_class_trib, df_json):
    c_class_trib = str(c_class_trib).strip()
    if c_class_trib in MAPA_CST_CORRETO:
        return MAPA_CST_CORRETO[c_class_trib]
    if not df_json.empty:
        col_class = 'Código da Classificação Tributária'
        col_cst = 'Código da Situação Tributária'
        if col_class in df_json.columns and col_cst in df_json.columns:
            match = df_json[df_json[col_class].str.strip() == c_class_trib]
            if not match.empty:
                return str(match.iloc[0][col_cst]).strip()
    return ''


CFOP_CONDICIONAL = {
    "1604": "Crédito de ICMS do ativo imobilizado (CIAP) · confirmar lançamento exclusivo de ICMS e revisar cClassTrib",
    **dict.fromkeys(("5109", "6109", "5110", "6110"), "ZFM ou ALC · conferir destino, origem e adquirente"),
    **dict.fromkeys(("1910", "2910", "5910", "6910"), "Bonificação, doação ou brinde · conferir condições e documento"),
    **dict.fromkeys(("1911", "2911", "5911", "6911"), "Amostra · conferir contraprestação e créditos"),
    **dict.fromkeys(("5912", "6912", "5913", "6913"), "Demonstração ou retorno · conferir natureza da operação"),
    **dict.fromkeys(("5901", "6901", "5902", "6902", "5915", "6915", "5916", "6916"),
                    "Industrialização ou conserto · conferir remessa, retorno e eventual cobrança"),
}
CFOP_EXPORTACAO = {"7101", "7102", "7127", "7501"}


CFOPS_BONIFICACAO = {'1910', '2910', '5910', '6910'}
CFOPS_AMOSTRA = {'1911', '2911', '5911', '6911'}
CFOPS_INDUSTRIALIZACAO = {
    '1901', '2901', '5901', '6901',
    '1902', '2902', '5902', '6902',
    '1903', '2903', '5903', '6903',
}
CFOPS_ARMAZENAGEM = {
    '1905', '2905', '5905', '6905',
    '1906', '2906', '5906', '6906',
    '1907', '2907', '5907', '6907',
}
CFOPS_OUTRAS_OPERACOES = {
    '1949', '2949', '5949', '6949',
}
CFOPS_COMODATO = {
    '1908', '2908', '5908', '6908',
    '1909', '2909', '5909', '6909',
}
CFOPS_DEMONSTRACAO = {
    '1912', '2912', '5912', '6912',
    '1913', '2913', '5913', '6913',
}
CFOPS_EXPOSICAO = {'1914', '2914', '5914', '6914'}
CFOPS_CONSERTO = {
    '1915', '2915', '5915', '6915',
    '1916', '2916', '5916', '6916',
}
CFOPS_TRANSFERENCIA_MESMA_TITULARIDADE = {
    '1151', '2151', '5151', '6151',
    '1152', '2152', '5152', '6152',
    '1155', '2155', '5155', '6155',
    '1156', '2156', '5156', '6156',
    '1408', '2408', '5408', '6408',
    '1409', '2409', '5409', '6409',
}
CFOPS_AQUISICAO_ATIVO = {'1406', '2406', '1551', '2551', '3551'}
CFOPS_USO_CONSUMO = {'1407', '2407', '1556', '2556', '3556'}
CFOPS_REMESSA_NAO_ONEROSA = (
    CFOPS_INDUSTRIALIZACAO
    | CFOPS_ARMAZENAGEM
    | CFOPS_COMODATO
    | CFOPS_DEMONSTRACAO
    | CFOPS_EXPOSICAO
    | CFOPS_CONSERTO
)
CFOPS_ZFM = {'5109', '6109', '5110', '6110'}
CFOPS_EXPORTACAO = CFOP_EXPORTACAO
CFOPS_NAO_ONEROSOS = (
    CFOPS_BONIFICACAO
    | CFOPS_AMOSTRA
    | CFOPS_REMESSA_NAO_ONEROSA
    | CFOPS_TRANSFERENCIA_MESMA_TITULARIDADE
)


def normalizar_cfop(valor):
    """Retorna somente os quatro dígitos do CFOP, ou uma string vazia."""
    if valor is None or pd.isna(valor):
        return ''
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    cfop = re.sub(r'[^0-9]', '', str(valor))
    return cfop if len(cfop) == 4 else ''


def _normalizar_texto(valor):
    """Normaliza texto para inferências simples, sem substituir a revisão fiscal."""
    if valor is None or pd.isna(valor):
        return ''
    texto = unicodedata.normalize('NFKD', str(valor))
    return ''.join(ch for ch in texto if not unicodedata.combining(ch)).lower().strip()


def _booleano_opcional(valor):
    """Converte indicadores usuais para True/False e preserva ausência como None."""
    if valor is None or pd.isna(valor):
        return None
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return bool(valor)
    texto = _normalizar_texto(valor)
    if texto in {'sim', 's', 'true', 'verdadeiro', '1', 'yes', 'y'}:
        return True
    if texto in {'nao', 'n', 'false', 'falso', '0', 'no'}:
        return False
    return None


def _valor_contexto(row, *nomes):
    """Obtém o primeiro campo contextual preenchido de uma Series/dict."""
    for nome in nomes:
        try:
            valor = row.get(nome)
        except AttributeError:
            return None
        if valor is not None and not pd.isna(valor) and str(valor).strip():
            return valor
    return None


def _texto_contexto_operacao(row):
    campos = (
        'Natureza Operacao', 'Natureza da Operação', 'Nat Operacao', 'natOp',
        'Informacao Complementar NFe', 'Informação Complementar NFe', 'infCpl',
        'Informacao Adicional Fisco', 'Informação Adicional Fisco', 'infAdFisco',
        'Informacao Adicional Item', 'Informação Adicional Item', 'infAdProd',
        'Produto',
    )
    return ' '.join(
        _normalizar_texto(_valor_contexto(row, campo))
        for campo in campos
        if _valor_contexto(row, campo) is not None
    )


def inferir_operacao_cfop_949(row):
    """
    Infere a natureza de CFOPs 949 apenas quando o texto contém evidência forte.

    O retorno nunca substitui silenciosamente o CFOP original: a inferência é
    usada pela árvore fiscal e permanece identificada na origem da decisão.
    """
    cfop = normalizar_cfop(_valor_contexto(row, 'CFOP'))
    if cfop not in CFOPS_OUTRAS_OPERACOES:
        return {
            'aplicavel': False, 'cfop_inferido': None, 'natureza': '',
            'onerosa': False, 'sem_onus': False, 'conflitante': False,
            'motivo': '',
        }

    texto = _texto_contexto_operacao(row)
    sem_onus = any(indicador in texto for indicador in (
        'sem valor comercial', 'sem onus', 'sem contraprestacao',
        'sem transferencia de titularidade', 'nao onerosa', 'nao oneroso',
        'simples remessa',
    ))
    onerosa = any(indicador in texto for indicador in (
        'venda', 'faturamento', 'cobranca', 'com valor comercial',
        'alienacao', 'receita de venda', 'prestacao de servico',
        'servico de armazenagem', 'taxa de armazenagem',
        'remuneracao', 'tarifa de armazenagem',
    ))
    conflitante = sem_onus and onerosa

    if onerosa and not conflitante:
        return {
            'aplicavel': True, 'cfop_inferido': None,
            'natureza': 'Operação onerosa identificada no texto',
            'onerosa': True, 'sem_onus': False, 'conflitante': False,
            'motivo': 'Natureza/informações complementares indicam venda, faturamento ou cobrança.',
        }

    prefixo = cfop[0]
    if prefixo not in {'1', '2', '5', '6'}:
        return {
            'aplicavel': True, 'cfop_inferido': None,
            'natureza': 'Outra operação sem correlação segura',
            'onerosa': onerosa, 'sem_onus': sem_onus,
            'conflitante': conflitante,
            'motivo': 'O alcance do CFOP não permite inferir uma remessa interna com segurança.',
        }

    def cfop_virtual(sufixo):
        return f'{prefixo}{sufixo}'

    retorno = 'retorno' in texto
    simbolico = 'simbolic' in texto
    inferido = None
    natureza = ''

    contexto_movimentacao = any(termo in texto for termo in (
        'remessa', 'retorno', 'depositad', 'movimentacao',
        'entrada de mercadoria', 'saida de mercadoria', 'envio',
    ))
    if (
            contexto_movimentacao
            and any(termo in texto for termo in (
                'deposito fechado', 'armazem geral', 'armazenagem'))):
        inferido = cfop_virtual(
            '907' if retorno and simbolico else '906' if retorno else '905')
        natureza = 'Remessa/retorno de armazenagem'
    elif 'industrializ' in texto:
        inferido = cfop_virtual('902' if retorno else '901')
        natureza = 'Remessa/retorno para industrialização'
    elif any(termo in texto for termo in ('comodato', 'locacao')):
        inferido = cfop_virtual('909' if retorno else '908')
        natureza = 'Remessa/retorno de comodato ou locação'
    elif any(termo in texto for termo in (
            'demonstracao', 'mostruario', 'treinamento')):
        inferido = cfop_virtual('913' if retorno else '912')
        natureza = 'Remessa/retorno de demonstração'
    elif any(termo in texto for termo in ('exposicao', 'feira')):
        inferido = cfop_virtual('914')
        natureza = 'Remessa/retorno de exposição ou feira'
    elif any(termo in texto for termo in ('conserto', 'reparo')):
        inferido = cfop_virtual('916' if retorno else '915')
        natureza = 'Remessa/retorno para conserto'
    elif 'amostra gratis' in texto or 'amostra gratuita' in texto:
        inferido = cfop_virtual('911')
        natureza = 'Amostra grátis'
    elif any(termo in texto for termo in ('bonificacao', 'doacao', 'brinde')):
        inferido = cfop_virtual('910')
        natureza = 'Bonificação, doação ou brinde'
    elif 'transferencia' in texto:
        inferido = cfop_virtual('152')
        natureza = 'Transferência entre estabelecimentos'

    return {
        'aplicavel': True,
        'cfop_inferido': inferido,
        'natureza': natureza or 'Outra operação sem correlação segura',
        'onerosa': onerosa,
        'sem_onus': sem_onus,
        'conflitante': conflitante,
        'motivo': (
            f'CFOP {cfop} correlacionado a {inferido} pela natureza e informações complementares.'
            if inferido else
            'Natureza e informações complementares insuficientes para determinar a operação.'
        ),
    }


def mesma_titularidade_cnpj(cnpj_emitente, cnpj_destinatario):
    """Compara a raiz dos CNPJs; retorna None quando os dados são insuficientes."""
    emitente = re.sub(r'[^0-9]', '', str(cnpj_emitente or ''))
    destinatario = re.sub(r'[^0-9]', '', str(cnpj_destinatario or ''))
    if len(emitente) != 14 or len(destinatario) != 14:
        return None
    return emitente[:8] == destinatario[:8]


def _resultado_operacional(
        natureza, decisao, justificativa, cclass=None, cst=None,
        descricao=None, status=None, origem=None):
    return {
        'aplicavel': True,
        'natureza': natureza,
        'decisao': decisao,
        'calcula': {'CALCULAR': True, 'NAO_CALCULAR': False}.get(decisao),
        'requer_revisao': decisao == 'REVISAR',
        'justificativa': justificativa,
        'cClassTrib': cclass,
        'CST': cst,
        'descricao': descricao,
        'status': status,
        'origem': origem,
    }


def avaliar_operacao_nao_onerosa(row):
    """
    Avalia operações potencialmente não onerosas sem presumir não incidência.

    Campos contextuais opcionais reconhecidos:
    - AmostraAtendeRequisitos
    - CreditoAnterior / PermitiuCredito
    - CancelaCredito
    - BonificacaoMesmoDocumento
    - BonificacaoEventoPosterior
    - TributacaoPorUnidade
    - DocumentoSomenteICMS
    - Contraprestacao
    - MesmaTitularidade
    """
    cfop = normalizar_cfop(_valor_contexto(row, 'CFOP'))
    texto_operacao = _texto_contexto_operacao(row)

    if cfop in CFOPS_OUTRAS_OPERACOES:
        inferencia = inferir_operacao_cfop_949(row)
        if inferencia['onerosa'] and not inferencia['conflitante']:
            return _resultado_operacional(
                'Outra operação onerosa', 'CALCULAR',
                inferencia['motivo'],
                status='TRIBUTADA — OPERAÇÃO ONEROSA IDENTIFICADA',
                origem='CFOP 949; natureza e informações complementares da NF-e',
            )
        if inferencia['conflitante']:
            return _resultado_operacional(
                'Outra operação com informações conflitantes', 'REVISAR',
                'O texto contém simultaneamente indicadores de operação onerosa e sem ônus.',
                '410999', '410', 'CFOP 949 — informações conflitantes',
                'REVISÃO FISCAL — INFORMAÇÕES CONTRADITÓRIAS',
                'CFOP 949; natureza e informações complementares da NF-e',
            )
        natureza = _normalizar_texto(_valor_contexto(row, "Natureza Operacao", "Natureza da Operação", "natOp"))
        if re.search(r"\bdistribuicao (?:de )?cestas? basicas?\b", natureza):
            return _resultado_operacional(
                "Distribuição de cesta básica", "REVISAR",
                "Distribuição de cesta básica · conferir beneficiários, contraprestação e créditos anteriores",
                origem="CFOP 949 · natureza da operação",
            )
        if inferencia['cfop_inferido']:
            contexto_inferido = dict(row)
            contexto_inferido['CFOP'] = inferencia['cfop_inferido']
            if inferencia['sem_onus']:
                contexto_inferido.setdefault('Contraprestacao', False)
                contexto_inferido.setdefault('TransfereTitularidade', False)
            resultado = avaliar_operacao_nao_onerosa(contexto_inferido)
            resultado = dict(resultado)
            resultado['natureza'] = inferencia['natureza']
            resultado['justificativa'] = (
                f"{resultado['justificativa']} {inferencia['motivo']}"
            ).strip()
            resultado['origem'] = (
                f"{resultado.get('origem') or ''}; inferência controlada do CFOP 949"
            ).strip('; ')
            return resultado
        return _resultado_operacional(
            'Outra operação não identificada', 'REVISAR',
            inferencia['motivo'],
            '410999', '410', 'CFOP 949 — natureza não comprovada',
            'REVISÃO FISCAL — CLASSIFICAÇÃO NÃO INFERIDA',
            'CFOP 949; validar natureza e informações complementares',
        )

    if cfop in CFOPS_AMOSTRA:
        atende = _booleano_opcional(_valor_contexto(
            row, 'AmostraAtendeRequisitos', 'Amostra Atende Requisitos'))
        credito = _booleano_opcional(_valor_contexto(
            row, 'CreditoAnterior', 'Crédito Anterior', 'PermitiuCredito'))
        cancela = _booleano_opcional(_valor_contexto(
            row, 'CancelaCredito', 'Cancela Crédito'))

        if atende is False:
            return _resultado_operacional(
                'Amostra fora dos requisitos', 'CALCULAR',
                'A amostra não atende aos requisitos regulamentares; tributar pelo valor de mercado.',
                status='TRIBUTADA — AMOSTRA FORA DOS REQUISITOS',
                origem='LC 214/2025, arts. 4º e 6º; RIBS/RCBS',
            )
        if atende is True and credito is False:
            return _resultado_operacional(
                'Amostra grátis', 'NAO_CALCULAR',
                'Amostra regulamentar sem crédito anterior.',
                '410003', '410', 'Amostra grátis sem crédito anterior',
                'NÃO INCIDÊNCIA — AMOSTRA GRÁTIS COMPROVADA',
                'LC 214/2025, art. 6º, VIII; cClassTrib 410003',
            )
        if atende is True and credito is True and cancela is True:
            return _resultado_operacional(
                'Amostra grátis', 'NAO_CALCULAR',
                'Amostra regulamentar com cancelamento dos créditos anteriores.',
                '410026', '410', 'Amostra grátis com cancelamento de créditos',
                'NÃO INCIDÊNCIA — CRÉDITOS CANCELADOS',
                'LC 214/2025, art. 6º, § 1º; cClassTrib 410026',
            )
        if atende is True and credito is True and cancela is False:
            return _resultado_operacional(
                'Amostra grátis tributada', 'CALCULAR',
                'Os créditos anteriores foram mantidos; tributar a entrega pelo valor de mercado.',
                status='TRIBUTADA — CRÉDITOS MANTIDOS',
                origem='LC 214/2025, art. 6º, § 1º; RIBS/RCBS',
            )
        return _resultado_operacional(
            'Amostra grátis', 'REVISAR',
            'Confirmar os requisitos de amostra e se houve crédito anterior ou seu cancelamento.',
            '410003', '410', 'Amostra grátis — enquadramento condicionado',
            'REVISÃO FISCAL — AMOSTRA CONDICIONAL',
            'LC 214/2025, art. 6º, VIII; RIBS/RCBS',
        )

    if cfop in CFOPS_BONIFICACAO:
        credito = _booleano_opcional(_valor_contexto(
            row, 'CreditoAnterior', 'Crédito Anterior', 'PermitiuCredito'))
        cancela = _booleano_opcional(_valor_contexto(
            row, 'CancelaCredito', 'Cancela Crédito'))

        natureza_brinde_inequivoca = (
            'brinde' in texto_operacao
            and 'bonificacao' not in texto_operacao
            and 'doacao' not in texto_operacao
        )
        natureza_doacao_inequivoca = (
            'doacao' in texto_operacao
            and 'bonificacao' not in texto_operacao
            and 'brinde' not in texto_operacao
        )

        if natureza_brinde_inequivoca:
            return _resultado_operacional(
                'Brinde', 'CALCULAR',
                'Brindes são fornecimentos tributados; utilizar a classificação regular do produto.',
                status='TRIBUTADA — BRINDE',
                origem='LC 214/2025, art. 5º, II; RIBS/RCBS',
            )

        if natureza_doacao_inequivoca:
            if credito is False:
                return _resultado_operacional(
                    'Doação', 'NAO_CALCULAR',
                    'Doação sem contraprestação e sem crédito anterior.',
                    '410003', '410', 'Doação sem crédito anterior',
                    'NÃO INCIDÊNCIA — DOAÇÃO SEM CRÉDITO',
                    'LC 214/2025, art. 6º, VIII; cClassTrib 410003',
                )
            if credito is True and cancela is True:
                return _resultado_operacional(
                    'Doação', 'NAO_CALCULAR',
                    'Doação com cancelamento dos créditos anteriores.',
                    '410026', '410', 'Doação com cancelamento de créditos',
                    'NÃO INCIDÊNCIA — CRÉDITOS CANCELADOS',
                    'LC 214/2025, art. 6º, § 1º; cClassTrib 410026',
                )
            if credito is True and cancela is False:
                return _resultado_operacional(
                    'Doação tributada', 'CALCULAR',
                    'Os créditos anteriores foram mantidos; tributar a doação pelo valor de mercado.',
                    status='TRIBUTADA — DOAÇÃO COM CRÉDITOS MANTIDOS',
                    origem='LC 214/2025, art. 6º, § 1º; RIBS/RCBS',
                )
            return _resultado_operacional(
                'Doação', 'REVISAR',
                'Confirmar a inexistência de contraprestação e o tratamento dos créditos anteriores.',
                '410003', '410', 'Doação — enquadramento condicionado',
                'REVISÃO FISCAL — DOAÇÃO CONDICIONAL',
                'LC 214/2025, art. 6º, VIII; RIBS/RCBS',
            )

        mesmo_documento = _booleano_opcional(_valor_contexto(
            row, 'BonificacaoMesmoDocumento', 'Bonificação Mesmo Documento'))
        evento_posterior = _booleano_opcional(_valor_contexto(
            row, 'BonificacaoEventoPosterior', 'Bonificação Evento Posterior'))
        por_unidade = _booleano_opcional(_valor_contexto(
            row, 'TributacaoPorUnidade', 'Tributação por Unidade'))

        if mesmo_documento is True and evento_posterior is False and por_unidade is False:
            return _resultado_operacional(
                'Bonificação', 'NAO_CALCULAR',
                'Bonificação incondicional no mesmo documento e sem tributação específica por unidade.',
                '410001', '410', 'Bonificação incondicional',
                'NÃO INCIDÊNCIA — BONIFICAÇÃO COMPROVADA',
                'LC 214/2025, art. 5º, § 1º; cClassTrib 410001',
            )
        if mesmo_documento is False or evento_posterior is True or por_unidade is True:
            return _resultado_operacional(
                'Bonificação tributada', 'CALCULAR',
                'A bonificação não atende às condições de exclusão da incidência.',
                status='TRIBUTADA — BONIFICAÇÃO FORA DAS CONDIÇÕES',
                origem='LC 214/2025, art. 5º, II e § 1º',
            )
        return _resultado_operacional(
            'Bonificação/doação/brinde', 'REVISAR',
            'O CFOP 5910/6910 não distingue bonificação, doação e brinde; confirmar a natureza e as condições.',
            '410001', '410', 'Bonificação — enquadramento condicionado',
            'REVISÃO FISCAL — NATUREZA NÃO COMPROVADA',
            'LC 214/2025, arts. 5º e 6º; RIBS/RCBS',
        )

    if cfop in CFOPS_TRANSFERENCIA_MESMA_TITULARIDADE:
        mesma_titularidade = _booleano_opcional(_valor_contexto(
            row, 'MesmaTitularidade', 'Mesma Titularidade'))
        if mesma_titularidade is None:
            mesma_titularidade = mesma_titularidade_cnpj(
                _valor_contexto(row, 'CNPJ Emitente'),
                _valor_contexto(row, 'CNPJ Destinatario', 'CNPJ Destinatário'),
            )
        if mesma_titularidade is True:
            return _resultado_operacional(
                'Transferência entre estabelecimentos', 'NAO_CALCULAR',
                'Transferência entre estabelecimentos do mesmo contribuinte.',
                '410002', '410', 'Transferência entre estabelecimentos do mesmo contribuinte',
                'NÃO INCIDÊNCIA — MESMA TITULARIDADE',
                'LC 214/2025, art. 6º, II; cClassTrib 410002',
            )
        if mesma_titularidade is False:
            return _resultado_operacional(
                'Transferência para outra titularidade', 'CALCULAR',
                'Os CNPJs não possuem a mesma raiz; não aplicar a não incidência de transferência.',
                status='TRIBUTADA — TITULARIDADE DIVERSA',
                origem='LC 214/2025, arts. 4º e 6º, II',
            )
        return _resultado_operacional(
            'Transferência entre estabelecimentos', 'REVISAR',
            'Confirmar a mesma titularidade pela raiz dos CNPJs antes de aplicar a não incidência.',
            '410002', '410', 'Transferência — titularidade não comprovada',
            'REVISÃO FISCAL — TITULARIDADE NÃO COMPROVADA',
            'LC 214/2025, art. 6º, II',
        )

    if cfop in CFOPS_ARMAZENAGEM:
        contraprestacao = _booleano_opcional(_valor_contexto(
            row, 'Contraprestacao', 'Contraprestação'))
        transfere_titularidade = _booleano_opcional(_valor_contexto(
            row, 'TransfereTitularidade', 'Transfere Titularidade'))
        if contraprestacao is True or transfere_titularidade is True:
            return _resultado_operacional(
                'Remessa/retorno de armazenagem', 'CALCULAR',
                'O contexto informa contraprestação ou transferência de titularidade, incompatível com a movimentação de depósito.',
                status='TRIBUTADA — COMPONENTE ONEROSO',
                origem='LC 214/2025, art. 4º',
            )
        return _resultado_operacional(
            'Remessa/retorno de armazenagem', 'NAO_CALCULAR',
            'Movimentação de depósito fechado/armazém geral documentada para obrigação acessória, sem fornecimento autônomo.',
            '410029', '410',
            'Operação de depósito fechado/armazém geral alcançada apenas por obrigação acessória do ICMS',
            'NÃO INCIDÊNCIA — DEPÓSITO FECHADO/ARMAZÉM GERAL',
            'cClassTrib 410029; LC 214/2025, art. 4º',
        )

    if cfop in CFOPS_REMESSA_NAO_ONEROSA:
        contraprestacao = _booleano_opcional(_valor_contexto(
            row, 'Contraprestacao', 'Contraprestação'))
        somente_icms = _booleano_opcional(_valor_contexto(
            row, 'DocumentoSomenteICMS', 'Documento Somente ICMS'))
        transfere_titularidade = _booleano_opcional(_valor_contexto(
            row, 'TransfereTitularidade', 'Transfere Titularidade'))
        natureza = identificar_operacao_cfop(cfop)['natureza']

        if contraprestacao is True or transfere_titularidade is True:
            return _resultado_operacional(
                natureza, 'CALCULAR',
                'Há contraprestação ou transferência de titularidade; tributar os componentes onerosos.',
                status='TRIBUTADA — COMPONENTE ONEROSO',
                origem='LC 214/2025, art. 4º',
            )
        if somente_icms is True:
            return _resultado_operacional(
                natureza, 'NAO_CALCULAR',
                'Documento emitido somente para obrigação acessória do ICMS.',
                '410029', '410', f'{natureza} acobertada somente pelo ICMS',
                'NÃO INCIDÊNCIA — OBRIGAÇÃO ACESSÓRIA ICMS',
                'cClassTrib 410029; LC 214/2025, arts. 4º e 6º',
            )
        if contraprestacao is False and transfere_titularidade is False:
            return _resultado_operacional(
                natureza, 'NAO_CALCULAR',
                'Movimentação física sem contraprestação e sem transferência de titularidade.',
                '410999', '410', natureza,
                'NÃO INCIDÊNCIA — REMESSA COMPROVADA',
                'LC 214/2025, arts. 4º e 6º; cClassTrib 410999',
            )
        return _resultado_operacional(
            natureza, 'REVISAR',
            'Confirmar ausência de contraprestação/titularidade e se o documento atende somente ao ICMS.',
            '410999', '410', f'{natureza} — enquadramento condicionado',
            'REVISÃO FISCAL — REMESSA CONDICIONAL',
            'LC 214/2025, arts. 4º e 6º; cClassTrib 410029/410999',
        )

    return {
        'aplicavel': False,
        'natureza': '',
        'decisao': 'NAO_APLICAVEL',
        'calcula': None,
        'requer_revisao': False,
        'justificativa': '',
        'cClassTrib': None,
        'CST': None,
        'descricao': None,
        'status': None,
        'origem': None,
    }


def identificar_operacao_cfop(cfop, contexto=None):
    """Identifica direção, alcance e natureza da operação representada pelo CFOP."""
    cfop = normalizar_cfop(cfop)
    if not cfop:
        return {
            'tipo': 'INDEFINIDA',
            'descricao': 'CFOP ausente ou inválido',
            'natureza': 'Operação não identificada',
        }

    tipos = {
        '1': ('ENTRADA', 'Entrada estadual'),
        '2': ('ENTRADA', 'Entrada interestadual'),
        '3': ('ENTRADA', 'Entrada do exterior'),
        '5': ('SAIDA', 'Saída estadual'),
        '6': ('SAIDA', 'Saída interestadual'),
        '7': ('SAIDA', 'Saída para o exterior'),
    }
    tipo, alcance = tipos.get(cfop[0], ('INDEFINIDA', 'Operação não identificada'))

    if cfop == "1604":
        natureza = "Lançamento de crédito de ICMS do ativo imobilizado"
    elif cfop in CFOPS_ZFM:
        natureza = 'Venda incentivada para ZFM'
    elif cfop in CFOPS_EXPORTACAO:
        natureza = 'Exportação'
    elif cfop in CFOPS_BONIFICACAO:
        natureza = 'Bonificação, doação ou brinde'
    elif cfop in CFOPS_AMOSTRA:
        natureza = 'Amostra grátis'
    elif cfop in CFOPS_TRANSFERENCIA_MESMA_TITULARIDADE:
        natureza = 'Transferência entre estabelecimentos'
    elif cfop in CFOPS_INDUSTRIALIZACAO:
        natureza = 'Remessa/retorno para industrialização'
    elif cfop in CFOPS_ARMAZENAGEM:
        natureza = 'Remessa/retorno de armazenagem'
    elif cfop in CFOPS_COMODATO:
        natureza = 'Remessa/retorno de comodato'
    elif cfop in CFOPS_DEMONSTRACAO:
        natureza = 'Remessa/retorno de demonstração'
    elif cfop in CFOPS_EXPOSICAO:
        natureza = 'Remessa/retorno de exposição ou feira'
    elif cfop in CFOPS_CONSERTO:
        natureza = 'Remessa/retorno para conserto'
    elif cfop in CFOPS_OUTRAS_OPERACOES:
        inferencia = inferir_operacao_cfop_949(
            contexto if contexto is not None else {'CFOP': cfop})
        natureza = (
            f"{inferencia['natureza']} — inferida pelo texto"
            if inferencia.get('cfop_inferido') else
            'Outra operação não especificada'
        )
    else:
        natureza = 'Operação regular'

    return {
        'tipo': tipo,
        'descricao': f'{alcance} — {natureza}',
        'natureza': natureza,
    }


def validar_cclasstrib_operacao(
        cfop, cclass_xml, cclass_esperado, contexto=None):
    """Compara o cClassTrib informado com o esperado para NCM e operação/CFOP."""
    operacao = identificar_operacao_cfop(cfop, contexto)
    informado = '' if cclass_xml is None or pd.isna(cclass_xml) else str(cclass_xml).strip()
    esperado = '' if cclass_esperado is None or pd.isna(cclass_esperado) else str(cclass_esperado).strip()

    if operacao['tipo'] == 'INDEFINIDA':
        return False, operacao['descricao'], 'CFOP válido é obrigatório para validar a operação'
    if not informado:
        return False, operacao['descricao'], f'cClassTrib ausente; esperado {esperado or "não identificado"}'
    if not esperado:
        return False, operacao['descricao'], 'Não foi possível determinar o cClassTrib esperado'
    if informado != esperado:
        return (
            False,
            operacao['descricao'],
            f'cClassTrib {informado} incompatível com a operação; esperado {esperado}',
        )
    return True, operacao['descricao'], f'cClassTrib {informado} compatível com a operação'


def avaliar_calculo_ibs_cbs(cfop, cst='', crt='3', contexto=None):
    """Retorna uma decisão fundamentada: calcular, não calcular ou revisar."""
    cfop = normalizar_cfop(cfop)
    cst = '' if cst is None or pd.isna(cst) else str(cst).strip()

    if str(crt).startswith(('1', 'CRT=1')):
        return {
            'calcula': False,
            'requer_revisao': False,
            'motivo': 'CRT=1: cálculo de IBS/CBS não aplicável nesta rotina.',
        }

    contexto_operacao = contexto if contexto is not None else {'CFOP': cfop}
    avaliacao_operacional = avaliar_operacao_nao_onerosa(contexto_operacao)
    if avaliacao_operacional['aplicavel']:
        return {
            'calcula': avaliacao_operacional['calcula'],
            'requer_revisao': avaliacao_operacional['requer_revisao'],
            'motivo': avaliacao_operacional['justificativa'],
            'natureza': avaliacao_operacional['natureza'],
        }

    if cfop in CFOPS_EXPORTACAO:
        return {
            'calcula': False,
            'requer_revisao': False,
            'motivo': 'Exportação/imunidade: não calcular IBS/CBS.',
        }
    if condicao := condicao_cfop(cfop):
        return dict(calcula=None, requer_revisao=True, motivo=condicao)
    if cst in {'400', '410', '550'}:
        return {
            'calcula': False,
            'requer_revisao': False,
            'motivo': f'CST {cst}: operação sem recolhimento nesta rotina.',
        }
    return {
        'calcula': True,
        'requer_revisao': False,
        'motivo': 'Operação tributada: calcular e confrontar IBS/CBS.',
    }


def deve_calcular_ibs_cbs(cfop, cst='', crt='3', contexto=None):
    """
    Compatibilidade com chamadas existentes.

    Retorna False em casos inconclusivos; use avaliar_calculo_ibs_cbs() quando
    for necessário distinguir "não calcular" de "revisão fiscal".
    """
    return avaliar_calculo_ibs_cbs(cfop, cst, crt, contexto)['calcula'] is True


def validar_valores_ibs_cbs(
        cfop, cst, xml_ibs, xml_cbs, sistema_ibs, sistema_cbs,
        crt='3', tolerancia=0.01, contexto=None):
    """Valida IBS/CBS sem aprovar valores em operações que não admitem cálculo."""
    xml_ibs = to_float(xml_ibs)
    xml_cbs = to_float(xml_cbs)
    sistema_ibs = to_float(sistema_ibs)
    sistema_cbs = to_float(sistema_cbs)
    diff_ibs = round(abs(xml_ibs - sistema_ibs), 2)
    diff_cbs = round(abs(xml_cbs - sistema_cbs), 2)
    decisao = avaliar_calculo_ibs_cbs(cfop, cst, crt, contexto)
    calcula = decisao['calcula']

    if calcula is None:
        possui_valor = (
            round(abs(xml_ibs), 2) >= tolerancia
            or round(abs(xml_cbs), 2) >= tolerancia
        )
        detalhe_valor = (
            'Há valores no XML, mas o enquadramento depende de comprovação fiscal.'
            if possui_valor else
            'A ausência de valores não comprova, sozinha, a não incidência.'
        )
        return {
            'calcula': None,
            'requer_revisao': True,
            'status_ibs': '⚠️ Revisão necessária',
            'status_cbs': '⚠️ Revisão necessária',
            'status_valor': '⚠️ Não conclusivo — revisar operação',
            'correto': False,
            'diferenca_ibs': diff_ibs,
            'diferenca_cbs': diff_cbs,
            'tolerancia': tolerancia,
            'recomendacao': f"{decisao['motivo']} {detalhe_valor}",
        }

    if not calcula:
        ibs_indev = round(abs(xml_ibs), 2) >= tolerancia
        cbs_indev = round(abs(xml_cbs), 2) >= tolerancia
        return {
            'calcula': False,
            'status_ibs': '❌ Informado indevidamente' if ibs_indev else '➖ Não se aplica',
            'status_cbs': '❌ Informado indevidamente' if cbs_indev else '➖ Não se aplica',
            'status_valor': (
                '❌ Valor indevido em operação sem cálculo'
                if ibs_indev or cbs_indev else
                '➖ Não se aplica — operação sem cálculo'
            ),
            'correto': not (ibs_indev or cbs_indev),
            'requer_revisao': False,
            'diferenca_ibs': diff_ibs,
            'diferenca_cbs': diff_cbs,
            'tolerancia': tolerancia,
            'recomendacao': (
                'Remover os valores de IBS/CBS: esta operação não deve calcular os tributos'
                if ibs_indev or cbs_indev else
                'Operação sem cálculo de IBS/CBS'
            ),
        }

    ibs_ok = diff_ibs < tolerancia
    cbs_ok = diff_cbs < tolerancia
    return {
        'calcula': True,
        'status_ibs': '✅ OK' if ibs_ok else '❌ Divergente',
        'status_cbs': '✅ OK' if cbs_ok else '❌ Divergente',
        'status_valor': '✅ OK' if ibs_ok and cbs_ok else '❌ Valor diferente',
        'correto': ibs_ok and cbs_ok,
        'requer_revisao': False,
        'diferenca_ibs': diff_ibs,
        'diferenca_cbs': diff_cbs,
        'tolerancia': tolerancia,
        'recomendacao': (
            'Nenhum ajuste de valores necessário'
            if ibs_ok and cbs_ok else
            f'Ajustar IBS para {sistema_ibs:.2f} e CBS para {sistema_cbs:.2f}'
        ),
    }


def _valor_linha(row, *nomes):
    """Retorna o primeiro valor numérico disponível entre aliases de coluna."""
    for nome in nomes:
        if nome not in row:
            continue
        valor = row.get(nome)
        if valor is None:
            continue
        try:
            if pd.isna(valor):
                continue
        except (TypeError, ValueError):
            pass
        if str(valor).strip() == '':
            continue
        return to_float(valor)
    return 0.0


def _arredondar_moeda(valor):
    try:
        return float(Decimal(str(valor)).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError, TypeError):
        return 0.0


def calcular_base_ibs_cbs(row):
    """
    Calcula a base do IBS/CBS conforme a regra UB16-10 da NT 2025.002-RTC.

    Fórmula para NF-e/NFC-e:
      vProd + vServ + vFrete + vSeg + vOutro + vII + vIS
      - vDesc - vPIS - vCOFINS - vICMS - vICMSUFDest
      - vFCP - vFCPUFDest - vICMSMono - vISSQN

    IPI, ICMS-ST e FCP-ST não entram como parcelas autônomas nessa validação.
    """
    componentes = {
        'vProd': _valor_linha(row, 'vProd', 'Valor'),
        'vServ': _valor_linha(row, 'vServ'),
        'vFrete': _valor_linha(row, 'vFrete'),
        'vSeg': _valor_linha(row, 'vSeg'),
        'vOutro': _valor_linha(row, 'vOutro'),
        'vII': _valor_linha(row, 'vII'),
        'vIS': _valor_linha(row, 'vIS'),
        'vDesc': _valor_linha(row, 'vDesc'),
        'vPIS': _valor_linha(row, 'vPIS'),
        'vCOFINS': _valor_linha(row, 'vCOFINS'),
        'vICMS': _valor_linha(row, 'vICMS'),
        'vICMSUFDest': _valor_linha(row, 'vICMSUFDest'),
        'vFCP': _valor_linha(row, 'vFCP'),
        'vFCPUFDest': _valor_linha(row, 'vFCPUFDest'),
        'vICMSMono': _valor_linha(row, 'vICMSMono'),
        'vISSQN': _valor_linha(row, 'vISSQN', 'vISS'),
    }
    adicoes = (
        componentes['vProd'] + componentes['vServ']
        + componentes['vFrete'] + componentes['vSeg']
        + componentes['vOutro'] + componentes['vII']
        + componentes['vIS']
    )
    exclusoes = (
        componentes['vDesc'] + componentes['vPIS']
        + componentes['vCOFINS'] + componentes['vICMS']
        + componentes['vICMSUFDest'] + componentes['vFCP']
        + componentes['vFCPUFDest'] + componentes['vICMSMono']
        + componentes['vISSQN']
    )
    base = _arredondar_moeda(max(0.0, adicoes - exclusoes))
    nomes_adicoes = (
        'vProd', 'vServ', 'vFrete', 'vSeg', 'vOutro', 'vII', 'vIS')
    nomes_exclusoes = (
        'vDesc', 'vPIS', 'vCOFINS', 'vICMS', 'vICMSUFDest', 'vFCP',
        'vFCPUFDest', 'vICMSMono', 'vISSQN')
    partes = [
        f"{nome} R$ {componentes[nome]:.2f}"
        for nome in nomes_adicoes if componentes[nome]
    ]
    partes.extend(
        f"- {nome} R$ {componentes[nome]:.2f}"
        for nome in nomes_exclusoes if componentes[nome]
    )
    composicao = (
        (" + ".join(partes).replace("+ -", "-") if partes else "Sem componentes")
        + f" = R$ {base:.2f}"
    )
    return {
        'base_calculo': base,
        'total_adicoes': _arredondar_moeda(adicoes),
        'total_exclusoes': _arredondar_moeda(exclusoes),
        'componentes': componentes,
        'composicao': composicao,
        'fundamento': 'NT 2025.002-RTC, regra UB16-10',
    }


def validar_base_ibs_cbs(xml_base, sistema_base, calcula=True, tolerancia=0.01):
    """Compara a vBC do grupo gIBSCBS com a base recomposta pelo sistema."""
    ausente = (
        xml_base is None
        or str(xml_base).strip() == ''
        or (isinstance(xml_base, float) and pd.isna(xml_base))
    )
    base_sistema = _arredondar_moeda(sistema_base)

    if calcula is None:
        return {
            'status_base': '⚠️ Revisão necessária',
            'correto': False,
            'requer_revisao': True,
            'diferenca_base': None if ausente else _arredondar_moeda(
                abs(to_float(xml_base) - base_sistema)),
            'recomendacao': 'Confirmar as condições fiscais antes de validar a base',
        }

    if calcula is False:
        base_xml = 0.0 if ausente else _arredondar_moeda(xml_base)
        indevida = abs(base_xml) >= tolerancia
        return {
            'status_base': (
                '❌ Base indevida em operação sem cálculo'
                if indevida else '➖ Não se aplica'
            ),
            'correto': not indevida,
            'requer_revisao': False,
            'diferenca_base': abs(base_xml) if indevida else 0.0,
            'recomendacao': (
                'Remover a base de IBS/CBS desta operação'
                if indevida else 'Operação sem base de IBS/CBS'
            ),
        }

    if ausente:
        return {
            'status_base': '❌ Ausente',
            'correto': False,
            'requer_revisao': False,
            'diferenca_base': None,
            'recomendacao': f'Informar vBC de R$ {base_sistema:.2f} no grupo gIBSCBS',
        }

    base_xml = _arredondar_moeda(xml_base)
    diferenca = _arredondar_moeda(abs(base_xml - base_sistema))
    correto = diferenca < tolerancia
    return {
        'status_base': '✅ OK' if correto else '❌ Divergente',
        'correto': correto,
        'requer_revisao': False,
        'diferenca_base': diferenca,
        'recomendacao': (
            'Nenhum ajuste de base necessário'
            if correto else f'Ajustar vBC do IBS/CBS para R$ {base_sistema:.2f}'
        ),
    }

def condicao_cfop(cfop):
    if cfop.startswith("7") and cfop not in CFOP_EXPORTACAO:
        return "Operação exterior · conferir natureza e documentação"
    return CFOP_CONDICIONAL.get(cfop, "")


def classificar_item(row, mapa_regras, df_json, df_tipi, aliq_ibs, aliq_cbs, crt="3"):
    original = str(row['NCM']).strip()
    ncm = original.replace('.', '') if re.fullmatch(r'[0-9](?:[.]?[0-9]){7}', original) else original
    cfop = normalizar_cfop(row.get('CFOP')) or '0000'
    tipo_op = row.get('Tipo', 'SAIDA')

    # Carga Atual
    v_icms = float(row.get('vICMS', 0))
    v_pis = float(row.get('vPIS', 0))
    v_cofins = float(row.get('vCOFINS', 0))
    imposto_atual = v_icms + v_pis + v_cofins

    if re.match(r"^(?:CRT=)?1(?:\b|$)", str(crt)):
        return '', 'Conferir opção do Simples e operação (CRT=1)', 'SIMPLES NACIONAL', '', 'Regime Tributário', '✅ CRT=1', imposto_atual, 0.0, 0.0, 0.0

    if ncm != 'SEM_DETALHE' and not re.fullmatch(r'[0-9]{2,8}', ncm):
        return '', 'Conferir NCM', 'REVISAR', '', 'Cadastro', '⚠️ NCM inválida', imposto_atual, float('nan'), float('nan'), float('nan')

    # Base Padrão
    base_liquida = calcular_base_ibs_cbs(row)['base_calculo']
    ibs_padrao = base_liquida * aliq_ibs
    cbs_padrao = base_liquida * aliq_cbs
    v_ibs = ibs_padrao
    v_cbs = cbs_padrao

    validacao = "⚠️ NCM Ausente (TIPI)"
    if ncm == 'SEM_DETALHE': validacao = "ℹ️ SPED Perfil B"
    elif not df_tipi.empty:
        if ncm in df_tipi.index: validacao = "✅ NCM Válido"
        elif ncm[:4] in df_tipi.index: validacao = "⚠️ Posição encontrada, conferir NCM completa"

    # Variáveis Padrão
    cClassTrib = '000001'
    desc_final = 'Padrão - Tributação Integral'
    status_final = 'PADRAO'
    cst_final = '000'
    origem_final = "Regra Geral"
    v_ibs_final = ibs_padrao
    v_cbs_final = cbs_padrao

    # Passo 1: NCM
    anexo_encontrado = None

    if ncm in EXCECOES_LC214:
        origem_final = "Exceção LC 214: conferir o enquadramento da operação"
    else:
        for tamanho in range(len(ncm), 3, -1):
            candidato = mapa_regras.get(ncm[:tamanho])
            if candidato and not ncm.startswith(EXCLUSOES_ANEXOS.get(candidato, ())):
                anexo_encontrado = candidato
                break

    produto = unicodedata.normalize("NFKD", str(row.get("Produto", ""))).encode("ascii", "ignore").decode().lower()
    if anexo_encontrado == "ANEXO I":
        descricoes = {
            "19011010": r"formula.*infantil", "19011090": r"formula.*infantil",
            "21069090": r"formula.*(?:infantil|dietoterap)",
            "19059090": r"pao frances", "19012010": r"pao frances", "19012090": r"pao frances",
            "19019090": r"\bfarinha\b.*(?:aminoacid|acidemia|ciclo da ureia)",
        }
        padrao = descricoes.get(ncm)
        if padrao and not re.search(padrao, produto):
            anexo_encontrado = None
            origem_final = "LC 214, Anexo I: benefício depende da descrição e dos requisitos do produto"
    if not anexo_encontrado and ncm.startswith(("07", "08", "10", "12")) and ncm not in EXCECOES_LC214:
        origem_final = "LC 214, Anexo VII: verificar item, destinação e exceções aplicáveis"
    if anexo_encontrado == "ANEXO VIII" and ncm in {"38089419", "96190000"}:
        padrao = r"\bagua\s+sanitaria\b" if ncm == "38089419" else r"\bfraldas?\b"
        if not re.search(padrao, produto):
            anexo_encontrado = None
            origem_final = "LC 214, Anexo VIII: descrição e enquadramento do produto requerem conferência"
    if anexo_encontrado:
        regra = CONFIG_ANEXOS[anexo_encontrado]
        cClassTrib = regra['cClassTrib']
        desc_final = regra['Descricao']
        status_final = regra['Status']
        fator = regra.get("Reducao", 0.0)
        v_ibs_final = ibs_padrao * (1 - fator)
        v_cbs_final = cbs_padrao * (1 - fator)
        artigo = ARTIGOS_ANEXOS.get(anexo_encontrado)
        origem_final = f"LC 214, art. {artigo}, {anexo_encontrado} (estimativa por NCM)" if artigo else anexo_encontrado
        cst_final = obter_cst_final(cClassTrib, df_json)

    # Um CFOP pode abranger operações com tratamentos distintos.
    classificacao_regular = {
        'cClassTrib': cClassTrib,
        'descricao': desc_final,
        'status': status_final,
        'CST': cst_final,
        'origem': origem_final,
        'vIBS': v_ibs_final,
        'vCBS': v_cbs_final,
    }
    avaliacao_operacional = avaliar_operacao_nao_onerosa(row)

    if avaliacao_operacional["aplicavel"]:
        decisao = avaliacao_operacional
        if decisao["calcula"] is None:
            # Uma hipótese para revisão não é uma classificação nem um valor apurado.
            return ("", decisao["justificativa"], "REVISAR OPERAÇÃO", "", decisao["origem"],
                    validacao, imposto_atual, float("nan"), float("nan"), float("nan"))
        if not decisao["calcula"]:
            return (decisao["cClassTrib"], decisao["descricao"], decisao["status"], decisao["CST"],
                    decisao["origem"], validacao, imposto_atual, 0.0, 0.0, 0.0)
        desc_final = decisao["descricao"] or desc_final
        status_final = decisao["status"] or status_final
        origem_final = decisao["origem"] or origem_final
    elif condicao := condicao_cfop(cfop):
        return ("", condicao, "REVISAR OPERAÇÃO", "", f"CFOP {cfop}", validacao,
                imposto_atual, float("nan"), float("nan"), float("nan"))
    if cfop in CFOP_EXPORTACAO:
        return ("410004", "Exportação · conferir enquadramento e comprovação", "IMUNE (EXP)", "410",
                "Estimativa de exportação comum", validacao, imposto_atual, 0.0, 0.0, 0.0)

    # Entradas de ativo não usam a apropriação 1/48 do CIAP no IBS/CBS.
    if tipo_op == 'ENTRADA' and cfop in CFOPS_AQUISICAO_ATIVO:
        art_109 = _booleano_opcional(_valor_contexto(
            row, 'BemCapitalArt109', 'Bem Capital Art. 109'))
        if art_109 is True:
            return (
                '550018', 'Aquisição de bem de capital elegível ao art. 109',
                'SUSPENSÃO — BEM DE CAPITAL ART. 109', '550',
                'LC 214/2025, art. 109; cClassTrib 550018',
                validacao, imposto_atual, 0.0, 0.0, 0.0,
            )
        return (
            classificacao_regular['cClassTrib'],
            'Aquisição de ativo imobilizado — crédito integral conforme regras do IBS/CBS',
            'CRÉDITO INTEGRAL — NÃO É CIAP 1/48',
            classificacao_regular['CST'],
            'LC 214/2025, art. 108; classificação regular do fornecedor',
            validacao, imposto_atual,
            classificacao_regular['vIBS'] + classificacao_regular['vCBS'],
            classificacao_regular['vIBS'], classificacao_regular['vCBS'],
        )

    if tipo_op == 'ENTRADA' and cfop in CFOPS_USO_CONSUMO:
        return (
            classificacao_regular['cClassTrib'],
            'Aquisição para uso ou consumo',
            'CRÉDITO SUJEITO ÀS REGRAS GERAIS',
            classificacao_regular['CST'],
            'LC 214/2025 — regras gerais de creditamento',
            validacao, imposto_atual,
            classificacao_regular['vIBS'] + classificacao_regular['vCBS'],
            classificacao_regular['vIBS'], classificacao_regular['vCBS'],
        )

    if verificar_seletivo(ncm):
        return cClassTrib, desc_final + ' · verificar IS separadamente', 'ALERTA SELETIVO', cst_final, origem_final, validacao, imposto_atual, v_ibs_final+v_cbs_final, v_ibs_final, v_cbs_final

    imposto_futuro = v_ibs_final + v_cbs_final
    return cClassTrib, desc_final, status_final, cst_final, origem_final, validacao, imposto_atual, imposto_futuro, v_ibs_final, v_cbs_final

def extrair_nome_empresa_xml(tree, ns):
    root = tree.getroot()
    emit = root.find('.//ns:emit', ns)
    if emit is not None:
        xNome = emit.find('ns:xNome', ns)
        if xNome is not None: return xNome.text
    return "Empresa Desconhecida"

def calcular_split_payment(v_ibs, v_cbs, cst):
    cst = str(cst).strip()
    if cst in ['400', '410']: return 0.0, 0.0
    return v_ibs + v_cbs, 0.0

def contexto_emissao(valor):
    """Normaliza datas do XML e do SPED para o campo dataHoraEmissao da RTC."""
    if valor is None or pd.isna(valor) or not str(valor).strip():
        return None
    texto = str(valor).strip()
    if re.fullmatch(r"[0-9]{8}", texto):
        instante = datetime.strptime(texto, "%d%m%Y")
    elif re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", texto):
        instante = datetime.strptime(texto, "%d/%m/%Y")
    else:
        instante = datetime.fromisoformat(texto)
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=ZoneInfo("America/Sao_Paulo"))
    return instante.isoformat(timespec="seconds")


def verificar_obrigatoriedade_ibs_cbs(dh_emi, xml_cClass, xml_vIBS, xml_vCBS, *, grupo=None):
    """Checa a estrutura informada. A rejeição UB12-10 segue sem data geral em produção."""
    try:
        emissao = contexto_emissao(dh_emi)
    except (ValueError, TypeError):
        return "⚠️ Data Inválida"
    if not emissao:
        return "ℹ️ Data de emissão não informada"
    if emissao[:10] < "2026-01-01":
        return "🟢 Antes da Reforma"
    tem_codigo = xml_cClass is not None and not pd.isna(xml_cClass) and bool(str(xml_cClass).strip())
    if grupo is not None and not pd.isna(grupo) and not grupo:
        return "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável"
    if not tem_codigo:
        return "⚠️ Classificação IBS/CBS ausente" if grupo is not None and not pd.isna(grupo) and bool(grupo) else "⚠️ Grupo IBS/CBS ausente — verificar obrigação aplicável"
    return "✅ Grupo IBS/CBS informado"


def alerta_xml_item(row):
    return verificar_obrigatoriedade_ibs_cbs(
        row.get("dhEmi"), row.get("XML_cClass"), row.get("XML_vIBS"), row.get("XML_vCBS"),
        grupo=row.get("XML_grupo_IBSCBS"),
    )


# --- LEITURA DE XML (COM TAGS DA REFORMA) ---
def _nome_local_xml(elemento):
    return elemento.tag.split('}')[-1]


def _float_xml(elemento):
    if elemento is None:
        return 0.0
    try:
        return float(elemento.text or 0)
    except (ValueError, TypeError):
        logger.debug(
            "Tag %s com valor inválido: %r",
            _nome_local_xml(elemento), elemento.text,
        )
        return 0.0


def _filho_float_xml(elemento, caminho, ns):
    return _float_xml(elemento.find(caminho, ns)) if elemento is not None else 0.0


def _somar_tag_xml(elemento, nome_tag, mapa_pais=None, pais_ignorados=None):
    total = 0.0
    pais_ignorados = set(pais_ignorados or ())
    for filho in elemento.iter() if elemento is not None else ():
        if _nome_local_xml(filho) != nome_tag:
            continue
        if mapa_pais is not None:
            pai = mapa_pais.get(filho)
            if pai is not None and _nome_local_xml(pai) in pais_ignorados:
                continue
        total += _float_xml(filho)
    return total


def processar_xml_detalhado(tree, ns, tipo_op='SAIDA', *, pacote_schema=None):
    lista = []
    root = tree.getroot()
    infNFe = root if root.tag == f"{{{ns['ns']}}}infNFe" else root.find('.//ns:infNFe', ns)
    if infNFe is None:
        return []
    chave = infNFe.get("Id", "").removeprefix("NFe") or "N/A"
    ide = infNFe.find("ns:ide", ns)
    emitente = infNFe.find("ns:emit", ns)
    num_nfe = rtc_validacao.texto(ide, "n:nNF") or "N/A"
    dhEmi = rtc_validacao.texto(ide, "n:dhEmi") or rtc_validacao.texto(ide, "n:dEmi")
    modelo = rtc_validacao.texto(ide, "n:mod")
    ambiente = rtc_validacao.texto(ide, "n:tpAmb")
    crt_xml = rtc_validacao.texto(emitente, "n:CRT")
    fase = rtc_validacao.fase_producao(dhEmi) if ambiente == "1" else None

    natureza_operacao = rtc_validacao.texto(ide, "n:natOp") or ""
    informacao_complementar = rtc_validacao.texto(infNFe, "n:infAdic/n:infCpl") or ""
    informacao_fisco = rtc_validacao.texto(infNFe, "n:infAdic/n:infAdFisco") or ""
    cnpj_emitente = rtc_validacao.texto(emitente, "n:CNPJ") or ""
    cnpj_destinatario = rtc_validacao.texto(infNFe, "n:dest/n:CNPJ") or ""
    for det in infNFe.findall('ns:det', ns):
        prod = det.find('ns:prod', ns)
        if prod is None:
            raise ValueError("Item sem grupo prod")
        imposto = det.find('ns:imposto', ns)

        c_prod = prod.find('ns:cProd', ns).text
        ncm = prod.findtext('ns:NCM', '', ns) or ''
        xProd = prod.find('ns:xProd', ns).text
        cfop = prod.findtext('ns:CFOP', '', ns) or ''
        ind_soma_pis_st = any(
            _nome_local_xml(elem) == 'indSomaPISST'
            and str(elem.text or '').strip() == '1'
            for elem in det.iter()
        )
        ind_soma_cofins_st = any(
            _nome_local_xml(elem) == 'indSomaCOFINSST'
            and str(elem.text or '').strip() == '1'
            for elem in det.iter()
        )

        mapa_pais = {filho: pai for pai in det.iter() for filho in pai}
        tipo_item = tipo_op
        if tipo_op == 'AUTO':
            tipo_item = identificar_operacao_cfop(cfop)['tipo']
        valor = _filho_float_xml(prod, 'ns:vProd', ns)
        v_serv = _somar_tag_xml(det, 'vServ')
        v_frete = _filho_float_xml(prod, 'ns:vFrete', ns)
        v_seg = _filho_float_xml(prod, 'ns:vSeg', ns)
        v_desc = _filho_float_xml(prod, 'ns:vDesc', ns)
        v_outro = _filho_float_xml(prod, 'ns:vOutro', ns)
        inf_ad_prod = det.find('ns:infAdProd', ns)

        # Recompõe os campos exatamente como a validação UB16-10 da NF-e.
        v_icms = (
            _somar_tag_xml(imposto, 'vICMS')
            + _somar_tag_xml(imposto, 'vICMSSN')
        )
        v_pis = _somar_tag_xml(
            imposto, 'vPIS', mapa_pais,
            {'PISST'} if ind_soma_pis_st else (),
        )
        v_cofins = _somar_tag_xml(
            imposto, 'vCOFINS', mapa_pais,
            {'COFINSST'} if ind_soma_cofins_st else (),
        )
        v_ii = _somar_tag_xml(imposto, 'vII')
        v_icms_uf_dest = _somar_tag_xml(imposto, 'vICMSUFDest')
        v_fcp = _somar_tag_xml(imposto, 'vFCP')
        v_fcp_uf_dest = _somar_tag_xml(imposto, 'vFCPUFDest')
        v_icms_mono = _somar_tag_xml(imposto, 'vICMSMono')
        v_issqn = _somar_tag_xml(imposto, 'vISSQN')
        v_is = _somar_tag_xml(imposto, 'vIS')
        v_ipi = _somar_tag_xml(imposto, 'vIPI')
        v_icms_st = (
            _somar_tag_xml(imposto, 'vICMSST')
            + _somar_tag_xml(imposto, 'vICMSSTRet')
        )

        campos_rtc = rtc_validacao.campos_item(det, imposto, ide)
        lista.append({
            'Chave NFe': chave,
            'Cód. Produto': c_prod,
            'Emitente': rtc_validacao.texto(emitente, "n:xNome") or "",
            'CNPJ/CPF emitente': rtc_validacao.texto(emitente, "n:CNPJ") or rtc_validacao.texto(emitente, "n:CPF") or "",
            'tpNF': rtc_validacao.texto(ide, "n:tpNF"),
            'XML_tpRegimeIBSCBS': rtc_validacao.texto(emitente, "n:tpRegimeIBSCBS"),
            'XML_gPgtoVinc': infNFe.find("ns:gPgtoVinc", ns) is not None,
            'IPI declarado': rtc_validacao.numero(rtc_validacao.texto(imposto, "n:IPI/n:IPITrib/n:vIPI")),
            'Num NFe': num_nfe,
            'dhEmi': dhEmi,
            'Natureza Operacao': natureza_operacao,
            'Informacao Complementar NFe': informacao_complementar,
            'Informacao Adicional Fisco': informacao_fisco,
            'Informacao Adicional Item': inf_ad_prod.text if inf_ad_prod is not None else '',
            'CNPJ Emitente': cnpj_emitente,
            'CNPJ Destinatario': cnpj_destinatario,
            'MesmaTitularidade': mesma_titularidade_cnpj(cnpj_emitente, cnpj_destinatario),
            'Produto': xProd,
            'NCM': ncm,
            'CFOP': cfop,
            'Valor': valor,
            'vProd': valor,
            'vServ': v_serv,
            'vFrete': v_frete,
            'vSeg': v_seg,
            'vDesc': v_desc,
            'vOutro': v_outro,
            'vII': v_ii,
            'vICMS': v_icms,
            'vICMSUFDest': v_icms_uf_dest,
            'vFCP': v_fcp,
            'vFCPUFDest': v_fcp_uf_dest,
            'vICMSMono': v_icms_mono,
            'vISSQN': v_issqn,
            'vIS': v_is,
            'vIPI': v_ipi,
            'vICMSST': v_icms_st,
            'vPIS': v_pis,
            'vCOFINS': v_cofins,
            'XML_vBC': campos_rtc["XML_vBC_RTC"],
            'Item do DF-e': det.get("nItem"),
            'Modelo DF-e': modelo, 'Ambiente DF-e': ambiente, 'CRT XML': crt_xml,
            'Fase RTC em produção': fase,
            'Município IBS informado': rtc_validacao.texto(ide, "n:cMunFGIBS"),
            'Quantidade Comercial': rtc_validacao.texto(prod, "n:qCom"),
            'Unidade Comercial': rtc_validacao.texto(prod, "n:uCom"),
            **campos_rtc,
            'Tipo': tipo_item
        })
    totais = {}
    alertas = rtc_validacao.conferir_documento(infNFe, lista, dhEmi, modelo, ambiente, detalhes=totais)
    status_xsd, erro_xsd = rtc_validacao.conferir_schema_nfe(root, dhEmi, modelo, ambiente, pacote=pacote_schema)
    for item in lista:
        item.update(totais)
        item["Alertas RTC do DF-e"] = " | ".join(alertas)
        item["Validação XSD"] = status_xsd
        item["Detalhe XSD"] = erro_xsd
    return lista

# --- LEITOR SPED UNIVERSAL (FISCAL E CONTRIBUIÇÕES) ---
def processar_sped_geral(arquivo):
    vendas = []
    compras = []
    nome_empresa = "Empresa SPED"

    # Decodificação segura
    raw_content = arquivo.getvalue()
    try: conteudo = raw_content.decode('latin-1')
    except:
        try: conteudo = raw_content.decode('utf-8')
        except: conteudo = raw_content.decode('latin-1', errors='ignore')

    lines = conteudo.split('\n')
    mapa_produtos = {}

    # 1. VARREDURA INICIAL (CADASTRO 0200)
    # Funciona igual para SPED Fiscal (EFD ICMS/IPI) e Contribuições (EFD Contribuições)
    for linha in lines:
        if not linha.startswith('|'): continue
        campos = linha.split('|')
        reg = campos[1]

        if reg == '0000' and len(campos) > 6:
            nome_empresa = campos[6] # Razão Social costuma ser o campo 6 em ambos

        elif reg == '0200' and len(campos) > 8:
            # |0200|COD_ITEM|DESCR_ITEM|...|NCM|...
            # Index: 0='', 1='0200', 2=COD, 3=DESCR, ..., 8=NCM (na maioria dos layouts)
            cod = campos[2]
            desc = campos[3]
            # No SPED Fiscal e Contribuições, NCM costuma ser campo 8
            ncm = campos[8] if len(campos) > 8 else ""
            mapa_produtos[cod] = {'NCM': ncm, 'Produto': desc}

    # 2. VARREDURA DE MOVIMENTO (C100/C170)
    nota_atual = None
    buffer_itens = []

    def fechar_nota(nota, itens):
        if not nota: return
        # Salva itens acumulados
        if nota['Tipo'] == 'SAIDA': vendas.extend(itens)
        else: compras.extend(itens)

    for linha in lines:
        if not linha.startswith('|'): continue
        campos = linha.split('|')
        reg = campos[1]

        if reg == 'C100':
            fechar_nota(nota_atual, buffer_itens)
            nota_atual = None
            buffer_itens = []

            # C100 é comum a ambos, mas campos variam ligeiramente.
            # O que importa: IND_OPER (Entrada/Saída), NUM_DOC (Número), CHV_NFE (Chave)
            # EFD Fiscal: IND_OPER=2, NUM_DOC=8, CHV_NFE=9
            # EFD Contrib: IND_OPER=2, NUM_DOC=8, CHV_NFE=9 (Geralmente compatível)
            if len(campos) > 9:
                ind_oper = campos[2] # 0=Entrada, 1=Saída
                num_nfe = campos[8]
                chave = campos[9] if len(campos) > 9 and len(campos[9]) == 44 else f"DOC_{num_nfe}"

                # Filtra apenas notas regulares (COD_SIT = 00) se o campo existir
                # No SPED Contribuições, COD_SIT é campo 6 também.
                cod_sit = campos[6]
                if cod_sit in ['00', '01', '06']:
                    nota_atual = {
                        'Tipo': 'SAIDA' if ind_oper == '1' else 'ENTRADA',
                        'Chave': chave,
                        'Num NFe': num_nfe,
                        'dhEmi': campos[10] if len(campos) > 10 else None,
                        'Modelo DF-e': campos[5],
                    }

        elif nota_atual and reg == 'C170':
            # Itens da Nota
            # SPED Fiscal: COD_ITEM=3, CFOP=11, VL_ITEM=7
            # SPED Contrib: COD_ITEM=3, CFOP= (Não tem no C170, herda da nota ou C170 fiscal), VL_ITEM=7
            # *ATENÇÃO*: EFD Contribuições NÃO TEM campo CFOP no C170 padrão.
            # Mas vamos tentar pegar o básico.
            if len(campos) > 7:
                cod_item = campos[3]
                dados = mapa_produtos.get(cod_item, {'NCM': '', 'Produto': f'Item {cod_item}'})

                valor = to_float(campos[7])
                cfop = '0000' # Default se não achar

                # Tenta achar CFOP (Campo 11 no Fiscal)
                if len(campos) > 11 and len(campos[11]) == 4:
                    cfop = campos[11]

                # Tenta pegar tributos se for layout Fiscal (ICMS campo 15)
                v_icms = to_float(campos[15]) if len(campos) > 15 else 0.0

                # No Contribuições, PIS/COFINS estão lá pelo campo 25/30+
                # Vamos simplificar: SPED geralmente serve para pegar a lista de ITENS vendidos.
                # A auditoria vai recalcular em cima do NCM.

                buffer_itens.append({
                    'Cód. Produto': cod_item,
                    'Item do DF-e': campos[2].lstrip("0") or "0",
                    'Chave NFe': nota_atual['Chave'],
                    'Num NFe': nota_atual['Num NFe'],
                    'dhEmi': nota_atual['dhEmi'],
                    'Modelo DF-e': nota_atual['Modelo DF-e'],
                    'NCM': dados['NCM'],
                    'Produto': dados['Produto'],
                    'CFOP': cfop,
                    'Valor': valor,
                    'vICMS': v_icms, 'vPIS': 0.0, 'vCOFINS': 0.0,
                    'Tipo': nota_atual['Tipo']
                })

    fechar_nota(nota_atual, buffer_itens)
    return nome_empresa, vendas, compras

# --- PROCESSADOR DE ZIP XML (MANTIDO) ---
def processar_zip_xml(zip_file, ns, tipo_op='SAIDA', erros=None, *, pacote_schema=None):
    lista_final = []
    with zipfile.ZipFile(zip_file) as z:
        for filename in z.namelist():
            if filename.lower().endswith('.xml'):
                try:
                    with z.open(filename) as f:
                        tree = parse_xml_seguro(f, forbid_dtd=True)
                        itens = processar_xml_detalhado(tree, ns, tipo_op, pacote_schema=pacote_schema)
                        lista_final.extend(itens)
                except (ET.ParseError, DefusedXmlException, AttributeError, TypeError, ValueError) as exc:
                    if erros is not None:
                        erros.append(f"{filename}: {exc}")
    return lista_final

# --- CLIENTE DA API RTC ---
def ler_credenciais():
    client_id = os.getenv("RTC_CLIENT_ID")
    client_secret = os.getenv("RTC_CLIENT_SECRET")
    if client_id and client_secret:
        return client_id, client_secret

    caminhos = []
    try:
        home_dir = str(Path.home())
        caminhos.append(os.path.join(home_dir, "Downloads", "calculadora", "chave_api.txt"))
        caminhos.append(os.path.join(home_dir, "Downloads", "chave_api.txt"))
    except RuntimeError:
        pass

    client_id = None
    client_secret = None

    for caminho in caminhos:
        if os.path.exists(caminho):
            try:
                with open(caminho, 'r', encoding='utf-8') as f:
                    linhas = [l.strip() for l in f.readlines() if l.strip()]

                # Lê formato com = ou empilhado
                for i, linha in enumerate(linhas):
                    if '=' in linha:
                        k, v = linha.split('=', 1)
                        if 'client id' in k.lower(): client_id = v.strip()
                        elif 'client secret' in k.lower(): client_secret = v.strip()
                    else:
                        if 'Client ID' in linha and i + 1 < len(linhas):
                            client_id = linhas[i+1].strip()
                        elif 'Client Secret' in linha and i + 1 < len(linhas):
                            client_secret = linhas[i+1].strip()

                if client_id and client_secret:
                    return client_id, client_secret
            except (OSError, ValueError, IndexError) as e:
                logger.warning("Erro ao ler credenciais em %s: %s", caminho, e)

    try:
        if "RTC_CLIENT_ID" in st.session_state and "RTC_CLIENT_SECRET" in st.session_state:
            cid = st.session_state["RTC_CLIENT_ID"]
            csec = st.session_state["RTC_CLIENT_SECRET"]
            if cid and csec:
                return cid, csec
    except (AttributeError, KeyError, RuntimeError) as exc:
        logger.warning("Falha ao obter credenciais de st.session_state: %s", exc)

    return None, None

@st.cache_data(ttl=3000)
def obter_token_receita(client_id, client_secret):
    url_token = "https://consumo.tributos.gov.br/api/oauth/token"
    try:
        response = requests.post(
            url_token,
            data={"grant_type": "client_credentials"},
            auth=requests.auth.HTTPBasicAuth(client_id, client_secret),
            timeout=10
        )
        response.raise_for_status()
        return response.json().get("access_token")
    except requests.exceptions.RequestException as e:
        logger.warning("Erro de rede ao obter token: %s", e)
        if e.response is not None:
            logger.warning("Detalhe do erro do token: %s", e.response.text)
        return None
    except (ValueError, KeyError, TypeError) as e:
        logger.warning("Erro ao parsear JSON do token: %s", e)
        return None

def validar_url_api_rtc(url_api):
    parsed = urlparse(str(url_api).strip())
    # Permitir a API oficial ou a API local
    if parsed.hostname in ["localhost", "127.0.0.1"]:
        return (
            parsed.scheme == "http"
            and not parsed.username
            and not parsed.password
        )
    return (
        parsed.scheme == "https"
        and parsed.hostname in HOSTS_API_RTC_PERMITIDOS
        and parsed.path.startswith("/servico/calcular-tributos-consumo/api/")
        and not parsed.username
        and not parsed.password
    )


@st.cache_data(ttl=3600, show_spinner=False)
def consultar_vinculo_ncm_rtc(url, ncm, cclass, dia, versao_api):
    return _ler_vinculo_rtc(url, ncm, cclass, dia)


def _ler_vinculo_rtc(url, ncm, cclass, dia):
    params = {"ncm": ncm, "cClassTrib": cclass, "dataOcorrenciaFatoGerador": dia}
    resposta = requests.get(url, params=params, timeout=8, allow_redirects=False)
    resposta.raise_for_status()
    if "text/html" in str(resposta.headers.get("Content-Type", "")).lower() or resposta.is_redirect is True:
        raise requests.ConnectionError("Serviço de aplicabilidade indisponível")
    dados = resposta.json()
    if not isinstance(dados, dict) or any(dados.get(campo) != valor for campo, valor in params.items()):
        raise ValueError("A resposta da validação de NCM diverge dos dados enviados.")
    if type(dados.get("valido")) is not bool:
        raise ValueError("A resposta da validação de NCM não informou a aplicabilidade.")
    return dados["valido"]


def conferir_vinculos_ncm_rtc(df, url_api, versao_api=None):
    """Confere o vínculo NCM e cClassTrib na data, preservando a ordem dos itens."""
    if not url_api or not validar_url_api_rtc(url_api):
        return ["Sem consulta"] * len(df)
    consultas = []
    for _, row in df.iterrows():
        ncm = str(row.get("NCM", "")).strip()
        if re.fullmatch(r"[0-9]{4}[.][0-9]{2}[.][0-9]{2}", ncm):
            ncm = ncm.replace(".", "")
        cclass = str(row.get("XML_cClass", "")).strip()
        dia = rtc_validacao.data_emissao(row.get("dhEmi"))
        if dia and ncm != "00000000" and re.fullmatch(r"[0-9]{8}", ncm) and re.fullmatch(r"[0-9]{6}", cclass):
            consultas.append((ncm, cclass, dia.isoformat()))
        else:
            consultas.append(None)

    distintos = dict.fromkeys(chave for chave in consultas if chave is not None)
    if distintos:
        base = url_api.rsplit("/calculadora/", 1)[0]
        url = f"{base}/calculadora/dados-abertos/classificacoes-tributarias/ncm-aplicavel"

        def conferir(chave):
            try:
                valido = consultar_vinculo_ncm_rtc(url, *chave, versao_api)
            except (requests.RequestException, ValueError) as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                geral = (isinstance(exc, (requests.ConnectionError, requests.Timeout))
                         or status in (401, 403, 429) or isinstance(status, int) and status >= 500)
                return "Consulta indisponível", geral
            return ("Compatível" if valido else "Incompatível"), False

        chaves = list(distintos)
        distintos = dict.fromkeys(chaves, "Consulta indisponível")
        # Uma primeira consulta limita o impacto de indisponibilidade em lotes grandes.
        with ThreadPoolExecutor(max_workers=4) as executor:
            inicio = 0
            while inicio < len(chaves):
                lote = chaves[inicio:inicio + (4 if inicio else 1)]
                parar = False
                for chave, (resultado, indisponivel) in zip(lote, executor.map(conferir, lote), strict=True):
                    distintos[chave] = resultado
                    parar |= indisponivel
                if parar:
                    logger.warning("RTC indisponível. Consultas de aplicabilidade restantes suspensas neste lote.")
                    break
                inicio += len(lote)
    return [distintos.get(chave, "Dados insuficientes") for chave in consultas]


@st.cache_data(ttl=60, show_spinner=False)
def status_calculadora_local():
    base = URL_API_RTC_LOCAL.rsplit("/calculadora/", 1)[0]
    # A consulta de atualização pode falhar mesmo com o módulo offline ativo.
    for rota, chave in (("/versao/status", "versaoDbLocal"),
                        ("/calculadora/dados-abertos/versao", "versaoApp")):
        try:
            resposta = requests.get(base + rota, timeout=2, allow_redirects=False)
            if resposta.status_code == 200:
                dados = resposta.json()
                if isinstance(dados, dict) and isinstance(dados.get(chave), str) and dados[chave].strip():
                    return dados
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Status RTC local indisponível (%s)", type(exc).__name__)
            if isinstance(exc, requests.ConnectionError):
                break
    return {}


@st.cache_data(ttl=60, show_spinner=False)
def testar_dados_abertos_rtc():
    """Testa o contrato com o exemplo público, sem dados do usuário ou cache de vínculos."""
    base = URL_API_RTC_OFICIAL.rsplit("/calculadora/", 1)[0]
    url = base + "/calculadora/dados-abertos/classificacoes-tributarias/ncm-aplicavel"
    try:
        _ler_vinculo_rtc(url, "09024000", "000001", "2026-01-01")
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Teste de dados abertos RTC indisponível (%s)", type(exc).__name__)
        return False
    return True


@st.cache_data(ttl=60, show_spinner=False)
def conferir_amostra_local_rtc(versao):
    """Controle histórico do regime regular, sem enviar itens do usuário."""
    emissao = "2026-12-10T12:00:00-03:00"
    payload = {
        "id": "teste-nascel", "versao": "1.0.0", "municipio": 4314902, "uf": "RS",
        "dhFatoGerador": emissao, "dataHoraEmissao": emissao,
        "itens": [{"numero": 1, "ncm": "85171300", "cfop": "5102", "quantidade": 1,
                   "unidade": "UN", "cst": "000", "cClassTrib": "000001", "baseCalculo": 100.0}]
    }
    try:
        resposta = requests.post(URL_API_RTC_LOCAL, json=payload, timeout=5, allow_redirects=False)
        dados = _ler_calculo_rtc(resposta)
        return list(interpretar_resposta_rtc(dados)) == [(1, "000001", 0.10, 0.90)]
    except (requests.RequestException, ValueError, TypeError, AttributeError) as exc:
        logger.warning("Controle da Calculadora local falhou (%s)", type(exc).__name__)
        return False


def _ler_calculo_rtc(response):
    response.raise_for_status()
    if getattr(response, "is_redirect", False) is True or "text/html" in str(getattr(response, "headers", {}).get("Content-Type", "")).lower():
        raise ValueError("Calculadora indisponível. A resposta não contém um cálculo RTC.")
    dados = response.json()
    if not isinstance(dados, dict):
        raise ValueError("Formato inesperado da Calculadora RTC.")
    return dados


def interpretar_resposta_rtc(data):
    """Lê os valores efetivos do ROC e mantém compatibilidade com o formato anterior."""
    for item in data.get("objetos", []):
        grupo = item.get("tribCalc", {}).get("IBSCBS") or {}
        regular = grupo.get("gIBSCBS") or {}
        mono = grupo.get("gIBSCBSMono") or {}
        if regular:
            ibs, cbs = regular.get("vIBS"), (regular.get("gCBS") or {}).get("vCBS")
        elif mono:
            ibs, cbs = mono.get("vTotIBSMonoItem"), mono.get("vTotCBSMonoItem")
        elif grupo.get("CST") in {"400", "410"}:
            ibs, cbs = 0, 0
        else:
            continue
        valores = [rtc_validacao.numero(valor) for valor in (ibs, cbs)]
        codigo = grupo.get("cClassTrib")
        if codigo and None not in valores:
            yield item.get("nObj"), codigo, float(valores[0]), float(valores[1])

    for item in data.get("itens", []):
        regular = item.get("tributacaoRegular") or {}
        codigo = item.get("cClassTrib") or regular.get("cClassTrib")
        ibs = rtc_validacao.numero(regular.get("valorIbs"))
        cbs = rtc_validacao.numero(regular.get("valorCbs"))
        if codigo and ibs is not None and cbs is not None:
            yield item.get("numero"), codigo, float(ibs), float(cbs)


def simular_calculadora_rtc(ncm, cfop, valor, url_api=URL_API_RTC_OFICIAL,
                            municipio=4314902, uf="RS"):
    """
    Faz uma chamada HTTP para a Calculadora Online RTC da Receita Federal.

    Args:
        ncm: Código NCM do produto.
        cfop: CFOP da operação.
        valor: Base de cálculo.
        url_api: URL da API RTC (apenas domínios autorizados).
        municipio: Código IBGE do município de destino (Fix #7).
        uf: UF do município de destino (Fix #7).
    """
    if not validar_url_api_rtc(url_api):
        return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: URL da API não autorizada."}

    parsed = urlparse(url_api)
    is_local = parsed.hostname in ["localhost", "127.0.0.1"]

    headers = {'Content-Type': 'application/json'}

    if not is_local and parsed.path != urlparse(URL_API_RTC_OFICIAL).path:
        client_id, client_secret = ler_credenciais()
        if not client_id or not client_secret:
            return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Credenciais (Client ID/Secret) não encontradas no arquivo txt."}

        token = obter_token_receita(client_id, client_secret)
        if not token:
            return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Falha na Autenticação (OAuth Token não gerado)."}

        headers['Authorization'] = f"Bearer {token}"
    emissao = datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(timespec="seconds")
    payload = {
        "id": "app-auditor",
        "versao": "1.0.0",
        "dhFatoGerador": emissao,
        "dataHoraEmissao": emissao,
        # Fix #7: municipio e uf agora são parâmetros configuráveis
        "municipio": municipio,
        "uf": uf,
        "itens": [
            {
                "numero": 1,
                "ncm": str(ncm).replace('.', '').strip(),
                "cfop": str(cfop).replace('.', '').strip(),
                "quantidade": 1,
                "unidade": "UN",
                "cst": "000",
                "cClassTrib": "000001",
                "baseCalculo": float(valor) if pd.notna(valor) else 0.0
            }
        ]
    }

    try:
        response = requests.post(url_api, json=payload, headers=headers, timeout=10, allow_redirects=False)
        data = _ler_calculo_rtc(response)

        for _, c_class, v_ibs, v_cbs in interpretar_resposta_rtc(data):
            return {
                "cClassTrib_API": c_class,
                "vIBS_API": v_ibs,
                "vCBS_API": v_cbs,
                "Status_API": "✅ Sucesso",
            }
        return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "⚠️ Sem Itens"}

    except requests.exceptions.ConnectionError as err:
        logger.warning("Conexão falhou ao chamar simular_calculadora_rtc: %s", err)
        return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Falha de Conexão à Internet ou URL Indisponível"}
    except requests.exceptions.Timeout as err:
        logger.warning("Timeout ao chamar simular_calculadora_rtc: %s", err)
        return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Timeout - A Receita não respondeu"}
    except requests.exceptions.HTTPError as err:
        status_code = err.response.status_code if err.response is not None else "unknown"
        logger.warning("HTTPError %s ao chamar simular_calculadora_rtc: %s", status_code, err)
        return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": f"❌ Erro HTTP: {status_code}"}
    except (ValueError, KeyError, TypeError) as err:
        logger.warning("Erro de parse/tipo ao chamar simular_calculadora_rtc: %s", err)
        return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": f"❌ Erro de Parse: {str(err)}"}


async def simular_calculadora_rtc_lote(itens: list, url_api: str = URL_API_RTC_OFICIAL,
                                        municipio: int = 4314902, uf: str = "RS") -> list[dict]:
    """
    Processa uma lista de itens em lotes e de forma assíncrona.
    Cada item deve ser um dicionário com: 'ncm', 'cfop', 'valor'.
    """
    import asyncio
    if not itens:
        return []

    if not validar_url_api_rtc(url_api):
        err_msg = "❌ Erro: URL da API não autorizada."
        return [{"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": err_msg} for _ in itens]

    parsed = urlparse(url_api)
    is_local = parsed.hostname in ["localhost", "127.0.0.1"]

    headers = {'Content-Type': 'application/json'}

    if not is_local and parsed.path != urlparse(URL_API_RTC_OFICIAL).path:
        client_id, client_secret = ler_credenciais()
        if not client_id or not client_secret:
            err_msg = "❌ Erro: Credenciais (Client ID/Secret) não encontradas no arquivo txt."
            return [{"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": err_msg} for _ in itens]

        token = await asyncio.to_thread(obter_token_receita, client_id, client_secret)
        if not token:
            err_msg = "❌ Erro: Falha na Autenticação (OAuth Token não gerado)."
            return [{"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": err_msg} for _ in itens]

        headers['Authorization'] = f"Bearer {token}"

    tamanho_lote = 100
    grupos = {}
    resultados_finais = [None] * len(itens)
    for indice, item in enumerate(itens):
        try:
            emissao = contexto_emissao(item.get("dataHoraEmissao")) or datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(timespec="seconds")
            destino = (emissao, int(item.get("municipio", municipio)), str(item.get("uf", uf)))
        except (ValueError, TypeError) as exc:
            logger.warning("Contexto inválido no item %s: %s", indice + 1, exc)
            resultados_finais[indice] = {
                "cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0,
                "Status_API": "❌ Erro: contexto de emissão inválido",
            }
            continue
        grupos.setdefault(destino, []).append((indice, item))

    async def processar_sub_lote(sub_lote, contexto):
        emissao, municipio_lote, uf_lote = contexto
        itens_validos = []
        erros_itens = {}
        for idx, item in sub_lote:
            num = idx + 1
            try:
                nominais = item.get("aliquotasNominais")
                if not is_local and date.fromisoformat(emissao[:10]) >= INICIO_ALIQUOTAS_NOMINAIS_RTC and not nominais:
                    raise ValueError("A Receita exige as alíquotas nominais de CBS, IBS estadual e IBS municipal a partir de 2027")
                val_raw = item.get('base_calculo', item.get('valor'))
                if val_raw is None:
                    raise ValueError("Valor is None")
                val_str = str(val_raw).strip()
                if ',' in val_str and '.' in val_str:
                    if val_str.rfind(',') > val_str.rfind('.'):
                        val_str = val_str.replace('.', '')
                val_str = val_str.replace(',', '.')
                val_float = float(val_str)
                entrada = {
                    "numero": num,
                    "ncm": str(item.get('ncm', '')).replace('.', '').strip(),
                    "cfop": str(item.get('cfop', '')).replace('.', '').strip(),
                    "quantidade": item.get("quantidade", 1),
                    "unidade": item.get("unidade", "UN"),
                    "cst": item.get("cst", "000"),
                    "cClassTrib": item.get("cClassTrib", "000001"),
                    "baseCalculo": val_float,
                }
                if nominais and date.fromisoformat(emissao[:10]) >= INICIO_ALIQUOTAS_NOMINAIS_RTC:
                    entrada["aliquotasNominais"] = nominais
                for grupo in ("tributacaoRegular", "impostoSeletivo"):
                    if grupo in item:
                        entrada[grupo] = item[grupo]
                itens_validos.append(entrada)
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as e:
                logger.warning("Item RTC inválido %s: %s", num, e)
                erros_itens[num] = {
                    "cClassTrib_API": "",
                    "vIBS_API": 0.0,
                    "vCBS_API": 0.0,
                    "Status_API": f"❌ Erro de Parse: {str(e)}"
                }
        resultados_map = {}
        if itens_validos:
            payload = {
                "id": "app-auditor",
                "versao": "1.0.0",
                "dhFatoGerador": emissao,
                "dataHoraEmissao": emissao,
                "municipio": municipio_lote,
                "uf": uf_lote,
                "itens": itens_validos
            }
            def fazer_post():
                return requests.post(url_api, json=payload, headers=headers, timeout=10, allow_redirects=False)
            try:
                response = await asyncio.to_thread(fazer_post)
                data = _ler_calculo_rtc(response)
                for num, c_class, v_ibs, v_cbs in interpretar_resposta_rtc(data):
                    if num is not None:
                        resultados_map[num] = {
                            "cClassTrib_API": c_class,
                            "vIBS_API": v_ibs,
                            "vCBS_API": v_cbs,
                            "Status_API": "✅ Sucesso",
                        }
            except requests.exceptions.ConnectionError as err:
                logger.warning("Conexão falhou ao chamar simular_calculadora_rtc_lote: %s", err)
                err_dict = {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Falha de Conexão à Internet ou URL Indisponível"}
                resultados_map = {item_val["numero"]: err_dict for item_val in itens_validos}
            except requests.exceptions.Timeout as err:
                logger.warning("Timeout ao chamar simular_calculadora_rtc_lote: %s", err)
                err_dict = {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Timeout - A Receita não respondeu"}
                resultados_map = {item_val["numero"]: err_dict for item_val in itens_validos}
            except requests.exceptions.HTTPError as err:
                status_code = err.response.status_code if err.response is not None else "unknown"
                logger.warning("HTTPError %s ao chamar simular_calculadora_rtc_lote: %s", status_code, err)
                status = f"❌ Erro HTTP: {status_code}"
                if status_code == 422:
                    try:
                        tipo = err.response.json().get("type", "")
                        if tipo.endswith("/aliquotas-nominais-nao-informadas"):
                            status = "❌ A Calculadora exige as alíquotas nominais de CBS, IBS estadual e IBS municipal"
                    except (ValueError, AttributeError):
                        pass
                err_dict = {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": status}
                resultados_map = {item_val["numero"]: err_dict for item_val in itens_validos}
            except (ValueError, KeyError, TypeError) as err:
                logger.warning("Erro de parse/tipo ao chamar simular_calculadora_rtc_lote: %s", err)
                err_dict = {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": f"❌ Erro de Parse: {str(err)}"}
                resultados_map = {item_val["numero"]: err_dict for item_val in itens_validos}
        res_sub = []
        for idx, _ in sub_lote:
            num = idx + 1
            if num in erros_itens:
                res_sub.append(erros_itens[num])
            elif num in resultados_map:
                res_sub.append(resultados_map[num])
            else:
                res_sub.append({"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "⚠️ Sem Itens"})
        return res_sub

    blocos = [
        (contexto, grupo[inicio:inicio + tamanho_lote])
        for contexto, grupo in grupos.items()
        for inicio in range(0, len(grupo), tamanho_lote)
    ]
    # Limita as chamadas simultâneas quando o arquivo contém muitas datas.
    for inicio in range(0, len(blocos), 4):
        janela = blocos[inicio:inicio + 4]
        respostas = await asyncio.gather(*(processar_sub_lote(bloco, contexto) for contexto, bloco in janela))
        for (_, bloco), respostas_bloco in zip(janela, respostas, strict=True):
            for (indice, _), resposta in zip(bloco, respostas_bloco, strict=True):
                resultados_finais[indice] = resposta
    return resultados_finais


def inicializar_cache_db():
    import sqlite3
    conn = sqlite3.connect("rtc_cache.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS api_cache_contexto (
            chave TEXT PRIMARY KEY,
            cclass_trib TEXT,
            v_ibs REAL,
            v_cbs REAL,
            status_api TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def classificar_itens_lote(df: pd.DataFrame, mapa_regras: dict, df_json: pd.DataFrame, df_tipi: pd.DataFrame,
                           aliq_ibs: float, aliq_cbs: float, crt: str, municipio: int, uf: str,
                           url_api: str | None = URL_API_RTC_OFICIAL, versao_api: str | None = None,
                           aliquotas_nominais: tuple[AliquotasNominaisRTC, ...] | None = None,
                           *, personalizado=False, semestre_hibrido=None) -> pd.DataFrame:
    """
    Processa um DataFrame de itens em lote, consultando o cache local SQLite e,
    para os itens faltantes, a API RTC de forma assíncrona.
    """
    import sqlite3
    import asyncio

    if df.empty:
        return df

    if url_api:
        inicializar_cache_db()
        conn = sqlite3.connect("rtc_cache.db")
        cursor = conn.cursor()

    resultados = []
    itens_para_api = []
    chaves_para_api = []
    lote_pendente = {}
    versao_tabela = hashlib.sha256(df_json.to_json(orient="split").encode()).hexdigest()
    emissao_simulada = datetime.now(ZoneInfo("America/Sao_Paulo")).replace(
        hour=12, minute=0, second=0, microsecond=0
    ).isoformat()
    aliquotas_por_municipio = {}
    for regra in aliquotas_nominais or ():
        aliquotas_por_municipio.setdefault(regra.municipio, []).append(regra)

    for idx, row in df.iterrows():
        crt_xml = str(row.get("CRT XML", ""))
        crt_item = crt_xml if crt_xml in ("1", "2", "3", "4") else str(crt)
        try:
            emissao = contexto_emissao(row.get("dhEmi"))
        except (ValueError, TypeError) as erro:
            logging.warning("Emissão inválida na linha %s: %s", idx, erro)
            emissao = None
        dia = date.fromisoformat(emissao[:10]) if emissao else None
        municipio_xml = str(row.get("Município IBS informado", ""))
        uf_xml = UF_POR_IBGE.get(municipio_xml[:2]) if re.fullmatch(r"[0-9]{7}", municipio_xml) else None
        destino = int(municipio_xml) if uf_xml else int(municipio)
        regra = next((r for r in aliquotas_por_municipio.get(destino, ())
                      if dia and r.inicio <= dia <= r.fim), None)
        chave_emitente = str(row.get("Chave NFe", "")).removeprefix("NFe")
        hibrido = bool(re.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", chave_emitente)
                       and crt_item == "1" and row.get("Tipo") == "SAIDA" and dia
                       and dia.year >= 2027 and semestre_hibrido
                       and semestre_hibrido == (dia.year, 1 if dia.month <= 6 else 2,
                                               chave_emitente[6:20]))
        regular = crt_item == "3" or hibrido
        pendencia = ""
        taxas = (aliq_ibs, aliq_cbs)
        criterio = "Cenário personalizado" if personalizado else "Referência de teste 2026"
        if not dia and (str(row.get("Modelo DF-e", "")) in ("55", "65") or "dhEmi" in row):
            pendencia = "Emissão ausente ou inválida"
        elif crt_item == "1" and not hibrido:
            criterio = "Simples sem opção regular confirmada"
            if dia and dia.year >= 2027:
                pendencia = "Conferir regime do emitente e apuração no DAS"
        elif dia and dia >= INICIO_ALIQUOTAS_NOMINAIS_RTC:
            if regra:
                taxas = (float(regra.ibs_estadual + regra.ibs_municipal) / 100, float(regra.cbs) / 100)
                criterio = "Vigência cadastrada"
            elif not personalizado:
                pendencia = "Sem alíquotas nominais vigentes para a data e o município"
        elif dia and dia.year < 2026 and not personalizado:
            criterio = "Projeção histórica com taxas de teste 2026"
        cClassTrib, desc, status, cst, origem, val_tipi, imposto_atual, imposto_futuro, v_ibs, v_cbs = classificar_item(
            row, mapa_regras, df_json, df_tipi, *taxas, "3" if hibrido else crt_item
        )

        if status == "REVISAR OPERAÇÃO":
            pendencia = " · ".join(filter(None, (pendencia, desc)))
        alerta = alerta_xml_item(row)

        split_retido, _ = calcular_split_payment(v_ibs, v_cbs, cst)
        recolher_destino = imposto_futuro - split_retido

        res_item = {
            'cClassTrib': cClassTrib, 'DescRegra': desc, 'Status': status, 'Novo CST': cst,
            'Origem Legal': origem, 'Fonte Classificação': "Offline (JSON Local)", 'Validação TIPI': val_tipi,
            'Carga Atual': imposto_atual, 'Carga Projetada': imposto_futuro,
            'vIBS': v_ibs, 'vCBS': v_cbs,
            'Split simulado': split_retido, 'Saldo após split simulado': recolher_destino,
            'Alerta Obrigatoriedade': alerta, 'CRT avaliado': crt_item,
            'Condições legais a conferir': condicoes_legais_rtc(row['NCM'])
        }

        res_item["Cálculo RTC habilitado"] = bool(url_api)
        res_item["Critério local"] = pendencia or criterio
        res_item["Regime IBS/CBS"] = "Simples com opção regular confirmada" if hibrido else f"CRT {crt_item}"
        res_item["Data usada no cálculo RTC"] = emissao
        res_item["Município usado no cálculo RTC"] = destino
        res_item["Origem do município consultado"] = "cMunFGIBS do XML" if uf_xml else "Destino configurado"
        if regra and regular:
            res_item.update({
                "CBS nominal (%)": float(regra.cbs),
                "IBS estadual nominal (%)": float(regra.ibs_estadual),
                "IBS municipal nominal (%)": float(regra.ibs_municipal),
                "Referência das alíquotas nominais": regra.referencia,
                "Início da vigência das alíquotas": regra.inicio.isoformat(),
                "Fim da vigência das alíquotas": regra.fim.isoformat(),
            })
        if pendencia:
            res_item["Situação da consulta RTC"] = pendencia
            for campo in ("vIBS", "vCBS", "Carga Projetada", "Split simulado", "Saldo após split simulado"):
                res_item[campo] = float("nan")
        info = calcular_base_ibs_cbs(row)
        decisao = avaliar_calculo_ibs_cbs(row.get("CFOP"), cst, "3" if hibrido else crt_item, contexto=row)
        tratamento = {True: "CALCULAR IBS/CBS", False: "NÃO CALCULAR IBS/CBS", None: "REVISÃO FISCAL OBRIGATÓRIA"}
        res_item.update({
            "Tratamento IBS/CBS": tratamento[decisao["calcula"]],
            "Decisão de cálculo": decisao["calcula"],
            "Requer Revisão Fiscal": decisao["requer_revisao"],
            "Motivo Fiscal": decisao["motivo"],
            "Base IBS/CBS Sistema": info["base_calculo"],
            "Hipótese para revisão": (avaliar_operacao_nao_onerosa(row).get("cClassTrib")
                                      if decisao["requer_revisao"] else None),
            "Base IBS/CBS XML": row.get("XML_vBC_RTC", row.get("XML_vBC")),
            "Adições à Base": info["total_adicoes"], "Exclusões da Base": info["total_exclusoes"],
            "Composição da Base": info["composicao"], "Fundamento da Base": info["fundamento"],
        })
        cfop = normalizar_cfop(row.get("CFOP"))
        if regular and (decisao["calcula"] is None or
                        (cfop in (CFOPS_NAO_ONEROSOS | CFOPS_OUTRAS_OPERACOES) and not decisao["calcula"])):
            res_item["Fonte Classificação"] = ("Regra operacional condicionada" if decisao["requer_revisao"]
                                               else "Regra operacional comprovada")
            resultados.append(res_item)
            continue
        if not url_api or not regular or (pendencia and not dia):
            resultados.append(res_item)
            continue
        base_xml = rtc_validacao.numero(row.get("XML_vBC_RTC"))
        codigo_xml = str(row.get("XML_cClass") or "")
        cst_xml = str(row.get("XML_CST_RTC") or "")
        usa_enquadramento_xml = (
            re.fullmatch(r"[0-9]{6}", codigo_xml) is not None
            and re.fullmatch(r"[0-9]{3}", cst_xml) is not None
            and codigo_xml.startswith(cst_xml)
        )
        codigo_consulta = codigo_xml if usa_enquadramento_xml else cClassTrib
        if not re.fullmatch(r"[0-9]{6}", codigo_consulta):
            resultados.append(res_item)
            continue
        if row.get("XML_grupo_IS") is True or row.get("XML_gRedBC") is True:
            res_item["Situação da consulta RTC"] = "Base requer conferência de IS ou redução da base"
            resultados.append(res_item)
            continue
        res_item["Data usada no cálculo RTC"] = emissao or emissao_simulada
        res_item["Origem da base consultada"] = "vBC declarada no XML" if base_xml is not None else "Base recomposta pelo sistema"
        res_item["cClassTrib sugerido (estimativa)"] = cClassTrib
        res_item["cClassTrib enviado ao RTC"] = codigo_consulta
        res_item["Origem do cClassTrib consultado"] = "Declarado no XML" if usa_enquadramento_xml else "Estimativa local"
        item = {
            "cClassTrib": codigo_consulta,
            "cst": codigo_consulta[:3],
            "ncm": str(row["NCM"]).replace(".", "").strip(),
            "cfop": str(row.get("CFOP", "5102")).replace(".", "").strip(),
            "valor": float(base_xml if base_xml is not None else info["base_calculo"]),
            "dataHoraEmissao": emissao or emissao_simulada,
            "municipio": res_item["Município usado no cálculo RTC"],
            "uf": uf_xml or str(uf),
        }
        for campo, coluna in (("quantidade", "Quantidade Comercial"), ("unidade", "Unidade Comercial")):
            dado = row.get(coluna)
            if dado is not None and not pd.isna(dado) and str(dado).strip():
                if campo == "unidade":
                    item[campo] = str(dado)
                elif (quantidade := rtc_validacao.numero(dado)) is not None:
                    item[campo] = float(quantidade)
        reg_codigo = row.get("XML_cClassTribReg")
        reg_cst = row.get("XML_CSTReg")
        if usa_enquadramento_xml and isinstance(reg_codigo, str) and isinstance(reg_cst, str):
            item["tributacaoRegular"] = {"cClassTrib": reg_codigo, "cst": reg_cst}
        data_consulta = date.fromisoformat(item["dataHoraEmissao"][:10])
        if data_consulta >= INICIO_ALIQUOTAS_NOMINAIS_RTC and aliquotas_nominais is not None:
            if regra is None:
                res_item["Situação da consulta RTC"] = "Sem alíquotas nominais vigentes para a data e o município"
                resultados.append(res_item)
                continue
            item["aliquotasNominais"] = regra.para_api()
        contexto = json.dumps(["valores-obrigatorios-v2", url_api, versao_api, crt_item, versao_tabela, item], sort_keys=True)
        key = hashlib.sha256(contexto.encode()).hexdigest()
        cursor.execute("""
            SELECT cclass_trib, v_ibs, v_cbs, status_api
            FROM api_cache_contexto
            WHERE chave = ? AND updated_at >= datetime('now', '-1 day')
        """, (key,))
        cached = cursor.fetchone()

        if cached:
            cclass_cached, vibs_cached, vcbs_cached, status_cached = cached
            if "Erro" not in status_cached:
                res_item["Situação da consulta RTC"] = status_cached
                cst_cached = obter_cst_final(cclass_cached, df_json)
                status_mapped = 'PADRAO'
                if cst_cached == '200': status_mapped = 'REDUZIDA'
                elif cst_cached in ['400', '410']: status_mapped = 'ZERO / IMUNE'

                imposto_futuro_cached = vibs_cached + vcbs_cached
                split_retido_cached, _ = calcular_split_payment(vibs_cached, vcbs_cached, cst_cached)

                res_item.update({
                    'cClassTrib': cclass_cached,
                    'Novo CST': cst_cached,
                    'vIBS': vibs_cached,
                    'vCBS': vcbs_cached,
                    'Carga Projetada': imposto_futuro_cached,
                    'Split simulado': split_retido_cached,
                    'Saldo após split simulado': imposto_futuro_cached - split_retido_cached,
                    'Status': status_mapped,
                    'Origem Legal': "Cálculo RTC com o enquadramento informado",
                    'Fonte Classificação': "API Primária (Cache SQLite)"
                })
            resultados.append(res_item)
        else:
            resultados.append(res_item)
            if key in lote_pendente:
                lote_pendente[key].append(len(resultados) - 1)
            else:
                lote_pendente[key] = [len(resultados) - 1]
                itens_para_api.append(item)
                chaves_para_api.append(key)

    if url_api:
        conn.close()

    if itens_para_api:
        loop = asyncio.new_event_loop()
        try:
            res_api_lote = loop.run_until_complete(
                simular_calculadora_rtc_lote(itens_para_api, url_api, int(municipio), str(uf))
            )
        finally:
            loop.close()

        conn = sqlite3.connect("rtc_cache.db")
        cursor = conn.cursor()
        for idx, res_api in enumerate(res_api_lote):
            key = chaves_para_api[idx]
            orig_indices = lote_pendente[key]

            for resultado_idx in orig_indices:
                resultados[resultado_idx]["Situação da consulta RTC"] = res_api["Status_API"]
            if res_api['cClassTrib_API'] and "Erro" not in res_api['Status_API']:
                cclass = res_api['cClassTrib_API']
                v_ibs = res_api['vIBS_API']
                v_cbs = res_api['vCBS_API']
                status_api = res_api['Status_API']

                cst = obter_cst_final(cclass, df_json)
                status_mapped = 'PADRAO'
                if cst == '200': status_mapped = 'REDUZIDA'
                elif cst in ['400', '410']: status_mapped = 'ZERO / IMUNE'

                imposto_futuro = v_ibs + v_cbs
                split_retido, _ = calcular_split_payment(v_ibs, v_cbs, cst)

                # Update the first item with "API Primária"
                first_idx = orig_indices[0]
                resultados[first_idx].update({
                    'cClassTrib': cclass,
                    'Novo CST': cst,
                    'vIBS': v_ibs,
                    'vCBS': v_cbs,
                    'Carga Projetada': imposto_futuro,
                    'Split simulado': split_retido,
                    'Saldo após split simulado': imposto_futuro - split_retido,
                    'Status': status_mapped,
                    'Origem Legal': "Cálculo RTC com o enquadramento informado",
                    'Fonte Classificação': "API Primária"
                })

                # Update subsequent duplicate items in the same batch with "API Primária (Cache SQLite)"
                for other_idx in orig_indices[1:]:
                    resultados[other_idx].update({
                        'cClassTrib': cclass,
                        'Novo CST': cst,
                        'vIBS': v_ibs,
                        'vCBS': v_cbs,
                        'Carga Projetada': imposto_futuro,
                        'Split simulado': split_retido,
                        'Saldo após split simulado': imposto_futuro - split_retido,
                        'Status': status_mapped,
                        'Origem Legal': "Cálculo RTC com o enquadramento informado",
                        'Fonte Classificação': "API Primária (Cache SQLite)"
                    })

                cursor.execute("""
                    INSERT OR REPLACE INTO api_cache_contexto (chave, cclass_trib, v_ibs, v_cbs, status_api)
                    VALUES (?, ?, ?, ?, ?)
                """, (key, cclass, v_ibs, v_cbs, status_api))
        conn.commit()
        conn.close()

    res_df = pd.DataFrame(resultados, index=df.index)
    return pd.concat([df, res_df], axis=1)
