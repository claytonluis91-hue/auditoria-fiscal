"""Conferências da NF-e por item. A estimativa fiscal não substitui evidência da operação."""
from collections import Counter
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
import json
import re
import io

import pandas as pd

import consulta_2027
import biblioteca_rtc
import transicao_rtc as tr
import motor
import rtc_validacao

CLASSE = "Código da Classificação Tributária"
CST = "Código da Situação Tributária"
PORTAL = "https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=%2FNJarYc9nus%3D"


@lru_cache(maxsize=1)
def referencia():
    return json.loads(Path(__file__).with_name("referencia_nfe.json").read_text(encoding="utf8"))


def verificacao_rtc_2026():
    return pd.read_csv(Path(__file__).with_name("vinculos_rtc_20261212.csv"), dtype=str, sep=";")


def verificar_bases(regras, tipi):
    ref = referencia()
    classes = ref["classificacoes"]
    ocorrencias = []

    def registrar(base, codigo, motivo):
        ocorrencias.append({"Base": base, "Código": codigo, "Achado": motivo})

    presentes = Counter()
    for linha in regras.to_dict("records"):
        codigo = str(linha.get(CLASSE, ""))
        presentes[codigo] += 1
        esperado = classes.get(codigo)
        if not esperado:
            registrar("JSON", codigo, "Ausente na referência v1.80")
            continue
        for campo, valor in esperado.items():
            atual = linha.get(campo)
            if pd.isna(atual):
                atual = ""
            if str(atual) != valor:
                registrar("JSON", codigo, f"{campo} · local {atual} / oficial {valor}")
    for codigo in classes:
        if presentes[codigo] != 1:
            registrar("JSON", codigo, f"{presentes[codigo]} registros, esperado um")
    for codigo, cst in motor.MAPA_CST_CORRETO.items():
        if classes.get(codigo, {}).get(CST) != cst:
            registrar("Mapa CST", codigo, f"CST {cst} incompatível com a referência")
    for cfop in sorted(set(motor.CFOP_CONDICIONAL) | motor.CFOP_EXPORTACAO):
        if cfop not in ref["cfop"]:
            registrar("CFOP", cfop, "Regra sem correspondência na tabela 2.10")
    validos = {str(n) for n in tipi.index if len(str(n)) == 8}
    prefixos = {n[:i] for n in validos for i in range(4, 9)}
    for anexo, config in motor.CONFIG_ANEXOS.items():
        codigo = config["cClassTrib"]
        regra = classes.get(codigo, {})
        if regra.get(CST) != config["CST_Default"] or any(
            rtc_validacao.numero(regra.get(f"Percentual Redução {t}")) != config["Reducao"]*100
            for t in ("IBS", "CBS")
        ):
            registrar(anexo, codigo, "CST ou redução divergente da referência")
        for prefixo in motor.NCM_ANEXOS[anexo].split():
            if prefixo not in prefixos:
                registrar(anexo, prefixo, "Sem NCM correspondente na TIPI selecionada")
    for anexo, codigos in motor.NCM_ANEXOS_CONDICIONAIS.items():
        for prefixo in codigos:
            if prefixo not in prefixos:
                registrar("Condicional " + anexo, prefixo, "Conferir posição ou vigência na TIPI")
    return pd.DataFrame(ocorrencias, columns=["Base", "Código", "Achado"])


