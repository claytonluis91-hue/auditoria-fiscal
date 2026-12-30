"""Consulta indicativa da transição de 2027. Base de 30/12/2026."""
import csv
import io
import re
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st

SENADO = "https://www12.senado.leg.br/noticias/materias/2026/12/09/senado-fixa-em-10-5-a-aliquota-de-referencia-da-cbs-novo-tributo-para-2027"
LEI = "https://planalto.gov.br/ccivil_03/leis/lcp/lcp214compilado.htm"
RECEITA = "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/receita-federal-prorroga-consulta-publica-sobre-produtos-da-zona-franca-de-manaus-para-definicao-das-aliquotas-do-ipi-a-partir-de-2027/"
TIPI = "https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/legislacao/tipi-tabela-de-incidencia-do-imposto-sobre-produtos-industrializados"
MANTIDOS = "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/arquivos-provisorios/1-produtos-com-aliquota-positiva-mantida.pdf"
NOVOS = "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/arquivos-provisorios/2-produtos-e-aliquotas-constantes-de-novos-ex.pdf"
ATO_29 = "https://www.in.gov.br/web/dou/-/ato-conjunto-rfb/cgibs-n-29-de-29-de-dezembro-de-2026-753086818"
CBS_REFERENCIA = Decimal("10.5")
CBS_PADRAO = CBS_REFERENCIA - Decimal("0.1")
ZERO = "Possível redução a zero"
CONFERIR = "Conferir Ex e descrição"
MANTIDA = "Manutenção proposta"
NOVO = "Novo Ex proposto"
JA_ZERO = "Já zerado"
NT = "Não tributado"
PASTA = Path(__file__).resolve().parent


def padrao_2027(municipio):
    return dict(municipio=municipio, inicio=date(2027, 1, 1), fim=date(2027, 12, 31),
                cbs=CBS_PADRAO, ibs_estadual="0.05", ibs_municipal="0.05",
                referencia="Resolução do Senado 61/2026 e LC 214, arts. 344 e 347 · regime geral")


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold())
                   if not unicodedata.combining(c))


