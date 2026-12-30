# Manutenção autônoma da Nascel

As quatro agendas do Codex usam o horário de São Paulo no dispositivo configurado. Os arquivos deste repositório documentam a operação. Clonar o código em outro computador não instala as agendas.

| Agenda | Trabalho |
| --- | --- |
| Diária às 07h | Especialista tributário e auditor comparam avisos, atos e leiautes com a última verificação. |
| Diária às 08h | Auditor e qualidade verificam dados abertos RTC, esquemas e tabelas. |
| Segunda às 09h | Revisão do motor, segurança, interface, exportações e testes completos dos dois projetos. |
| Sexta às 17h | Nexus consolida evidências em `.rotinas/relatorios/AAAA-MM-DD.md`, sem publicação. |

## Escopo do Streamlit

Priorize o portal publicado de consulta e validação. Só inclua na lista de melhorias do Streamlit recursos executáveis no ambiente publicado, como consultas às bases, validação de XML, ZIP e SPED, filtros na sessão e relatórios para download. Verifique os limites de memória, tempo e conectividade. Mantenha separadas as propostas que dependam de infraestrutura adicional ou do Django local.

## Procedimento

1. Leia os registros recentes em `.rotinas/historico/` e confirme a ponta de `main` em [auditoria-fiscal](https://github.com/claytonluis91-hue/auditoria-fiscal). Compare com os arquivos em uso. A pasta de trabalho pode ter histórico Git mais antigo que o GitHub. Nunca sincronize à força. Use uma cópia limpa da versão remota para preparar a candidata. Preserve edições do usuário e não publique arquivos desconhecidos. Se outra execução estiver publicando, aguarde e confira novamente a versão.
2. Confira [Portal NF-e](https://www.nfe.fazenda.gov.br/portal/principal.aspx), [SVRS](https://dfe-portal.svrs.rs.gov.br/NFe/Documentos), [Receita Federal](https://www.gov.br/receitafederal/pt-br), [CGIBS](https://www.cgibs.gov.br/), [DOU](https://www.in.gov.br/) e textos legais consolidados pertinentes. Compare também pacotes de mesmo nome. Para o RTC use somente exemplos públicos e confira tipo, código, data e conteúdo da resposta. Registre indisponibilidade e tente novamente na próxima execução. Preserve a última base verificada.
3. Separe calendário de autorização, homologação, incidência, destaque e cobrança. Registre o fundamento, testes e os projetos afetados. Quando houver alteração relevante e inequívoca, o Nexus inicia a correção na mesma execução. Sem mudança, registre a verificação sem criar commit.
4. Aplique alterações em arquivos identificados, adicione regressões, atualize documentação e revise com agentes independentes. Um novo requisito fiscal incerto deve ficar como pendência. Não aplique uma hipótese em produção.
5. Prepare apenas os caminhos revisados no índice da cópia de publicação. Execute `uv run --no-project --python 3.12 python ferramentas/validar_entrega.py` nela. O verificador exporta a árvore preparada para uma pasta temporária, confere dados locais, testa o Streamlit e o Django e imprime os identificadores da versão. Faça também o teste dos fluxos afetados. Qualquer falha interrompe a publicação até a correção e nova validação. Não ignore falhas nem troque o teste por uma verificação parcial.
6. Após aprovação de qualidade e segurança, publique via GitHub apenas a árvore testada, sobre o commit pai verificado. Use atualização normal de main sem force ou merge conforme as regras do repositório. Se main mudou, reconcilie primeiro e repita a validação. Verifique a árvore publicada, o estado dos checks disponíveis e a aplicação Streamlit se acessível. Django continua local até autorização de hospedagem. Nunca escreva dados privados em commits, chamadas externas ou artefatos públicos.
7. Salve um registro local em `.rotinas/historico/AAAA-MM-DD-HHMM-rotina.md` com horário, fontes e versões, resultados, revisores, comandos de teste, commit confirmado ou motivo para não publicar, pendências e próximo passo. Em caso de conflito normativo, falta persistente de autorização ou falha que exija decisão humana, registre a falha e explique a intervenção necessária. Não envie relatórios para terceiros.
