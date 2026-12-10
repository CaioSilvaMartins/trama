# Trama

Projeto de banco de dados para uma plataforma de streaming de filmes. O repositório contém a modelagem, a criação do banco MySQL, um gerador de dados fictícios e consultas para explorar catálogo, assinaturas e consumo.

## Funcionalidades

- Cadastro de clientes, países, filmes, gêneros e planos.
- Catálogo com disponibilidade de filmes por país.
- Histórico de assinaturas e mudanças de plano.
- Registro de sessões de visualização, favoritos e avaliações.
- Consultas de consumo, preferências, avaliações e planos.
- Geração e carga transacional de dados de exemplo.

O projeto reúne o banco de dados, as ferramentas de carga e consulta e uma aplicação de streaming com catálogo, contas, assinaturas e um player demonstrativo com retomada.

## Tecnologias e requisitos

- MySQL 8; criação e carga já executadas com MySQL 8.0.46.
- Python 3 com `venv` e `pip`; ambiente de referência com Python 3.14.
- Dependências Python listadas em [requirements.txt](requirements.txt).

## Estrutura

| Caminho | Conteúdo |
| --- | --- |
| [docs/modelo-conceitual.md](docs/modelo-conceitual.md) | Entidades, relacionamentos e cardinalidades |
| [docs/modelo-relacional.md](docs/modelo-relacional.md) | Esquema relacional e normalização |
| [docs/manual-gerador.md](docs/manual-gerador.md) | Instruções detalhadas de instalação, carga e consultas |
| [docs/arquitetura-paises.md](docs/arquitetura-paises.md) | País da conta, disponibilidade, histórico e evolução da aplicação |
| [docs/roteiro-aplicacao.md](docs/roteiro-aplicacao.md) | Etapas da aplicação, carrosséis por gênero e recomendações futuras |
| [sql/criacao.sql](sql/criacao.sql) | Criação do banco e das 11 tabelas |
| [sql/consultas.sql](sql/consultas.sql) | Consultas com filtros ajustáveis |
| [sql/verificacao_carga.sql](sql/verificacao_carga.sql) | Verificações de integridade da carga |
| `scripts/` | Gerador de dados e carga no MySQL |
| `seeds/` | CSV de países, planos, gêneros e filmes fictícios |

## Como executar

A estrutura atual usa `pais`, `cliente.id_pais` e `filme_pais`. Para uma instalação nova, crie a base com `sql/criacao.sql` e siga o manual do gerador.

Crie um ambiente virtual Python, instale as dependências e execute `sql/criacao.sql` no MySQL para criar o banco vazio `sistema_streaming`. Em seguida, execute o gerador a partir da pasta do projeto:

```bash
.venv/bin/python scripts/carga_mysql.py --clientes 1000 --sessoes 50000
```

No Windows, use `.\.venv\Scripts\python.exe` no lugar de `.venv/bin/python`. O programa solicita usuário e senha no terminal e conecta em `127.0.0.1:3306`. A carga exige que todas as tabelas estejam vazias; não execute duas cargas simultaneamente. O script de criação não apaga bancos existentes.

Para instruções completas de preparação, verificação e execução das consultas, consulte o [manual](docs/manual-gerador.md). O procedimento completo em Linux ainda precisa ser reproduzido; as consultas precisam ser validadas com cenários de resultado conhecido e na carga ampliada.

## Dados e regras

O catálogo contém 500 filmes fictícios. A carga ampliada gera 1.000 clientes e 50.000 sessões; sem parâmetros, o gerador usa 20 clientes e 150 sessões. A referência padrão é 19/11/2026 e a semente numérica é 10, configuradas em [scripts/configuracao.py](scripts/configuracao.py).

