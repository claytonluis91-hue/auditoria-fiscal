# Análise Técnica: Otimização da Integração da API RTC e Desempenho

Este documento apresenta a análise técnica detalhada do codebase (`motor.py`, `app.py`, `utils.py`) do **cClass Auditor AI**, focando no funcionamento do motor de cálculo, regras e restrições da API RTC da Receita Federal, impactos de desempenho no processamento de arquivos e a validação do ambiente de testes.

---

## 1. Funcionamento da Função `simular_calculadora_rtc` em `motor.py`

### Mecanismo de Cálculo Atual
A função `simular_calculadora_rtc` (linhas 651-735 de `motor.py`) atua como cliente síncrono para a Calculadora Online RTC da Receita Federal. O seu fluxo de execução ocorre nas seguintes etapas:
1. **Validação de Domínio**: Verifica se a URL da API aponta exclusivamente para o domínio autorizado `consumo.tributos.gov.br` usando a função auxiliar `validar_url_api_rtc`.
2. **Leitura de Credenciais**: Busca as credenciais de autenticação (`RTC_CLIENT_ID` e `RTC_CLIENT_SECRET`) em variáveis de ambiente, segredos do Streamlit (`st.secrets`) ou arquivos locais no diretório de downloads do usuário (`chave_api.txt`).
3. **Autenticação OAuth**: Solicita um token de acesso dinâmico por meio da função `@st.cache_data(ttl=3000) def obter_token_receita(...)` direcionada ao endpoint `/api/oauth/token`.
4. **Montagem do Payload**: Monta um payload JSON estruturado com metadados e um array de itens.
5. **Chamada HTTP**: Faz uma requisição `POST` síncrona (usando a biblioteca `requests`) com um tempo limite (`timeout`) de 10 segundos.
6. **Parsing da Resposta**: Extrai a classificação tributária (`cClassTrib`) e os valores calculados de IBS (`valorIbs`) e CBS (`valorCbs`) de dentro do array `"itens"` retornado pelo servidor.

### Suporte a Múltiplos Itens (Lote) no Payload
**Estrutura de Dados da API:**
A API RTC foi projetada para receber um lote de itens. No payload gerado pelo sistema, a chave `"itens"` é um array JSON (`list` no Python):
```python
payload = {
    "id": "app-auditor",
    "versao": "1.0.0",
    "dataHoraEmissao": datetime.now().astimezone().isoformat(timespec="seconds"),
    "municipio": municipio,
    "uf": uf,
    "itens": [
        {
            "numero": 1,
            "ncm": str(ncm).replace('.', '').strip(),
            "cfop": str(cfop).replace('.', '').strip(),
            "quantidade": 1,
            "unidade": "UN",
            "cst": "000",
            "baseCalculo": float(valor) if pd.notna(valor) else 0.0
        }
    ]
}
```

**Limitação do Código Atual:**
Embora o protocolo JSON e o servidor da Receita Federal suportem múltiplos itens dentro da chave `"itens"`, a implementação atual da função `simular_calculadora_rtc` **não suporta** o envio de múltiplos itens na mesma requisição. Isso se deve aos seguintes fatores:
1. **Parâmetros Individuais**: A assinatura da função aceita apenas um único conjunto de valores (`ncm`, `cfop`, `valor`) por chamada:
   `def simular_calculadora_rtc(ncm, cfop, valor, url_api=URL_API_RTC_OFICIAL, municipio=4314902, uf="RS")`
2. **Hardcoding do Payload**: O array `"itens"` dentro do payload é instanciado estaticamente com apenas um único objeto contendo `"numero": 1` e os dados do item individual.
3. **Parsing Unilateral**: O tratamento do JSON de retorno assume que há apenas um elemento no array de resposta (`item_data = itens_resp[0]`).

---

## 2. Diretrizes, Headers e Endpoints da API RTC (`consumo.tributos.gov.br`)

Com base nas definições contidas em `motor.py`, a integração oficial possui as seguintes especificações técnicas:

### Endpoints
* **OAuth 2.0 Token**: `https://consumo.tributos.gov.br/api/oauth/token` (usado para gerar tokens do tipo Bearer via credenciais do tipo *client credentials*).
* **Motor de Cálculo**: `https://consumo.tributos.gov.br/servico/calcular-tributos-consumo/api/v1/calculo` (endpoint `POST` que processa as simulações).

### Headers Obrigatórios
* **Requisição de Token (OAuth)**:
  * `Authorization`: Header de autenticação básica contendo as credenciais codificadas: `Basic <base64(client_id:client_secret)>` (gerado dinamicamente pelo `HTTPBasicAuth` da biblioteca `requests`).
  * `Content-Type`: `application/x-www-form-urlencoded` (o corpo envia `grant_type=client_credentials`).