def conferir_vinculo(cfop, ncm, cst, codigo, dia, modelo, tipi, sentido=None):
    ref = referencia()
    operacao = ref["cfop"].get(cfop)
    classe = ref["classificacoes"].get(codigo)
    erros, avisos = [], []
    if dia and dia < tr.TABELA:
        classe = ref.get("historico_171",{}).get(codigo,classe)
        if codigo in ref.get("novos_180",[]):
            avisos.append("Código novo da v1.80 · confirmar disponibilidade na data da emissão")
    if not operacao:
        avisos.append("CFOP ausente da tabela 2.10")
    else:
        if dia and (dia.isoformat() < operacao["inicio"] or
                    (operacao["fim"] and dia.isoformat() > operacao["fim"])):
            erros.append("CFOP fora da vigência")
        if modelo == "55" and not operacao["nfe"]:
            erros.append("CFOP não habilitado para NF-e")
        if (sentido == "1" and cfop[0] in "123") or (sentido == "0" and cfop[0] in "567"):
            erros.append("CFOP incompatível com tpNF do emitente")
    if not dia:
        avisos.append("Data ausente ou inválida")
    if not re.fullmatch(r"[0-9]{8}", ncm) or ncm not in tipi.index:
        avisos.append("Conferir NCM completa e vigência na TIPI")
    if not classe:
        avisos.append("cClassTrib ausente ou não localizado na v1.80")
    else:
        if cst != classe[CST]:
            erros.append(f"CST incompatível com {codigo} · tabela indica {classe[CST]}")
        if modelo in ("55", "65") and classe["NFe" if modelo == "55" else "NFCe"] != "Sim":
            erros.append("cClassTrib incompatível com o modelo")
        inicio, fim = classe["Início da vigência"], classe["Fim da vigência"]
        if dia and (dia.isoformat() < inicio or (fim and dia.isoformat() > fim)):
            erros.append("cClassTrib fora da vigência da referência")
    if condicao := motor.condicao_cfop(cfop):
        avisos.append(condicao)
    if cfop in motor.CFOP_EXPORTACAO:
        avisos.append("Conferir prova da exportação e modalidade")
    if codigo == "200020":
        avisos.append("Confirmar operação de cooperativa e regime específico")
    if codigo in ("200022", "200024", "550020"):
        avisos.append("Conferir origem, destino, adquirente e condições ZFM/ALC")
    if codigo in ("410001", "410003", "410026", "410999"):
        avisos.append("Conferir natureza, contraprestação e créditos da operação")
    if codigo in {v["cClassTrib"] for v in motor.CONFIG_ANEXOS.values()}:
        anexo = next(a for a, v in motor.CONFIG_ANEXOS.items() if v["cClassTrib"] == codigo)
        if (not ncm.startswith(tuple(motor.NCM_ANEXOS[anexo].split()))
                or ncm.startswith(motor.EXCLUSOES_ANEXOS.get(anexo, ())) or ncm in motor.EXCECOES_LC214):
            avisos.append(f"NCM sem correspondência na regra local do {anexo} para {codigo}")
        avisos.append("Conferir descrição, exceções e destinação do benefício")
    if codigo == "410004" and not cfop.startswith("7"):
        avisos.append("Verificar fundamento da exportação para este CFOP")
    if cfop in motor.CFOP_EXPORTACAO and codigo == "000001":
        avisos.append("Tributação integral em operação de exportação · conferir modalidade")
    return erros, avisos


def separar_documentos(df, eventos):
    if df.empty:
        return df, pd.DataFrame()
    identificados = df["Chave NFe"].str.fullmatch(r"[0-9]{6}[A-Z0-9]{12}[0-9]{26}", na=False)
    chaves = ["Chave NFe", "Ambiente DF-e", "Item do DF-e"]
    duplicado = identificados & df["Item do DF-e"].notna() & df.duplicated(chaves)
    repetidos = identificados & df["Item do DF-e"].notna() & df.duplicated(chaves, keep=False)
    conflito = pd.Series(False, index=df.index)
    if repetidos.any():
        campos = [k for k in df if k.startswith("XML_") or k in ("NCM", "CFOP", "Produto", "Valor", "dhEmi")]
        variantes = df.loc[repetidos].groupby(chaves, dropna=False)[campos].transform("nunique", dropna=False)
        conflito.loc[repetidos] = variantes.gt(1).any(axis=1)
    cancelados = {(e["chave"], e["ambiente"]) for e in eventos if e["tipo"] in ("110111", "110112")}
    cancelado = pd.Series([(c, a) in cancelados for c, a in zip(df["Chave NFe"], df["Ambiente DF-e"])], index=df.index)
    fora = duplicado | cancelado | conflito
    retirados = df.loc[fora, chaves + ["Produto", "Valor", "Tipo"]].copy()
    retirados["Motivo"] = cancelado[fora].map({True: "Evento de cancelamento", False: "Item duplicado"})
    if conflito.any():
        retirados.loc[conflito & ~cancelado, "Motivo"] = "Mesma chave e item com conteúdos diferentes"
    return df.loc[~fora].reset_index(drop=True), retirados


def lote_misto_proprio(df):
    """Permite separar pelo tpNF apenas quando o usuário confirmar a emissão própria."""
    if df.empty or not {"tpNF", "CNPJ Emitente"}.issubset(df):
        return False
    cnpj = df["CNPJ Emitente"]
    return (cnpj.nunique(dropna=False) == 1 and bool(re.fullmatch(r"[A-Z0-9]{12}[0-9]{2}", str(cnpj.iloc[0])))
            and set(df["tpNF"]) == {"0", "1"})


def separar_emissao_propria(df):
    if not lote_misto_proprio(df):
        raise ValueError("A separação requer entradas e saídas de um único emitente identificado.")
    return tuple(df.loc[df["tpNF"].eq(tp)].assign(Tipo=tipo).reset_index(drop=True)
                 for tp, tipo in (("1", "SAIDA"), ("0", "ENTRADA")))


