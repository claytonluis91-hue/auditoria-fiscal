"""Interface Streamlit do simulador integrado de DF-e e apuração assistida."""

from __future__ import annotations

import time
from html import escape
from xml.etree import ElementTree as ET

import pandas as pd
import streamlit as st

import danfe_rtc
import sefaz_dfe
import simulador_fiscal as fiscal


STATE_KEY = "simulador_fiscal_estado"


def obter_estado() -> dict:
    if STATE_KEY not in st.session_state:
        st.session_state[STATE_KEY] = fiscal.estado_inicial()
    return st.session_state[STATE_KEY]


def resetar_simulacao() -> None:
    st.session_state[STATE_KEY] = fiscal.estado_inicial()
    for chave in list(st.session_state):
        if str(chave).startswith("sim_") and chave != STATE_KEY:
            del st.session_state[chave]


def carregar_cenario() -> None:
    estado = obter_estado()
    fiscal.carregar_cenario_exemplo(estado)


def _aplicar_preset_aliquotas() -> None:
    from consulta_2027 import CBS_PADRAO
    presets = {"Teste 2026": (.1, 0.0, .9), "Regime geral 2027": (.05, .05, float(CBS_PADRAO))}
    valores = presets.get(st.session_state.get("sim_preset"))
    if valores:
        st.session_state["sim_ibs_uf"], st.session_state["sim_ibs_mun"], st.session_state["sim_cbs"] = valores


def _empresa_label(empresa: dict) -> str:
    return f"{empresa['razao']} · {fiscal.formatar_cnpj(empresa['cnpj'])}"


def _empresa_selecionada(estado: dict, cnpj: str) -> dict:
    return fiscal.empresa_por_cnpj(estado["empresas"], cnpj) or estado["empresas"][0]


def _status_html(status: str) -> str:
    classe = "sim-status-green" if status == "Disponível" or "Extinto" in status or "Quitado" in status else "sim-status-yellow"
    return f'<span class="sim-status {classe}">{escape(status or "Em aberto")}</span>'


def _injetar_css() -> None:
    st.markdown(
        """
        <style>
        .sim-hero {padding:24px 28px;border-radius:20px;background:linear-gradient(125deg,#373230,#746a69);color:white;margin-bottom:18px;box-shadow:0 16px 36px rgba(16,44,76,.16)}
        .sim-hero h1{font-size:2rem;margin:0 0 5px;letter-spacing:-.035em}.sim-hero p{margin:0;color:#fff6e8}.sim-kicker{font-size:.72rem;font-weight:800;letter-spacing:.12em;color:#fca422;text-transform:uppercase}
        .sim-note{border:1px solid #bcc9d6;background:#fff;padding:18px;border-radius:12px;color:#373230;box-shadow:0 8px 22px rgba(20,45,70,.07)}
        .sim-note-head{display:grid;grid-template-columns:1.2fr .8fr;gap:14px;border-bottom:2px solid #746a69;padding-bottom:12px;margin-bottom:12px}.sim-note-head h2{margin:0;color:#373230}.sim-note-head small{color:#637184}.sim-key{font-family:monospace;background:#eff4f8;border-radius:6px;padding:8px;font-size:.78rem;word-break:break-all}
        .sim-parties{display:grid;grid-template-columns:1fr 1fr;gap:10px}.sim-box{border:1px solid #d9e1e8;border-radius:8px;padding:10px}.sim-box span{font-size:.65rem;color:#66788a;text-transform:uppercase;font-weight:800}.sim-box strong{display:block;margin-top:4px}.sim-totals{display:grid;grid-template-columns:repeat(6,1fr);gap:1px;background:#d9e1e8;margin-top:12px;border:1px solid #d9e1e8}.sim-total{background:#f7fafc;padding:8px}.sim-total span{display:block;font-size:.58rem;text-transform:uppercase;color:#627285}.sim-total strong{font-size:.78rem}.sim-status{display:inline-block;border-radius:999px;padding:4px 9px;font-size:.72rem;font-weight:800}.sim-status-green{background:#dff7ed;color:#087252}.sim-status-yellow{background:#fff1c9;color:#875800}
        .sim-legal{border-left:4px solid #d9a827;background:#fff9e9;padding:10px 14px;border-radius:6px;color:#5f4b15;font-size:.85rem}
        @media(max-width:800px){.sim-parties,.sim-note-head{grid-template-columns:1fr}.sim-totals{grid-template-columns:repeat(2,1fr)}}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _cabecalho() -> None:
    st.markdown(
        """
        <section class="sim-hero">
          <div class="sim-kicker">LC 214/2025 · NT 2025.002-RTC</div>
          <h1>Simulador DF-e & Apuração Assistida</h1>
          <p>Emissão didática, XML RTC, DANFE A4, créditos condicionados e conciliação IBS/CBS.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )
    st.warning("Ambiente exclusivamente didático e de homologação. Nenhum documento é assinado, transmitido ou autorizado pela SEFAZ/RFB.")


