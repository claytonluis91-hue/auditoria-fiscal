"""Conferências da transição. Os destaques não provam pagamento ou imposto devido."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path
import json
import pandas as pd

COBRANCA = date(2027, 3, 1)
TABELA = date(2027, 1, 4)
CENT = Decimal("0.01")
ACESSORIOS = ("vDesc", "vFrete", "vSeg", "vOutro")
FINAIS = ("vProdFinal",) + tuple(t+s for t in ACESSORIOS for s in ("Liq", "Final"))
TAGS = ("vProd", "vUnComFinal", *ACESSORIOS, *FINAIS)
NS = "{http://www.portalfiscal.inf.br/nfe}"


def valor(v):
    try:
        n = Decimal(str(v))
    except InvalidOperation:
        return None
    return n if n.is_finite() else None


def ativo(dia, amb, prod, hom):
    return amb in ("1","2") and dia >= date(2027, *(prod if amb == "1" else hom))


def finais_item(c, dia, amb):
    erros = []
    if not ativo(dia, amb, (3,15), (1,25)):
        return erros
    exigir = ativo(dia, amb, (4,5), (3,15))
    def get(tag):
        return valor(c.get("XML_"+tag))
    final, unit, qtd, bruto = map(get, ("vProdFinal","vUnComFinal","qCom","vProd"))
    if (exigir or final is not None or unit is not None) and None in (final,unit):
        erros.append("Preço final: confira vUnComFinal e vProdFinal")
    if None not in (qtd,unit,final) and c.get("XML_finNFe") == "1":
        esperado = (qtd*unit).quantize(CENT, rounding=ROUND_HALF_UP)
        if abs(final-esperado) > CENT:
            erros.append(f"I11f-10: vProdFinal difere de qCom × vUnComFinal ({esperado})")
    if None not in (final,bruto) and final < bruto:
        erros.append("I11f-20: vProdFinal menor que vProd")
    for t in ACESSORIOS:
        bruto, liq, fim = get(t),get(t+"Liq"),get(t+"Final")
        if bruto is None:
            if liq is not None or fim is not None:
                erros.append(f"Preço final: {t} ausente")
            continue
        if liq is not None and liq > bruto:
            erros.append(f"Preço final: {t}Liq maior que {t}")
        if fim is not None and fim < bruto:
            erros.append(f"Preço final: {t}Final menor que {t}")
        if exigir and bruto > 0 and fim is None:
            erros.append(f"Preço final: {t}Final ausente")
    return erros


def documento(inf, itens, dia, amb, dados):
    erros = []
    total = inf.find(NS+"total")
    if total is None:
        return erros
    if ativo(dia,amb,(3,15),(1,25)):
        for tag, letra in zip(FINAIS,"bcdefghij",strict=True):
            vals = [valor(i.get("XML_"+tag)) for i in itens]
            soma = sum(v for v in vals if v is not None)
            bruto = total.findtext(NS+tag+"Tot")
            if bruto is None and all(v is None for v in vals):
                continue
            dados["XML_"+tag+"Tot"] = valor(bruto)
            dados["Conferência_"+tag+"Tot"] = soma
            if bruto is None:
                erros.append(f"W01{letra}-10: {tag}Tot ausente")
            elif valor(bruto) != soma:
                erros.append(f"W01{letra}-20: {tag}Tot difere da soma dos itens")
    def ler(path):
        return valor(inf.findtext("/".join(NS+x for x in path.split("/"))))
    def somar(path, tag):
        grupo = inf.findall("/".join(NS+x for x in path.split("/")))
        vals = [valor(g.findtext(NS+tag)) for g in grupo]
        return sum(vals) if vals and None not in vals else None
    nf = ler("total/ICMSTot/vNF")
    pago = somar("pag/detPag","vPag")
    troco = valor(inf.findtext(NS+"pag/"+NS+"vTroco","0"))
    if pago is not None:
        pago = pago-troco if troco is not None else None
    dup = somar("cobr/dup","vDup")
    ibs,cbs = ler("total/IBSCBSTot/gIBS/vIBS"),ler("total/IBSCBSTot/gCBS/vCBS")
    destaque = ibs+cbs if None not in (ibs,cbs) else None
    teste = date(2026,1,1) <= dia < COBRANCA
    risco, status = None, "Sem comparação"
    normal = inf.findtext(NS+"ide/"+NS+"finNFe") == "1"
    referencias = [v for v in (pago,dup) if v is not None and v > 0]
    if amb == "2":
        status = "Homologação"
    elif not teste:
        status = "Fora do período de teste"
    elif normal and nf is not None and destaque is not None and destaque > 0 and referencias:
        if any(v - nf == destaque for v in referencias):
            risco,status = destaque,"Possível repasse · revisar pagamento e duplicatas"
        elif all(v == nf for v in referencias):
            risco,status = Decimal(0),"Sem acréscimo identificado"
        else:
            status = "Diferença a conciliar"
    dados.update(XML_vNF=nf,XML_pagoLiquido=pago,XML_duplicatas=dup,XML_destaque=destaque,
                 XML_possivelRepasse=risco, XML_conciliacao=status,
                 XML_periodo="Teste" if teste else "Incidência · verificar regime")
    return erros


def financeiro(df):
    campos = {"XML_vNF":"vNF", "XML_pagoLiquido":"Pagamentos menos troco", "XML_duplicatas":"Duplicatas",
              "XML_destaque":"IBS + CBS destacados", "XML_possivelRepasse":"Possível repasse",
              "XML_conciliacao":"Conciliação", "XML_periodo":"Período"}
    if df.empty or not set(campos).issubset(df):
        return pd.DataFrame(),pd.DataFrame()
    cols = ["Chave NF-e","Ambiente","Número NF-e","Emissão","Fluxo","CNPJ/CPF emitente","Emitente"]
    if not set(cols).issubset(df):
        return pd.DataFrame(),pd.DataFrame()
    if "Direção emitente" in df:
        cols.append("Direção emitente")
    notas = df.loc[df["Chave NF-e"].astype(str).str.fullmatch("[A-Z0-9]{44}"),cols+list(campos)].drop_duplicates(
        ["Chave NF-e","Ambiente"]).rename(columns=campos)
    valores = list(campos.values())[:5]
    for coluna in valores:
        notas[coluna] = pd.to_numeric(notas[coluna],errors="coerce")
    entradas = notas.loc[notas["Fluxo"].eq("ENTRADA") & notas["Ambiente"].eq("1")]
    if "Direção emitente" in entradas:
        entradas = entradas.loc[entradas["Direção emitente"].eq("1")]
    if entradas.empty:
        return notas,pd.DataFrame()
    grupo = entradas.groupby(["CNPJ/CPF emitente","Emitente","Período"],dropna=False)
    resumo = grupo[valores].sum(min_count=1).round(2)
    resumo["Notas"] = grupo.size()
    resumo["Comparáveis"] = grupo["Possível repasse"].count()
    return notas,resumo.reset_index().sort_values("Possível repasse",ascending=False)


@lru_cache(maxsize=1)
def tabelas():
    return json.loads(Path(__file__).with_name("seletivo_20261218.json").read_text(encoding="utf8"))


def produto_is(ncm, ex="", dia=None):
    ex = "" if pd.isna(ex) else str(ex).lstrip("0")
    return next((r for r in tabelas()["produtos"] if r["NCM"]==ncm and
                 str(r["EXTIPI"] or "").lstrip("0")==ex and (not dia or vigente(r,dia))),None)


def vigente(r,dia):
    return r["dIniVig"] <= dia.isoformat() and (not r["dFimVig"] or r["dFimVig"]>=dia.isoformat())


def seletivo(c,dia):
    if not dia or not ativo(dia,c.get("Ambiente DF-e"),(3,15),(1,25)) or not c.get("XML_grupo_IS"):
        return []
    # Homologação anterior à data inicial das tabelas.
    dia = max(dia,date(2027,2,2))
    ncm = str(c.get("NCM"))
    prod = produto_is(ncm,c.get("XML_EXTIPI"),dia)
    classe = next((r for r in tabelas()["classes"] if r["cClassTribIS"]==c.get("XML_cClassTribIS") and vigente(r,dia)),None)
    if not classe:
        return ["IS: cClassTribIS ausente ou fora da tabela vigente"]
    erros = []
    if classe["CST-IS"] != c.get("XML_CSTIS"):
        erros.append("IS: CSTIS incompatível com cClassTribIS")
    if not classe["indNFe" if c.get("Modelo DF-e")=="55" else "indNFCe"]:
        erros.append("IS: cClassTribIS incompatível com o modelo")
    regra = next(r for r in tabelas()["cst"] if r["CST-IS"]==classe["CST-IS"])
    if bool(regra["ind_gIS"]) != bool(c.get("XML_gIS")):
        erros.append("IS: grupo gIS incompatível com CSTIS")
    if bool(regra["ind_gRed"]) != bool(c.get("XML_gRedIS")):
        erros.append("IS: redução incompatível com CSTIS")
    ncms = classe["NCM Aplicável"]
    if ncms!="não se aplica" and (not prod or (ncms!="todos" and not ncm.startswith(tuple(ncms.split("; "))))):
        erros.append("IS: conferir NCM e EX TIPI para cClassTribIS")
    if prod and c.get("XML_gIS") and ncms!="não se aplica":
        for ind,campo in (("ind_adRemIS","adRemIS"),("ind_qTrib","qTribIS")):
            if bool(prod[ind]) != (valor(c.get("XML_"+campo)) is not None):
                erros.append("IS: conferir "+campo+" conforme NCMIS")
        if prod["uTrib"] and prod["uTrib"]!=c.get("XML_uTribIS"):
            erros.append("IS: unidade divergente da NCMIS")
        if classe["Tipo de Alíquota"]=="Do produto" and prod["pIS"] is not None and not prod["Regra da Alíquota"] and not prod["ind_gInfAlcool"]:
            if valor(c.get("XML_pIS"))!=valor(prod["pIS"]):
                erros.append("IS: pIS difere da tabela NCMIS")
    return erros

def referencias(c, origem):
    return [s for s in str(c.get("XML_refs_"+origem,"")).split(",") if len(s)==4 and s.isdigit()]


def monofasia(c,regra):
    fin, cred, deb = (c.get("XML_"+k) for k in ("finNFe","tpNFCredito","tpNFDebito"))
    if (fin in ("2","4") or cred=="03") and any(m<"2701" for m in referencias(c,"cab")):
        return []
    if (fin=="4" or cred=="06" or deb=="09") and any(m<"2701" for m in referencias(c,"item")):
        return []
    erros = []
    if c.get("XML_CBSAdValorem"):
        erros.append("UB100-10: gCBSMonoAdValorem indevido")
    if regra and not c.get("XML_CBSAdRem") and any(
            v=="Sim" for k,v in regra.items() if k.startswith("Tributação Monofásica")):
        erros.append("UB95a-20: gCBSMonoAdRem ausente")
    return erros


def validar_eventos(eventos,*lotes):
    indice = {}
    for lote in lotes:
        if lote is None or lote.empty:
            continue
        for linha in lote.to_dict("records"):
            indice.setdefault((linha["Chave NFe"],linha["Ambiente DF-e"]),[]).append(linha)
    saida = []
    for evento in eventos:
        notas = indice.get((evento["chave"],evento["ambiente"]),[])
        tipo = evento["tipo"]
        avisos = [] if notas else ["Documento correspondente ausente no lote"]
        if notas and tipo=="211122":
            c = notas[0]
            fin = c.get("XML_finNFe")
            if not (fin=="4" or (fin=="5" and c.get("XML_tpNFCredito") in ("03","06")) or
                    (fin=="6" and c.get("XML_tpNFDebito")=="09")):
                avisos.append("2P21-50 · conferir finalidade da devolução ou recusa")
            refs = referencias(c,"cab")+[m for n in notas for m in referencias(n,"item")]
            if not refs:
                avisos.append("2P21-70 · sem referência comparável")
            elif any(m >= "2703" for m in refs):
                avisos.append("2P21-70 · venda referenciada desde março de 2027")
        saida.append({**evento,"Conferência local":" | ".join(avisos) or "Chave e ambiente vinculados"})
    return saida