- Avaliações e favoritos registram a associação atual de cada cliente com cada filme.
- Assinaturas mantêm histórico; o início da vigência é inclusivo e o término é exclusivo. Término `NULL` representa um período aberto.
- Um filme pode ter vários gêneros. Seu tempo assistido é contabilizado em cada gênero associado.
- A consulta 5 considera o consumo global dos filmes disponíveis no país selecionado; a consulta 8 considera sessões de clientes vinculados a esse país.
- Nas consultas de demonstração, último mês significa o mês civil anterior completo e último trimestre significa os três meses civis anteriores completos. Ajuste a data de referência conforme necessário.
- O esquema garante chaves e restrições locais. A API serializa as alterações de assinatura por cliente. O gerador e o verificador de integridade também tratam períodos de assinatura e disponibilidade de filmes.

## Aplicação de catálogo em desenvolvimento

O catálogo usa FastAPI em `backend/` e React, TypeScript e Vite em `frontend/`. A página inicial exibe carrosséis por gênero. A busca e a opção “Ver todos” abrem a lista paginada. Visitantes podem filtrar por país. Depois de entrar, os carrosséis, a busca, as listagens e os detalhes passam a usar o país cadastrado na conta, e o filtro de país deixa de aparecer. Os cartões usam ilustrações geradas pela interface.

### Preparação e execução local

Para executar a aplicação, use Node.js com pnpm, Python e MySQL 8. Instale as dependências do backend em um ambiente virtual:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

Prepare o banco com `sql/criacao.sql` e a carga descrita acima **somente se ainda não existirem**. O script cria o banco e não é uma migração para bancos existentes; não o execute novamente sobre dados existentes. Configure o acesso no terminal, sem gravar a senha no repositório, e inicie a API a partir da raiz:

```powershell
$env:MYSQL_HOST = '127.0.0.1'
$env:MYSQL_PORT = '3306'
$env:MYSQL_DATABASE = 'sistema_streaming'
$env:MYSQL_USER = 'root'
$env:MYSQL_PASSWORD = 'sua-senha'
.\.venv\Scripts\python.exe -m scripts.migrar_mysql
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --no-proxy-headers
```

Em outro terminal, instale e inicie a interface:

```powershell
cd frontend
pnpm install --frozen-lockfile
pnpm run dev
```

Abra o endereço exibido pelo Vite (normalmente `http://localhost:5173`). O servidor de desenvolvimento encaminha `/api` à API em `127.0.0.1:8000`. A documentação interativa está em `http://127.0.0.1:8000/docs`. Para criar a versão de produção da interface, execute `pnpm run build` dentro de `frontend`. Na hospedagem, configure um proxy para encaminhar `/api` ao backend.

### Contrato atual de país

Os endpoints abaixo já usam país: `pais(id, codigo, nome)`, `cliente.id_pais` e `filme_pais`. A [arquitetura de países](docs/arquitetura-paises.md) documenta evoluções futuras, incluindo vigência e país histórico da sessão. A filtragem pública atual não autoriza reprodução.

- `GET /api/generos` e `GET /api/paises`: opções dos filtros.
- `GET /api/carrosseis?pais=1` retorna até oito títulos por gênero em ordem de título. O país é opcional e gêneros vazios ficam fora da resposta.
- `GET /api/filmes?busca=&genero=1&pais=1&pagina=1&por_pagina=12`: lista e total; filtros são opcionais, combinados e a busca trata `%` e `_` como caracteres literais. Páginas começam em 1, com até 50 itens.
- `GET /api/filmes/{id}?pais=1`: detalhes e gêneros; retorna 404 se o filme não existir ou não estiver disponível no país selecionado.
- Parâmetros fora dos limites retornam 422; indisponibilidade do banco retorna 503 sem expor credenciais.

Para carrosséis, listagens e detalhes, a API usa o país cadastrado quando o token bearer é válido, mesmo que a requisição informe outro país. Um cabeçalho de autorização inválido resulta em 401.

### Favoritos e avaliações

O detalhe do filme exibe a média e o total de avaliações. Depois de entrar, você pode salvar ou remover um favorito, dar uma nota inteira de 1 a 5 e alterar sua avaliação. A coleção em **Minha conta → Meus favoritos** é paginada e ordenada pela data em que cada filme foi salvo.

