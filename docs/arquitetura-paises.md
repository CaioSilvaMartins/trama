# Países, disponibilidade e consumo

País é a entidade geográfica usada pelo catálogo, cadastro e indicadores. O DDL acadêmico define onze tabelas. As migrações da aplicação acrescentam, entre outras, as tabelas de reprodução e progresso.

## Estrutura adotada agora

| Elemento | Estrutura e significado |
| --- | --- |
| `pais` | `id`, `codigo` único e `nome`; a semente contém BR/Brasil e PT/Portugal |
| `cliente.id_pais` | FK obrigatória para o país da conta |
| `filme_pais` | Associação N:N com PK composta por `id_filme` e `id_pais`; define disponibilidade |
| `reproducao.id_pais` | FK para o país do catálogo autorizado no início da sessão do player |

País é uma entidade com identidade própria. Não há coluna `pais.pais`: código e nome identificam e apresentam o país. A API usa IDs nas referências e filtros; `codigo` é o código estável de cadastro, como BR ou PT.

```mermaid
erDiagram
    PAIS ||--o{ CLIENTE : pais_da_conta
    PAIS ||--o{ FILME_PAIS : oferece
    FILME ||--|{ FILME_PAIS : disponibilidade
    CLIENTE ||--o{ SESSAO : inicia
    FILME ||--o{ SESSAO : reproduzido
```

O gerador mantém ao menos um país por filme. A FK isolada não garante esse mínimo; a verificação da carga confere a regra. Filmes sem oferta vigente poderão ser admitidos quando a disponibilidade temporal for implementada.

## Contrato implementado nos arquivos

| Operação | Contrato |
| --- | --- |
| `GET /api/paises` | Retorna `id`, `codigo` e `nome`, ordenados por nome |
| `GET /api/carrosseis?pais=1` | Aplica a disponibilidade por país antes de selecionar os títulos de cada gênero |
| `GET /api/filmes?pais=1` | Combina disponibilidade por país com busca, gênero e paginação |
| `GET /api/filmes/{id}?pais=1` | Aplica a mesma disponibilidade aos detalhes |
| `POST /api/cadastro` | Recebe `id_pais`; valida a existência do país antes de criar o cliente |
| `GET /api/conta` | Inclui `id_pais` do cliente autenticado |
| `POST /api/filmes/{id}/reproducoes` | Exige sessão de conta válida, assinatura vigente e disponibilidade no país da conta |
| `GET /api/reproducoes/{id}/midia` | Exige o cookie privado da reprodução e revalida as condições de acesso |

O cadastro mostra países e a interface consulta `/api/paises`.

Visitantes podem escolher um país ou consultar a união do catálogo em “Todos os países”. Ao entrar, o seletor desaparece e a API aplica o país do cadastro aos carrosséis, à listagem e aos detalhes, mesmo se a requisição informar outro país válido. Cabeçalho de autorização inválido recebe `401`.

A disponibilidade do clipe demonstrativo usa a associação `filme_pais`. A sessão registra o país no início em `reproducao.id_pais`. Esse país representa o mercado autorizado a partir do cadastro.

País e idioma são dados independentes. País também não muda automaticamente moeda ou preço dos planos; preços por país exigirão uma modelagem própria.

## Evolução da disponibilidade e das sessões

1. Acrescentar `inicio_em` e `fim_em` à disponibilidade por filme e país. Usar UTC e intervalo `[início, término)`. Término ausente representa período aberto. Evitar intervalos sobrepostos para o mesmo filme e país, inclusive em alterações concorrentes.
2. Registrar a referência à oferta temporal usada na sessão. A referência deve corresponder ao filme e ao país da reprodução.
3. Aplicar a qualidade do plano e o término da oferta temporal às autorizações de mídia.
4. Implementar alteração auditada do país da conta, inicialmente restrita à administração. Preservar o país das sessões anteriores e o plano da conta.

## Levantamento de dados

O país é a unidade geográfica dos relatórios demonstrativos.

Relatórios acadêmicos que agrupam sessões por `cliente.id_pais` refletem o cadastro atual. A integração futura dos eventos do player às consultas de consumo usará o país do catálogo registrado em cada reprodução. Esse dado representará o mercado autorizado.

Não inferir localização histórica com base no cadastro atual sem identificar a inferência.

## Dados da demonstração

A semente contém dois países, Brasil e Portugal. Cada cliente referencia um país e cada título possui uma ou mais associações em `filme_pais`.

O gerador cria dados de demonstração com semente controlada e exige tabelas vazias. Não deve ser executado para completar uma base populada.

As consultas 1, 5 e 8 usam país. A 5 considera consumo global dos títulos disponíveis no país selecionado; a 8 usa o país atual dos clientes.

## Verificações necessárias

- Listagem e detalhes aplicam o mesmo país; busca, gênero e paginação continuam combinados.
- Filmes disponíveis em dois países aparecem uma única vez na visão global.
- Cadastro aceita país existente e recusa referência inválida; os dados da conta devolvem `id_pais`.
- Gerador e carga usam `pais`, `filme_pais` e FKs consistentes. Cada sessão gerada usa um filme disponível no país do cliente.
- Executar API e interface com os dois países e conferir as consultas sobre dados conhecidos.
- Ao introduzir ofertas temporais, validar fronteiras, concorrência e preservação do país histórico conforme o planejamento acima.