def _controles_globais(estado: dict) -> tuple[dict, str]:
    esquerda, meio, direita, acoes = st.columns([1.8, 1, 1, 1.25])
    with esquerda:
        cnpj = st.selectbox(
            "Empresa ativa",
            [e["cnpj"] for e in estado["empresas"]],
            format_func=lambda valor: _empresa_label(_empresa_selecionada(estado, valor)),
            key="sim_empresa_ativa",
        )
    with meio:
        competencia = st.text_input("Competência", value=estado["competencia"], key="sim_competencia")
        if competencia != estado["competencia"] and len(competencia) == 7:
            estado["competencia"] = competencia
    with direita:
        st.text_input("Regime", value="Regime Regular", disabled=True)
    with acoes:
        st.caption("Cenário")
        a, b = st.columns(2)
        if a.button("Exemplo", width="stretch", help="Carrega três documentos conectando as empresas de exemplo."):
            fiscal.carregar_cenario_exemplo(estado)
            st.rerun()
        if b.button("Resetar", width="stretch", help="Limpa documentos, ajustes e eventos da simulação."):
            resetar_simulacao()
            st.rerun()
    return _empresa_selecionada(estado, cnpj), estado["competencia"]


def _novo_documento_da_tela(estado: dict, emitente: dict, destinatario: dict) -> dict:
    item = {
        "codigo": st.session_state.get("sim_codigo", "ITEM-001"),
        "descricao": st.session_state.get("sim_descricao", "Mercadoria para revenda"),
        "ncm": st.session_state.get("sim_ncm", "39269090"),
        "cfop": st.session_state.get("sim_cfop", "5102"),
        "cst": st.session_state.get("sim_cst", "000"),
        "cClassTrib": st.session_state.get("sim_cclass", "000001"),
        "unidade": st.session_state.get("sim_unidade", "UN"),
        "quantidade": st.session_state.get("sim_quantidade", 1.0),
        "valor_unitario": st.session_state.get("sim_valor", 1000.0),
        "p_ibs_uf": st.session_state.get("sim_ibs_uf", .1),
        "p_ibs_mun": st.session_state.get("sim_ibs_mun", 0.0),
        "p_cbs": st.session_state.get("sim_cbs", .9),
    }
    return fiscal.criar_documento(
        emitente, destinatario, item,
        numero=int(st.session_state.get("sim_numero", len(estado["documentos"]) + 1)),
        serie=int(st.session_state.get("sim_serie", 1)),
        emissao=st.session_state.get("sim_emissao"),
        tipo_operacao=st.session_state.get("sim_tipo", "Venda de Mercadoria (NF-e)"),
        condicao=st.session_state.get("sim_condicao", "À vista"),
        competencia=estado["competencia"],
    )


