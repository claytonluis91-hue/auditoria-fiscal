import logging
import pandas as pd
import json
import xml.etree.ElementTree as ET
import requests
import os
import re
import io
import zipfile
import unicodedata
import streamlit as st
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


URL_API_RTC_OFICIAL = (
    "https://consumo.tributos.gov.br/servico/calcular-tributos-consumo/"
    "api/v1/calculo"
)
URL_API_RTC_LOCAL = "http://localhost:8080/api/calculadora/regime-geral"
HOSTS_API_RTC_PERMITIDOS = {"consumo.tributos.gov.br", "localhost", "127.0.0.1"}

# --- 1. MAPA DE INTELIGÊNCIA (CSTs) ---
# Fix #10: chave "400001" duplicada removida
MAPA_CST_CORRETO = {
    "200003": "200", "200004": "200", "200005": "200",
    "200010": "200", "200014": "200",
    "200022": "200", "200030": "200", "200032": "200",
    "200034": "200", "200035": "200",
    "000001": "000", "410002": "410", "410003": "410", "410004": "410",
    "000002": "000", "000003": "000", "010001": "010", "011001": "011",
    "200001": "200", "200002": "200", "400001": "400", "410001": "410",
    "410026": "410", "410029": "410", "410030": "410", "410999": "410",
    "550001": "550", "550020": "550",
    "550018": "550",
    "510001": "510", "620001": "620"
}

# --- 2. CONFIGURAÇÃO TRIBUTÁRIA ---
TEXTO_MESTRA = """
ANEXO I (ZERO)
1006.20 1006.30 1006.40.00 0401.10.10 0401.10.90 0401.20.10 0401.20.90 0401.40.10 0401.50.10
0402.10.10 0402.10.90 0402.21.10 0402.21.20 0402.29.10 0402.29.20 1901.10.10 1901.10.90 2106.90.90
0405.10.00 1517.10.00 0713.33.19 0713.33.29 0713.33.99 0713.35.90 09.01 2101.1 1513.21.20
1106.20.00 1903.00.00 1102.20.00 1103.13.00 1104.19.00 1104.23.00 1101.00.10 1104.12.00 1104.22.00 1102.90.00
1701.14.00 1701.99.00 1902.1 1905.90.90 1901.20.10 1901.20.90
02.01 02.02 02.03 02.04 02.07 0206.2 0206.4 0210.1 03.02 03.03 03.04
0406.10.10 0406.10.90 0406.20.00 0406.90.10 0406.90.20 0406.90.30 2501.00.20 2501.00.90 09.03

ANEXO VII (RED 60%)
0306.1 0306.3 0307 0403 2202.99.00 0409.00.00
1101 1102 1103 1104 1105 1106 1208 1108 1507 1508 1511 1512 1513 1514 1515
1902 2009 2008 1905.90.10 2002 2004 2005
Capítulo 10 Capítulo 12 Capítulo 07 Capítulo 08

ANEXO VIII (RED 60%)
3401 3306 9603.21.00 4818.10.00 9619.00.00

ANEXO XV (ZERO)
0407.2 0701 0702 0703 0704 0705 0706 0708 0709 0710 0803 0804 0805 0806 0807 0808 0809 0810 0811 0714 0801
"""

CONFIG_ANEXOS = {
    "ANEXO I":   {"Descricao": "Cesta Básica Nacional", "cClassTrib": "200003", "Reducao": 1.0, "CST_Default": "200", "Status": "ZERO (Anexo I)", "Caps": []},
    "ANEXO IV":  {"Descricao": "Dispositivos Médicos", "cClassTrib": "200005", "Reducao": 0.6, "CST_Default": "200", "Status": "REDUZIDA 60% (Anexo IV)", "Caps": ["30","90"]},
    "ANEXO VII": {"Descricao": "Alimentos Reduzidos", "cClassTrib": "200034", "Reducao": 0.6, "CST_Default": "200", "Status": "REDUZIDA 60% (Anexo VII)", "Caps": ["03","04","07","08","10","11","12","15","16","19","20","21","22"]},
    "ANEXO VIII":{"Descricao": "Higiene Pessoal/Limp", "cClassTrib": "200035", "Reducao": 0.6, "CST_Default": "200", "Status": "REDUZIDA 60% (Anexo VIII)", "Caps": ["33","34","48","96"]},
    "ANEXO XII": {"Descricao": "Dispositivos Médicos (Z)", "cClassTrib": "200004", "Reducao": 1.0, "CST_Default": "200", "Status": "ZERO (Anexo XII)", "Caps": ["90"]},
    "ANEXO XV":  {"Descricao": "Hortifruti e Ovos", "cClassTrib": "200014", "Reducao": 1.0, "CST_Default": "200", "Status": "ZERO (Anexo XV)", "Caps": ["04","06","07","08"]}
}

