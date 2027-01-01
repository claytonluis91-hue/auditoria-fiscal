"""Orientações de transição para consulta, sem efeitos no resultado da validação."""
from datetime import date

from rtc_validacao import data_emissao
from transicao_rtc import COBRANCA


ATO_30 = "https://www.in.gov.br/en/web/dou/-/ato-conjunto-rfb/cgibs-n-30-de-30-de-dezembro-de-2026-753415551"
ATO_31 = "https://cgibs.gov.br/upload/arquivos/202612/31111005-ato-conjunto-rfb-cgibs-31-30-12-261231-110524.pdf"
CGSN_200 = "https://www.in.gov.br/en/web/dou/-/resolucao-cgsn-n-200-de-28-de-dezembro-de-2026-753087811"
SPLIT = "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/comunicado-conjunto-rfb-cgibs"
SIMPLES = (
    "A opção pelo regime regular feita de 01/09 a 30/10/2026 permanece válida. "
    "De 01/01 a 28/02/2027, seus efeitos na apuração e no recolhimento estão suspensos. "
    "Confira separadamente o destaque no XML."
)


def orientar_item(emissao, regime, mono, unidade):
    dia = data_emissao(emissao)
    if not dia or dia < date(2027, 1, 1):
        return ""
    notas = []
    if dia < COBRANCA and str(regime) == "Simples com opção regular confirmada":
        notas.append("Resolução CGSN 200/2026 · " + SIMPLES)
    if str(mono) == "True" and str(unidade).strip().upper() in {"L", "LT", "LITRO", "LITROS"}:
        notas.append("Ato Conjunto 31/2026 · Confira se o combustível consta no art. 1º. "
                     "Se abrangido, revise volume a 20 °C e etapa da cadeia conforme arts. 6º e 7º.")
    return " | ".join(notas)


def anotar_relatorio(dados):
    """Inclui orientação só quando aplicável, sem criar divergência ou modificar valores."""
    if dados.empty:
        return
    campos = ["Emissão", "Regime IBS/CBS", "XML_gIBSCBSMono", "Unidade Comercial"]
    linhas = dados.reindex(columns=campos).itertuples(index=False, name=None)
    notas = [orientar_item(*linha) for linha in linhas]
    if any(notas):
        dados["Orientação de transição"] = notas


def exibir(st):
    with st.expander("Transição de 2027 · prazos, Simples e combustíveis"):
        st.markdown(f"**01/01 a 28/02 · Simples Nacional** — {SIMPLES} [Resolução CGSN 200, art. 1º]({CGSN_200})")
        st.markdown(
            "**28/02 · Saldo de teste** — O saldo a recuperar da apuração dos arts. 44 dos regulamentos "
            "do IBS e da CBS, inclusive créditos presumidos, não pode ser ressarcido nem usado na apuração "
            "de fatos geradores a partir de março. [Ato 30, art. 7º](" + ATO_30 + ")")
        st.markdown(
            "**01/03 · Cadastro** — A inscrição no CNPJ passa a ser exigida da pessoa física contribuinte "
            "ou responsável tributária abrangida pelo art. 6º. Os demais prazos de obrigações acessórias "
            "foram preservados. O ato se aplica enquanto a decisão judicial produzir efeitos. "
            f"[Ato 30, arts. 5º, 6º e 8º]({ATO_30})")
        st.markdown(
            "**Combustíveis líquidos desde 01/01** — Para os produtos em litros do art. 1º, na incidência "
            "única ou retenção, confira quantidade e base a 20 °C. Multiplique o volume observado pelo "
            "coeficiente de correção (CCV) com ao menos quatro casas e arredonde os litros para três casas. "
            "Se medido em massa, use a massa específica a 20 °C. Nas saídas à temperatura ambiente de "
            "distribuidora ou TRR após incidência única, confira CCV ou fator de correção (FCV) da UF de saída. "
            "No varejo ao consumidor final, quando exigido, vale o FCV da UF do estabelecimento. "
            "Para o IBS, até as alíquotas específicas, a regra trata das quantidades em 2027 e 2028. "
            f"[Ato 31, arts. 1º, 3º, 6º, 7º e 10]({ATO_31})")
        st.markdown(
            "**Split payment** — Primeira etapa prevista para 2027 e 2028, opcional entre empresas. "
            "O cronograma de cobrança de IBS e CBS independe dessa implantação. "
            f"[Comunicado de 30/12]({SPLIT})")
