"""Relatório de correções a partir dos controles já executados na auditoria."""
from decimal import Decimal

import pandas as pd
import biblioteca_rtc
from rtc_validacao import numero

COLUNAS = ["Número NF-e", "Item", "Campo XML", "Encontrado", "Esperado", "Unidade",
           "Ação recomendada", "Origem", "Detalhe", "CFOP", "NCM", "Produto", "Fluxo",
           "Emissão", "Chave NF-e", "Ambiente", "Arquivo", "LC 214/2025", "Referência técnica", "Texto oficial"]
GRUPO = "IBSCBS/gIBSCBS/"
RAMOS = {"IBSUF": "gIBSUF/", "IBSMun": "gIBSMun/", "CBS": "gCBS/", "IBS": ""}


TOTAIS = {
    "W01a-10": ("total/vProdLiqTot", "XML_vProdLiqTot", "Conferência_vProdLiqTot"),
    "W01a-20": ("total/vProdLiqTot", "XML_vProdLiqTot", "Conferência_vProdLiqTot"),
    "W34-20": ("total/IBSCBSTot", "XML_grupoTotalRTC", None),
    "W34-10": ("total/IBSCBSTot", "XML_grupoTotalRTC", None),
    "W31-10": ("total/ISTot", "XML_grupoTotalIS", None),
    "W31-20": ("total/ISTot", "XML_grupoTotalIS", None),
    "W60-05": ("total/vNFTot", "XML_totalNFTot", None),
    "W60-10": ("total/vNFTot", "XML_totalNFTot", "Conferência_totalNFTot"),
    "B09": ("ide/dhEmi", "Emissão", None),
    "Conferência informativa": ("total/ISTot/vIS", "XML_totalIS", "Conferência_totalIS"),
    **{regra: ("total/IBSCBSTot/" + caminho + "/v" + t, "XML_total" + t, "Conferência_total" + t)
       for t, regra, caminho in (("IBSUF", "W41-10", "gIBS/gIBSUF"), ("IBSMun", "W46-10", "gIBS/gIBSMun"),
                                  ("IBS", "W47-10", "gIBS"), ("CBS", "W56-10", "gCBS"),
                                  ("IBSMono", "W58-10", "gMono"), ("CBSMono", "W59-10", "gMono"))},
}


def _valor(valor, padrao):
    if pd.isna(valor) or str(valor).strip() == "":
        return padrao
    return float(valor) if isinstance(valor, Decimal) else valor


