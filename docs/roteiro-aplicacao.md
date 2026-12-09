# Roteiro de desenvolvimento da aplicação de streaming

*Da base de dados à primeira versão publicada*

Atualizado em 04/12/2026: estado da aplicação e divisão de trabalho entre agentes.

A estrutura atual de país e as próximas evoluções estão em [arquitetura-paises.md](arquitetura-paises.md). A divisão abaixo segue as nove etapas e distingue implementação existente de validação concluída.

O objetivo é desenvolver uma aplicação de streaming para portfólio, com interface, API, banco de dados e reprodução de vídeos autorizados. A implementação avança por funcionalidades completas: cada marco conecta frontend e backend e inclui verificações antes de iniciar o seguinte.

## Ponto de partida

O repositório contém os modelos, a criação de 11 tabelas MySQL, o gerador, sementes, consultas SQL e verificações de integridade. País é a unidade geográfica do cadastro e do catálogo.

O catálogo usa FastAPI e React e começa com carrosséis por gênero. Visitantes podem filtrar por país. Depois de entrar, faixas, busca paginada e detalhes usam o país cadastrado na conta. A seleção por país, o limite por faixa e a disponibilidade foram conferidos com MySQL. Na primeira versão do catálogo, o Chrome com largura de 390 px foi usado para verificar rolagem das faixas, foco do cartão, filtro, detalhes, “Ver todos” e busca.

Cadastro, login, logout e recuperação foram integrados no código. A API passou pelos testes com MySQL 8.0.46 descartável, inclusive de concorrência. A interface passou pelos testes com API simulada. No Chrome, o catálogo carregou e foi possível cadastrar, entrar, consultar a conta e sair com a API ligada ao MySQL de teste. A aplicação da migração no banco principal e a entrega por SMTP real permanecem pendentes.

Favoritos e avaliações estão disponíveis na ficha do filme. A coleção pessoal fica em Minha conta. A API passou pelo teste de isolamento entre contas e o fluxo de salvar, consultar e remover um favorito foi conferido no Chrome com MySQL de teste. Contratação demonstrativa, player, progresso e administração são os próximos marcos. As consultas analíticas precisam ser conferidas com cenários de resultado conhecido.

## Escopo da primeira versão

A primeira versão permitirá criar uma conta, explorar o catálogo por país, consultar detalhes, escolher um plano demonstrativo, favoritar, avaliar, assistir a vídeos autorizados e retomar a reprodução. A administração permitirá manter catálogo e mídia e acompanhar indicadores.

Os planos não terão cobrança real nesta versão. Pagamentos, renovação financeira, recomendação avançada e proteção de conteúdo por DRM ficam para evoluções posteriores. Hospedagem e armazenamento de mídia serão escolhidos antes da publicação, considerando custos e requisitos.

## Tecnologias propostas

A combinação abaixo é uma proposta de implementação. As versões e ferramentas de acesso ao banco serão definidas na preparação do ambiente.

| Camada | Proposta |
| --- | --- |
| Backend | Python com FastAPI e API documentada |
| Frontend | React com TypeScript e Vite |
| Dados | MySQL com migrações versionadas |
| Organização | Uma API modular e um frontend no mesmo repositório |

## Coordenação e divisão entre agentes

A coordenação permanece no chat principal. A revisão inicial das três áreas foi concluída. A rodada de implementação de contas/acesso foi iniciada com três novos subagentes, respeitando as fronteiras abaixo.

| Responsável | Área principal | Limite de edição nas próximas rodadas |
| --- | --- | --- |
| Coordenador | Prioridades, decisões de produto, contratos, integração e documentação | `README.md`, `docs/` e arquivos compartilhados de infraestrutura; revisa mudanças entre áreas |
| Backend | API, autenticação, permissões e regras de negócio | `backend/`, incluindo testes unitários e HTTP |
| Frontend | Interface, navegação, estados e acessibilidade | `frontend/`, incluindo testes de componentes e configuração do frontend |
| Dados/testes | Esquema, migrações, sementes, carga e cenários MySQL | `sql/`, `scripts/`, `seeds/` e testes de integração MySQL/concorrência em diretório próprio quando criados |

