import asyncio
import sqlite3
import tempfile
from pathlib import Path
from datetime import date
from decimal import Decimal
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pandas as pd

import motor
import rtc_validacao
import simulador_fiscal as fiscal


class VigenciaRTC(unittest.TestCase):
    def test_fases_e_totais_por_ambiente(self):
        for antes, depois, fase in (
            ("2026-12-13", "2026-12-14", 1),
            ("2027-03-21", "2027-03-22", 2),
            ("2027-04-25", "2027-04-26", 3),
        ):
            self.assertEqual(rtc_validacao.fase_producao(antes), fase - 1)
            self.assertEqual(rtc_validacao.fase_producao(depois), fase)
        inf = ET.fromstring(
            '<infNFe xmlns="http://www.portalfiscal.inf.br/nfe"><total><IBSCBSTot/></total></infNFe>'
        )
        itens = [{"XML_vItem": Decimal("10")}]
        self.assertEqual(rtc_validacao.conferir_documento(inf, itens, "2027-04-25", "55", "1"), ())
        self.assertIn("W60-05", rtc_validacao.conferir_documento(inf, itens, "2027-04-26", "55", "1")[0])
        self.assertIn("W60-05", rtc_validacao.conferir_documento(inf, itens, "2027-03-29", "65", "2")[0])

    def test_xsd_pacote_oficial_rejeita_nfe_sem_campos_obrigatorios(self):
        raiz = ET.fromstring('<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><infNFe/></NFe>')
        historico, erro_historico = rtc_validacao.conferir_schema_nfe(raiz, "2026-12-13", "55", "1")
        self.assertEqual(historico, "Inválido no XSD 010f v1.04")
        self.assertTrue(erro_historico)
        homologacao, _ = rtc_validacao.conferir_schema_nfe(
            raiz, "2026-11-20", "65", "2", pacote="010h-v1.03",
        )
        self.assertEqual(homologacao, "Inválido no XSD 010h v1.03 (seleção manual)")
        self.assertIsNone(rtc_validacao.selecionar_xsd("2026-11-15", "1"))
        self.assertIsNone(rtc_validacao.selecionar_xsd("2026-12-14", "2"))
        for pacote in rtc_validacao.PACOTES_XSD:
            self.assertIsNotNone(rtc_validacao.schema_nfe(pacote))
        status, erro = rtc_validacao.conferir_schema_nfe(raiz, "2026-12-14", "55", "1")
        self.assertEqual(status, "Inválido no XSD 010i v1.02")
        self.assertTrue(erro)

    def test_zero_explicito_e_ausencia_tem_resultados_distintos(self):
        self.assertEqual(rtc_validacao.comparar_valor("0", "0", Decimal(".01")), ("OK", Decimal("0")))
        self.assertEqual(rtc_validacao.comparar_valor(None, "0", Decimal(".01")), ("Não comparado", None))
        self.assertEqual(motor.verificar_obrigatoriedade_ibs_cbs("2027-01-01", "200003", 0, 0, grupo=True),
                         "✅ Grupo IBS/CBS informado")

    def test_datas_historicas_dividem_requisicao_e_preservam_indices(self):
        datas = ("2026-12-10T09:00:00-03:00", "2027-01-04T09:00:00-03:00", "2026-12-10T09:00:00-03:00")
        itens = [{"ncm": "10063021", "cfop": "5102", "valor": 10, "dataHoraEmissao": d} for d in datas]

        def responder(_url, *, json, **_):
            from unittest.mock import Mock
            resposta = Mock()
            codigo = "200003" if json["dataHoraEmissao"] == datas[0] else "000001"
            resposta.json.return_value = {"itens": [
                {"numero": item["numero"], "cClassTrib": codigo, "tributacaoRegular": {"valorIbs": 0, "valorCbs": 0}}
                for item in json["itens"]
            ]}
            return resposta

        with patch.object(motor.requests, "post", side_effect=responder) as post:
            resultado = asyncio.run(motor.simular_calculadora_rtc_lote(itens, motor.URL_API_RTC_LOCAL))
        self.assertEqual(post.call_count, 2)
        self.assertEqual([item["cClassTrib_API"] for item in resultado], ["200003", "000001", "200003"])

    def test_cache_isola_vigencia_destino_e_base_do_xml(self):
        datas = ["2026-12-10T09:00:00-03:00", "2027-01-04T09:00:00-03:00"]
        dados = pd.DataFrame([
            {"NCM": "10063021", "CFOP": "5102", "Valor": 10, "dhEmi": dia,
             "CRT XML": "3", "Modelo DF-e": "55", "Município IBS informado": "3550308",
             "XML_vBC_RTC": Decimal("8")}
            for dia in datas
        ])

        async def responder(itens, _url, _municipio, _uf):
            self.assertEqual([item["dataHoraEmissao"] for item in itens], datas)
            self.assertTrue(all(item["municipio"] == 3550308 and item["uf"] == "SP" for item in itens))
            self.assertTrue(all(item["valor"] == 8 for item in itens))
            return [
                {"cClassTrib_API": "000001", "vIBS_API": ibs, "vCBS_API": 0.9, "Status_API": "✅ Sucesso"}
                for ibs in (0.1, 0.2)
            ]

        conexao = sqlite3.connect
        tabela = motor.carregar_json_regras()
        argumentos = (motor.carregar_base_legal(), tabela, pd.DataFrame(), 0.001, 0.009, "3", 4314902, "RS")
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            sqlite3, "connect", side_effect=lambda _: conexao(Path(tmp) / "cache.db"),
        ), patch.object(motor, "simular_calculadora_rtc_lote", side_effect=responder) as rtc:
            inicial = motor.classificar_itens_lote(dados, *argumentos)
            repetido = motor.classificar_itens_lote(dados.iloc[::-1], *argumentos)
            self.assertEqual(rtc.call_count, 1)
        self.assertEqual(inicial["vIBS"].tolist(), [0.1, 0.2])
        self.assertEqual(repetido["vIBS"].tolist(), [0.2, 0.1])

    def test_anexo_viii_filtro_descricao_para_codigo_compartilhado(self):
        mapa = motor.carregar_base_legal()
        self.assertNotIn("3306", mapa)
        self.assertEqual(mapa["33061000"], "ANEXO VIII")
        args = (mapa, motor.carregar_json_regras(), pd.DataFrame(), 0.001, 0.009, "3")
        base = {"NCM": "38089419", "CFOP": "5102", "Valor": 100.0}
        self.assertEqual(motor.classificar_item({**base, "Produto": "Água sanitária"}, *args)[0], "200035")
        self.assertEqual(motor.classificar_item({**base, "Produto": "Outro desinfetante"}, *args)[0], "000001")

    def test_anexos_alimentares_preservam_excecoes_e_requisitos(self):
        dados = (motor.carregar_base_legal(), motor.carregar_json_regras(), pd.DataFrame(), 0.001, 0.009, "3")
        for ncm, nome, esperado in (
            ("19021900", "Massa alimentícia", "200003"),
            ("19022000", "Massa recheada", "200034"),
            ("02074300", "Foie gras", "000001"),
            ("03021400", "Salmão", "000001"),
            ("07095900", "Cogumelos", "000001"),
            ("08029000", "Castanha", "000001"),
            ("21069090", "Mistura alimentar", "000001"),
            ("21069090", "Fórmula infantil", "200003"),
        ):
            with self.subTest(ncm=ncm, nome=nome):
                self.assertEqual(motor.classificar_item({
                    "NCM": ncm, "Produto": nome, "Valor": 100, "CFOP": "5102",
                }, *dados)[0], esperado)

    def test_credito_importado_parcial_na_competencia_da_conciliacao(self):
        estado = fiscal.estado_inicial()
        emitente, destinatario = estado["empresas"][:2]
        simulada = fiscal.criar_documento(
            emitente, destinatario, {"quantidade": 1, "valor_unitario": 1000, "p_ibs_uf": 0.1, "p_cbs": 0.9},
            emissao=date(2026, 12, 10),
        )
        xml = fiscal.gerar_xml_rtc(simulada).replace(b"</ide>", b"<splitPayment>1</splitPayment></ide>")
        doc = fiscal.parse_xml_documento(xml, "nota.xml")
        self.assertEqual(doc["id"], fiscal.parse_xml_documento(xml, "outro-nome.xml")["id"])
        estado["documentos"].append(doc)
        estado["regra_transitoria"] = True
        self.assertEqual(fiscal.apuracao(estado, destinatario["cnpj"], "12/2026")["creditos_ibs"], 0)
        dados = dict(referencia="REC-1", data_evento=date(2027, 1, 5), modalidade="split", ibs=0.40, cbs=3)
        fiscal.registrar_extincao_conciliada(estado, doc["id"], **dados)
        self.assertEqual(doc["status_credito"], "Parcial")
        self.assertEqual(fiscal.apuracao(estado, destinatario["cnpj"], "12/2026")["creditos_ibs"], 0)
        apurado = fiscal.apuracao(estado, destinatario["cnpj"], "01/2027")
        self.assertEqual(apurado["creditos_ibs"], 0.4)
        self.assertEqual(apurado["creditos_cbs"], 3)
        with self.assertRaisesRegex(ValueError, "já foi conciliada"):
            fiscal.registrar_extincao_conciliada(estado, doc["id"], **dados)


