import unittest

import pandas as pd

import nota_fiscal


class NotaFiscalTestCase(unittest.TestCase):
    def test_calcula_ibs_e_cbs_por_fora_por_item(self):
        itens = pd.DataFrame([
            {
                "Descrição": "Produto A", "NCM": "12345678", "CFOP": "5102",
                "Qtd.": 2, "Un.": "UN", "Valor unitário": 100,
                "IBS (%)": 10, "CBS (%)": 5,
            },
            {
                "Descrição": "Produto B", "NCM": "87654321", "CFOP": "6102",
                "Qtd.": 1, "Un.": "UN", "Valor unitário": 50,
                "IBS (%)": 4, "CBS (%)": 2,
            },
        ])

        calculados, totais = nota_fiscal.calcular_itens_nota(itens)

        self.assertEqual(calculados["Valor produtos"].tolist(), [200.0, 50.0])
        self.assertEqual(calculados["Valor IBS"].tolist(), [20.0, 2.0])
        self.assertEqual(calculados["Valor CBS"].tolist(), [10.0, 1.0])
        self.assertEqual(totais, {
            "produtos": 250.0,
            "ibs": 22.0,
            "cbs": 11.0,
            "tributos": 33.0,
            "nota": 283.0,
        })

    def test_ignora_linha_sem_descricao_e_nao_aceita_valor_negativo(self):
        itens = pd.DataFrame([
            {"Descrição": "", "Qtd.": 1, "Valor unitário": 100, "IBS (%)": 10, "CBS (%)": 5},
            {"Descrição": "Válido", "Qtd.": -2, "Valor unitário": 100, "IBS (%)": 10, "CBS (%)": 5},
        ])

        calculados, totais = nota_fiscal.calcular_itens_nota(itens)

        self.assertEqual(len(calculados), 1)
        self.assertEqual(totais["nota"], 0.0)

    def test_preview_escapa_campos_livres(self):
        itens = pd.DataFrame([{
            "Descrição": "<script>alert(1)</script>", "NCM": "1", "CFOP": "5102",
            "Qtd.": 1.0, "Un.": "UN", "Valor unitário": 10.0,
            "IBS (%)": 1.0, "CBS (%)": 1.0,
        }])
        calculados, totais = nota_fiscal.calcular_itens_nota(itens)

        html = nota_fiscal.gerar_preview_nota_html(
            {"emitente_nome": "<img src=x onerror=alert(1)>", "emissao": "01/01/2027"},
            calculados,
            totais,
        )

        self.assertNotIn("<script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;img src=x", html)


if __name__ == "__main__":
    unittest.main()
