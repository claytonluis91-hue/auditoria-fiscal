import hashlib
import io
import unittest
import zipfile
from datetime import date
from xml.etree import ElementTree as ET

import simulador_fiscal as fiscal


class SimuladorFiscalTestCase(unittest.TestCase):
    def setUp(self):
        self.estado = fiscal.estado_inicial()
        self.alfa, self.beta, self.compliance = self.estado["empresas"]
        self.item = {
            "codigo": "A1", "descricao": "Produto RTC", "ncm": "39269090",
            "cfop": "5102", "cst": "000", "cClassTrib": "000001",
            "unidade": "UN", "quantidade": 1, "valor_unitario": 1000,
            "p_ibs_uf": .1, "p_ibs_mun": 0, "p_cbs": .9,
        }

    def documento(self):
        return fiscal.criar_documento(
            self.alfa, self.beta, self.item, numero=123, emissao=date(2026, 1, 10),
            competencia="01/2026", condicao="A prazo (60 dias)",
        )

    def test_evento_processado_vincula_nota_e_preserva_credito_pendente(self):
        nota = fiscal.gerar_xml_rtc(self.documento())
        doc = fiscal.parse_xml_documento(nota, "nota.xml")
        self.estado["documentos"].append(doc)
        chave = doc["chave"]
        ambiente = doc["ambiente"]
        dados = f"<tpAmb>{ambiente}</tpAmb><chNFe>{chave}</chNFe><tpEvento>112110</tpEvento><nSeqEvento>1</nSeqEvento>"
        xml = f"""<procEventoNFe xmlns="{fiscal.NAMESPACE_NFE}" versao="1.00">
            <evento><infEvento Id="ID112110{chave}01">{dados}</infEvento></evento>
            <retEvento><infEvento>{dados}<cStat>135</cStat><nProt>135260000000001</nProt>
                <dhRegEvento>2026-01-15T12:00:00-03:00</dhRegEvento>
            </infEvento></retEvento></procEventoNFe>""".encode()
        with self.assertRaisesRegex(ValueError, "Eventos fiscais"):
            fiscal.parse_xml_documento(xml, "evento.xml")
        evento = fiscal.ler_evento_fiscal(xml, "evento.xml")
        self.assertTrue(fiscal.vincular_evento_fiscal(self.estado, evento))
        self.assertFalse(fiscal.vincular_evento_fiscal(self.estado, evento))
        self.assertEqual(doc["status_credito"], "A Apropriar")
        self.assertEqual(doc["eventos_fiscais"][0]["sha256"], hashlib.sha256(xml).hexdigest())
        self.assertEqual(fiscal.apuracao(self.estado, self.beta["cnpj"], "01/2026")["creditos_ibs"], 0)
        desvinculado = xml.replace(b"<cStat>135</cStat>", b"<cStat>136</cStat>")
        with self.assertRaisesRegex(ValueError, "registrado e vinculado"):
            fiscal.ler_evento_fiscal(desvinculado, "desvinculado.xml")
        sem_ambiente_correspondente = {**evento, "ambiente": "1" if ambiente == "2" else "2"}
        with self.assertRaisesRegex(ValueError, "ambiente"):
            fiscal.vincular_evento_fiscal(self.estado, sem_ambiente_correspondente)
        partes = xml.split(b"<retEvento>")
        partes[1] = partes[1].replace(b"<nSeqEvento>1</nSeqEvento>", b"<nSeqEvento>2</nSeqEvento>")
        with self.assertRaisesRegex(ValueError, "retorno diverge"):
            fiscal.ler_evento_fiscal(b"<retEvento>".join(partes), "inconsistente.xml")

    def test_conciliacao_registra_identificacao_do_comprovante(self):
        doc = fiscal.parse_xml_documento(fiscal.gerar_xml_rtc(self.documento()), "nota.xml")
        self.estado["documentos"].append(doc)
        comprovante = b"Comprovante sintetico de teste"
        fiscal.registrar_extincao_conciliada(
            self.estado, doc["id"], referencia="TESTE-1", data_evento=date(2026, 1, 15),
            modalidade="split", ibs=1, cbs=3, comprovante=("teste.txt", comprovante),
        )
        registro, = doc["extincoes_conciliadas"]
        self.assertEqual(registro["comprovante"], {"nome": "teste.txt", "sha256": hashlib.sha256(comprovante).hexdigest()})
        self.assertEqual(doc["status_debito"], "Parcial")

    def test_destaque_2026_fora_das_duplicatas(self):
        doc = self.documento()
        self.assertEqual(doc["v_ibs_uf"], 1.0)
        self.assertEqual(doc["v_ibs_mun"], 0.0)
        self.assertEqual(doc["v_cbs"], 9.0)
        self.assertEqual(doc["total"], 1000.0)
        self.assertEqual(len(doc["parcelas"]), 2)
        self.assertEqual(sum(p["valor"] for p in doc["parcelas"]), 1000.0)
        self.assertEqual(len(doc["chave"]), 44)

    def test_xml_rtc_roundtrip_preserva_grupos_e_totais(self):
        doc = self.documento()
        xml = fiscal.gerar_xml_rtc(doc)
        raiz = ET.fromstring(xml)
        tags = {e.tag.split("}")[-1] for e in raiz.iter()}
        for tag in {"IBSCBS", "IBSCBSTot", "vBCIBSCBS", "gIBSUF", "gIBSMun", "gCBS", "vNFTot"}:
            self.assertIn(tag, tags)

        lido = fiscal.parse_xml_documento(xml, "gerado.xml")
        self.assertEqual(lido["numero"], "123")
        self.assertEqual(lido["v_ibs"], 1.0)
        self.assertEqual(lido["v_cbs"], 9.0)
        self.assertEqual(lido["total"], 1000.0)
        self.assertEqual(len(lido["parcelas"]), 2)

    def test_importacao_preserva_vnf_quando_vnftot_ausente_e_respeita_zero_explicito(self):
        raiz = ET.fromstring(fiscal.gerar_xml_rtc(self.documento()))
        grupo = raiz.find(".//{*}total")
        campo = grupo.find("{*}vNFTot")
        campo.text = "0.00"
        grupo.find("{*}ICMSTot/{*}vNF").text = "975.50"
        grupo.find("{*}IBSCBSTot/{*}gCBS/{*}vCBS").text = "0.00"
        primeiro = fiscal.parse_xml_documento(ET.tostring(raiz))
        self.assertEqual(primeiro["total"], 0.0)
        self.assertEqual(primeiro["v_cbs"], 0.0)
        grupo.remove(campo)
        segundo = fiscal.parse_xml_documento(ET.tostring(raiz))
        self.assertEqual(segundo["total"], 975.50)
        self.assertEqual(segundo["itens"][0]["total"], 1000.0)
        grupo.find("{*}ICMSTot").remove(grupo.find("{*}ICMSTot/{*}vNF"))
        terceiro = fiscal.parse_xml_documento(ET.tostring(raiz))
        self.assertEqual(terceiro["total"], 1000.0)

    def test_danfe_pdf_a4_e_code128_e_gerado(self):
        pdf = fiscal.gerar_danfe_pdf(self.documento())
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf), 2500)

    def test_credito_so_libera_apos_rad(self):
        doc = self.documento()
        self.estado["documentos"].append(doc)
        antes = fiscal.apuracao(self.estado, self.beta["cnpj"], "01/2026")
        self.assertEqual(antes["creditos_ibs"], 0.0)
        self.assertEqual(antes["pendentes_ibs"], 1.0)

        fiscal.extinguir_debito(self.estado, doc["id"], "rad")
        depois = fiscal.apuracao(self.estado, self.beta["cnpj"], "01/2026")
        self.assertEqual(depois["creditos_ibs"], 1.0)
        self.assertEqual(doc["status_credito"], "Disponível")
        self.assertEqual(doc["rad"]["tributo"], 0.0)
        self.assertEqual(doc["rad"]["liquido_fornecedor"], 1000.0)

    def test_rad_apos_transicao(self):
        doc = fiscal.criar_documento(self.alfa,self.beta,dict(self.item,p_cbs=10.4,p_ibs_uf=.05,p_ibs_mun=.05),
                                      emissao=date(2027,3,1))
        self.estado["documentos"].append(doc)
        fiscal.extinguir_debito(self.estado,doc["id"],"rad")
        self.assertEqual(doc["total"],1105)
        self.assertEqual(doc["rad"]["tributo"],105)
        self.assertEqual(doc["rad"]["liquido_fornecedor"],1000)

    def test_regra_transitoria_e_conciliacao_geram_estornos(self):
        doc = self.documento()
        self.estado["documentos"].append(doc)
        self.estado["competencia"] = "01/2026"
        self.estado["regra_transitoria"] = True
        provisoria = fiscal.apuracao(self.estado, self.beta["cnpj"], "01/2026")
        self.assertEqual(provisoria["creditos_ibs"], 1.0)
        self.assertEqual(provisoria["creditos_cbs"], 9.0)

        nova, gerados = fiscal.avancar_competencia(self.estado, self.beta["cnpj"])
        self.assertEqual(nova, "02/2026")
        self.assertEqual(gerados, 2)
        conciliada = fiscal.apuracao(self.estado, self.beta["cnpj"], "02/2026")
        self.assertEqual(conciliada["ajustes_ibs"], 1.0)
        self.assertEqual(conciliada["ajustes_cbs"], 9.0)

    def test_importacao_zip_identifica_titular_e_direcao(self):
        doc = self.documento()
        xml = fiscal.gerar_xml_rtc(doc)
        pacote = io.BytesIO()
        with zipfile.ZipFile(pacote, "w") as zip_saida:
            zip_saida.writestr("nota.xml", xml)
        docs, erros = fiscal.documentos_de_uploads([("lote.zip", pacote.getvalue())])
        self.assertFalse(erros)
        self.assertEqual(len(docs), 1)
        saida = fiscal.classificar_importacao(docs, self.alfa["cnpj"])
        entrada = fiscal.classificar_importacao(docs, self.beta["cnpj"])
        self.assertEqual(len(saida["saidas"]), 1)
        self.assertEqual(len(entrada["entradas"]), 1)

    def test_nota_de_credito_estorna_debito_e_credito(self):
        credito = fiscal.criar_documento(
            self.alfa, self.beta, self.item, numero=124, emissao=date(2026, 1, 11),
            competencia="01/2026", tipo_operacao="Nota de Crédito",
        )
        credito["status_credito"] = "Disponível"
        self.estado["documentos"].append(credito)
        fornecedor = fiscal.apuracao(self.estado, self.alfa["cnpj"], "01/2026")
        adquirente = fiscal.apuracao(self.estado, self.beta["cnpj"], "01/2026")
        self.assertEqual(fornecedor["debitos_ibs"], -1.0)
        self.assertEqual(adquirente["creditos_cbs"], -9.0)

    def test_csv_aplica_sinais_no_demonstrativo(self):
        csv = (
            "cnpj_empresa;competencia;tributo;tipo_ajuste;valor;justificativa\n"
            f"{self.alfa['cnpj']};01/2026;IBS;Positivo - aumenta débito;100,00;Correção\n"
            f"{self.alfa['cnpj']};01/2026;CBS;Negativo - adiciona crédito;25,00;Crédito\n"
        ).encode("utf-8")
        total, erros = fiscal.importar_ajustes_csv(self.estado, csv)
        self.assertEqual(total, 2)
        self.assertFalse(erros)
        resumo = fiscal.apuracao(self.estado, self.alfa["cnpj"], "01/2026")
        self.assertEqual(resumo["ajustes_ibs"], 100.0)
        self.assertEqual(resumo["ajustes_cbs"], -25.0)


if __name__ == "__main__":
    unittest.main()
