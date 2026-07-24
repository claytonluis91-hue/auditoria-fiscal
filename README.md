# Auditoria Fiscal

Aplicação Streamlit para leitura de XML/SPED, classificação tributária, simulação de IBS/CBS e geração de relatórios.

## Execução local

No Windows, execute `iniciar.bat` com duplo clique. O inicializador:

1. Cria ou reutiliza o ambiente virtual `.venv`.
2. Instala as dependências.
3. Executa os testes automatizados.
4. Abre a aplicação em `http://127.0.0.1:8501`.

Para executar somente os testes, sem iniciar o Streamlit:

```text
iniciar.bat --test-only
```

Para usar outra porta, defina `CCLASS_PORT` antes da execução.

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
