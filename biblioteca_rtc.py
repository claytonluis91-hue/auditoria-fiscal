"""Guia de consulta local. As associações são pistas de leitura, não regras de tributação."""
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import quote

import motor
from consulta_2027 import ATO_29

PASTA = Path(__file__).resolve().parent
CAMARA = "https://www2.camara.leg.br/legin/fed/leicom/2025/leicomplementar-214-16-janeiro-2025-796905-normaatualizada-pl.html"
SVRS = "https://dfe-portal.svrs.rs.gov.br/NFe/Documentos"
DATA = "30/12/2026"
SENADO = "https://legis.senado.leg.br/norma/44612226/publicacao/44616287"
# Título, público, período de referência, explicação, exemplo e campos.
FICHAS = {
    "4": ("Operações onerosas", "Comércio e indústria", "Regra geral",
          "Identifique o fornecimento e a contraprestação. Um CFOP isolado não demonstra a natureza do negócio.",
          "Uma venda por R$ 800 e uma remessa para reparo avaliada em R$ 800 exigem análises diferentes.", "natOp, CFOP, cClassTrib"),
    "5": ("Fornecimentos sem cobrança", "Comércio e indústria", "Regra geral",
          "Algumas entregas gratuitas ou abaixo de mercado entram na incidência. Verifique a hipótese, o beneficiário e as exceções.",
          "Na distribuição de 20 cestas, identifique quem as recebeu e as condições da entrega antes de definir o CST.", "CFOP, vProd, CST, cClassTrib"),
    "6": ("Hipóteses de não incidência", "Comércio e indústria", "Regra geral",
          "Compare os fatos com as hipóteses legais de não incidência e documente a operação.",
          "Ao movimentar mercadorias entre duas unidades, confira a titularidade e a documentação de ambas.", "natOp, CFOP, CNPJ, cClassTrib"),
    "7-A": ("Conflito entre tratamentos", "Regime regular", "LC 227/2026",
            "Se mais de um instituto for aplicável, consulte a ordem de prevalência e as ressalvas do artigo.",
            "Se houver duas hipóteses para o mesmo item, confira a ordem antes de aplicar qualquer redução.", "CST, cClassTrib, gRed"),
    "8": ("Exportações", "Exportadores", "Regra geral",
          "Confirme os requisitos da exportação e mantenha as provas correspondentes à modalidade.",
          "Para uma venda ao exterior, confronte a NF-e com a comprovação da exportação.", "CFOP, idDest, cClassTrib"),
    "11": ("Local da operação", "Comércio e serviços", "Regra geral",
           "O local depende do tipo de fornecimento. Verifique a entrega, o destinatário e as situações específicas.",
           "Quando o endereço de entrega diverge do cadastro, confira o município usado no cálculo.", "cMunFGIBS, cMun"),
    "12": ("Base de cálculo", "Comércio e indústria", "Regra geral e transição",
           "Parta do valor da operação. Confira transporte, seguro, descontos e exclusões. O desconto condicionado e o incondicional têm tratamentos distintos.",
           "R$ 10.000 em produtos, mais R$ 500 de transporte por conta do fornecedor cobrado do cliente, menos R$ 300 de desconto incondicional, resultam em R$ 10.200 antes de outros ajustes.", "vProd, vFrete, vSeg, vDesc, vIPI, vBC"),
    "14": ("Alíquotas de referência", "Regime regular", "Conforme vigência",
           "Identifique o ente competente e confira a alíquota publicada e sua vigência antes de simular.",
           "Para uma venda em 2027, confirme a referência daquela data e o tratamento do produto.", "pCBS, pIBSUF, pIBSMun"),
    "31": ("Split payment", "Financeiro", "Implantação por etapas",
           "O recolhimento na liquidação financeira depende da forma de pagamento e da regulamentação aplicável.",
           "Em uma venda parcelada, concilie os pagamentos com o documento. O destaque sozinho não comprova liquidação.", "gPgtoVinc, detPag"),
    "47": ("Créditos de IBS e CBS", "Compras", "Regime regular",
           "Verifique o documento, a destinação e a extinção dos débitos do fornecedor, observadas as exceções legais.",
           "Uma NF-e com R$ 90 de CBS destacada não comprova, por si só, R$ 90 disponíveis para apropriação.", "vIBS, vCBS, cClassTrib"),
    "57": ("Uso e consumo pessoal", "Compras", "Regime regular",
           "Identifique o destinatário efetivo e a finalidade dos bens. Examine as exceções antes de concluir sobre créditos.",
           "Em um lote distribuído a colaboradores, confira a documentação e as condições do benefício.", "xProd, NCM, CFOP"),
    "60": ("Documento fiscal eletrônico", "Emissão", "Conforme operação",
           "A obrigação documental e o início das rejeições técnicas têm calendários próprios. Verifique o modelo e o ambiente.",
           "A autorização de uma nota sem rejeição não confirma o enquadramento do item.", "mod, dhEmi, tpAmb, IBSCBS"),
    "108": ("Bens de capital", "Indústria", "Regime regular",
            "A aquisição de bens de capital segue as condições de crédito dos arts. 47 a 56. Diferencie compra de lançamento contábil do CIAP.",
            "Compare a compra de uma máquina com o lançamento mensal de crédito de ICMS. São fatos distintos.", "CFOP, NCM, vIBS, vCBS"),
    "109": ("Suspensão para bens de capital", "Indústria", "Depende de ato conjunto",
            "Confira o ato conjunto, os bens abrangidos e os requisitos. O cadastro de ativo, sozinho, não comprova a suspensão.",
            "Antes de aplicar suspensão à máquina, confirme o código do bem e a vigência do ato.", "NCM, CST, cClassTrib"),
    "125": ("Cesta básica nacional", "Comércio e indústria", "Anexo I",
            "A redução a zero alcança vendas dos produtos abrangidos. Confira NCM, descrição e destinação.",
            "Na distribuição de cestas, analise cada produto e a natureza da entrega separadamente.", "NCM, xProd, CFOP, cClassTrib"),
    "128": ("Redução de 60%", "Regime regular", "Conforme setor e operação",
            "Consulte a categoria e os requisitos específicos. Reduzir uma alíquota em 60% conserva 40% dela.",
            "Se a taxa nominal for 0,9%, uma redução de 60% resulta em 0,36%, sem outros redutores.", "pRedAliq, pAliqEfet"),
    "343": ("IBS estadual em 2026", "Regime regular", "2026",
            "A referência estadual é 0,1%. Consulte as condições do art. 348 e as regras específicas.",
            "Na base de R$ 1.000, sem ajustes, o IBS estadual calculado é R$ 1.", "pIBSUF, vIBSUF"),
    "344": ("Divisão do IBS", "Regime regular", "2027 e 2028",
            "A referência se divide entre estado e município, com 0,05% para cada parcela.",
            "Sem ajustes, R$ 1.000 de base geram R$ 0,50 para cada componente.", "pIBSUF, pIBSMun, vIBS"),
    "346": ("CBS em 2026", "Regime regular", "2026",
            "A referência da CBS é 0,9%. Confira as exceções e o art. 348 antes de concluir o valor a recolher.",
            "Em R$ 1.000, sem ajustes, o cálculo resulta em R$ 9.", "pCBS, vCBS"),
    "347": ("CBS na transição", "Regime regular", "2027 e 2028",
            "Confira a alíquota fixada conforme o art. 14 e a redução de 0,1 ponto percentual. Há exceção para combustíveis do regime específico.",
            "Em 2027, 10,5% de referência menos 0,1 ponto percentual resultam em 10,4% no cenário padrão. Em R$ 1.000, são R$ 104 de CBS antes de outros ajustes.", "pCBS, vCBS"),
    "348": ("Recolhimento no ano de teste", "Regime regular", "2026",
            "Confira as condições de dispensa, compensação e as obrigações acessórias do período.",
            "Separe o valor destacado na NF-e do valor efetivamente devido na apuração.", "dhEmi, CRT, vIBS, vCBS"),
    "472": ("Compras governamentais", "Setor público", "2027",
            "Confira o adquirente e as exceções do parágrafo único. Em 2027, o redutor de 39,7% alcança CBS, IBS estadual e municipal nos contratos abrangidos, inclusive importações. Confira também o art. 442, § 1º, dos regulamentos.",
            "Se o contrato estiver abrangido, confira o redutor indicado no grupo de compra governamental. Não aplique o percentual a toda venda para o setor público.", "gCompraGov, pRedutor, pAliqEfet"),
    "544": ("Produção de efeitos", "Todos os perfis", "2025 a 2033",
            "As datas variam entre dispositivos. Consulte os incisos e as alterações posteriores para a data do fato.",
            "Antes de revisar uma nota de 2026, identifique quais regras já produziam efeitos na emissão.", "dhEmi"),
}
CFOPS = {"1604": ("47", "108"), "5949": ("4","5","6","57","125"), "6949": ("4","5","6"),
         **dict.fromkeys(("5915","5916","6915","6916","5910","6910"), ("4","5","6")),
         **dict.fromkeys(("5101","5102","6101","6102"), ("4","11","12")),
         **dict.fromkeys(("1101","2101","1102","2102"), ("47","57"))}

