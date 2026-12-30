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

## Reforma Tributária e manutenção
- Consulte AGENTS.md e ROTINAS.md na raiz e os perfis de .codex/agents para manutenção e entrega.
- Consulte os atos e manuais vigentes para a data da operação. Separe produção, homologação, destaque, incidência e cobrança.
- Trate a ausência do grupo IBS/CBS conforme o regime e a regra aplicável. Evite presumir rejeição automática geral pela data.
- Suporte CRT 1 e 3, respeitando a opção de regime regular quando comprovada.
- Se houver indisponibilidade do RTC, indique que o vínculo não foi confirmado. Preserve os históricos de validação.

## Exceções a Benefícios de Prefixo (LC 214)
- A lei concede benefícios por grupos de NCM (Capítulo, Posição ou Subposição), mas define exceções pontuais.
- Ao usar lógica de fallback/offline por *prefix-matching*, NCMs excepcionais (ex: `34013000`) DEVEM constar na lista `EXCECOES_LC214`.
- A lógica offline deve verificar essa lista ANTES de aplicar qualquer regra baseada em prefixo, forçando a tributação PADRÃO.
- A API RTC é sempre a Fonte da Verdade e resolverá as exceções automaticamente se estiver disponível.