def _emissor(estado: dict) -> None:
    st.subheader("Emissor de documentos fiscais eletrônicos")
    st.caption("Configure uma operação, confira o cálculo por fora e envie o mesmo documento à apuração assistida.")
    col_e, col_d = st.columns(2)
    opcoes = [e["cnpj"] for e in estado["empresas"]]
    with col_e:
        emit_cnpj = st.selectbox("Emitente (fornecedor)", opcoes, format_func=lambda c: _empresa_label(_empresa_selecionada(estado, c)), key="sim_emit")
    with col_d:
        dest_cnpj = st.selectbox("Destinatário (adquirente)", opcoes, index=min(1, len(opcoes) - 1), format_func=lambda c: _empresa_label(_empresa_selecionada(estado, c)), key="sim_dest")
    emitente = _empresa_selecionada(estado, emit_cnpj)
    destinatario = _empresa_selecionada(estado, dest_cnpj)
    a, b, c, d = st.columns([1.8, .7, .7, 1])
    with a:
        st.selectbox("Tipo de operação", ["Venda de Mercadoria (NF-e)", "Prestação de Serviço (NFS-e)", "Nota de Débito", "Nota de Crédito"], key="sim_tipo")
    with b:
        st.number_input("Número", min_value=1, value=len(estado["documentos"]) + 1, step=1, key="sim_numero")
    with c:
        st.number_input("Série", min_value=1, value=1, step=1, key="sim_serie")
    with d:
        st.date_input("Emissão", key="sim_emissao")

    st.markdown("##### Dados fiscais do item")
    i1, i2, i3, i4 = st.columns([2.2, 1, .8, .8])
    i1.text_input("Descrição", value="Mercadoria para revenda", key="sim_descricao")
    i2.text_input("NCM", value="39269090", max_chars=8, key="sim_ncm", help="Nomenclatura Comum do Mercosul, com 8 dígitos.")
    i3.text_input("CFOP", value="5102", max_chars=4, key="sim_cfop")
    i4.text_input("Código", value="ITEM-001", key="sim_codigo")
    j1, j2, j3, j4, j5 = st.columns([.8, 1, 1, .8, 1])
    j1.text_input("CST IBS/CBS", value="000", max_chars=3, key="sim_cst", help="Código de Situação Tributária do IBS/CBS.")
    j2.text_input("cClassTrib", value="000001", max_chars=6, key="sim_cclass", help="Classificação tributária de 6 dígitos conforme tabelas RTC.")
    j3.number_input("Quantidade", min_value=0.0, value=1.0, step=1.0, key="sim_quantidade")
    j4.text_input("Unidade", value="UN", key="sim_unidade")
    j5.number_input("Valor unitário", min_value=0.0, value=1000.0, step=100.0, key="sim_valor")

    p1, p2, p3, p4 = st.columns(4)
    for chave, valor in (("sim_ibs_uf", .1), ("sim_ibs_mun", 0.0), ("sim_cbs", .9)):
        st.session_state.setdefault(chave, valor)
    p1.selectbox(
        "Preset de alíquotas", ["Teste 2026", "Regime geral 2027", "Personalizado"],
        key="sim_preset", on_change=_aplicar_preset_aliquotas,
    )
    p2.number_input("IBS UF (%)", min_value=0.0, max_value=50.0, step=.05, key="sim_ibs_uf")
    p3.number_input("IBS municipal (%)", min_value=0.0, max_value=50.0, step=.05, key="sim_ibs_mun")
    p4.number_input("CBS (%)", min_value=0.0, max_value=50.0, step=.1, key="sim_cbs")
    st.selectbox("Condição financeira", ["À vista", "A prazo (30 dias)", "A prazo (60 dias)", "A prazo (90 dias)"], key="sim_condicao")

    doc = _novo_documento_da_tela(estado, emitente, destinatario)
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("Base", fiscal.moeda(doc["base"]))
    m2.metric("IBS UF", fiscal.moeda(doc["v_ibs_uf"]))
    m3.metric("IBS Mun", fiscal.moeda(doc["v_ibs_mun"]))
    m4.metric("Total IBS", fiscal.moeda(doc["v_ibs"]))
    m5.metric("CBS", fiscal.moeda(doc["v_cbs"]))
    m6.metric("vNFTot", fiscal.moeda(doc["total"]), help="Até 28/02/2027, IBS e CBS de teste ficam fora das parcelas e do total a pagar.")
    erros = []
    if emitente["cnpj"] == destinatario["cnpj"]:
        erros.append("Emitente e destinatário devem ser empresas diferentes.")
    if len(str(doc["itens"][0].get("cst", ""))) != 3:
        erros.append("CST IBS/CBS deve ter 3 dígitos.")
    if len(str(doc["itens"][0].get("cClassTrib", ""))) != 6:
        erros.append("cClassTrib deve ter 6 dígitos.")
    if erros:
        st.error(" ".join(erros))
    acao1, acao2, acao3 = st.columns([1.6, 1.2, 1.25])
    if acao1.button("Emitir e enviar à apuração", type="primary", disabled=bool(erros), width="stretch"):
        if not any(d["id"] == doc["id"] for d in estado["documentos"]):
            estado["documentos"].append(doc)
            fiscal.log_evento(estado, "Documento emitido", f"Nota {doc['numero']} registrada para emitente e adquirente", doc["id"])
            st.success("Documento registrado: débito do fornecedor e crédito A Apropriar do adquirente foram criados.")
        else:
            st.info("Este documento já está na apuração.")
    xml = fiscal.gerar_xml_rtc(doc)
    acao2.download_button("Baixar XML RTC", xml, f"NFe_{doc['chave']}.xml", "application/xml", width="stretch")
    if acao3.button("Enviar ao Visualizador", width="stretch"):
        estado["xml_visualizador"] = xml
        st.success("XML pronto na aba Visualizador e DANFE.")
    with st.expander("Duplicatas geradas"):
        st.dataframe(pd.DataFrame(doc["parcelas"]), hide_index=True, width="stretch")