def normalizar(txt):
    return unicodedata.normalize("NFKD", str(txt)).encode("ascii","ignore").decode().lower().strip()

@lru_cache(maxsize=1)
def indice():
    return json.loads((PASTA / "indice_lc214.json").read_text("utf8"))

@lru_cache(maxsize=1)
def vinculos():
    mapa = {}
    for row in json.loads((PASTA / "classificacao_tributaria.json").read_text("utf-8-sig")):
        url = str(row.get("Url da Legislação"))
        m = re.search(r"lcp214(?:compilado)?\.htm#art(\d+(?:-[a-z])?)", url, re.I)
        if m:
            mapa[row["Código da Classificação Tributária"]] = m[1].upper()
    return mapa

def buscar(consulta="", tipo="Texto ou artigo", perfil="Todos", fichas=False):
    q = normalizar(consulta)
    chave = re.sub(r"\D", "", q)
    alvo = None
    if q and tipo == "CFOP":
        alvo = CFOPS.get(chave, ())
    elif q and tipo in ("CST", "cClassTrib"):
        tamanho = 3 if tipo == "CST" else 6
        alvo = {v for k,v in vinculos().items() if len(chave)==tamanho and k.startswith(chave)}
    elif q and tipo == "NCM":
        alvo = set()
        if len(chave)==8 and chave not in motor.EXCECOES_LC214:
            for nome, lista in motor.NCM_ANEXOS.items():
                if chave.startswith(tuple(lista.split())) and not chave.startswith(motor.EXCLUSOES_ANEXOS.get(nome, ())):
                    alvo.add(vinculos().get(motor.CONFIG_ANEXOS.get(nome, {}).get("cClassTrib")))
    elif q:
        art = re.fullmatch(r"(?:art(?:igo)?\.?\s*)?(\d+)(?:o)?(?:[ -]?([a-z]))?\.?", q)
        if art:
            alvo = [art[1] + ("-"+art[2].upper() if art[2] else "")]
    achados = []
    for k, dados in indice().items():
        ficha = FICHAS.get(k)
        if fichas and not ficha or perfil != "Todos" and (not ficha or ficha[1] != perfil):
            continue
        if alvo is not None:
            if k not in alvo:
                continue
        elif q and not all(t in normalizar(" ".join([*dados.values(), *(ficha or ())])) for t in q.split()):
            continue
        achados.append(k)
    return sorted(achados, key=lambda a: a not in FICHAS) if q else achados