def cruzar(xml, sped):
    if xml.empty or sped.empty:
        return pd.DataFrame()
    def totais(df):
        return df.groupby("Chave NFe")["Valor"].sum()
    dados = pd.concat([totais(xml).rename("XML"), totais(sped).rename("SPED")], axis=1)
    dados["Diferença"] = (dados.XML - dados.SPED).round(2)
    return dados[dados["Diferença"].isna() | (dados["Diferença"].abs() > 0.01)].reset_index()


def cruzar_itens(xml, sped):
    """Compara o número do item do XML ao NUM_ITEM do C170, sem presumir igual CFOP na entrada."""
    if xml.empty or sped.empty or "Item do DF-e" not in sped:
        return pd.DataFrame()
    chaves = ["Chave NFe", "Item do DF-e"]
    def preparar(df):
        dados = df[chaves + ["NCM", "CFOP", "Valor"]].copy()
        dados["Item do DF-e"] = dados["Item do DF-e"].astype(str).str.lstrip("0")
        return dados.groupby(chaves, dropna=False).agg(
            NCM=("NCM", "first"), CFOP=("CFOP", "first"), Valor=("Valor", "sum"), Registros=("Valor", "size")
        )
    linhas = preparar(xml).add_suffix(" XML").join(preparar(sped).add_suffix(" SPED"), how="outer")
    linhas["Diferença"] = (linhas["Valor XML"] - linhas["Valor SPED"]).round(2)
    pendencia = (linhas["Diferença"].isna() | linhas["Diferença"].abs().gt(.01)
                 | linhas["Registros SPED"].ne(1) | linhas["NCM XML"].ne(linhas["NCM SPED"]))
    if xml["Tipo"].eq("SAIDA").all():
        pendencia |= linhas["CFOP XML"].ne(linhas["CFOP SPED"])
    return linhas[pendencia].reset_index()


def impedimento_rtc(row, calcula, dia, codigo, calculado):
    """Motivo que impede o confronto com o RTC, ou None para comparar."""
    if row.get("XML_gIBSCBSMono"):
        return "Não aplicável · regime monofásico no cálculo regular"
    if calcula is False:
        return "Não aplicável · operação sem cálculo regular de IBS/CBS"
    if not dia or dia.year < 2026:
        return "Emissão ausente, inválida ou anterior a 2026"
    if not row.get("XML_grupo_IBSCBS"):
        return "Grupo IBSCBS ausente no XML"
    if not codigo:
        return "cClassTrib ausente no XML"
    if row.get("XML_gRedBC"):
        return "Redução da base exige revisão"
    if row.get("Regime IBS/CBS") == "CRT 1":
        return "Simples Nacional sem opção regular confirmada"
    if calcula is None:
        return "Enquadramento da operação exige revisão fiscal"
    if rtc_validacao.numero(row.get("XML_vBC_RTC")) is None:
        return "vBC ausente ou inválida no XML"
    if not calculado:
        situacao = row.get("Situação da consulta RTC")
        if pd.notna(situacao) and situacao:
            if "Sem Itens" in str(situacao):
                return "Calculadora sem item com cClassTrib e valores de IBS e CBS válidos"
            return str(situacao)
        if not row.get("Cálculo RTC habilitado"):
            return "Estimativa local selecionada"
        return "Calculadora sem retorno utilizável para o item"
    enviado = row.get("cClassTrib enviado ao RTC")
    if codigo != enviado:
        return "cClassTrib consultado difere do XML"
    if enviado != row.get("cClassTrib"):
        return "cClassTrib retornado difere do consultado"
    if row.get("Origem da base consultada") != "vBC declarada no XML":
        return "Cálculo feito com base diferente da vBC declarada"
    return None