class TestContratoCalculadoraRTC(unittest.TestCase):
    def test_roc_usa_tributos_devidos_em_vez_da_tributacao_regular(self):
        resposta = {
            "objetos": [{
                "nObj": 1,
                "tribCalc": {"IBSCBS": {
                    "CST": "550",
                    "cClassTrib": "550020",
                    "gIBSCBS": {
                        "vIBS": "0.00", "gCBS": {"vCBS": "0.00"},
                        "gTribRegular": {"vTribRegIBSUF": "1.20", "vTribRegCBS": "201.06"},
                    },
                }},
            }, {
                "nObj": 2,
                "tribCalc": {"IBSCBS": {
                    "CST": "000", "cClassTrib": "000001",
                    "gIBSCBS": {"vIBS": "0.10", "gCBS": {"vCBS": "0.90"}},
                }},
            }],
        }
        self.assertEqual(list(motor.interpretar_resposta_rtc(resposta)), [
            (1, "550020", 0.0, 0.0), (2, "000001", 0.10, 0.90),
        ])


    def test_api_online_2027_exige_aliquotas_independentes_do_xml(self):
        item = {"ncm": "85171300", "valor": 100, "dataHoraEmissao": "2027-01-04T12:00:00-03:00"}
        taxas = {"cbs": 8.8, "ibsEstadual": 0.05, "ibsMunicipal": 0.05}
        with patch.object(motor.requests, "post") as post:
            post.return_value.json.return_value = {"objetos": []}
            resultados = asyncio.run(motor.simular_calculadora_rtc_lote([
                item, {**item, "aliquotasNominais": taxas},
            ]))
        self.assertIn("exige as alíquotas nominais", resultados[0]["Status_API"])
        self.assertEqual(post.call_count, 1)
        envio = post.call_args.kwargs["json"]
        self.assertEqual(envio["dhFatoGerador"], item["dataHoraEmissao"])
        self.assertEqual(envio["itens"][0]["aliquotasNominais"], taxas)

    def test_estimativa_local_dispensa_api_e_cache_em_disco(self):
        dados = pd.DataFrame([{"NCM": "85171300", "CFOP": "5102", "Valor": 100.0}])
        with patch.object(motor, "inicializar_cache_db") as cache, patch.object(motor.requests, "post") as post:
            resultado = motor.classificar_itens_lote(
                dados, {}, motor.carregar_json_regras(), pd.DataFrame(),
                0.001, 0.009, "3", 4314902, "RS", None,
            )
        cache.assert_not_called()
        post.assert_not_called()
        self.assertEqual(resultado.loc[0, "Fonte Classificação"], "Offline (JSON Local)")


    def test_aliquotas_nominais_rejeitam_sobreposicao_e_aceitam_zero_explicito(self):
        linha = {
            "municipio": "3550308", "inicio": "2027-01-01", "fim": "2027-03-31",
            "cbs": "8.8", "ibs_estadual": "0.05", "ibs_municipal": "0", "referencia": "Fonte de teste",
        }
        with self.assertRaisesRegex(ValueError, "sobrepostos"):
            motor.carregar_aliquotas_nominais_rtc([linha, {**linha, "inicio": "2027-02-01"}])
        regra, = motor.carregar_aliquotas_nominais_rtc([linha])
        self.assertEqual(regra.para_api(), {"cbs": 8.8, "ibsEstadual": 0.05, "ibsMunicipal": 0})
        with self.assertRaisesRegex(ValueError, "três percentuais"):
            motor.carregar_aliquotas_nominais_rtc([{**linha, "ibs_municipal": None}])
        with self.assertRaisesRegex(ValueError, "referência"):
            motor.carregar_aliquotas_nominais_rtc([{**linha, "referencia": " "}])

    def test_lote_cruza_aliquotas_por_vigencia_e_destino_e_isola_cache(self):
        primeira = {
            "municipio": "3550308", "inicio": "2027-01-01", "fim": "2027-02-28",
            "cbs": 8.8, "ibs_estadual": 0.05, "ibs_municipal": 0.05, "referencia": "Tabela teste A",
        }
        segunda = {**primeira, "inicio": "2027-03-01", "fim": "2027-05-31",
                   "cbs": 9.1, "referencia": "Tabela teste B"}
        regras = motor.carregar_aliquotas_nominais_rtc([primeira, segunda])
        dados = pd.DataFrame([
            {"NCM": "85171300", "CFOP": "5102", "Valor": 100.0, "dhEmi": dia,
             "CRT XML": "3", "Modelo DF-e": "55", "Município IBS informado": municipio,
             "XML_vBC_RTC": Decimal("100"), "XML_pCBS": Decimal("70")}
            for dia, municipio in (
                ("2026-12-10", "3550308"), ("2027-02-28", "3550308"),
                ("2027-03-01", "3550308"), ("2027-03-01", "4314902"),
            )
        ])

        async def responder(itens, *_):
            return [
                {"cClassTrib_API": item["cClassTrib"], "vIBS_API": 0.1,
                 "vCBS_API": item.get("aliquotasNominais", {}).get("cbs", 0.90), "Status_API": "✅ Sucesso"}
                for item in itens
            ]

        conexao = sqlite3.connect
        argumentos = ({}, motor.carregar_json_regras(), pd.DataFrame(), 0.001, 0.009, "3", 4314902, "RS")
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            sqlite3, "connect", side_effect=lambda _: conexao(Path(tmp) / "cache.db"),
        ), patch.object(motor, "simular_calculadora_rtc_lote", side_effect=responder) as rtc:
            inicial = motor.classificar_itens_lote(dados, *argumentos, aliquotas_nominais=regras)
            enviados = rtc.call_args.args[0]
            self.assertNotIn("aliquotasNominais", enviados[0])
            self.assertEqual([item["aliquotasNominais"]["cbs"] for item in enviados[1:]], [8.8, 9.1])
            self.assertEqual([item["municipio"] for item in enviados], [3550308] * 3)
            motor.classificar_itens_lote(dados, *argumentos, aliquotas_nominais=regras)
            self.assertEqual(rtc.call_count, 1)
            alteradas = motor.carregar_aliquotas_nominais_rtc([primeira, {**segunda, "cbs": 9.2}])
            revisado = motor.classificar_itens_lote(dados, *argumentos, aliquotas_nominais=alteradas)
            self.assertEqual(rtc.call_count, 2)
            self.assertEqual(len(rtc.call_args.args[0]), 1)
        self.assertEqual(inicial["vCBS"].tolist()[:3], [0.90, 8.8, 9.1])
        self.assertEqual(revisado.loc[2, "vCBS"], 9.2)
        self.assertEqual(revisado.loc[2, "Referência das alíquotas nominais"], "Tabela teste B")
        self.assertIn("Sem alíquotas nominais", revisado.loc[3, "Situação da consulta RTC"])


    def test_vinculo_ncm_consulta_data_enquadramento_e_deduplica_itens(self):
        linhas = pd.DataFrame([
            {"NCM": "8517.13.00", "XML_cClass": "200003", "dhEmi": "2026-12-10T12:00:00-03:00"},
            {"NCM": "10063021", "XML_cClass": "200003", "dhEmi": "2026-12-10"},
            {"NCM": "85171300", "XML_cClass": "200003", "dhEmi": "2026-12-10"},
            {"NCM": "85171300", "XML_cClass": None},
        ])

        def responder(url, *, params, **_):
            self.assertTrue(url.endswith("/classificacoes-tributarias/ncm-aplicavel"))
            self.assertEqual(params["dataOcorrenciaFatoGerador"], "2026-12-10")
            from unittest.mock import Mock
            resposta = Mock()
            resposta.json.return_value = {**params, "valido": params["ncm"] == "10063021"}
            return resposta

        motor.consultar_vinculo_ncm_rtc.clear()
        try:
            with patch.object(motor.requests, "get", side_effect=responder) as get:
                self.assertEqual(
                    motor.conferir_vinculos_ncm_rtc(linhas, motor.URL_API_RTC_LOCAL, "V0074"),
                    ["Incompatível", "Compatível", "Incompatível", "Dados insuficientes"],
                )
                self.assertEqual(motor.conferir_vinculos_ncm_rtc(linhas, None), ["Sem consulta"] * 4)
            self.assertEqual(get.call_count, 2)
        finally:
            motor.consultar_vinculo_ncm_rtc.clear()


    def test_anexos_condicionais_exigem_conferencia_sem_alterar_tributacao(self):
        for ncm, anexo in (("90183119", "IV"), ("84433222", "V"), ("29362921", "VI"),
                           ("90181300", "XII"), ("87131000", "XIII")):
            with self.subTest(ncm=ncm):
                self.assertIn(f"Anexo {anexo}.", motor.condicoes_legais_rtc(ncm))
        self.assertNotIn("Anexo XII.", motor.condicoes_legais_rtc("90221991"))
        self.assertIn("LC 227", motor.condicoes_legais_rtc("30049069"))
        dados = pd.DataFrame([{"NCM": "87131000", "CFOP": "5102", "Valor": 100.0}])
        resultado = motor.classificar_itens_lote(
            dados, motor.carregar_base_legal(), motor.carregar_json_regras(), pd.DataFrame(),
            0.001, 0.009, "3", 4314902, "RS", None,
        )
        self.assertIn("Anexo XIII.", resultado.loc[0, "Condições legais a conferir"])
        self.assertEqual(resultado.loc[0, "cClassTrib"], "000001")
