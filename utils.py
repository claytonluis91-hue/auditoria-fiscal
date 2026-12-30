"""
utils.py — Funções utilitárias do cClass Auditor AI.
Extraídas de app.py (Fix #8) para facilitar testes e manutenção.
"""
import io
import hashlib
import re
import pandas as pd


# ---------------------------------------------------------------------------
# Formatação de NCM
# ---------------------------------------------------------------------------

def formatar_ncm_pontos(ncm: str) -> str:
    """Formata um NCM numérico para o padrão 'XXXX.XX.XX' ou 'XX.XX'."""
    n = str(ncm).replace('.', '').replace(' ', '').strip()
    if len(n) == 8:
        return f"{n[:4]}.{n[4:6]}.{n[6:]}"
    if len(n) == 4:
        return f"{n[:2]}.{n[2:]}"
    return n


# ---------------------------------------------------------------------------
# Fingerprint de uploads (cache anti-reprocessamento)
# ---------------------------------------------------------------------------

def calcular_fingerprint_uploads(arquivos) -> str | None:
    """Gera um hash SHA-256 dos arquivos enviados para detectar mudanças."""
    digest = hashlib.sha256()
    for arquivo in sorted(arquivos or [], key=lambda item: item.name.lower()):
        digest.update(arquivo.name.encode('utf-8', errors='ignore'))
        digest.update(arquivo.getvalue())
    return digest.hexdigest() if arquivos else None


# ---------------------------------------------------------------------------
# Link para base legal
# ---------------------------------------------------------------------------

def criar_link_lei(ncm: str) -> str:
    """Aceita somente uma NCM completa e devolve a URL oficial."""
    codigo = str(ncm).strip()
    if not re.fullmatch(r"[0-9]{4}(?:[0-9]{4}|[.][0-9]{2}[.][0-9]{2})", codigo):
        return ""
    return "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm#:~:text=" + formatar_ncm_pontos(codigo)


# ---------------------------------------------------------------------------
# Geração de Excels
# ---------------------------------------------------------------------------

def gerar_modelo_excel() -> bytes:
    """Gera planilha modelo para upload em lote no Consultor."""
    df_modelo = pd.DataFrame({
        'NCM': ['1006.30.21', '3004.90.69', '2202.10.00'],
        'CFOP': ['5102', '5405', '5102'],
        'Descricao_Interna': ['Arroz (Exemplo)', 'Medicamento (Exemplo)', 'Refrigerante (Exemplo)']
    })
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df_modelo.to_excel(writer, index=False, sheet_name='Modelo_Importacao')
    return output.getvalue()


def _excel_literal(output):
    return pd.ExcelWriter(output, engine="xlsxwriter", engine_kwargs={
        "options": {"strings_to_urls": False, "strings_to_formulas": False}
    })


def _aba_consulta(writer, dados, nome):
    dados.to_excel(writer, index=False, sheet_name=nome)
    aba = writer.sheets[nome]
    aba.freeze_panes(1, 1)
    for i, coluna in enumerate(dados.columns):
        aba.set_column(i, i, 46 if coluna in ("Produto", "Descrição TIPI", "Regra Aplicada", "DescRegra") else 22)
    if not dados.empty:
        aba.autofilter(0, 0, len(dados), len(dados.columns) - 1)
    titulo = "Base Legal (Clique Aqui)"
    campo = "NCM Original" if "NCM Original" in dados else "NCM"
    if titulo in dados and campo in dados:
        coluna = dados.columns.get_loc(titulo)
        for linha, (codigo, link) in enumerate(zip(dados[campo], dados[titulo]), 1):
            url = criar_link_lei(codigo)
            if url and url == str(link) and linha <= 65530:
                aba.write_url(linha, coluna, url, string="Consultar LC 214")


def gerar_excel_final_com_links(df_para_excel: pd.DataFrame) -> bytes:
    output = io.BytesIO()
    with _excel_literal(output) as writer:
        _aba_consulta(writer, df_para_excel, "Classificacao_Fiscal")
    return output.getvalue()