EXCECOES_LC214 = {
    "34013000" # Sabão líquido (Exceção à redução do 3401 - Anexo VIII)
    # Adicione mais exceções aqui conforme a Reforma avança
}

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
CFOPS_EXPORTACAO = {'7101', '7102', '7127', '7501', '7930', '7949'}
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

    if cfop in CFOPS_ZFM:
        natureza = 'Venda incentivada para ZFM'
    elif cfop.startswith('7') or cfop in CFOPS_EXPORTACAO:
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

    if "1" in str(crt):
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

    if cfop.startswith('7') or cfop in CFOPS_EXPORTACAO:
        return {
            'calcula': False,
            'requer_revisao': False,
            'motivo': 'Exportação/imunidade: não calcular IBS/CBS.',
        }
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

def carregar_tipi(uploaded_file=None):
    """Carrega a tabela TIPI de arquivo Excel ou CSV."""
    arquivo = uploaded_file if uploaded_file else ("tipi.xlsx" if os.path.exists("tipi.xlsx") else None)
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

def extrair_regras(texto_fonte, mapa_existente, nome_fonte):
    # Lógica de extração de NCMs do texto (mantida)
    texto = re.sub(r'\s+', ' ', texto_fonte)
    anexos_pos = []
    for anexo in CONFIG_ANEXOS.keys():
        pos = texto.upper().find(anexo)
        if pos != -1: anexos_pos.append((pos, anexo))
    anexos_pos.sort()
    for i in range(len(anexos_pos)):
        nome_anexo = anexos_pos[i][1]
        inicio = anexos_pos[i][0]
        fim = anexos_pos[i+1][0] if i+1 < len(anexos_pos) else len(texto)
        bloco = texto[inicio:fim]
        ncms_raw = re.findall(r'(?<!\d)(\d{2,4}\.?\d{0,2}\.?\d{0,2})(?!\d)', bloco)
        caps = CONFIG_ANEXOS[nome_anexo]["Caps"]
        for codigo in ncms_raw:
            c = codigo.replace('.', '')
            if len(c) in [4,6,8]:
                if not caps or any(c.startswith(cap) for cap in caps):
                    if c not in mapa_existente or nome_fonte == "BACKUP":
                        mapa_existente[c] = nome_anexo
    return mapa_existente

def carregar_base_legal():
    mapa = {}
    mapa = extrair_regras(TEXTO_MESTRA, mapa, "BACKUP")
    caps_anexo_vii = ['10', '11', '12'] 
    for cap in caps_anexo_vii:
        if cap not in mapa: mapa[cap] = "ANEXO VII"
    return mapa

def verificar_seletivo(ncm):
    ncm = str(ncm).replace('.', '')
    return any(ncm.startswith(p) for p in ['2203','2204','2205','2206','2207','2208','24','87','93'])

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
    return '000'