Os agentes compartilham os arquivos deste projeto. Esta divisão não cria branches ou worktrees isolados. Ninguém altera a área de outro agente sem coordenar antes; apenas o coordenador consolida o roteiro e os contratos. Testes da API pertencem ao backend, testes de componentes ao frontend e cenários MySQL/concorrência a dados/testes.

### Responsabilidades nas nove etapas

| Etapa | Backend | Frontend | Dados/testes | Integração e dependências |
| --- | --- | --- | --- | --- |
| 1. Preparação | Organizar conexão, configuração e contratos de erro | Organizar cliente HTTP, tipos e autenticação compartilhada | Definir baseline e execução controlada de migrações | Coordenador fecha contratos e procedimento reproduzível |
| 2. Catálogo | Consultar uma seleção limitada por gênero e país e manter a busca paginada | Apresentar carrosséis por gênero na página inicial e listagem na busca | Conferir filmes com vários gêneros e disponibilidade em cada país | Validar o catálogo atual durante a etapa de contas e entregar os carrosséis no marco do catálogo |
| 3. Contas | Autenticação, autorização, expiração e recuperação implementadas | Estados de acesso, cadastro, conta e recuperação testados com API simulada | Migrações e concorrência verificadas em MySQL descartável | Cadastro, login, conta e logout conferidos no Chrome com API e MySQL de teste. Entrega real por SMTP depende do ambiente |
| 4. Preferências | Operações autenticadas de favorito e nota | Controles nos detalhes e coleção pessoal | Unicidade, médias e requisições repetidas verificadas em MySQL | Fluxo de favorito, nota e coleção conferido no Chrome |
| 5. Assinaturas | Transações de contratação, troca e cancelamento | Planos, ações e histórico | Precisão temporal e cenários concorrentes sem sobreposição | Definir vigência antes de implementar as operações |
| 6. Reprodução | Autorizar mídia e registrar consumo/progresso | Player e retomada | Esquema de mídia, progresso, vigência e país histórico | Depende de contas, assinatura, disponibilidade e mídia autorizada |
| 7. Administração | Endpoints protegidos, manutenção e auditoria | Telas administrativas e indicadores | Conferir indicadores e justificar índices | Depende de permissões administrativas e contratos de catálogo/mídia |
| 8. Verificação | Corrigir falhas de API, segurança e regras | Corrigir falhas de interface e acessibilidade | Executar integração, integridade e concorrência | Coordenador confere os fluxos completos; testes também acompanham as etapas anteriores |
| 9. Publicação | Preparar execução, logs e configuração de produção | Build e conferência na hospedagem | Conferir migrações e recuperação operacional | Coordenador integra configuração, documentação e validação do ambiente publicado |

### Rodada de contas e acesso

O marco cobre preparação do banco e contas de acesso, com o catálogo existente como cenário de regressão.

| Tarefa | Responsável | Entrega e aceite | Dependência |
| --- | --- | --- | --- |
| CO-01 | Coordenador | Fechar contrato de sessão, erros e permissões; registrar decisões comuns às três áreas | Revisões desta rodada concluídas |
| DA-01 | Dados/testes | Preparar migrações para base nova e existente; reconhecer aplicação anterior e detectar aplicação parcial; preservar dados/IDs e não atribuir senhas aos clientes sintéticos | CO-01; executar inicialmente em ambiente MySQL de teste |
| BE-01 | Backend | Validar cadastro com país, login, conta, ausência/expiração de token, logout e redefinição de uso único com revogação; testes unitários/HTTP e integração coordenada | CO-01; integração com MySQL após DA-01 |
| FE-01 | Frontend | Compartilhar estado de autenticação; tratar 401 como sessão inválida, mas preservar sessão em falha de rede/503 e oferecer nova tentativa; testes de componentes | CO-01; estados e componentes podem avançar em paralelo com DA-01/BE-01 |
| IN-01 | Coordenador com os três agentes | Conferir o fluxo completo de contas e a regressão do catálogo; atualizar o estado das etapas 1, 2 e 3 com evidências | DA-01, BE-01 e FE-01 |

Uma conta pode existir antes da contratação de plano. A reprodução exigirá assinatura vigente. O verificador SQL usa o modo aplicação para aceitar contas sem assinatura e mantém a checagem de cobertura de assinaturas no modo de demonstração.