def _html_danfe(doc: dict) -> str:
    def texto(valor) -> str:
        return escape(str(valor or "—"))

    def quadro(titulo: str, campos: list) -> str:
        if not campos:
            return ""
        dados = "".join(
            f'<div class="sim-total"><span>{texto(rotulo)}</span><strong>{texto(valor)}</strong></div>'
            for rotulo, valor in campos
        )
        return f'<h4>{texto(titulo)}</h4><div class="sim-totals">{dados}</div>'

    itens = []
    for item in doc["itens"]:
        colunas = (
            item["codigo"], item["descricao"], item["ncm"], item["cfop"], item["cst"],
            item["cClassTrib"], item["quantidade_danfe"], item["unitario_danfe"], item["produto_danfe"],
        )
        itens.append("<tr>" + "".join(f"<td>{texto(coluna)}</td>" for coluna in colunas) + "</tr>")
        if item["tributos_danfe"]:
            tributos = " · ".join(
                f"<b>{texto(rotulo)}</b> {texto(valor)}" for rotulo, valor in item["tributos_danfe"]
            )
            itens.append(f'<tr><td colspan="9">{tributos}</td></tr>')
    emitente, destinatario = doc["emitente"], doc["destinatario"]
    tag_total = doc["tag_total"] or "Valor"
    aviso = f"<small>{texto(doc['aviso_danfe'])}</small>" if doc["aviso_danfe"] else ""
    return f"""
    <section class="sim-note">
      <div class="sim-note-head"><div>{aviso}<h2>DANFE RTC</h2><b>{texto(doc['natureza'])}</b></div>
      <div><b>NF-e {texto(doc['numero'])} · Série {texto(doc['serie'])} · {texto(doc['emissao'])}</b>
      <div class="sim-key">{texto(doc['chave'])}</div><small>Protocolo: {texto(doc['protocolo'])}</small></div></div>
      <div class="sim-parties"><div class="sim-box"><span>Emitente</span><strong>{texto(emitente['razao'])}</strong>
      <small>{texto(emitente['documento'])} · {texto(emitente['uf'])} · CRT {texto(doc['crt'])}</small></div>
      <div class="sim-box"><span>Destinatário</span><strong>{texto(destinatario['razao'])}</strong>
      <small>{texto(destinatario['documento'])} · {texto(destinatario['uf'])}</small></div></div>
      {quadro("Total do ICMS/IPI", doc["totais_icms"])}
      {quadro("Total do IBS/CBS/IS", doc["totais_rtc"])}
      {quadro("Total da nota", [(tag_total, doc["total_danfe"])])}
      <div style="overflow:auto;margin-top:12px"><table class="nfe-table"><thead><tr>
      <th>Cód.</th><th>Produto</th><th>NCM</th><th>CFOP</th><th>CST</th><th>cClassTrib</th>
      <th>Qtd.</th><th>Unitário XML</th><th>Total produto XML</th></tr></thead>
      <tbody>{''.join(itens)}</tbody></table></div>
    </section>"""


def _documento_exemplo(estado: dict) -> dict:
    return fiscal.criar_documento(estado["empresas"][0], estado["empresas"][1], {
        "codigo": "RTC-001", "descricao": "Produto exemplo RTC", "ncm": "39269090", "cfop": "5102",
        "cst": "000", "cClassTrib": "000001", "unidade": "UN", "quantidade": 2,
        "valor_unitario": 500, "p_ibs_uf": .1, "p_ibs_mun": 0, "p_cbs": .9,
    }, numero=2026001, competencia=estado["competencia"])


def _xml_por_chave(estado: dict, chave: str) -> bytes:
    for origem in ("danfe_xml_enviado", "xml_visualizador"):
        xml = estado.get(origem)
        if xml and danfe_rtc.ler_nfe(xml)["chave"] == chave:
            return xml
    for documento in estado["documentos"]:
        if documento.get("chave") == chave and documento.get("modelo") == "55":
            if documento.get("xml_original"):
                return documento["xml_original"]
            if not documento.get("origem", "").startswith("XML Importado:"):
                return fiscal.gerar_xml_rtc(documento)
    if not sefaz_dfe.configurada():
        raise ValueError("Chave ausente na sessão. Envie o XML ou configure a consulta autorizada à SEFAZ (veja o README).")
    if time.monotonic() < estado.get("danfe_sefaz_bloqueio", 0):
        raise ValueError("A SEFAZ limitou as consultas. Aguarde uma hora após a última rejeição 656.")
    return sefaz_dfe.consultar_xml(chave)


def _consulta_por_chave(estado: dict) -> bytes | None:
    with st.form("sim_danfe_form_chave"):
        texto = st.text_input("Chave de acesso da NF-e", max_chars=65, placeholder="44 caracteres")
        consultar = st.form_submit_button("Abrir DANFE", type="primary")
    if consultar:
        ultimo = estado.get("danfe_resultado_chave")
        estado.pop("danfe_resultado_chave", None)
        try:
            chave = danfe_rtc.validar_chave(texto)
            xml = ultimo[1] if ultimo and ultimo[0] == chave else _xml_por_chave(estado, chave)
            if danfe_rtc.ler_nfe(xml)["chave"] != chave:
                raise ValueError("O XML encontrado pertence a outra chave de acesso.")
            estado["danfe_resultado_chave"] = (chave, xml)
        except ValueError as exc:
            if getattr(exc, "status", "") == "656":
                estado["danfe_sefaz_bloqueio"] = time.monotonic() + 3600
            st.warning(str(exc))
            return None
    resultado = estado.get("danfe_resultado_chave")
    return resultado[1] if resultado else None