def _diagnostico(r, erro):
    """Campo, valor declarado, referência, unidade, ação e fonte."""
    if erro.startswith("Base de cálculo"):
        indevida = "indevida" in erro
        return (GRUPO + "vBC", r.get("XML_vBC_RTC"),
                "Sem base" if indevida else r.get("Base IBS/CBS Sistema"), "R$",
                "Confirme o tratamento da operação antes de destacar a base." if indevida else
                "Confira as adições e exclusões da base no sistema emissor.", "Base recomposta")
    if erro.startswith("CST incompatível"):
        return ("IBSCBS/CST", r.get("XML_CST_RTC"), r.get("CST da tabela"), "",
                "Confirme o cClassTrib da operação e confira o CST correspondente.", "Tabela de classificação")
    if erro.startswith("NCM incompatível"):
        return ("prod/NCM e IBSCBS/cClassTrib", f"{r.get('NCM')} / {r.get('XML_cClass')}", None, "",
                "Confira a descrição do produto, o NCM e a vigência do benefício.", "Vínculo RTC")
    if erro.startswith("IBSCBS/cClassTrib ausente"):
        return ("IBSCBS/cClassTrib", None, None, "", "Determine o código aplicável à operação.", "XML")
    if erro.startswith("cClassTrib devolvido"):
        return ("IBSCBS/cClassTrib", r.get("XML_cClass"), None, "",
                "Compare o código enviado com o retornado antes de refazer o cálculo.", "RTC")
    if erro.startswith("CFOP"):
        return ("prod/CFOP", r.get("CFOP"), None, "", "Confira o sentido, o modelo e a vigência do CFOP.", "Tabela CFOP")
    if erro.startswith("cClassTrib"):
        return ("IBSCBS/cClassTrib", r.get("XML_cClass"), None, "",
                "Confira o modelo e a vigência do código na emissão.", "Tabela de classificação")
    for t, ramo in RAMOS.items():
        tag = GRUPO + ramo
        if erro == f"{t} difere do retorno RTC":
            return (tag + "v" + t, r.get("XML_v" + t), r.get(t + " esperado (RTC)"), "R$",
                    "Compare os parâmetros do emissor com os usados no cálculo RTC.", "Calculadora RTC")
        if erro.startswith(t + " · alíquota efetiva"):
            return (tag + "gRed/pAliqEfet", r.get("XML_pEfet" + t), r.get(f"Alíquota efetiva local {t} (%)"),
                    "%", "Confira a alíquota nominal e a redução informada em pRedAliq.", "Matemática local")
        if erro.startswith(f"v{t} · XML") or f": v{t} difere do cálculo" in erro:
            return (tag + "v" + t, r.get("XML_v" + t), r.get("Conferência_v" + t), "R$",
                    "Confira a base, a alíquota aplicada, o diferimento e a devolução.", "Matemática local")
    if erro.startswith("IBS total do item"):
        partes = [numero(r.get("XML_v" + t)) for t in ("IBSUF", "IBSMun")]
        return (GRUPO + "vIBS", r.get("XML_vIBS"), sum(partes) if None not in partes else None, "R$",
                "Reconcilie o IBS do item com a soma estadual e municipal.", "Soma do IBS")
    if erro.startswith("Conferência informativa do IS:"):
        esperado = numero(erro.rpartition("(")[2].rstrip(")"))
        return ("IS/vIS", r.get("XML_vIS"), esperado, "R$",
                "Confira a base, as alíquotas e a quantidade tributável do IS.", "Matemática local")
    if erro.startswith("IS:"):
        return ("IS", "Ver detalhe", None, "", "Revise os campos do Imposto Seletivo.", "XML")
    if erro.startswith("VB01-05"):
        return ("vItem", r.get("XML_vItem"), None, "R$", "Confira o valor total do item.", "XML")
    if erro.startswith("UB122-12"):
        return ("IBSCBS/gCredPresOper/cCredPres", r.get("XML_cCredPres"), "Sem apropriação por NF-e", "",
                "Confira a coluna Apropria via NF da tabela cCredPres e o evento aplicável.", "IT 2025.002 v1.70")
    if erro.startswith("UB122-40"):
        return ("prod/indBemMovelUsado", r.get("XML_indBemMovelUsado"), "1", "",
                "Confirme a natureza do bem e o código 04 antes de alterar o indicador.", "NT 2025.002 v1.62")
    if erro.startswith("I11c-20"):
        return ("prod/vProdLiq", r.get("XML_vProdLiq"), r.get("Conferência_vProdLiq"), "R$",
                "Confira qCom e vUnComLiq. Não substitua a base tributável pelo valor líquido.", "Matemática local")
    if erro.startswith("NB01-"):
        presente = r.get("XML_ICMSPrevistoPagtoAntecip")
        return ("ICMS/ICMSPrevistoPagtoAntecip", "Presente" if presente else "Ausente",
                "Presente" if erro.startswith("NB01-30") else "Ausente", "",
                "Confira o modelo, tpNFDebito e tpOperGov.", "XML")
    if erro.startswith(("UB16b-", "UB16c-")):
        tag = "vRedBCIBS" if erro.startswith("UB16b-") else "vRedBCCBS"
        return (GRUPO + "gRedBC/" + tag, r.get("XML_" + tag), "Até " + str(r.get("XML_vBC_RTC")), "R$",
                "Confira a redução específica do tributo e a base do item.", "XML")
    if erro.startswith("UB16a"):
        return (GRUPO + "gRedBC", "Presente" if r.get("XML_gRedBC") else "Ausente", None, "",
                "Confira a redução de base e o indicador de bem usado.", "XML")
    if erro.startswith("UB118a"):
        return ("IBSCBS/gEstornoCred/dPerda", r.get("XML_dPerda"), None, "",
                "Confira a data da perda no documento de origem.", "XML")
    return ("XML", "Ver detalhe", None, "", "Confira a regra indicada no detalhe e os dados de origem.", "Validação XML")