def relatorio_itens(df_auditado, df_regras_json, tipi, url, versao, campos):
    if df_auditado.empty:
        return pd.DataFrame()
    resultados = []
    tabela = {r[CLASSE]: r for r in df_regras_json.to_dict("records") if CLASSE in r}
    vinculos_ncm = motor.conferir_vinculos_ncm_rtc(df_auditado, url, versao)
    ipi = consulta_2027.resumo_lote(consulta_2027.indice()) if df_auditado["dhEmi"].astype(str).str.startswith("2027").any() else {}
    for (_, row), vinculo_ncm in zip(df_auditado.iterrows(), vinculos_ncm, strict=True):
        codigo = row.get("XML_cClass")
        if pd.isna(codigo):
            codigo = ""
        regra = tabela.get(codigo)
        dia = rtc_validacao.data_emissao(row.get("dhEmi"))
        cfop, ncm = str(row["CFOP"]), str(row["NCM"])
        alertas, avisos = conferir_vinculo(cfop, ncm, row.get("XML_CST_RTC"), codigo, dia,
                                           row.get("Modelo DF-e"), tipi, row.get("tpNF"))
        alertas.extend(rtc_validacao.conferir_item(row))
        if dia and row.get("XML_gIBSCBSMono") and dia >= tr.COBRANCA and row.get("Ambiente DF-e")=="1":
            alertas.extend(tr.monofasia(row,regra))
        if row.get("Requer Revisão Fiscal"):
            avisos.append(row["Motivo Fiscal"])
        regime_xml = row.get("XML_tpRegimeIBSCBS")
        if pd.notna(regime_xml) and regime_xml:
            avisos.append(f"NT 2026.005 · conferir tpRegimeIBSCBS {regime_xml} com o CRT e a opção do emitente")
        decisao = row.get("Decisão de cálculo")
        calcula = None if pd.isna(decisao) else bool(decisao)
        if row.get("XML_gIBSCBSMono") or row.get("XML_gRedBC") or not dia or dia.year < 2026:
            calcula = None
        if row.get("CRT XML") == "1" and row.get("Regime IBS/CBS") == "CRT 1":
            calcula = None
        if not row.get("XML_grupo_IBSCBS") or not codigo:
            calcula = None
        base = motor.validar_base_ibs_cbs(row.get("XML_vBC_RTC"), row["Base IBS/CBS Sistema"], calcula)
        if calcula is None:
            avisos.append("Base sem comparação conclusiva")
        elif not base["correto"]:
            alertas.append("Base de cálculo · " + base["status_base"])
        if calcula is False:
            valores = motor.validar_valores_ibs_cbs(cfop, row.get("Novo CST"), row.get("XML_vIBS"),
                                                     row.get("XML_vCBS"), 0, 0, contexto=row)
            if not valores["correto"]:
                alertas.append(valores["status_valor"])
        if pd.isna(row.get("Carga Projetada")):
            avisos.append(row["Critério local"])
        for campo in ("Alertas RTC do DF-e", "Detalhe XSD"):
            if row.get(campo):
                alertas.append(row[campo])
        if not str(row.get("Validação XSD", "")).startswith(("Válido", "Inválido")):
            avisos.append("XSD não conferido")
        if vinculo_ncm == "Incompatível":
            alertas.append("NCM incompatível com o cClassTrib no RTC")
        elif vinculo_ncm == "Sem consulta":
            avisos.append("Vínculo NCM e cClassTrib · consulta oficial desativada")
        elif vinculo_ncm != "Compatível":
            avisos.append(f"Aplicabilidade NCM no RTC · {vinculo_ncm}")
        if row.get("XML_grupo_IBSCBS") and not codigo:
            alertas.append("IBSCBS/cClassTrib ausente")
        if codigo and not regra:
            avisos.append("cClassTrib ausente da base local")
        if row.get("Condições legais a conferir"):
            avisos.append("Conferir requisitos legais do produto")
        sugestao = row.get("cClassTrib sugerido (estimativa)", row.get("cClassTrib"))
        if codigo and sugestao and not pd.isna(sugestao) and codigo != sugestao:
            avisos.append("Enquadramento diferente da estimativa local")
        if str(row.get("XML_conciliacao","")).startswith(("Possível repasse","Diferença a conciliar")):
            avisos.append(row["XML_conciliacao"])
        if (dia and dia >= tr.COBRANCA and motor.verificar_seletivo(ncm)) or row.get("XML_grupo_IS"):
            avisos.append("Revisar incidência do IS separadamente")
        situacao_ipi = ipi.get(ncm, "") if dia and dia.year == 2027 and dia >= tr.COBRANCA else ""
        if situacao_ipi == consulta_2027.CONFERIR or (
            situacao_ipi == consulta_2027.ZERO and (rtc_validacao.numero(row.get("IPI declarado")) or 0) > 0
        ):
            avisos.append("IPI preliminar · revisar descrição e vigência")
        taxas_de_teste = set()
        if dia and dia.year == 2027 and dia < tr.COBRANCA:
            if rtc_validacao.numero(row.get("XML_pCBS")) == Decimal("0.9"):
                taxas_de_teste.add("CBS")
            if (rtc_validacao.numero(row.get("XML_pIBSUF")) == Decimal("0.1") and
                    rtc_validacao.numero(row.get("XML_pIBSMun")) == Decimal("0")):
                taxas_de_teste.add("IBS")
        if codigo == "000001" and dia and dia.year in (2026, 2027) and row.get("CRT XML") == "3":
            taxas = ("0.1", "0", "0.9") if dia.year == 2026 else ("0.05", "0.05", str(consulta_2027.CBS_PADRAO))
            for imposto, taxa, antiga in zip(("IBSUF", "IBSMun", "CBS"), taxas, ("0.1","0","0.9")):
                valor = rtc_validacao.numero(row.get("XML_p" + imposto))
                if valor is not None and valor != Decimal(taxa):
                    if dia < tr.COBRANCA and valor == Decimal(antiga):
                        avisos.append(f"{imposto} de 2026 aceito em teste até 28/02 · destaque orientado {taxa}%")
                    else:
                        avisos.append(f"{imposto} difere do padrão de {dia.year} · verificar exceções")
        local, erros_locais, detalhes = rtc_validacao.matematica_xml(row)
        if detalhes.get("Revisão de arredondamento"):
            avisos.append("Conferir arredondamento · " + detalhes["Revisão de arredondamento"])
        if dia and dia.year == 2027 and row.get("XML_compraGov"):
            redutor = rtc_validacao.numero(row.get("XML_pRedutor"))
            if redutor is not None and redutor != Decimal("39.7"):
                avisos.append("pRedutor difere de 39,7% · conferir abrangência e exceções do Ato 29/2026, art. 6º")
        for erro in erros_locais:
            if not any(f"{erro.split(' · ')[0]} difere do cálculo" in alerta for alerta in alertas):
                alertas.append(erro)
        if not erros_locais and local != "Conferida" and calcula is not False and not row.get("XML_gIBSCBSMono"):
            avisos.append("Matemática local · " + local)

        fonte = row.get("Fonte Classificação", "")
        codigo_consultado = row.get("cClassTrib enviado ao RTC")
        calculado = fonte.startswith("API Primária")
        motivo = impedimento_rtc(row, calcula, dia, codigo, calculado)
        comparavel = motivo is None
        if calculado and codigo_consultado != row.get("cClassTrib"):
            alertas.append("cClassTrib devolvido pelo RTC difere do código consultado")
        divergentes_rtc = []
        for tributo in ("IBS", "CBS"):
            if row.get("XML_gIBSCBSMono"):
                break
            esperado = row.get(f"v{tributo}") if comparavel else None
            status, _ = rtc_validacao.comparar_valor(row.get(f"XML_v{tributo}"), esperado, Decimal("0.00"))
            if status == "Divergente":
                divergentes_rtc.append(tributo)
                # A tolerância das alíquotas antigas não dispensa os demais confrontos.
                destino = avisos if tributo in taxas_de_teste else alertas
                destino.append(f"{tributo} difere do retorno RTC")

        item = {
            "Chave NF-e": row.get("Chave NFe"), "Item": row.get("Item do DF-e"),
            "Número NF-e": row.get("Num NFe"), "Natureza da operação": row.get("Natureza Operacao"),
            "Produto": row.get("Produto"), "NCM": row.get("NCM"), "CFOP": row.get("CFOP"),
            "Emissão": row.get("dhEmi"), "Modelo": row.get("Modelo DF-e"),
            "Ambiente": row.get("Ambiente DF-e"), "CRT": row.get("CRT XML"), "CRT avaliado": row.get("CRT avaliado"),
            "Fase RTC em produção": row.get("Fase RTC em produção"),
            "Grupo IBS/CBS": row.get("Alerta Obrigatoriedade"), "Validação XSD": row.get("Validação XSD"),
            "Matemática local": local, "Comparação RTC": motivo, **detalhes,
            "Detalhe XSD": row.get("Detalhe XSD"), "Alertas RTC do DF-e": row.get("Alertas RTC do DF-e"),
            "Fonte do esperado": fonte, "Referência do enquadramento": row.get("Origem Legal"),
            "Data usada no cálculo RTC": row.get("Data usada no cálculo RTC"),
            "Origem da base consultada": row.get("Origem da base consultada"),
            "Município usado no cálculo RTC": row.get("Município usado no cálculo RTC"),
            "Origem do município consultado": row.get("Origem do município consultado"),
            **{campo: row.get(campo) for campo in campos},
            "Situação da consulta RTC": row.get("Situação da consulta RTC"),
            "Vínculo NCM e cClassTrib no RTC": vinculo_ncm,
            "Condições legais a conferir": motor.condicoes_legais_rtc(
                row.get("NCM"), regra.get("Url da Legislação") if regra else None,
            ),
            "cClassTrib enviado ao RTC": codigo_consultado,
            "Origem do cClassTrib consultado": row.get("Origem do cClassTrib consultado"),
            "cClassTrib devolvido pelo RTC": row.get("cClassTrib") if calculado else None,
            "cClassTrib sugerido (estimativa)": row.get("cClassTrib sugerido (estimativa)", row.get("cClassTrib")),
            **{campo: valor for campo, valor in row.items() if campo.startswith(("XML_", "Conferência_"))},
        }
        for tributo in ("IBS", "CBS"):
            esperado = row.get(f"v{tributo}") if comparavel and not row.get("XML_gIBSCBSMono") else None
            _, diferenca = rtc_validacao.comparar_valor(row.get(f"XML_v{tributo}"), esperado, Decimal("0.00"))
            item[f"{tributo} esperado (RTC)"] = esperado
            item[f"Diferença {tributo}"] = diferenca
        if comparavel:
            ausentes = [f"v{t} ({origem})" for t in ("IBS", "CBS")
                        for origem, prefixo in (("XML", "XML_"), ("RTC", ""))
                        if rtc_validacao.numero(row.get(prefixo + "v" + t)) is None]
            if ausentes:
                motivo = "Valor ausente ou inválido · " + ", ".join(ausentes)
        if motivo:
            avisos.append("RTC · " + motivo)
        resultado_rtc = "Divergência em " + " e ".join(divergentes_rtc) if divergentes_rtc else ""
        item["Comparação RTC"] = " · ".join(filter(None, (resultado_rtc, motivo))) or "Valores conferidos"
        item["Divergências fiscais"] = " | ".join(dict.fromkeys(alertas))
        item["Avisos e pendências"] = " | ".join(dict.fromkeys(avisos))
        item.update({
            "Status Base": base["status_base"], "Diferença Base": base["diferenca_base"],
            "Recomendação / Esperado": " | ".join(dict.fromkeys(alertas + avisos + [base["recomendacao"]])),
            **{k: row.get(k) for k in ("Base IBS/CBS XML", "Base IBS/CBS Sistema", "Adições à Base",
                "Exclusões da Base", "Composição da Base", "Fundamento da Base", "Tratamento IBS/CBS",
                "Requer Revisão Fiscal", "Motivo Fiscal", "Hipótese para revisão")},
            "Arquivo": row.get("Arquivo XML"), "Fluxo": row.get("Tipo"), "Emitente": row.get("Emitente"),
            "CNPJ/CPF emitente": row.get("CNPJ/CPF emitente"),
            "Direção emitente":row.get("tpNF"),
            "Descrição CFOP": referencia()["cfop"].get(cfop, {}).get("titulo"),
            "CST da tabela": referencia()["classificacoes"].get(codigo, {}).get(CST),
            "Tabela aplicada": "1.71" if dia and dia < tr.TABELA and codigo not in referencia().get("novos_180",[]) else "1.80",
            "IPI 2027 (preliminar)": situacao_ipi, "IPI declarado": row.get("IPI declarado"),
            "Resultado": "Divergência" if alertas else "Atenção" if avisos else "Conferido",
            "Achados": " | ".join(dict.fromkeys(alertas + avisos)),
        })
        ano = str(row.get("dhEmi"))[:4]
        artigos = biblioteca_rtc.relacionar("CFOP cClassTrib", cfop, codigo, ano)
        if row.get("XML_gIBSCBS"):
            for campo in ("vBC", "gIBSUF/vIBSUF", "gCBS/vCBS"):
                artigos.extend(biblioteca_rtc.relacionar("IBSCBS/gIBSCBS/" + campo, cfop, codigo, ano))
        if row.get("XML_compraGov"):
            artigos.insert(0, "472")
        if row.get("XML_gPgtoVinc"):
            artigos.append("31")
        if row.get("Tipo") == "ENTRADA":
            artigos.extend(["47","57"])
        item["Artigos relacionados"] = ", ".join(dict.fromkeys([*artigos, "60"]))
        resultados.append(item)
    return pd.DataFrame(resultados)


