# Nascel Auditor Fiscal V4

## Fluxo principal

- **Início** mostra atalhos, calendário e publicações da SVRS. A consulta opcional de publicações não troca arquivos fiscais automaticamente.
- **Auditoria XML** recebe compras e vendas em XML ou ZIP e SPED opcional. Use o campo de compras para o ranking por emitente. Os parâmetros, o destino e a integração RTC ficam na barra lateral. Para habilitar a validação NCM × cClassTrib, escolha a Calculadora local ou a API da Receita e marque a opção avançada. O modo local não confirma esse vínculo.
- **Consultas fiscais** agrupa o consultor individual e em lote, CBS e IPI 2027 e a verificação de vínculos. No cadastro CSV ou XLSX, use CFOP, NCM, CST e cClassTrib como texto, preservando zeros à esquerda. O CST é de IBS/CBS. A data e o modelo selecionados valem para o arquivo todo.
- **Visualizador DANFE** exibe os documentos sem alterar a auditoria.
- **Configurações** mostra a conferência de bases e as ferramentas adicionais. Use Limpar sessão antes de trocar de empresa.

### Controles e limites

Os 619 CFOP da tabela 2.10 e os 182 registros cClassTrib do IT 2025.002 v1.80 foram extraídos do [Portal Nacional da NF-e](https://www.nfe.fazenda.gov.br/portal/listaConteudo.aspx?tipoConteudo=%2FNJarYc9nus%3D) em `referencia_nfe.json`. A verificação confere os campos de CST, vigência, reduções, NF-e e NFC-e contra o JSON de trabalho. Ao atualizar as referências, confira as versões, os testes e o relatório em Configurações.

Em 12/12/2026 foram simuladas as 10.516 NCM completas da TIPI do projeto com CFOP 5102 e a descrição da tabela. Os 502 pares que receberam estimativa de benefício nos anexos I, VII, VIII e XV foram consultados no endpoint ncm-aplicavel da [Calculadora da Receita](https://consumo.tributos.gov.br/servico/calcular-tributos-consumo/api/swagger-ui/index.html). Todos foram compatíveis naquela data. O histórico em `vinculos_rtc_20261212.csv` não é usado para decidir outras operações. As NCM 9021.90.89 e 2827.39.98 dos anexos condicionais IV e VI requerem revisão por ausência na TIPI local. Não houve substituição presumida.

A consulta oficial recebe NCM, classificação e data. O CFOP não determina sozinho o tratamento. Divergências de CST, modelo, vigência, sentido ou resposta negativa do RTC são destacadas. Uma divergência entre estimativa e XML exige revisão. Apenas itens com cálculo comparável, XSD validado, aplicabilidade confirmada e sem achados entram no numerador do índice. Eventos processados de cancelamento são cruzados por chave e ambiente. As assinaturas e o status em tempo real na SEFAZ não são verificados. Duplicatas são identificadas dentro de cada fluxo por chave, ambiente e item. Versões com dados fiscais conflitantes são separadas. Confira eventuais falhas de leitura antes de usar os totais.

A auditoria classifica em lotes de 500 itens e mantém resultados na memória da sessão. O cruzamento SPED compara chaves e valores e usa NUM_ITEM do C170 para conferir itens, NCM e CFOP de saída. Diferenças de numeração e de detalhamento exigem revisão. Os relatórios são gerados sob demanda.

## Simulador integrado RTC

Abra **Configurações → Ferramentas adicionais → Simulador DF-e & Apuração**. O espaço de trabalho inclui:

- três empresas de exemplo e cenário integrado carregável com um clique;
- emissor didático com preset 2026 (IBS UF 0,10%, IBS municipal 0% e CBS 0,90%);
- XML com grupos `IBSCBS`, `IBSCBSTot` e `vNFTot`, espelho visual e DANFE PDF com Code-128;
- pré-validação de XMLs/ZIP antes da carga, identificação do CNPJ titular e classificação entrada/saída;
- créditos `A Apropriar`/`Disponível`, RAD, split payment, pagamento do fornecedor e compensação;
- regra transitória, conciliação no mês seguinte, ajustes manuais/CSV e log cronológico.

Todos os documentos gerados são **simulações sem valor fiscal**. O aplicativo não assina, transmite ou solicita autorização à SEFAZ e não substitui validação no schema oficial vigente.

## Execução local

No Windows, abra `iniciar.bat`. O lançador usa o uv quando disponível e recorre ao ambiente virtual local nos demais casos. Ele executa os testes antes de abrir o servidor. Para testar sem iniciar a interface, use `iniciar.bat --test-only`. A porta padrão é 8501 e pode ser definida por `CCLASS_PORT`. Defina `CCLASS_NO_PAUSE=1` para evitar pausas.

Para iniciar manualmente:

1. Crie e ative um ambiente virtual.
2. Instale as dependências com `pip install -r requirements.txt`.
3. Execute `streamlit run app.py`.

## Calculadora RTC

A auditoria abre com **Estimativa local**. Para integrar o cálculo, execute a Calculadora oficial e o Streamlit na mesma máquina e selecione **Destino e integração RTC → Calculadora oficial local**. O servidor consulta o módulo em http://localhost:8080/api. O Streamlit Cloud não acessa o computador do usuário. A Receita orienta o uso do módulo offline e não oferece API pública hospedada para cálculo remoto ([manual, p. 21](https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/manuais/reforma-tributaria-do-consumo/manual-plataforma-cbs-21-maio-2026-07h40.pdf#page=21)).

Em **Consultas fiscais → Vínculos fiscais**, a opção **Dados abertos da Receita** testa o serviço de aplicabilidade com um exemplo público por até um minuto de cache. Uma resposta inválida mantém a análise local e a confirmação pendente. A consulta de NCM, cClassTrib e data é independente do cálculo financeiro. Não há envio automático ao piloto.

A cópia local do pacote usa o Regime Geral 1.7.3-a286b4b3 e a base V0074, publicados em 26/11/2026. Como a versão não distingue todos os bancos de teste, o portal verifica uma operação sintética de regime regular em 10/12/2026 sobre R$ 100,00 antes de habilitar o módulo local. Esse controle detecta divergências de cálculo e não autentica a origem do pacote. O seletor mostra a versão do banco da instância em execução e sinaliza quando a Calculadora informa uma atualização disponível.

O relatório registra o CST/cClassTrib enviado e a origem desse código. A Calculadora apura valores para o código informado. O enquadramento legal pode exigir validação da operação e da documentação. A Calculadora oficial atual exige alíquotas nominais separadas de CBS, IBS estadual e IBS municipal para fatos geradores a partir de 2027. No modo local ou com a Calculadora, cadastre os três percentuais e a referência normativa em **Alíquotas nominais do RTC a partir de 2027**. Cada cadastro vale para um município e um intervalo de datas. O cálculo usa cMunFGIBS quando informado ou o destino configurado. O relatório mostra os percentuais, a vigência e a referência usada. Os cadastros permanecem na sessão. A vigência cadastrada prevalece sobre o cenário personalizado. Para documentos a partir de 2027 sem cadastro aplicável, a referência de teste deixa a projeção pendente. O cenário personalizado permite simular taxas alternativas. A estimativa local usa o IBS agregado e a CBS informada. Confira o art. 344 e as exceções do art. 347 da [LC 214](https://planalto.gov.br/ccivil_03/leis/lcp/lcp214compilado.htm).

### Obrigações e transição em 2027

O calendário resume o [Ato 30](https://www.in.gov.br/en/web/dou/-/ato-conjunto-rfb/cgibs-n-30-de-30-de-dezembro-de-2026-753415551) e distingue a inscrição de pessoas físicas abrangidas no CNPJ em 01/03 dos demais prazos acessórios. Na revisão de XML, a opção confirmada do Simples em janeiro e fevereiro recebe orientação sobre a [Resolução CGSN 200](https://www.in.gov.br/en/web/dou/-/resolucao-cgsn-n-200-de-28-de-dezembro-de-2026-753087811). Para itens com grupo monofásico e unidade comercial em litros, confira o produto e a etapa da cadeia conforme o [Ato 31](https://cgibs.gov.br/upload/arquivos/202612/31111005-ato-conjunto-rfb-cgibs-31-30-12-261231-110524.pdf). A orientação é condicional e preserva os valores e o resultado da auditoria. A conversão depende de informações adicionais.

### CBS e IPI em 2027

A consulta usa as publicações disponíveis em 12/12/2026. A [CBS padrão de 2027](https://www12.senado.leg.br/noticias/materias/2026/12/09/senado-fixa-em-10-5-a-aliquota-de-referencia-da-cbs-novo-tributo-para-2027) de 10,4% considera a redução de 0,1 ponto sobre a referência de 10,5%. O atalho no editor aplica o regime geral ao município selecionado durante 2027. Verifique benefícios e operações específicas antes de usá-lo.

A consulta de IPI usa a base fixa de 10.516 códigos da TIPI em `tipi.csv`. O arquivo `ipi_2027.csv` reúne 587 Ex da [TIPI](https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/legislacao/tipi-tabela-de-incidencia-do-imposto-sobre-produtos-industrializados), 64 linhas de [manutenção proposta](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/arquivos-provisorios/1-produtos-com-aliquota-positiva-mantida.pdf) e 224 [novos Ex](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/arquivos-provisorios/2-produtos-e-aliquotas-constantes-de-novos-ex.pdf). NCM com Ex requer análise da descrição. Uma alíquota positiva sem Ex nem correspondência nos anexos é sinalizada como possível redução a zero. A [consulta pública](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/receita-federal-prorroga-consulta-publica-sobre-produtos-da-zona-franca-de-manaus-para-definicao-das-aliquotas-do-ipi-a-partir-de-2027/) foi prorrogada até 14/12/2026. Antes de atualizar o cadastro fiscal, confira o ato definitivo. Uma nova TIPI enviada pela barra lateral não altera esse retrato histórico. Para revisar a base fixa, atualize os dois arquivos, as contagens de integridade e os testes juntos.

### Acompanhamento da transição

- **Calendário.** Em Auditoria & Reforma, ative a consulta de publicações da SVRS para ver as últimas notas da página de NF-e. A consulta tem cache de seis horas. A equipe revisa separadamente o calendário de vigências e as regras fiscais.
- **Simples híbrido.** Nos parâmetros fiscais, informe o CNPJ do emitente sem pontuação, o ano e o semestre e confirme a opção com base no comprovante. A aplicação abrange as saídas do CRT 1 com chave correspondente. Compras e outros emitentes exigem análise própria. O sistema não calcula o DAS.
- **Validador.** A conferência do IS usa a base e a taxa percentual declaradas e soma a parcela específica quando informada. Verifique separadamente a incidência, a base legal e as unidades.
- **Split payment.** Em Simulador DF-e & Apuração → Apuração Assistida, importe os XMLs e baixe o modelo CSV. Use UTF-8, chave de 44 caracteres como texto, ambiente 1 ou 2, referência única por nota, data AAAA-MM-DD e valores com até duas casas decimais. O lote é aplicado integralmente ou recusado. A conciliação afeta apenas o simulador e requer conferência dos comprovantes. O arquivo não autentica pagamentos.

## Operações não onerosas e bens do ativo

O CFOP, isoladamente, não comprova a não incidência de IBS/CBS. Para amostras,
bonificações, doações, transferências e remessas, o sistema pode retornar
**Revisão Fiscal Obrigatória** quando o XML não contiver elementos suficientes.
Esses itens não são contabilizados como corretos no relatório.

Quando os dados estiverem disponíveis em uma importação estruturada, o motor
reconhece os seguintes campos contextuais:

- `AmostraAtendeRequisitos`, `CreditoAnterior` e `CancelaCredito`;
- `BonificacaoMesmoDocumento`, `BonificacaoEventoPosterior` e
  `TributacaoPorUnidade`;
- `DocumentoSomenteICMS`, `Contraprestacao` e `TransfereTitularidade`;
- `MesmaTitularidade` ou os campos `CNPJ Emitente` e `CNPJ Destinatario`;
- `BemCapitalArt109`, para aplicação específica do `cClassTrib 550018`.

Aquisições normais de ativo não utilizam CIAP em 1/48 para IBS/CBS. O sistema
mantém a classificação regular e sinaliza o crédito integral sujeito às regras
gerais. O código `550018` é reservado aos bens de capital elegíveis ao art. 109.

Na validação dos valores, diferenças arredondadas a partir de R$ 0,01 são
tratadas como divergência e aparecem em colunas próprias no relatório.

## Testes

Execute:

```text
python -m unittest discover -s tests -v
```

## Persistência

Os arquivos fiscais e os relatórios permanecem na sessão do Streamlit. Quando a Calculadora é selecionada, o SQLite guarda a chave de contexto e os resultados da consulta. Cada entrada pode ser reutilizada por até um dia.


## Bases fiscais locais

- `classificacao_tributaria.json` contém a tabela CST/cClassTrib do [IT 2025.002 v1.80, publicado em 23/12/2026 pela SVRS](https://dfe-portal.svrs.rs.gov.br/NFe/Documentos). O aplicativo usa essa base no modo offline.
- Em 02/01/2027, a revisão dos 182 rótulos da [IT 2025.002 v1.80](https://www.nfe.fazenda.gov.br/portal/exibirArquivo.aspx?conteudo=twJ9haV4jgE%3D) corrigiu 33 descrições. Em Vínculos fiscais, a descrição do CST corresponde ao cClassTrib consultado. Ao atualizar a base, use a coluna B da aba cClass pela chave de seis dígitos da coluna C. Um mesmo CST pode reunir diferentes reduções. A descrição é informativa e não comprova a aplicabilidade da NCM.
- Em 01/01/2027, a revisão da [tabela 1.80](https://www.nfe.fazenda.gov.br/portal/exibirArquivo.aspx?conteudo=twJ9haV4jgE%3D) corrigiu o indicador de redução de base de cálculo do CST 222 e do CST 620. O campo acompanha a coluna ind_RedutorBC da aba CST. Os percentuais de redução de alíquota permanecem inalterados.
- A descrição de 3920.63.00 foi limpa de comentários editoriais do documento original, mantendo a alíquota de 9,75% da base de novembro. O Streamlit renova o cache das bases locais quando o tamanho ou a data de modificação do arquivo mudam.
- `tipi.csv` foi extraído da [TIPI consolidada até novembro de 2026 pela Receita Federal](https://www.gov.br/receitafederal/pt-br/acesso-a-informacao/legislacao/tipi-tabela-de-incidencia-do-imposto-sobre-produtos-industrializados). Na raiz do projeto, o CSV tem prioridade sobre `tipi.xlsx`. O arquivo enviado na interface tem prioridade sobre ambos.
- O [Anexo VIII v1.02.00 da NFS-e, de 26/10/2026](https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/rtc/rtc) é uma referência de correlação entre itens de serviço, NBS, cIndOp e cClassTrib.

## Visualizador DANFE RTC

Abra **Visualizador DANFE RTC** no menu lateral. Envie o XML completo da NF-e modelo 55 ou informe a chave de acesso de 44 caracteres. O visualizador aceita chaves com CNPJ alfanumérico, procura primeiro nos XMLs da sessão e oferece a prévia e os downloads em PDF e XML. O exemplo gera uma nota didática.

O PDF em A4 retrato segue a organização da [NT 2026.010 v1.10](https://www.nfe.fazenda.gov.br/portal/exibirArquivo.aspx?conteudo=bKlqICSxX2g%3D). O bloco do ICMS/IPI é seguido pelo do IBS/CBS/IS. Os campos fiscais exibem os valores do documento, incluindo as alíquotas efetivas e a monofasia quando informadas. O total usa `vNFTot` quando presente e `vNF` nas demais notas. Os preços unitários e dos produtos são os do XML. O preço comercial pactuado pode exigir dados do emissor.

### Consulta à SEFAZ por chave

Para habilitar a consulta em uma instalação local ou restrita a usuários autorizados, configure estas variáveis no processo do Streamlit:

| Variável | Valor |
| --- | --- |
| `DANFE_CERT_PEM` | Caminho do certificado digital do interessado, em PEM |
| `DANFE_KEY_PEM` | Caminho da chave privada PEM correspondente, legível pelo processo |
| `DANFE_INTERESSADO` | CPF ou CNPJ do interessado autorizado |
| `DANFE_CUF` | Código IBGE da UF do interessado, com dois dígitos |

Use os arquivos do certificado fora do repositório e proteja a chave com permissões do sistema. A consulta usa o certificado configurado para toda a instância. O serviço `NFeDistribuicaoDFe` só fornece documentos disponíveis ao interessado. Se retornar um resumo ou negar a consulta, abra o XML completo fornecido pelo emissor. A aplicação apenas consulta documentos e não registra manifestação. [Portal Nacional da NF-e](https://www.nfe.fazenda.gov.br/portal/WebServices.aspx?AspxAutoDetectCookieSupport=1)

## Implementação da auditoria RTC

1. **Vigência, XML e cálculo histórico.** O validador aplica um conjunto de regras da NT 2025.002 v1.62 para NF-e/NFC-e, identifica a fase de produção e preserva a diferença entre ausência e zero. A rejeição geral UB12-10 segue sem data de produção na nota técnica. A seleção automática usa o XSD 010f v1.04 em produção de 16/11/2026 a 13/12/2026 e o 010i v1.02 de 14 a 20/12/2026 e o [010i v1.03](https://www.nfe.fazenda.gov.br/portal/exibirArquivo.aspx?conteudo=2ZYbFrRFKL8%3D) a partir de sua publicação em 21/12/2026. No validador, a seleção manual inclui os pacotes 010b v1.30 e 010h v1.03 para conferência histórica ou de homologação conforme o pacote da UF. A validação abrange o elemento NF-e e não verifica autenticidade ou o protocolo. [SVRS](https://dfe-portal.svrs.rs.gov.br/NFe/Documentos)
2. **Contexto da Calculadora.** O lote usa data de emissão do XML ou data do documento no C100 do SPED. Quando o XML informa cMunFGIBS e a base vBC do grupo regular, a consulta usa esses valores e explicita sua origem no relatório. O cache inclui data, CRT, destino, parâmetros da chamada, endpoint, versão da tabela de classificação e versão do banco da Calculadora local quando disponível. Entradas do cache antigo não são reaproveitadas. O seletor RTC permite usar a Calculadora oficial instalada localmente.
3. **Estimativa e rastreabilidade.** A referência de teste de 2026 e o cenário personalizado aparecem como alíquotas da estimativa local. O relatório registra origem do cálculo, cClassTrib/CST, valores declarados, comparações, regras e achados por item. Na validação, **Consultar aplicabilidade oficial de NCM e cClassTrib** verifica o vínculo para a data da operação nos dados abertos da Calculadora. As estimativas dos Anexos I, VII, VIII e XV usam os códigos expressos no texto compilado, com exceções de carnes, peixes, moluscos e hortícolas e indicação de condições que exigem conferência da descrição. Destinação ao consumo humano e outros requisitos da operação precisam de evidência. O relatório indica requisitos de descrição, registro, destinação e adquirente para os Anexos IV, V, VI, XII e XIII, além dos medicamentos tratados pelos arts. 133 e 146 após a LC 227. [LC 214 compilada](https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214compilado.htm)
4. **Conciliação de notas importadas.** Importar a nota não libera crédito. O registro manual informa comprovante ou evento, data e valores separados de IBS e CBS. A apuração demonstra a parcela conciliada na competência do registro. A apropriação escritural provisória do simulador aplica-se a cenários simulados. Na mesma tela, é possível vincular XMLs de eventos processados da SEFAZ pelo ambiente, pela chave e pelo protocolo. O vínculo registra os dados declarados no arquivo e sua impressão SHA-256. O mero vínculo não altera a apuração. A conciliação manual aceita a identificação de um comprovante pelo nome e SHA-256.

Para continuar a implantação, amplie as janelas automáticas de XSD com evidência da UF, complete os demais anexos e casos condicionais da LC 214/227 e amplie a conferência de bases com Imposto Seletivo, redução de base. Para conciliação automática, ainda é necessário obter registros oficiais de pagamento ou extinção vinculados à nota. A API pública de documentação do Split Payment descreve o acesso de participantes habilitados por mTLS. [CGIBS e os manuais do Split Payment](https://www.cgibs.gov.br/split-payment) A fase de testes de 2026 e a dispensa condicionada do recolhimento têm tratamento distinto no [Ato Conjunto RFB/CGIBS nº 1/2025](https://www.cgibs.gov.br/atos-conjuntos).


## Reforma Tributária Explicada

Consulte o [estudo de impacto das notas técnicas de NF-e em 13/12/2026](IMPACTO_RTC_2026-12-13.md) para conferir os prazos, os cálculos e os testes do emissor.


## Revisão de 30/12/2026

A [orientação conjunta da Receita e do CGIBS](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2026/dezembro/comunicado-conjunto-receita-federal-do-brasil-2013-rfb-e-comite-gestor-do-ibs-2013-cgibs/) separa o destaque de janeiro e fevereiro da cobrança iniciada em março. Até 28/02/2027 o simulador exclui IBS e CBS de teste do pagamento. A simulação de créditos é didática. O auditor identifica coincidências entre o destaque e a diferença entre vNF e pagamentos líquidos ou duplicatas. A confirmação exige conciliação financeira. Notas sem referências comparáveis ficam sem valor de repasse estimado.

A tabela 1.80 mantém os indicadores históricos de modelo da 1.71 para documentos anteriores a 04/01/2027. A implantação pode variar por autorizador. Consulte a [tabela NCMIS](https://www.nfe.fazenda.gov.br/portal/exibirArquivo.aspx?conteudo=4IkCi0Sj3AY%3D) e a [classificação do IS](https://www.nfe.fazenda.gov.br/portal/exibirArquivo.aspx?conteudo=nJEwqis0Fl8%3D). O arquivo seletivo_20261218.json contém os campos usados na conferência. A incidência e tratamentos dependentes de características do bem exigem revisão. Novos grupos sem XSD correspondente ficam pendentes no modo automático. Os eventos são conferidos localmente, sem transmissão ou confirmação de assinatura.

## Portais e manutenção

O Streamlit continua em `app.py` e usa `iniciar.bat`. O [segundo projeto Django](portal_django/README.md) é executado separadamente, com autenticação e histórico local. Ele usa o motor e as referências fiscais desta árvore. Mantenha o repositório completo ao clonar. Não aponte um serviço público para o servidor de desenvolvimento.

Consulte [as rotinas do Nexus](ROTINAS.md) e [os perfis de agentes](.codex/agents). A verificação de publicação fica em [validar_entrega.py](ferramentas/validar_entrega.py). Não inclua relatórios ou documentos de clientes no repositório.
