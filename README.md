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
gerais; `550018` é reservado aos bens de capital elegíveis ao art. 109.

Na validação dos valores, diferenças arredondadas a partir de R$ 0,01 são
tratadas como divergência e aparecem em colunas próprias no relatório.

## Testes

Execute:

```text
python -m unittest discover -s tests -v
```

## Persistência

Os arquivos e resultados permanecem somente na sessão do Streamlit. SQLite deve ser introduzido apenas quando houver necessidade de histórico, retomada de auditorias ou acesso multiusuário, acompanhado de política de retenção e proteção dos dados fiscais.