def classificar_item(row, mapa_regras, df_json, df_tipi, aliq_ibs, aliq_cbs, crt="3"):
    ncm = str(row['NCM']).replace('.', '')
    cfop = normalizar_cfop(row.get('CFOP')) or '0000'
    tipo_op = row.get('Tipo', 'SAIDA')
    
    # Carga Atual
    v_icms = to_float(row.get('vICMS', 0))
    v_pis = to_float(row.get('vPIS', 0))
    v_cofins = to_float(row.get('vCOFINS', 0))
    imposto_atual = v_icms + v_pis + v_cofins

    if "1" in str(crt):
        return '200020', 'Simples Nacional (CRT=1)', 'SIMPLES NACIONAL', '000', 'Regime Tributário', '✅ CRT=1', imposto_atual, 0.0, 0.0, 0.0
    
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
        elif ncm[:4] in df_tipi.index: validacao = "✅ Posição Válida"

    # Definição de Grupos CFOP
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
    
    if ncm not in EXCECOES_LC214:
        for tent in [ncm, ncm[:6], ncm[:4], ncm[:2]]:
            if tent in mapa_regras:
                anexo_encontrado = mapa_regras[tent]
                origem_final = f"{anexo_encontrado} (via {tent})"
                break
    else:
        origem_final = "Exceção LC 214 (Padrão Forçado)"
            
    if anexo_encontrado:
        regra = CONFIG_ANEXOS[anexo_encontrado]
        cClassTrib = regra['cClassTrib']
        desc_final = regra['Descricao']
        status_final = regra['Status']
        fator = regra.get('Reducao', 0.0)
        v_ibs_final = ibs_padrao * (1 - fator)
        v_cbs_final = cbs_padrao * (1 - fator)
        cst_final = obter_cst_final(cClassTrib, df_json)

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

    # Passo 2: Sobrescrita CFOP
    if cfop in CFOPS_ZFM:
        cClassTrib = '200022' 
        desc_final = f"Venda Incentivada ZFM (Lei Comp. 214/2025)"
        status_final = 'REDUZIDA 100% (ZFM) *Se ALC: Usar CST 550 / cClass 550020' 
        cst_final = '200' 
        origem_final = "Regra ZFM/JSON"
        v_ibs_final = 0.0
        v_cbs_final = 0.0

    elif cfop.startswith('7') or cfop in CFOPS_EXPORTACAO:
        cClassTrib = '410004'
        desc_final = "Exportação de Bens e Serviços"
        status_final = 'IMUNE (EXP)'
        cst_final = '410'
        origem_final = "Regra Exportação/JSON"
        v_ibs_final = 0.0
        v_cbs_final = 0.0

    elif avaliacao_operacional['aplicavel']:
        desc_final = avaliacao_operacional['descricao'] or classificacao_regular['descricao']
        status_final = avaliacao_operacional['status'] or classificacao_regular['status']
        origem_final = avaliacao_operacional['origem'] or classificacao_regular['origem']

        if avaliacao_operacional['calcula'] is True:
            cClassTrib = classificacao_regular['cClassTrib']
            cst_final = classificacao_regular['CST']
            v_ibs_final = classificacao_regular['vIBS']
            v_cbs_final = classificacao_regular['vCBS']
        else:
            # Em decisão inconclusiva, mantém-se a correlação mais provável,
            # porém o item será obrigatoriamente enviado para revisão fiscal.
            cClassTrib = avaliacao_operacional['cClassTrib'] or classificacao_regular['cClassTrib']
            cst_final = avaliacao_operacional['CST'] or classificacao_regular['CST']
            v_ibs_final = 0.0
            v_cbs_final = 0.0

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

    operacao_sem_seletivo = (
        avaliacao_operacional['aplicavel']
        and avaliacao_operacional['calcula'] is not True
    )
    if verificar_seletivo(ncm) and not operacao_sem_seletivo:
        return '000001', 'Produto sujeito a Seletivo', 'ALERTA SELETIVO', '002', 'Trava Seletivo', validacao, imposto_atual, v_ibs_final+v_cbs_final, v_ibs_final, v_cbs_final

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
    if cst in ['400', '410', '550']: return 0.0, 0.0
    return v_ibs + v_cbs, 0.0

