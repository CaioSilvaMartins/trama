# Roteiro do Trama

Atualizado em 10 de dezembro de 2026. O Trama é uma aplicação de streaming para portfólio, com React, TypeScript e Vite no frontend, FastAPI no backend e MySQL 8 com migrações versionadas. O objetivo da primeira versão é demonstrar catálogo, conta, preferências, plano, reprodução e administração. Os planos são demonstrativos, sem cobrança. Pagamentos e DRM ficam para uma evolução posterior.

## Retomar em outro chat

- Repositório [CaioSilvaMartins/trama](https://github.com/CaioSilvaMartins/trama). Confira `git status --short --branch`, o histórico local e as referências remotas antes de editar. Preserve alterações locais e commits existentes.
- A `main` contém a migração 003 e o player com retomada, limite de reproduções simultâneas, variantes SD, HD e 4K e a correção de progresso após redução de plano. O trabalho de **Continuar assistindo** está na branch `codex/continuar-assistindo`, criada sobre o merge da entrega 4K. [Pull request #6](https://github.com/CaioSilvaMartins/trama/pull/6)
- O aceite da entrega de limites e SD/HD cobriu 33 testes React, 10 testes unitários do backend, 36 testes de integração MySQL e o build. O QA verificou duas abas, liberação de vaga e troca SD/HD com posição preservada no Brave. Também reproduziu as duas ordens de fechamento após redução de plano e conferiu a retomada em 18,75 s após a correção.
- As migrações até 004 foram validadas em MySQL descartável. A última situação registrada deixa a aplicação das migrações na base principal e o envio por SMTP real pendentes. O projeto também está pendente de publicação em um ambiente público.

## 4K no player

O clipe demonstrativo de 30 segundos tem versões SD, HD e 4K, renderizada em 3840 × 2160. A carga vincula um único clipe a um filme para testar o fluxo. A [documentação de reprodução](../README.md#reprodução-demonstrativa-e-progresso) descreve a disponibilidade por plano e a renderização da variante 4K.

### Critérios de aceite

1. O plano Premium desta carga oferece 4K quando o arquivo estiver disponível. Básico e Padrão mantêm as opções atuais conforme o plano. Se o arquivo 4K faltar, SD e HD disponíveis continuam funcionando.
2. O backend valida a qualidade em requisições diretas de mídia, inclusive em pedidos de intervalos de bytes e após uma troca de plano. Continuam valendo sessão válida, assinatura vigente, país da conta e limite simultâneo.
3. Trocar para 4K ou voltar para SD/HD preserva a posição, o estado de reprodução, a sessão e a vaga do player. Sair e voltar à ficha continua retomando o ponto salvo.
4. O QA confere a resolução do arquivo, a seleção pelo teclado, os casos de acesso negado e a troca de qualidade com o clipe rodando em navegador. Os testes anteriores de progresso, concorrência e redução de plano continuam passando.

O aceite de 4K cobriu 34 testes React, 10 testes unitários do backend, 38 testes em MySQL descartável e o build. O QA confirmou em Chromium a seleção por teclado com o vídeo em reprodução, o mesmo slot após trocar de qualidade, a retomada da posição, as opções de cada plano e a redução de Premium para Padrão em duas abas. O seletor manteve o foco visível em uma tela de 360 px.

Pontos de entrada para a tarefa: [API de reprodução](../backend/playback.py), [componente do player](../frontend/src/Playback.tsx), [cliente HTTP](../frontend/src/api.ts), [testes de reprodução no MySQL](../tests/integracao/test_reproducao_mysql.py) e [testes React](../frontend/src/App.test.tsx). Use os clipes originais em `media/` como referência de duração e conteúdo.

## O que já funciona

| Etapa | Estado atual |
| --- | --- |
| 1. Fundação | Ambiente local, DDL acadêmico, gerador de dados e executor de migrações. A migração 001 cria as tabelas de acesso, a 002 dá precisão de microssegundos às assinaturas, a 003 cria as tabelas do player e a 004 registra quando o ponto salvo mudou. |
| 2. Catálogo | Carrosséis por gênero, busca paginada, “Ver todos”, filtros e detalhes. Visitante pode selecionar país. Após login, a API aplica o país da conta e a interface oculta o seletor. Ao trocar de sessão, a página volta a 1 e respostas antigas são descartadas. |
| 3. Contas | Cadastro, login, logout, conta e recuperação. Sessões bearer revogáveis e perfil cliente por padrão. Recuperação verificada com transporte simulado. |
| 4. Preferências | Favoritos, coleção pessoal, notas de 1 a 5 e média pública. Uma associação de cada tipo por conta e filme. |
| 5. Assinaturas | Contratação, troca, cancelamento e histórico em Minha conta. Operações imediatas em UTC. |
| 6. Reprodução | Clipe original protegido por assinatura e país, retomada, faixa Continuar assistindo, slots por plano e variantes SD, HD e 4K. Integração dos eventos reais às estatísticas prevista. |

## Decisões que orientam as próximas mudanças

- **País e conta.** A API deriva a identidade e o país da sessão autenticada. O filtro público de país vale para visitantes. A autorização de reprodução usa disponibilidade do filme, país da conta e plano vigente. O país registrado na sessão de reprodução preserva a informação histórica. Veja [arquitetura de países](arquitetura-paises.md) para as regras de disponibilidade e a evolução temporal.
- **Assinaturas.** A conta pode existir sem plano. A vigência usa intervalo com início inclusivo e término exclusivo. Uma troca encerra o plano anterior e inicia o novo no mesmo instante, com trava por conta e histórico preservado. Datas legadas passaram a representar meia-noite UTC de suas datas originais.
- **Mídia.** O backend libera o clipe por endpoint privado com cookie HttpOnly vinculado à sessão de reprodução. A URL aceita pedidos de trechos por HTTP Range. O player usa a mesma origem da API. Consulte o [contrato de reprodução e a configuração do cookie](../README.md#reprodução-demonstrativa-e-progresso).
- **Progresso e simultaneidade.** Cada player ocupa uma vaga conforme o plano. Repetir a abertura com o mesmo UUID reaproveita a sessão. Revogação, encerramento e 60 segundos de inatividade liberam vagas. Após reduzir o plano, as sessões válidas mais antigas têm prioridade. Eventos repetidos ou atrasados são ignorados. Avançar ou voltar no vídeo pode atualizar a posição quando a sequência avança. O fechamento de uma aba excedente preserva o progresso do player autorizado.
- **Dados de uso.** As novas sessões e posições ficam em `reproducao` e `progresso_reproducao`. As consultas acadêmicas ainda usam seus dados legados. Preserve os dados existentes ao aplicar migrações e use a base de demonstração para testes e carga fictícia.

## Executar e verificar

O [README](../README.md#preparação-e-execução-local) contém os comandos completos. Use a raiz do repositório para o backend, o executor `python -m scripts.migrar_mysql` e os testes Python. Use `frontend/` para `pnpm install --frozen-lockfile`, `pnpm run dev`, `pnpm test` e `pnpm run build`.

Na carga padrão, `TRAMA_DEMO_FILM_ID=5` vincula o clipe a **O Jardim das Estrelas**, disponível no Brasil. Para testar no navegador, use uma conta de demonstração do Brasil e ative um plano. Em outra base, confirme o ID do filme e a disponibilidade. As demonstrações abertas em chats anteriores eram processos temporários locais. Suba novamente o ambiente se a URL antiga estiver indisponível.

Para integração, aponte `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER` e `MYSQL_PASSWORD` para uma instância de teste com permissão de criar e apagar bancos. Defina `MYSQL_INTEGRACAO=1` e rode `python -m unittest discover -s tests/integracao -v`. A suíte cria bases descartáveis. Para testes unitários do backend, instale `backend/requirements-test.txt` e rode `python -m unittest discover -s backend/tests -v`. Mantenha credenciais no ambiente local.

## Fluxo de trabalho

Use somente os subagentes **Dev** e **QA**, ambos `gpt-6.2-sol` com esforço `medium`. Se os agentes do chat anterior estiverem indisponíveis, recrie apenas esses dois papéis com a mesma configuração.

1. **Dev** lê o repositório, comunica critérios de aceite antes de editar, implementa e roda testes focados na mudança. Entrega ao QA os arquivos, os critérios, os resultados e as limitações.
2. **QA** inspeciona o diff, verifica de forma independente o fluxo principal, erros, bordas e regressões e roda a suíte completa para o aceite. Quando houver interface, confere teclado e responsividade. Após uma correção, rechecagem só das áreas afetadas, evitando repetir verificações avulsas. Registra defeitos com gravidade, passos, resultado esperado e observado. As correções de produção ficam com o Dev.
3. **Dev e QA** repetem correção e validação até um parecer **APROVADO**. QA usa **REPROVADO** para requisito que falhou e **BLOQUEADO** quando faltam condições para verificar.
4. **Coordenador** confirma as evidências e publica commits por mudança coerente na branch de trabalho. A integração à `main` segue a aprovação do usuário.

Use as skills pertinentes ao trabalho quando estiverem disponíveis no ambiente, como `vercel-react-best-practices` para React, `web-design-guidelines` para auditoria visual, `systematic-debugging` para falhas e `verification-before-completion` para o aceite. A disponibilidade de skills locais depende do computador.

## Continuar assistindo

A faixa do catálogo autenticado exibe títulos reproduzíveis com ponto salvo maior que zero e menor que a duração do vídeo, na ordem da alteração do ponto salvo mais recente. O cartão abre o player na posição retornada pela reprodução. Ao voltar da ficha, o catálogo aguarda o encerramento ou a conclusão pendente antes de consultar a faixa. Quando o último título é concluído, a faixa desaparece.

O aceite cobriu 35 testes React, 10 testes unitários do backend, 41 testes em MySQL descartável e o build. No Brave, o QA abriu o cartão por teclado em uma tela de 360 px e confirmou o foco no vídeo e a retomada em 11,936 s. Os testes React e MySQL confirmaram a remoção após a conclusão.

## Próxima etapa — Administração e indicadores

Criar acesso administrativo para gerenciar filmes, gêneros, capas, vídeos e disponibilidade por país. Validar uploads, registrar alterações e ligar os eventos reais de reprodução aos indicadores de consumo.

## Etapas posteriores

1. **Etapa 8 — Verificação integrada.** Conferir conta, catálogo, autorização, histórico, player e administração juntos. Validar concorrência, falhas, teclado, telas menores, consultas e credenciais. Validar também a entrega real de recuperação por email.
2. **Etapa 9 — Publicação.** Configurar hospedagem, HTTPS, segredos, migrações, testes automáticos, logs e backups com restauração verificada. Preparar uma conta demonstrativa limitada, imagens e vídeo de apresentação para o portfólio.

### Outros carrosséis futuros

| Faixa | Critério a validar |
| --- | --- |
| Favoritos da galera | Ordenar por número de contas distintas que favoritaram cada filme disponível. |
| Mais bem avaliados | Ordenar por média com amostra mínima de votos, usando quantidade de votos como desempate. |
| Vale a pena ver de novo | Para cada conta, usar filmes concluídos com sinais de interesse como favorito, nota alta ou nova reprodução. |
| Em alta | Medir o crescimento recente de espectadores distintos com consumo significativo. |
| Recomendações pessoais | Combinar tempo assistido por gênero, favoritos e notas. Respeitar disponibilidade por país e manter carrosséis por gênero quando o histórico for insuficiente. |
