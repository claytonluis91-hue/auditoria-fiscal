from unittest.mock import Mock, patch

import pytest

import motor


@pytest.fixture(autouse=True)
def limpar_cache():
    def limpar():
        motor.testar_dados_abertos_rtc.clear()
        motor.status_calculadora_local.clear()
        motor.conferir_amostra_local_rtc.clear()
    limpar()
    yield
    limpar()


def resposta(dados, status=200):
    r = Mock(status_code=status, headers={"Content-Type": "application/json"}, is_redirect=False)
    r.json.return_value = dados
    return r


def test_status_com_falha_de_atualizacao_ainda_reconhece_modulo():
    dados = {"versaoApp": "1.7.3", "versaoDb": "V0074"}
    with patch.object(motor.requests, "get", side_effect=[resposta({}, 500), resposta(dados)]) as get:
        assert motor.status_calculadora_local() == dados
        assert get.call_args.args[0] == "http://localhost:8080/api/calculadora/dados-abertos/versao"
        assert get.call_args.kwargs["allow_redirects"] is False


def test_status_nao_aceita_json_sem_versao():
    with patch.object(motor.requests, "get", return_value=resposta({"erro": "aguarde"})):
        assert not motor.status_calculadora_local()


def test_teste_publico_exige_retorno_do_exemplo_e_booleano():
    dados = {"ncm": "09024000", "cClassTrib": "000001", "dataOcorrenciaFatoGerador": "2026-01-01"}
    with patch.object(motor.requests, "get") as get:
        for valor, ativo in (("true", False), (False, True), (True, True)):
            motor.testar_dados_abertos_rtc.clear()
            get.return_value = resposta(dict(dados, valido=valor))
            assert motor.testar_dados_abertos_rtc() is ativo
            assert get.call_args.kwargs["params"] == dados
            assert get.call_args.kwargs["allow_redirects"] is False


def test_html_nao_confirma_vinculo_ou_calculo():
    html = resposta({})
    html.headers["Content-Type"] = "text/html"
    with patch.object(motor.requests, "get", return_value=html) as get:
        assert not motor.testar_dados_abertos_rtc()
        assert not motor.testar_dados_abertos_rtc()
        assert get.call_count == 1
    with patch.object(motor.requests, "post", return_value=html) as post:
        ret = motor.simular_calculadora_rtc("09024000", "5102", 100, motor.URL_API_RTC_LOCAL)
        assert "indisponível" in ret["Status_API"]
        assert post.call_args.kwargs["allow_redirects"] is False
    html.json.assert_not_called()


@pytest.mark.parametrize("cbs,aceitar", [(0.90, True), (11.20, False), (None, False)])
def test_calculo_controle_local(cbs, aceitar):
    dados = {"objetos": [{"nObj": 1, "tribCalc": {"IBSCBS": {
        "cClassTrib": "000001", "gIBSCBS": {"vIBS": 0.10, "gCBS": {"vCBS": cbs}}}}}]}
    with patch.object(motor.requests, "post", return_value=resposta(dados)) as post:
        assert motor.conferir_amostra_local_rtc("V0074") is aceitar
        assert post.call_args.args == (motor.URL_API_RTC_LOCAL,)
        assert post.call_args.kwargs["allow_redirects"] is False
        assert post.call_args.kwargs["json"]["dataHoraEmissao"].startswith("2026-12-10")