def filtrar_pendencias(dados, filtro):
    if dados.empty:
        return dados
    if filtro == "Revisão fiscal":
        return dados.loc[dados["Requer Revisão Fiscal"].eq(True)]
    if filtro == "Todas as pendências":
        return dados.loc[dados["Resultado"].ne("Conferido")]
    return dados.loc[dados["Resultado"].eq(filtro)]


def fornecedores(dados):
    entradas = dados[dados["Fluxo"] == "ENTRADA"].copy()
    if entradas.empty:
        return pd.DataFrame()
    entradas["Divergências"] = entradas["Resultado"].eq("Divergência")
    entradas["Atenção"] = entradas["Resultado"].eq("Atenção")
    return (entradas.groupby(["CNPJ/CPF emitente", "Emitente"], dropna=False)
            .agg(Itens=("Resultado", "size"), Notas=("Chave NF-e", "nunique"),
                 Divergências=("Divergências", "sum"), Atenção=("Atenção", "sum"))
            .sort_values(["Divergências", "Atenção"], ascending=False).reset_index())


def _aba_correcao(writer, nome, df):
    """Mantém códigos como texto e valores monetários como números no Excel."""
    from textwrap import wrap
    livro = writer.book
    aba = livro.add_worksheet(nome)
    cor = {"Correções": "#B42318", "Pendências": "#335F7D", "Revisão fiscal": "#A34B00"}.get(nome, "#C2410C")
    aba.set_tab_color(cor)
    aba.hide_gridlines(2)
    aba.set_landscape()
    aba.fit_to_pages(1, 0)
    aba.set_margins(.25, .25, .25, .25)
    aba.repeat_rows(0, 4)
    aba.freeze_panes(5, 1 if nome == "Resumo" else 3)
    titulo = livro.add_format({"bold": True, "font_size": 14, "font_color": "#18334D"})
    cab = livro.add_format({"bg_color": cor, "font_color": "#FFFFFF", "bold": True,
                            "align": "center", "valign": "vcenter", "font_size": 10})
    aba.set_column(0, 0, 2)
    aba.write_string(1, 1, "Nascel Auditor Fiscal", titulo)
    aba.write_string(2, 1, nome, livro.add_format({"bold": True, "font_color": cor}))
    larguras = {"Controle": 26, "Orientação": 78, "Campo XML": 36, "Ação recomendada": 49, "Detalhe": 57,
                "Origem": 26, "Encontrado": 23, "Esperado": 22, "Produto": 38, "Chave NF-e": 49,
                "Arquivo": 49, "LC 214/2025": 28, "Referência técnica": 28, "Emissão": 29, "Item": 10, "Unidade": 12}
    widths = [larguras.get(c, max(14, len(c) + 6)) for c in df.columns]
    for i, (col, largura) in enumerate(zip(df.columns, widths), 1):
        aba.set_column(i, i, largura)
        aba.write_string(4, i, col, cab)
    aba.set_row(4, 22)
    if df.empty:
        aba.write_string(5, 1, "Sem ocorrências nos controles executados.")
        return
    aba.autofilter(4, 1, 4 + len(df), len(df.columns))
    formatos = {}
    for n, linha in enumerate(df.itertuples(index=False, name=None), 5):
        altura = 1
        for j, (valor, largura) in enumerate(zip(linha, widths), 1):
            if pd.isna(valor):
                continue
            numero = isinstance(valor, (int, float, Decimal))
            mascara = "General"
            if numero and df.columns[j-1] in ("Encontrado", "Esperado"):
                mascara = "0.0000" if linha[5] == "%" else "#,##0.00##"
            chave = (n % 2, mascara)
            if chave not in formatos:
                formatos[chave] = livro.add_format({"bg_color": "#FFFFFF" if n % 2 else "#F1F5F9",
                    "font_size": 10, "valign": "vcenter", "text_wrap": True, "num_format": mascara})
            if df.columns[j-1] == "Texto oficial" and n <= 65534 and str(valor).startswith(biblioteca_rtc.CAMARA + "#"):
                aba.write_url(n, j, valor, string="Consultar lei")
            elif numero:
                aba.write_number(n, j, float(valor), formatos[chave])
            else:
                texto = str(valor)
                aba.write_string(n, j, texto, formatos[chave])
                altura = max(altura, sum(max(1, len(wrap(t, largura - 3))) for t in texto.splitlines()))
        aba.set_row(n, min(405, 15 * altura + 5))