def relatorio(revisao):
    """Uma linha por ocorrência. Alertas da nota não se repetem em cada produto."""
    correcoes, operacoes, pendencias = [], [], []
    vistos = set()
    for _, r in revisao.iterrows():
        def incluir(destino, campo, encontrado, esperado, unidade, acao, fonte, detalhe, nota=False):
            registro = {k: r.get(k) for k in COLUNAS}
            if nota:
                chave = (r.get("Chave NF-e") or r.get("Arquivo"), r.get("Ambiente"), detalhe)
                if chave[0] and chave in vistos:
                    return
                vistos.add(chave)
                registro.update({"Item": "Nota", "Produto": "", "CFOP": "", "NCM": ""})
            registro.update({"Campo XML": campo, "Encontrado": _valor(encontrado, "Ausente ou inválido"),
                             "Esperado": _valor(esperado, "A confirmar"), "Unidade": unidade,
                             "Ação recomendada": acao, "Origem": fonte, "Detalhe": detalhe})
            refs = biblioteca_rtc.relacionar(campo, registro["CFOP"], r.get("XML_cClass"),
                                               str(r.get("Emissão"))[:4], fonte)
            if r.get("XML_compraGov") and "pAliqEfet" in campo:
                refs = ["472", *[a for a in refs if a != "472"]]
            registro["LC 214/2025"] = "Arts. " + ", ".join(refs) if len(refs)>1 else "Art. " + refs[0]
            registro["Texto oficial"] = biblioteca_rtc.fonte(refs[0])
            registro["Referência técnica"] = biblioteca_rtc.tecnica(campo, str(detalhe))
            destino.append(registro)

        for erro in dict.fromkeys(_valor(r.get("Divergências fiscais"), "").split(" | ")):
            if not erro:
                continue
            if "Valor indevido em operação sem cálculo" in erro:
                for t in ("IBS", "CBS"):
                    v = numero(r.get("XML_v" + t))
                    if v is not None and abs(v) >= Decimal("0.01"):
                        incluir(correcoes, GRUPO + RAMOS[t] + "v" + t, v, 0, "R$",
                                "Confirme se a operação admite o destaque do tributo.", "Tratamento da operação", erro)
            elif erro == r.get("Detalhe XSD"):
                incluir(correcoes, "Estrutura da NF-e", "Inválida", r.get("Validação XSD", "").replace("Inválido no ", ""),
                        "", "Confira a tag indicada e valide a estrutura com o pacote selecionado.", "XSD", erro, True)
            elif erro in _valor(r.get("Alertas RTC do DF-e"), "").split(" | "):
                regra = erro.split(":")[0]
                tag, atual, esperado = TOTAIS.get(regra, ("NF-e", None, None))
                incluir(correcoes, tag, r.get(atual) if atual else "Ver detalhe", r.get(esperado),
                        "R$" if esperado else "", "Confira os itens e os totais do documento." if regra.startswith("W")
                        else "Confira os dados da nota conforme a regra indicada.", "Documento", erro, True)
            else:
                incluir(correcoes, *_diagnostico(r, erro), erro)

        motivo = _valor(r.get("Motivo Fiscal"), "")
        if _valor(r.get("Requer Revisão Fiscal"), False):
            incluir(operacoes, "prod/CFOP e IBSCBS/cClassTrib",
                    f"{r.get('CFOP')} / {_valor(r.get('XML_cClass'), 'ausente')}", None, "",
                    motivo or "Confirme a natureza da operação.", "Revisão fiscal", r.get("Natureza da operação"))
        avisos = [a for a in _valor(r.get("Avisos e pendências"), "").split(" | ") if a and a != motivo]
        if avisos:
            acoes = []
            if any("XSD" in a for a in avisos):
                acoes.append("Verifique o pacote XSD da emissão.")
            if any("consulta oficial" in a or "Estimativa local selecionada" in a for a in avisos):
                acoes.append("Confira as opções de integração RTC.")
            if any("TIPI" in a for a in avisos):
                acoes.append("Confira o NCM na TIPI.")
            if any("Matemática local" in a for a in avisos):
                acoes.append("Confira os grupos disponíveis no XML.")
            incluir(pendencias, "Controles do item", "Ver detalhe", None, "",
                    " ".join(acoes) or "Revise as condições indicadas no detalhe.", "Avisos", "\n".join(avisos))
    return {nome: pd.DataFrame(linhas, columns=COLUNAS) for nome, linhas in
            (("Correções", correcoes), ("Revisão fiscal", operacoes), ("Pendências", pendencias))}


import transicao_rtc as tr

for _tag, _letra in zip(tr.FINAIS,"bcdefghij",strict=True):
    for _tipo in ("10","20"):
        TOTAIS[f"W01{_letra}-{_tipo}"] = ("total/"+_tag+"Tot","XML_"+_tag+"Tot","Conferência_"+_tag+"Tot")


