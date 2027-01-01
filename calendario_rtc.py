"""Calendário editorial de marcos da Reforma Tributária do Consumo."""
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple

import requests
import streamlit as st
from lxml import html

from rtc_validacao import FASES_RTC
from orientacoes_2027 import ATO_30


class Marco(NamedTuple):
    dia: date
    titulo: str
    acao: str
    fonte: str


SVRS = "https://dfe-portal.svrs.rs.gov.br/NFe/Documentos"
LEI = "https://planalto.gov.br/ccivil_03/leis/lcp/lcp214compilado.htm"
EC = "https://planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc132.htm"
SIMPLES = (
    "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/setembro/"
    "simples-nacional-2027-entenda-os-novos-prazos-e-faca-sua-escolha-com-consciencia-e-tranquilidade"
)
COMUNICADO = "https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/comunicado-conjunto-receita-federal-do-brasil-2013-rfb-e-comite-gestor-do-ibs-2013-cgibs/"
ATO_28 = "https://cgibs.gov.br/upload/arquivos/202612/29230731-ato-conjunto-rfb-cgibs-28-29-12-dou.pdf"
MARCOS = (
    Marco(date(2026, 1, 1), "Ano de teste",
          "No regime geral, confira IBS estadual de 0,1% e CBS de 0,9%. "
          "Verifique as condições de dispensa do recolhimento.", LEI),
    Marco(date(2026, 8, 3), "Validações adiadas",
          "A ausência de IBS e CBS não implica rejeição automática geral. "
          "Confira a obrigação de informar os tributos conforme o regime.",
          "https://cgibs.gov.br/receita-federal-e-comite-gestor-do-ibs-esclarecem-adiamento-"
          "das-regras-de-validacao-dos-documentos-fiscais-eletronicos"),
    Marco(FASES_RTC[0], "NF-e e NFC-e · fase 1",
          "Teste o XSD 010i v1.02 em produção. Confira as validações da fase 1.", SVRS),
    Marco(date(2026, 12, 20), "Simples Nacional",
          "Último dia para cancelar o pedido de ingresso em 2027 ou a opção pelo IBS e CBS "
          "regulares do 1º semestre. São dois pedidos distintos.", SIMPLES),
    Marco(date(2027, 1, 1), "Destaque de teste · sem repasse",
          "Regime geral: CBS 10,4% e IBS de 0,05% por esfera. PIS/Cofins e IPI continuam até 28/02. Verifique as exceções do Simples.", COMUNICADO),
    Marco(date(2027, 1, 4), "Tabela cClassTrib 1.80", "Implantação prevista até esta data. Confira a vigência por código.", SVRS),
    Marco(date(2027, 1, 18), "Eventos RTC e emitentes sem IE", "NT 2026.011 e 2026.007. Confira devoluções e importações.", SVRS),
    Marco(date(2027, 1, 25), "Homologação · preço final e IS", "Teste os novos campos das NT 2026.012 e 013.", SVRS),
    Marco(date(2027, 2, 2), "Campos do IS em produção", "A disponibilidade dos campos não antecipa a cobrança.", COMUNICADO),
    Marco(date(2027, 2, 28), "Fim previsto dos testes e prazo de retificação",
          "Último dia da tolerância técnica das taxas de 2026. No Programa de Conformidade, retifique até esta data as inconsistências comunicadas pelo Fisco nos termos do Ato 5/2026. O Ato 28/2026 estende o programa enquanto vigorar a decisão judicial.", ATO_28),
    Marco(date(2027, 3, 1), "Cobrança e cadastro",
          "IBS, CBS e IS. Confira regime, IPI, PIS/Cofins e NB01-30 nos pagamentos antecipados. "
          "CNPJ para pessoa física contribuinte ou responsável abrangida pelo art. 6º do Ato 30.", ATO_30),
    Marco(date(2027, 3, 15), "Preço final e IS", "Conferir consistência dos valores e somatórios.", SVRS),
    Marco(FASES_RTC[1], "NF-e e NFC-e · fase 2",
          "Confira as regras da segunda etapa da NT 2025.002 em produção e repita os testes do emissor.", SVRS),
    Marco(date(2027, 4, 5), "Eventos RTC e valores finais",
          "Confira os novos eventos de pagamento antecipado e estorno da NT 2026.011.", SVRS),
    Marco(FASES_RTC[2], "NF-e e NFC-e · fase 3",
          "Confira o total da nota (vNFTot) e a soma dos valores dos itens (vItem) em produção.", SVRS),
    *(Marco(date(ano, 1, 1), f"ICMS e ISS · {percentual}%",
            f"As alíquotas de ICMS e ISS passam a {percentual}% das previstas na legislação. "
            "Confira também o IBS da operação.", EC)
      for ano, percentual in enumerate((90, 80, 70, 60), 2029)),
    Marco(date(2033, 1, 1), "Extinção de ICMS e ISS",
          "Confira a aplicação integral do IBS e preserve as regras anteriores nas auditorias históricas.", EC),
)


def situacao(dia, hoje):
    dias = (dia - hoje).days
    if dias < 0:
        return "Passado"
    if dias == 0:
        return "Hoje"
    return "Amanhã" if dias == 1 else f"Em {dias} dias"


