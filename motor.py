import logging
import pandas as pd
import json
import xml.etree.ElementTree as ET
import requests
import os
import re
import io
import zipfile
import streamlit as st
from datetime import datetime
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
    "000001": "000", "410004": "410",
    "000002": "000", "000003": "000", "010001": "010", "011001": "011",
    "200001": "200", "200002": "200", "400001": "400", "410001": "410",
    "550001": "550", "550020": "550",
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


def normalizar_cfop(valor):
    """Retorna somente os quatro dígitos do CFOP, ou uma string vazia."""
    if valor is None or pd.isna(valor):
        return ''
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    cfop = re.sub(r'[^0-9]', '', str(valor))
    return cfop if len(cfop) == 4 else ''


def identificar_operacao_cfop(cfop):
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
        natureza = 'Bonificação'
    elif cfop in CFOPS_AMOSTRA:
        natureza = 'Amostra grátis ou brinde'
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
    else:
        natureza = 'Operação regular'

    return {
        'tipo': tipo,
        'descricao': f'{alcance} — {natureza}',
        'natureza': natureza,
    }


def validar_cclasstrib_operacao(cfop, cclass_xml, cclass_esperado):
    """Compara o cClassTrib informado com o esperado para NCM e operação/CFOP."""
    operacao = identificar_operacao_cfop(cfop)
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
    valor_prod = float(row.get('Valor', 0.0))
    tipo_op = row.get('Tipo', 'SAIDA')
    
    # Carga Atual
    v_icms = float(row.get('vICMS', 0))
    v_pis = float(row.get('vPIS', 0))
    v_cofins = float(row.get('vCOFINS', 0))
    imposto_atual = v_icms + v_pis + v_cofins

    if "1" in str(crt):
        return '200020', 'Simples Nacional (CRT=1)', 'SIMPLES NACIONAL', '000', 'Regime Tributário', '✅ CRT=1', imposto_atual, 0.0, 0.0, 0.0
    
    # Base Padrão
    base_liquida = max(0, valor_prod - imposto_atual)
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

    elif cfop in CFOPS_BONIFICACAO:
        cClassTrib = '410001'
        desc_final = f"Bonificação (CFOP {cfop})"
        status_final = 'NÃO INCIDÊNCIA'
        cst_final = '410'
        origem_final = "Regra Bonificação/JSON"
        v_ibs_final = 0.0
        v_cbs_final = 0.0

    elif cfop in CFOPS_AMOSTRA:
        cClassTrib = '410999'
        desc_final = f"Op. Não Onerosa (Amostra/Brinde)"
        status_final = 'ZERO (Genérico)'
        cst_final = '410'
        origem_final = "Regra CFOP"
        v_ibs_final = 0.0
        v_cbs_final = 0.0

    elif cfop in CFOPS_REMESSA_NAO_ONEROSA:
        cClassTrib = '410999' 
        natureza = identificar_operacao_cfop(cfop)['natureza']
        desc_final = f"{natureza} (CFOP {cfop})"
        status_final = 'NÃO INCIDÊNCIA (OPERAÇÃO NÃO ONEROSA)'
        cst_final = '410' 
        origem_final = "LC 214/2025, arts. 4º e 5º / cClassTrib 410999"
        v_ibs_final = 0.0
        v_cbs_final = 0.0

    # Crédito Entrada
    cfop_base = cfop[1:]
    eh_uso_consumo = cfop_base in ['556', '407', '551', '406']
    if tipo_op == 'ENTRADA' and eh_uso_consumo:
         return '000001', 'Crédito de Uso/Consumo ou Ativo', 'CREDITO PERMITIDO', '000', f'CFOP {cfop}', validacao, 0.0, ibs_padrao+cbs_padrao, ibs_padrao, cbs_padrao

    if verificar_seletivo(ncm) and cfop not in CFOPS_REMESSA_NAO_ONEROSA:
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
    if cst in ['400', '410']: return 0.0, 0.0
    return v_ibs + v_cbs, 0.0

def verificar_obrigatoriedade_ibs_cbs(dh_emi, xml_cClass, xml_vIBS, xml_vCBS):
    if not dh_emi: return "🟢 Antes da Reforma"
    try:
        from datetime import datetime
        dt_emi = datetime.fromisoformat(dh_emi[:19])
        corte = datetime(2026, 8, 3)
    except Exception:
        return "⚠️ Data Inválida"
        
    if dt_emi >= corte:
        try:
            vibs_val = float(xml_vIBS) if xml_vIBS is not None and str(xml_vIBS).strip() != "" else 0.0
        except (ValueError, TypeError):
            vibs_val = 0.0
        if not xml_cClass or vibs_val == 0.0:
            return "🚨 Faltam Tags IBS/CBS (NT 2025.002)"
        return "✅ Tags Presentes"
    return "🟢 Antes da Reforma"