* **Requisição de Cálculo (Motor RTC)**:
  * `Authorization`: `Bearer <access_token>` (token dinâmico obtido no passo anterior).
  * `Content-Type`: `application/json`

### Restrições Fiscais e Regras
* **Restrição de Destinatário (Segurança)**: A aplicação possui uma trava rígida (`HOSTS_API_RTC_PERMITIDOS = {"consumo.tributos.gov.br"}`) e valida a URL via `validar_url_api_rtc` para evitar vazamento de credenciais fiscais em servidores de terceiros ou ataques de injeção/redirecionamento de URL.
* **Geolocalização (IBS por Destino)**: Conforme o Fix #7, a API exige o código IBGE do `municipio` (ex: `4314902` para Porto Alegre) e a `uf` (ex: `"RS"`) do destino, pois o IBS varia de acordo com a localidade consumidora.
* **Token Caching**: O token da Receita possui uma validade curta e é armazenado em cache por 3000 segundos (~50 minutos) na memória do Streamlit (`@st.cache_data(ttl=3000)`) para evitar requisições redundantes de autenticação.

---

## 3. Integração e Desempenho em `app.py` (Modos 1 e 4)

### Modo 1: Auditoria & Reforma (`modo_app == "📊 Auditoria & Reforma"`)
O processamento ocorre na função `auditar_df` (linhas 198-258 de `app.py`). O fluxo é estruturado com uma iteração sequencial linha a linha sobre o DataFrame de registros fiscais:
```python
for i, row in df.iterrows():
    # 1. Tenta a classificação híbrida (local/fallback offline)
    cClassTrib, desc, status, cst, origem, val_tipi, imposto_atual, imposto_futuro, v_ibs, v_cbs = motor.classificar_item(
        row, mapa_lei, df_regras_json, df_tipi, a_ibs, a_cbs, crt
    )
    # ...
    # 2. Chama sequencialmente a API da Receita Federal
    try:
        res_api = motor.simular_calculadora_rtc(
            ncm=str(row['NCM']), cfop=str(row.get('CFOP', '5102')), valor=float(row.get('Valor', 0.0)),
            municipio=str(municipio_rtc), uf=uf_rtc
        )
        if res_api['cClassTrib_API'] and "Erro" not in res_api['Status_API']:
            # Sobrescreve as variáveis locais com a resposta da API (Fonte Primária)
            # ...
    except Exception:
        pass # Fallback silencioso mantendo dados locais
```

### Modo 4: Calculadora Online RTC (`modo_app == "🧮 Calculadora Online RTC"`)
Este modo aplica uma pré-otimização para deduplicar as entradas do DataFrame com base na combinação única de NCM, CFOP e valor (linhas 835-860):
```python
df_unicos = df_bruto.groupby(['NCM', 'CFOP', 'Valor'], dropna=False).first().reset_index()
# ...
for i, (_, row) in enumerate(df_unicos.iterrows()):
    resp = motor.simular_calculadora_rtc(
        ncm, cfop, valor, url_api,
        municipio=int(municipio_rtc), uf=uf_rtc
    )
```
Contudo, após essa deduplicação, a execução ainda percorre `df_unicos` em um **loop síncrono e sequencial**, disparando chamadas HTTP individuais para cada combinação única.

### Impactos de Desempenho em Arquivos Grandes
Esta arquitetura sequencial introduz graves gargalos de desempenho:
1. **Latência Acumulada**: Cada chamada HTTP leva em média de 150ms a 500ms. Para um arquivo com 500 itens únicos em Modo 4, ou 500 linhas totais em Modo 1, a latência total fica entre **75 e 250 segundos** de processamento síncrono contínuo.
2. **Bloqueio de Thread**: Por ser um processamento síncrono (bloqueante), a página do Streamlit permanece em estado de carregamento (*running*), impossibilitando interações do usuário.
3. **Instabilidade de Conexão e Timeout**: Um timeout de 10s em qualquer uma das centenas de chamadas consecutivas pode interromper o fluxo ou resultar em perda de dados.
4. **Risco de Rate Limit**: Muitas chamadas consecutivas rápidas ao mesmo servidor da Receita Federal podem disparar travas de segurança por excesso de requisições (*rate limits* ou bloqueio temporário de IP/Client ID).

---

## 4. Status de Execução dos Testes (`tests/test_motor.py`)

A suíte de testes foi executada sob duas configurações distintas de ambiente Python para identificar possíveis problemas de conformidade.

