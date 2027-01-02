"""IT 2025.002 v1.80, aba cClass 2026-12-01, colunas C e B."""
from hashlib import sha256

import motor


def test_rotulos_por_classificacao():
    tabela = motor.carregar_json_regras().set_index("Código da Classificação Tributária")
    rotulos = tabela["Descrição da Situação Tributária"].sort_index()
    assert rotulos.index.is_unique and len(rotulos) == 182
    assert rotulos["010002"].endswith("operações setor financeiro")
    assert rotulos["011005"].endswith("reduzidas em 30%")
    assert rotulos["200003"] == rotulos["200014"] == "Alíquota zero"
    assert rotulos["200025"] == "Alíquota zero apenas CBS e reduzida em 60% para IBS"
    assert rotulos["200034"] == rotulos["200035"] == "Alíquota reduzida em 60%"
    for codigo, ibs, cbs in (("200025", "60", "100"), ("200034", "60", "60"), ("200035", "60", "60")):
        assert tabela.loc[codigo, "Código da Situação Tributária"] == "200"
        assert tabela.loc[codigo, "Percentual Redução IBS"] == ibs
        assert tabela.loc[codigo, "Percentual Redução CBS"] == cbs

    # Referência da planilha oficial, independente da ordenação física do JSON.
    linhas = "".join(f"{codigo};{texto}\n" for codigo, texto in rotulos.items())
    assert sha256(linhas.encode("utf8")).hexdigest() == "fa84d140fb00ce676c8076ab8e0f9a26a1336696a0c62d126df855ebb3c01542"
