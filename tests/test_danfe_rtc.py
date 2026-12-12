"""Regressões do DANFE RTC a partir de NF-e modelo 55."""

import base64
import gzip
import os
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import danfe_rtc
import sefaz_dfe
import simulador_fiscal as fiscal
import simulador_ui


def xml_exemplo() -> tuple[str, bytes]:
    base = "35261212ABC34501DE9555001000000001100000001"
    chave = base + fiscal._dv_chave(base)
    xml = f"""<nfeProc xmlns="{fiscal.NAMESPACE_NFE}" versao="4.00">
      <NFe><infNFe Id="NFe{chave}"><ide><mod>55</mod><serie>1</serie><nNF>1</nNF>
        <tpAmb>1</tpAmb><tpNF>1</tpNF><dhEmi>2026-12-10T13:30:00-03:00</dhEmi>
        <natOp>Venda de mercadoria</natOp></ide>
      <emit><CNPJ>12ABC34501DE95</CNPJ><xNome>Companhia de Teste</xNome><CRT>3</CRT></emit>
      <dest><CPF>12345678909</CPF><xNome>Cliente de teste</xNome></dest>
      <det nItem="1"><prod><cProd>AB-1</cProd><xProd>Produto &amp; serviço</xProd><NCM>22030000</NCM>
        <CFOP>5102</CFOP><qCom>2.0000</qCom><uCom>UN</uCom><uTrib>L</uTrib>
        <vUnCom>50.5000000000</vUnCom><vProd>101.00</vProd></prod>
        <imposto><IBSCBS><CST>200</CST><cClassTrib>200029</cClassTrib>
        <gIBSCBS><vBC>99.00</vBC><gIBSUF><pIBSUF>0.1000</pIBSUF>
          <gRed><pAliqEfet>0.0000</pAliqEfet></gRed><vIBSUF>0.00</vIBSUF></gIBSUF>
          <gIBSMun><pIBSMun>0.0500</pIBSMun><vIBSMun>0.05</vIBSMun></gIBSMun>
          <gCBS><pCBS>0.9000</pCBS><vCBS>0.89</vCBS></gCBS></gIBSCBS></IBSCBS>
        <IS><CSTIS>000</CSTIS><cClassTribIS>000001</cClassTribIS><vBCIS>95.00</vBCIS><pIS>1.0000</pIS>
          <uTrib>L</uTrib><qTrib>2.0000</qTrib><pISEspec>0.2500</pISEspec><vIS>1.45</vIS></IS></imposto></det>
      <det nItem="2"><prod><cProd>AB-2</cProd><xProd>Item monofásico</xProd><uTrib>L</uTrib></prod>
        <imposto><IBSCBS><CST>620</CST><cClassTrib>620001</cClassTrib><gIBSCBSMono>
          <gIBSMonoAdRem><gMonoPadrao><qBCMono>10.0000</qBCMono><adRemIBS>0.002000</adRemIBS>
            <vIBSMono>0.02</vIBSMono></gMonoPadrao>
          <gMonoReten><qBCMonoReten>1.0000</qBCMonoReten><vIBSMonoReten>0.01</vIBSMonoReten>
          </gMonoReten></gIBSMonoAdRem>
          <gCBSMonoAdValorem><gMonoPadrao><vBCMono>5.00</vBCMono><pAliqMonoCBS>1.0000</pAliqMonoCBS>
            <vCBSMono>0.05</vCBSMono></gMonoPadrao></gCBSMonoAdValorem></gIBSCBSMono></IBSCBS></imposto></det>
      <total><ICMSTot><vBC>90.00</vBC><vICMS>10.00</vICMS><vIPI>0.00</vIPI><vProd>101.00</vProd>
        <vNF>101.00</vNF></ICMSTot><ISTot><vIS>1.45</vIS></ISTot>
        <IBSCBSTot><vBCIBSCBS>99.00</vBCIBSCBS><gIBS><gIBSUF><vIBSUF>0.00</vIBSUF></gIBSUF>
          <gIBSMun><vIBSMun>0.05</vIBSMun></gIBSMun><vIBS>0.05</vIBS></gIBS>
          <gCBS><vCBS>0.89</vCBS></gCBS><gMono><vIBSMono>0.02</vIBSMono><vCBSMono>0.05</vCBSMono>
          <vIBSMonoReten>0.01</vIBSMonoReten></gMono></IBSCBSTot><vNFTot>103.47</vNFTot></total>
      </infNFe></NFe><protNFe><infProt><chNFe>{chave}</chNFe><nProt>135260000000001</nProt>
        <cStat>100</cStat></infProt></protNFe></nfeProc>""".encode()
    return chave, xml


def resposta_distribuicao(xml: bytes, schema: str = "procNFe_v4.00.xsd") -> bytes:
    pacote = base64.b64encode(gzip.compress(xml)).decode()
    return (
        f'<Envelope xmlns="{sefaz_dfe.SOAP}"><Body>'
        f'<nfeDistDFeInteresseResponse xmlns="{sefaz_dfe.SERVICO}"><nfeDistDFeInteresseResult>'
        f'<retDistDFeInt xmlns="{fiscal.NAMESPACE_NFE}"><cStat>138</cStat><loteDistDFeInt>'
        f'<docZip schema="{schema}">{pacote}</docZip></loteDistDFeInt></retDistDFeInt>'
        '</nfeDistDFeInteresseResult></nfeDistDFeInteresseResponse></Body></Envelope>'
    ).encode()


