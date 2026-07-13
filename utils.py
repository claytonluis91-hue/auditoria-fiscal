"""
utils.py — Funções utilitárias do cClass Auditor AI.
Extraídas de app.py (Fix #8) para facilitar testes e manutenção.
"""
import io
import hashlib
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
    """Gera fórmula Excel com hyperlink para a LC 214 referente ao NCM."""
    ncm_fmt = formatar_ncm_pontos(ncm)
    link = f"https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm#:~:text={ncm_fmt}"
    return f'=HYPERLINK("{link}", "📜 Base Legal")'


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


def gerar_excel_final_com_links(df_para_excel: pd.DataFrame) -> bytes:
    """Gera Excel de resultado do Consultor com formatação profissional."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df_para_excel.to_excel(writer, index=False, sheet_name='Classificacao_Fiscal')
        writer.sheets['Classificacao_Fiscal'].set_column('A:Z', 20)
    return output.getvalue()


def gerar_excel_saneamento(df_v: pd.DataFrame, df_c: pd.DataFrame) -> bytes:
    """Gera Excel de resumo consolidado por NCM/Produto para saneamento de ERP."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        cols_base = ['NCM', 'CFOP', 'Produto']
        cols_extra = ['Novo CST', 'cClassTrib', 'DescRegra', 'Status', 'Validação TIPI']

        if not df_v.empty:
            cols_presentes = [c for c in cols_base + cols_extra if c in df_v.columns]
            df_resumo_v = df_v[cols_presentes].groupby(cols_base, as_index=False).first()
            df_resumo_v['Base Legal (Clique Aqui)'] = df_resumo_v['NCM'].apply(criar_link_lei)
            df_resumo_v.to_excel(writer, sheet_name='Resumo_Saidas', index=False)
            writer.sheets['Resumo_Saidas'].set_column('A:Z', 18)
            writer.sheets['Resumo_Saidas'].set_column('C:C', 40)

        if not df_c.empty:
            cols_presentes = [c for c in cols_base + cols_extra if c in df_c.columns]
            df_resumo_c = df_c[cols_presentes].groupby(cols_base, as_index=False).first()
            df_resumo_c['Base Legal (Clique Aqui)'] = df_resumo_c['NCM'].apply(criar_link_lei)
            df_resumo_c.to_excel(writer, sheet_name='Resumo_Entradas', index=False)
            writer.sheets['Resumo_Entradas'].set_column('A:Z', 18)
            writer.sheets['Resumo_Entradas'].set_column('C:C', 40)

    return output.getvalue()


def converter_df_para_excel(df: pd.DataFrame) -> bytes:
    """Exporta um DataFrame simples para bytes Excel (openpyxl)."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Resultado')
    return output.getvalue()
