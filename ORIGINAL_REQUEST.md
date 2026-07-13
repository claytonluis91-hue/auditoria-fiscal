# Original User Request

## Initial Request — 2026-07-12T13:27:45-03:00

# Teamwork Project Prompt — Draft

Otimização e integração completa do Auditor Fiscal (cClass Auditor AI) com a API RTC da Receita Federal e as novas regras da Reforma Tributária (LC 214).

Working directory: c:/Users/Clayton/Documents/PROGRAMAS PYTHON/AUDITORIA-FISCAL - v2
Integrity mode: development

## Verification Resources
O projeto possui uma suíte de testes em `tests/test_motor.py` que deve ser executada (`python -m unittest discover -s tests -v`) para garantir que não ocorram regressões na lógica do motor atual.

## Requirements

### R1. Otimização da API RTC
A equipe de agentes deve analisar a documentação da API RTC e decidir/implementar a melhor estratégia técnica para lidar eficientemente com grandes lotes de itens (ex: agrupamento em payload JSON, concorrência assíncrona ou endpoints de ticket/download). A integração não deve travar o frontend em grandes volumes (ex: SPEDs com milhares de linhas).

### R2. Fallback Offline e Sincronização
Aprimorar as regras de fallback offline (`classificacao_tributaria.json` e `EXCECOES_LC214`) garantindo conformidade com a NT 2025.002.

### R3. Tratamento de Erros e Credenciais
Aprimorar a captura e log de exceções da API RTC (sempre usando `logging.warning()` ou alertas da UI, nunca engolindo o erro silenciosamente) e melhorar a UI para aceitar as credenciais, caso não sejam encontradas.

## Acceptance Criteria

### Performance e Otimização
- [ ] O processamento de itens na auditoria passa a ser realizado com chamadas otimizadas à API RTC, reduzindo o tempo total em comparação às requisições sequenciais de hoje.

### Conformidade de Regras
- [ ] A lista local de exceções (`EXCECOES_LC214`) e o carregamento do JSON de fallback funcionam corretamente e suportam regras que sobrepõem os prefixos (conforme definido em `AGENTS.md`).
- [ ] Os testes unitários existentes (`python -m unittest discover -s tests -v`) continuam passando com 100% de sucesso.
- [ ] Os alertas para documentos sem tags IBS/CBS (a partir de 03/ago/2026) continuam funcionais.