- `GET /api/filmes/{id}/preferencias` retorna o favorito e a nota da conta.
- `PUT /api/filmes/{id}/favorito` adiciona o favorito, e `DELETE` o remove.
- `PUT /api/filmes/{id}/avaliacao` recebe `nota` e retorna a nota atual com o resumo atualizado.
- `GET /api/favoritos?pagina=1` retorna a coleção pessoal, incluindo a data de cada favorito.

Essas rotas usam a identidade do token bearer. Cada conta mantém, por filme, até um favorito e uma avaliação atual. A coleção preserva favoritos fora do país da conta, e abrir o detalhe de um deles exige disponibilidade no país cadastrado.

### Planos demonstrativos

Em **Minha conta → Assinatura**, é possível consultar os planos do catálogo, contratar, trocar, cancelar e conferir o histórico. Os valores em reais são demonstrativos. O catálogo usa a tabela `plano`, preenchida pela carga inicial a partir de `seeds/planos.csv`. Registros com os nomes legados `Basico` e `Padrao` aparecem como Básico e Padrão.

- `GET /api/assinaturas` retorna os planos, a assinatura vigente e o histórico da conta.
- `PUT /api/assinaturas` recebe `{"id_plano": 1}` para contratar ou trocar e retorna o estado atualizado. Escolher o plano já vigente preserva o histórico.
- `DELETE /api/assinaturas` encerra a assinatura vigente e retorna o estado atualizado. Sem um plano vigente, mantém os períodos existentes.

Todas as operações de assinatura usam o token bearer para identificar a conta. Alterações entram em vigor imediatamente no relógio UTC do MySQL. Uma troca grava o término anterior e o novo início no mesmo instante, em uma transação. O início é inclusivo, o término é exclusivo e `NULL` representa um período aberto. Um período futuro existente que conflite com a nova contratação resulta em `409`.

### Reprodução demonstrativa e progresso

A migração 003 cria as tabelas `reproducao` e `progresso_reproducao`. O clipe original do Trama tem 30 segundos e é silencioso. As versões MP4 H.264 ficam em `media/trama-demo.mp4` (SD, 360p), `media/trama-demo-hd.mp4` (HD, 720p) e `media/trama-demo-4k.mp4` (4K, 3840 × 2160). A ficha do filme vinculado exibe **Vídeo demonstrativo**. A reprodução exige sessão de conta válida, assinatura vigente e disponibilidade do filme no país da conta.

Na carga padrão, configure `TRAMA_DEMO_FILM_ID=5` no processo da API para vincular o clipe a **O Jardim das Estrelas**. O filme está disponível no Brasil nessa carga. Em outra base, confira o ID com `SELECT id FROM filme WHERE titulo = 'O Jardim das Estrelas';` e use uma conta de um país onde o filme esteja disponível. Sem a variável, o clipe fica sem vínculo. Se a pasta de mídia for diferente, indique o diretório em `TRAMA_MEDIA_ROOT`, mantendo os nomes dos arquivos.

```powershell
$env:TRAMA_DEMO_FILM_ID = '5'
.\.venv\Scripts\python.exe -m scripts.migrar_mysql
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --no-proxy-headers
```

Sirva a interface e `/api` pela mesma origem. Em hospedagem HTTPS com TLS terminado no proxy, configure `TRAMA_MEDIA_SECURE=1` na API para marcar o cookie de mídia como `Secure`.

- `POST /api/filmes/{id}/reproducoes` recebe token bearer e `tentativa` UUID v4. Retorna o ID, a URL relativa, a posição e a duração em milissegundos e as qualidades permitidas. Repetir a tentativa mantém o ID e o slot ativo, ou volta a ocupar uma vaga após inatividade.
- `GET` e `HEAD /api/reproducoes/{id}/midia` exigem o cookie HttpOnly e revalidam sessão, assinatura, disponibilidade, slot e qualidade, inclusive com o cabeçalho `Range`. A URL usa SD por padrão e aceita `qualidade=HD` ou `qualidade=4K`. A API devolve `403` para qualidade fora do plano e `503` quando o arquivo de uma qualidade autorizada está ausente. O cookie expira em dez minutos e fica vinculado ao caminho da mídia. A entrega aceita um intervalo de bytes e usa `Cache-Control: private, no-store`.
- `PUT /api/reproducoes/{id}/progresso` recebe o bearer original, `sequencia`, `posicao_ms`, `evento` (`progresso`, `encerrar` ou `concluir`) e `qualidade` opcional. Eventos repetidos ou anteriores são ignorados. Uma posição menor é válida quando a sequência avança.