# --- LEITURA DE XML (COM TAGS DA REFORMA) ---
def processar_xml_detalhado(tree, ns, tipo_op='SAIDA'):
    lista = []
    root = tree.getroot()
    infNFe = root.find('.//ns:infNFe', ns)
    chave = 'N/A'
    num_nfe = 'N/A'
    dhEmi = None
    
    if infNFe is not None:
        chave = infNFe.attrib.get('Id', '')[3:]
        ide = infNFe.find('ns:ide', ns)
        if ide is not None:
            nNF = ide.find('ns:nNF', ns)
            if nNF is not None: num_nfe = nNF.text
            dhEmi_node = ide.find('ns:dhEmi', ns)
            if dhEmi_node is not None:
                dhEmi = dhEmi_node.text

    for det in root.findall('.//ns:det', ns):
        prod = det.find('ns:prod', ns)
        imposto = det.find('ns:imposto', ns)
        
        c_prod = prod.find('ns:cProd', ns).text
        ncm = prod.find('ns:NCM', ns).text
        xProd = prod.find('ns:xProd', ns).text
        cfop = prod.find('ns:CFOP', ns).text
        tipo_item = tipo_op
        if tipo_op == 'AUTO':
            tipo_item = identificar_operacao_cfop(cfop)['tipo']
        valor = float(prod.find('ns:vProd', ns).text)
        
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
        
        xml_cClass = None
        xml_vIBS = 0.0
        xml_vCBS = 0.0
        for elem in det.iter():
            tag_limpa = elem.tag.split('}')[-1].lower()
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
            'Produto': xProd,
            'NCM': ncm,
            'CFOP': cfop,
            'Valor': valor,
            'vICMS': v_icms,
            'vPIS': v_pis,
            'vCOFINS': v_cofins,
            'XML_cClass': xml_cClass,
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
        "uf": uf,
        "itens": [
            {
                "numero": 1,
                "ncm": str(ncm).replace('.', '').strip(),
                "cfop": str(cfop).replace('.', '').strip(),
                "quantidade": 1,
                "unidade": "UN",
                "cst": "000",
                "baseCalculo": float(valor) if pd.notna(valor) else 0.0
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
                val_raw = item.get('valor')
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
        cClassTrib, desc, status, cst, origem, val_tipi, imposto_atual, imposto_futuro, v_ibs, v_cbs = classificar_item(
            row, mapa_regras, df_json, df_tipi, aliq_ibs, aliq_cbs, crt
        )

        dh_emi = row.get('dhEmi', None)
        xml_cclass = row.get('XML_cClass', None)
        xml_vibs = row.get('XML_vIBS', 0.0)
        xml_vcbs = row.get('XML_vCBS', 0.0)
        alerta = verificar_obrigatoriedade_ibs_cbs(dh_emi, xml_cclass, xml_vibs, xml_vcbs)

        split_retido, _ = calcular_split_payment(v_ibs, v_cbs, cst)
        recolher_destino = imposto_futuro - split_retido

        res_item = {
            'cClassTrib': cClassTrib, 'DescRegra': desc, 'Status': status, 'Novo CST': cst,
            'Origem Legal': origem, 'Fonte Classificação': "Offline (JSON Local)", 'Validação TIPI': val_tipi,
            'Carga Atual': imposto_atual, 'Carga Projetada': imposto_futuro,
            'vIBS': v_ibs, 'vCBS': v_cbs,
            'Split Retido': split_retido, 'Recolher Destino': recolher_destino,
            'Alerta Obrigatoriedade': alerta
        }

        if "1" in str(crt):
            resultados.append(res_item)
            continue

        ncm = str(row['NCM']).replace('.', '').strip()
        cfop = str(row.get('CFOP', '5102')).replace('.', '').strip()
        valor = float(row.get('Valor', 0.0))

        cursor.execute("""
            SELECT cclass_trib, v_ibs, v_cbs, status_api
            FROM api_cache
            WHERE ncm = ? AND cfop = ? AND valor = ? AND municipio = ? AND uf = ?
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
            key = (ncm, cfop, valor)
            if key in lote_pendente:
                lote_pendente[key].append(len(resultados) - 1)
            else:
                lote_pendente[key] = [len(resultados) - 1]
                itens_para_api.append({'ncm': ncm, 'cfop': cfop, 'valor': valor})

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
            val_s = item_solicitado['valor']
            key = (ncm_s, cfop_s, val_s)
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
                    INSERT OR REPLACE INTO api_cache (ncm, cfop, valor, municipio, uf, cclass_trib, v_ibs, v_cbs, status_api)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (ncm_s, cfop_s, val_s, int(municipio), str(uf), cclass, v_ibs, v_cbs, status_api))
        conn.commit()
        conn.close()

    res_df = pd.DataFrame(resultados, index=df.index)
    return pd.concat([df, res_df], axis=1)
