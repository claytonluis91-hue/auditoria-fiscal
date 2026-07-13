# Regras do Projeto — cClass Auditor AI

## Exceções Python
Nunca usar `except:` ou `except Exception:` sem capturar exceções específicas.
Sempre logar o erro com `logging.warning()` ou `st.warning()` — nunca silenciar.

## Classificação Tributária
- A API RTC da Receita Federal (`consumo.tributos.gov.br`) é a fonte primária de classificação.
- O JSON local (`classificacao_tributaria.json`) serve como fallback offline.
- Quando a API falhar, usar o JSON local e exibir `st.warning()` avisando o usuário.
- Nunca enviar credenciais para domínios fora de `consumo.tributos.gov.br`.

## Design Visual (Streamlit)
- Usar glassmorphism com sombras suaves em cards e métricas
- Badges coloridos por status: verde (OK/zero), amarelo (reduzida/alerta), vermelho (erro/divergente)
- Sidebar com seções colapsáveis e ícones
- Animações CSS suaves em transições de métricas e loading
- Manter fonte Inter e paleta laranja/branco como base

## Reforma Tributária - Referências
- **Alíquotas teste 2026:** IBS 0,1% / CBS 0,9%
- **Alíquotas referência (quando aprovadas):** IBS 17,7% / CBS 8,8%
- **Data obrigatoriedade:** 03/ago/2026 — NF-e sem IBS/CBS será rejeitada (regra UB12-10)
- **Nota Técnica vigente:** NT 2025.002 versão 1.60
- O sistema deve alertar quando XMLs datados >= 03/08/2026 não possuírem tags IBS/CBS
- Suportar CRT=1 (Simples) e CRT=3 (Regime Normal)

## Exceções a Benefícios de Prefixo (LC 214)
- A lei concede benefícios por grupos de NCM (Capítulo, Posição ou Subposição), mas define exceções pontuais.
- Ao usar lógica de fallback/offline por *prefix-matching*, NCMs excepcionais (ex: `34013000`) DEVEM constar na lista `EXCECOES_LC214`.
- A lógica offline deve verificar essa lista ANTES de aplicar qualquer regra baseada em prefixo, forçando a tributação PADRÃO.
- A API RTC é sempre a Fonte da Verdade e resolverá as exceções automaticamente se estiver disponível.
