"""Controles de integridade das referências fiscais conferidas em 01/01/2027."""
import motor


def test_redutor_bc_cst_it_180():
    tabela = motor.carregar_json_regras()
    assert len(tabela) == 182
    codigos = tabela["Código da Classificação Tributária"]
    assert set(codigos[tabela["Redução BC CST"] == "Sim"]) == {"222001"}
    assert set(codigos[tabela["Redução BC CST"] == "Não"]) == set(codigos) - {"222001"}
    assert set(codigos[tabela["Código da Situação Tributária"] == "620"]) == {
        f"62000{i}" for i in range(1, 8)
    }


def test_descricao_tipi_sem_comentario_editorial():
    linha = motor.carregar_tipi().loc["39206300"]
    assert linha["Descricao_TIPI"] == "--De poliésteres não saturados"
    assert linha["Alíquota (%)"] == "9,75"