def selecionar_marcos(hoje, periodo):
    if periodo == "Próximos":
        return [m for m in MARCOS if m.dia >= hoje][:3]
    if periodo == "2029–2033":
        return [m for m in MARCOS if m.dia.year >= 2029]
    return [m for m in MARCOS if str(m.dia.year) == periodo]


def publicacoes_rtc(conteudo):
    pagina = html.fromstring(conteudo)
    notas = set()
    for titulo in pagina.xpath("//h2"):
        nome = " ".join(titulo.text_content().split())
        if not any(t in nome.upper() for t in ("RTC", "2025.002", "IBS", "CBS", "CCLASSTRIB")):
            continue
        datas = titulo.xpath("preceding-sibling::time[1]/@datetime")
        if datas:
            dia = datetime.strptime(datas[0].strip(), "%d/%m/%Y").date()
            notas.add((dia, nome))
    if not notas:
        raise ValueError("Nenhuma nota RTC identificada na página da SVRS.")
    return sorted(notas, reverse=True)


@st.cache_data(ttl=21600, show_spinner=False)
def consultar_publicacoes():
    resposta = requests.get(SVRS, timeout=(3, 8))
    resposta.raise_for_status()
    if not resposta.content.strip():
        raise ValueError("Página da SVRS vazia.")
    return publicacoes_rtc(resposta.content.decode("utf-8-sig"))


@st.fragment
def exibir_calendario():
    hoje = datetime.now(timezone(timedelta(hours=-3))).date()
    titulo, filtro = st.columns([3, 2], vertical_alignment="center")
    titulo.markdown("### Calendário da Reforma Tributária")
    periodo = filtro.segmented_control(
        "Período do calendário", ["Próximos", "2026", "2027", "2029–2033"],
        default="Próximos", label_visibility="collapsed",
    )
    marcos = selecionar_marcos(hoje, periodo or "Próximos")
    if not marcos:
        st.info("Não há novos marcos cadastrados. Consulte os períodos anteriores.")

    cards = []
    for marco in marcos:
        classe = "passado" if marco.dia < hoje else "breve" if (marco.dia - hoje).days <= 7 else ""
        cards.append(f"""
        <article class="{classe}">
          <time datetime="{marco.dia}">{marco.dia:%d/%m/%Y}</time>
          <span>{situacao(marco.dia, hoje)}</span>
          <strong>{marco.titulo}</strong>
          <div>{marco.acao}</div>
          <a href="{marco.fonte}" target="_blank" rel="noopener noreferrer"
             aria-label="Fonte oficial de {marco.titulo}">Fonte oficial ↗</a>
        </article>""")
    st.html("""
    <style>
    .agenda-rtc {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr));
      gap:16px 0;font:inherit;font-size:.87rem;line-height:1.45}
    .agenda-rtc article {position:relative;border-top:2px solid #fca422;padding:13px 14px 10px;
      background:linear-gradient(#f6861710,transparent);box-shadow:0 5px 12px #38200008}
    .agenda-rtc article:before {content:'';position:absolute;top:-7px;left:14px;
      width:12px;height:12px;background:#fca422;border-radius:50%;box-shadow:0 0 0 4px #f68b2222}
    .agenda-rtc time {font-weight:600;font-variant-numeric:tabular-nums}
    .agenda-rtc span {margin-left:8px;font-size:.76rem;border-radius:10px;padding:2px 8px;
      color:#843700;background:#fff0d8;white-space:nowrap}
    .agenda-rtc .passado span {background:#e7edf2;color:#435263}
    .agenda-rtc .breve span {background:#ffe498;color:#643900;font-weight:700}
    .agenda-rtc strong {display:block;font-size:1rem;margin:5px 0 3px}
    .agenda-rtc a {display:inline-block;margin-top:6px;color:inherit;text-underline-offset:3px}
    </style>
    <section class="agenda-rtc" aria-label="Linha do tempo da reforma">
    """ + "".join(cards) + "</section>")
    st.caption(f"Hoje em Brasília · {hoje:%d/%m/%Y}  ·  Revisão de transição em 01/01/2027  ·  Vigências revisadas manualmente")

    if hoje <= date(2026, 12, 14):
        from consulta_2027 import RECEITA
        st.markdown(f"**14/12/2026** · Fim da [consulta pública sobre o IPI]({RECEITA}). "
                    "Consulte os produtos em **CBS e IPI 2027**.")
    with st.expander("Publicações da SVRS · NF-e e NFC-e"):
        if st.toggle("Consultar atualizações ao abrir o calendário", key="consultar_svrs"):
            st.caption("Consulta pública com cache de 6 horas. A data é de publicação. "
                       "As regras e datas de vigência dependem de revisão.")
            try:
                notas = consultar_publicacoes()
            except (requests.RequestException, ValueError) as erro:
                st.warning(f"Calendário local disponível. Falha na consulta da SVRS. {erro}")
            else:
                for dia, nome in notas[:6]:
                    st.text(f"{dia:%d/%m/%Y} · {nome}")
                st.link_button("Abrir documentos oficiais", SVRS)