class TestDanfeRTC(unittest.TestCase):
    def test_valores_do_xml_e_aliquota_efetiva(self):
        chave, xml = xml_exemplo()
        doc = danfe_rtc.ler_nfe(xml)
        self.assertEqual(danfe_rtc.validar_chave(chave.lower()), chave)
        self.assertEqual(doc["emitente"]["documento"], "12ABC34501DE95")
        self.assertEqual(doc["crt"], "3")
        self.assertEqual(doc["total_danfe"], "R$ 103,47")
        self.assertEqual(doc["parcelas"], [])
        self.assertEqual(dict(doc["totais_icms"])["ICMS"], "R$ 10,00")
        self.assertEqual(dict(doc["totais_rtc"])["Imposto Seletivo"], "R$ 1,45")
        self.assertEqual(dict(doc["totais_rtc"])["IBS por retenção"], "R$ 0,01")
        item = dict(doc["itens"][0]["tributos_danfe"])
        self.assertEqual(item["Alíq. IBS UF"], "0,0000%")
        self.assertEqual(item["Alíq. específica IS"], "R$ 0,2500/L")
        self.assertEqual(item["BC IS"], "R$ 95,00")
        mono = dict(doc["itens"][1]["tributos_danfe"])
        self.assertEqual(mono["Alíq. IBS monofásico"], "R$ 0,002000/L")
        self.assertEqual(mono["Alíq. CBS monofásica"], "1,0000%")
        self.assertNotIn("Alíq. IBS UF", mono)

    def test_ausencia_de_rtc_preserva_total_legado_e_zeros_originais(self):
        _, xml = xml_exemplo()
        raiz = ET.fromstring(xml)
        ns = {"n": fiscal.NAMESPACE_NFE}
        total = raiz.find(".//n:total", ns)
        for filho in list(total)[1:]:
            total.remove(filho)
        doc = danfe_rtc.ler_nfe(ET.tostring(raiz))
        self.assertEqual(doc["total_danfe"], "R$ 101,00")
        self.assertEqual(doc["totais_rtc"], [])
        self.assertEqual(dict(doc["totais_icms"])["IPI"], "R$ 0,00")

    def test_rejeita_resumo_xml_invalido_e_chave_de_outro_protocolo(self):
        chave, xml = xml_exemplo()
        dv_errado = "0" if chave[-1] != "0" else "1"
        with self.assertRaisesRegex(ValueError, "dígito verificador"):
            danfe_rtc.validar_chave(chave[:-1] + dv_errado)
        with self.assertRaisesRegex(ValueError, "protocolo"):
            danfe_rtc.ler_nfe(xml.replace(f"<chNFe>{chave}".encode(), b"<chNFe>0"))
        with self.assertRaisesRegex(ValueError, "modelo 55"):
            danfe_rtc.ler_nfe(b"<resNFe/>")
        with self.assertRaisesRegex(ValueError, "DTD"):
            danfe_rtc.ler_nfe(b"<!DOCTYPE NFe><NFe/>")

    def test_chave_prioriza_xml_importado_e_preserva_fonte(self):
        chave, xml = xml_exemplo()
        docs, erros = fiscal.documentos_de_uploads([("nota.xml", xml)])
        self.assertEqual(erros, [])
        estado = {"documentos": docs}
        with patch.object(sefaz_dfe, "consultar_xml") as remoto:
            self.assertEqual(simulador_ui._xml_por_chave(estado, chave), xml)
            remoto.assert_not_called()

    def test_consulta_por_chave_sefaz_valida_xml_e_recusa_resumo(self):
        chave, xml = xml_exemplo()
        resposta = resposta_distribuicao(xml)
        config = dict(zip(sefaz_dfe.VARIAVEIS, ("cert.pem", "key.pem", "12345678909", "35")))
        with patch.dict(os.environ, config), patch.object(sefaz_dfe.Path, "is_file", return_value=True), \
             patch.object(sefaz_dfe.requests, "post") as post:
            retorno = post.return_value.__enter__.return_value
            retorno.status_code = 200
            retorno.iter_content.return_value = [resposta]
            self.assertEqual(sefaz_dfe.consultar_xml(chave), xml)
            self.assertEqual(post.call_args.args, (sefaz_dfe.URL_DISTRIBUICAO,))
            self.assertIn(chave.encode(), post.call_args.kwargs["data"])
            self.assertIn(b"consChNFe", post.call_args.kwargs["data"])
            self.assertEqual(post.call_args.kwargs["cert"], ("cert.pem", "key.pem"))
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            retorno.iter_content.return_value = [resposta_distribuicao(xml, "resNFe_v1.01.xsd")]
            with self.assertRaisesRegex(sefaz_dfe.ConsultaDFeError, "resumo"):
                sefaz_dfe.consultar_xml(chave)

    def test_danfe_pdf_usa_dados_da_nfe(self):
        _, xml = xml_exemplo()
        doc = danfe_rtc.ler_nfe(xml)
        doc["aviso_danfe"] = danfe_rtc.aviso_danfe(doc)
        self.assertEqual(doc["aviso_danfe"], "")
        self.assertTrue(fiscal.gerar_danfe_pdf(doc).startswith(b"%PDF-"))