def _visualizador(estado: dict) -> None:
    st.subheader("Visualizador de DANFE RTC")
    st.caption("NF-e modelo 55 · Referência de leiaute NT 2026.010 v1.10")
    opcoes = ["XML", "Chave de acesso", "Exemplo"]
    if estado.get("xml_visualizador"):
        opcoes.insert(1, "XML do emissor")
    origem = st.radio("Origem da NF-e", opcoes, horizontal=True, key="sim_danfe_origem")
    if origem == "Chave de acesso":
        xml = _consulta_por_chave(estado)
    elif origem == "Exemplo":
        xml = fiscal.gerar_xml_rtc(_documento_exemplo(estado))
    elif origem == "XML do emissor":
        xml = estado["xml_visualizador"]
    else:
        arquivo = st.file_uploader("XML completo da NF-e", type=["xml"], key="sim_xml_viewer")
        xml = arquivo.getvalue() if arquivo else None
    if not xml:
        return
    try:
        doc = danfe_rtc.ler_nfe(xml)
    except ValueError as exc:
        st.warning(str(exc))
        return
    if origem == "XML":
        estado["danfe_xml_enviado"] = xml
    espelho, auditoria, inspetor = st.tabs(["DANFE", "Tributos por item", "XML de origem"])
    with espelho:
        st.markdown(_html_danfe(doc), unsafe_allow_html=True)
        pdf = fiscal.gerar_danfe_pdf(doc)
        st.download_button("Baixar DANFE em PDF", pdf, f"DANFE_{doc['chave']}.pdf", "application/pdf", type="primary")
        st.caption("Os preços exibidos correspondem aos campos vUnCom e vProd do XML. O arquivo pode não registrar o preço comercial praticado.")
    with auditoria:
        linhas = [
            {"Item": numero, "Produto": item["descricao"], "Campo": campo, "Valor": valor}
            for numero, item in enumerate(doc["itens"], 1) for campo, valor in item["tributos_danfe"]
        ]
        if linhas:
            st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch")
        else:
            st.info("O XML não contém valores de IBS, CBS ou Imposto Seletivo por item.")
    with inspetor:
        raiz = danfe_rtc.ler_xml(xml)
        ET.indent(raiz, space="  ")
        st.code(ET.tostring(raiz, encoding="unicode"), language="xml", line_numbers=True)
        st.download_button("Baixar XML de origem", xml, f"NFe_{doc['chave']}.xml", "application/xml")


def render_danfe() -> None:
    _injetar_css()
    _visualizador(obter_estado())


def _importador(estado: dict) -> None:
    with st.expander("Importar XMLs de Empresa Real", expanded=False):
        st.caption("Aceita vários XMLs ou ZIPs. A carga só é efetivada depois da pré-validação e escolha do CNPJ titular.")
        arquivos = st.file_uploader("XMLs / ZIP da competência", type=["xml", "zip"], accept_multiple_files=True, key="sim_import_files")
        if st.button("Ler e pré-validar arquivos", disabled=not arquivos):
            docs, erros = fiscal.documentos_de_uploads([(a.name, a.getvalue()) for a in arquivos])
            cnpjs = {}
            for doc in docs:
                for parte in (doc["emitente"], doc["destinatario"]):
                    if parte.get("cnpj"):
                        cnpjs[parte["cnpj"]] = parte
            estado["importacao_preview"] = {"documentos": docs, "erros": erros, "cnpjs": cnpjs}
        preview = estado.get("importacao_preview")
        if not preview:
            return
        if preview["erros"]:
            st.warning(f"{len(preview['erros'])} arquivo(s) rejeitado(s).")
            with st.expander("Detalhes dos erros"):
                st.code("\n".join(preview["erros"]))
        if not preview["documentos"]:
            st.error("Nenhum XML válido foi identificado.")
            return
        opcoes = list(preview["cnpjs"])
        titular = st.selectbox("Empresa titular da apuração", opcoes, format_func=lambda c: f"{preview['cnpjs'][c].get('razao','Empresa')} · {fiscal.formatar_cnpj(c)}", key="sim_titular_import")
        classificacao = fiscal.classificar_importacao(preview["documentos"], titular)
        a, b, c, d, e = st.columns(5)
        a.metric("XMLs válidos", len(preview["documentos"]))
        b.metric("Saídas", len(classificacao["saidas"]))
        c.metric("Entradas", len(classificacao["entradas"]))
        d.metric("Débitos", fiscal.moeda(classificacao["debitos"]))
        e.metric("Créditos", fiscal.moeda(classificacao["creditos"]))
        if classificacao["alertas"]:
            st.warning(f"{classificacao['alertas']} XML(s) sem grupo IBS/CBS destacado.")
        linhas = [{"arquivo/origem": d["origem"], "número": d["numero"], "direção": d["direcao"], "emitente": d["emitente"].get("razao"), "destinatário": d["destinatario"].get("razao"), "IBS": d["v_ibs"], "CBS": d["v_cbs"], "status": d["status_credito"]} for d in preview["documentos"]]
        st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch")
        if st.button("Confirmar e carregar na Apuração Assistida", type="primary"):
            fiscal.cadastrar_empresa(estado["empresas"], preview["cnpjs"][titular])
            adicionados = 0
            for doc in classificacao["saidas"] + classificacao["entradas"]:
                fiscal.cadastrar_empresa(estado["empresas"], doc["emitente"])
                fiscal.cadastrar_empresa(estado["empresas"], doc["destinatario"])
                existente = next((
                    registro for registro in estado["documentos"]
                    if fiscal.documento_importado(registro) and registro["chave"] == doc["chave"]
                    and registro["modelo"] == doc["modelo"]
                ), None)
                if existente is None:
                    estado["documentos"].append(doc)
                    fiscal.log_evento(estado, "XML Importado", f"{doc['numero']} classificado como {doc['direcao']}", doc["id"])
                    adicionados += 1
                elif not existente.get("ambiente") and doc.get("ambiente"):
                    existente["ambiente"] = doc["ambiente"]
            estado["importacao_preview"] = None
            st.success(f"{adicionados} documento(s) carregado(s).")
            st.rerun()