def planilha(abas, *, correcoes=False):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter", engine_kwargs={"options": {
        "strings_to_formulas": False, "strings_to_urls": False,
    }}) as writer:
        for nome, df in abas.items():
            if df.empty and not correcoes:
                continue
            if correcoes:
                _aba_correcao(writer, nome, df)
                continue
            df.to_excel(writer, sheet_name=nome, index=False)
            aba = writer.sheets[nome]
            aba.freeze_panes(1, 1)
            aba.autofilter(0, 0, len(df), len(df.columns) - 1)
            for i, col in enumerate(df.columns):
                largura = 65 if col in ("Produto", "Natureza da operação", "Motivo Fiscal", "Achados", "Matemática local", "Comparação RTC", "Divergências fiscais", "Avisos e pendências") else 47 if col.startswith("Chave") else max(18, len(col)+3)
                aba.set_column(i, i, largura)
    return buffer.getvalue()

def ler_documentos(arquivos, tipo, pacote=None, progresso=None):
    from defusedxml.common import DefusedXmlException
    from xml.etree import ElementTree as ET
    import simulador_fiscal
    import zipfile

    itens, eventos, erros = [], [], []
    ns = {"ns": "http://www.portalfiscal.inf.br/nfe"}

    def ler(conteudo, nome):
        try:
            tree = motor.parse_xml_seguro(io.BytesIO(conteudo), forbid_dtd=True)
            if tree.getroot().tag == "{" + ns["ns"] + "}procEventoNFe":
                evento = simulador_fiscal.ler_evento_fiscal(conteudo, nome)
                evento["XSD do evento"] = rtc_validacao.validar_evento_rtc(tree.getroot(),evento["tipo"])
                eventos.append(evento)
                return
            linhas = motor.processar_xml_detalhado(tree, ns, tipo, pacote_schema=pacote)
            if not linhas:
                raise ValueError("Não contém itens de NF-e/NFC-e")
            for linha in linhas:
                linha["Arquivo XML"] = nome
            itens.extend(linhas)
        except (ET.ParseError, DefusedXmlException, AttributeError, TypeError, ValueError, LookupError) as exc:
            erros.append(f"{nome} · {exc}")

    for i, arquivo in enumerate(arquivos):
        try:
            arquivo.seek(0)
            if arquivo.name.lower().endswith(".zip"):
                with zipfile.ZipFile(arquivo) as z:
                    for membro in z.infolist():
                        if membro.filename.lower().endswith(".xml"):
                            if membro.file_size > 20 * 1024 * 1024:
                                erros.append(f"{membro.filename} · XML excede 20 MB")
                                continue
                            ler(z.read(membro), arquivo.name + "/" + membro.filename)
            else:
                ler(arquivo.getvalue(), arquivo.name)
        except (OSError, RuntimeError, zipfile.BadZipFile) as erro:
            erros.append(f"{arquivo.name} · {erro}")
        if progresso:
            progresso((i+1)/len(arquivos))
    return pd.DataFrame(itens), eventos, erros