### Cenário A: Execução no Python Global
Ao rodar os testes utilizando a instalação global do Python (`python -m unittest discover -s tests -v`), ocorreu o seguinte erro impeditivo:
* **Comando executado**: `python -m unittest discover -s tests -v`
* **Resultado**: `FAILED (errors=1)` com falha no teste `test_tipi_cria_coluna_de_descricao`.
* **Mensagem de Erro**:
  ```text
  ImportError: Can't determine version for openpyxl
  ```
* **Causa**: Conflito de dependências e versões corrompidas do pacote `openpyxl`/`pandas` instaladas no escopo global do sistema (caminho `C:\Users\Clayton\AppData\Roaming\Python\Python314\site-packages`).

### Cenário B: Execução no Ambiente Virtual (`.venv`)
Ao direcionar o interpretador para o ambiente virtual do projeto, no qual as dependências descritas em `requirements.txt` estão instaladas isoladamente, todos os testes rodaram com sucesso absoluto.
* **Comando executado**: `.\.venv\Scripts\python -m unittest discover -s tests -v`
* **Resultado**: `OK` (Todos os testes passaram com sucesso).
* **Métricas**: 24 testes executados em 2.686 segundos.
* **Output Detalhado**:
  ```text
  test_arroz_anexo_i (test_motor.TestCarregarBaseLegal.test_arroz_anexo_i) ... ok
  test_farinha_capitulo_11_anexo_vii (test_motor.TestCarregarBaseLegal.test_farinha_capitulo_11_anexo_vii) ... ok
  test_mapa_nao_vazio (test_motor.TestCarregarBaseLegal.test_mapa_nao_vazio) ... ok
  test_anexo_i_arroz_retorna_zero (test_motor.TestClassificarItemAnexos.test_anexo_i_arroz_retorna_zero) ... ok
  test_anexo_vii_macarrao_retorna_reducao_60 (test_motor.TestClassificarItemAnexos.test_anexo_vii_macarrao_retorna_reducao_60) ... ok
  test_anexo_xv_cenoura_retorna_zero (test_motor.TestClassificarItemAnexos.test_anexo_xv_cenoura_retorna_zero) ... ok
  test_padrao_produto_sem_beneficio (test_motor.TestClassificarItemAnexos.test_padrao_produto_sem_beneficio) ... ok
  test_amostra_cfop_5911_zero (test_motor.TestClassificarItemCFOPs.test_amostra_cfop_5911_zero) ... ok
  test_bonificacao_cfop_5910_nao_incide (test_motor.TestClassificarItemCFOPs.test_bonificacao_cfop_5910_nao_incide) ... ok
  test_exportacao_cfop_7102_imune (test_motor.TestClassificarItemCFOPs.test_exportacao_cfop_7102_imune) ... ok
  test_seletivo_bebida_alerta (test_motor.TestClassificarItemCFOPs.test_seletivo_bebida_alerta) ... ok
  test_suspensao_cfop_5901_zero (test_motor.TestClassificarItemCFOPs.test_suspensao_cfop_5901_zero) ... ok
  test_zfm_cfop_5109_zero (test_motor.TestClassificarItemCFOPs.test_zfm_cfop_5109_zero) ... ok
  test_retorna_000_quando_nao_encontrado (test_motor.TestObterCstFinal.test_retorna_000_quando_nao_encontrado) ... ok
  test_retorna_cst_do_json (test_motor.TestObterCstFinal.test_retorna_cst_do_json) ... ok
  test_retorna_cst_do_mapa_interno (test_motor.TestObterCstFinal.test_retorna_cst_do_mapa_interno) ... ok
  test_tag_vICMS_vazia_nao_lanca_excecao (test_motor.TestParserXMLTagVazia.test_tag_vICMS_vazia_nao_lanca_excecao) ... ok
  test_extrai_item_de_venda (test_motor.TestProcessarSpedGeral.test_extrai_item_de_venda) ... ok
  test_extrai_nome_empresa (test_motor.TestProcessarSpedGeral.test_extrai_nome_empresa) ... ok
  test_ncm_do_produto_preservado (test_motor.TestProcessarSpedGeral.test_ncm_do_produto_preservado) ... ok
  test_simulacao_bloqueia_url_antes_de_ler_credencial (test_motor.TestsOriginais.test_simulacao_bloqueia_url_antes_de_ler_credencial) ... ok
  test_tipi_cria_coluna_de_descricao (test_motor.TestsOriginais.test_tipi_cria_coluna_de_descricao) ... ok
  test_url_rtc_rejeita_destino_externo (test_motor.TestsOriginais.test_url_rtc_rejeita_destino_externo) ... ok
  test_zip_de_compra_preserva_tipo_entrada (test_motor.TestsOriginais.test_zip_de_compra_preserva_tipo_entrada) ... ok
  
  Ran 24 tests in 2.686s
  OK
  ```

