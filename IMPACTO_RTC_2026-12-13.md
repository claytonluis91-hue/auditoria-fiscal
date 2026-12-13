# Impactos no Auditor de IBS e CBS | 13/12/2026

Escopo de NF-e modelo 55. As datas abaixo são de produção conforme as versões examinadas. Confira novas versões no [portal da SVRS](https://dfe-portal.svrs.rs.gov.br/NFe/Documentos) antes de atualizar o emissor. Autorização, validade estrutural e enquadramento fiscal são verificações distintas.

## O que testar no emissor

| Produção | Arquivo e valores | Caso de teste |
| --- | --- | --- |
| 09/12/2026 | UB122-12 restringe o crédito presumido informado pela própria NF-e. | Conferir na tabela cCredPres a forma de apropriação dos códigos 01, 02, 03, 08, 09 e 12. Evitar excluir créditos da apuração com base apenas nessa regra de preenchimento. |
| 14/12/2026 | Pacote 010i v1.02 e primeira fase da [NT 2025.002 v1.61](https://dfe-portal.svrs.rs.gov.br/NFE/DownloadArquivoEstatico/?sistema=NFE&tipoArquivo=3&nomeArquivo=NT_2025.002_v1.61_RTC_NF-e_IBS_CBS_IS.pdf). UB35-10, UB54-10 e UB67-10 afetam os valores por tributo. | Testar redução, diferimento, devolução e compra governamental separadamente. A UB12-10 não tem data geral de produção definida nesta versão. |
| 14/12/2026 | A [NT 2026.008 v1.02](https://dfe-portal.svrs.rs.gov.br/NFE/DownloadArquivoEstatico/?sistema=NFE&tipoArquivo=3&nomeArquivo=NT_2026.008_v1.02_RTC_ValorLiquido.pdf) acrescenta verificações de valores líquidos. | Na emissão normal, testar vProdLiq contra qCom × vUnComLiq quando informados, com tolerância de R$ 0,01. Conferir presença e soma de vProdLiqTot quando houver valores líquidos nos itens. Não substituir vBC por vProdLiq. |
| 14/12/2026 | [NT 2026.005 v1.01](https://dfe-portal.svrs.rs.gov.br/NFE/DownloadArquivoEstatico/?sistema=NFE&tipoArquivo=3&nomeArquivo=NT_2026.005_v1.01_RTC_SimplesNacional.pdf) e [NT 2026.006 v1.02](https://dfe-portal.svrs.rs.gov.br/NFE/DownloadArquivoEstatico/?sistema=NFE&tipoArquivo=3&nomeArquivo=NT_2026.006_v1.02_RTC_VinculacaoPagamento.pdf) alteram o leiaute. | Conferir emit/tpRegimeIBSCBS com o cadastro e gPgtoVinc com a conciliação. A leitura desses campos pelo auditor não confirma o regime efetivo nem a liquidação. |
| 18/01 e 05/04/2027 | A [NT 2026.011 v1.00](https://dfe-portal.svrs.rs.gov.br/NFE/DownloadArquivoEstatico/?sistema=NFE&tipoArquivo=3&nomeArquivo=NT_2026.011.v_1_0%20_Eventos_RTC.pdf) introduz eventos em etapas. | Guardar os XMLs de eventos vinculados à chave. O auditor não transmite eventos. |
| 01/03/2027 | NB01-30, antecipação de pagamento na NT 2026.008. | Testar a presença de informações de ICMS previsto nas hipóteses abrangidas. |
| 22/03/2027 | Segunda fase da NT 2025.002, grupo gRedBC. | Testar vRedBCIBS e vRedBCCBS diferentes entre si e conferir cada um contra a base. |
| 26/04/2027 | Terceira fase da NT 2025.002. VB01-05 e W60-05 exigem totais nas hipóteses indicadas. W60-10 verifica a soma. | Em homologação a partir de 29/03, testar vItem nos itens com gIBSCBS e vNFTot nos documentos com IBSCBSTot. Comparar a soma dos itens com o total. |

A aba **Prévia 2027** testa a presença desses dois campos. A composição futura de vItem (VB01-10 e VB01-20) depende de cronograma próprio. Evitar somar o IBS e a CBS novamente a valores que já os incluam. Nunca editar XML autorizado para simular um leiaute futuro.

## Como conferir os valores

No grupo regular, calcular separadamente IBS estadual, IBS municipal e CBS. Deduzir da base a redução monetária correspondente ao tributo, aplicar a alíquota nominal ou efetiva cabível e descontar diferimento e devolução. Na conferência da alíquota efetiva, combinar multiplicativamente os fatores de redução aplicáveis. Verificar o enquadramento mesmo quando a conta fechar. Conferir CST e cClassTrib pelo [IT 2025.002 v1.71 e tabelas vigentes](https://dfe-portal.svrs.rs.gov.br/NFe/Documentos) e pela data da operação.

Exemplo para base de R$ 1.000,00 no regime regular, sem benefícios, diferimento ou devolução, conforme os arts. 343, 344, 346 e 347 da [LC 214 atualizada](https://www2.camara.leg.br/legin/fed/leicom/2025/leicomplementar-214-16-janeiro-2025-796905-normaatualizada-pl.html) e a [Resolução do Senado 61/2026](https://legis.senado.leg.br/norma/44612226/publicacao/44616287).

| Ano | IBS estadual | IBS municipal | CBS | Soma nominal |
| --- | ---: | ---: | ---: | ---: |
| 2026 | R$ 1,00 | R$ 0,00 | R$ 9,00 | R$ 10,00 |
| 2027 | R$ 0,50 | R$ 0,50 | R$ 104,00 | R$ 105,00 |

Em 2027, a referência da CBS de 10,5% sofre redução de 0,1 ponto percentual no cenário padrão. Verificar em separado regimes específicos e compras governamentais abrangidas pelo art. 472 e pelo art. 2º da resolução. O exemplo não estima saldo a recolher, variação de preço ou carga total da empresa.

## Uso no portal

Em **Consultas fiscais → Reforma Tributária Explicada**, pesquisar o artigo, tema ou código. O índice contém o início dos dispositivos e fichas explicativas selecionadas. Os vínculos sugerem leituras para a revisão. Confirmar no texto integral as condições, exceções e vigência. Em **Auditoria XML → Divergências**, consultar a regra do item. No Excel, separar correções, revisão fiscal, consultas pendentes e preparação para 2027.