Cada player ocupa um slot da conta. O limite é a quantidade de dispositivos do plano vigente. Abrir o vídeo, retomar a reprodução e gravar progresso registram atividade. Um slot fica disponível ao encerrar, concluir, revogar a sessão de login ou completar 60 segundos sem atividade. Após reduzir o plano, os slots válidos mais antigos têm prioridade. Quando o limite é atingido, a API responde `409` e o player orienta a liberar uma vaga.

O player começa em SD. Na carga padrão, Básico oferece SD, Padrão oferece até HD e Premium até 4K. O seletor mostra as variantes permitidas cujos arquivos estão disponíveis. Se faltar o arquivo 4K, Premium continua com SD e HD disponíveis. A troca mantém a posição, o estado de reprodução, a sessão e o slot. Uma redução de plano também é aplicada às próximas requisições de mídia e progresso. Vídeo já entregue ao navegador pode permanecer em seu buffer.

O player salva periodicamente, ao pausar e após saltar para outra posição. A reprodução mais recente mantém o marcador enquanto tem um slot válido. Se a dona encerra sem slot, o ponto salvo passa para a sessão elegível mais recente do mesmo filme, quando houver. Se a dona salvou o ponto ao encerrar, outra sessão precisa enviar progresso autorizado antes de substituí-lo. A conclusão volta o marcador para o começo. O encerramento ao fechar a página depende de o último evento chegar à API. A integração com as consultas acadêmicas de consumo permanece pendente.

No início do catálogo autenticado, **Continuar assistindo** aparece quando há pelo menos um título reproduzível com ponto salvo entre o início e o fim. O cartão abre o player no ponto retornado pela API de reprodução. Ao voltar ao catálogo, a faixa aguarda a gravação pendente de encerramento ou conclusão. Quando o último título é concluído, a faixa desaparece.

`GET /api/continuar-assistindo` usa o token bearer e retorna os cartões da própria conta em ordem de atualização do ponto salvo. A consulta exige assinatura vigente, disponibilidade no país da conta e o arquivo SD para iniciar o vídeo. A migração 004 registra o horário em que o marcador muda. Para posições legadas, usa a última interação registrada na sessão associada como aproximação. Reabrir o vídeo, transferir a sessão que possui o marcador ou enviar repetidamente a mesma posição preserva esse horário.

<details>
<summary>Como renderizar o clipe em 4K</summary>

O FFmpeg gera os quadros diretamente em 3840 × 2160 a 24 fps. O gradiente usa os pontos da versão HD nas coordenadas do quadro 4K, com a mesma rotação e as mesmas cartelas. O exemplo usa o FFmpeg com `gradients`, `drawtext` e `libx264` e as fontes Georgia e Segoe UI do Windows.