---

## 5. Proposta Técnica de Otimização (Batching, Concorrência Async e Caching)

Para solucionar os problemas de escalabilidade identificados, propõe-se a seguinte estratégia de engenharia dividida em três pilares integrados:

### A. Implementação de Loteamento (Batching)
A API suporta nativamente o envio de múltiplos itens na requisição `/api/v1/calculo`. A otimização consiste em agrupar os itens em pacotes de tamanho parametrizável (ex: 50 ou 100 itens por payload):
1. **Estruturar Função de Lote**:
   Criar a função `simular_calculadora_rtc_lote(itens_list, url_api, municipio, uf)` em `motor.py`. A lista `itens_list` conterá dicionários com chaves `ncm`, `cfop` e `valor`.
2. **Construção Dinâmica do Array `itens`**:
   O payload será montado dinamicamente através de *list comprehension*:
   ```python
   payload = {
       "id": "app-auditor",
       "versao": "1.0.0",
       "dataHoraEmissao": datetime.now().astimezone().isoformat(timespec="seconds"),
       "municipio": municipio,
       "uf": uf,
       "itens": [
           {
               "numero": idx + 1,
               "ncm": str(item['ncm']).replace('.', '').strip(),
               "cfop": str(item['cfop']).replace('.', '').strip(),
               "quantidade": 1,
               "unidade": "UN",
               "cst": "000",
               "baseCalculo": float(item['valor'])
           }
           for idx, item in enumerate(batch)
       ]
   }
   ```
3. **Mapeamento de Retorno**:
   O retorno será um mapeamento ordenado baseado na chave `"numero"` correspondente, facilitando a reassociação dos dados aos itens originais no DataFrame.

### B. Concorrência Assíncrona (Async Concurrency)
Ao processar arquivos de grande porte (milhares de linhas), mesmo o envio em lotes de 100 pode gerar 10 a 50 requisições sequenciais. Para acelerar esse fluxo, as requisições de lotes devem ser enviadas simultaneamente:
1. **Uso do `httpx.AsyncClient`**:
   Substituir a biblioteca `requests` por `httpx` (ou `aiohttp`) no fluxo assíncrono, permitindo chamadas I/O não-bloqueantes.
2. **Controle de Concorrência (Semáforo)**:
   Utilizar um semáforo assíncrono para limitar as conexões ativas simultâneas (ex: `asyncio.Semaphore(5)`), prevenindo erros de infraestrutura ou rejeição de tráfego por parte da Receita Federal.
3. **Integração no Streamlit**:
   Como o Streamlit opera de maneira síncrona por sessão, o ponto de entrada disparará a execução assíncrona por meio de:
   ```python
   import asyncio
   resultados = asyncio.run(processar_lotes_async(lotes_dados, token))
   ```

### C. Estratégia Dupla de Cache (Memória + Persistência Local)
Para evitar chamadas redundantes à API externa entre execuções ou entre sessões, propõe-se um cache multinível:
1. **Nível 1: Cache In-Memory (Tempo de Execução)**:
   Utilizar um dicionário local associado à sessão (`st.session_state.rtc_cache`) ou indexado no DataFrame para reutilizar o retorno de combinações idênticas de `(NCM, CFOP, Valor, Município, UF)` no mesmo processamento.
2. **Nível 2: Cache Persistente Local (SQLite Fallback)**:
   * **Justificativa**: Conforme descrito em `README.md`, a persistência via SQLite é cabível para otimizar auditorias e acelerar o processamento recorrente de dados históricos.
   * **Implementação**: Criar um banco de dados local leve (`.agents/rtc_cache.db` ou no diretório principal do app) com a tabela `api_cache`:
     ```sql
     CREATE TABLE IF NOT EXISTS api_cache (
         ncm TEXT,
         cfop TEXT,
         valor REAL,
         municipio INTEGER,
         uf TEXT,
         cclass_trib TEXT,
         v_ibs REAL,
         v_cbs REAL,
         status_api TEXT,
         updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
         PRIMARY KEY (ncm, cfop, valor, municipio, uf)
     )
     ```
   * **Fluxo de Consulta**:
     Antes de despachar qualquer requisição à API RTC, o sistema consulta a tabela local. Apenas os itens não presentes (ou expirados, ex: mais de 30 dias) são agrupados em lotes e enviados para a API RTC. Os novos resultados retornados pela API são inseridos no SQLite imediatamente, reduzindo o volume de chamadas em execuções subsequentes a quase zero para itens recorrentes.