def relacionar(campo, cfop, codigo, ano, origem=""):
    """Referências de leitura separadas dos códigos sugeridos e das decisões do motor."""
    refs = []
    if "vBC" in campo or "vRedBC" in campo:
        refs.append("12")
    if "IBSCBS/gIBSCBS/" in campo:
        refs.append("12")
        if "IBS" in campo.split("/")[-1] or "gIBS" in campo:
            refs.extend({"2026":["343"],"2027":["344"],"2028":["344"]}.get(ano, []))
        if "gCBS/" in campo:
            refs.extend({"2026":["346"],"2027":["347"],"2028":["347"]}.get(ano, []))
    if "CFOP" in campo or "cClassTrib" in campo or "CST" in campo:
        refs.extend(CFOPS.get(str(cfop), ("4","5","6")))
    if str(codigo) in vinculos() and origem not in ("Documento", "XSD", "Avisos"):
        refs.append(vinculos()[str(codigo)])
    return list(dict.fromkeys(k for k in (refs or ["60"]) if k in indice())) or ["60"]


def fonte(art):
    inicio = indice()[art]["inicio"]
    return CAMARA + "#:~:text=" + quote(" ".join(inicio.split()[:7]), safe="")


def tecnica(campo, detalhe=""):
    if "Final" in campo or detalhe.startswith(("Preço final","I11f","W01b","W01c","W01d","W01e","W01f","W01g","W01h","W01i","W01j")):
        return "NT 2026.012 v1.00"
    if detalhe.startswith(("IS:", "Conferência informativa do IS")):
        return "NT 2026.013 v1.00"
    if detalhe.startswith(("UB122-","B25-")):
        return "NT 2025.002 v1.62"
    if "ProdLiq" in campo or "ICMSPrevisto" in campo or detalhe.startswith(("I11c-", "NB01-", "W01a-")):
        return "NT 2026.008 v1.02"
    if "tpRegimeIBSCBS" in campo:
        return "NT 2026.005 v1.01"
    if "gPgtoVinc" in campo:
        return "NT 2026.006 v1.02"
    if "cClassTrib" in campo or "CST" in campo:
        return "IT 2025.002 v1.80"
    if "IBSCBS" in campo or detalhe.startswith(("UB","VB","W60","W34","W41","W46","W47","W56")):
        return "NT 2025.002 v1.62"
    return ""