```powershell
$saida = Join-Path $env:TEMP 'trama-demo-4k-recriado.mp4'
$origem = 'gradients=s=3840x2160:r=24:d=30:c0=0x243524:c1=0x111310:c2=0x415130:n=3:type=radial:speed=0.12:x0=3465:y0=843:x1=945:y1=1161'
$cartelas = @(
    'drawbox=x=228:y=240:w=3384:h=1680:color=0x879574@0.55:t=12'
    "drawtext=fontfile=georgia.ttf:text='Trama':fontsize=420:fontcolor=0xe8ebd8:x=(w-tw)/2:y=582"
    "drawtext=fontfile=segoeui.ttf:text='Vídeo de demonstração':fontsize=108:fontcolor=0xd2dba3:x=(w-tw)/2:y=1152"
    "drawtext=fontfile=segoeui.ttf:text='01   ABERTURA':fontsize=78:fontcolor=0xd2dba3:x=(w-tw)/2:y=1548:enable='lt(t,10)'"
    "drawtext=fontfile=segoeui.ttf:text='02   CONTINUAÇÃO':fontsize=78:fontcolor=0xd2dba3:x=(w-tw)/2:y=1548:enable='between(t,10,19.999)'"
    "drawtext=fontfile=segoeui.ttf:text='03   ENCERRAMENTO':fontsize=78:fontcolor=0xd2dba3:x=(w-tw)/2:y=1548:enable='gte(t,20)'"
) -join ','
Push-Location "$env:SystemRoot/Fonts"
try {
    ffmpeg -n -f lavfi -i $origem -vf $cartelas -an -c:v libx264 -preset fast -pix_fmt yuv420p -g 24 -crf 23 -movflags +faststart $saida
} finally {
    Pop-Location
}
```

</details>

## Contas e migrações

O comando `python -m scripts.migrar_mysql` prepara as tabelas no banco selecionado por `MYSQL_DATABASE`. O banco precisa existir. O executor reconhece um esquema já instalado depois de conferir sua estrutura, registra versões em `migracao_esquema` e pode ser executado novamente. Se encontrar uma versão parcial ou divergente, interrompe a operação e informa o ponto a revisar. A migração de contas preserva clientes e assinaturas existentes. Clientes gerados anteriormente só têm acesso se possuírem uma conta cadastrada.

A migração 002 converte as duas datas de assinatura para `DATETIME(6)`, preserva os IDs e interpreta os valores legados como meia-noite UTC. O DDL acadêmico e a entrada do gerador continuam com datas. A consulta 7 usa a meia-noite UTC da data de referência. O verificador combina a data com a hora inicial da sessão ao conferir vigência e qualidade.

O cadastro funciona antes da escolha de um plano. Para conferir a integridade de uma base que também recebe cadastros, execute `SET @modo_verificacao = 'aplicacao';` na mesma conexão antes de executar `sql/verificacao_carga.sql`. O modo padrão verifica a massa gerada para demonstração.

A interface oferece cadastro, entrada, saída, consulta dos próprios dados e recuperação de senha. A API guarda hashes scrypt das senhas e hashes dos tokens; sessões expiram após oito horas, e a redefinição revoga as sessões existentes. O token de sessão é mantido em `sessionStorage`, até o logout ou o fechamento da aba. O perfil de novas contas é sempre `cliente`; não há interface para criar administradores.

Para habilitar recuperação de acesso, configure no processo da API `SMTP_HOST`, `SMTP_PORT` (padrão 587), `SMTP_FROM`, `PUBLIC_FRONTEND_URL` e, se necessário, `SMTP_USER` e `SMTP_PASSWORD`. O servidor SMTP deve oferecer STARTTLS. Sem essa configuração, a API informa que a recuperação não está disponível. Em produção, `PUBLIC_FRONTEND_URL` deve usar HTTPS e apontar para a interface. As instruções de recuperação expiram em 30 minutos.

Login, recuperação e redefinição limitam tentativas por endereço e rota no processo da API. Os padrões são 10 tentativas em 60 segundos, ajustáveis com `AUTH_RATE_LIMIT` e `AUTH_RATE_WINDOW_SECONDS`. Para origens da interface em um endereço diferente dos endereços locais do Vite, configure `FRONTEND_ORIGINS` com os endereços completos separados por vírgula.

### Verificação local

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-test.txt
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

Para a suíte de integração, configure `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER` e `MYSQL_PASSWORD` para uma instância MySQL de teste com permissão de criar e apagar bancos. Os testes usam bancos descartáveis próprios e um transporte de email simulado.

```powershell
$env:MYSQL_INTEGRACAO = '1'
.\.venv\Scripts\python.exe -m unittest discover -s tests/integracao -v
```

No diretório `frontend`, execute `pnpm test` para o fluxo de interface e `pnpm run build` para compilar.
