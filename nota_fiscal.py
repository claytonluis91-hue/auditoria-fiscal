"""Cálculos e renderização da prévia ilustrativa de uma NF-e com IBS/CBS."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html import escape

import pandas as pd


CENTAVOS = Decimal("0.01")


def _decimal(valor) -> Decimal:
    if valor is None or pd.isna(valor):
        return Decimal("0")
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    else:
        texto = texto.replace(",", ".")
    try:
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return Decimal("0")


def formatar_moeda(valor) -> str:
    numero = _decimal(valor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    formatado = f"{numero:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {formatado}"


def calcular_itens_nota(itens: pd.DataFrame, *, teste=False) -> tuple[pd.DataFrame, dict[str, float]]:
    """Calcula IBS e CBS por fora para cada item e retorna os totais da nota."""
    colunas = [
        "Descrição", "NCM", "CFOP", "Qtd.", "Un.", "Valor unitário",
        "IBS (%)", "CBS (%)", "Valor produtos", "Valor IBS", "Valor CBS", "Total item",
    ]
    if itens is None or itens.empty:
        vazio = pd.DataFrame(columns=colunas)
        return vazio, {"produtos": 0.0, "ibs": 0.0, "cbs": 0.0, "tributos": 0.0, "nota": 0.0}

    calculados = []
    for _, item in itens.iterrows():
        descricao = str(item.get("Descrição", "")).strip()
        if not descricao:
            continue
        quantidade = max(_decimal(item.get("Qtd.", 0)), Decimal("0"))
        valor_unitario = max(_decimal(item.get("Valor unitário", 0)), Decimal("0"))
        aliquota_ibs = max(_decimal(item.get("IBS (%)", 0)), Decimal("0"))
        aliquota_cbs = max(_decimal(item.get("CBS (%)", 0)), Decimal("0"))

        valor_produtos = (quantidade * valor_unitario).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
        valor_ibs = (valor_produtos * aliquota_ibs / Decimal("100")).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
        valor_cbs = (valor_produtos * aliquota_cbs / Decimal("100")).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
        total_item = valor_produtos if teste else valor_produtos + valor_ibs + valor_cbs

        calculados.append({
            "Descrição": descricao,
            "NCM": str(item.get("NCM", "")).strip(),
            "CFOP": str(item.get("CFOP", "")).strip(),
            "Qtd.": float(quantidade),
            "Un.": str(item.get("Un.", "UN")).strip() or "UN",
            "Valor unitário": float(valor_unitario),
            "IBS (%)": float(aliquota_ibs),
            "CBS (%)": float(aliquota_cbs),
            "Valor produtos": float(valor_produtos),
            "Valor IBS": float(valor_ibs),
            "Valor CBS": float(valor_cbs),
            "Total item": float(total_item),
        })

    resultado = pd.DataFrame(calculados, columns=colunas)
    produtos = _decimal(resultado["Valor produtos"].sum()) if not resultado.empty else Decimal("0")
    ibs = _decimal(resultado["Valor IBS"].sum()) if not resultado.empty else Decimal("0")
    cbs = _decimal(resultado["Valor CBS"].sum()) if not resultado.empty else Decimal("0")
    tributos = ibs + cbs
    return resultado, {
        "produtos": float(produtos),
        "ibs": float(ibs),
        "cbs": float(cbs),
        "tributos": float(tributos),
        "nota": float(produtos if teste else produtos + tributos),
    }


def gerar_preview_nota_html(dados: dict, itens: pd.DataFrame, totais: dict[str, float]) -> str:
    """Monta uma representação segura e imprimível da nota fiscal."""
    def campo(nome: str, padrao: str = "—") -> str:
        valor = str(dados.get(nome, "")).strip() or padrao
        return escape(valor)

    linhas = []
    for numero, item in itens.reset_index(drop=True).iterrows():
        linhas.append(
            "<tr>"
            f"<td>{numero + 1:02d}</td>"
            f"<td><strong>{escape(str(item['Descrição']))}</strong><small>NCM {escape(str(item['NCM']))} · CFOP {escape(str(item['CFOP']))}</small></td>"
            f"<td>{item['Qtd.']:g} {escape(str(item['Un.']))}</td>"
            f"<td>{formatar_moeda(item['Valor unitário'])}</td>"
            f"<td><span class='tax-chip tax-ibs'>{item['IBS (%)']:.2f}% · {formatar_moeda(item['Valor IBS'])}</span></td>"
            f"<td><span class='tax-chip tax-cbs'>{item['CBS (%)']:.2f}% · {formatar_moeda(item['Valor CBS'])}</span></td>"
            f"<td><strong>{formatar_moeda(item['Total item'])}</strong></td>"
            "</tr>"
        )

    linhas_html = "".join(linhas) or "<tr><td colspan='7'>Inclua ao menos um item para visualizar a nota.</td></tr>"
    return f"""
    <section class="nfe-paper">
      <div class="nfe-ribbon">PRÉVIA ILUSTRATIVA · SEM VALOR FISCAL</div>
      <header class="nfe-top">
        <div>
          <span class="eyebrow">Documento Auxiliar da Nota Fiscal Eletrônica</span>
          <h2>NF-e</h2>
          <p>{campo('natureza')}</p>
        </div>
        <div class="nfe-number">
          <span>Número</span><strong>{campo('numero', '000001')}</strong>
          <span>Série</span><strong>{campo('serie', '1')}</strong>
          <span>Emissão</span><strong>{campo('emissao')}</strong>
        </div>
      </header>
      <div class="party-grid">
        <div class="party-card"><span>Emitente</span><strong>{campo('emitente_nome')}</strong><p>CNPJ {campo('emitente_cnpj')} · {campo('emitente_uf')}</p></div>
        <div class="party-card"><span>Destinatário</span><strong>{campo('destinatario_nome')}</strong><p>CNPJ/CPF {campo('destinatario_documento')} · {campo('destinatario_uf')}</p></div>
      </div>
      <div class="nfe-table-wrap">
        <table class="nfe-table">
          <thead><tr><th>#</th><th>Produto</th><th>Qtd.</th><th>Preço</th><th class="ibs-head">IBS por fora</th><th class="cbs-head">CBS por fora</th><th>Total</th></tr></thead>
          <tbody>{linhas_html}</tbody>
        </table>
      </div>
      <div class="nfe-summary">
        <div class="explain-box"><strong>Como ler esta prévia</strong><p>{"Destaque de teste sem acréscimo ao total." if dados.get("teste") else "O total inclui IBS e CBS destacados por fora."}</p></div>
        <div class="totals-box">
          <div><span>Produtos</span><strong>{formatar_moeda(totais['produtos'])}</strong></div>
          <div class="ibs-total"><span>IBS destacado</span><strong>{formatar_moeda(totais['ibs'])}</strong></div>
          <div class="cbs-total"><span>CBS destacada</span><strong>{formatar_moeda(totais['cbs'])}</strong></div>
          <div class="grand-total"><span>Total da nota</span><strong>{formatar_moeda(totais['nota'])}</strong></div>
        </div>
      </div>
      <footer class="nfe-footer">Demonstração educacional. Não transmite, assina ou autoriza NF-e na SEFAZ.</footer>
    </section>
    """
