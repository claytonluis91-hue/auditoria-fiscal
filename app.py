import streamlit as st
import pandas as pd
import xml.etree.ElementTree as ET
from defusedxml.common import DefusedXmlException
import io
import math
from datetime import date
from pathlib import Path
from inicio_streamlit import sincronizar_modulos

sincronizar_modulos()

import motor
import rtc_validacao
import consulta_2027
import orientacoes_2027
import auditoria_xml as auditoria
import transicao_rtc as tr
import correcoes_xml
import biblioteca_rtc
import calendario_rtc
from importlib import reload
from decimal import Decimal
import nota_fiscal
import simulador_ui
import relatorio
import utils
import requests
import sqlite3
import zipfile
from openpyxl.utils.exceptions import InvalidFileException

# --- CONFIGURAÇÃO DA PÁGINA ---
st.set_page_config(
    page_title="Nascel | Auditoria Fiscal",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# --- ESTADO ---
def init_df(key, columns=None):
    if key not in st.session_state:
        if columns:
            st.session_state[key] = pd.DataFrame(columns=columns)
        else:
            st.session_state[key] = pd.DataFrame()

cols_padrao = ['Chave NFe', 'Num NFe', 'CFOP', 'Valor', 'vICMS', 'vPIS', 'vCOFINS', 'Produto', 'NCM']
init_df('xml_vendas_df', cols_padrao)
init_df('xml_compras_df', cols_padrao)
init_df('sped_vendas_df', cols_padrao)
init_df('sped_compras_df', cols_padrao)
init_df('df_validador', cols_padrao)
init_df('itens_nota')

def criar_itens_nota_padrao():
    return pd.DataFrame([{
        "Descrição": "Produto de demonstração",
        "NCM": "00000000",
        "CFOP": "5102",
        "Qtd.": 1.0,
        "Un.": "UN",
        "Valor unitário": 1000.0,
        "IBS (%)": 0.1,
        "CBS (%)": float(consulta_2027.CBS_PADRAO) if date.today().year == 2027 else 0.9,
    }])

if st.session_state.itens_nota.empty:
    st.session_state.itens_nota = criar_itens_nota_padrao()

if 'empresa_nome' not in st.session_state: st.session_state.empresa_nome = "Nenhuma Empresa"
if 'uploader_key' not in st.session_state: st.session_state.uploader_key = 0

def reset_all():
    for key in ('xml_vendas_df', 'xml_compras_df', 'sped_vendas_df', 'sped_compras_df', 'df_validador'):
        st.session_state[key] = pd.DataFrame(columns=cols_padrao)
    for key in (
        'last_xml_vendas', 'last_xml_compras', 'last_sped_m1',
        'tipi_ativa', 'last_validador_upload', 'erros_processamento', 'editor_itens_nota',
        'rtc_aliquotas_aplicadas', 'rtc_aliquotas_editor_versao'
    ):
        st.session_state.pop(key, None)
    st.session_state.itens_nota = criar_itens_nota_padrao()
    st.session_state.empresa_nome = "Nenhuma Empresa"
    st.session_state.uploader_key += 1
    for chave in list(st.session_state.keys()):
        if chave.startswith(("xml_v_", "xml_c_", "sped_v_", "sped_c_", "erros_", "eventos_", "aberta_", "revisao")):
            st.session_state.pop(chave, None)

# --- CSS ---
st.markdown("""
    <style>
    :root { --ink: #373230; --muted: #746a69; --line: #e8e4df; --blue: #746a69; --teal: #9a5004; --amber: #fca422; }
    .stApp { background: linear-gradient(180deg, #f8f7f5 0, #ffffff 340px); }
    html, body, [class*="css"] { font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: var(--ink); }
    .block-container { max-width: 1480px; padding-top: 2rem; padding-bottom: 4rem; }
    section[data-testid="stSidebar"] { background: #373230 !important; border-right: 0; }
    section[data-testid="stSidebar"] * { color: #fffaf5; }
    section[data-testid="stSidebar"] div[data-baseweb="select"] > div,
    section[data-testid="stSidebar"] input { background: #514a47; border-color: #746a69; }
    .sidebar-brand { padding: 8px 4px 18px; }
    .sidebar-brand .brand-mark { display: inline-grid; place-items: center; padding: 6px 14px; letter-spacing: .13em; border-radius: 12px; background: #fca422; color: #373230; font-weight: 900; }
    .sidebar-brand strong { display: block; margin-top: 12px; font-size: 1.1rem; }
    .sidebar-brand span { color: #e8e4df; font-size: .82rem; }
    .header-container { border-left: 7px solid #fca422; background: linear-gradient(115deg, #373230 0%, #574f4c 58%, #746a69 100%); padding: 30px 34px; border-radius: 22px; margin-bottom: 28px; color: white; box-shadow: 0 18px 45px rgba(20, 51, 87, .14); }
    .main-header { font-size: clamp(1.8rem, 3vw, 2.65rem); font-weight: 780; color: #fff; margin: 0; letter-spacing: -.04em; }
    .sub-header { font-size: 1rem; color: #fff5e6; margin-top: 7px; }
    @keyframes fadeInUp {
        from { opacity: 0; transform: translateY(8px); }
        to   { opacity: 1; transform: translateY(0); }
    }
    div[data-testid="stMetric"] { background: #fff !important; border: 1px solid var(--line); border-radius: 16px; padding: 16px 18px; box-shadow: 0 8px 24px rgba(20, 45, 75, .06); animation: fadeInUp .35s ease-out backwards; }
    div[data-testid="stMetric"] label { color: var(--muted) !important; }
    div[data-testid="stMetricValue"] { color: var(--ink); }
    div[data-testid="stFileUploader"] { padding-top: 0; }
    div.stButton > button[kind="primary"], div.stDownloadButton > button[kind="primary"] { background: #fca422; color: #373230; border-color: #fca422; border-radius: 10px; }
    button[kind="primary"] p {color:#373230 !important; font-weight:650;}
    .stApp [data-testid="stSidebar"] button[kind="secondary"] {background:#514a47; border-color:#746a69;}
    .stApp [data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] {background:#514a47;}
    .stApp [data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] button {background:#373230;}
    .stApp [data-testid="stMetric"] {border-top:3px solid #fca422;}
    .badge {
        padding: 4px 8px; border-radius: 12px; font-size: .85em; font-weight: 600; display: inline-block;
    }
    .badge-verde { background: #E8F8F5; color: #13653A; border: 1px solid #A3E4D7; }
    .badge-amarelo { background: #FEF9E7; color: #88490A; border: 1px solid #F9E79F; }
    .badge-vermelho { background: #FDEDEC; color: #9A251B; border: 1px solid #F5B7B1; }
    .badge-azul { background: #EBF5FB; color: #175780; border: 1px solid #AED6F1; }
    .badge-cinza { background: #F2F3F4; color: #515C5D; border: 1px solid #D5D8DC; }

    .file-success { background: #e8f8f5; color: #176b5c; padding: 10px; border-radius: 10px; border: 1px solid #b8e3da; margin: 5px 0 10px; font-weight: 600; text-align: center; }
    .nfe-paper { position: relative; overflow: hidden; background: #fff; border: 1px solid #cfd9e4; border-radius: 18px; box-shadow: 0 18px 45px rgba(25, 50, 80, .1); color: #373230; }
    .nfe-ribbon { padding: 9px 24px; background: #fff4d8; color: #8a5a00; border-bottom: 1px solid #f4dda4; font-size: .72rem; font-weight: 800; letter-spacing: .12em; text-align: center; }
    .nfe-top { display: flex; justify-content: space-between; gap: 24px; padding: 28px 30px; border-bottom: 1px solid #e8e4df; }
    .nfe-top h2 { margin: 3px 0 0; color: #373230; font-size: 2.7rem; letter-spacing: -.06em; }
    .nfe-top p { margin: 4px 0 0; color: #637184; }
    .eyebrow, .party-card span, .nfe-number span { color: #6c7888; font-size: .68rem; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }
    .nfe-number { display: grid; grid-template-columns: auto auto; gap: 3px 18px; min-width: 220px; padding: 14px 18px; background: #f5f8fb; border-radius: 12px; }
    .nfe-number strong { text-align: right; font-size: .88rem; }
    .party-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 1px; background: #e8e4df; border-bottom: 1px solid #e8e4df; }
    .party-card { background: #fff; padding: 20px 30px; }
    .party-card strong { display: block; margin-top: 6px; }
    .party-card p { margin: 3px 0 0; color: #637184; font-size: .82rem; }
    .nfe-table-wrap { overflow-x: auto; }
    .nfe-table { width: 100%; border-collapse: collapse; font-size: .8rem; }
    .nfe-table th { padding: 12px 10px; background: #f5f8fb; color: #596779; text-align: left; text-transform: uppercase; font-size: .64rem; letter-spacing: .06em; }
    .nfe-table td { padding: 15px 10px; border-top: 1px solid #edf1f5; vertical-align: middle; white-space: nowrap; }
    .nfe-table td:nth-child(2) { min-width: 220px; white-space: normal; }
    .nfe-table small { display: block; color: #758294; margin-top: 3px; }
    .ibs-head { color: #8a4907 !important; background: #fff2db !important; }
    .cbs-head { color: #1d58a6 !important; background: #edf4ff !important; }
    .tax-chip { display: inline-block; padding: 6px 8px; border-radius: 8px; font-weight: 750; }
    .tax-ibs { color: #8a4907; background: #fff2db; }
    .tax-cbs { color: #1d58a6; background: #edf4ff; }
    .nfe-summary { display: grid; grid-template-columns: minmax(240px, 1fr) minmax(300px, .8fr); gap: 28px; padding: 24px 30px; background: #f8fafc; border-top: 1px solid #e8e4df; }
    .explain-box { align-self: center; padding: 16px; color: #405065; background: #fff; border-left: 4px solid #f2b84b; border-radius: 8px; }
    .explain-box p { margin: 5px 0 0; font-size: .82rem; line-height: 1.5; }
    .totals-box > div { display: flex; justify-content: space-between; gap: 20px; padding: 7px 0; }
    .ibs-total { color: #8a4907; }
    .cbs-total { color: #1c5db2; }
    .grand-total { margin-top: 8px; padding-top: 13px !important; border-top: 2px solid #373230; font-size: 1.1rem; }
    .nfe-footer { padding: 11px 30px; background: #373230; color: #faf8f6; text-align: center; font-size: .72rem; }
    .stApp :is(button, a, input):focus-visible { outline: 3px solid #995005; outline-offset: 3px; }
    .stApp [data-testid="stSidebar"] :is(button,a,input):focus-visible { outline-color:#fca422; }
    @media (prefers-reduced-motion: reduce) {
        div[data-testid="stMetric"] { animation: none; }
    }
    @media (max-width: 760px) {
        .block-container { padding-top: 1rem; }
        .header-container { padding: 24px; border-radius: 16px; }
        .nfe-top, .nfe-summary { grid-template-columns: 1fr; display: grid; }
        .party-grid { grid-template-columns: 1fr; }
        .nfe-number { min-width: 0; }
    }
    </style>
    """, unsafe_allow_html=True)

# --- CACHE ---
@st.cache_resource(show_spinner=False)
def calendario_da_versao(versao):
    """Uma recarga por versão do arquivo, compartilhada entre sessões do Cloud."""
    return reload(calendario_rtc).exibir_calendario


def versao_arquivo_local(*nomes):
    for nome in nomes:
        try:
            info = Path(nome).stat()
        except FileNotFoundError:
            continue  # O motor tenta XLSX se o CSV estiver ausente.
        return nome, info.st_size, info.st_mtime_ns
    return None


@st.cache_data
def carregar_bases(versao_cadastro): return motor.carregar_base_legal(), motor.carregar_json_regras()

@st.cache_data
def carregar_tipi_cache(file, versao_arquivo): return motor.carregar_tipi(file)

def buscar_descricao_tipi(ncm, df_tipi):
    if df_tipi.empty:
        return "TIPI não carregada"
    ncm_limpo = str(ncm).replace('.', '').strip()
    try:
        resultado = None
        if ncm_limpo in df_tipi.index:
            row = df_tipi.loc[ncm_limpo]
            resultado = row.iloc[0].get('Descricao_TIPI', '') if isinstance(row, pd.DataFrame) else row.get('Descricao_TIPI', '')
        elif len(ncm_limpo) >= 4:
            posicao = ncm_limpo[:4]
            if posicao in df_tipi.index:
                row = df_tipi.loc[posicao]
                resultado = row.iloc[0].get('Descricao_TIPI', '') if isinstance(row, pd.DataFrame) else row.get('Descricao_TIPI', '')
                if resultado:
                    resultado = f"[Posição {posicao}] {resultado}"
        if pd.isna(resultado) or str(resultado).lower().strip() == 'nan':
            return "Descrição não encontrada na TIPI"
        return str(resultado)
    except (KeyError, IndexError, TypeError):
        return "Erro ao ler descrição"

# Fix #8: funções utilitárias agora vivem em utils.py
# Mantemos aliases locais para compatibilidade retroativa sem quebrar nada
formatar_ncm_pontos      = utils.formatar_ncm_pontos
calcular_fingerprint_uploads = utils.calcular_fingerprint_uploads
gerar_modelo_excel        = utils.gerar_modelo_excel
gerar_excel_final_com_links = utils.gerar_excel_final_com_links

def limpar_ncm_consulta(valor):
    valor = valor.strip()
    return valor.replace(".", "") if utils.criar_link_lei(valor) else valor


def pendencia_consulta(ncm, cfop, tipi, cfops):
    if not (len(ncm) == 8 and ncm.isascii() and ncm.isdigit()):
        return "Informe os oito dígitos da NCM, inclusive zeros à esquerda."
    if ncm not in tipi.index:
        return "NCM não localizada na TIPI ativa. Confira a vigência e a tabela utilizada."
    if cfop not in cfops:
        return "Confira o CFOP de quatro dígitos na tabela de referência."
    return ""


gerar_excel_saneamento    = utils.gerar_excel_saneamento
criar_link_lei            = utils.criar_link_lei
converter_df_para_excel   = utils.converter_df_para_excel

ns = {'ns': 'http://www.portalfiscal.inf.br/nfe'}

def processar_arquivos_com_barra(arquivos, tipo, is_zip=False, *, pacote_schema=None):
    lista = []
    erros = []
    total = len(arquivos)
    barra = st.progress(0, text="⏳ Iniciando leitura...")

    for i, arquivo in enumerate(arquivos):
        nome = arquivo.name.lower()
        try:
            if nome.endswith('.zip'):
                lista.extend(motor.processar_zip_xml(arquivo, ns, tipo, erros, pacote_schema=pacote_schema))
            else:
                tree = motor.parse_xml_seguro(arquivo, forbid_dtd=True)
                if tipo == 'SAIDA' and st.session_state.empresa_nome == "Nenhuma Empresa":
                    st.session_state.empresa_nome = motor.extrair_nome_empresa_xml(tree, ns)
                lista.extend(motor.processar_xml_detalhado(tree, ns, tipo, pacote_schema=pacote_schema))
        except (ET.ParseError, DefusedXmlException, AttributeError, TypeError, ValueError, OSError) as exc:
            erros.append(f"{arquivo.name}: {exc}")
        barra.progress((i + 1) / total, text=f"⏳ Processando {i + 1} de {total}...")

    barra.empty()
    st.session_state.erros_processamento = erros
    if erros:
        st.warning(f"{len(erros)} arquivo(s) ou item(ns) não puderam ser processados.")
        with st.expander("Ver detalhes dos erros"):
            st.code("\n".join(erros))
    else:
        st.toast(f"✅ Processamento concluído: {len(lista)} itens.", icon="🚀")
    return lista

def auditar_df(df, a_ibs, a_cbs, crt="3", url_api=None, versao_api=None, aliquotas_nominais=None):
    if df.empty: return df

    if "NCM" not in df.columns:
        import logging
        logging.error("Erro: A coluna 'NCM' não está presente no DataFrame.")
        st.error("❌ O arquivo não possui a coluna obrigatória 'NCM'. A auditoria foi cancelada.")
        return df

    crt_code = "1" if str(crt).startswith(("1", "CRT=1", "Simples Híbrido")) else "3"
    opcoes = dict(personalizado=cenario == "Cenário personalizado", semestre_hibrido=semestre_hibrido)

    with st.spinner("Analisando os itens fiscais..."):
        try:
            res_df = motor.classificar_itens_lote(
                df, mapa_lei, df_regras_json, df_tipi, a_ibs, a_cbs, crt_code, int(municipio_rtc), str(uf_rtc),
                url_api, versao_api, aliquotas_nominais, **opcoes
            )

            # Verify if any API errors or warnings occurred during simulation
            if url_api and 'Fonte Classificação' in res_df.columns:
                offline_count = (res_df['Fonte Classificação'] == "Offline (JSON Local)").sum()
                if offline_count > 0:
                    import logging
                    msg = f"{offline_count} item(ns) ficaram com estimativas locais. Consulte a situação da consulta no relatório por item."
                    logging.warning(msg)
                    st.warning(msg)

            return res_df

        except (requests.exceptions.RequestException, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
            import logging
            logging.warning("Falha durante execução de classificar_itens_lote: %s", exc)
            st.error(f"❌ Erro na consulta da API RTC em lote: {str(exc)}")

            st.warning("Consulta indisponível. A estimativa local respeita as vigências cadastradas.")
            return motor.classificar_itens_lote(
                df, mapa_lei, df_regras_json, df_tipi, a_ibs, a_cbs, crt_code, int(municipio_rtc),
                str(uf_rtc), None, None, aliquotas_nominais, **opcoes
            )


CAMPOS_ALIQUOTAS_RTC = (
    "Critério local", "Regime IBS/CBS", "CBS nominal (%)", "IBS estadual nominal (%)", "IBS municipal nominal (%)",
    "Referência das alíquotas nominais", "Início da vigência das alíquotas", "Fim da vigência das alíquotas",
)


def editar_aliquotas_nominais_rtc():
    aplicadas = st.session_state.get("rtc_aliquotas_aplicadas", ())
    versao_editor = st.session_state.get("rtc_aliquotas_editor_versao", 0)
    tipos = {
        "municipio": "string", "inicio": "datetime64[ns]", "fim": "datetime64[ns]",
        "cbs": "float64", "ibs_estadual": "float64", "ibs_municipal": "float64", "referencia": "string",
    }
    origem = pd.DataFrame([vars(regra) for regra in aplicadas], columns=list(tipos)).astype(tipos)
    inicio_rtc = motor.INICIO_ALIQUOTAS_NOMINAIS_RTC
    colunas = {
        "municipio": st.column_config.TextColumn("Município (IBGE)", max_chars=7),
        "inicio": st.column_config.DateColumn("Início", format="DD/MM/YYYY", min_value=inicio_rtc),
        "fim": st.column_config.DateColumn("Fim", format="DD/MM/YYYY", min_value=inicio_rtc),
        "cbs": st.column_config.NumberColumn("CBS (%)", min_value=0.0, max_value=100.0),
        "ibs_estadual": st.column_config.NumberColumn("IBS estadual (%)", min_value=0.0, max_value=100.0),
        "ibs_municipal": st.column_config.NumberColumn("IBS municipal (%)", min_value=0.0, max_value=100.0),
        "referencia": st.column_config.TextColumn("Referência normativa"),
    }
    with st.expander("Alíquotas nominais do RTC a partir de 2027"):
        st.caption("As vigências têm prioridade sobre o cenário personalizado. Informe a CBS aplicável e o ato de referência. Em 2027 e 2028, o IBS geral é de 0,05% estadual e 0,05% municipal (art. 344 da LC 214).")
        with st.form("rtc_aliquotas_form"):
            editadas = st.data_editor(
                origem, num_rows="dynamic", hide_index=True, column_config=colunas,
                key=f"rtc_aliquotas_editor_{versao_editor}", width="stretch",
            )
            aplicar = st.form_submit_button("Aplicar alíquotas")
            st.caption("Atalho exclusivo para o regime geral de 2027. Confira o município, os benefícios e as exceções antes de aplicar.")
            incluir_padrao = st.form_submit_button(
                f"Adicionar e aplicar CBS 10,4% e IBS 0,1% em 2027 · IBGE {municipio_rtc}"
            )
        if aplicar or incluir_padrao:
            linhas = editadas.dropna(how="all").astype(object)
            linhas = linhas.where(pd.notna(linhas), None).to_dict("records")
            if incluir_padrao:
                linhas.append(consulta_2027.padrao_2027(municipio_rtc))
            try:
                st.session_state.rtc_aliquotas_aplicadas = motor.carregar_aliquotas_nominais_rtc(linhas)
            except ValueError as erro:
                st.warning(str(erro))
            else:
                st.session_state.rtc_aliquotas_editor_versao = versao_editor + 1
                st.rerun()
        st.caption(f"Vigências aplicadas nesta sessão: {len(aplicadas)}")
    return aplicadas


def preparar_exibicao(df):
    cols_ordenadas = [
        'Chave NFe', 'Item do DF-e', 'CNPJ/CPF emitente', 'Cód. Produto', 'Descrição Produto', 'NCM', 'CFOP', 'dhEmi', 'Alerta Obrigatoriedade',
        'Novo CST', 'cClassTrib', 'DescRegra', 'Fonte Classificação', 'Status',
        'Valor', 'vICMS', 'vPIS', 'vCOFINS', 'Carga Atual',
        'vIBS', 'vCBS', 'Carga Projetada', 'Split simulado', 'Saldo após split simulado', 'Validação TIPI',
        'Data usada no cálculo RTC', 'Município usado no cálculo RTC', 'Origem do município consultado',
        'Situação da consulta RTC', 'Condições legais a conferir', *CAMPOS_ALIQUOTAS_RTC,
        'Tratamento IBS/CBS', 'Motivo Fiscal', 'Hipótese para revisão', 'Base IBS/CBS XML',
        'Base IBS/CBS Sistema', 'Adições à Base', 'Exclusões da Base', 'Composição da Base',
    ]
    if df.empty: return df
    cols_existentes = [c for c in cols_ordenadas if c in df.columns or c == 'Descrição Produto']
    if 'Produto' in df.columns:
        return df.rename(columns={'Produto': 'Descrição Produto'})[cols_existentes]
    return df[cols_existentes]




def exibir_dataframe_paginado(df, key, page_size_default=50, **kwargs):
    if df.empty:
        st.info("Nenhum registro para exibir.")
        return

    # Fix #11: filtro de busca por texto
    busca = st.text_input(
        "🔎 Filtrar registros",
        key=f"{key}_busca",
        placeholder="Digite para filtrar em qualquer coluna...",
    )
    if busca:
        mask = df.apply(lambda col: col.astype(str).str.contains(busca, case=False, na=False, regex=False))
        df = df[mask.any(axis=1)]
        if df.empty:
            st.info("Nenhum registro encontrado com o filtro aplicado.")
            return

    tamanhos = [25, 50, 100, 200]
    default_index = tamanhos.index(page_size_default) if page_size_default in tamanhos else 1
    controles = st.columns([1, 1, 3])
    with controles[0]:
        tamanho = st.selectbox(
            "Itens por página",
            tamanhos,
            index=default_index,
            key=f"{key}_page_size",
        )

    total_paginas = max(1, math.ceil(len(df) / tamanho))
    page_key = f"{key}_page"
    pagina_atual = min(max(int(st.session_state.get(page_key, 1)), 1), total_paginas)
    st.session_state[page_key] = pagina_atual
    with controles[1]:
        pagina = st.number_input(
            "Página",
            min_value=1,
            max_value=total_paginas,
            step=1,
            key=page_key,
        )

    inicio = (pagina - 1) * tamanho
    fim = min(inicio + tamanho, len(df))
    with controles[2]:
        st.caption(
            f"Exibindo {inicio + 1}–{fim} de {len(df)} registros "
            f"(página {pagina} de {total_paginas})."
        )

    # Aplica formatação de badges se houver colunas de status
    cols_status = [c for c in df.columns if 'Status' in c or 'Validação' in c or 'Alerta' in c]
    df_page = df.iloc[inicio:fim]

    if cols_status:
        def color_status(val):
            if not isinstance(val, str): return ""
            v = val.upper()
            if '✅' in v or 'VERDE' in v or 'OK' in v or 'PERMITIDO' in v:
                return 'background-color: #D5F5E3; color: #196F3D; font-weight: bold; text-align: center;'
            if 'REDUZIDA' in v or 'ALERTA' in v or '⚠️' in v:
                return 'background-color: #FEF9E7; color: #D68910; font-weight: bold; text-align: center;'
            if '❌' in v or 'DIVERGENTE' in v or 'DIFERENTE' in v or 'ERRO' in v or '🚨' in v:
                return 'background-color: #FADBD8; color: #943126; font-weight: bold; text-align: center;'
            if 'ZERO' in v or 'IMUNE' in v or 'NÃO INCIDÊNCIA' in v or 'SIMPLES' in v:
                return 'background-color: #EBF5FB; color: #2874A6; font-weight: bold; text-align: center;'
            return ""

        st.dataframe(df_page.style.map(color_status, subset=cols_status), width='stretch', **kwargs)
    else:
        st.dataframe(df_page, width='stretch', **kwargs)

def conectar_calculadora():
    status = motor.status_calculadora_local()
    if not status:
        st.warning("Calculadora oficial indisponível no servidor. A análise permanece local, sem confirmação RTC.")
        st.caption("Para usar o módulo offline, execute o portal e a Calculadora no mesmo computador. "
                   "O Streamlit Cloud não acessa o serviço instalado no seu PC.")
        return None, None
    versao = status.get("versaoDbLocal") or status.get("versaoDb") or status.get("versaoApp")
    if str(status.get("ambiente", "")).lower() in ("apr", "piloto", "homologacao", "homologação") or not motor.conferir_amostra_local_rtc(versao):
        st.warning("Calculadora local não habilitada. Ambiente de teste ou cálculo de controle de 10/12/2026 "
                   "sem confirmação. Confira a base de produção. A análise permanece local.")
        return None, None
    if status.get("versaoDbLocal"):
        st.caption(f"Base local {versao} · {status.get('dataDbLocal', '')}")
    else:
        st.caption(f"Calculadora {versao} · atualização da base não verificada")
    if status.get("dbAtualizada") is False:
        st.warning("Existe atualização disponível para a base da Calculadora.")
    return motor.URL_API_RTC_LOCAL, versao


def navegar(destino):
    st.session_state.pagina = destino


def manter_auditoria():
    for tipo in ("SAIDA", "ENTRADA", "sped"):
        st.session_state["aberta_"+tipo] = False


# --- SIDEBAR ---
with st.sidebar:
    st.markdown("""
    <div class="sidebar-brand">
      <div class="brand-mark">NASCEL</div>
      <strong>Auditoria Fiscal</strong>
      <span>Reforma tributária · IBS & CBS</span>
    </div>
    """, unsafe_allow_html=True)
    st.caption("ÁREA DE TRABALHO")
    inicio, auditor, consultas, visualizador, config = (
        "🏠 Início", "📂 Auditoria XML", "🔎 Consultas fiscais", "📄 Visualizador DANFE", "⚙️ Configurações"
    )
    pagina = st.radio("Área de trabalho", [inicio, auditor, consultas, visualizador, config],
                      key="pagina", on_change=manter_auditoria, label_visibility="collapsed")
    modo_app = pagina
    if pagina == auditor:
        modo_app = "📊 Auditoria & Reforma"
    elif pagina == visualizador:
        modo_app = "📄 Visualizador DANFE RTC"
    elif pagina == consultas:
        modo_app = st.selectbox("Consulta", ["🔍 Consultor de Classificação", "📑 CBS e IPI 2027", "Vínculos fiscais", "Reforma Tributária Explicada"])
    elif pagina == config:
        with st.expander("Ferramentas adicionais"):
            modo_app = st.selectbox("Abrir", ["Bases e preferências", "🧾 Prévia de NF-e", "🧮 Simulador DF-e & Apuração"])
    st.divider()
    cenario = "Referência de teste 2026"
    uploaded_tipi = None

    if st.session_state.empresa_nome != "Nenhuma Empresa" and modo_app == "📊 Auditoria & Reforma":
        st.success(f"🏢 {st.session_state.empresa_nome}")

    semestre_hibrido = None
    regime_tributario = "CRT=3 (Regime Normal)"
    aliq_ibs, aliq_cbs = 0.1, 0.9
    municipio_rtc, uf_rtc = 4314902, "RS"
    url_api_selecionada = None
    versao_api_rtc = None

    if modo_app in ("📊 Auditoria & Reforma", "🔍 Consultor de Classificação"):
        with st.expander("⚙️ Parâmetros fiscais"):
            regime_tributario = st.selectbox(
                "Regime tributário",
                ["CRT=3 (Regime Normal)", "CRT=1 (Simples Nacional)", "Simples Híbrido (IBS/CBS por fora)"]
            )

            if regime_tributario.startswith("Simples Híbrido") and modo_app != "🔍 Consultor de Classificação":
                cnpj_opcao = st.text_input("CNPJ do emitente com opção regular", max_chars=14).strip().upper()
                ano_opcao = st.number_input("Ano da opção", min_value=2027, step=1)
                semestre = st.selectbox("Semestre da opção", [1, 2])
                if (ano_opcao, semestre) == (2027, 1):
                    st.caption(orientacoes_2027.SIMPLES)
                if len(cnpj_opcao) == 14 and cnpj_opcao.isascii() and cnpj_opcao.isalnum():
                    if st.checkbox("Confirmo a opção regular para este CNPJ e semestre",
                                   key=f"opcao_{cnpj_opcao}_{ano_opcao}_{semestre}"):
                        semestre_hibrido = (ano_opcao, semestre, cnpj_opcao)
                st.caption("Somente saídas com chave do emitente e CRT 1. Confirme a opção com documentação.")

            cenario = st.radio(
                "Alíquotas da estimativa local", ["Referência de teste 2026", "Cenário personalizado"],
                horizontal=True,
            )
            val_ibs, val_cbs = (0.1, 0.9) if cenario == "Referência de teste 2026" else (0.1, float(consulta_2027.CBS_PADRAO))
            st.caption("A estimativa local não comprova recolhimento nem aplica automaticamente a dispensa da transição.")
            if cenario == "Cenário personalizado":
                st.caption("Valores iniciais do regime geral de 2027. O cenário personalizado também afeta outras datas sem cadastro.")
            if cenario == "Referência de teste 2026":
                st.caption("Para 2027 em diante, revise a CBS e a divisão do IBS entre estado e município. Sem cadastro vigente, o valor fica pendente.")
            c1, c2 = st.columns(2)
            with c1:
                aliq_ibs = st.number_input("IBS (%)", 0.0, 50.0, val_ibs, 0.01, disabled=cenario == "Referência de teste 2026", key=f"ibs_{cenario}")
            with c2:
                aliq_cbs = st.number_input("CBS (%)", 0.0, 50.0, val_cbs, 0.01, disabled=cenario == "Referência de teste 2026", key=f"cbs_{cenario}")

    if modo_app in ("📊 Auditoria & Reforma",):
        with st.expander("🔌 Destino e integração RTC"):
            fonte_rtc = st.selectbox("Origem do cálculo RTC", [
                "Estimativa local", "Calculadora oficial local",
            ])
            if fonte_rtc == "Calculadora oficial local":
                url_api_selecionada, versao_api_rtc = conectar_calculadora()
            st.caption("A Receita disponibiliza o cálculo integrado pelo módulo offline. "
                       "Para conferir NCM e cClassTrib, abra Consultas fiscais → Vínculos fiscais.")
            municipio_rtc = st.number_input(
                "Cód. IBGE do destino",
                min_value=1000000, max_value=9999999, value=4314902, step=1,
                help="Usado quando o documento não informa cMunFGIBS.",
            )
            uf_rtc = motor.UF_POR_IBGE.get(str(municipio_rtc)[:2], "")
            if not uf_rtc:
                st.warning("Informe um código IBGE com prefixo de UF válido para consultar o RTC.")
                st.stop()
    if pagina == config:
        with st.expander("Atualizar TIPI da sessão"):
            nova_tipi = st.file_uploader("TIPI", type=["xlsx","csv"], key=f"tipi_{st.session_state.uploader_key}")
            if nova_tipi:
                st.session_state.tipi_ativa = nova_tipi
            if st.button("Restaurar TIPI do projeto"):
                st.session_state.pop("tipi_ativa", None)
                st.session_state.uploader_key += 1
                st.rerun()
    uploaded_tipi = st.session_state.get("tipi_ativa")
    if st.button("Limpar sessão", type="secondary", use_container_width=True):
        reset_all()
        st.rerun()

    if modo_app == "🧮 Simulador DF-e & Apuração":
        st.caption("SIMULAÇÃO RTC")
        sim_reset, sim_exemplo = st.columns(2)
        if sim_reset.button("Resetar", key="global_sim_reset", width="stretch", help="Limpa documentos, ajustes e eventos do simulador."):
            simulador_ui.resetar_simulacao()
            st.rerun()
        if sim_exemplo.button("Exemplo", key="global_sim_example", width="stretch", help="Carrega o cenário integrado com as três empresas de exemplo."):
            simulador_ui.carregar_cenario()
            st.rerun()

    if modo_app in ("📊 Auditoria & Reforma", "🔍 Consultor de Classificação", "Bases e preferências", "Vínculos fiscais"):
        versao_cadastro = versao_arquivo_local("classificacao_tributaria.json")
        versao_tabela = None if uploaded_tipi else versao_arquivo_local("tipi.csv", "tipi.xlsx")
        mapa_lei, df_regras_json = carregar_bases(versao_cadastro)
        df_tipi = carregar_tipi_cache(uploaded_tipi, versao_tabela)

aliquotas_nominais_rtc = ()
if modo_app in ("📊 Auditoria & Reforma",):
    aliquotas_nominais_rtc = editar_aliquotas_nominais_rtc()

# ==============================================================================
if pagina == inicio:
    st.markdown("""
    <div class="header-container"><div class="main-header">Nascel Auditor Fiscal</div>
    <div class="sub-header">Auditoria de NF-e e NFC-e · Reforma Tributária</div></div>
    """, unsafe_allow_html=True)
    for col, destino in zip(st.columns(3), (auditor, consultas, visualizador)):
        col.button(destino, on_click=navegar, args=(destino,), width="stretch",
                   type="primary" if destino == auditor else "secondary")
    exibir_calendario = calendario_da_versao(versao_arquivo_local("calendario_rtc.py"))
    exibir_calendario()
    orientacoes_2027.exibir(st)
    st.caption("Bases de referência · CFOP 2.10 de 04/09/2026 · cClassTrib 1.80 de 23/12/2026 · TIPI de novembro de 2026")
elif modo_app == "Reforma Tributária Explicada":
    biblioteca_rtc.exibir_biblioteca(st)
elif modo_app in ("Bases e preferências", "Vínculos fiscais"):
    st.header("Integridade das bases" if pagina == config else "Vínculos fiscais")
    st.markdown(f"[Portal Nacional da NF-e]({auditoria.PORTAL}) · CFOP 2.10 e cClassTrib 1.80")
    with st.expander("Versões das bases e vigências · revisão de 30/12/2026"):
        st.table(pd.DataFrame([
            ("CST e cClassTrib", "1.80 · 182 códigos", "23/12/2026 · implantação até 04/01/2027"),
            ("Imposto Seletivo", "IT 2026.004 · 149 linhas NCM/EX", "18/12/2026 · conferir operação"),
            ("CBS e compras públicas", "IT 2026.002 v2.00 e 2026.005 v1.00", "2027 · conferir regime"),
            ("Esquemas NF-e", "010i v1.03 · 21/12/2026", "Campos das NT 012/013 pendentes de XSD"),
            ("Vínculos CFOP × NCM", "Amostra histórica", "12/12/2026 · consultar RTC por operação"),
        ], columns=["Base","Versão","Referência"]))
        st.caption("Referências locais. A consulta oficial depende da disponibilidade da Receita.")
    st.caption("Conferência da base local por vigência, CST, reduções e modelos. "
               "CFOP e NCM isolados não comprovam um enquadramento tributário.")
    ref = auditoria.referencia()
    if pagina == config:
        st.write(f"{len(ref['cfop'])} CFOP · {len(df_regras_json)} classificações · {len(motor.carregar_base_legal())} códigos ou prefixos dos anexos principais")
        inconsistencias = auditoria.verificar_bases(df_regras_json, df_tipi)
        if inconsistencias.empty:
            st.success("Sem divergências nos controles de integridade executados.")
        else:
            st.warning(f"{len(inconsistencias)} referências para revisar.")
            st.dataframe(inconsistencias, hide_index=True, width="stretch")
        with st.expander("Conferência oficial de 12/12/2026 · 502 pares compatíveis"):
            st.caption("Amostra histórica dos benefícios estimados com CFOP 5102 a partir das descrições da TIPI do projeto. "
                       "A Receita consultou apenas NCM, cClassTrib e data. Para outro contexto, use Consultas fiscais → Vínculos fiscais.")
            conferidos = auditoria.verificacao_rtc_2026()
            exibir_dataframe_paginado(conferidos, "auditoria_base_rtc")
            if st.button("Preparar conferência de bases"):
                st.download_button("Baixar conferência de bases", auditoria.planilha({
                    "Aplicabilidade RTC": conferidos, "Pendências locais": inconsistencias,
                    "CFOP": pd.DataFrame.from_dict(ref["cfop"], orient="index").rename_axis("CFOP").reset_index(),
                    "Classificações": pd.DataFrame.from_dict(ref["classificacoes"], orient="index").rename_axis("cClassTrib").reset_index(),
                }), "Nascel_Bases.xlsx")
        st.caption("Escolha os parâmetros fiscais e o destino na barra lateral da auditoria. O recarregamento lê os arquivos locais.")
        if st.button("Recarregar tabelas locais"):
            carregar_bases.clear()
            carregar_tipi_cache.clear()
            auditoria.referencia.cache_clear()
            tr.tabelas.cache_clear()
            consulta_2027.indice.clear()
            st.session_state.versao_bases = st.session_state.get("versao_bases", 0) + 1
            st.rerun()
    else:
        a, b, c, d = st.columns(4)
        cf = a.text_input("CFOP", "5102").strip().replace(".", "")
        ncm = b.text_input("NCM", placeholder="0000.00.00").strip().replace(".", "")
        cst = c.text_input("CST IBS/CBS", max_chars=3).strip()
        codigo = d.text_input("cClassTrib", max_chars=6).strip()
        data = st.date_input("Emissão", date.today())
        modelo = st.selectbox("Modelo", ["55", "65"])
        st.write(ref["cfop"].get(cf, {}).get("titulo", "CFOP não localizado"))
        if codigo and auditoria.CLASSE in df_regras_json:
            linha = df_regras_json[df_regras_json[auditoria.CLASSE] == codigo]
            if not linha.empty:
                registro = linha.iloc[0]
                st.write(registro["Descrição do Código da Classificação Tributária"])
                st.caption(f"Tabela 1.80 · CST {registro[auditoria.CST]} para cClassTrib {codigo} · "
                           f"{registro['Descrição da Situação Tributária']}. Confira a vigência na emissão.")
        origem_vinculo = st.selectbox("Conferência de aplicabilidade RTC", [
            "Somente bases locais", "Dados abertos da Receita", "Calculadora oficial local"])
        url_vinculo, versao_vinculo = None, None
        if origem_vinculo == "Dados abertos da Receita":
            st.caption("Teste com exemplo público. Ao conferir, a consulta envia somente NCM, cClassTrib e data.")
            if motor.testar_dados_abertos_rtc():
                url_vinculo = motor.URL_API_RTC_OFICIAL
                st.caption("Dados abertos disponíveis no último teste. Confira o retorno de cada item.")
            else:
                st.warning("Dados abertos indisponíveis ou sem resposta válida. A conferência usará as bases locais. "
                           "A aplicabilidade ficará pendente. Novo teste disponível em até um minuto.")
                st.markdown("[Consultar avisos do Portal RTC](https://consumo.tributos.gov.br/)")
        elif origem_vinculo == "Calculadora oficial local":
            url_vinculo, versao_vinculo = conectar_calculadora()
        with st.expander("Verificar arquivo de vínculos · CSV ou Excel"):
            st.caption("Colunas CFOP, NCM, CST e cClassTrib em formato texto, com zeros à esquerda. "
                       "Use CSV UTF-8 separado por ponto e vírgula ou XLSX. A data, o modelo e a opção de consulta acima valem para todo o arquivo.")
            arq = st.file_uploader("Cadastro de vínculos", type=["csv", "xlsx"])
            if arq and st.button("Conferir arquivo"):
                try:
                    cadastro = (pd.read_csv(arq, sep=";", dtype=str, encoding="utf-8-sig", keep_default_na=False)
                                if arq.name.lower().endswith(".csv") else pd.read_excel(arq, dtype=str, keep_default_na=False))
                    revisados = auditoria.revisar_cadastro(cadastro, df_tipi, data, modelo,
                                                           url_vinculo, versao_vinculo)
                except (ValueError, OSError, KeyError, zipfile.BadZipFile) as erro:
                    st.warning(f"Não foi possível conferir o cadastro. {erro}")
                else:
                    st.dataframe(revisados.head(100), hide_index=True, width="stretch")
                    st.caption(f"Prévia de até 100 linhas · {len(revisados)} registros no relatório")
                    st.download_button("Baixar conferência", auditoria.planilha({"Vínculos": revisados}), "Nascel_Vinculos.xlsx")
        if st.button("Conferir vínculos", type="primary"):
            erros, avisos = auditoria.conferir_vinculo(cf, ncm, cst, codigo, data, modelo, df_tipi)
            if url_vinculo:
                status = motor.conferir_vinculos_ncm_rtc(pd.DataFrame([{"NCM": ncm, "XML_cClass": codigo,
                    "dhEmi": data.isoformat()}]), url_vinculo, versao_vinculo)[0]
                st.write("Aplicabilidade no RTC", status)
                if status == "Incompatível":
                    erros.append("NCM incompatível com a classificação no RTC")
                elif status != "Compatível":
                    avisos.append("Vínculo pendente de conferência oficial")
            else:
                avisos.append("Vínculo NCM e cClassTrib pendente de conferência oficial. Sem consulta RTC nesta análise.")
            for msg in erros:
                st.error(msg)
            for msg in avisos:
                st.warning(msg)
            if not erros and not avisos:
                st.success("Sem conflito nos controles executados. Confira os requisitos da operação.")
elif modo_app == "📊 Auditoria & Reforma":
    st.header("Auditoria XML")
    st.caption("NF-e e NFC-e · Arquivos XML ou ZIP, inclusive eventos processados de cancelamento.")
    with st.expander("Validação e parâmetros avançados"):
        pacote_schema = st.selectbox("Pacote XSD", (None, *rtc_validacao.PACOTES_XSD),
                                     format_func=lambda p: p or "Automático por vigência em produção")
        conferir_ncm = bool(url_api_selecionada) and st.checkbox("Consultar aplicabilidade oficial de NCM e cClassTrib")
    versao_tipi = (st.session_state.get("versao_bases", 0), versao_cadastro,
                   calcular_fingerprint_uploads([uploaded_tipi]) if uploaded_tipi else versao_tabela)
    c_saida, c_entrada, c_sped = st.columns(3)

    with c_saida:
        st.markdown("#### 📤 1. Vendas (XML)")
        vendas_files = st.file_uploader("XMLs ou ZIP", type=['xml', 'zip'], accept_multiple_files=True, key=f"v_{st.session_state.uploader_key}", label_visibility="collapsed")
        if vendas_files: st.markdown(f'<div class="file-success">✅ {len(vendas_files)} Arq.</div>', unsafe_allow_html=True)

    with c_entrada:
        st.markdown("#### 📥 2. Compras (XML)")
        compras_files = st.file_uploader("XMLs ou ZIP", type=['xml', 'zip'], accept_multiple_files=True, key=f"c_{st.session_state.uploader_key}", label_visibility="collapsed")
        if compras_files: st.markdown(f'<div class="file-success">✅ {len(compras_files)} Arq.</div>', unsafe_allow_html=True)

    with c_sped:
        st.markdown("#### 📝 3. SPED (TXT)")
        sped_file = st.file_uploader("Fiscal ou Contrib.", type=['txt'], accept_multiple_files=False, key=f"s_{st.session_state.uploader_key}", label_visibility="collapsed")
        if sped_file: st.markdown(f'<div class="file-success">✅ SPED OK</div>', unsafe_allow_html=True)

    for arquivos, tipo, chave, campo in (
        (vendas_files, "SAIDA", "last_xml_vendas", "xml_vendas_df"),
        (compras_files, "ENTRADA", "last_xml_compras", "xml_compras_df"),
    ):
        assinatura = (calcular_fingerprint_uploads(arquivos), pacote_schema)
        if arquivos and st.session_state.get(chave) != assinatura:
            barra = st.progress(0, text="Lendo documentos")
            dados, eventos, erros = auditoria.ler_documentos(arquivos, tipo, pacote_schema, barra.progress)
            barra.empty()
            st.session_state[campo] = dados
            st.session_state[chave] = assinatura
            st.session_state["eventos_"+tipo] = eventos
            st.session_state["erros_"+tipo] = erros
            if tipo == "SAIDA":
                nomes = dados["Emitente"].unique() if not dados.empty else []
                st.session_state.empresa_nome = nomes[0] if len(nomes)==1 and nomes[0] else "Auditoria de documentos"
        if not arquivos and st.session_state.get(chave) and not st.session_state.get("aberta_"+tipo):
            st.caption(f"{tipo} · {len(st.session_state[campo])} itens mantidos na sessão. Para trocar o XSD, reenvie os arquivos.")
        if not arquivos and st.session_state.get(chave) and st.session_state.get("aberta_"+tipo):
            st.session_state[campo] = pd.DataFrame()
            if tipo == "SAIDA":
                st.session_state.empresa_nome = "Nenhuma Empresa"
            st.session_state.pop("eventos_"+tipo, None)
            st.session_state.pop("erros_"+tipo, None)
            st.session_state.pop(chave, None)
        st.session_state["aberta_"+tipo] = bool(arquivos)
        if chave not in st.session_state:
            st.session_state[chave] = None
        if erros := st.session_state.get("erros_"+tipo):
            with st.expander(f"{tipo} · {len(erros)} falha(s) de leitura"):
                st.code("\n".join(erros))
    eventos = st.session_state.get("eventos_SAIDA", []) + st.session_state.get("eventos_ENTRADA", [])
    if eventos:
        eventos = tr.validar_eventos(eventos,st.session_state.xml_vendas_df,st.session_state.xml_compras_df)
        with st.expander(f"{len(eventos)} evento(s) processado(s) · assinatura não verificada"):
            st.dataframe(pd.DataFrame(eventos), hide_index=True)
    vendas_ativas, fora_v = auditoria.separar_documentos(st.session_state.xml_vendas_df, eventos)
    compras_ativas, fora_c = auditoria.separar_documentos(st.session_state.xml_compras_df, eventos)
    retirados = pd.concat([fora_v, fora_c], ignore_index=True)
    separar_proprias = False
    if vendas_ativas.empty != compras_ativas.empty:
        lote = compras_ativas if vendas_ativas.empty else vendas_ativas
        if auditoria.lote_misto_proprio(lote):
            entradas = lote.loc[lote["tpNF"].eq("0"), "Chave NFe"].nunique()
            saidas = lote.loc[lote["tpNF"].eq("1"), "Chave NFe"].nunique()
            st.info(f"Lote misto do mesmo emitente · {entradas} notas de entrada e {saidas} de saída. "
                    "Para documentos de terceiros, mantenha o fluxo escolhido no envio.")
            separar_proprias = st.checkbox(
                "São notas de emissão própria. Separar entradas e saídas pelo tpNF.",
                key=f"separar_proprias_{st.session_state.last_xml_vendas}_{st.session_state.last_xml_compras}",
            )
            if separar_proprias:
                vendas_ativas, compras_ativas = auditoria.separar_emissao_propria(lote)
    if not sped_file and not st.session_state.get("aberta_sped") and st.session_state.get("last_sped_m1"):
        st.caption("SPED mantido nesta sessão. Use Limpar sessão antes de trocar de empresa.")
    if not sped_file and st.session_state.get("aberta_sped"):
        st.session_state.sped_vendas_df = pd.DataFrame()
        st.session_state.sped_compras_df = pd.DataFrame()
        st.session_state.pop("last_sped_m1", None)
    st.session_state.aberta_sped = bool(sped_file)
    fingerprint_sped = calcular_fingerprint_uploads([sped_file] if sped_file else [])
    if sped_file and st.session_state.get('last_sped_m1') != fingerprint_sped:
        with st.spinner("Processando SPED Universal..."):
            nome, vendas, compras = motor.processar_sped_geral(sped_file)
            st.session_state.empresa_nome = nome
            st.session_state.sped_vendas_df = pd.DataFrame(vendas) if vendas else pd.DataFrame(columns=cols_padrao)
            st.session_state.sped_compras_df = pd.DataFrame(compras) if compras else pd.DataFrame(columns=cols_padrao)
            st.session_state.last_sped_m1 = fingerprint_sped
            st.rerun()

    # Fix #1: cache de auditar_df por fingerprint dos dados + alíquotas
    _aliq_key = (round(aliq_ibs, 4), round(aliq_cbs, 4))

    def auditar_com_cache(df_source, estado_key, aliq_ibs_frac, aliq_cbs_frac, url_api):
        """Só re-classifica quando o conteúdo do DF ou as alíquotas mudarem."""
        dados_hash = (pd.util.hash_pandas_object(df_source, index=True).sum(), int(municipio_rtc), str(uf_rtc))
        cache_key = f"{estado_key}_cache"
        cache_aliq_key = f"{estado_key}_aliq"
        cache_crt_key = f"{estado_key}_crt"
        cache_url_key = f"{estado_key}_url"
        fonte_cache = ("biblioteca-v1", separar_proprias, url_api, versao_api_rtc, aliquotas_nominais_rtc, semestre_hibrido, cenario, versao_tipi, pacote_schema)
        if (
            st.session_state.get(cache_key) != dados_hash
            or st.session_state.get(cache_aliq_key) != (aliq_ibs_frac, aliq_cbs_frac)
            or st.session_state.get(cache_crt_key) != regime_tributario
            or st.session_state.get(cache_url_key) != fonte_cache
        ):
            if df_source.empty:
                resultado = df_source
            else:
                resultado = pd.concat([
                    auditar_df(df_source.iloc[i:i+500], aliq_ibs_frac, aliq_cbs_frac, regime_tributario,
                               url_api, versao_api_rtc, aliquotas_nominais_rtc)
                    for i in range(0, len(df_source), 500)
                ], ignore_index=True)
            st.session_state[cache_key] = dados_hash
            st.session_state[cache_aliq_key] = (aliq_ibs_frac, aliq_cbs_frac)
            st.session_state[cache_crt_key] = regime_tributario
            st.session_state[cache_url_key] = fonte_cache
            st.session_state[f"{estado_key}_resultado"] = resultado
        return st.session_state.get(f"{estado_key}_resultado", df_source)

    df_xml_v  = auditar_com_cache(vendas_ativas,  "xml_v",  aliq_ibs/100, aliq_cbs/100, url_api_selecionada)
    df_xml_c  = auditar_com_cache(compras_ativas,  "xml_c",  aliq_ibs/100, aliq_cbs/100, url_api_selecionada)
    df_sped_v = st.session_state.sped_vendas_df
    df_sped_c = st.session_state.sped_compras_df
    df_final_v = df_xml_v if separar_proprias or not st.session_state.xml_vendas_df.empty else auditar_com_cache(
        df_sped_v, "sped_v", aliq_ibs/100, aliq_cbs/100, url_api_selecionada)
    df_final_c = df_xml_c if separar_proprias or not st.session_state.xml_compras_df.empty else auditar_com_cache(
        df_sped_c, "sped_c", aliq_ibs/100, aliq_cbs/100, url_api_selecionada)
    tem_dados = not df_final_v.empty or not df_final_c.empty

    if tem_dados:
        pendentes = sum(int(d["Carga Projetada"].isna().sum()) for d in (df_final_v, df_final_c) if not d.empty)
        if pendentes:
            st.warning(f"{pendentes} item(ns) sem projeção. Totais suspensos. Consulte Critério local em Tributação.")
    if not tem_dados and retirados.empty and not eventos:
        st.caption("Importe os documentos para iniciar. As informações ficam nesta sessão até a limpeza ou o encerramento.")
    if tem_dados or not retirados.empty:
        if not retirados.empty:
            st.warning(f"{len(retirados)} item(ns) fora da apuração por duplicidade ou evento de cancelamento.")
            with st.expander("Itens excluídos"):
                exibir_dataframe_paginado(retirados, "fora")
        origens = [d for d in (df_xml_v, df_xml_c) if not d.empty]
        if origens:
            chave_revisao = ("transicao-atos-30-31", separar_proprias, conferir_ncm, url_api_selecionada, versao_api_rtc, pacote_schema, versao_tipi,
                             st.session_state.last_xml_vendas, st.session_state.last_xml_compras,
                             regime_tributario, semestre_hibrido, municipio_rtc, aliquotas_nominais_rtc, cenario, _aliq_key)
            if st.session_state.get("revisao_chave") != chave_revisao:
                with st.spinner("Conferindo vínculos, XML e tributos..."):
                    st.session_state.revisao = pd.concat([
                        auditoria.relatorio_itens(d.iloc[i:i+500], df_regras_json, df_tipi,
                            url_api_selecionada if conferir_ncm else None, versao_api_rtc,
                            (*CAMPOS_ALIQUOTAS_RTC, "Unidade Comercial"))
                        for d in origens for i in range(0, len(d), 500)
                    ], ignore_index=True)
                    orientacoes_2027.anotar_relatorio(st.session_state.revisao)
                    st.session_state.revisao_chave = chave_revisao
            revisao = st.session_state.revisao
            contagem = revisao["Resultado"].value_counts()
            revisar = auditoria.filtrar_pendencias(revisao, "Revisão fiscal")
            indicadores = st.columns(4)
            indicadores[0].metric("Itens XML", len(revisao))
            for col, nome in zip(indicadores[1:], ("Conferido", "Divergência", "Atenção")):
                col.metric(nome, int(contagem.get(nome, 0)))
        else:
            revisao = pd.DataFrame()
            st.info("Sem itens XML ativos. O SPED isolado permite apenas estimativas.")
        painel = st.radio("Resultado da auditoria", ["Resumo", "Divergências", "Tributação", "Fornecedores", "Relatórios"],
                          horizontal=True, label_visibility="collapsed")
        if painel == "Resumo":
            if not revisao.empty:
                taxa = 100 * contagem.get("Conferido", 0) / len(revisao)
                if conferir_ncm:
                    st.progress(min(1.0, taxa/100), text=f"Índice de conferência · {taxa:.1f}/100")
                else:
                    st.caption("Índice de conferência indisponível no modo sem validação de vínculos.")
                st.caption("Percentual de itens conferidos pelos controles ativos. Pendências ficam fora do numerador. "
                           "Conferido exige XSD, cálculo comparável e vínculo RTC. O índice não certifica a regularidade fiscal.")
                if revisao["Vínculo NCM e cClassTrib no RTC"].eq("Consulta indisponível").any():
                    st.warning("A consulta oficial falhou para parte dos itens. Confira os achados locais.")
                if not conferir_ncm:
                    st.info("Para confirmar a aplicabilidade por NCM e data, escolha uma Calculadora em Destino e integração RTC e ative a consulta oficial.")
                locais = revisao["Matemática local"]
                st.caption(f"Matemática do XML · {locais.eq('Conferida').sum()} conferidos · "
                           f"{locais.str.startswith('Divergência').sum()} divergentes · "
                           f"{len(locais) - locais.str.startswith(('Conferida', 'Divergência')).sum()} parciais ou sem verificação. "
                           "Usa a base e as alíquotas declaradas, sem confirmar o enquadramento fiscal.")
                if not revisar.empty:
                    with st.expander(f"Revisão fiscal da operação · {len(revisar)} itens em "
                                     f"{revisar['Chave NF-e'].nunique()} notas"):
                        st.caption("Confira a natureza da operação antes de concluir a análise da base e do enquadramento.")
                        exibir_dataframe_paginado(revisar[["Número NF-e", "Item", "CFOP", "Natureza da operação",
                                                           "Motivo Fiscal", "XML_cClass", "Matemática local"]], "revisao_operacao")
                notas_fin, fornecedores_fin = tr.financeiro(revisao)
                if not notas_fin.empty:
                    risco = notas_fin["Possível repasse"].sum(min_count=1)
                    with st.expander("Destaque e cobrança · " + ("sem comparação" if pd.isna(risco) else
                            f"R$ {risco:,.2f}".translate(str.maketrans(",.",".,")) + " em possíveis repasses"), expanded=pd.notna(risco) and risco > 0):
                        st.caption("Até 28/02/2027, compare vNF com pagamentos menos troco e duplicatas. "
                                   "A diferença igual ao destaque é um indício. Confirme no financeiro. Cada nota conta uma vez.")
                        exibir_dataframe_paginado(notas_fin,"financeiro_notas")
                futuro = correcoes_xml.previa_totais(revisao)
                if not futuro.empty:
                    with st.expander(f"Prévia 2027 · totais em {futuro['Chave NF-e'].nunique()} notas"):
                        st.caption("Preço final em 05/04/2027. Para vItem e vNFTot, Produção em 26/04/2027 e homologação em 29/03/2027. "
                                   "Não altera os resultados das notas anteriores. O detalhe está no relatório de correções.")
                        st.dataframe(futuro.groupby("Campo XML").agg(
                            Registros=("Item","size"), Notas=("Chave NF-e","nunique")).reset_index(), hide_index=True)
                st.markdown("#### Motivos mais frequentes")
                motivos = revisao["Achados"].str.split(" | ", regex=False).explode()
                st.dataframe(motivos[motivos.ne("")].value_counts().head(8).rename_axis("Motivo").reset_index(name="Itens"),
                             hide_index=True, width="stretch")
            for lado, xml, sped in (("Saídas", df_xml_v, df_sped_v), ("Entradas", df_xml_c, df_sped_c)):
                if not xml.empty and not sped.empty:
                    cruzado = auditoria.cruzar(xml, sped)
                    st.markdown(f"#### {lado} · XML × SPED · {len(cruzado)} diferenças")
                    st.caption("Soma do valor de produtos por chave. Campo vazio indica ausência nessa origem.")
                    if not cruzado.empty:
                        exibir_dataframe_paginado(cruzado, "cross_" + lado)
                    itens_sped = auditoria.cruzar_itens(xml, sped)
                    if not itens_sped.empty:
                        with st.expander(f"{len(itens_sped)} item(ns) a revisar no C170 · {lado}"):
                            st.caption("Confira a numeração do item, NCM e valor. O CFOP é comparado apenas nas saídas.")
                            exibir_dataframe_paginado(itens_sped, "cross_itens_" + lado)
            if tem_dados:
                with st.expander("Estimativa de impacto e créditos potenciais"):
                    if pendentes:
                        st.warning("Projeção incompleta. Totais suspensos.")
                    else:
                        deb, cred = (d["Carga Projetada"].sum() if not d.empty else 0 for d in (df_final_v, df_final_c))
                        atual = df_final_v["Carga Atual"].sum() if not df_final_v.empty else 0
                        st.write(f"Carga atual de saídas R$ {atual:,.2f} · Projeção R$ {deb:,.2f} · Entradas R$ {cred:,.2f}")
                        st.caption("Os valores de entrada não comprovam direito ao crédito nem extinção do débito.")
        elif painel in ("Divergências", "Fornecedores") and revisao.empty:
            st.info("Sem itens XML ativos para este painel.")
        elif painel == "Divergências" and not revisao.empty:
            filtro = st.selectbox("Mostrar", ["Todas as pendências", "Divergência", "Revisão fiscal", "Atenção"])
            pend = auditoria.filtrar_pendencias(revisao, filtro)
            cols = ["Resultado","Número NF-e","Item","Divergências fiscais","Avisos e pendências","Matemática local","Comparação RTC","Chave NF-e","Produto","NCM","CFOP","Descrição CFOP",
                    "XML_CST_RTC","XML_cClass","CST da tabela","Vínculo NCM e cClassTrib no RTC"]
            if filtro == "Revisão fiscal":
                cols[3:3] = ["CFOP", "Natureza da operação", "Motivo Fiscal"]
                cols.remove("Descrição CFOP")
                cols = list(dict.fromkeys(cols))
            if pend.empty:
                st.info("Sem itens neste filtro.")
            else:
                exibir_dataframe_paginado(pend.filter(items=cols), "pendencias")
                with st.expander("Entender a regra do item"):
                    numero_consulta = st.text_input("Número da NF-e para consulta", key="nf_lei_xml").strip()
                    candidatos = pend.loc[pend["Número NF-e"].astype(str).eq(numero_consulta)] if numero_consulta else pend
                    if candidatos.empty:
                        st.info("Nenhum item desta nota no filtro atual.")
                        st.stop()
                    if len(candidatos) > 200:
                        st.caption("Mostrando os primeiros 200 itens. Informe a NF-e para localizar outra nota.")
                    opcoes = candidatos.head(200)
                    pos = st.selectbox("Nota e item", range(len(opcoes)), format_func=lambda i:
                        f"NF-e {opcoes.iloc[i]['Número NF-e']} · item {opcoes.iloc[i]['Item']} · {opcoes.iloc[i]['Produto']}",
                        key="item_lei_xml")
                    item = opcoes.iloc[pos]
                    st.write(item["Achados"])
                    refs = item["Artigos relacionados"].split(", ")
                    art = st.selectbox("Fundamento para consulta", refs, format_func=lambda n: f"Art. {n}", key="lei_xml")
                    biblioteca_rtc.exibir_artigo(st, art)
                    st.markdown(f"[Notas técnicas e schemas da SVRS]({biblioteca_rtc.SVRS})")
        elif painel == "Tributação":
            for lado, d in (("Saídas", df_final_v), ("Entradas", df_final_c)):
                if not d.empty:
                    st.subheader(lado)
                    exibir_dataframe_paginado(preparar_exibicao(d), "detalhes_" + lado)
            if not revisao.empty:
                with st.expander("Validação completa · XML, XSD, valores declarados e esperados"):
                    exibir_dataframe_paginado(revisao, "completa")
        elif painel == "Fornecedores" and not revisao.empty:
            _, impacto = tr.financeiro(revisao)
            if not impacto.empty:
                with st.expander("Impacto financeiro por fornecedor · entradas em produção"):
                    st.caption("Somente entradas com tpNF=1. Notas próprias de entrada ficam fora. Vazio indica falta de comparação.")
                    exibir_dataframe_paginado(impacto, "impacto_fornecedores")
            ranking = auditoria.fornecedores(revisao)
            if ranking.empty:
                st.info("Importe XMLs de compras para comparar fornecedores.")
            else:
                exibir_dataframe_paginado(ranking, "ranking")
        elif painel == "Relatórios":
            formato = st.selectbox("Arquivo", ["Auditoria completa · Excel", "Relatório de correções · Excel", "Validação por status · Excel", "Resumo executivo · PDF", "Saneamento de cadastro · Excel"])
            if formato.startswith("Relatório de correções") and not revisao.empty:
                if st.session_state.get("revisao_chave_correcoes") != chave_revisao:
                    st.session_state.revisao_correcoes = correcoes_xml.relatorios_com_resumo(revisao)
                    st.session_state.revisao_chave_correcoes = chave_revisao
                abas_correcao = st.session_state.revisao_correcoes
                st.caption("Cada correção corresponde a um controle que apontou divergência. "
                           "Uma nota pode ter mais de uma ocorrência. A revisão fiscal e os avisos ficam separados.")
                st.dataframe(abas_correcao["Resumo"], hide_index=True, width="stretch")
                disponiveis = [nome for nome in abas_correcao if nome != "Resumo" and not abas_correcao[nome].empty]
                if disponiveis:
                    nome_aba = st.radio("Prévia", disponiveis, horizontal=True, key="previa_correcoes")
                    previa = abas_correcao[nome_aba].copy()
                    for coluna in ("Encontrado", "Esperado"):
                        if coluna in previa:
                            previa[coluna] = previa[coluna].astype(str)
                    exibir_dataframe_paginado(previa, "correcoes_" + nome_aba)
                else:
                    st.info("Nenhuma ocorrência nos itens ativos.")
            if st.button("Gerar relatório", type="primary"):
                if formato.startswith("Relatório de correções"):
                    if revisao.empty:
                        st.info("Importe XMLs ativos para gerar o relatório de correções.")
                    else:
                        st.download_button("Baixar correções", auditoria.planilha(abas_correcao, correcoes=True),
                                           "Nascel_Correcoes.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                elif formato.startswith("Auditoria"):
                    abas = {"Validação": revisao, "Saídas": preparar_exibicao(df_final_v), "Entradas": preparar_exibicao(df_final_c),
                            "Excluídos": retirados, "SPED saídas": auditoria.cruzar(df_xml_v, df_sped_v),
                            "SPED entradas": auditoria.cruzar(df_xml_c, df_sped_c),
                            "Itens saídas": auditoria.cruzar_itens(df_xml_v, df_sped_v),
                            "Itens entradas": auditoria.cruzar_itens(df_xml_c, df_sped_c),
                            "Eventos": pd.DataFrame(eventos),
                            "Falhas de leitura": pd.DataFrame({"Falha": st.session_state.get("erros_SAIDA", []) + st.session_state.get("erros_ENTRADA", [])})}
                    if not revisao.empty:
                        if not revisar.empty:
                            abas["Revisão fiscal"] = revisar[[
                                "Número NF-e", "Item", "CFOP", "Natureza da operação", "Motivo Fiscal",
                                "Produto", "NCM", "XML_CST_RTC", "XML_cClass", "Status Base",
                                "Matemática local", "Comparação RTC", "Resultado", "Divergências fiscais",
                                "Chave NF-e",
                            ]]
                        abas["Fornecedores"] = auditoria.fornecedores(revisao)
                        notas, impacto = tr.financeiro(revisao)
                        if not notas.empty:
                            abas["Destaque e cobrança"] = notas
                        if not impacto.empty:
                            abas["Impacto por fornecedor"] = impacto
                    st.download_button("Baixar Excel", auditoria.planilha(abas), "Nascel_Auditoria.xlsx")
                elif formato.startswith("Validação"):
                    if revisao.empty:
                        st.info("Importe XMLs ativos para gerar a validação por status.")
                    else:
                        excel = utils.gerar_excel_validacao_xml(
                            revisao[revisao["Resultado"].eq("Divergência")],
                            revisao[revisao["Resultado"].eq("Conferido")],
                            revisao[revisao["Resultado"].eq("Atenção")],
                        )
                        st.download_button("Baixar validação", excel, "Nascel_Validacao.xlsx")
                elif not tem_dados:
                    st.info("Não há itens ativos para este relatório.")
                elif formato.startswith("Resumo"):
                    pdf = relatorio.gerar_pdf_bytes(st.session_state.empresa_nome, df_final_v, df_final_c, revisao, len(retirados))
                    st.download_button("Baixar PDF", pdf, "Nascel_Resumo.pdf", "application/pdf")
                else:
                    st.download_button("Baixar cadastro", gerar_excel_saneamento(df_final_v, df_final_c), "Nascel_Cadastro.xlsx")

# ==============================================================================
# MODO 2: CONSULTOR (COSMOS NA TELA + LC 214 NO EXCEL)
# ==============================================================================
elif modo_app == "📑 CBS e IPI 2027":
    consulta_2027.exibir()

elif modo_app == "🔍 Consultor de Classificação":
    st.markdown("""
    <div class="header-container">
        <div class="main-header">Consultor Inteligente</div>
        <div class="sub-header">Pesquisa de CST e cClassTrib por NCM e Operação</div>
    </div>
    """, unsafe_allow_html=True)

    tab1, tab2 = st.tabs(["🔍 Consulta Rápida (Individual)", "📂 Processamento em Lote (Excel)"])

    with tab1:
        st.markdown("#### Consultar classificação de item")
        st.caption("Estimativa pela TIPI e pelas regras locais. Para confrontar seu cadastro com a Receita, abra Vínculos fiscais.")
        cfops_consulta = auditoria.referencia()["cfop"]
        if regime_tributario.startswith("Simples Híbrido"):
            st.info("Simulação de regime regular. " + orientacoes_2027.SIMPLES)
        c1, c2 = st.columns([1, 1])
        with c1: ncm_input = st.text_input("NCM do Produto:", placeholder="Ex: 1006.30.21", max_chars=10)
        with c2: cfop_input = st.text_input("CFOP da Operação:", value="5102", placeholder="Ex: 5102, 5910", max_chars=5)
        produto_consulta = st.text_input("Descrição do produto (opcional)", max_chars=255,
                                        help="Algumas regras dependem da descrição, como água sanitária e fraldas.")

        if st.button("🔍 Consultar Regra", type="primary"):
            ncm_limpo = limpar_ncm_consulta(ncm_input)
            cfop_limpo = cfop_input.replace('.', '').strip()
            pendencia = pendencia_consulta(ncm_limpo, cfop_limpo, df_tipi, cfops_consulta)
            if pendencia:
                st.warning(pendencia)
            else:
                desc_tipi = buscar_descricao_tipi(ncm_limpo, df_tipi)
                row_simulada = {'NCM': ncm_limpo, 'CFOP': cfop_limpo, 'Produto': produto_consulta.strip(), 'Valor': 100.00, 'vICMS': 0, 'vPIS': 0, 'vCOFINS': 0}
                resultado = motor.classificar_item(row_simulada, mapa_lei, df_regras_json, df_tipi, aliq_ibs/100, aliq_cbs/100, regime_tributario)
                cClass, desc_regra, status, novo_cst, origem_legal = resultado[0], resultado[1], resultado[2], resultado[3], resultado[4]

                st.markdown("---")
                st.markdown(f"### Resultado para NCM **{ncm_input}**")
                k1, k2 = st.columns(2)
                k1.metric("CST sugerido", novo_cst or "A confirmar")
                k2.metric("cClassTrib sugerido", cClass or "A confirmar")

                st.markdown("**Status Tributário:**")
                if "ZERO" in status or "REDUZIDA" in status or "IMUNE" in status: st.success(f"✅ {status}")
                elif "ALERTA" in status: st.error(f"🚨 {status}")
                else: st.info(f"ℹ️ {status}")

                with st.expander("📋 Detalhes do Produto e Regra Legal", expanded=True):
                    st.markdown(f"**Descrição TIPI:** {desc_tipi}")
                    st.markdown(f"**Regra Aplicada:** {desc_regra}")
                    st.caption(f"Fonte da Regra: {origem_legal}")

                    link_cosmos = f"https://cosmos.bluesoft.com.br/ncms/{ncm_limpo}"
                    link_lei = utils.criar_link_lei(ncm_limpo)

                    st.markdown(f"📦 [**Ver Produto no Cosmos (Tira-Teima)**]({link_cosmos})")
                    st.markdown(f"⚖️ [**Ver na Lei da Reforma (LC 214)**]({link_lei})")
                consulta_2027.consultar_item(ncm_limpo)


    with tab2:
        st.markdown("#### Conferir cadastro em lote")
        st.caption("Use XLSX ou CSV separado por ponto e vírgula, com a coluna NCM em texto. "
                   "A coluna Descricao_Interna permite conferir regras por produto. CFOP em branco assume 5102.")
        c_down, c_up = st.columns([1, 2])
        with c_down:
            st.download_button(label="📥 Baixar Planilha Modelo", data=gerar_modelo_excel(), file_name="Modelo_Classificacao_NCM.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        uploaded_lote = st.file_uploader("Selecione sua planilha preenchida", type=['xlsx', 'csv'])

        if uploaded_lote:
            try:
                if uploaded_lote.name.lower().endswith('.csv'): df_lote = pd.read_csv(uploaded_lote, sep=';', dtype=str)
                else: df_lote = pd.read_excel(uploaded_lote, dtype=str)
                col_ncm = next((c for c in df_lote.columns if 'ncm' in str(c).lower()), None)
                col_cfop = next((c for c in df_lote.columns if 'cfop' in str(c).lower()), None)

                col_produto = next((c for c in df_lote.columns if str(c).strip().lower() in
                                    ("produto","descricao_interna","descrição interna","descrição","descricao")), None)
                if df_lote.empty:
                    st.warning("A planilha não tem itens para conferir.")
                elif col_ncm:
                    st.success(f"Processando {len(df_lote)} linhas...")
                    resultados_lote = []
                    resumo_ipi = consulta_2027.resumo_lote(consulta_2027.indice())
                    st.caption("CBS padrão antes de benefícios. Para NCM com Ex, abra CBS e IPI 2027 e confira a descrição.")
                    prog_bar = st.progress(0)
                    total = len(df_lote)
                    for idx, row in df_lote.iterrows():
                        ncm_val = str(row[col_ncm]) if pd.notna(row[col_ncm]) else ''
                        cfop_val = str(row[col_cfop]) if col_cfop and pd.notna(row[col_cfop]) else "5102"
                        ncm_limpo = limpar_ncm_consulta(ncm_val)
                        cfop_val = (cfop_val.strip() or "5102").replace('.', '')
                        pendencia = pendencia_consulta(ncm_limpo, cfop_val, df_tipi, cfops_consulta)
                        if pendencia:
                            resultados_lote.append({
                                'NCM Original': ncm_val, 'CFOP': cfop_val, 'Descrição TIPI': '',
                                'Novo CST': '', 'cClassTrib': '', 'Regra Aplicada': '',
                                'Status Tributário': pendencia, 'CBS padrão 2027 (%)': None,
                                'IPI 2027 (preliminar)': '', 'Link Conferência (Web)': '', 'Base Legal (Clique Aqui)': ''
                            })
                            continue
                        row_sim = {**row.dropna().to_dict(), 'NCM': ncm_val, 'CFOP': cfop_val, 'Valor': 100.0, 'vICMS':0, 'vPIS':0, 'vCOFINS':0}
                        if col_produto and pd.notna(row[col_produto]):
                            row_sim["Produto"] = str(row[col_produto]).strip()
                        res = motor.classificar_item(row_sim, mapa_lei, df_regras_json, df_tipi, aliq_ibs/100, aliq_cbs/100, regime_tributario)
                        desc_tipi = buscar_descricao_tipi(ncm_val, df_tipi)

                        link_lei = utils.criar_link_lei(ncm_limpo)
                        link_cosmos = f"https://cosmos.bluesoft.com.br/ncms/{ncm_limpo}"

                        resultados_lote.append({
                            'NCM Original': ncm_val, 'CFOP': cfop_val, 'Descrição TIPI': desc_tipi,
                            'Novo CST': res[3], 'cClassTrib': res[0], 'Regra Aplicada': res[1],
                            'Status Tributário': res[2],
                            'CBS padrão 2027 (%)': float(consulta_2027.CBS_PADRAO),
                            'IPI 2027 (preliminar)': resumo_ipi.get(ncm_limpo, "NCM não localizada"),
                            'Link Conferência (Web)': link_cosmos,
                            'Base Legal (Clique Aqui)': link_lei
                        })
                        if idx % 10 == 0: prog_bar.progress((idx + 1) / total)
                    prog_bar.empty()
                    df_resultado = pd.DataFrame(resultados_lote)
                    exibir_dataframe_paginado(
                        df_resultado.drop(columns=['Base Legal (Clique Aqui)']),
                        "consultor_lote",
                        column_config={"Link Conferência (Web)": st.column_config.LinkColumn("🔍 Tira-Teima", display_text="Ver Produto")},
                    )
                    df_export = df_resultado.drop(columns=['Link Conferência (Web)'])
                    excel_data = gerar_excel_final_com_links(df_export)
                    st.download_button(label="📥 Baixar Resultado (Excel Profissional)", data=excel_data, file_name="Resultado_Classificacao.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                else: st.error("Não encontrei a coluna 'NCM'. Verifique o cabeçalho.")
            except (ValueError, TypeError, KeyError, OSError, EOFError, ArithmeticError,
                    ET.ParseError, InvalidFileException, zipfile.BadZipFile):
                st.warning("Não foi possível processar o cadastro. Confira o formato, os cabeçalhos e os valores.")

# ==============================================================================
# MODO 3: VALIDADOR XML (REFORMA)
# ==============================================================================
# ==============================================================================
# MODO 4: PRÉVIA DE EMISSÃO DE NF-e
# ==============================================================================
elif modo_app == "🧾 Prévia de NF-e":
    st.markdown("""
    <div class="header-container">
        <div class="main-header">Prévia de NF-e</div>
        <div class="sub-header">Visualize como IBS e CBS ficam destacados por fora do valor dos produtos</div>
    </div>
    """, unsafe_allow_html=True)

    st.info(
        "Esta área gera uma **prévia educacional**. Ela não transmite, assina nem autoriza uma NF-e na SEFAZ. "
        "As alíquotas podem ser ajustadas por item para testar cenários."
    )

    aba_dados, aba_previa = st.tabs(["1 · Dados e itens", "2 · Prévia da NF-e"])

    with aba_dados:
        st.markdown("### Identificação da operação")
        col_doc, col_emitente, col_destinatario = st.columns([.75, 1.25, 1.25])
        with col_doc:
            numero_nota = st.text_input("Número", value="000001", max_chars=9)
            serie_nota = st.text_input("Série", value="1", max_chars=3)
            data_emissao = st.date_input("Data de emissão", value=date.today())
        with col_emitente:
            emitente_nome = st.text_input("Razão social do emitente", value="Empresa Demonstração Ltda.")
            emitente_cnpj = st.text_input("CNPJ do emitente", value="00.000.000/0001-00")
            emitente_uf = st.text_input("UF do emitente", value="RS", max_chars=2).upper()
        with col_destinatario:
            destinatario_nome = st.text_input("Nome do destinatário", value="Cliente de Demonstração")
            destinatario_documento = st.text_input("CNPJ/CPF do destinatário", value="000.000.000-00")
            destinatario_uf = st.text_input("UF do destinatário", value="RS", max_chars=2).upper()

        natureza_operacao = st.text_input("Natureza da operação", value="Venda de mercadoria")
        st.markdown("### Itens da nota")
        st.caption("Confira as alíquotas de cada item. Alterar a data de emissão preserva os valores editados.")
        if data_emissao.year == 2027:
            if data_emissao < tr.COBRANCA:
                st.warning("Destaque de teste até 28/02. Não somar IBS e CBS ao valor a pagar. PIS/Cofins e IPI continuam vigentes.")
            st.info("Regime geral de 2027 · CBS padrão de 10,4% e IBS de 0,1%. Confira os regimes específicos.")
        itens_editados = st.data_editor(
            st.session_state.itens_nota,
            key="editor_itens_nota",
            num_rows="dynamic",
            hide_index=True,
            width="stretch",
            column_config={
                "Descrição": st.column_config.TextColumn("Descrição", required=True, width="large"),
                "NCM": st.column_config.TextColumn("NCM", width="medium"),
                "CFOP": st.column_config.TextColumn("CFOP", width="small"),
                "Qtd.": st.column_config.NumberColumn("Qtd.", min_value=0.0, step=1.0, format="%.2f"),
                "Un.": st.column_config.TextColumn("Un.", width="small"),
                "Valor unitário": st.column_config.NumberColumn("Valor unitário", min_value=0.0, step=10.0, format="R$ %.2f"),
                "IBS (%)": st.column_config.NumberColumn("IBS (%)", min_value=0.0, max_value=50.0, step=.1, format="%.2f%%"),
                "CBS (%)": st.column_config.NumberColumn("CBS (%)", min_value=0.0, max_value=50.0, step=.1, format="%.2f%%"),
            },
        )
        st.session_state.itens_nota = itens_editados

        teste_nota = "2026-01-01" <= data_emissao.isoformat() < tr.COBRANCA.isoformat()
        itens_calculados, totais_nota = nota_fiscal.calcular_itens_nota(itens_editados,teste=teste_nota)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Produtos", nota_fiscal.formatar_moeda(totais_nota["produtos"]))
        m2.metric("IBS por fora", nota_fiscal.formatar_moeda(totais_nota["ibs"]))
        m3.metric("CBS por fora", nota_fiscal.formatar_moeda(totais_nota["cbs"]))
        m4.metric("Total ilustrativo", nota_fiscal.formatar_moeda(totais_nota["nota"]))
        st.caption("Destaque de teste sem acréscimo ao valor dos produtos." if teste_nota else
                   "Total ilustrativo com IBS e CBS adicionados ao valor dos produtos.")

    dados_nota = {
        "teste": teste_nota,
        "numero": numero_nota,
        "serie": serie_nota,
        "emissao": data_emissao.strftime("%d/%m/%Y"),
        "natureza": natureza_operacao,
        "emitente_nome": emitente_nome,
        "emitente_cnpj": emitente_cnpj,
        "emitente_uf": emitente_uf,
        "destinatario_nome": destinatario_nome,
        "destinatario_documento": destinatario_documento,
        "destinatario_uf": destinatario_uf,
    }

    with aba_previa:
        st.markdown("### Espelho da nota")
        st.caption("Confira especialmente as colunas coloridas e o quadro de totais.")
        st.markdown(
            nota_fiscal.gerar_preview_nota_html(dados_nota, itens_calculados, totais_nota),
            unsafe_allow_html=True,
        )

elif modo_app == "📄 Visualizador DANFE RTC":
    simulador_ui.render_danfe()

elif modo_app == "🧮 Simulador DF-e & Apuração":
    simulador_ui.render()



