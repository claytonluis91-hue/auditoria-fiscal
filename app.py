import streamlit as st
import pandas as pd
import xml.etree.ElementTree as ET
import io
import math
import motor
import relatorio
import utils
import requests
import sqlite3

# --- CONFIGURAÇÃO DA PÁGINA ---
st.set_page_config(
    page_title="cClass Auditor AI",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Botão na barra lateral para voltar ao Portal
with st.sidebar:
    st.markdown("---")
    st.link_button("🏠 Voltar ao Portal Principal", "https://auditoria-fiscal.streamlit.app/")
    st.markdown("---")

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

if 'empresa_nome' not in st.session_state: st.session_state.empresa_nome = "Nenhuma Empresa"
if 'uploader_key' not in st.session_state: st.session_state.uploader_key = 0

def reset_all():
    for key in ('xml_vendas_df', 'xml_compras_df', 'sped_vendas_df', 'sped_compras_df', 'df_validador'):
        st.session_state[key] = pd.DataFrame(columns=cols_padrao)
    for key in (
        'last_xml_vendas', 'last_xml_compras', 'last_sped_m1',
        'last_validador_upload', 'last_rtc_upload', 'rtc_lista_bruta',
        'erros_processamento'
    ):
        st.session_state.pop(key, None)
    st.session_state.empresa_nome = "Nenhuma Empresa"
    st.session_state.uploader_key += 1

# --- CSS ---
st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
    
    /* Global Background */
    .stApp { background-color: #F8F9FA; }
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; color: #2C3E50; }
    
    /* Sidebar */
    section[data-testid="stSidebar"] { 
        background-color: #FFFFFF !important; 
        border-right: 1px solid #E0E0E0; 
    }
    
    /* Header Gradient & Animation */
    @keyframes pulseGlow {
        0% { box-shadow: 0 4px 15px rgba(230, 126, 34, 0.2); }
        50% { box-shadow: 0 4px 25px rgba(230, 126, 34, 0.4); }
        100% { box-shadow: 0 4px 15px rgba(230, 126, 34, 0.2); }
    }
    .header-container { 
        background: linear-gradient(135deg, #E67E22 0%, #D35400 100%); 
        padding: 25px; 
        border-radius: 16px; 
        margin-bottom: 25px; 
        color: white;
        animation: pulseGlow 4s infinite;
    }
    .main-header { font-size: 2.2rem; font-weight: 800; color: #FFFFFF; margin: 0; letter-spacing: -1px; }
    .sub-header { font-size: 1rem; color: #FDEBD0; margin-top: 5px; opacity: 0.9; }
    
    /* Metrics / Cards - Glassmorphism & Animations */
    @keyframes fadeInUp {
        from { opacity: 0; transform: translateY(20px); }
        to   { opacity: 1; transform: translateY(0); }
    }
    div[data-testid="stMetric"] { 
        background: rgba(255, 255, 255, 0.8) !important;
        backdrop-filter: blur(12px);
        -webkit-backdrop-filter: blur(12px);
        border: 1px solid rgba(255,255,255,0.4);
        border-radius: 16px; 
        padding: 15px; 
        box-shadow: 0 8px 32px rgba(0,0,0,0.05); 
        border-top: 4px solid #E67E22;
        animation: fadeInUp 0.5s ease-out backwards;
        transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    div[data-testid="stMetric"]:hover {
        transform: translateY(-5px);
        box-shadow: 0 12px 40px rgba(0,0,0,0.1);
    }

    /* Badges */
    .badge {
        padding: 4px 8px;
        border-radius: 12px;
        font-size: 0.85em;
        font-weight: 600;
        display: inline-block;
    }
    .badge-verde { background: #E8F8F5; color: #27AE60; border: 1px solid #A3E4D7; }
    .badge-amarelo { background: #FEF9E7; color: #F39C12; border: 1px solid #F9E79F; }
    .badge-vermelho { background: #FDEDEC; color: #E74C3C; border: 1px solid #F5B7B1; }
    .badge-azul { background: #EBF5FB; color: #2980B9; border: 1px solid #AED6F1; }
    .badge-cinza { background: #F2F3F4; color: #7F8C8D; border: 1px solid #D5D8DC; }

    .file-success { background-color: #D5F5E3; color: #196F3D; padding: 10px; border-radius: 5px; border: 1px solid #ABEBC6; margin-top: 5px; margin-bottom: 10px; font-weight: 600; text-align: center; }
    div[data-testid="stFileUploader"] { padding-top: 0px; }
    </style>
    """, unsafe_allow_html=True)

# --- CACHE ---
@st.cache_data
def carregar_bases(): return motor.carregar_base_legal(), motor.carregar_json_regras()

@st.cache_data
def carregar_tipi_cache(file): return motor.carregar_tipi(file)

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
gerar_excel_saneamento    = utils.gerar_excel_saneamento
criar_link_lei            = utils.criar_link_lei
converter_df_para_excel   = utils.converter_df_para_excel

ns = {'ns': 'http://www.portalfiscal.inf.br/nfe'}

def processar_arquivos_com_barra(arquivos, tipo, is_zip=False):
    lista = []
    erros = []
    total = len(arquivos)
    barra = st.progress(0, text="⏳ Iniciando leitura...")

    for i, arquivo in enumerate(arquivos):
        nome = arquivo.name.lower()
        try:
            if nome.endswith('.zip'):
                lista.extend(motor.processar_zip_xml(arquivo, ns, tipo, erros))
            else:
                tree = ET.parse(arquivo)
                if tipo == 'SAIDA' and st.session_state.empresa_nome == "Nenhuma Empresa":
                    st.session_state.empresa_nome = motor.extrair_nome_empresa_xml(tree, ns)
                lista.extend(motor.processar_xml_detalhado(tree, ns, tipo))
        except (ET.ParseError, AttributeError, TypeError, ValueError, OSError) as exc:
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

def auditar_df(df, a_ibs, a_cbs, crt="3", url_api=motor.URL_API_RTC_OFICIAL):
    if df.empty: return df
    
    if "NCM" not in df.columns:
        import logging
        logging.error("Erro: A coluna 'NCM' não está presente no DataFrame.")
        st.error("❌ O arquivo não possui a coluna obrigatória 'NCM'. A auditoria foi cancelada.")
        return df
        
    crt_code = "1" if "1" in str(crt) else "3"
    
    with st.spinner("🤖 Analisando regras (API Primária + Offline Fallback)..."):
        try:
            res_df = motor.classificar_itens_lote(
                df, mapa_lei, df_regras_json, df_tipi, a_ibs, a_cbs, crt_code, int(municipio_rtc), str(uf_rtc), url_api
            )
            
            # Verify if any API errors or warnings occurred during simulation
            if crt_code == "3" and 'Fonte Classificação' in res_df.columns:
                offline_count = (res_df['Fonte Classificação'] == "Offline (JSON Local)").sum()
                if offline_count > 0:
                    import logging
                    msg = f"⚠️ {offline_count} item(ns) classificados via Offline Fallback (JSON Local). A API RTC da Receita Federal falhou ou não pôde ser consultada."
                    logging.warning(msg)
                    st.warning(msg)
                    
            return res_df
            
        except (requests.exceptions.RequestException, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
            import logging
            logging.warning("Falha durante execução de classificar_itens_lote: %s", exc)
            st.error(f"❌ Erro na consulta da API RTC em lote: {str(exc)}")
            
            # Robust fallback: sequential offline classification
            resultados = []
            for i, row in df.iterrows():
                cClassTrib, desc, status, cst, origem, val_tipi, imposto_atual, imposto_futuro, v_ibs, v_cbs = motor.classificar_item(
                    row, mapa_lei, df_regras_json, df_tipi, a_ibs, a_cbs, crt
                )
                split_retido, _ = motor.calcular_split_payment(v_ibs, v_cbs, cst)
                dh_emi = row.get('dhEmi', None)
                xml_cclass = row.get('XML_cClass', None)
                xml_vibs = row.get('XML_vIBS', 0.0)
                xml_vcbs = row.get('XML_vCBS', 0.0)
                alerta = motor.verificar_obrigatoriedade_ibs_cbs(
                    dh_emi, xml_cclass, xml_vibs, xml_vcbs,
                    row.get('CFOP'), cst, crt_code, contexto=row,
                )
                decisao_calculo = motor.avaliar_calculo_ibs_cbs(
                    row.get('CFOP'), cst, crt_code, contexto=row)
                if decisao_calculo['calcula'] is True:
                    tratamento = 'CALCULAR IBS/CBS'
                elif decisao_calculo['calcula'] is False:
                    tratamento = 'NÃO CALCULAR IBS/CBS'
                else:
                    tratamento = 'REVISÃO FISCAL OBRIGATÓRIA'
                resultados.append({
                    'cClassTrib': cClassTrib, 'DescRegra': desc, 'Status': status, 'Novo CST': cst, 
                    'Origem Legal': origem, 'Fonte Classificação': "Offline (JSON Local)", 'Validação TIPI': val_tipi, 
                    'Carga Atual': imposto_atual, 'Carga Projetada': imposto_futuro, 
                    'vIBS': v_ibs, 'vCBS': v_cbs, 
                    'Split Retido': split_retido, 'Recolher Destino': imposto_futuro - split_retido,
                    'Alerta Obrigatoriedade': alerta,
                    'Tratamento IBS/CBS': tratamento,
                    'Requer Revisão Fiscal': decisao_calculo['requer_revisao'],
                    'Motivo Fiscal': decisao_calculo['motivo'],
                })
            res_df = pd.DataFrame(resultados, index=df.index)
            return pd.concat([df, res_df], axis=1)

def preparar_exibicao(df):
    cols_ordenadas = [
        'Cód. Produto', 'Descrição Produto', 'NCM', 'CFOP', 'dhEmi', 'Alerta Obrigatoriedade',
        'Novo CST', 'cClassTrib', 'DescRegra', 'Fonte Classificação', 'Status', 
        'Valor', 'vICMS', 'vPIS', 'vCOFINS', 'Carga Atual', 
        'vIBS', 'vCBS', 'Carga Projetada', 'Split Retido', 'Recolher Destino',
        'Tratamento IBS/CBS', 'Requer Revisão Fiscal', 'Motivo Fiscal',
        'Validação TIPI'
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

# --- SIDEBAR ---
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/2910/2910768.png", width=70)
    st.markdown("### Selecione o Modo:")
    modo_app = st.radio(
        "Modo de Operação", 
        [
            "📊 Auditoria & Reforma",       # 1. Auditor
            "🔍 Consultor de Classificação", # 2. Consultor
            "🛡️ Validador XML (Reforma)",    # 3. Validador
            "🧮 Calculadora Online RTC"      # 4. Calculadora RTC
        ], 
        label_visibility="collapsed"
    )
    st.divider()
    
    uploaded_tipi = None 
    
    if st.session_state.empresa_nome != "Nenhuma Empresa" and modo_app == "📊 Auditoria & Reforma":
        st.success(f"🏢 {st.session_state.empresa_nome}")
        
    with st.expander("⚙️ Parâmetros Fiscais", expanded=True):
        regime_tributario = st.selectbox(
            "Regime Tributário",
            ["CRT=3 (Regime Normal)", "CRT=1 (Simples Nacional)", "Simples Híbrido (IBS/CBS por fora)"]
        )

        if modo_app == "🛡️ Validador XML (Reforma)":
            val_ibs, val_cbs = 0.1, 0.9
            st.info("ℹ️ Alíquotas ajustadas para Período de Teste (1.0%)")
        else:
            val_ibs, val_cbs = 17.7, 8.8

        c1, c2 = st.columns(2)
        with c1:
            aliq_ibs = st.number_input("IBS (%)", 0.0, 50.0, val_ibs, 0.1)
        with c2:
            aliq_cbs = st.number_input("CBS (%)", 0.0, 50.0, val_cbs, 0.1)

    # Fix #7: município e UF configuráveis para cálculo correto do IBS por destino
    with st.expander("📍 Município de Destino (RTC)"):
        municipio_rtc = st.number_input(
            "Cód. IBGE Município", value=4314902, step=1,
            help="Código IBGE do município de destino para cálculo do IBS (padrão: Porto Alegre/RS)"
        )
        uf_rtc = st.text_input("UF", value="RS", max_chars=2).upper()
        
    with st.expander("🌐 Ambiente da API (RTC)"):
        ambiente_api = st.selectbox(
            "Selecione o provedor",
            ["Nuvem Oficial (Receita Federal)", "Calculadora Local (WSL/localhost)"]
        )
        url_api_selecionada = motor.URL_API_RTC_LOCAL if "Local" in ambiente_api else motor.URL_API_RTC_OFICIAL
        
    c_id, c_sec = motor.ler_credenciais()
    has_creds = bool(c_id and c_sec)
    
    with st.expander("🔑 Credenciais da API RTC", expanded=not has_creds):
        if not has_creds:
            st.warning("⚠️ Credenciais não encontradas no ambiente, secrets ou arquivos txt.")
        else:
            st.success("✅ Credenciais carregadas com sucesso!")
            
        cid_input = st.text_input(
            "RTC Client ID",
            value=st.session_state.get("RTC_CLIENT_ID", c_id if c_id else ""),
            type="password",
            help="Insira o Client ID fornecido pela Receita Federal"
        )
        csec_input = st.text_input(
            "RTC Client Secret",
            value=st.session_state.get("RTC_CLIENT_SECRET", c_sec if c_sec else ""),
            type="password",
            help="Insira o Client Secret fornecido pela Receita Federal"
        )
        
        if cid_input != st.session_state.get("RTC_CLIENT_ID", "") or csec_input != st.session_state.get("RTC_CLIENT_SECRET", ""):
            if cid_input and csec_input:
                st.session_state["RTC_CLIENT_ID"] = cid_input
                st.session_state["RTC_CLIENT_SECRET"] = csec_input
                st.rerun()
    
    with st.expander("📂 Atualizar TIPI"):
        uploaded_tipi = st.file_uploader("TIPI", type=['xlsx', 'csv'])
        if st.button("🔄 Recarregar"):
            carregar_bases.clear()
            carregar_tipi_cache.clear()
            st.rerun()

    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("🗑️ LIMPAR TUDO", type="secondary"):
        reset_all()
        st.rerun()

    mapa_lei, df_regras_json = carregar_bases()
    df_tipi = carregar_tipi_cache(uploaded_tipi)

# ==============================================================================
# MODO 1: AUDITORIA & REFORMA
# ==============================================================================
if modo_app == "📊 Auditoria & Reforma":
    st.markdown("""
    <div class="header-container">
        <div class="main-header">cClass Auditor AI </div>
        <div class="sub-header">Auditoria de Conformidade e Reforma Tributária</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("### 📂 Central de Arquivos")
    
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

    fingerprint_vendas = calcular_fingerprint_uploads(vendas_files)
    if vendas_files and st.session_state.get('last_xml_vendas') != fingerprint_vendas:
        st.session_state.xml_vendas_df = pd.DataFrame(processar_arquivos_com_barra(vendas_files, 'SAIDA'))
        st.session_state.last_xml_vendas = fingerprint_vendas
        st.rerun()
    
    fingerprint_compras = calcular_fingerprint_uploads(compras_files)
    if compras_files and st.session_state.get('last_xml_compras') != fingerprint_compras:
        st.session_state.xml_compras_df = pd.DataFrame(processar_arquivos_com_barra(compras_files, 'ENTRADA'))
        st.session_state.last_xml_compras = fingerprint_compras
        st.rerun()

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
        fp = utils.calcular_fingerprint_uploads([])
        dados_hash = pd.util.hash_pandas_object(df_source, index=True).sum()
        cache_key = f"{estado_key}_cache"
        cache_aliq_key = f"{estado_key}_aliq"
        cache_crt_key = f"{estado_key}_crt"
        cache_url_key = f"{estado_key}_url"
        if (
            st.session_state.get(cache_key) != dados_hash
            or st.session_state.get(cache_aliq_key) != (aliq_ibs_frac, aliq_cbs_frac)
            or st.session_state.get(cache_crt_key) != regime_tributario
            or st.session_state.get(cache_url_key) != url_api
        ):
            resultado = auditar_df(df_source, aliq_ibs_frac, aliq_cbs_frac, regime_tributario, url_api)
            st.session_state[cache_key] = dados_hash
            st.session_state[cache_aliq_key] = (aliq_ibs_frac, aliq_cbs_frac)
            st.session_state[cache_crt_key] = regime_tributario
            st.session_state[cache_url_key] = url_api
            st.session_state[f"{estado_key}_resultado"] = resultado
        return st.session_state.get(f"{estado_key}_resultado", df_source)

    df_xml_v  = auditar_com_cache(st.session_state.xml_vendas_df.copy(),  "xml_v",  aliq_ibs/100, aliq_cbs/100, url_api_selecionada)
    df_xml_c  = auditar_com_cache(st.session_state.xml_compras_df.copy(),  "xml_c",  aliq_ibs/100, aliq_cbs/100, url_api_selecionada)
    df_sped_v = auditar_com_cache(st.session_state.sped_vendas_df.copy(),  "sped_v", aliq_ibs/100, aliq_cbs/100, url_api_selecionada)
    df_sped_c = auditar_com_cache(st.session_state.sped_compras_df.copy(), "sped_c", aliq_ibs/100, aliq_cbs/100, url_api_selecionada)

    df_final_v = df_xml_v if not df_xml_v.empty else df_sped_v
    df_final_c = df_xml_c if not df_xml_c.empty else df_sped_c
    tem_dados = not df_final_v.empty or not df_final_c.empty

    if tem_dados:
        st.markdown("---")
        abas = ["📤 Saídas", "📥 Entradas", "⚖️ Simulação", "📊 Dashboard"]
        tem_cruzamento = (not df_xml_v.empty or not df_xml_c.empty) and (not df_sped_v.empty or not df_sped_c.empty)
        if tem_cruzamento: abas.insert(0, "⚔️ Cruzamento XML x SPED")
            
        tabs = st.tabs(abas)
        
        if tem_cruzamento:
            with tabs[abas.index("⚔️ Cruzamento XML x SPED")]:
                st.markdown("### ⚔️ Auditoria Cruzada")
                xml_val = df_xml_v.groupby('Chave NFe')['Valor'].sum().reset_index().rename(columns={'Valor':'V_XML'}) if not df_xml_v.empty else pd.DataFrame(columns=['Chave NFe', 'V_XML'])
                sped_val = df_sped_v.groupby('Chave NFe')['Valor'].sum().reset_index().rename(columns={'Valor':'V_SPED'}) if not df_sped_v.empty else pd.DataFrame(columns=['Chave NFe', 'V_SPED'])
                cross = pd.merge(xml_val, sped_val, on='Chave NFe', how='outer', indicator=True)
                so_xml = cross[cross['_merge']=='left_only']
                div = cross[(cross['_merge']=='both') & (abs(cross['V_XML'] - cross['V_SPED']) > 0.01)]
                k1, k2 = st.columns(2)
                k1.metric("Omissão SPED", len(so_xml), delta="Risco Alto", delta_color="inverse")
                k2.metric("Divergência Valor", len(div), delta="Erro Escrituração", delta_color="inverse")
                if not so_xml.empty:
                    st.error("🚨 Notas fora do SPED:")
                    exibir_dataframe_paginado(so_xml, "cross_omissoes")
                if not div.empty:
                    st.warning("⚠️ Valores divergentes:")
                    exibir_dataframe_paginado(div, "cross_divergencias")

        with tabs[abas.index("📤 Saídas")]:
            if not df_final_v.empty: exibir_dataframe_paginado(preparar_exibicao(df_final_v), "auditoria_saidas")
            else: st.info("Sem dados de Saída.")

        with tabs[abas.index("📥 Entradas")]:
            if not df_final_c.empty: exibir_dataframe_paginado(preparar_exibicao(df_final_c), "auditoria_entradas")
            else: st.info("Sem dados de Entrada.")

        with tabs[abas.index("⚖️ Simulação")]:
            st.markdown("### Comparativo")
            atu = df_final_v['Carga Atual'].sum() if 'Carga Atual' in df_final_v.columns else 0.0
            nov = df_final_v['Carga Projetada'].sum() if 'Carga Projetada' in df_final_v.columns else 0.0
            c1, c2, c3 = st.columns(3)
            c1.metric("Carga Atual", f"R$ {atu:,.2f}")
            c2.metric("Carga Reforma", f"R$ {nov:,.2f}")
            delta = nov - atu
            c3.metric("Variação", f"R$ {abs(delta):,.2f}", delta="Aumento" if delta > 0 else "Economia", delta_color="inverse")
            try: st.bar_chart(pd.DataFrame({'Cenário':['Atual','Novo'], 'Valor':[float(atu),float(nov)]}).set_index('Cenário')['Valor'])
            except: pass

        with tabs[abas.index("📊 Dashboard")]:
            d = df_final_v['Carga Projetada'].sum() if 'Carga Projetada' in df_final_v.columns else 0.0
            c = df_final_c['Carga Projetada'].sum() if 'Carga Projetada' in df_final_c.columns else 0.0
            k1, k2, k3 = st.columns(3)
            k1.metric("Débitos (IBS+CBS)", f"R$ {d:,.2f}")
            k2.metric("Créditos (IBS+CBS)", f"R$ {c:,.2f}")
            k3.metric("Saldo", f"R$ {d-c:,.2f}", delta="A Pagar" if d - c > 0 else "Credor", delta_color="inverse")

            # Fix #12: gráficos de distribuição por Status e Top 10 produtos
            st.markdown("---")
            col_g1, col_g2 = st.columns(2)

            with col_g1:
                st.markdown("**Distribuição Tributária das Saídas**")
                if not df_final_v.empty and 'Status' in df_final_v.columns:
                    dist_status = df_final_v['Status'].value_counts().reset_index()
                    dist_status.columns = ['Status', 'Qtd']
                    st.bar_chart(dist_status.set_index('Status')['Qtd'])
                else:
                    st.info("Sem dados de Saída.")

            with col_g2:
                st.markdown("**Top 10 Produtos por Carga Projetada**")
                if not df_final_v.empty and 'Carga Projetada' in df_final_v.columns:
                    top10 = (
                        df_final_v.groupby('Produto', as_index=False)['Carga Projetada']
                        .sum()
                        .nlargest(10, 'Carga Projetada')
                        .set_index('Produto')
                    )
                    st.bar_chart(top10['Carga Projetada'])
                else:
                    st.info("Sem dados de Saída.")

        st.markdown("---")
        st.markdown("### 📥 Exportar Relatórios")
        c1, c2 = st.columns(2)
        with c1:
            try:
                if not df_final_v.empty or not df_final_c.empty:
                    pdf = relatorio.gerar_pdf_bytes(st.session_state.empresa_nome, df_final_v, df_final_c)
                    st.download_button("📄 BAIXAR LAUDO PDF", pdf, "Laudo_Auditoria.pdf", "application/pdf", use_container_width=True)
            except: st.error("Erro PDF")
        with c2:
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine='openpyxl') as writer:
                if not df_final_v.empty: preparing_df = preparar_exibicao(df_final_v); preparing_df.to_excel(writer, sheet_name="Saidas", index=False)
                if not df_final_c.empty: preparing_df = preparar_exibicao(df_final_c); preparing_df.to_excel(writer, sheet_name="Entradas", index=False)
            st.download_button("📊 BAIXAR DADOS COMPLETOS", buf, "Auditoria_Dados_Completos.xlsx", "primary", use_container_width=True)
            
            st.markdown("<div style='height: 10px'></div>", unsafe_allow_html=True)
            
            if not df_final_v.empty or not df_final_c.empty:
                excel_resumo = gerar_excel_saneamento(df_final_v, df_final_c)
                st.download_button(
                    "📉 BAIXAR RESUMO (Saneamento)", 
                    excel_resumo, 
                    "Resumo_Saneamento_Cadastro.xlsx", 
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 
                    use_container_width=True,
                    help="Baixa lista consolidada por NCM/Produto com link para a lei (ideal para atualização de ERP)."
                )

# ==============================================================================
# MODO 2: CONSULTOR (COSMOS NA TELA + LC 214 NO EXCEL)
# ==============================================================================
elif modo_app == "🔍 Consultor de Classificação":
    st.markdown("""
    <div class="header-container">
        <div class="main-header">Consultor Inteligente</div>
        <div class="sub-header">Pesquisa de CST e cClassTrib por NCM e Operação</div>
    </div>
    """, unsafe_allow_html=True)

    tab1, tab2 = st.tabs(["🔍 Consulta Rápida (Individual)", "📂 Processamento em Lote (Excel)"])

    with tab1:
        st.markdown("#### Simular Classificação de Item")
        c1, c2 = st.columns([1, 1])
        with c1: ncm_input = st.text_input("NCM do Produto:", placeholder="Ex: 1006.30.21", max_chars=10)
        with c2: cfop_input = st.text_input("CFOP da Operação:", value="5102", placeholder="Ex: 5102, 5910", max_chars=4)

        if st.button("🔍 Consultar Regra", type="primary"):
            if ncm_input:
                ncm_limpo = ncm_input.replace('.', '').strip()
                ncm_formatado_pontos = formatar_ncm_pontos(ncm_limpo)
                desc_tipi = buscar_descricao_tipi(ncm_limpo, df_tipi)
                row_simulada = {'NCM': ncm_limpo, 'CFOP': cfop_input if cfop_input else '5102', 'Valor': 100.00, 'vICMS': 0, 'vPIS': 0, 'vCOFINS': 0}
                resultado = motor.classificar_item(row_simulada, mapa_lei, df_regras_json, df_tipi, aliq_ibs/100, aliq_cbs/100)
                cClass, desc_regra, status, novo_cst, origem_legal = resultado[0], resultado[1], resultado[2], resultado[3], resultado[4]
                
                st.markdown("---")
                st.markdown(f"### Resultado para NCM **{ncm_input}**")
                k1, k2 = st.columns(2)
                k1.metric("Novo CST", novo_cst)
                k2.metric("cClassTrib", cClass)
                
                st.markdown("**Status Tributário:**")
                if "ZERO" in status or "REDUZIDA" in status or "IMUNE" in status: st.success(f"✅ {status}")
                elif "ALERTA" in status: st.error(f"🚨 {status}")
                else: st.info(f"ℹ️ {status}")
                
                with st.expander("📋 Detalhes do Produto e Regra Legal", expanded=True):
                    st.markdown(f"**Descrição TIPI:** {desc_tipi}")
                    st.markdown(f"**Regra Aplicada:** {desc_regra}")
                    st.caption(f"Fonte da Regra: {origem_legal}")
                    
                    link_cosmos = f"https://cosmos.bluesoft.com.br/ncms/{ncm_limpo}"
                    link_lei = f"https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm#:~:text={ncm_formatado_pontos}"
                    
                    st.markdown(f"📦 [**Ver Produto no Cosmos (Tira-Teima)**]({link_cosmos})")
                    st.markdown(f"⚖️ [**Ver na Lei da Reforma (LC 214)**]({link_lei})")
            else: st.warning("Digite um NCM para pesquisar.")

    with tab2:
        st.markdown("#### Saneamento de Cadastro (Upload Excel)")
        c_down, c_up = st.columns([1, 2])
        with c_down:
            st.download_button(label="📥 Baixar Planilha Modelo", data=gerar_modelo_excel(), file_name="Modelo_Classificacao_NCM.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        uploaded_lote = st.file_uploader("Selecione sua planilha preenchida", type=['xlsx', 'csv'])
        
        if uploaded_lote:
            try:
                if uploaded_lote.name.endswith('.csv'): df_lote = pd.read_csv(uploaded_lote, sep=';', dtype=str)
                else: df_lote = pd.read_excel(uploaded_lote, dtype=str)
                col_ncm = next((c for c in df_lote.columns if 'ncm' in c.lower()), None)
                col_cfop = next((c for c in df_lote.columns if 'cfop' in c.lower()), None)
                
                if col_ncm:
                    st.success(f"Processando {len(df_lote)} linhas...")
                    resultados_lote = []
                    prog_bar = st.progress(0)
                    total = len(df_lote)
                    for idx, row in df_lote.iterrows():
                        ncm_val = str(row[col_ncm])
                        cfop_val = str(row[col_cfop]) if col_cfop and pd.notna(row[col_cfop]) else "5102"
                        ncm_limpo = ncm_val.replace('.', '').strip()
                        ncm_formatado_pontos = formatar_ncm_pontos(ncm_limpo)
                        row_sim = {'NCM': ncm_val, 'CFOP': cfop_val, 'Valor': 100.0, 'vICMS':0, 'vPIS':0, 'vCOFINS':0}
                        res = motor.classificar_item(row_sim, mapa_lei, df_regras_json, df_tipi, aliq_ibs/100, aliq_cbs/100)
                        desc_tipi = buscar_descricao_tipi(ncm_val, df_tipi)
                        
                        link_lei = f"https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm#:~:text={ncm_formatado_pontos}"
                        formula_excel = f'=HYPERLINK("{link_lei}", "📜 Base Legal")'
                        link_cosmos = f"https://cosmos.bluesoft.com.br/ncms/{ncm_limpo}"
                        
                        resultados_lote.append({
                            'NCM Original': ncm_val, 'CFOP': cfop_val, 'Descrição TIPI': desc_tipi,
                            'Novo CST': res[3], 'cClassTrib': res[0], 'Regra Aplicada': res[1],
                            'Status Tributário': res[2], 
                            'Link Conferência (Web)': link_cosmos, 
                            'Base Legal (Clique Aqui)': formula_excel 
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
            except Exception as e: st.error(f"Erro ao processar arquivo: {e}")

# ==============================================================================
# MODO 3: VALIDADOR XML (REFORMA)
# ==============================================================================
elif modo_app == "🛡️ Validador XML (Reforma)":
    st.markdown("""
    <div class="header-container">
        <div class="main-header">Validador XML - Reforma Tributária</div>
        <div class="sub-header">Auditoria de Tags IBS/CBS e Classificação em Arquivos de Teste</div>
    </div>
    """, unsafe_allow_html=True)
    st.info("ℹ️ Suba arquivos XML (ou um ZIP) emitidos com o layout de teste da Reforma. O sistema confrontará as tags com o cálculo interno.")
    uploaded_xmls = st.file_uploader("Selecione XMLs soltos ou Arquivo ZIP", type=['xml', 'zip'], accept_multiple_files=True)
    if uploaded_xmls:
        fingerprint_validador = calcular_fingerprint_uploads(uploaded_xmls)
        if st.session_state.get('last_validador_upload') != fingerprint_validador:
            st.session_state.df_validador = pd.DataFrame(processar_arquivos_com_barra(uploaded_xmls, 'AUTO'))
            st.session_state.last_validador_upload = fingerprint_validador
            st.rerun()
    if not st.session_state.df_validador.empty:
        df_auditado = auditar_df(st.session_state.df_validador.copy(), aliq_ibs/100, aliq_cbs/100, regime_tributario)
        divergencias = []
        revisoes = []
        corretos = []
        total_rows = len(df_auditado)
        # Fix #4: guard para total_rows == 0
        if total_rows == 0:
            st.info("Nenhum item para analisar.")
        else:
            prog_bar = st.progress(0, text="🔍 Confrontando XML vs Regras...")
            # Fix #4: usa enumerate para índice sequencial seguro
            for i, (_, row) in enumerate(df_auditado.iterrows()):
                xml_ibs = row.get('XML_vIBS', 0.0)
                xml_class_raw = row.get('XML_cClass', '')
                xml_class = (
                    '' if xml_class_raw is None or pd.isna(xml_class_raw)
                    else str(xml_class_raw).strip()
                )
                sys_ibs = row.get('vIBS', 0.0)
                sys_class_raw = row.get('cClassTrib', '')
                sys_class = (
                    '' if sys_class_raw is None or pd.isna(sys_class_raw)
                    else str(sys_class_raw).strip()
                )
                xml_cbs = row.get('XML_vCBS', 0.0)
                sys_cbs = row.get('vCBS', 0.0)
                cfop = motor.normalizar_cfop(row.get('CFOP'))
                operacao_ok, descricao_operacao, detalhe_operacao = motor.validar_cclasstrib_operacao(
                    cfop, xml_class, sys_class, contexto=row
                )

                if not xml_class:
                    status_class = "❌ Ausente"
                else:
                    status_class = "✅ OK" if xml_class == sys_class else "❌ Divergente"
                status_operacao = "✅ Compatível" if operacao_ok else "❌ Incompatível"
                validacao_valores = motor.validar_valores_ibs_cbs(
                    cfop, row.get('Novo CST', ''), xml_ibs, xml_cbs,
                    sys_ibs, sys_cbs, regime_tributario, contexto=row
                )
                base_xml = row.get('XML_vBC')
                base_sistema = row.get(
                    'Base IBS/CBS Sistema',
                    motor.calcular_base_ibs_cbs(row)['base_calculo'],
                )
                validacao_base = motor.validar_base_ibs_cbs(
                    base_xml, base_sistema, validacao_valores['calcula'],
                    tolerancia=validacao_valores['tolerancia'],
                )
                requer_revisao = (
                    validacao_valores.get('requer_revisao', False)
                    or validacao_base.get('requer_revisao', False)
                )
                if requer_revisao:
                    status_class = "⚠️ Revisão necessária"
                    status_operacao = "⚠️ Condições não comprovadas"
                status_ibs = validacao_valores['status_ibs']
                status_cbs = validacao_valores['status_cbs']
                status_valor = validacao_valores['status_valor']
                diferenca_ibs = validacao_valores['diferenca_ibs']
                diferenca_cbs = validacao_valores['diferenca_cbs']
                tolerancia = validacao_valores['tolerancia']
                if validacao_valores['calcula'] is True:
                    tratamento_calculo = 'Calcular e confrontar IBS/CBS'
                elif validacao_valores['calcula'] is False:
                    tratamento_calculo = 'Não calcular IBS/CBS'
                else:
                    tratamento_calculo = 'Revisar documentos antes de calcular'

                item = {
                    'Chave NFe': row['Chave NFe'], 'Num NFe': row['Num NFe'],
                    'Produto': row['Produto'], 'NCM': row['NCM'], 'CFOP': cfop,
                    'Operação CFOP': descricao_operacao,
                    'Valor Produto': row.get('Valor', 0.0),
                    'Base IBS/CBS XML': base_xml,
                    'Base IBS/CBS Sistema': base_sistema,
                    'Diferença Base': validacao_base['diferenca_base'],
                    'Status Base': validacao_base['status_base'],
                    'Composição da Base': row.get('Composição da Base', ''),
                    'cClass XML': xml_class, 'cClass Sistema': sys_class,
                    'vIBS XML': xml_ibs, 'vIBS Sistema': sys_ibs,
                    'Diferença IBS': diferenca_ibs,
                    'vCBS XML': xml_cbs, 'vCBS Sistema': sys_cbs,
                    'Diferença CBS': diferenca_cbs,
                    'Tolerância': tolerancia,
                    'Status Classif.': status_class, 'Status Operação': status_operacao,
                    'Análise da Operação': detalhe_operacao, 'Status IBS': status_ibs,
                    'Status CBS': status_cbs, 'Status Valor': status_valor,
                    'Tratamento do Cálculo': tratamento_calculo
                }

                if requer_revisao:
                    recomendacoes_revisao = [validacao_valores['recomendacao']]
                    if validacao_base.get('recomendacao'):
                        recomendacoes_revisao.append(validacao_base['recomendacao'])
                    item['Recomendação / Esperado'] = " | ".join(
                        dict.fromkeys(recomendacoes_revisao))
                    revisoes.append(item)
                elif (
                        not operacao_ok
                        or not validacao_valores['correto']
                        or not validacao_base['correto']):
                    sugestoes = []
                    if status_class == "❌ Divergente":
                        sugestoes.append(f"Alterar cClass de '{xml_class}' para '{sys_class}'")
                    elif not operacao_ok:
                        sugestoes.append(detalhe_operacao)
                    if not validacao_valores['correto']:
                        sugestoes.append(validacao_valores['recomendacao'])
                    if not validacao_base['correto']:
                        sugestoes.append(validacao_base['recomendacao'])
                    item['Recomendação / Esperado'] = " | ".join(sugestoes)
                    divergencias.append(item)
                else:
                    item['Recomendação / Esperado'] = "Nenhuma ação necessária"
                    corretos.append(item)

                if i % 10 == 0:
                    prog_bar.progress((i + 1) / total_rows)
            prog_bar.empty()
        st.divider()
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Itens Analisados", total_rows)
        k2.metric("Conformes", len(corretos))
        k3.metric("Com Divergência", len(divergencias), delta_color="inverse")
        k4.metric("Revisão Fiscal", len(revisoes), delta_color="off")
        
        df_div = pd.DataFrame(divergencias) if divergencias else pd.DataFrame()
        df_rev = pd.DataFrame(revisoes) if revisoes else pd.DataFrame()
        df_corr = pd.DataFrame(corretos) if corretos else pd.DataFrame()
        
        if not df_div.empty:
            st.error(f"🚨 Encontramos {len(divergencias)} itens com divergência na tag de Reforma!")
            exibir_dataframe_paginado(df_div, "validador_divergencias")
        if not df_rev.empty:
            st.warning(
                f"⚠️ {len(revisoes)} itens dependem de documentação complementar "
                "e não foram aprovados automaticamente."
            )
            exibir_dataframe_paginado(df_rev, "validador_revisoes")
        if df_div.empty and df_rev.empty:
            st.success("🎉 Parabéns! Todos os XMLs analisados estão em conformidade com as regras do sistema.")
            
        excel_validacao = utils.gerar_excel_validacao_xml(df_div, df_corr, df_rev)
        st.download_button("📥 Baixar Relatório de Validação XML", excel_validacao, "Relatorio_Validacao_XML.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ==============================================================================
# MODO 4: CALCULADORA ONLINE RTC
# ==============================================================================
elif modo_app == "🧮 Calculadora Online RTC":
    st.markdown("""
    <div class="header-container">
        <div class="main-header">Calculadora Online RTC</div>
        <div class="sub-header">Integração Oficial com a Receita Federal (Motor de Cálculo)</div>
    </div>
    """, unsafe_allow_html=True)
    
    # Fix #14: verifica credenciais antes do upload para feedback imediato
    _cred_id, _cred_sec = motor.ler_credenciais()
    if not _cred_id or not _cred_sec:
        st.warning(
            "⚠️ **Credenciais não encontradas.** Configure `RTC_CLIENT_ID` e `RTC_CLIENT_SECRET` "
            "em `.streamlit/secrets.toml` ou em variáveis de ambiente antes de usar esta função (exceto para API Local)."
        )

    url_api = url_api_selecionada if 'url_api_selecionada' in locals() else motor.URL_API_RTC_OFICIAL
    st.caption(f"O endpoint em uso é: {url_api}")
    
    uploaded_xmls = st.file_uploader("Selecione XMLs soltos ou Arquivo ZIP", type=['xml', 'zip'], accept_multiple_files=True, key="rtc_uploader")
    
    if uploaded_xmls:
        fingerprint_rtc = calcular_fingerprint_uploads(uploaded_xmls)
        if 'rtc_lista_bruta' not in st.session_state or st.session_state.get('last_rtc_upload') != fingerprint_rtc:
            with st.spinner("Extraindo itens dos XMLs..."):
                st.session_state.rtc_lista_bruta = processar_arquivos_com_barra(uploaded_xmls, 'SAIDA')
                st.session_state.last_rtc_upload = fingerprint_rtc
                st.rerun()
                
        if 'rtc_lista_bruta' in st.session_state:
            df_bruto = pd.DataFrame(st.session_state.rtc_lista_bruta)
            
            if not df_bruto.empty:
                df_unicos = df_bruto.groupby(['NCM', 'CFOP', 'Valor'], dropna=False).first().reset_index()
                
                col1, col2 = st.columns(2)
                col1.metric("Total de Itens Brutos", len(df_bruto))
                col2.metric("Cálculos únicos", len(df_unicos), help="Agrupados por NCM, CFOP e valor para não reutilizar tributos em bases diferentes.")
                
                if st.button("🚀 Simular Classificação Online", type="primary"):
                    import asyncio
                    itens_lote = [
                        {"ncm": row['NCM'], "cfop": row['CFOP'], "valor": row.get('Valor', 100.0)}
                        for _, row in df_unicos.iterrows()
                    ]
                    loop = asyncio.new_event_loop()
                    try:
                        resultados_api = loop.run_until_complete(
                            motor.simular_calculadora_rtc_lote(
                                itens_lote, url_api,
                                municipio=int(municipio_rtc), uf=uf_rtc
                            )
                        )
                    finally:
                        loop.close()
                    for idx, resp in enumerate(resultados_api):
                        resp['NCM'] = itens_lote[idx]['ncm']
                        resp['CFOP'] = itens_lote[idx]['cfop']
                        resp['Valor'] = itens_lote[idx]['valor']

                    df_api = pd.DataFrame(resultados_api)
                    df_final = pd.merge(df_bruto, df_api, on=['NCM', 'CFOP', 'Valor'], how='left')
                    
                    # Check for errors in the responses and alert the user
                    erros_api = [r['Status_API'] for r in resultados_api if "Erro" in r['Status_API']]
                    if erros_api:
                        unique_errors = set(erros_api)
                        st.warning(
                            f"⚠️ A consulta à API RTC retornou erro(s) para {len(erros_api)} item(ns). "
                            f"Detalhe dos erros: {', '.join(unique_errors)}"
                        )
                    else:
                        st.success("✅ Processamento concluído!")
                    
                    cols_exibir = [c for c in ['Chave NFe', 'Num NFe', 'Produto', 'NCM', 'CFOP', 'Valor', 'cClassTrib_API', 'vIBS_API', 'vCBS_API', 'Status_API'] if c in df_final.columns]
                    exibir_dataframe_paginado(df_final[cols_exibir], "calculadora_rtc")
                    
                    output = io.BytesIO()
                    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
                        df_final.to_excel(writer, index=False, sheet_name='Calculadora_RTC')
                        writer.sheets['Calculadora_RTC'].set_column('A:Z', 18)
                    
                    st.download_button(
                        label="📥 Baixar Resultado Completo (Excel)",
                        data=output.getvalue(),
                        file_name="Resultado_Calculadora_RTC.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
