# Auditoria Fiscal

Aplicação Streamlit para leitura de XML/SPED, classificação tributária, simulação de IBS/CBS e geração de relatórios.

## Execução local

1. Crie e ative um ambiente virtual.
2. Instale as dependências com `pip install -r requirements.txt`.
3. Execute `streamlit run app.py`.

## Credenciais da API RTC

Use variáveis de ambiente `RTC_CLIENT_ID` e `RTC_CLIENT_SECRET` ou configure as mesmas chaves em `.streamlit/secrets.toml`. O arquivo de segredos não deve ser versionado.

A aplicação envia credenciais apenas para o domínio oficial `consumo.tributos.gov.br`.

## Testes

Execute:

```text
python -m unittest discover -s tests -v
```

## Persistência

Os arquivos e resultados permanecem somente na sessão do Streamlit. SQLite deve ser introduzido apenas quando houver necessidade de histórico, retomada de auditorias ou acesso multiusuário, acompanhado de política de retenção e proteção dos dados fiscais.