def gerar_excel_saneamento(df_v: pd.DataFrame, df_c: pd.DataFrame) -> bytes:
    """Gera Excel de resumo consolidado por NCM/Produto para saneamento de ERP."""
    output = io.BytesIO()
    with _excel_literal(output) as writer:
        cols_base = ['NCM', 'CFOP', 'Produto']
        cols_extra = ['XML_CST_RTC', 'XML_cClass', 'Novo CST', 'cClassTrib', 'DescRegra', 'Status', 'Validação TIPI', 'Critério local']

        for dados, nome in ((df_v, "Resumo_Saidas"), (df_c, "Resumo_Entradas")):
            if dados.empty:
                continue
            presentes = [c for c in cols_base + cols_extra if c in dados.columns]
            resumo = dados[presentes].drop_duplicates().copy()
            resumo["Base Legal (Clique Aqui)"] = resumo["NCM"].apply(criar_link_lei)
            _aba_consulta(writer, resumo, nome)

    return output.getvalue()


def gerar_excel_validacao_xml(
        df_divergentes: pd.DataFrame, df_corretos: pd.DataFrame,
        df_revisao: pd.DataFrame | None = None) -> bytes:
    """Gera relatório visual de validação XML com resumo e destaques por status."""
    if df_revisao is None:
        df_revisao = pd.DataFrame()
    output = io.BytesIO()
    with pd.ExcelWriter(
            output, engine='xlsxwriter',
            engine_kwargs={'options': {'strings_to_urls': False, 'strings_to_formulas': False}}) as writer:
        workbook = writer.book

        cor_laranja = '#F97316'
        cor_laranja_escuro = '#C2410C'
        cor_azul = '#1E3A5F'
        cor_fundo = '#F8FAFC'
        cor_texto = '#1F2937'
        cor_borda = '#CBD5E1'
        cor_verde = '#DCFCE7'
        cor_verde_texto = '#166534'
        cor_vermelho = '#FEE2E2'
        cor_vermelho_texto = '#991B1B'
        cor_amarelo = '#FEF3C7'
        cor_amarelo_texto = '#92400E'
        cor_azul_claro = '#E0F2FE'
        cor_azul_texto = '#075985'

        fmt_titulo = workbook.add_format({
            'bold': True, 'font_size': 20, 'font_color': '#FFFFFF',
            'bg_color': cor_laranja, 'align': 'left', 'valign': 'vcenter',
        })
        fmt_subtitulo = workbook.add_format({
            'font_size': 10, 'font_color': '#475569', 'bg_color': cor_fundo,
            'align': 'left', 'valign': 'vcenter',
        })
        fmt_cabecalho = workbook.add_format({
            'bold': True, 'font_color': '#FFFFFF', 'bg_color': cor_azul,
            'align': 'center', 'valign': 'vcenter', 'text_wrap': True,
            'border': 0,
        })
        fmt_secao = workbook.add_format({
            'bold': True, 'font_size': 12, 'font_color': cor_laranja_escuro,
            'bg_color': '#FFEDD5', 'align': 'left', 'valign': 'vcenter',
        })
        fmt_rotulo = workbook.add_format({
            'bold': True, 'font_color': '#475569', 'bg_color': '#FFFFFF',
            'align': 'center', 'valign': 'vcenter',
            'top': 1, 'left': 1, 'right': 1, 'border_color': cor_borda,
        })
        fmt_numero = workbook.add_format({
            'bold': True, 'font_size': 18, 'font_color': cor_texto,
            'bg_color': '#FFFFFF', 'align': 'center', 'valign': 'vcenter',
            'bottom': 1, 'left': 1, 'right': 1, 'border_color': cor_borda,
        })
        fmt_moeda = workbook.add_format({'num_format': 'R$ #,##0.00'})
        fmt_decimal = workbook.add_format({'num_format': '#,##0.00'})
        fmt_texto = workbook.add_format({
            'font_color': cor_texto, 'valign': 'top',
        })
        fmt_identificador = workbook.add_format({
            'font_color': cor_texto, 'valign': 'top', 'num_format': '@',
        })
        fmt_texto_wrap = workbook.add_format({
            'font_color': cor_texto, 'valign': 'top', 'text_wrap': True,
        })
        fmt_ok = workbook.add_format({
            'bg_color': cor_verde, 'font_color': cor_verde_texto,
        })
        fmt_erro = workbook.add_format({
            'bg_color': cor_vermelho, 'font_color': cor_vermelho_texto,
        })
        fmt_alerta = workbook.add_format({
            'bg_color': cor_amarelo, 'font_color': cor_amarelo_texto,
        })
        fmt_na = workbook.add_format({
            'bg_color': cor_azul_claro, 'font_color': cor_azul_texto,
        })

        resumo = workbook.add_worksheet('Resumo')
        writer.sheets['Resumo'] = resumo
        resumo.hide_gridlines(2)
        resumo.set_tab_color(cor_laranja)
        resumo.set_column('A:A', 3)
        resumo.set_column('B:I', 16)
        resumo.set_row(0, 34)
        resumo.merge_range('B1:I1', 'Relatório de Validação XML — IBS/CBS', fmt_titulo)
        resumo.merge_range(
            'B2:I2',
            'Conferência de classificação tributária, operação e valores informados no XML.',
            fmt_subtitulo,
        )

        total = len(df_divergentes) + len(df_revisao) + len(df_corretos)
        resumo.merge_range('B4:C4', 'ITENS ANALISADOS', fmt_rotulo)
        resumo.merge_range('D4:E4', 'COM DIVERGÊNCIA', fmt_rotulo)
        resumo.merge_range('F4:G4', 'REVISÃO FISCAL', fmt_rotulo)
        resumo.merge_range('H4:I4', 'CONFORMES', fmt_rotulo)
        resumo.merge_range('B5:C6', total, fmt_numero)
        resumo.merge_range('D5:E6', len(df_divergentes), fmt_numero)
        resumo.merge_range('F5:G6', len(df_revisao), fmt_numero)
        resumo.merge_range('H5:I6', len(df_corretos), fmt_numero)

        resumo.merge_range('B8:I8', 'LEGENDA VISUAL', fmt_secao)
        resumo.write('B10', 'Conforme', fmt_ok)
        resumo.write('D10', 'Divergente', fmt_erro)
        resumo.write('F10', 'Atenção', fmt_alerta)
        resumo.write('H10', 'Não se aplica', fmt_na)
        resumo.merge_range(
            'B12:I14',
            'Operações sem incidência não são tratadas como cálculo correto. '
            'Quando IBS/CBS não devem ser calculados, o relatório exibe “Não se aplica”; '
            'qualquer valor informado indevidamente é destacado como divergência. '
            'Amostras, bonificações, doações, transferências e remessas sem comprovação '
            'ficam em “Revisão Fiscal” e nunca são aprovadas automaticamente. '
            'A base é recomposta com produto/serviço, frete, seguro, outros, II e IS, '
            'deduzindo desconto e os tributos previstos na NT 2025.002-RTC. '
            'Na comparação de base e valores, diferenças a partir de R$ 0,01 são divergentes.',
            fmt_texto_wrap,
        )
        resumo.set_row(11, 24)
        resumo.set_row(12, 24)
        resumo.set_row(13, 24)
        resumo.freeze_panes(2, 1)

        def escrever_aba(nome, df, cor_aba, descricao):
            planilha = workbook.add_worksheet(nome)
            writer.sheets[nome] = planilha
            planilha.hide_gridlines(2)
            planilha.set_tab_color(cor_aba)
            planilha.set_row(0, 32)

            ultima_coluna = max(len(df.columns) - 1, 3)
            planilha.merge_range(
                0, 0, 0, ultima_coluna,
                f'{nome} — Validação XML IBS/CBS', fmt_titulo,
            )
            planilha.merge_range(1, 0, 1, ultima_coluna, descricao, fmt_subtitulo)

            if df.empty:
                planilha.merge_range(
                    4, 0, 5, max(ultima_coluna, 3),
                    'Nenhum item nesta categoria.', fmt_texto,
                )
                planilha.set_column(0, max(ultima_coluna, 3), 20)
                return

            df.to_excel(writer, index=False, sheet_name=nome, startrow=4)
            linhas, colunas = df.shape
            planilha.add_table(
                4, 0, 4 + linhas, colunas - 1,
                {
                    'name': f'Tabela{nome}',
                    'style': 'Table Style Medium 2',
                    'columns': [{'header': str(col)} for col in df.columns],
                },
            )
            planilha.set_row(4, 34, fmt_cabecalho)
            planilha.freeze_panes(5, min(5, colunas))
            for indice, coluna in enumerate(df.columns):
                nome_coluna = str(coluna)
                largura = 16
                formato = fmt_texto
                if nome_coluna in {'Produto', 'Operação CFOP'}:
                    largura = 28
                    formato = fmt_texto_wrap
                elif nome_coluna in {
                        'Análise da Operação', 'Recomendação / Esperado', 'Matemática local',
                        'Comparação RTC', 'Divergências fiscais', 'Avisos e pendências', 'Achados',
                        'Tratamento do Cálculo', 'Composição da Base'}:
                    largura = 42
                    formato = fmt_texto_wrap
                elif nome_coluna == 'Chave NFe':
                    largura = 48
                    formato = fmt_identificador
                elif nome_coluna in {
                        'Valor Produto', 'vIBS XML', 'vIBS Sistema',
                        'vCBS XML', 'vCBS Sistema', 'Diferença IBS',
                        'Diferença CBS', 'Tolerância',
                        'Base IBS/CBS XML', 'Base IBS/CBS Sistema',
                        'Diferença Base'}:
                    largura = 15
                    formato = (
                        fmt_moeda
                        if nome_coluna in {
                            'Valor Produto', 'Base IBS/CBS XML',
                            'Base IBS/CBS Sistema',
                        }
                        else fmt_decimal
                    )
                elif nome_coluna == 'Status Valor':
                    largura = 38
                    formato = fmt_texto_wrap
                elif nome_coluna.startswith('Status'):
                    largura = 24
                    formato = fmt_texto_wrap
                elif nome_coluna in {'NCM', 'CFOP', 'Num NFe'}:
                    largura = 13
                    formato = fmt_identificador
                elif 'cClass' in nome_coluna:
                    largura = 16
                    formato = fmt_identificador
                planilha.set_column(indice, indice, largura, formato)

                if (
                        nome_coluna in {'Chave NFe', 'NCM', 'CFOP', 'Num NFe'}
                        or 'cClass' in nome_coluna):
                    for deslocamento, valor in enumerate(df[coluna].fillna('')):
                        texto_identificador = str(valor).strip()
                        if texto_identificador:
                            planilha.write_string(
                                5 + deslocamento, indice,
                                texto_identificador, fmt_identificador)
                        else:
                            planilha.write_blank(
                                5 + deslocamento, indice, None,
                                fmt_identificador)

                if nome_coluna.startswith('Status'):
                    intervalo = (5, indice, 4 + linhas, indice)
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'Divergente', 'format': fmt_erro,
                        'stop_if_true': True,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'Incompatível', 'format': fmt_erro,
                        'stop_if_true': True,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'indevid', 'format': fmt_erro,
                        'stop_if_true': True,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'OK', 'format': fmt_ok,
                        'stop_if_true': True,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'Compatível', 'format': fmt_ok,
                        'stop_if_true': True,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'Não se aplica', 'format': fmt_na,
                        'stop_if_true': True,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'Revisão', 'format': fmt_alerta,
                        'stop_if_true': True,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'text', 'criteria': 'containing',
                        'value': 'Não conclusivo', 'format': fmt_alerta,
                        'stop_if_true': True,
                    })

                if nome_coluna in {
                        'Diferença IBS', 'Diferença CBS',
                        'Diferença Base'}:
                    intervalo = (5, indice, 4 + linhas, indice)
                    planilha.conditional_format(*intervalo, {
                        'type': 'cell', 'criteria': '>=',
                        'value': 0.01, 'format': fmt_erro,
                    })
                    planilha.conditional_format(*intervalo, {
                        'type': 'cell', 'criteria': '<',
                        'value': 0.01, 'format': fmt_ok,
                    })

            for linha_excel in range(5, 5 + linhas):
                planilha.set_row(linha_excel, 60)
            planilha.set_row(4, 34, fmt_cabecalho)

        escrever_aba(
            'Divergentes', df_divergentes, '#DC2626',
            'Itens que exigem correção de classificação, operação ou valores.',
        )
        escrever_aba(
            'Revisao_Fiscal', df_revisao, '#F59E0B',
            'Itens não conclusivos: validar documentos e condições legais antes de aprovar.',
        )
        escrever_aba(
            'Corretos', df_corretos, '#16A34A',
            'Itens compatíveis com as regras e sem valores indevidos.',
        )

    return output.getvalue()


def converter_df_para_excel(df: pd.DataFrame) -> bytes:
    """Exporta um DataFrame simples para bytes Excel (openpyxl)."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Resultado')
    return output.getvalue()