O frontend limpa a sessão quando a consulta à conta recebe `401`. Erro de rede ou `503` oferece nova tentativa com a sessão preservada. O CORS aceita GET e POST das origens locais do Vite e admite origens adicionais por configuração.

A recuperação de senha foi testada com transporte controlado e revogação das sessões após a redefinição. A entrega real depende de configuração e validação do serviço SMTP.

### Esforço, skills e evidências

Na revisão inicial, os agentes herdaram o modelo e o esforço do coordenador. Para a implementação, a configuração solicitada é Astra/Alto no chat coordenador, selecionada no aplicativo, e `gpt-6.2-sol` com esforço `high` nos três subagentes. Os parâmetros de modelo/esforço dos subagentes foram definidos explicitamente na criação, em vez de depender de herança. A seleção do modelo do chat principal é independente dessa configuração. A [documentação de subagentes](https://learn.chatgpt.com/docs/agent-configuration/subagents) explica o acompanhamento da atividade no aplicativo.

| Agente | Skill consultada na revisão inicial | Aplicação efetiva naquela revisão |
| --- | --- | --- |
| Backend | Nenhuma skill especializada de FastAPI/backend está disponível no catálogo da sessão | Leitura de código, contratos e testes existentes; não foi forçada uma skill de outro domínio |
| Frontend | `sites:sites`, arquivo `Sites/SKILL.md` da instalação | Consultada para verificar pertinência; o fluxo de criação/publicação não se aplica à revisão estática deste app React local |
| Dados/testes | Nenhuma skill especializada de MySQL/testes está disponível no catálogo da sessão | Leitura de esquema, migração, gerador e verificações; sem executar SQL nesta rodada |
| Coordenador | `openai-docs` e documentação oficial de subagentes | Conferência das regras de esforço e acompanhamento; consolidação neste roteiro |

Cada próxima tarefa deve informar no início escopo, arquivos sob sua responsabilidade, configuração de esforço conhecida e skills pertinentes. Uma skill aplicável deve ser lida e anunciada antes do uso. O relatório final deve distinguir skill consultada de aplicada, apontar evidências de código, alterações, testes executados e verificações pendentes. Ausência de uma skill especializada não será disfarçada com o uso de outra sem pertinência.

O coordenador revisa resultados e conflitos antes de integrar. Um agente informar que concluiu uma tarefa não substitui a conferência do critério de aceite. Nesta rodada, os agentes fizeram análise estática; as verificações anteriores do catálogo, compilação e integridade foram feitas pelo coordenador e não foram repetidas por eles.

### Skills instaladas para as próximas tarefas

Seleção instalada em 04/12/2026 na pasta pessoal de skills do Codex deste computador, fora do repositório. Elas ficam disponíveis a partir do próximo turno. Em outro computador, a instalação precisa ser repetida; atualizar o projeto pelo Git não instala essas skills.

| Skill | Responsável e momento de uso | Fonte instalada |
| --- | --- | --- |
| `vercel-react-best-practices` | Frontend: escrita, revisão e refatoração de React; aplicar as regras pertinentes a React/Vite, sem introduzir Next.js | [Vercel](https://github.com/vercel-labs/agent-skills/tree/5a37a6329fbad3666c3207392a6a7c0110e92efb/skills/react-best-practices) |
| `web-design-guidelines` | Frontend: revisão de interface, acessibilidade, formulários e interação | [Vercel](https://github.com/vercel-labs/agent-skills/tree/5a37a6329fbad3666c3207392a6a7c0110e92efb/skills/web-design-guidelines) |
| `ui-ux-pro-max` | Frontend: decisões de layout, tipografia, cores e experiência; preservar o produto e a identidade existentes durante ajustes pontuais | [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/tree/6bebbb93e759b849b259e86804f1b281aacd3ddc/.claude/skills/ui-ux-pro-max) |
| `systematic-debugging` | Qualquer agente: investigar causa de bugs, falhas de testes e integrações antes de corrigir | [Superpowers](https://github.com/obra/superpowers/tree/22f0b463e7a5e579904dd6211a520321035526f7/skills/systematic-debugging) |
| `verification-before-completion` | Todos os agentes e coordenador: exigir evidência antes de declarar uma entrega concluída | [Superpowers](https://github.com/obra/superpowers/tree/22f0b463e7a5e579904dd6211a520321035526f7/skills/verification-before-completion) |

A instalação não altera a aplicação, não aplica migrações nem substitui os testes. Os arquivos auxiliares foram conferidos, incluindo a referência de interface da Vercel e uma consulta local à base de UX do UI UX Pro Max. O registro da revisão inicial acima descreve as skills disponíveis naquela análise; a tabela desta seção vale para as próximas execuções. Nenhuma skill especializada de MySQL ou FastAPI foi acrescentada nesta seleção.

## Fundação e primeiro fluxo integrado

### Contrato de contas e acesso — CO-01

A conta pode ser criada antes da contratação. Cadastro não cria assinatura automática e não dá acesso à reprodução. Novas contas recebem somente perfil `cliente`; a promoção administrativa não é exposta no cadastro.

As sessões usam token bearer opaco, mantido em `sessionStorage` pela interface e armazenado apenas como hash no banco. A validade é de oito horas. Recuperação expira em 30 minutos, tem uso único e, ao redefinir a senha, revoga todas as sessões anteriores. O backend determina a identidade a partir do token, sem aceitar um ID de cliente enviado como autorização.

| Operação | Entrada e resposta | Falhas esperadas |
| --- | --- | --- |
| `POST /api/cadastro` | Nome, email, data de nascimento, senha de 10 a 128 caracteres e `id_pais`; `201` com mensagem | `422` para dados/país inválidos; `409` para conflito de email |
| `POST /api/login` | Email e senha; `200` com `token`, `tipo: bearer` e `expira_em_segundos: 28800` | `422` para formato inválido; `401` genérico para credenciais incorretas |
| `GET /api/conta` | Token; `200` com id, nome, email, país e perfil | `401` para sessão inválida/expirada; `503` para indisponibilidade do serviço |
| `POST /api/logout` | Token; `204` após revogação | `401` permite limpar sessão local já inválida; falhas transitórias não devem ser confundidas com expiração |
| `POST /api/recuperacao` | Email; `200` com a mesma mensagem para conta existente ou inexistente | `422` para email inválido; `503` para serviço SMTP indisponível, sem revelar existência da conta |
| `POST /api/redefinir-senha` | Token e nova senha; `200` com mensagem | `400` para token inválido, expirado ou reutilizado; `422` para senha inválida |

Operações protegidas por perfil retornam `403` quando a identidade não tem permissão. Login, recuperação e redefinição terão limitação básica configurável de tentativas, com `429` ao exceder o limite. O endereço de origem não será obtido de um cabeçalho arbitrário enviado pelo cliente. A estratégia inicial por processo não equivale a uma proteção distribuída para produção.

A interface mantém autenticação compartilhada. Apenas `401` invalida a sessão automaticamente; erro de rede ou `503` preserva o token e permite tentar de novo. Testes de recuperação usam transporte controlado, sem envio de emails externos. CORS permite os métodos/cabeçalhos necessários nas origens locais aprovadas, com configuração explícita para outras origens.

### Etapa 1 Definição do produto e preparação

Fechar os fluxos da primeira versão e preparar uma estrutura que permita desenvolver e executar a aplicação de forma repetível.

Definir perfis de cliente e administrador, telas, navegação e respostas da API.

Organizar backend, frontend, configuração por ambiente e testes no repositório.

Introduzir migrações e planejar os dados de acesso, mídia, progresso e sessões. Preservar dados existentes e distinguir dados de demonstração dos dados de uso.

**Critério de conclusão:** Um ambiente novo consegue iniciar a estrutura da aplicação e preparar o banco por um procedimento documentado.

### Etapa 2 Catálogo conectado ao banco

Entregar a primeira funcionalidade completa usando os filmes e relacionamentos já existentes.

Backend com listagem paginada, busca por título, filtros por gênero e país e detalhes do filme.

A página inicial oferece um carrossel horizontal por gênero com até oito títulos disponíveis no país selecionado. Cada faixa traz o nome do gênero e a ação “Ver todos” para abrir a listagem paginada daquele gênero. A busca por título cobre o catálogo do país e pode ser combinada com o filtro de gênero. Abrir um cartão leva aos detalhes do filme.

Omitir gêneros vazios. Um filme associado a dois gêneros pode aparecer nas duas faixas e deve aparecer uma única vez em cada uma. Carregar apenas os títulos necessários à página inicial. Permitir percorrer cada faixa por toque e teclado.

Tratar carregamento, ausência de resultados, parâmetros inválidos e falhas da API. Verificar navegação no celular e no computador.

**Critério de conclusão.** Com dados do MySQL, trocar o país atualiza todas as faixas. “Ver todos” preserva o país e abre o gênero correto. A busca combina os filtros com a paginação e os carrosséis funcionam também para visitantes.

### Etapa 3 Contas e controle de acesso

Implementar identificação dos usuários e proteção das operações antes de introduzir informações pessoais e alterações de conta.

Construir cadastro, login, logout e recuperação de acesso, com senha armazenada como hash.

Definir a estratégia de sessão, expiração e revogação, além das permissões por perfil.

Integrar telas de acesso e área da conta. Verificar que um cliente não acessa nem altera dados privados de outro.

**Critério de conclusão:** Os fluxos de acesso funcionam e as permissões são conferidas no backend, inclusive quando uma requisição é feita fora da interface.

## Preferências assinaturas e reprodução

### Etapa 4 Favoritos e avaliações

Transformar as associações já previstas no banco em operações disponíveis nas telas de filmes e na área pessoal.

Permitir favoritar, remover favorito e listar a coleção por data.

Permitir avaliar e alterar a nota, mantendo uma avaliação atual por cliente e filme.

Exibir média e quantidade de avaliações e validar notas de 1 a 5, duplicidade e autorização.

**Critério de conclusão:** As alterações persistem após recarregar a página e cada usuário modifica apenas suas próprias preferências.

### Etapa 5 Planos e histórico de assinaturas

Implementar contratação demonstrativa, mudança e cancelamento de plano, com regras garantidas pela aplicação.

Definir quando uma troca ou cancelamento entra em vigor e adequar a precisão das datas.

Encerrar o período anterior e criar uma nova assinatura em transação, preservando o histórico.

Impedir sobreposição e inconsistências em solicitações concorrentes. Apresentar plano atual, situação e histórico na interface.

A contratação, a troca e o cancelamento têm efeito imediato no relógio UTC do MySQL. A API adquire uma trava por cliente antes de ler a vigência e registrar alterações. O período usa início inclusivo e término exclusivo. A troca usa um único instante para as duas operações. A migração 002 preserva os IDs, converte as datas legadas para meia-noite UTC e permite operações com precisão de microssegundos. Os planos vêm da carga existente e têm valores demonstrativos.

**Critério de conclusão:** Trocas e cancelamentos respeitam a vigência e preservam registros anteriores, inclusive diante de solicitações simultâneas.

### Etapa 6 Reprodução e progresso

Adicionar reprodução de vídeos autorizados e registrar o consumo a partir de eventos da aplicação.

O primeiro marco usa um clipe demonstrativo local, servido por um endpoint privado que valida a conta, a vigência da assinatura e a disponibilidade no país. O player registra início, encerramento e progresso em tabelas próprias, preserva o ponto para retomada e aceita buscas no vídeo sem confundir uma posição menor com uma atualização antiga. A reprodução registra o país no momento do início.

Definir armazenamento e entrega de mídia; manter no MySQL os metadados e as referências aos arquivos.

Autorizar acesso conforme assinatura, disponibilidade por país e qualidade permitida.

O clipe tem variantes SD e HD, protegidas pelo limite de qualidade do plano. O limite simultâneo conta um slot por player da conta. Slots expiram por inatividade ou revogação do login, e reduções no limite dão prioridade às reproduções mais antigas. A integração dos eventos reais às consultas de consumo permanece pendente.

A próxima entrega acrescentará uma variante 4K (2160p) ao clipe demonstrativo. O seletor exibirá 4K apenas quando a mídia estiver disponível nessa resolução e o plano vigente permitir. A API conferirá a permissão em cada pedido de mídia. A troca entre qualidades deve preservar a posição do vídeo e a mesma vaga de reprodução.

**Critério de conclusão:** Um usuário autorizado consegue assistir, sair e continuar de onde parou, com progresso e histórico coerentes.

## Administração verificação e publicação

### Etapa 7 Administração e indicadores

Disponibilizar manutenção do catálogo e acompanhamento do consumo com acesso restrito.

Criar telas e operações para filmes, gêneros, capas, vídeos e disponibilidade por país.

Adaptar as consultas SQL validadas para rankings, horas assistidas e distribuição de qualidade.

Validar uploads e permissões; registrar alterações administrativas relevantes.

**Critério de conclusão:** A administração mantém o catálogo pela interface e os indicadores correspondem aos dados conferidos.

### Etapa 8 Verificação integrada

Os testes acompanham todas as etapas. Antes de publicar, executar uma revisão conjunta dos fluxos e de suas falhas.

Testar cadastro, acesso, preferências, assinaturas e reprodução, incluindo acesso indevido e concorrência.

Conferir acessibilidade, navegação por teclado, estados de erro e uso em diferentes telas.

Medir consultas com dados representativos, justificar índices e revisar credenciais, limitação de requisições e exposição de dados.

**Critério de conclusão:** Os fluxos centrais possuem testes reproduzíveis e os problemas identificados na revisão foram corrigidos.

### Etapa 9 Publicação da primeira versão

Preparar o ambiente público e a documentação para executar, demonstrar e manter o produto.

Configurar hospedagem, HTTPS, segredos por ambiente, migrações e testes automáticos.

Disponibilizar logs, acompanhamento de falhas e backup com restauração verificada.

Publicar a aplicação, preparar conta demonstrativa limitada e atualizar README, arquitetura, imagens e vídeo de apresentação.

**Critério de conclusão:** A aplicação está acessível, os principais fluxos foram verificados no ambiente publicado e existe um procedimento de manutenção e recuperação.

## Evolução futura dos carrosséis

Após as etapas de preferências e reprodução, acrescentar carrosséis personalizados para contas com histórico. A ordenação deve considerar o tempo assistido por gênero, os gêneros dos filmes que a pessoa favoritou e as notas atribuídas. Uma nota baixa deve reduzir a afinidade com títulos semelhantes. Os pesos serão definidos e validados com exemplos de históricos conhecidos.

Aplicar a disponibilidade por país também às recomendações. Visitantes e contas com histórico insuficiente continuam vendo os carrosséis por gênero. Validar com duas contas do mesmo país e de gostos diferentes para conferir se a seleção responde ao histórico de cada uma.

Acrescentar faixas que usem as interações registradas para cada filme. Nas faixas coletivas, exibir apenas filmes disponíveis no país selecionado e usar métricas agregadas.

| Faixa | Sinal para seleção e ordenação |
| --- | --- |
| Continuar assistindo | Filmes da conta com progresso salvo maior que zero e reprodução ainda incompleta, ordenados pela atividade mais recente |
| Favoritos da galera | Número de contas distintas que favoritaram cada filme |
| Mais bem avaliados | Média das notas com um mínimo de avaliações, usando a quantidade de votos como desempate |
| Vale a pena ver de novo | Para cada conta, filmes já concluídos com sinais de interesse como favorito, nota alta ou nova reprodução |
| Em alta | Crescimento recente de espectadores distintos com consumo significativo |

As faixas de favoritos e notas dependem da etapa de preferências. Reassistidos e tendências dependem de eventos de reprodução e progresso. Definir janelas de tempo e amostras mínimas com cenários conhecidos antes de expor os rankings. Quando faltarem dados, manter os carrosséis por gênero disponíveis.

O carrossel “Continuar assistindo” ficará na página inicial da conta e só aparece enquanto houver pelo menos um filme incompleto disponível para ela. Selecionar um título abre o player no ponto salvo, sujeito à mesma autorização de reprodução da ficha. Ao concluir o filme, ele sai da faixa. Quando o último filme incompleto sair, a faixa desaparece.

## Fluxo de commits

O coordenador publica no GitHub cada mudança coerente após revisar o diff e executar as verificações pertinentes. Uma correção acompanha seu teste de regressão no mesmo commit. Decisões de produto podem ser publicadas no roteiro antes da implementação. Ao alternar de computador, atualizar a branch com `git pull --ff-only` antes de começar a editar.

## Próxima ação

Implementar 4K no player demonstrativo antes do carrossel “Continuar assistindo”. Em seguida, avançar na integração dos eventos do player com as consultas de consumo e nas operações de administração. Aplicar as migrações no ambiente de desenvolvimento quando for usar o banco principal e validar a entrega de email quando houver um serviço SMTP configurado.