def relatorios_com_resumo(revisao):
    abas = relatorio(revisao)
    descricoes = {
        "Correções": "Confira o campo e a origem da diferença antes de ajustar o emissor.",
        "Revisão fiscal": "Confirme o enquadramento com a documentação da operação.",
        "Pendências": "Verifique os avisos de cada item. Uma consulta pendente não comprova erro.",
    }
    resumo = [{"Controle": "Itens ativos", "Registros": len(revisao),
               "Notas": revisao["Chave NF-e"].nunique() if not revisao.empty else 0,
               "Orientação": "A contagem considera as chaves identificadas. O XML original permanece intacto."}]
    for nome, df in abas.items():
        resumo.append({"Controle": nome, "Registros": len(df), "Notas": df["Chave NF-e"].nunique(),
                       "Orientação": descricoes[nome]})
    futuro = previa_totais(revisao)
    if not futuro.empty:
        abas["Prévia 2027"] = futuro
        resumo.append({"Controle": "Prévia 2027", "Registros": len(futuro), "Notas": futuro["Chave NF-e"].nunique(),
                       "Orientação": "Teste dos valores finais e totais das NT 2026.012 e 2025.002. Não altera a validação histórica."})
    notas, fornecedores = tr.financeiro(revisao)
    if not notas.empty:
        abas["Destaque e cobrança"] = notas
        resumo.append({"Controle":"Possível repasse", "Registros":int(notas["Possível repasse"].gt(0).sum()),
            "Notas":int(notas["Possível repasse"].gt(0).sum()),
            "Orientação":"Indício por nota em produção. Confirmar no financeiro. Campo vazio indica ausência de comparação."})
    if not fornecedores.empty:
        abas["Impacto por fornecedor"] = fornecedores
    return {"Resumo": pd.DataFrame(resumo), **abas}


def previa_totais(revisao):
    """Simula apenas a presença de vItem/vNFTot antes da ativação de cada ambiente."""
    if revisao.empty or not {"XML_grupoTotalRTC", "XML_vNFTot", "XML_vItem", "XML_gIBSCBS"}.issubset(revisao):
        return pd.DataFrame()
    data = revisao["Emissão"].astype(str).str[:10]
    corte = revisao["Ambiente"].map({"1":"2027-04-26", "2":"2027-03-29"})
    anteriores = revisao.loc[corte.notna() & data.str.fullmatch(r"\d{4}-\d{2}-\d{2}") & data.lt(corte.fillna(""))]
    campos = ["Número NF-e", "Item", "Fluxo", "Emissão", "Chave NF-e", "Ambiente", "Arquivo"]
    itens = anteriores.loc[anteriores["XML_gIBSCBS"].eq(True) & anteriores["XML_vItem"].isna(), campos].copy()
    notas = anteriores.loc[anteriores["XML_grupoTotalRTC"].eq("Presente") & anteriores["XML_vNFTot"].isna(), campos].copy()
    notas = notas.drop_duplicates(["Chave NF-e","Ambiente","Arquivo"])
    notas["Item"] = "Nota"
    for dados, tag, regra in ((itens,"det/vItem","VB01-05"), (notas,"total/vNFTot","W60-05")):
        dados["Campo XML"] = tag
        dados["Referência técnica"] = "NT 2025.002 " + regra
        dados["Ação recomendada"] = "Teste o preenchimento e a composição do total no emissor."
        dados["Ativação"] = dados["Ambiente"].map({"1":"26/04/2027", "2":"29/03/2027"})
    partes = [itens, notas]
    prazo = revisao["Ambiente"].map({"1":"2027-04-05","2":"2027-03-15"})
    if "XML_vProdFinal" in revisao:
        antes = prazo.notna() & data.str.fullmatch(r"\d{4}-\d{2}-\d{2}") & data.lt(prazo.fillna(""))
        for nome in ("vProd", *tr.ACESSORIOS):
            falta = revisao["XML_"+nome+"Final"].isna()
            if nome == "vProd":
                falta |= revisao["XML_vUnComFinal"].isna()
            else:
                falta &= pd.to_numeric(revisao["XML_"+nome],errors="coerce").gt(0)
            previsao = revisao.loc[antes & falta,campos].copy()
            previsao["Campo XML"] = "prod/"+nome+"Final" + (" / vUnComFinal" if nome=="vProd" else "")
            previsao["Ativação"] = previsao["Ambiente"].map({"1":"05/04/2027","2":"15/03/2027"})
            previsao["Referência técnica"] = "NT 2026.012 v1.00"
            previsao["Ação recomendada"] = "Teste os valores finais no emissor sem alterar o XML histórico."
            partes.append(previsao)
    return pd.concat(partes,ignore_index=True)[["Número NF-e","Item","Campo XML","Ativação","Referência técnica",
                                                        "Ação recomendada", *campos[2:]]]