def _eventos_fiscais(estado: dict) -> None:
    with st.expander("Eventos fiscais das notas importadas"):
        st.caption("Vincule XMLs procEventoNFe pelo protocolo e pela chave. Eles ficam disponíveis para conferência documental.")
        arquivos = st.file_uploader(
            "XMLs de eventos processados", type=["xml"], accept_multiple_files=True, key="sim_eventos_fiscais",
        )
        if st.button("Vincular eventos fiscais", disabled=not arquivos):
            vinculados = 0
            ja_vinculados = 0
            for arquivo in arquivos:
                try:
                    evento = fiscal.ler_evento_fiscal(arquivo.getvalue(), arquivo.name)
                    if fiscal.vincular_evento_fiscal(estado, evento):
                        vinculados += 1
                    else:
                        ja_vinculados += 1
                except ValueError as exc:
                    st.warning(f"{arquivo.name} · {exc}")
            if vinculados or ja_vinculados:
                st.success(f"{vinculados} evento(s) vinculado(s) · {ja_vinculados} já registrado(s)")
        eventos = [
            {
                "Nota": doc["numero"], "Ambiente": "Produção" if e["ambiente"] == "1" else "Homologação",
                "Evento": e["descricao"], "Código": e["tipo"], "Protocolo informado": e["protocolo"],
                "Registro no XML": e["registro"], "Arquivo": e["arquivo"], "SHA-256": e["sha256"],
            }
            for doc in estado["documentos"] for e in doc.get("eventos_fiscais", ())
        ]
        if eventos:
            st.dataframe(pd.DataFrame(eventos), hide_index=True, width="stretch")