def montar_indice():
    with (PASTA / "tipi.csv").open(encoding="utf-8-sig", newline="") as arquivo:
        atuais = {(r["NCM"], ""): (r["Descrição"], r["Alíquota (%)"])
                  for r in csv.DictReader(arquivo)
                  if re.fullmatch(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}", r["NCM"]) and r["Alíquota (%)"]}
    mantidos, novos = {}, {}
    fontes = {"TIPI": atuais, "Mantida": mantidos, "Novos Ex": novos}
    with (PASTA / "ipi_2027.csv").open(encoding="utf-8-sig", newline="") as arquivo:
        for r in csv.DictReader(arquivo):
            tabela = fontes[r["Fonte"]]
            chave = (r["NCM"], r["Ex"])
            if chave in tabela:
                raise ValueError(f"Registro duplicado na base de IPI {chave}")
            tabela[chave] = (r["Descrição"], r["Alíquota"])
    if (len(atuais), len(mantidos), len(novos)) != (11103, 64, 224) or not mantidos.keys() <= atuais.keys():
        raise ValueError("Base de dezembro de 2026 incompleta ou alterada. Confira a TIPI e os anexos.")
    com_ex = {n for n, ex in atuais.keys() | novos.keys() if ex}
    registros = []
    for (ncm, ex), (descricao, taxa) in sorted((atuais | novos).items()):
        chave = ncm, ex
        prevista = "A conferir"
        if chave in novos:
            situacao, prevista, taxa = NOVO, taxa + "%", "—"
        elif chave in mantidos:
            situacao, prevista = MANTIDA, mantidos[chave][1] + "%"
            descricao = mantidos[chave][0]
        elif taxa == "NT":
            situacao, prevista = NT, "—"
        elif Decimal(taxa.replace(",", ".")) == 0:
            situacao, prevista = JA_ZERO, "—"
        elif ncm in com_ex:
            situacao = CONFERIR
        else:
            situacao, prevista = ZERO, "0%"
        descricao = " ".join(descricao.split())
        registros.append((ncm, "Ex " + ex if ex else "Geral", descricao,
                          taxa if taxa in ("NT", "—") else taxa + "%", prevista, situacao,
                          normalizar(descricao)))
    return pd.DataFrame(registros, columns=["NCM", "Ex", "Descrição", "IPI na TIPI",
                                           "IPI 2027 (preliminar)", "Situação", "_busca"])


@st.cache_data
def indice():
    return montar_indice()


def filtrar(dados, busca, situacao="Todas"):
    termo = normalizar(busca.strip())
    if termo:
        if re.fullmatch(r"[0-9. ]+", termo):
            prefixo = re.sub(r"\D", "", termo)
            if not prefixo:
                return dados.iloc[:0].drop(columns="_busca")
            dados = dados[dados["NCM"].str.replace(".", "", regex=False).str.startswith(prefixo)]
        else:
            dados = dados[dados["_busca"].str.contains(termo, regex=False)]
    if situacao != "Todas":
        dados = dados[dados["Situação"] == situacao]
    return dados.drop(columns="_busca")


def resumo_lote(dados):
    resumo = {}
    for ncm, estado in zip(dados["NCM"], dados["Situação"], strict=True):
        codigo = ncm.replace(".", "")
        resumo[codigo] = CONFERIR if codigo in resumo else estado
    return resumo


def exportar(dados):
    arquivo = io.BytesIO()
    with pd.ExcelWriter(arquivo, engine="xlsxwriter", engine_kwargs={"options": {"strings_to_formulas": False}}) as writer:
        dados.to_excel(writer, index=False, sheet_name="Prévia IPI 2027")
        aba = writer.sheets["Prévia IPI 2027"]
        aba.freeze_panes(1, 2)
        aba.autofilter(0, 0, len(dados), len(dados.columns)-1)
        for i, largura in enumerate((16, 12, 80, 16, 24, 32)):
            aba.set_column(i, i, largura)
        pd.DataFrame([
            ("Revisão", "30/12/2026 · Consulta pública, sujeita a alterações"),
            ("Possível redução", "Triagem por exclusão, não autoriza alterar cadastros fiscais."),
            ("TIPI", TIPI), ("Manutenção proposta", MANTIDOS), ("Novos Ex", NOVOS),
            ("Consulta pública", RECEITA),
        ], columns=["Origem", "Referência"]).to_excel(writer, index=False, sheet_name="Fontes")
        writer.sheets["Fontes"].set_column(0, 0, 26)
        writer.sheets["Fontes"].set_column(1, 1, 100)
    return arquivo.getvalue()


def consultar_item(ncm):
    st.markdown("#### CBS e IPI · 2027")
    st.caption("Até 28/02/2027, CBS de teste sem cobrança e IPI mantido.")
    st.caption("CBS padrão de 10,4% antes de benefícios e regimes específicos. "
               "O IPI abaixo é preliminar. Confira a descrição de cada Ex.")
    if not re.fullmatch("[0-9]{8}", ncm):
        st.info("Informe os oito dígitos da NCM para consultar o IPI.")
        return
    resultado = filtrar(indice(), ncm)
    if resultado.empty:
        st.info("NCM ausente da base. Não é possível concluir a alíquota de IPI.")
    else:
        st.dataframe(resultado, hide_index=True, width="stretch")


def exibir():
    st.markdown("""<div class="header-container"><div class="main-header">CBS e IPI em 2027</div>
    <div class="sub-header">Regime geral · Consulta por produto · Revisão de 30/12/2026</div></div>""",
                unsafe_allow_html=True)
    a, b, c = st.columns(3)
    a.metric("CBS de referência", f"{CBS_REFERENCIA}%".replace(".", ","))
    b.metric("Redução de transição", "0,1 p.p.")
    st.info("Janeiro e fevereiro de 2027 · destaque sem repasse ao adquirente. Confira o regime aplicável.")
    c.metric("CBS padrão em 2027", f"{CBS_PADRAO}%".replace(".", ","))
    st.markdown(f"[Senado · Resolução 61/2026]({SENADO}) · [LC 214, art. 347]({LEI}). "
                "Confira benefícios e regimes específicos. A redução de transição não se aplica "
                "aos combustíveis do regime dos arts. 172 a 180.")
    with st.expander("Compras governamentais em 2027 · redutor de 39,7%"):
        st.write("Para contratos abrangidos da administração direta, autarquias e fundações públicas, "
                 "inclusive importações, confira as exceções do art. 442, § 1º, dos regulamentos da CBS e do IBS. "
                 "O redutor se acumula com as reduções dos regimes diferenciados e específicos.")
        st.write("Exemplo sem outras reduções · CBS de 10,4% para 6,271% e IBS de 0,05% para 0,030% "
                 "por esfera. No Distrito Federal, some as duas parcelas reduzidas. "
                 "Arredonde cada etapa ao milésimo de ponto percentual mais próximo, para cima em caso de empate.")
        st.markdown(f"[Ato Conjunto RFB/CGIBS 29/2026, arts. 6º a 8º]({ATO_29})")
    st.subheader("IPI por produto")
    st.warning("Consulta pública encerrada em 14/12/2026. Até 28/02/2027 permanece o IPI anterior. A redução a zero é uma estimativa "
               "por exclusão. Aguarde a tabela definitiva antes de alterar o cadastro fiscal.")
    dados = indice()
    busca, filtro = st.columns([3, 2])
    termo = busca.text_input("NCM ou descrição", placeholder="Ex. 3304.99.90, 3304 ou bronzeadores")
    escolha = filtro.selectbox("Situação do IPI", ["Todas", ZERO, CONFERIR, MANTIDA, NOVO, JA_ZERO, NT])
    itens = filtrar(dados, termo, escolha)
    st.caption("A base fixa cruza a TIPI com as duas listas da Receita. Se houver Ex, confira a descrição "
               "e consulte a NCM completa. A linha geral pode ter tratamento diferente do Ex.")
    if itens.empty:
        st.info("Nenhum registro para esses filtros. A ausência de resultado não indica alíquota zero.")
    else:
        st.markdown(f"**{len(itens):,} registros** · {itens['NCM'].nunique():,} NCM distintas".replace(",", "."))
        st.dataframe(itens, hide_index=True, width="stretch", height=min(425, 40 + len(itens)*36),
                     column_config={"Descrição": st.column_config.TextColumn(width="large")})
        if 0 < len(itens) <= 15:
            for _, linha in itens.iterrows():
                st.text(f"{linha['NCM']} · {linha['Ex']} · {linha['Descrição']}")
        st.download_button("Baixar consulta em Excel", exportar(itens), "IPI_2027_preliminar.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.markdown(f"[TIPI]({TIPI}) · [Consulta pública]({RECEITA}) · [Alíquotas mantidas]({MANTIDOS}) · "
                f"[Novos Ex]({NOVOS})")
