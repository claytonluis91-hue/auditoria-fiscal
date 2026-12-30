"""Verificações RTC reproduzíveis sobre os campos declarados na NF-e/NFC-e."""

import logging
from datetime import date
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

from lxml import etree
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

logger = logging.getLogger(__name__)

NS = {"n": "http://www.portalfiscal.inf.br/nfe"}
import transicao_rtc as tr

FASES_RTC = (date(2026, 12, 14), date(2027, 3, 22), date(2027, 4, 26))
PACOTES_XSD = ("010b-v1.30", "010f-v1.04", "010h-v1.03", "010i-v1.02", "010i-v1.03")


def selecionar_xsd(emissao, ambiente):
    """Seleciona automaticamente apenas janelas de produção confirmadas."""
    dia = data_emissao(emissao)
    if dia and ambiente == "1":
        if dia >= date(2026,12,21):
            return "010i-v1.03"
        if dia >= FASES_RTC[0]:
            return "010i-v1.02"
        if dia >= date(2026, 11, 16):
            return "010f-v1.04"
    return None


def data_emissao(texto):
    try:
        return date.fromisoformat(str(texto)[:10])
    except ValueError:
        return None


def fase_producao(emissao):
    dia = data_emissao(emissao)
    return sum(dia >= corte for corte in FASES_RTC) if dia else None


def texto(grupo, caminho):
    return grupo.findtext(caminho, default=None, namespaces=NS) if grupo is not None else None


def numero(valor):
    if valor is None:
        return None
    try:
        decimal = Decimal(str(valor))
    except InvalidOperation:
        return None
    return decimal if decimal.is_finite() else None