def _linha_documento(estado: dict, doc: dict, visao: str) -> None:
    colunas = st.columns([.65, 1.4, 1, 1, 1.1, 1.35, 2.2])
    colunas[0].write(f"**{doc['numero']}**")
    colunas[1].write(doc["emitente"]["razao"] if visao == "entrada" else doc["destinatario"]["razao"])
    colunas[2].write(fiscal.moeda(doc["base"]))
    colunas[3].write(fiscal.moeda(doc["v_ibs"]))
    colunas[4].write(fiscal.moeda(doc["v_cbs"]))
    status = doc["status_credito"] if visao == "entrada" else doc["status_debito"]
    colunas[5].markdown(_status_html(status), unsafe_allow_html=True)
    with colunas[6]:
        if fiscal.documento_importado(doc):
            st.caption(doc["status_credito"] if visao == "entrada" else doc["status_debito"])
            if doc["status_debito"] != "Extinto":
                with st.expander("Conciliar"):
                    with st.form(f"sim_conciliar_{visao}_{doc['id']}"):
                        referencia = st.text_input("Referência do comprovante ou evento")
                        dia = st.date_input("Data da extinção")
                        modalidade = st.selectbox("Modalidade", list(fiscal.MODALIDADES), format_func=fiscal.MODALIDADES.get)
                        ibs = st.number_input("IBS conciliado", min_value=0.0, step=0.01)
                        cbs = st.number_input("CBS conciliada", min_value=0.0, step=0.01)
                        comprovante = st.file_uploader(
                            "Comprovante para referência (opcional)", key=f"sim_comprovante_{visao}_{doc['id']}",
                            help="Registra o nome e a impressão SHA-256 do arquivo na conciliação.",
                        )
                        solicitou = st.form_submit_button("Registrar conciliação")
                    if solicitou:
                        try:
                            fiscal.registrar_extincao_conciliada(
                                estado, doc["id"], referencia=referencia, data_evento=dia,
                                modalidade=modalidade, ibs=ibs, cbs=cbs,
                                comprovante=(comprovante.name, comprovante.getvalue()) if comprovante else None,
                            )
                        except ValueError as exc:
                            st.warning(str(exc))
                        else:
                            st.rerun()
            if registros := doc.get("extincoes_conciliadas"):
                with st.expander("Conciliações registradas"):
                    for registro in registros:
                        st.write(f"{registro['data']} · {registro['referencia']}")
                        st.caption(f"IBS {fiscal.moeda(registro['ibs'])} · CBS {fiscal.moeda(registro['cbs'])}")
                        if comprovante := registro.get("comprovante"):
                            st.caption(comprovante["nome"])
                            st.code(comprovante["sha256"])
        elif doc["status_debito"] == "Extinto":
            st.caption(doc.get("modalidade_extincao") or "Extinto")
            if doc.get("rad"):
                st.caption(f"RAD {fiscal.moeda(doc['rad']['tributo'])} · Líquido {fiscal.moeda(doc['rad']['liquido_fornecedor'])}")
        elif visao == "entrada":
            if st.button("Optar pelo RAD", key=f"rad_{doc['id']}", help="Recolhimento pelo adquirente: abate o tributo do valor devido ao fornecedor."):
                fiscal.extinguir_debito(estado, doc["id"], "rad")
                st.rerun()
        else:
            modalidade = st.selectbox("Extinguir por", ["Pagamento pelo fornecedor", "Split Payment", "Compensação com créditos"], key=f"modal_{doc['id']}", label_visibility="collapsed")
            mapa = {"Pagamento pelo fornecedor": "fornecedor", "Split Payment": "split", "Compensação com créditos": "compensacao"}
            if st.button("Simular extinção", key=f"quit_{doc['id']}"):
                try:
                    fiscal.extinguir_debito(estado, doc["id"], mapa[modalidade])
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))


def _apuracao(estado: dict, empresa: dict) -> None:
    st.subheader("Apuração assistida IBS/CBS")
    _importador(estado)
    _eventos_fiscais(estado)
    with st.expander("Conciliar split payment por CSV"):
        st.caption("Somente na simulação. Confira os comprovantes antes de importar. O CSV não autentica o pagamento. "
                   "Use a chave como texto, ambiente 1 ou 2, data AAAA-MM-DD e valores sem milhar.")
        st.download_button("Baixar modelo de split", fiscal.CABECALHO_SPLIT + "\n", "split.csv", "text/csv")
        arquivo = st.file_uploader("Registros de split", type=["csv"], key="sim_split_csv")
        if st.button("Conciliar lote", disabled=arquivo is None):
            try:
                total = fiscal.conciliar_split_csv(estado, arquivo.name, arquivo.getvalue())
            except (ValueError, fiscal.csv.Error) as erro:
                st.warning(f"Nenhuma conciliação aplicada. {erro}")
            else:
                st.success(f"{total} registro(s) conciliado(s) na simulação.")
    regra = st.toggle(
        "Aplicar regra transitória de apropriação escritural",
        value=bool(estado.get("regra_transitoria")),
        help="Aplica-se aos cenários simulados. XMLs importados exigem conciliação registrada.",
        key="sim_regra_transitoria",
    )
    estado["regra_transitoria"] = regra
    resumo = fiscal.apuracao(estado, empresa["cnpj"], estado["competencia"])
    a, b, c, d, e = st.columns(5)
    a.metric("Débitos do período", fiscal.moeda(resumo["debitos_ibs"] + resumo["debitos_cbs"]))
    b.metric("Créditos disponíveis", fiscal.moeda(resumo["creditos_ibs"] + resumo["creditos_cbs"]))
    c.metric("Créditos a apropriar", fiscal.moeda(resumo["pendentes_ibs"] + resumo["pendentes_cbs"]))
    d.metric("Ajustes", fiscal.moeda(resumo["ajustes_ibs"] + resumo["ajustes_cbs"]))
    saldo = resumo["saldo_total"]
    e.metric("Valor a recolher" if saldo >= 0 else "Saldo credor", fiscal.moeda(abs(saldo)))
    st.markdown(
        f"<div class='sim-legal'><b>Art. 47 da LC 214/2025:</b> o crédito nasce A Apropriar e é liberado quando o débito da operação é extinto por modalidade do art. 27. IBS e CBS permanecem segregados.</div>",
        unsafe_allow_html=True,
    )
    ibs, cbs = st.columns(2)
    ibs.markdown("##### IBS (UF + Município)")
    ibs.write(f"Débitos {fiscal.moeda(resumo['debitos_ibs'])} − Créditos {fiscal.moeda(resumo['creditos_ibs'])} + Ajustes {fiscal.moeda(resumo['ajustes_ibs'])} = **{fiscal.moeda(resumo['saldo_ibs'])}**")
    cbs.markdown("##### CBS")
    cbs.write(f"Débitos {fiscal.moeda(resumo['debitos_cbs'])} − Créditos {fiscal.moeda(resumo['creditos_cbs'])} + Ajustes {fiscal.moeda(resumo['ajustes_cbs'])} = **{fiscal.moeda(resumo['saldo_cbs'])}**")

    saidas, entradas = st.tabs([f"Fornecimentos / Débitos ({len(resumo['saidas'])})", f"Aquisições / Créditos ({len(resumo['entradas'])})"])
    with saidas:
        st.caption("Nota · Adquirente · Base · IBS · CBS · Extinção · Ação")
        if not resumo["saidas"]:
            st.info("Nenhuma saída nesta competência para a empresa ativa.")
        for doc in resumo["saidas"]:
            _linha_documento(estado, doc, "saida")
            st.divider()
    with entradas:
        st.caption("Nota · Fornecedor · Base · IBS · CBS · Crédito · Ação")
        if not resumo["entradas"]:
            st.info("Nenhuma entrada nesta competência para a empresa ativa.")
        for doc in resumo["entradas"]:
            _linha_documento(estado, doc, "entrada")
            st.divider()
    if st.button("Avançar para Mês Subsequente (Conciliação)", help="Gera estornos dos créditos escriturais ainda sem extinção e avança a competência."):
        nova, gerados = fiscal.avancar_competencia(estado, empresa["cnpj"])
        st.success(f"Competência avançada para {nova}. {gerados} ajuste(s) de estorno gerado(s).")
        st.rerun()


