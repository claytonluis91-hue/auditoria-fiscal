"""Testes com dados fictícios gerados localmente."""
from datetime import date
from secrets import token_urlsafe
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .models import Item, Lote
from .services import LoteInvalido, documentos


def nota(numero=123):
    import simulador_fiscal as fiscal
    alfa, beta = fiscal.estado_inicial()["empresas"][:2]
    item = {
        "codigo": "A1", "descricao": "Produto de teste", "ncm": "39269090",
        "cfop": "5102", "cst": "000", "cClassTrib": "000001",
        "unidade": "UN", "quantidade": 1, "valor_unitario": 1000,
        "p_ibs_uf": .1, "p_ibs_mun": 0, "p_cbs": .9,
    }
    doc = fiscal.criar_documento(alfa, beta, item, numero=numero, emissao=date(2026, 11, 19))
    return fiscal.gerar_xml_rtc(doc)


def pacote(conteudo, quantidade=1):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as z:
        for n in range(quantidade):
            z.writestr(f"notas/arquivo{n}.xml", conteudo)
    return SimpleUploadedFile("amostra.zip", buffer.getvalue())


class PortalTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.senha = token_urlsafe(24)
        cls.usuario = get_user_model().objects.create_user("operador", password=cls.senha)
        cls.outro = get_user_model().objects.create_user("outro")

    def setUp(self):
        self.client.force_login(self.usuario)

    def enviar(self, *arquivos):
        return self.client.post(reverse("auditoria"), {"fluxo": "SAIDA", "arquivos": arquivos})

    def test_acesso(self):
        self.client.logout()
        for rota in ("dashboard", "consultas", "auditoria", "calendario"):
            self.assertRedirects(self.client.get(reverse(rota)), reverse("login") + "?next=" + reverse(rota))
        resp = self.client.post(reverse("login"), {"username": "operador", "password": self.senha})
        self.assertRedirects(resp, reverse("dashboard"))
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))

    def test_consultas(self):
        for tipo, q, campo in [("Artigo","7º-A","resultados"),("NCM","10063021","produto"),
                               ("CST","000","codigos"),("cClassTrib","200003","codigos"),
                               ("CFOP","5102","operacao")]:
            resp = self.client.get(reverse("consultas"), {"tipo": tipo, "q": q})
            self.assertTrue(resp.context[campo], tipo)
        self.assertTrue(self.client.get(reverse("calendario")).context["marcos"])

    @patch("requests.sessions.Session.request", side_effect=AssertionError("Conexão inesperada"))
    def test_importacao_relatorio_isolamento(self, chamada):
        resp = self.enviar(pacote(nota(), 2))
        self.assertEqual(resp.status_code, 302)
        lote = Lote.objects.get()
        self.assertEqual(lote.itens, 1)
        self.assertRedirects(resp, reverse("lote", args=[lote.pk]))
        pagina = self.client.get(resp.url, {"q":"39269090"})
        self.assertEqual(pagina.context["linhas"][0].classe, "000001")
        self.assertEqual(self.client.get(reverse("dashboard")).context["totais"]["notas"], 1)
        self.assertEqual(self.client.get(reverse("auditoria")).context["lotes"][0], lote)
        url = reverse("relatorio", args=[lote.pk])
        excluir = reverse("excluir_lote", args=[lote.pk])
        excel = self.client.get(url)
        self.assertIn("no-store", excel["Cache-Control"])
        planilha = load_workbook(BytesIO(excel.content), read_only=True)
        self.assertIn("Correções", planilha.sheetnames)
        self.assertIn("Excluídos", planilha.sheetnames)
        self.assertEqual(self.client.get(excluir).status_code, 405)
        convidado = Client()
        self.assertEqual(convidado.get(url).status_code, 302)
        convidado.force_login(self.outro)
        self.assertEqual(convidado.get(resp.url).status_code, 404)
        self.assertEqual(convidado.get(url).status_code, 404)
        self.assertEqual(convidado.post(excluir).status_code, 404)
        self.assertFalse(convidado.get(reverse("dashboard")).context["lotes"])
        self.assertRedirects(self.client.post(excluir), reverse("auditoria"))
        self.assertFalse(Item.objects.exists())
        self.assertFalse(Lote.objects.exists())
        chamada.assert_not_called()

    def test_xml_e_lote_invalido(self):
        self.assertEqual(self.enviar(SimpleUploadedFile("teste.xml", nota())).status_code, 302)
        self.assertEqual(self.enviar(pacote(nota()), SimpleUploadedFile("quebrado.xml", b"<x>")).status_code, 200)
        self.assertEqual(self.enviar(SimpleUploadedFile("falso.zip", b"X")).status_code, 200)
        self.assertEqual(Lote.objects.count(),1)

    def test_limites(self):
        with self.assertRaises(LoteInvalido):
            list(documentos([pacote(b"x", 251)]))
        with patch("painel.services.MB", 10):
            with self.assertRaises(LoteInvalido):
                list(documentos([SimpleUploadedFile("a.xml", b"x" * 51)]))
        with self.assertRaises(LoteInvalido):
            list(documentos([SimpleUploadedFile("a.xml", b"<x/>")] * 21))

        with patch("painel.services.MB", 1024):
            with self.assertRaises(LoteInvalido):
                from zipfile import ZIP_DEFLATED
                buffer = BytesIO()
                with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as z:
                    for n in range(11):
                        z.writestr(f"{n}.xml", b"x" * 5000)
                list(documentos([SimpleUploadedFile("limite.zip", buffer.getvalue())]))

    def test_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.usuario)
        self.assertEqual(client.post(reverse("auditoria"), {}).status_code, 403)

    def test_simulacao_datas(self):
        for dia,teste in (("2027-02-28",True),("2027-03-01",False)):
            resp=self.client.post(reverse("simulador"),{"emissao":dia,"quantidade":1,"unitario":"1000.00"})
            self.assertEqual(resp.context["teste"],teste)
            self.assertEqual(resp.context["valores"][-1][1],"R$ 1.000,00" if teste else "R$ 1.105,00")

    def test_danfe_temporario(self):
        resp=self.client.post(reverse("danfe"),{"documento":SimpleUploadedFile("teste.xml",nota())})
        self.assertTrue(resp.content.startswith(b"%PDF"))
        self.assertFalse(Lote.objects.exists())

    def test_sped_invalido_nao_persiste(self):
        resp=self.client.post(reverse("auditoria"), {"fluxo":"SAIDA","arquivos":pacote(nota()),
            "sped":SimpleUploadedFile("vazio.txt",b"sem registros")})
        self.assertEqual(resp.status_code,200)
        self.assertFalse(Lote.objects.exists())

    @patch("requests.sessions.Session.request", side_effect=AssertionError("Rede inesperada"))
    def test_lote_102_documentos_e_sped(self,chamada):
        from defusedxml.ElementTree import fromstring
        dados=BytesIO()
        sped=[]
        with ZipFile(dados,"w") as arquivo:
            for n in range(1,103):
                xml=nota(n)
                arquivo.writestr(f"nota{n}.xml",xml)
                chave=fromstring(xml).find(".//{*}infNFe").get("Id")[3:]
                sped.append(f"|C100|1|0|A|55|00|1|{n}|{chave}|19112026|")
                sped.append("|C170|1|A1||1|UN|1000,00|0|0|000|5102|0|0|0|0|0|")
        resp=self.client.post(reverse("auditoria"),{"fluxo":"SAIDA",
            "arquivos":SimpleUploadedFile("amostra.zip",dados.getvalue()),
            "sped":SimpleUploadedFile("sped.txt","\n".join(sped).encode())})
        self.assertEqual(resp.status_code,302)
        lote=Lote.objects.get()
        self.assertEqual((lote.notas,lote.itens),(102,102))
        excel=load_workbook(BytesIO(lote.planilha),read_only=True)
        self.assertIn("SPED por nota",excel.sheetnames)
        self.assertIn("SPED por item",excel.sheetnames)
        self.assertIn("Destaque e cobrança",excel.sheetnames)
        self.assertEqual(excel["Destaque e cobrança"].max_row,107)
        self.assertNotIn("Impacto por fornecedor",excel.sheetnames)
        chamada.assert_not_called()