def revisar_cadastro(dados, tipi, dia, modelo="55", url=None, versao=None):
    """Confere as combinações informadas pelo usuário sem inventar o par esperado."""
    colunas = ("CFOP", "NCM", "CST", "cClassTrib")
    nomes = {str(k).strip().casefold(): k for k in dados}
    if not all(c.casefold() in nomes for c in colunas):
        raise ValueError("Informe as quatro colunas CFOP, NCM, CST e cClassTrib.")
    base = dados[[nomes[c.casefold()] for c in colunas]].copy().fillna("")
    base.columns = colunas
    for c in colunas:
        base[c] = base[c].astype(str).str.strip()
    for c in ("CFOP", "NCM"):
        base[c] = base[c].str.replace(".", "", regex=False)
    if base.empty:
        raise ValueError("O cadastro não tem linhas para conferir.")
    consulta = base.rename(columns={"cClassTrib": "XML_cClass"}).assign(dhEmi=dia.isoformat())
    vinculos = motor.conferir_vinculos_ncm_rtc(consulta, url, versao)
    pares = base[["CST", "cClassTrib"]].agg("/".join, axis=1)
    variantes = pares.groupby([base.CFOP, base.NCM]).transform("nunique")
    saida = []
    for i, (row, rtc, n_pares) in enumerate(zip(base.itertuples(index=False), vinculos, variantes, strict=True), 2):
        erros, avisos = conferir_vinculo(*row, dia, modelo, tipi)
        if n_pares > 1:
            avisos.append("Mais de um par para o mesmo CFOP e NCM · conferir contexto")
        if rtc == "Incompatível":
            erros.append("NCM incompatível com cClassTrib no RTC")
        if rtc != "Compatível" and rtc != "Incompatível":
            avisos.append("Aplicabilidade NCM pendente de confirmação")
        saida.append({"Linha": i, **row._asdict(), "CST da tabela": referencia()["classificacoes"].get(row.cClassTrib, {}).get(CST),
                      "Data de referência": dia.isoformat(), "Modelo": modelo, "RTC": rtc,
                      "Resultado": "Divergência" if erros else "Atenção" if avisos else "Sem conflito detectado",
                      "Achados": " | ".join(erros + avisos)})
    return pd.DataFrame(saida)