def _ajustes(estado: dict, empresa: dict) -> None:
    st.subheader("Ajustes diretos e trilha de auditoria")
    manual, lote, log = st.tabs(["Ajuste manual", "Importação CSV", "Log de auditoria"])
    with manual:
        with st.form("sim_ajuste_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            tributo = c1.selectbox("Tributo", ["IBS", "CBS"])
            tipo = c2.selectbox("Tipo", ["Positivo - aumenta débito", "Positivo - estorna crédito", "Negativo - reduz débito", "Negativo - adiciona crédito"])
            valor = c3.number_input("Valor", min_value=0.01, value=100.0, step=10.0)
            justificativa = st.text_area("Justificativa obrigatória", placeholder="Ex.: correção de base de cálculo")
            enviado = st.form_submit_button("Aplicar ajuste", type="primary")
        if enviado:
            try:
                fiscal.adicionar_ajuste(estado, cnpj=empresa["cnpj"], competencia=estado["competencia"], tributo=tributo, tipo=tipo, valor=valor, justificativa=justificativa)
                st.success("Ajuste aplicado ao demonstrativo.")
            except ValueError as exc:
                st.error(str(exc))
        ajustes = fiscal.apuracao(estado, empresa["cnpj"], estado["competencia"])["ajustes"]
        if ajustes:
            st.dataframe(pd.DataFrame(ajustes), hide_index=True, width="stretch")
    with lote:
        st.download_button("Baixar modelo CSV", fiscal.modelo_csv(), "modelo_ajustes_ibscbs.csv", "text/csv")
        arquivo = st.file_uploader("CSV separado por ponto e vírgula", type=["csv"], key="sim_ajustes_csv")
        if st.button("Processar ajustes do CSV", disabled=arquivo is None):
            try:
                total, erros = fiscal.importar_ajustes_csv(estado, arquivo.getvalue())
                st.success(f"{total} ajuste(s) importado(s).")
                if erros:
                    st.warning("\n".join(erros))
            except ValueError as exc:
                st.error(str(exc))
    with log:
        eventos = pd.DataFrame(reversed(estado.get("auditoria", [])))
        if eventos.empty:
            st.info("A trilha será preenchida por emissões, importações, extinções e ajustes.")
        else:
            st.dataframe(eventos, hide_index=True, width="stretch")


def render() -> None:
    _injetar_css()
    _cabecalho()
    estado = obter_estado()
    empresa, _ = _controles_globais(estado)
    emissor, visualizador, apuracao, ajustes = st.tabs([
        "Emissor DF-e", "Visualizador e DANFE", "Apuração Assistida", "Ajustes e Auditoria",
    ])
    with emissor:
        _emissor(estado)
    with visualizador:
        _visualizador(estado)
    with apuracao:
        _apuracao(estado, empresa)
    with ajustes:
        _ajustes(estado, empresa)