def verificar_obrigatoriedade_ibs_cbs(
        dh_emi, xml_cClass, xml_vIBS, xml_vCBS,
        cfop='', cst='', crt='3', contexto=None):
    if not dh_emi: return "🟢 Antes da Reforma"
    try:
        from datetime import datetime
        dt_emi = datetime.fromisoformat(dh_emi[:19])
        corte = datetime(2026, 8, 3)
    except (ValueError, TypeError):
        return "⚠️ Data Inválida"
        
    if dt_emi >= corte:
        try:
            vibs_val = float(xml_vIBS) if xml_vIBS is not None and str(xml_vIBS).strip() != "" else 0.0
        except (ValueError, TypeError):
            vibs_val = 0.0
        if not xml_cClass:
            return "🚨 Faltam Tags IBS/CBS (NT 2025.002)"
        if contexto is not None:
            decisao = avaliar_calculo_ibs_cbs(cfop, cst, crt, contexto)
            if decisao['calcula'] is None:
                return "⚠️ Obrigatoriedade depende de revisão fiscal"
            if decisao['calcula'] is False:
                return "✅ Classificação presente — operação sem cálculo"
        if vibs_val == 0.0:
            return "🚨 Faltam Tags IBS/CBS (NT 2025.002)"
        return "✅ Tags Presentes"
    return "🟢 Antes da Reforma"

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


def processar_xml_detalhado(tree, ns, tipo_op='SAIDA'):
    lista = []
    root = tree.getroot()
    infNFe = root.find('.//ns:infNFe', ns)
    chave = 'N/A'
    num_nfe = 'N/A'
    dhEmi = None
    natureza_operacao = ''
    informacao_complementar = ''
    informacao_fisco = ''
    cnpj_emitente = ''
    cnpj_destinatario = ''
    
    if infNFe is not None:
        chave = infNFe.attrib.get('Id', '')[3:]
        ide = infNFe.find('ns:ide', ns)
        if ide is not None:
            nNF = ide.find('ns:nNF', ns)
            if nNF is not None: num_nfe = nNF.text
            dhEmi_node = ide.find('ns:dhEmi', ns)
            if dhEmi_node is not None:
                dhEmi = dhEmi_node.text
            nat_op_node = ide.find('ns:natOp', ns)
            if nat_op_node is not None:
                natureza_operacao = nat_op_node.text or ''
        inf_cpl_node = infNFe.find('ns:infAdic/ns:infCpl', ns)
        if inf_cpl_node is not None:
            informacao_complementar = inf_cpl_node.text or ''
        inf_fisco_node = infNFe.find('ns:infAdic/ns:infAdFisco', ns)
        if inf_fisco_node is not None:
            informacao_fisco = inf_fisco_node.text or ''

    emit_cnpj = root.find('.//ns:emit/ns:CNPJ', ns)
    dest_cnpj = root.find('.//ns:dest/ns:CNPJ', ns)
    if emit_cnpj is not None:
        cnpj_emitente = emit_cnpj.text or ''
    if dest_cnpj is not None:
        cnpj_destinatario = dest_cnpj.text or ''

    ind_soma_pis_st = any(
        _nome_local_xml(elem) == 'indSomaPISST'
        and str(elem.text or '').strip() == '1'
        for elem in root.iter()
    )
    ind_soma_cofins_st = any(
        _nome_local_xml(elem) == 'indSomaCOFINSST'
        and str(elem.text or '').strip() == '1'
        for elem in root.iter()
    )

    for det in root.findall('.//ns:det', ns):
        prod = det.find('ns:prod', ns)
        imposto = det.find('ns:imposto', ns)
        mapa_pais = {
            filho: pai for pai in det.iter() for filho in list(pai)
        }
        
        c_prod = prod.find('ns:cProd', ns).text
        ncm = prod.find('ns:NCM', ns).text
        xProd = prod.find('ns:xProd', ns).text
        cfop = prod.find('ns:CFOP', ns).text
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
        
        v_icms = 0.0
        v_pis = 0.0
        v_cofins = 0.0
        if imposto is not None:
            for child in imposto.iter():
                tag_name = child.tag.split('}')[-1]
                # Fix #3: protege float() contra tag vazia (child.text == None)
                try:
                    if tag_name in ['vICMS', 'vICMSSN']:
                        v_icms += float(child.text or 0)
                    elif tag_name == 'vPIS':
                        v_pis += float(child.text or 0)
                    elif tag_name == 'vCOFINS':
                        v_cofins += float(child.text or 0)
                except (ValueError, TypeError):
                    logger.debug("Tag %s com valor inválido: %r", tag_name, child.text)
        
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

        xml_cClass = None
        xml_vIBS = 0.0
        xml_vCBS = 0.0
        xml_vBC = None
        grupo_ibs_cbs = next(
            (elem for elem in det.iter()
             if _nome_local_xml(elem) == 'gIBSCBS'),
            None,
        )
        if grupo_ibs_cbs is not None:
            for elem in list(grupo_ibs_cbs):
                if _nome_local_xml(elem) == 'vBC':
                    xml_vBC = _float_xml(elem)
                    break
        for elem in det.iter():
            tag_limpa = _nome_local_xml(elem).lower()
            if tag_limpa == 'cclasstrib':
                xml_cClass = elem.text
            elif tag_limpa == 'vibs':
                # Fix #3: exceções específicas, sem pass silencioso
                try:
                    xml_vIBS = float(elem.text or 0)
                except (ValueError, TypeError):
                    logger.debug("Tag vIBS inválida: %r", elem.text)
            elif tag_limpa == 'vcbs':
                try:
                    xml_vCBS = float(elem.text or 0)
                except (ValueError, TypeError):
                    logger.debug("Tag vCBS inválida: %r", elem.text)
                    
        lista.append({
            'Chave NFe': chave,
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
            'XML_cClass': xml_cClass,
            'XML_vBC': xml_vBC,
            'XML_vIBS': xml_vIBS,
            'XML_vCBS': xml_vCBS,
            'Tipo': tipo_item
        })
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
                        'Num NFe': num_nfe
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
                    'Chave NFe': nota_atual['Chave'], 
                    'Num NFe': nota_atual['Num NFe'],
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
def processar_zip_xml(zip_file, ns, tipo_op='SAIDA', erros=None):
    lista_final = []
    with zipfile.ZipFile(zip_file) as z:
        for filename in z.namelist():
            if filename.lower().endswith('.xml'):
                try:
                    with z.open(filename) as f:
                        tree = ET.parse(f)
                        itens = processar_xml_detalhado(tree, ns, tipo_op)
                        lista_final.extend(itens)
                except (ET.ParseError, AttributeError, TypeError, ValueError) as exc:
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


