# Portal Nascel em Django

Segundo projeto para validar uma migração gradual. O portal Streamlit continua independente e o seu iniciador permanece intacto. O novo portal tem autenticação, histórico isolado por usuário, filtros e paginação de itens, consulta de legislação e códigos, calendário e exportação de correções em Excel.

## Início no Windows

1. Mantenha `portal_django` dentro do repositório do auditor. O projeto usa os módulos de cálculo e as tabelas da pasta superior.
2. Com o [uv](https://docs.astral.sh/uv/) instalado, execute `Iniciar_Django.bat`. A primeira instalação precisa de internet para obter dependências.
3. Na primeira execução, crie um usuário e senha no terminal. O e-mail pode ficar em branco. O navegador abrirá em [127.0.0.1:8050](http://127.0.0.1:8050/). Para encerrar o servidor use Ctrl+C.
4. Entre em Auditoria, escolha o fluxo e envie um conjunto de notas de entrada ou saída. Importe cada fluxo separadamente e inclua os eventos no lote correspondente.

O iniciador usa `%LOCALAPPDATA%\Nascel\AuditorDjango` no Windows. Para usar outra pasta privada, defina `NASCEL_DATA_DIR` antes da inicialização. Evite pastas sincronizadas e compartilhadas. Cada operador deve ter seu próprio usuário. Não existe senha pré-definida. A opção `NASCEL_ABRIR_NAVEGADOR=0` desabilita a abertura automática.

## Comandos manuais

No PowerShell, dentro de `portal_django`, use o mesmo diretório de dados do iniciador para administrar usuários.

```powershell
$env:NASCEL_DATA_DIR = Join-Path $env:LOCALAPPDATA 'Nascel\AuditorDjango'
uv run --no-project --with-requirements requirements.txt python manage.py migrate
uv run --no-project --with-requirements requirements.txt python manage.py createsuperuser
uv run --no-project --with-requirements requirements.txt python manage.py runserver 127.0.0.1:8050
```

Sem uv, instale as dependências em ambiente virtual com Python 3.12 ou posterior e execute `iniciar.py`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe iniciar.py
```

## Verificação

```powershell
uv run --no-project --with-requirements requirements.txt python manage.py check
uv run --no-project --with-requirements requirements.txt python manage.py makemigrations --check --dry-run
uv run --no-project --with-requirements requirements.txt python manage.py test painel
```

Os testes usam documentos fictícios e um banco temporário. O Django cria uma chave local automaticamente quando `NASCEL_SECRET_KEY` não está configurada. Comandos administrativos sem `NASCEL_DATA_DIR` usam a pasta privada `.local`.

## Escopo e dados

- A aplicação chama as mesmas regras e tabelas do auditor. Este piloto opera em modo local, sem envio ao RTC. A exportação preserva a indicação de consultas pendentes. As estimativas dependem do CRT e da disponibilidade dos dados municipais e não certificam regularidade.
- O limite é de 20 arquivos XML ou ZIP e 25 MB por envio. São aceitos até 250 XMLs com 5 MB por XML, 50 MB descompactados no total e 2.500 itens. Use ZIP sem senha. O processamento ocorre em memória, sem extrair o conteúdo para caminhos do ZIP.
- O conteúdo bruto dos XMLs não é salvo no histórico. O banco SQLite guarda dados fiscais dos itens, nome do lote, o resumo e o relatório Excel. Excluir o lote remove os registros relacionados e o relatório armazenado. Proteja o diretório de dados e os arquivos baixados. O armazenamento local depende das permissões e proteção do sistema.
- O menu Django cobre os fluxos de auditoria XML, consultas e calendário. Visualização DANFE, SPED, simulação de apuração e integrações remotas continuam no Streamlit. O motor ainda importa bibliotecas do Streamlit e pode emitir avisos de cache quando executado fora dele.

## Migração futura

O servidor local do Django serve apenas para avaliação. Antes de disponibilizar em rede, preparar hospedagem com HTTPS, origem permitida, cookies seguros, segredo gerenciado, banco com backups, controle de tentativas de login e limites de tráfego no proxy. Para lotes maiores, mover o processamento para uma fila e validar o dimensionamento com dados de homologação. A camada de serviços em `painel/services.py` concentra as chamadas ao motor para permitir a extração posterior em pacote compartilhado.


## Outras ferramentas

No envio do lote é possível anexar um SPED TXT de até 10 MB para comparar notas e itens de um único fluxo no Excel. O simulador calcula um item por vez e separa o destaque do acréscimo ao pagamento. O visualizador recebe um XML modelo 55 de até 5 MB e 500 itens e devolve a representação em PDF, sem persistir o documento ou consultar a SEFAZ. A emissão e a apuração completa continuam disponíveis como simulações no Streamlit.