def campos_item(det, imposto, ide=None):
    ibscbs = imposto.find("n:IBSCBS", NS) if imposto is not None else None
    regular = ibscbs.find("n:gIBSCBS", NS) if ibscbs is not None else None
    seletivo = imposto.find("n:IS", NS) if imposto is not None else None
    mono = ibscbs.find("n:gIBSCBSMono", NS) if ibscbs is not None else None
    campos = {
        "XML_grupo_IBSCBS": ibscbs is not None,
        "XML_gIBSCBS": regular is not None,
        "XML_gIBSCBSMono": mono is not None,
        "XML_CST_RTC": texto(ibscbs, "n:CST"),
        "XML_cClass": texto(ibscbs, "n:cClassTrib"),
        "XML_grupo_IS": seletivo is not None,
        "XML_vIS": numero(texto(seletivo, "n:vIS")),
        "XML_CSTIS": texto(seletivo, "n:CSTIS"),
        "XML_cClassTribIS": texto(seletivo, "n:cClassTribIS"),
        "XML_vBCIS": numero(texto(seletivo, "n:vBCIS")),
        "XML_pIS": numero(texto(seletivo, "n:pIS")),
        "XML_pISEspec": numero(texto(seletivo, "n:pISEspec")),
        "XML_adRemIS": numero(texto(seletivo, "n:adRemIS")),
        "XML_qTribIS": numero(texto(seletivo, "n:qTrib")),
        "XML_uTribIS": texto(seletivo, "n:uTrib"),
        "XML_vItem": numero(texto(det, "n:vItem")),
    }
    campos["XML_CBSAdRem"] = mono is not None and mono.find("n:gCBSMonoAdRem",NS) is not None
    campos["XML_CBSAdValorem"] = mono is not None and mono.find("n:gCBSMonoAdValorem",NS) is not None
    for nome, grupo, caminho in (("cab",ide,"n:NFref/n:refNFe"),("item",det,"n:DFeReferenciado/n:chaveAcesso")):
        campos["XML_refs_"+nome] = ",".join(el.text[2:6] for el in grupo.findall(caminho,NS)
            if el.text and len(el.text)==44 and el.text[2:6].isdigit() and "01"<=el.text[4:6]<="12") if grupo is not None else ""
    campos["XML_EXTIPI"] = texto(det, "n:prod/n:EXTIPI") or ""
    campos["XML_tpNFCredito"] = texto(ide, "n:tpNFCredito")
    campos["XML_gruposAntigos"] = ",".join(t for t in ("ICMS","ISSQN","IPI","II","PIS","PISST","COFINS","COFINSST","ICMSUFDest")
        if imposto is not None and imposto.find("n:"+t, NS) is not None)
    if det.find("n:impostoDevol", NS) is not None:
        campos["XML_gruposAntigos"] += ",impostoDevol"
    gis = seletivo.find("n:gIS", NS) if seletivo is not None else None
    campos["XML_gIS"] = gis is not None
    campos["XML_gRedIS"] = gis is not None and gis.find("n:gRed",NS) is not None
    if gis is not None:
        for tag in ("vBCIS","pIS","vIS","adRemIS"):
            campos["XML_"+tag] = numero(texto(gis,"n:"+tag))
        campos["XML_qTribIS"] = numero(texto(gis,"n:qTrib"))
        campos["XML_uTribIS"] = texto(gis,"n:uTrib")
        campos["XML_pAliqEfetIS"] = numero(texto(gis,"n:gRed/n:pAliqEfetIS"))
        campos["XML_pRedAliqIS"] = numero(texto(gis,"n:gRed/n:pRedAliqIS"))
    grupo_ibs = regular if regular is not None else ibscbs
    campos["XML_CSTReg"] = texto(regular, "n:gTribRegular/n:CSTReg")
    campos["XML_cClassTribReg"] = texto(regular, "n:gTribRegular/n:cClassTribReg")
    campos["XML_vBC_RTC"] = numero(texto(grupo_ibs, "n:vBC"))
    campos["XML_vIBS"] = numero(texto(grupo_ibs, "n:vIBS"))
    reducao_base = grupo_ibs.find("n:gRedBC", NS) if grupo_ibs is not None else None
    campos["XML_gRedBC"] = reducao_base is not None
    campos["XML_indBemMovelUsado"] = texto(det, "n:prod/n:indBemMovelUsado")
    campos["XML_dPerda"] = texto(ibscbs, "n:gEstornoCred/n:dPerda")
    governo = ide.find("n:gCompraGov", NS) if ide is not None else None
    campos["XML_cCredPres"] = texto(ibscbs, "n:gCredPresOper/n:cCredPres")
    campos["XML_compraGov"] = governo is not None
    campos["XML_pRedutor"] = numero(texto(governo, "n:pRedutor"))
    campos["XML_tpOperGov"] = texto(governo, "n:tpOperGov")
    campos["XML_tpNFDebito"] = texto(ide, "n:tpNFDebito")
    campos["XML_finNFe"] = texto(ide, "n:finNFe")
    campos["XML_ICMSPrevistoPagtoAntecip"] = imposto is not None and imposto.find("n:ICMS/n:ICMSPrevistoPagtoAntecip", NS) is not None
    for tag in ("qCom", "vUnComLiq", "vProdLiq", *tr.TAGS):
        campos["XML_" + tag] = numero(texto(det, "n:prod/n:" + tag))
    if campos["XML_qCom"] is not None and campos["XML_vUnComLiq"] is not None:
        campos["Conferência_vProdLiq"] = (campos["XML_qCom"] * campos["XML_vUnComLiq"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
    for tag in ("vRedBCIBS", "vRedBCCBS"):
        bruto = texto(reducao_base, "n:" + tag)
        campos["XML_" + tag] = numero(bruto)
        campos["XML_presente_" + tag] = bruto is not None
    campos["XML_creditoPresumido"] = ibscbs is not None and ibscbs.find(".//n:vCredPres", NS) is not None
    for grupo, tributo in (("n:gIBSUF", "IBSUF"), ("n:gIBSMun", "IBSMun"), ("n:gCBS", "CBS")):
        ramo = grupo_ibs.find(grupo, NS) if grupo_ibs is not None else None
        valor = texto(ramo, f"n:v{tributo}")
        if ramo is None:
            valor = texto(grupo_ibs, f"n:v{tributo}")
        campos[f"XML_v{tributo}"] = numero(valor)
        campos[f"XML_p{tributo}"] = numero(texto(ramo, f"n:p{tributo}"))
        campos[f"XML_pEfet{tributo}"] = numero(texto(ramo, "n:gRed/n:pAliqEfet"))
        campos[f"XML_pRedAliq{tributo}"] = numero(texto(ramo, "n:gRed/n:pRedAliq"))
        campos[f"XML_gRed{tributo}"] = ramo is not None and ramo.find("n:gRed", NS) is not None
        if ramo is not None:
            base = campos["XML_vBC_RTC"]
            aliquota = campos[f"XML_p{tributo}"]
            if ramo.find("n:gRed", NS) is not None:
                aliquota = campos[f"XML_pEfet{tributo}"]
            if base is not None and aliquota is not None:
                tag_reducao = "vRedBCCBS" if tributo == "CBS" else "vRedBCIBS"
                reducao = campos["XML_" + tag_reducao] if campos["XML_presente_" + tag_reducao] else Decimal(0)
                if reducao is not None and reducao > base:
                    continue
                diferido = numero(texto(ramo, "n:gDif/n:vDif")) if ramo.find("n:gDif", NS) is not None else Decimal(0)
                devolvido = numero(texto(ramo, "n:gDevTrib/n:vDevTrib")) if ramo.find("n:gDevTrib", NS) is not None else Decimal(0)
                if None in (reducao, diferido, devolvido):
                    continue
                campos[f"Conferência_v{tributo}"] = (
                    ((base - reducao) * aliquota / Decimal("100")) - diferido - devolvido
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if mono is not None:
        for tributo in ("IBS", "CBS"):
            valores = [
                numero(campo.text) for campo in mono.iter(f"{{{NS['n']}}}v{tributo}Mono")
            ]
            if valores and None not in valores:
                campos[f"XML_v{tributo}Mono"] = sum(valores)
    return campos


@lru_cache(maxsize=len(PACOTES_XSD))
def schema_nfe(pacote):
    if pacote not in PACOTES_XSD:
        raise ValueError("Pacote XSD não registrado.")
    arquivo = Path(__file__).with_name("schemas") / "nfe" / pacote / "nfe_v4.00.xsd"
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    return etree.XMLSchema(etree.parse(str(arquivo), parser))


def conferir_schema_nfe(raiz, emissao, modelo, ambiente, *, pacote=None):
    if modelo not in ("55", "65"):
        return "Modelo fora do escopo XSD", ""
    manual = pacote is not None
    pacote = pacote or selecionar_xsd(emissao, ambiente)
    if pacote is None:
        return "Selecione o pacote XSD do documento", ""
    rotulo = pacote.replace("-", " ") + (" (seleção manual)" if manual else "")
    nfe = raiz if raiz.tag == f"{{{NS['n']}}}NFe" else raiz.find("n:NFe", NS)
    if not manual and nfe is not None and any(nfe.find(".//n:"+tag,NS) is not None for tag in (*tr.FINAIS,"gIS","vUnComFinal")):
        return "XSD pendente · campos das NT 2026.012/013", ""
    if nfe is None:
        return "Estrutura NF-e inválida", "Elemento NFe ausente"
    try:
        schema = schema_nfe(pacote)
    except (OSError, etree.XMLSchemaParseError, etree.XMLSyntaxError) as exc:
        logger.warning("Falha ao carregar o pacote XSD NF-e: %s", exc)
        return "Schema indisponível", ""
    try:
        no = etree.fromstring(ET.tostring(nfe), parser=etree.XMLParser(resolve_entities=False, no_network=True))
        schema.assertValid(no)
    except etree.DocumentInvalid as exc:
        primeiro_erro = exc.error_log[0].message if len(exc.error_log) else str(exc)
        return f"Inválido no XSD {rotulo}", primeiro_erro
    return f"Válido no XSD {rotulo}", ""


def conferir_documento(inf, itens, emissao, modelo, ambiente, *, detalhes=None):
    """Devolve alertas das regras implementadas. Escopo NF-e e NFC-e."""
    if modelo not in ("55", "65"):
        return ()
    dia = data_emissao(emissao)
    if not dia:
        return ("B09: data de emissão ausente ou inválida",)
    total = inf.find("n:total", NS)
    possui_total_rtc = total is not None and total.find("n:IBSCBSTot", NS) is not None
    valor_total = numero(texto(total, "n:vNFTot"))
    if ambiente not in ("1", "2") or dia < date(2026, 1, 1):
        return ()
    if detalhes is None:
        detalhes = {}
    alertas = []
    alertas.extend(tr.documento(inf,itens,dia,ambiente,detalhes))
    detalhes["XML_vNFTot"] = valor_total
    if vigencia_liquido(dia, ambiente):
        liquidos = [numero(i.get("XML_vProdLiq")) for i in itens]
        informados = [v for v in liquidos if v is not None]
        bruto = texto(total, "n:vProdLiqTot")
        total_liq = numero(bruto)
        if informados and bruto is None:
            alertas.append("W01a-10: vProdLiqTot ausente com valor líquido no item")
        elif total_liq is not None and total_liq != sum(informados):
            alertas.append("W01a-20: vProdLiqTot difere da soma dos valores líquidos")
        if informados or total_liq is not None:
            detalhes["XML_vProdLiqTot"] = total_liq
            detalhes["Conferência_vProdLiqTot"] = sum(informados) if informados else None
    tem_is = any(item.get("XML_grupo_IS") for item in itens)
    total_is = total is not None and total.find("n:ISTot", NS) is not None
    detalhes["XML_grupoTotalRTC"] = "Presente" if possui_total_rtc else "Ausente"
    detalhes["XML_grupoTotalIS"] = "Presente" if total_is else "Ausente"
    if tem_is and not total_is:
        alertas.append("W31-20: total do IS ausente")
    elif total_is and not tem_is:
        alertas.append("W31-10: total do IS sem item com IS informado")
    elif total_is:
        valores_is = [item.get("XML_vIS") for item in itens if item.get("XML_grupo_IS")]
        total_declarado = numero(texto(total, "n:ISTot/n:vIS"))
        if total_declarado is not None and None not in valores_is and total_declarado != sum(valores_is):
            detalhes.update(XML_totalIS=total_declarado, Conferência_totalIS=sum(valores_is))
            alertas.append("Conferência informativa: total do IS difere da soma dos itens")
    if itens and all("XML_grupo_IBSCBS" in item for item in itens):
        tem_rtc = any(item["XML_grupo_IBSCBS"] for item in itens)
        if tem_rtc and not possui_total_rtc:
            alertas.append("W34-20: total de IBS/CBS ausente")
        elif possui_total_rtc and not tem_rtc:
            alertas.append("W34-10: total de IBS/CBS sem item com grupo IBS/CBS")
    for tributo, regra, caminho in (
        ("IBSUF", "W41-10", "n:gIBS/n:gIBSUF"),
        ("IBSMun", "W46-10", "n:gIBS/n:gIBSMun"),
        ("IBS", "W47-10", "n:gIBS"),
        ("CBS", "W56-10", "n:gCBS"),
        ("IBSMono", "W58-10", "n:gMono"),
        ("CBSMono", "W59-10", "n:gMono"),
    ):
        declarado = numero(texto(total, f"n:IBSCBSTot/{caminho}/n:v{tributo}"))
        partes = [item[f"XML_v{tributo}"] for item in itens if item.get(f"XML_v{tributo}") is not None]
        if declarado is not None and partes and declarado != sum(partes):
            detalhes["XML_total" + tributo] = declarado
            grupo = "XML_gIBSCBSMono" if tributo.endswith("Mono") else "XML_gIBSCBS"
            if not any(i.get(grupo) and i.get("XML_v" + tributo) is None for i in itens):
                detalhes["Conferência_total" + tributo] = sum(partes)
            alertas.append(f"{regra}: total de {tributo} difere da soma dos itens")
    data_totais = date(2027, 3, 29) if ambiente == "2" else FASES_RTC[2]
    if dia < data_totais:
        return tuple(alertas)
    if possui_total_rtc and valor_total is None:
        alertas.append("W60-05: vNFTot ausente ou inválido com o grupo IBSCBSTot")
    valores = [item["XML_vItem"] for item in itens]
    if valor_total is not None and valores and None not in valores and valor_total != sum(valores):
        detalhes.update(XML_totalNFTot=valor_total, Conferência_totalNFTot=sum(valores))
        alertas.append("W60-10: vNFTot difere da soma de vItem")
    return tuple(alertas)


def comparar_valor(declarado, esperado, tolerancia):
    """A comparação preserva ausência, zero e indisponibilidade do cálculo."""
    valor_xml, valor_esperado = numero(declarado), numero(esperado)
    if valor_xml is None or valor_esperado is None:
        return "Não comparado", None
    diferenca = valor_xml - valor_esperado
    return ("OK" if abs(diferenca) <= tolerancia else "Divergente"), diferenca



def matematica_xml(campos):
    """Recalcula os componentes com os dados do item, sem certificar o enquadramento."""
    if campos.get("XML_gIBSCBSMono"):
        return "Não aplicável · monofásico", [], {}
    if not campos.get("XML_gIBSCBS") and not any(
        numero(campos.get(f"Conferência_v{t}")) is not None for t in ("IBSUF", "IBSMun", "CBS")
    ):
        return "Não verificada · sem gIBSCBS", [], {}
    if campos.get("XML_creditoPresumido"):
        return "Revisão · crédito presumido", [], {}
    base = numero(campos.get("XML_vBC_RTC"))
    if base is None:
        return "Pendente · vBC ausente ou inválida", [], {}
    dia = data_emissao(campos.get("dhEmi"))
    faltam, erros, detalhes = [], [], {}
    revisoes = []
    for t in ("IBSUF", "IBSMun", "CBS"):
        nominal = numero(campos.get(f"XML_p{t}"))
        if nominal is None:
            faltam.append(f"p{t}")
        if campos.get(f"XML_gRed{t}"):
            reducao = numero(campos.get(f"XML_pRedAliq{t}"))
            efetiva = numero(campos.get(f"XML_pEfet{t}"))
            if reducao is None:
                faltam.append(f"pRedAliq ({t})")
            if efetiva is None:
                faltam.append(f"pAliqEfet ({t})")
            redutor = numero(campos.get("XML_pRedutor")) if campos.get("XML_compraGov") else Decimal(0)
            if redutor is None:
                faltam.append("pRedutor da compra governamental")
            elif None not in (nominal, reducao, efetiva):
                parcial = nominal * (1 - reducao / 100)
                fator = 1 - redutor / 100
                esperada = (parcial * fator).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                detalhes[f"Alíquota efetiva local {t} (%)"] = esperada
                # Preserve o confronto técnico e compare também as etapas do Ato 29, art. 7º.
                legal = esperada
                if dia and dia.year == 2027:
                    milesimo = Decimal("0.001")
                    intermediaria = parcial.quantize(milesimo, rounding=ROUND_HALF_UP)
                    legal = (intermediaria * fator).quantize(milesimo, rounding=ROUND_HALF_UP)
                    detalhes[f"Alíquota Ato 29 {t} (%)"] = legal
                if efetiva not in (esperada, legal):
                    alternativas = f" ou {legal}% pelo Ato 29" if legal != esperada else ""
                    erros.append(f"{t} · alíquota efetiva {efetiva}% difere da calculada {esperada}%{alternativas}")
                elif legal != esperada:
                    revisoes.append(f"{t} · XML {efetiva}%, cálculo técnico {esperada}%, Ato 29 {legal}%")
        declarado = numero(campos.get(f"XML_v{t}"))
        esperado = numero(campos.get(f"Conferência_v{t}"))
        if declarado is None:
            faltam.append(f"v{t}")
        if esperado is None and nominal is not None and not (campos.get(f"XML_gRed{t}") and efetiva is None):
            faltam.append(f"ajustes de {t}")
        status, diferenca = comparar_valor(declarado, esperado, Decimal("0.01"))
        detalhes[f"Diferença local {t}"] = diferenca
        if status == "Divergente":
            erros.append(f"v{t} · XML {declarado:.2f}, cálculo local {esperado:.2f}")
    partes = [numero(campos.get(f"XML_v{t}")) for t in ("IBSUF", "IBSMun")]
    if numero(campos.get("XML_vIBS")) is None:
        faltam.append("vIBS")
    elif None not in partes and comparar_valor(campos.get("XML_vIBS"), sum(partes), Decimal("0.01"))[0] == "Divergente":
        erros.append("IBS total do item difere de IBS UF + IBS município")
    if revisoes:
        detalhes["Revisão de arredondamento"] = " | ".join(revisoes)
    status = "Divergência" if erros else "Parcial" if faltam else "Conferida"
    if faltam:
        status += " · verificar " + ", ".join(dict.fromkeys(faltam))
    return status, erros, detalhes


def conferir_seletivo(campos):
    """Conferência aritmética informativa, sem presumir incidência pela NCM."""
    if not campos.get("XML_grupo_IS"):
        return []
    base, taxa, especifica, antiga, qtd, valor = (
        numero(campos.get("XML_" + nome))
        for nome in ("vBCIS", "pIS", "adRemIS", "pISEspec", "qTribIS", "vIS")
    )
    if all(v is None for v in (base, taxa, especifica, antiga, qtd, valor)):
        return []
    if None in (base, taxa, valor):
        return ["IS: confira a base, a alíquota percentual e o valor declarado"]
    if antiga is not None and especifica is not None:
        return ["IS: duas alíquotas específicas declaradas"]
    if especifica is None:
        especifica = antiga
    if campos.get("XML_gRedIS"):
        efetiva, red = numero(campos.get("XML_pAliqEfetIS")), numero(campos.get("XML_pRedAliqIS"))
        if None in (efetiva,red) or abs(efetiva-taxa*(100-red)/100)>Decimal("0.0001"):
            return ["IS: conferir redução e alíquota efetiva"]
        taxa = efetiva
    esperado = base * taxa / 100
    if especifica is not None:
        if qtd is None or not campos.get("XML_uTribIS"):
            return ["IS: informe quantidade e unidade para a alíquota específica"]
        esperado += qtd * especifica
    esperado = esperado.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if abs(esperado - valor) > Decimal("0.01"):
        return [f"Conferência informativa do IS: vIS difere do cálculo pelos campos declarados ({esperado})"]
    return []


def vigencia_liquido(dia, ambiente):
    return ambiente in ("1", "2") and dia >= (FASES_RTC[0] if ambiente == "1" else date(2026, 10, 26))


def conferir_item(campos):
    alertas = []
    dia = data_emissao(campos.get("dhEmi"))
    if not dia or campos.get("Modelo DF-e") not in ("55", "65"):
        return alertas
    ambiente = campos.get("Ambiente DF-e")
    if ambiente not in ("1", "2"):
        return alertas
    alertas.extend(tr.finais_item(campos,dia,ambiente))
    alertas.extend(tr.seletivo(campos,dia))
    alertas.extend(conferir_seletivo(campos))
    debito = campos.get("XML_tpNFDebito")
    if (dia >= date(2026,12,24) and campos["Modelo DF-e"]=="55"
            and (campos.get("XML_finNFe") in ("5","6") or campos.get("XML_tpOperGov")=="2")
            and campos.get("XML_tpNFCredito") not in ("03","04","06") and debito not in ("07","09")):
        grupos = set(str(campos.get("XML_gruposAntigos","")).split(",")) - {""}
        if debito=="06":
            grupos.discard("IPI")
            if campos.get("XML_ICMSPrevistoPagtoAntecip"):
                grupos.discard("ICMS")
            if dia < tr.COBRANCA:
                grupos -= {"PIS","PISST","COFINS","COFINSST"}
        if grupos:
            alertas.append("B25-80: grupos incompatíveis com a finalidade · " + ", ".join(sorted(grupos)))
    if vigencia_liquido(dia, ambiente):
        if campos.get("XML_finNFe") == "1" and comparar_valor(
            campos.get("XML_vProdLiq"), campos.get("Conferência_vProdLiq"), Decimal("0.01")
        )[0] == "Divergente":
            alertas.append("I11c-20: vProdLiq difere da quantidade multiplicada pelo valor unitário líquido")
        antecipado = campos.get("XML_tpNFDebito") == "06" or campos.get("XML_tpOperGov") == "4"
        grupo = campos.get("XML_ICMSPrevistoPagtoAntecip")
        if grupo and campos["Modelo DF-e"] == "65":
            alertas.append("NB01-10: ICMSPrevistoPagtoAntecip indevido em NFC-e")
        elif grupo and not antecipado:
            alertas.append("NB01-20: ICMSPrevistoPagtoAntecip fora das hipóteses previstas")
        elif not grupo and antecipado and campos["Modelo DF-e"] == "55" and dia >= date(2027, 3 if ambiente == "1" else 2, 1):
            alertas.append("NB01-30: ICMSPrevistoPagtoAntecip ausente")
    # SVRS, cCredPres IT 2025.002 v1.70, coluna "Apropria via NF?" = 0.
    credito = campos.get("XML_cCredPres")
    if campos["Modelo DF-e"] == "55" and dia >= date(2026, 12, 9) and credito in ("01","02","03","08","09","12"):
        alertas.append("UB122-12: código de crédito presumido não permitido para apropriação via NF-e")
    if campos["Modelo DF-e"] == "55" and dia >= (FASES_RTC[2] if ambiente == "1" else date(2027, 3, 29)):
        if credito == "04" and campos.get("XML_indBemMovelUsado") != "1":
            alertas.append("UB122-40: crédito 04 exige indBemMovelUsado igual a 1")
    if campos["Modelo DF-e"] == "55" and dia >= (FASES_RTC[1] if ambiente == "1" else date(2027, 2, 22)):
        if campos.get("XML_gRedBC"):
            base = numero(campos.get("XML_vBC_RTC"))
            ibs, cbs = (numero(campos.get("XML_vRedBC" + t)) for t in ("IBS", "CBS"))
            if ibs is None and cbs is None:
                alertas.append("UB16a-30: redução de base sem valores válidos")
            for valor, regra, tag in ((ibs, "UB16b-10", "vRedBCIBS"), (cbs, "UB16c-10", "vRedBCCBS")):
                if valor is not None and base is not None and valor > base:
                    alertas.append(f"{regra}: {tag} maior que vBC")
    if campos["Modelo DF-e"] == "55":
        usado = campos.get("XML_indBemMovelUsado")
        if dia >= (FASES_RTC[0] if ambiente == "1" else date(2026, 12, 7)) and campos.get("XML_gRedBC") and usado not in ("2", "3"):
            alertas.append("UB16a-10: grupo de redução de base incompatível com indBemMovelUsado")
        if dia >= (FASES_RTC[1] if ambiente == "1" else date(2027, 2, 22)):
            perda = data_emissao(campos.get("XML_dPerda"))
            if campos.get("XML_gIBSCBS") and usado in ("2", "3") and not campos.get("XML_gRedBC"):
                alertas.append("UB16a-20: grupo de redução de base não informado")
            if perda and perda < date(2027, 1, 1):
                alertas.append("UB118a-30: data de perda anterior a 01/01/2027")
    data_totais = date(2027, 3, 29) if ambiente == "2" else FASES_RTC[2]
    if dia >= data_totais and campos.get("XML_gIBSCBS") and numero(campos.get("XML_vItem")) is None:
        alertas.append("VB01-05: vItem ausente ou inválido com o grupo gIBSCBS")
    if ambiente == "1" and dia >= FASES_RTC[0] and not campos.get("XML_creditoPresumido"):
        for tributo, regra in (("IBSUF", "UB35-10"), ("IBSMun", "UB54-10"), ("CBS", "UB67-10")):
            status, _ = comparar_valor(campos.get(f"XML_v{tributo}"), campos.get(f"Conferência_v{tributo}"), Decimal("0.01"))
            if status == "Divergente":
                alertas.append(f"{regra}: v{tributo} difere do cálculo com base, alíquota e ajustes do XML")
    return alertas

def validar_evento_rtc(raiz, tipo):
    """Confere apenas o detEvento quando há esquema publicado para o tipo."""
    if not str(tipo).isdigit() or len(tipo)!=6:
        return "Tipo inválido"
    arquivo = Path(__file__).with_name("schemas")/"nfe"/"010i-v1.03"/"Evento"/f"e{tipo}_v1.00.xsd"
    if not arquivo.is_file():
        return "Sem XSD local para este evento"
    det = raiz.find("n:evento/n:infEvento/n:detEvento",NS)
    if det is None:
        return "detEvento ausente"
    from xml.etree import ElementTree
    parser = etree.XMLParser(resolve_entities=False,no_network=True)
    try:
        schema = etree.XMLSchema(etree.parse(str(arquivo),parser))
        elemento = etree.fromstring(ElementTree.tostring(det),parser)
        if schema.validate(elemento):
            return "detEvento válido · 010i v1.03"
        return "Conferir detEvento · "+schema.error_log.last_error.message
    except (OSError,etree.XMLSchemaParseError,etree.XMLSyntaxError) as exc:
        logger.warning("XSD de evento indisponível: %s",exc)
        return "XSD indisponível"