def simular_calculadora_rtc(ncm, cfop, base_calculo, url_api=URL_API_RTC_OFICIAL,
                            municipio=4314902, uf="RS"):
    """
    Faz uma chamada HTTP para a Calculadora Online RTC da Receita Federal.

    Args:
        ncm: Código NCM do produto.
        cfop: CFOP da operação.
        base_calculo: Base recomposta conforme a NT 2025.002-RTC.
        url_api: URL da API RTC (apenas domínios autorizados).
        municipio: Código IBGE do município de destino (Fix #7).
        uf: UF do município de destino (Fix #7).
    """
    if not validar_url_api_rtc(url_api):
        return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: URL da API não autorizada."}

    parsed = urlparse(url_api)
    is_local = parsed.hostname in ["localhost", "127.0.0.1"]
    
    headers = {'Content-Type': 'application/json'}
    
    if not is_local:
        client_id, client_secret = ler_credenciais()
        if not client_id or not client_secret:
            return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Credenciais (Client ID/Secret) não encontradas no arquivo txt."}
            
        token = obter_token_receita(client_id, client_secret)
        if not token:
            return {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "❌ Erro: Falha na Autenticação (OAuth Token não gerado)."}
        
        headers['Authorization'] = f"Bearer {token}"
    payload = {
        "id": "app-auditor",
        "versao": "1.0.0",
        "dataHoraEmissao": datetime.now().astimezone().isoformat(timespec="seconds"),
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
                "baseCalculo": (
                    float(base_calculo) if pd.notna(base_calculo) else 0.0
                )
            }
        ]
    }
    
    try:
        response = requests.post(url_api, json=payload, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        itens_resp = data.get("itens", [{}])
        if itens_resp:
            item_data = itens_resp[0]
            c_class = item_data.get("cClassTrib", "")
            
            v_ibs = 0.0
            v_cbs = 0.0
            trib_reg = item_data.get("tributacaoRegular", {})
            if trib_reg:
                v_ibs = trib_reg.get("valorIbs", 0.0) 
                v_cbs = trib_reg.get("valorCbs", 0.0)
                if not c_class:
                    c_class = trib_reg.get("cClassTrib", "")
            
            return {
                "cClassTrib_API": c_class,
                "vIBS_API": v_ibs,
                "vCBS_API": v_cbs,
                "Status_API": "✅ Sucesso"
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
    Cada item deve conter 'ncm', 'cfop' e 'base_calculo'. A chave legada
    'valor' continua aceita para compatibilidade.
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

    if not is_local:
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
    sub_lotes = [itens[i:i + tamanho_lote] for i in range(0, len(itens), tamanho_lote)]

    async def processar_sub_lote(sub_lote, offset):
        itens_validos = []
        erros_itens = {}
        for idx, item in enumerate(sub_lote):
            num = offset + idx + 1
            try:
                val_raw = item.get('base_calculo', item.get('valor'))
                if val_raw is None:
                    raise ValueError("Valor is None")
                val_str = str(val_raw).strip()
                if ',' in val_str and '.' in val_str:
                    if val_str.rfind(',') > val_str.rfind('.'):
                        val_str = val_str.replace('.', '')
                val_str = val_str.replace(',', '.')
                val_float = float(val_str)
                itens_validos.append({
                    "numero": num,
                    "ncm": str(item.get('ncm', '')).replace('.', '').strip(),
                    "cfop": str(item.get('cfop', '')).replace('.', '').strip(),
                    "quantidade": 1,
                    "unidade": "UN",
                    "cst": "000",
                    "baseCalculo": val_float
                })
            except Exception as e:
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
                "dataHoraEmissao": datetime.now().astimezone().isoformat(timespec="seconds"),
                "municipio": municipio,
                "uf": uf,
                "itens": itens_validos
            }
            def fazer_post():
                return requests.post(url_api, json=payload, headers=headers, timeout=10)
            try:
                response = await asyncio.to_thread(fazer_post)
                response.raise_for_status()
                data = response.json()
                itens_resp = data.get("itens", [])
                for item_resp in itens_resp:
                    num = item_resp.get("numero")
                    if num is not None:
                        c_class = item_resp.get("cClassTrib", "")
                        v_ibs = 0.0
                        v_cbs = 0.0
                        trib_reg = item_resp.get("tributacaoRegular", {})
                        if trib_reg:
                            v_ibs = trib_reg.get("valorIbs", 0.0)
                            v_cbs = trib_reg.get("valorCbs", 0.0)
                            if not c_class:
                                c_class = trib_reg.get("cClassTrib", "")
                        resultados_map[num] = {
                            "cClassTrib_API": c_class,
                            "vIBS_API": v_ibs,
                            "vCBS_API": v_cbs,
                            "Status_API": "✅ Sucesso"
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
                err_dict = {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": f"❌ Erro HTTP: {status_code}"}
                resultados_map = {item_val["numero"]: err_dict for item_val in itens_validos}
            except (ValueError, KeyError, TypeError) as err:
                logger.warning("Erro de parse/tipo ao chamar simular_calculadora_rtc_lote: %s", err)
                err_dict = {"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": f"❌ Erro de Parse: {str(err)}"}
                resultados_map = {item_val["numero"]: err_dict for item_val in itens_validos}
        res_sub = []
        for idx in range(len(sub_lote)):
            num = offset + idx + 1
            if num in erros_itens:
                res_sub.append(erros_itens[num])
            elif num in resultados_map:
                res_sub.append(resultados_map[num])
            else:
                res_sub.append({"cClassTrib_API": "", "vIBS_API": 0.0, "vCBS_API": 0.0, "Status_API": "⚠️ Sem Itens"})
        return res_sub

    tarefas = []
    offset = 0
    for sub_lote in sub_lotes:
        tarefas.append(processar_sub_lote(sub_lote, offset))
        offset += len(sub_lote)

    resultados_sub = await asyncio.gather(*tarefas)
    resultados_finais = []
    for r in resultados_sub:
        resultados_finais.extend(r)
    return resultados_finais


def inicializar_cache_db():
    import sqlite3
    conn = sqlite3.connect("rtc_cache.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS api_cache (
            ncm TEXT,
            cfop TEXT,
            valor REAL,
            municipio INTEGER,
            uf TEXT,
            cclass_trib TEXT,
            v_ibs REAL,
            v_cbs REAL,
            status_api TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (ncm, cfop, valor, municipio, uf)
        )
    """)
    # Nova chave inclui a base efetivamente enviada à API. A tabela legada é
    # preservada para não eliminar o cache existente do usuário.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS api_cache_base (
            ncm TEXT,
            cfop TEXT,
            base_calculo REAL,
            municipio INTEGER,
            uf TEXT,
            cclass_trib TEXT,
            v_ibs REAL,
            v_cbs REAL,
            status_api TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (ncm, cfop, base_calculo, municipio, uf)
        )
    """)
    conn.commit()
    conn.close()


def classificar_itens_lote(df: pd.DataFrame, mapa_regras: dict, df_json: pd.DataFrame, df_tipi: pd.DataFrame,
                           aliq_ibs: float, aliq_cbs: float, crt: str, municipio: int, uf: str, url_api: str = URL_API_RTC_OFICIAL) -> pd.DataFrame:
    """
    Processa um DataFrame de itens em lote, consultando o cache local SQLite e,
    para os itens faltantes, a API RTC de forma assíncrona.
    """
    import sqlite3
    import asyncio
    
    if df.empty:
        return df

    inicializar_cache_db()

    conn = sqlite3.connect("rtc_cache.db")
    cursor = conn.cursor()

    resultados = []
    itens_para_api = []
    lote_pendente = {}

    for idx, row in df.iterrows():
        info_base = calcular_base_ibs_cbs(row)
        base_calculo = info_base['base_calculo']
        cClassTrib, desc, status, cst, origem, val_tipi, imposto_atual, imposto_futuro, v_ibs, v_cbs = classificar_item(
            row, mapa_regras, df_json, df_tipi, aliq_ibs, aliq_cbs, crt
        )

        dh_emi = row.get('dhEmi', None)
        xml_cclass = row.get('XML_cClass', None)
        xml_vibs = row.get('XML_vIBS', 0.0)
        xml_vcbs = row.get('XML_vCBS', 0.0)
        alerta = verificar_obrigatoriedade_ibs_cbs(
            dh_emi, xml_cclass, xml_vibs, xml_vcbs,
            row.get('CFOP'), cst, crt, contexto=row,
        )

        split_retido, _ = calcular_split_payment(v_ibs, v_cbs, cst)
        recolher_destino = imposto_futuro - split_retido
        decisao_calculo = avaliar_calculo_ibs_cbs(
            row.get('CFOP'), cst, crt, contexto=row)
        if decisao_calculo['calcula'] is True:
            tratamento_calculo = 'CALCULAR IBS/CBS'
        elif decisao_calculo['calcula'] is False:
            tratamento_calculo = 'NÃO CALCULAR IBS/CBS'
        else:
            tratamento_calculo = 'REVISÃO FISCAL OBRIGATÓRIA'

        res_item = {
            'cClassTrib': cClassTrib, 'DescRegra': desc, 'Status': status, 'Novo CST': cst,
            'Origem Legal': origem, 'Fonte Classificação': "Offline (JSON Local)", 'Validação TIPI': val_tipi,
            'Carga Atual': imposto_atual, 'Carga Projetada': imposto_futuro,
            'vIBS': v_ibs, 'vCBS': v_cbs,
            'Split Retido': split_retido, 'Recolher Destino': recolher_destino,
            'Alerta Obrigatoriedade': alerta,
            'Tratamento IBS/CBS': tratamento_calculo,
            'Requer Revisão Fiscal': decisao_calculo['requer_revisao'],
            'Motivo Fiscal': decisao_calculo['motivo'],
            'Base IBS/CBS Sistema': base_calculo,
            'Base IBS/CBS XML': row.get('XML_vBC'),
            'Adições à Base': info_base['total_adicoes'],
            'Exclusões da Base': info_base['total_exclusoes'],
            'Composição da Base': info_base['composicao'],
            'Fundamento da Base': info_base['fundamento'],
        }

        if "1" in str(crt):
            resultados.append(res_item)
            continue

        ncm = str(row['NCM']).replace('.', '').strip()
        cfop = normalizar_cfop(row.get('CFOP')) or '5102'
        valor = to_float(row.get('Valor', 0.0))

        # Regras operacionais determinadas pelo CFOP não podem ser substituídas
        # por uma classificação genérica retornada pelo cache/API.
        if (
                cfop in (CFOPS_NAO_ONEROSOS | CFOPS_OUTRAS_OPERACOES)
                and decisao_calculo['calcula'] is not True):
            res_item['Fonte Classificação'] = (
                "Regra operacional condicionada"
                if decisao_calculo['requer_revisao'] else
                "Regra operacional comprovada"
            )
            resultados.append(res_item)
            continue

        cursor.execute("""
            SELECT cclass_trib, v_ibs, v_cbs, status_api
            FROM api_cache_base
            WHERE ncm = ? AND cfop = ? AND base_calculo = ?
              AND municipio = ? AND uf = ?
        """, (ncm, cfop, base_calculo, int(municipio), str(uf)))
        cached = cursor.fetchone()
        if cached is None and abs(base_calculo - valor) < 0.005:
            cursor.execute("""
                SELECT cclass_trib, v_ibs, v_cbs, status_api
                FROM api_cache
                WHERE ncm = ? AND cfop = ? AND valor = ?
                  AND municipio = ? AND uf = ?
            """, (ncm, cfop, valor, int(municipio), str(uf)))
            cached = cursor.fetchone()

        if cached:
            cclass_cached, vibs_cached, vcbs_cached, status_cached = cached
            if "Erro" not in status_cached:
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
                    'Split Retido': split_retido_cached,
                    'Recolher Destino': imposto_futuro_cached - split_retido_cached,
                    'Status': status_mapped,
                    'Origem Legal': "API RTC Gov",
                    'Fonte Classificação': "API Primária (Cache SQLite)"
                })
            resultados.append(res_item)
        else:
            resultados.append(res_item)
            key = (ncm, cfop, base_calculo)
            if key in lote_pendente:
                lote_pendente[key].append(len(resultados) - 1)
            else:
                lote_pendente[key] = [len(resultados) - 1]
                itens_para_api.append({
                    'ncm': ncm,
                    'cfop': cfop,
                    'base_calculo': base_calculo,
                })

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
            item_solicitado = itens_para_api[idx]

            ncm_s = item_solicitado['ncm']
            cfop_s = item_solicitado['cfop']
            base_s = item_solicitado['base_calculo']
            key = (ncm_s, cfop_s, base_s)
            orig_indices = lote_pendente[key]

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
                    'Split Retido': split_retido,
                    'Recolher Destino': imposto_futuro - split_retido,
                    'Status': status_mapped,
                    'Origem Legal': "API RTC Gov",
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
                        'Split Retido': split_retido,
                        'Recolher Destino': imposto_futuro - split_retido,
                        'Status': status_mapped,
                        'Origem Legal': "API RTC Gov",
                        'Fonte Classificação': "API Primária (Cache SQLite)"
                    })

                cursor.execute("""
                    INSERT OR REPLACE INTO api_cache_base (
                        ncm, cfop, base_calculo, municipio, uf,
                        cclass_trib, v_ibs, v_cbs, status_api
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    ncm_s, cfop_s, base_s, int(municipio), str(uf),
                    cclass, v_ibs, v_cbs, status_api,
                ))
        conn.commit()
        conn.close()

    res_df = pd.DataFrame(resultados, index=df.index)
    return pd.concat([df, res_df], axis=1)