def exibir_artigo(st, k):
    ref = indice()[k]
    st.caption(ref["tema"])
    if k in FICHAS:
        titulo, perfil, periodo, resumo, exemplo, tags = FICHAS[k]
        st.subheader(f"Art. {k} · {titulo}")
        st.caption(f"{perfil} · {periodo}")
        st.write(resumo)
        st.info(exemplo)
        st.caption("Campos para conferir no XML")
        st.code(tags, language=None)
    else:
        st.subheader(f"Art. {k} · índice legal")
    st.markdown("**Trecho inicial da publicação da Câmara**")
    st.text(ref["inicio"])
    st.caption("Confira a redação completa, os parágrafos, a produção de efeitos e os anexos para a data da operação.")
    st.markdown(f"[Consultar na Câmara]({fonte(k)}) · [Lei consolidada no Planalto](https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214compilado.htm)")
    if k == "472":
        st.markdown(f"[Ato Conjunto RFB/CGIBS 29/2026, arts. 6º a 8º]({ATO_29})")
    if k in ("347","472"):
        st.markdown(f"[Resolução do Senado nº 61/2026]({SENADO})")


def exibir_biblioteca(st):
    st.header("Reforma Tributária Explicada")
    st.caption(f"LC 214/2025 com alterações da LC 227/2026 · {len(indice())} referências, incluindo vetos e revogações. "
               f"{len(FICHAS)} fichas explicativas. Base local consultada em {DATA}.")
    guia, notas = st.tabs(["Artigos e exemplos", "Notas técnicas e arquivos"])
    with guia:
        a,b = st.columns([1,2])
        tipo = a.selectbox("Pesquisar por", ["Texto ou artigo","CFOP","NCM","CST","cClassTrib"])
        termo = b.text_input("Busca", placeholder="Ex. 12, 7º-A, base de cálculo ou crédito")
        with st.expander("Filtrar fichas por perfil e período"):
            periodo = st.selectbox("Período indicado na ficha", ["Todos", "2026", "2027", "2028", "2029", "2033"])
            perfil = st.selectbox("Perfil", ["Todos", *sorted({v[1] for v in FICHAS.values()})])
            fichas = st.checkbox("Somente artigos com explicação")
        if tipo != "Texto ou artigo":
            st.caption("Vínculos indicativos das bases locais e dos temas prioritários. Um código não determina sozinho o tratamento fiscal.")
        lista = buscar(termo, tipo, perfil, fichas)
        if periodo != "Todos":
            lista = [n for n in lista if n in FICHAS and (periodo in FICHAS[n][2] or n == "544")]
            st.caption("O filtro considera períodos destacados nas fichas. Consulte o art. 544 para a produção de efeitos.")
        if lista:
            k = st.selectbox(f"Artigos encontrados ({len(lista)})", lista,
                             index=lista.index("12") if not termo and "12" in lista else 0,
                             format_func=lambda n: f"Art. {n} · " + (FICHAS[n][0] if n in FICHAS else indice()[n]["inicio"][:80]))
            exibir_artigo(st,k)
        else:
            st.info("Sem vínculo local para esse filtro. Tente buscar pelo tema ou número do artigo.")
    with notas:
        st.caption("Datas de produção para NF-e e NFC-e. A publicação do schema não ativa todas as rejeições.")
        for versao, texto in [
            ("Transição de 2027", "Até 28/02, destaque de teste sem repasse. Desde janeiro, destaque orientado de 10,4% de CBS e 0,1% de IBS no regime geral. A NF-e aceita também as taxas de 2026 no período. Confira o Simples e regimes específicos."),
            ("NT 2026.007 v1.12", "18/01. Conferir emitentes sem IE em importações e devoluções."),
            ("NT 2026.012 v1.00", "15/03. Consistência do preço final. Em 05/04, obrigatoriedade dos valores finais nas hipóteses previstas."),
            ("NT 2026.013 e IT 2026.004", "IS por produto e EX TIPI. Confira a operação antes de concluir a incidência."),
            ("NT 2025.002 v1.62", "Ajustes imediatos, inclusive UB122-12 sobre crédito presumido. O pacote 010i v1.02 entra em produção em 14/12/2026. A rejeição geral UB12-10 segue sem data em produção."),
            ("NT 2026.005 v1.01", "14/12/2026. Confira tpRegimeIBSCBS com o CRT e a opção do emitente. Não presuma crédito pelo destaque."),
            ("NT 2026.006 v1.02", "14/12/2026. gPgtoVinc identifica vínculos de pagamento. A informação não comprova a liquidação."),
            ("NT 2026.008 v1.02", "14/12/2026. Confira vUnComLiq, vProdLiq e vProdLiqTot quando informados. NB01-30 em 01/03/2027. O valor líquido não substitui a base de IBS/CBS."),
            ("NT 2026.011 v1.01", "18/01 e 05/04/2027. Novos eventos em etapas. O auditor não transmite eventos e trata cancelamentos separadamente."),
            ("NT 2025.002 · fases de 2027", "22/03. Confira reduções de base por tributo. 26/04. Confira vItem quando houver gIBSCBS e vNFTot quando houver IBSCBSTot. Não antecipe essas exigências."),
            ("IT 2025.002 v1.80", "A tabela de classificação relaciona CST e cClassTrib. Confira a vigência e os indicadores antes de concluir a análise."),
        ]:
            st.markdown(f"**{versao}**")
            st.write(texto)
        st.link_button("Consultar documentos oficiais da SVRS", SVRS)
