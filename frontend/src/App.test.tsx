import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import type { Assinaturas, PeriodoAssinatura, Plano } from './api';

const profile = {
  id: 210,
  nome_completo: 'Ana Teste',
  email: 'ana@example.test',
  id_pais: 1,
  perfil: 'cliente',
};
const password = 'senha-de-teste';
const bearer = 'sessao-simulada';
const resetToken = 'recuperacao-simulada-de-uso-unico';
const fetchMock = vi.fn<typeof fetch>();
const demoPlans: Plano[] = [
  { id: 1, nome: 'Básico', valor_mensal: 19.90, quantidade_dispositivos: 1, qualidade_maxima: 'SD' },
  { id: 2, nome: 'Premium', valor_mensal: 49.90, quantidade_dispositivos: 4, qualidade_maxima: '4K' },
];
const emptySubscriptions: Assinaturas = { planos: demoPlans, vigente: null, historico: [] };

type Handler = (path: string, request: RequestInit | undefined, url: URL) => Response | Promise<Response> | undefined;

function setupFetch(handler: Handler) {
  fetchMock.mockImplementation(async (input, request) => {
    const url = new URL(String(input), window.location.origin);
    const response = handler(url.pathname, request, url);
    if (response) return response;
    switch (url.pathname) {
      case '/api/paises':
        return Response.json([{ id: 1, codigo: 'BR', nome: 'Brasil' }]);
      case '/api/generos':
        return Response.json([]);
      case '/api/carrosseis':
      case '/api/continuar-assistindo':
        return Response.json([]);
      case '/api/assinaturas':
        return Response.json(emptySubscriptions);
      case '/api/filmes':
        return Response.json({ itens: [], total: 0, pagina: 1, por_pagina: 12 });
      default:
        return Response.json({ detail: 'Solicitação inesperada no teste.' }, { status: 500 });
    }
  });
}

function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole('button', { name }));
}

function fill(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label, { selector: 'input, select' }), { target: { value } });
}

function authHeader(request?: RequestInit) {
  return new Headers(request?.headers).get('Authorization');
}

function callsTo(endpoint: string) {
  return fetchMock.mock.calls.filter(([url]) => String(url) === `/api/${endpoint}`);
}

function pendingResponse() {
  let respond!: (result: Response) => void;
  const promise = new Promise<Response>((resolve) => { respond = resolve; });
  return { promise, respond };
}

beforeEach(() => {
  window.history.replaceState(null, '', '/');
  sessionStorage.clear();
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('assinaturas demonstrativas', () => {
  it('contrata, troca e cancela, preservando os períodos na conta', async () => {
    sessionStorage.setItem('sessao', bearer);
    const initialAt = '2026-12-08T18:20:00.123456Z';
    const changedAt = '2026-12-08T18:21:00.123456Z';
    const canceledAt = '2026-12-08T18:22:00.123456Z';
    const initial: PeriodoAssinatura = { id: 101, id_plano: 1, inicio: initialAt, termino: null, situacao: 'vigente' };
    const premium: PeriodoAssinatura = { id: 102, id_plano: 2, inicio: changedAt, termino: null, situacao: 'vigente' };
    const finishedInitial: PeriodoAssinatura = { ...initial, situacao: 'encerrada', termino: changedAt };
    const finishedPremium: PeriodoAssinatura = { ...premium, situacao: 'encerrada', termino: canceledAt };
    let data = emptySubscriptions;
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path !== '/api/assinaturas') return;
      expect(authHeader(request)).toBe(`Bearer ${bearer}`);
      if (request?.method === 'PUT') {
        const { id_plano } = JSON.parse(String(request.body));
        data = id_plano === 1
          ? { ...data, vigente: initial, historico: [initial] }
          : { ...data, vigente: premium, historico: [premium, finishedInitial] };
      }
      if (request?.method === 'DELETE') {
        data = { ...data, vigente: null, historico: [finishedPremium, finishedInitial] };
      }
      return Response.json(data);
    });
    render(<App />);
    click('Minha conta');
    await screen.findByText('Sem plano vigente.');
    expect(screen.getByText(/Sem cobrança/)).toBeTruthy();
    expect(screen.getByText('Nenhuma assinatura no histórico.')).toBeTruthy();
    const plans = screen.getByRole('list', { name: 'Planos demonstrativos' });
    expect(within(plans).getAllByRole('listitem').map((item) => item.getAttribute('role'))).toEqual([
      'listitem', 'listitem',
    ]);

    click('Contratar Básico');
    await screen.findByText('Plano atual');
    click('Trocar para Premium');
    await screen.findByText('Encerrada');
    expect(screen.getByRole('heading', { name: 'Assinatura' })).toBe(document.activeElement);
    const history = screen.getByRole('list', { name: 'Histórico de assinaturas' });
    expect(within(history).getAllByRole('listitem').map((item) => item.getAttribute('role'))).toEqual([
      'listitem', 'listitem',
    ]);
    expect(history.querySelector(`time[datetime="${changedAt}"]`)).not.toBeNull();

    click('Cancelar assinatura');
    expect(screen.getByRole('button', { name: 'Manter plano' })).toBe(document.activeElement);
    click('Manter plano');
    expect(screen.queryByRole('button', { name: 'Confirmar cancelamento' })).toBeNull();
    expect(callsTo('assinaturas').map(([, request]) => request?.method)).toEqual(['GET', 'PUT', 'PUT']);
    click('Cancelar assinatura');
    click('Confirmar cancelamento');
    await screen.findByText('Assinatura cancelada.');
    expect(screen.getByText('Sem plano vigente.')).toBeTruthy();
    expect(screen.getAllByText('Encerrada')).toHaveLength(2);

    click(/Voltar ao catálogo/);
    click('Minha conta');
    await waitFor(() => expect(screen.getAllByText('Encerrada')).toHaveLength(2));
    expect(callsTo('assinaturas').map(([, request]) => request?.method)).toEqual(['GET', 'PUT', 'PUT', 'DELETE', 'GET']);
  });

  it('preserva o token em falha de leitura ou escrita e invalida a sessão em 401', async () => {
    sessionStorage.setItem('sessao', bearer);
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path !== '/api/assinaturas') return;
      if (request?.method === 'PUT') return new Response(null, { status: 503 });
      const attempts = callsTo('assinaturas').length;
      if (attempts === 1) return new Response(null, { status: 503 });
      if (attempts === 2) return Response.json(emptySubscriptions);
      return new Response(null, { status: 401 });
    });
    render(<App />);
    click('Minha conta');
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar a assinatura.');
    expect(sessionStorage.getItem('sessao')).toBe(bearer);

    click('Recarregar assinatura');
    await screen.findByRole('button', { name: 'Contratar Básico' });
    click('Contratar Básico');
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível confirmar a alteração.');
    expect(sessionStorage.getItem('sessao')).toBe(bearer);
    click('Recarregar assinatura');
    expect((await screen.findByRole('alert')).textContent).toContain('Sessão inválida ou expirada.');
    expect(sessionStorage.getItem('sessao')).toBeNull();
  });
});

describe('sessão de acesso', () => {
  it.each([
    ['503 sem JSON', () => new Response('Indisponível', { status: 503 })],
    ['falha de rede', () => Promise.reject(new TypeError('Falha de rede'))],
  ])('preserva a sessão em %s e permite consultar a conta novamente', async (_, fail) => {
    sessionStorage.setItem('sessao', bearer);
    setupFetch((path) => {
      if (path === '/api/conta') return callsTo('conta').length === 1 ? fail() : Response.json(profile);
    });
    render(<App />);
    click('Minha conta');

    expect(screen.getByRole('status').textContent).toContain('Carregando sua conta');
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar sua conta');
    expect(sessionStorage.getItem('sessao')).toBe(bearer);
    expect(screen.queryByRole('button', { name: 'Entrar' })).toBeNull();

    click('Tentar novamente');

    expect(await screen.findByRole('heading', { name: 'Olá, Ana Teste' })).toBeTruthy();
    expect(callsTo('conta').map(([, request]) => authHeader(request))).toEqual([
      `Bearer ${bearer}`, `Bearer ${bearer}`,
    ]);
  });

  it('apaga a sessão em 401 e deixa de exibir a conta anterior', async () => {
    sessionStorage.setItem('sessao', bearer);
    const expired = pendingResponse();
    setupFetch((path) => {
      if (path === '/api/conta') {
        return callsTo('conta').length === 1 ? Response.json(profile) : expired.promise;
      }
    });
    render(<App />);
    click('Minha conta');
    expect(await screen.findByText(profile.email)).toBeTruthy();

    click(/Voltar ao catálogo/);
    click('Minha conta');
    expect(screen.queryByText(profile.email)).toBeNull();
    await act(async () => expired.respond(new Response(null, { status: 401 })));

    expect(screen.getByRole('alert').textContent).toContain('Sessão inválida ou expirada');
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeTruthy();
    expect(sessionStorage.getItem('sessao')).toBeNull();
    expect(screen.queryByText(profile.email)).toBeNull();
  });

  it('entra e sai sem recarregar, com feedback e nova tentativa de logout após falha', async () => {
    const login = pendingResponse();
    const logout = pendingResponse();
    setupFetch((path) => {
      if (path === '/api/login') return login.promise;
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/logout') {
        return callsTo('logout').length === 1 ? new Response(null, { status: 503 }) : logout.promise;
      }
    });
    render(<App />);
    click('Minha conta');
    fill('Email', profile.email);
    fill('Senha', password);
    click('Entrar');

    expect(screen.getByRole('status').textContent).toContain('Enviando dados');
    expect((screen.getByRole('button', { name: 'Aguarde…' }) as HTMLButtonElement).matches(':disabled')).toBe(true);
    expect(JSON.parse(String(callsTo('login')[0][1]?.body))).toEqual({ email: profile.email, senha: password });
    await act(async () => login.respond(Response.json({ token: bearer, tipo: 'bearer', expira_em_segundos: 28800 })));
    expect(await screen.findByText(profile.email)).toBeTruthy();
    expect(sessionStorage.getItem('sessao')).toBe(bearer);

    click('Sair da conta');
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível encerrar');
    expect(sessionStorage.getItem('sessao')).toBe(bearer);
    click('Tentar sair novamente');
    expect(screen.getByRole('status').textContent).toContain('Encerrando sessão');
    await act(async () => logout.respond(new Response(null, { status: 204 })));

    expect(screen.getByRole('status').textContent).toContain('Sessão encerrada');
    expect(sessionStorage.getItem('sessao')).toBeNull();
    expect(screen.queryByText(profile.email)).toBeNull();
    expect((screen.getByLabelText('Email') as HTMLInputElement).value).toBe('');
    expect(callsTo('logout').map(([, request]) => authHeader(request))).toEqual([
      `Bearer ${bearer}`, `Bearer ${bearer}`,
    ]);
    click(/Voltar ao catálogo/);
    click('Minha conta');
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeTruthy();
  });

  it('limpa a sessão quando o logout responde 401', async () => {
    sessionStorage.setItem('sessao', bearer);
    setupFetch((path) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/logout') return new Response(null, { status: 401 });
    });
    render(<App />);
    click('Minha conta');
    fireEvent.click(await screen.findByRole('button', { name: 'Sair da conta' }));

    expect(await screen.findByRole('button', { name: 'Entrar' })).toBeTruthy();
    expect(sessionStorage.getItem('sessao')).toBeNull();
    expect(screen.queryByText(profile.email)).toBeNull();
  });

  it.each([
    [401, 'Email ou senha inválidos.'],
    [429, 'Muitas tentativas. Aguarde e tente novamente.'],
  ])('apresenta o erro de login %s sem criar sessão', async (status, message) => {
    setupFetch((path) => {
      if (path === '/api/login') return Response.json({ detail: 'Erro de login' }, { status });
    });
    render(<App />);
    click('Minha conta');
    fill('Email', profile.email);
    fill('Senha', password);
    click('Entrar');

    expect((await screen.findByRole('alert')).textContent).toBe(message);
    expect(sessionStorage.getItem('sessao')).toBeNull();
    expect(callsTo('conta')).toHaveLength(0);
  });

  it('associa a validação 422 ao campo correspondente e leva o foco até ele', async () => {
    setupFetch((path) => {
      if (path === '/api/login') {
        return Response.json({ detail: [{ loc: ['body', 'email'] }] }, { status: 422 });
      }
    });
    render(<App />);
    click('Minha conta');
    fill('Email', 'ana@exemplo');
    fill('Senha', password);
    click('Entrar');

    expect((await screen.findByRole('alert')).textContent).toBe('Informe um email válido.');
    const email = screen.getByLabelText('Email');
    expect(email.getAttribute('aria-invalid')).toBe('true');
    expect(document.activeElement).toBe(email);
  });
});

describe('cadastro e recuperação', () => {
  it('envia o ID do país e volta para o login depois do cadastro, sem criar sessão', async () => {
    setupFetch((path) => {
      if (path === '/api/cadastro') {
        return Response.json({ mensagem: 'Conta criada. Entre com seu email e senha.' }, { status: 201 });
      }
    });
    render(<App />);
    click('Minha conta');
    click('Criar conta');
    await screen.findByRole('option', { name: 'Brasil' });
    fill('Nome completo', profile.nome_completo);
    fill('Data de nascimento', '1990-01-01');
    fill('País', '1');
    fill('Email', profile.email);
    fill('Senha', password);
    click('Criar conta');

    expect(await screen.findByText('Conta criada. Entre com seu email e senha.')).toBeTruthy();
    expect(JSON.parse(String(callsTo('cadastro')[0][1]?.body))).toEqual({
      nome_completo: profile.nome_completo,
      data_nascimento: '1990-01-01',
      email: profile.email,
      senha: password,
      id_pais: 1,
    });
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeTruthy();
    expect((screen.getByLabelText('Senha') as HTMLInputElement).value).toBe('');
    expect(sessionStorage.getItem('sessao')).toBeNull();
    expect(callsTo('login')).toHaveLength(0);
  });

  it('permite corrigir o email após um cadastro duplicado', async () => {
    setupFetch((path) => {
      if (path === '/api/cadastro') return new Response(null, { status: 409 });
    });
    render(<App />);
    click('Minha conta');
    click('Criar conta');
    await screen.findByRole('option', { name: 'Brasil' });
    fill('Nome completo', profile.nome_completo);
    fill('Data de nascimento', '1990-01-01');
    fill('País', '1');
    fill('Email', profile.email);
    fill('Senha', password);
    click('Criar conta');

    expect((await screen.findByRole('alert')).textContent).toContain('Já existe uma conta');
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText('Email')));
    expect(sessionStorage.getItem('sessao')).toBeNull();
  });

  it('distingue falha de envio de recuperação e preserva a resposta genérica de sucesso', async () => {
    const generic = 'Se a conta existir, as instruções serão enviadas.';
    setupFetch((path) => {
      if (path === '/api/recuperacao') {
        return callsTo('recuperacao').length === 1
          ? new Response(null, { status: 503 })
          : Response.json({ mensagem: generic });
      }
    });
    render(<App />);
    click('Minha conta');
    click('Esqueci minha senha');
    fill('Email', profile.email);
    click('Enviar instruções');
    expect((await screen.findByRole('alert')).textContent).toContain('A recuperação está indisponível');

    click('Enviar instruções');
    expect(await screen.findByText(generic)).toBeTruthy();
  });

  it('redefine a senha pelo link, descarta sessão e não retém a credencial ao reabrir a conta', async () => {
    sessionStorage.setItem('sessao', bearer);
    window.history.replaceState(null, '', `/?recuperacao=${resetToken}&origem=email#inicio`);
    setupFetch((path) => {
      if (path === '/api/redefinir-senha') return Response.json({ mensagem: 'Senha alterada. Entre novamente.' });
    });
    render(<App />);
    expect(screen.getByRole('heading', { name: 'Defina uma nova senha' })).toBeTruthy();
    expect(window.location.search).toBe('?origem=email');
    expect(window.location.hash).toBe('#inicio');
    fill('Senha', password);
    click('Alterar senha');

    expect(await screen.findByText('Senha alterada. Entre novamente.')).toBeTruthy();
    expect(JSON.parse(String(callsTo('redefinir-senha')[0][1]?.body))).toEqual({ token: resetToken, senha: password });
    expect(callsTo('conta')).toHaveLength(0);
    expect(sessionStorage.getItem('sessao')).toBeNull();
    expect((screen.getByLabelText('Senha') as HTMLInputElement).value).toBe('');

    click(/Voltar ao catálogo/);
    click('Minha conta');
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Alterar senha' })).toBeNull();
    expect(callsTo('redefinir-senha')).toHaveLength(1);
  });

  it('oferece nova recuperação após link expirado ou já usado sem reenviá-lo', async () => {
    window.history.replaceState(null, '', `/?recuperacao=${resetToken}`);
    setupFetch((path) => {
      if (path === '/api/redefinir-senha') return new Response(null, { status: 400 });
    });
    render(<App />);
    fill('Senha', password);
    click('Alterar senha');

    expect((await screen.findByRole('alert')).textContent).toContain('expirou ou já foi usado');
    expect(screen.queryByRole('button', { name: 'Alterar senha' })).toBeNull();
    click('Solicitar novo link');
    expect(screen.getByRole('button', { name: 'Enviar instruções' })).toBeTruthy();
    await waitFor(() => expect(callsTo('redefinir-senha')).toHaveLength(1));
  });
});

it.each([
  [86, 0, '1h 26 min', 'Livre'],
  [45, 12, '45 min', '12 anos'],
  [60, 16, '1h', '16 anos'],
])('formata %i minutos e a classificação %i no catálogo', async (minutes, rating, duration, classification) => {
  const genre = { id: 7, tipo: 'Aventura' };
  const movie = { id: 24, titulo: 'Filme de teste', ano_lancamento: 2020, duracao: minutes };
  setupFetch((path) => {
    if (path === '/api/carrosseis') return Response.json([{ ...genre, itens: [movie] }]);
    if (path === '/api/filmes/24') return Response.json({
      ...movie, classificacao_indicativa: rating, generos: [genre],
      avaliacoes: { media: null, quantidade: 0 },
    });
  });
  const { container } = render(<App />);
  const card = await screen.findByRole('button', { name: /Filme de teste/ });
  expect(within(card).getByText(`2020 · ${duration}`)).toBeTruthy();
  fireEvent.click(card);
  await screen.findByRole('heading', { name: 'Filme de teste' });
  expect(container.querySelector('.meta')?.textContent).toBe(`2020 • ${duration} • ${classification}`);
});

it('mantém o filtro por país do catálogo ao abrir e fechar a conta', async () => {
  setupFetch(() => undefined);
  render(<App />);
  await screen.findByRole('option', { name: 'Brasil' });
  fill('País', '1');
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === '/api/carrosseis?pais=1')).toBe(true));

  click('Minha conta');
  click(/Voltar ao catálogo/);

  expect((screen.getByLabelText('País') as HTMLSelectElement).value).toBe('1');
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Minha conta' }));
});

it('atualiza os carrosséis pelo país e abre a lista paginada do gênero', async () => {
  const aventura = { id: 7, tipo: 'Aventura' };
  const movie = { id: 24, titulo: 'Uma longa viagem', ano_lancamento: 2020, duracao: 100 };
  setupFetch((path) => {
    if (path === '/api/generos') return Response.json([aventura]);
    if (path === '/api/carrosseis') return Response.json([{ ...aventura, itens: [movie] }]);
    if (path === '/api/filmes') return Response.json({ itens: [movie], total: 13, pagina: 1, por_pagina: 12 });
  });
  render(<App />);
  await screen.findByRole('option', { name: 'Brasil' });
  const row = await screen.findByRole('region', { name: 'Aventura' });
  expect(within(row).getByRole('button', { name: /Uma longa viagem/ })).toBeTruthy();
  expect(fetchMock.mock.calls.some(([url]) => String(url).startsWith('/api/filmes?'))).toBe(false);

  fill('País', '1');
  await screen.findByRole('region', { name: 'Aventura' });
  expect(callsTo('carrosseis')).toHaveLength(1);
  expect(fetchMock.mock.calls.some(([url]) => url === '/api/carrosseis?pais=1')).toBe(true);
  click('Ver todos: Aventura');
  await screen.findByText('13 resultados');
  expect(fetchMock.mock.calls.some(([url]) => url === '/api/filmes?pagina=1&genero=7&pais=1')).toBe(true);

  click(/Próxima/);
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === '/api/filmes?pagina=2&genero=7&pais=1')).toBe(true));
  fill('Buscar por título', 'viagem');
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === '/api/filmes?pagina=1&busca=viagem&genero=7&pais=1')).toBe(true));
  click(/Voltar aos gêneros/);
  await screen.findByRole('region', { name: 'Aventura' });
  expect((screen.getByLabelText('País') as HTMLSelectElement).value).toBe('1');
});

it('busca no catálogo do país sem exigir seleção de gênero', async () => {
  setupFetch(() => undefined);
  render(<App />);
  await screen.findByRole('option', { name: 'Brasil' });
  fill('País', '1');
  fill('Buscar por título', 'filme');
  await screen.findByText(/Nenhum filme encontrado/);
  expect(fetchMock.mock.calls.some(([url]) => url === '/api/filmes?pagina=1&busca=filme&pais=1')).toBe(true);
});

describe('catálogo pelo país da conta', () => {
  const genre = { id: 7, tipo: 'Aventura' };
  const visitante = { id: 24, titulo: 'Filme de Portugal', ano_lancamento: 2020, duracao: 100 };
  const brasil = { ...visitante, id: 52, titulo: 'Filme do Brasil' };

  it('aguarda a confirmação da sessão armazenada e envia bearer nos carrosséis, busca e detalhes', async () => {
    sessionStorage.setItem('sessao', bearer);
    const account = pendingResponse();
    setupFetch((path, request) => {
      if (path === '/api/conta') return account.promise;
      if (path === '/api/generos') return Response.json([genre]);
      if (path === '/api/filmes/52/preferencias') return Response.json({ favorito: false, nota: null });
      if (path === '/api/carrosseis') {
        expect(authHeader(request)).toBe(`Bearer ${bearer}`);
        return Response.json([{ ...genre, itens: [brasil] }]);
      }
      if (path === '/api/filmes') {
        expect(authHeader(request)).toBe(`Bearer ${bearer}`);
        return Response.json({ itens: [brasil], total: 1, pagina: 1, por_pagina: 12 });
      }
      if (path === '/api/filmes/52') {
        expect(authHeader(request)).toBe(`Bearer ${bearer}`);
        return Response.json({
          ...brasil, generos: [genre], avaliacoes: { media: null, quantidade: 0 },
        });
      }
    });
    render(<App />);
    expect(screen.getByRole('status').textContent).toBe('Carregando sua conta…');
    expect(callsTo('carrosseis')).toHaveLength(0);
    expect(screen.queryByLabelText('País')).toBeNull();

    await act(async () => account.respond(Response.json(profile)));
    await screen.findByRole('button', { name: /Filme do Brasil/ });
    expect(screen.queryByLabelText('País')).toBeNull();
    expect(screen.queryByText('HISTÓRIAS PARA DESCOBRIR')).toBeNull();
    expect(screen.getByText(/escolha seu próximo filme/)).toBeTruthy();
    click('Ver todos: Aventura');
    await screen.findByText('1 resultado');
    fill('Buscar por título', 'Brasil');
    fireEvent.click(await screen.findByRole('button', { name: /Filme do Brasil/ }));
    expect(await screen.findByRole('heading', { name: 'Filme do Brasil' })).toBeTruthy();
    const paths = fetchMock.mock.calls.map(([url]) => String(url));
    expect(paths).toEqual(expect.arrayContaining([
      '/api/carrosseis', '/api/filmes?pagina=1&genero=7', '/api/filmes?pagina=1&busca=Brasil&genero=7',
      '/api/filmes/52',
    ]));
    expect(paths.some((path) => path.includes('pais='))).toBe(false);
  });

  it('ignora respostas atrasadas da visão anterior ao entrar e sair', async () => {
    const antigosVisitante = pendingResponse();
    const antigosConta = pendingResponse();
    setupFetch((path, request) => {
      const privado = authHeader(request) === `Bearer ${bearer}`;
      if (path === '/api/paises') return Response.json([{ id: 2, nome: 'Portugal', codigo: 'PT' }]);
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/login') return Response.json({ token: bearer, tipo: 'bearer', expira_em_segundos: 28800 });
      if (path === '/api/logout') return new Response(null, { status: 204 });
      if (path === '/api/carrosseis') {
        if (privado) return Response.json([{ ...genre, itens: [brasil] }]);
        return antigosVisitante.promise;
      }
      if (path === '/api/filmes') {
        if (privado) return antigosConta.promise;
        return Response.json({ itens: [visitante], total: 1, pagina: 1, por_pagina: 12 });
      }
    });
    render(<App />);
    await screen.findByRole('option', { name: 'Portugal' });
    fill('País', '2');
    const carrosselVisitante = fetchMock.mock.calls.find(([url]) => url === '/api/carrosseis?pais=2')?.[1];
    expect(carrosselVisitante?.signal?.aborted).toBe(false);
    click('Minha conta');
    fill('Email', profile.email);
    fill('Senha', password);
    click('Entrar');
    await screen.findByText(profile.email);
    click(/Voltar ao catálogo/);
    await screen.findByRole('button', { name: /Filme do Brasil/ });
    expect(carrosselVisitante?.signal?.aborted).toBe(true);
    await act(async () => antigosVisitante.respond(Response.json([{ ...genre, itens: [visitante] }])));
    expect(screen.queryByRole('button', { name: /Filme de Portugal/ })).toBeNull();

    fill('Buscar por título', 'Filme');
    const buscaConta = fetchMock.mock.calls.find(([url]) => url === '/api/filmes?pagina=1&busca=Filme')?.[1];
    expect(authHeader(buscaConta)).toBe(`Bearer ${bearer}`);
    click('Minha conta');
    fireEvent.click(await screen.findByRole('button', { name: 'Sair da conta' }));
    await screen.findByText('Sessão encerrada.');
    click(/Voltar ao catálogo/);
    await screen.findByRole('button', { name: /Filme de Portugal/ });
    expect(buscaConta?.signal?.aborted).toBe(true);
    await act(async () => antigosConta.respond(Response.json({ itens: [brasil], total: 1, pagina: 1, por_pagina: 12 })));
    expect(screen.queryByRole('button', { name: /Filme do Brasil/ })).toBeNull();
    expect((screen.getByLabelText('País') as HTMLSelectElement).value).toBe('2');
    const buscaVisitante = fetchMock.mock.calls.find(([url]) => url === '/api/filmes?pagina=1&busca=Filme&pais=2')?.[1];
    expect(buscaVisitante).toBeDefined();
    expect(authHeader(buscaVisitante)).toBeNull();
  });

  it('retém a sessão após falha transitória e só carrega catálogo público após 401', async () => {
    sessionStorage.setItem('sessao', bearer);
    setupFetch((path, request) => {
      if (path === '/api/conta') {
        return new Response(null, { status: callsTo('conta').length === 1 ? 503 : 401 });
      }
      if (path === '/api/carrosseis') {
        expect(authHeader(request)).toBeNull();
        return Response.json([{ ...genre, itens: [visitante] }]);
      }
    });
    render(<App />);
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível carregar sua conta.');
    expect(sessionStorage.getItem('sessao')).toBe(bearer);
    expect(callsTo('carrosseis')).toHaveLength(0);
    click('Tentar novamente');
    await screen.findByRole('button', { name: /Filme de Portugal/ });
    expect(sessionStorage.getItem('sessao')).toBeNull();
    expect(screen.getByLabelText('País')).toBeTruthy();
  });

  it.each(['sair da conta', 'expirar a sessão'])('consulta primeiro a página 1 ao entrar e %s', async (event) => {
    const listRequests: Array<{ token: string | null; params: string }> = [];
    let expired = false;
    setupFetch((path, request, url) => {
      if (path === '/api/paises') return Response.json([{ id: 2, nome: 'Portugal', codigo: 'PT' }]);
      if (path === '/api/generos') return Response.json([genre]);
      if (path === '/api/login') return Response.json({ token: bearer, tipo: 'bearer', expira_em_segundos: 28800 });
      if (path === '/api/conta') return expired ? new Response(null, { status: 401 }) : Response.json(profile);
      if (path === '/api/logout') return new Response(null, { status: 204 });
      if (path === '/api/filmes') {
        const token = authHeader(request);
        const page = Number(url.searchParams.get('pagina'));
        listRequests.push({ token, params: url.searchParams.toString() });
        return Response.json({
          itens: token ? (page <= 2 ? [brasil] : []) : [visitante],
          total: token ? 13 : 37,
          pagina: page,
          por_pagina: 12,
        });
      }
    });
    render(<App />);
    await screen.findByRole('option', { name: 'Portugal' });
    fill('País', '2');
    fill('Buscar por título', 'Filme');
    fill('Gênero', '7');
    for (let page = 1; page < 4; page++) {
      await screen.findByText(`Página ${page} de 4`);
      click(/Próxima/);
    }
    await screen.findByText('Página 4 de 4');
    click('Minha conta');
    fill('Email', profile.email);
    fill('Senha', password);
    click('Entrar');
    await screen.findByText(profile.email);
    click(/Voltar ao catálogo/);

    await screen.findByText('Página 1 de 2');
    expect(listRequests.filter((request) => request.token)).toEqual([
      { token: `Bearer ${bearer}`, params: 'pagina=1&busca=Filme&genero=7' },
    ]);
    click(/Próxima/);
    await screen.findByText('Página 2 de 2');
    const firstAfterExit = listRequests.length;
    expired = event === 'expirar a sessão';
    click('Minha conta');
    if (expired) {
      await screen.findByText('Sessão inválida ou expirada. Entre novamente.');
    } else {
      fireEvent.click(await screen.findByRole('button', { name: 'Sair da conta' }));
      await screen.findByText('Sessão encerrada.');
    }
    click(/Voltar ao catálogo/);

    await screen.findByText('Página 1 de 4');
    expect(listRequests.slice(firstAfterExit)).toEqual([
      { token: null, params: 'pagina=1&busca=Filme&genero=7&pais=2' },
    ]);
    expect((screen.getByLabelText('País') as HTMLSelectElement).value).toBe('2');
  });

  it('preserva o item da coleção quando seu detalhe está indisponível no país da conta', async () => {
    sessionStorage.setItem('sessao', bearer);
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/favoritos') {
        return Response.json({ itens: [{ ...visitante, favoritado_em: '2026-12-04' }], total: 1, por_pagina: 12 });
      }
      if (path === '/api/filmes/24') {
        expect(authHeader(request)).toBe(`Bearer ${bearer}`);
        return new Response(null, { status: 404 });
      }
    });
    render(<App />);
    click('Minha conta');
    fireEvent.click(await screen.findByRole('button', { name: 'Meus favoritos' }));
    fireEvent.click(await screen.findByRole('button', { name: /Filme de Portugal/ }));
    await screen.findByText('Filme indisponível nesta seleção.');
    expect(screen.queryByRole('heading', { name: 'Filme de Portugal' })).toBeNull();
    expect(callsTo('filmes/24/preferencias')).toHaveLength(0);
    click(/Voltar aos favoritos/);
    expect(await screen.findByRole('button', { name: /Filme de Portugal/ })).toBeTruthy();
  });
});

describe('reprodução demonstrativa', () => {
  const genre = { id: 7, tipo: 'Aventura' };
  const demo = { id: 31, titulo: 'Filme de demonstração', ano_lancamento: 2020, duracao: 100 };
  const detail = { ...demo, generos: [genre], midia_demo: true, avaliacoes: { media: null, quantidade: 0 } };

  async function openDemo() {
    fireEvent.click(await screen.findByRole('button', { name: /Filme de demonstração/ }));
  }

  function playerAtMetadata() {
    const player = screen.getByLabelText('Vídeo demonstrativo do Trama, sem áudio') as HTMLVideoElement;
    Object.defineProperty(player, 'duration', { value: 30 });
    fireEvent.loadedMetadata(player);
    return player;
  }

  it('pede login e informa quando a conta não tem assinatura vigente', async () => {
    setupFetch((path) => {
      if (path === '/api/carrosseis') return Response.json([{ ...genre, itens: [demo] }]);
      if (path === '/api/filmes/31') return Response.json(detail);
      if (path === '/api/filmes/31/preferencias') return Response.json({ favorito: false, nota: null });
      if (path === '/api/login') return Response.json({ token: bearer, tipo: 'bearer', expira_em_segundos: 28800 });
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/filmes/31/reproducoes') return new Response(null, { status: 403 });
    });
    render(<App />);
    await openDemo();
    expect(callsTo('continuar-assistindo')).toHaveLength(0);
    fireEvent.click(await screen.findByRole('button', { name: 'Entrar para assistir' }));
    expect(callsTo('filmes/31/reproducoes')).toHaveLength(0);
    fill('Email', profile.email);
    fill('Senha', password);
    click('Entrar');
    await screen.findByText(profile.email);
    click(/Voltar ao catálogo/);
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir vídeo' }));
    expect(await screen.findByText('Você precisa de uma assinatura vigente para assistir.')).toBeTruthy();
    expect(screen.queryByLabelText(/Vídeo demonstrativo do Trama/)).toBeNull();
  });

  it('reutiliza tentativas, salva seek e saída, retoma e distingue conclusão', async () => {
    sessionStorage.setItem('sessao', bearer);
    const attempts: string[] = [];
    const events: Array<{ id: number; evento: string; posicao_ms: number; sequencia: number; keepalive?: boolean }> = [];
    let bookmark = 8_750;
    let playbackId = 0;
    let lastAttempt: string;
    let completionFailed = false;
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/carrosseis') return Response.json([{ ...genre, itens: [demo] }]);
      if (path === '/api/filmes/31') return Response.json(detail);
      if (path === '/api/filmes/31/preferencias') return Response.json({ favorito: false, nota: null });
      if (path === '/api/filmes/31/reproducoes') {
        expect(authHeader(request)).toBe(`Bearer ${bearer}`);
        const { tentativa } = JSON.parse(String(request?.body));
        attempts.push(tentativa);
        if (attempts.length === 1) return new Response(null, { status: 503 });
        if (tentativa !== lastAttempt) playbackId++;
        lastAttempt = tentativa;
        return Response.json({
          id: playbackId, midia_url: `/api/reproducoes/${playbackId}/midia`, posicao_ms: bookmark, duracao_ms: 30_000,
          qualidades: ['SD'],
        });
      }
      const match = /^\/api\/reproducoes\/(\d+)\/progresso$/.exec(path);
      if (match) {
        expect(authHeader(request)).toBe(`Bearer ${bearer}`);
        const event = JSON.parse(String(request?.body));
        events.push({ id: Number(match[1]), ...event, keepalive: request?.keepalive });
        if (events.length === 1) return new Response(null, { status: 503 });
        if (event.evento === 'concluir' && !completionFailed) {
          completionFailed = true;
          return new Response(null, { status: 503 });
        }
        bookmark = event.evento === 'concluir' ? 0 : event.posicao_ms;
        return new Response(null, { status: 204 });
      }
    });
    render(<App />);
    await openDemo();
    const opener = await screen.findByRole('button', { name: 'Abrir vídeo' });
    opener.focus();
    fireEvent.click(opener);
    await screen.findByText('Não foi possível abrir o vídeo. Tente novamente.');
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Tentar abrir vídeo novamente' }));
    click('Tentar abrir vídeo novamente');
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    expect(attempts[0]).toBe(attempts[1]);
    let player = playerAtMetadata();
    expect(document.activeElement).toBe(player);
    expect(player.getAttribute('src')).toBe('/api/reproducoes/1/midia');
    expect(player.currentTime).toBe(8.75);
    player.currentTime = 6;
    fireEvent.seeked(player);
    await screen.findByText('Não foi possível salvar o progresso.');
    const retrySave = screen.getByRole('button', { name: 'Tentar salvar novamente' });
    retrySave.focus();
    fireEvent.click(retrySave);
    await waitFor(() => expect(screen.queryByText('Não foi possível salvar o progresso.')).toBeNull());
    expect(document.activeElement).toBe(player);
    expect(events[0]).toEqual({ id: 1, evento: 'progresso', posicao_ms: 6_000, sequencia: 1, keepalive: false });
    expect(events[1]).toEqual(events[0]);
    player.currentTime = 9.75;
    fireEvent.timeUpdate(player);
    click(/Voltar ao catálogo/);
    expect(events.at(-1)).toMatchObject({ id: 1, evento: 'encerrar', posicao_ms: 9_750, keepalive: true });

    await openDemo();
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir vídeo' }));
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    player = playerAtMetadata();
    expect(player.currentTime).toBe(9.75);
    expect(player.getAttribute('src')).toBe('/api/reproducoes/2/midia');
    player.focus();
    fireEvent.ended(player);
    const completionRetry = await screen.findByRole('button', { name: 'Tentar salvar novamente' });
    expect(document.activeElement).toBe(completionRetry);
    fireEvent.click(completionRetry);
    await screen.findByText('Vídeo concluído.');
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Assistir novamente' }));
    expect(events.at(-1)).toMatchObject({ id: 2, evento: 'concluir', posicao_ms: 30_000 });
    expect(events.at(-1)).toEqual(events.at(-2));
    click('Assistir novamente');
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    player = playerAtMetadata();
    expect(player.currentTime).toBe(0);
  });

  it('preserva o foco fora do player durante abertura e conclusão pendentes', async () => {
    sessionStorage.setItem('sessao', bearer);
    const opening = pendingResponse();
    const finishing = pendingResponse();
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/carrosseis') return Response.json([{ ...genre, itens: [demo] }]);
      if (path === '/api/filmes/31') return Response.json(detail);
      if (path === '/api/filmes/31/preferencias') return Response.json({ favorito: false, nota: null });
      if (path === '/api/filmes/31/reproducoes') return opening.promise;
      if (path === '/api/reproducoes/1/progresso') {
        return JSON.parse(String(request?.body)).evento === 'concluir' ? finishing.promise : new Response(null, { status: 204 });
      }
    });
    render(<App />);
    await openDemo();
    const opener = await screen.findByRole('button', { name: 'Abrir vídeo' });
    const header = screen.getByRole('button', { name: 'Minha conta' });
    opener.focus();
    fireEvent.click(opener);
    header.focus();
    await act(async () => opening.respond(Response.json({
      id: 1, midia_url: '/api/reproducoes/1/midia', posicao_ms: 0, duracao_ms: 30_000,
      qualidades: ['SD'],
    })));
    const player = playerAtMetadata();
    expect(document.activeElement).toBe(header);
    player.focus();
    fireEvent.ended(player);
    header.focus();
    await act(async () => finishing.respond(new Response(null, { status: 204 })));
    expect(screen.getByText('Vídeo concluído.')).toBeTruthy();
    expect(document.activeElement).toBe(header);
  });

  it('informa o limite, repete o mesmo UUID e troca qualidade no mesmo player mantendo a posição', async () => {
    sessionStorage.setItem('sessao', bearer);
    const attempts: string[] = [];
    const events: Array<{ evento: string; qualidade?: string; posicao_ms: number }> = [];
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/carrosseis') return Response.json([{ ...genre, itens: [demo] }]);
      if (path === '/api/filmes/31') return Response.json(detail);
      if (path === '/api/filmes/31/preferencias') return Response.json({ favorito: false, nota: null });
      if (path === '/api/filmes/31/reproducoes') {
        attempts.push(JSON.parse(String(request?.body)).tentativa);
        if (attempts.length === 1) {
          return Response.json({ detail: { codigo: 'limite_reproducoes' } }, { status: 409 });
        }
        return Response.json({
          id: 1, midia_url: '/api/reproducoes/1/midia', posicao_ms: 0, duracao_ms: 30_000,
          qualidades: ['SD', 'HD'],
        });
      }
      if (path === '/api/reproducoes/1/progresso') {
        const event = JSON.parse(String(request?.body));
        events.push(event);
        if (event.qualidade === 'HD') {
          return Response.json({ detail: { codigo: 'qualidade_do_plano' } }, { status: 403 });
        }
        return new Response(null, { status: 204 });
      }
    });
    render(<App />);
    await openDemo();
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir vídeo' }));
    await screen.findByText(/Seu plano atingiu o limite de reproduções simultâneas/);
    expect(attempts).toHaveLength(1);
    click('Tentar abrir vídeo novamente');
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    expect(attempts).toEqual([attempts[0], attempts[0]]);
    let player = playerAtMetadata();
    player.currentTime = 8;
    fireEvent.timeUpdate(player);
    fill('Qualidade do vídeo', 'HD');
    player = playerAtMetadata();
    expect(player.getAttribute('src')).toBe('/api/reproducoes/1/midia?qualidade=HD');
    expect(player.currentTime).toBe(8);
    expect(attempts).toHaveLength(2);
    fireEvent.play(player);
    await screen.findByText(/Seu plano atual não inclui essa qualidade/);
    expect(events.at(-1)).toMatchObject({ evento: 'progresso', qualidade: 'HD', posicao_ms: 8_000 });
  });

  it('troca entre 4K, HD e SD sem nova sessão e mantém posição e reprodução', async () => {
    sessionStorage.setItem('sessao', bearer);
    const events: Array<{ evento: string; qualidade?: string; posicao_ms: number }> = [];
    let bookmark = 0;
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/carrosseis') return Response.json([{ ...genre, itens: [demo] }]);
      if (path === '/api/filmes/31') return Response.json(detail);
      if (path === '/api/filmes/31/preferencias') return Response.json({ favorito: false, nota: null });
      if (path === '/api/filmes/31/reproducoes') {
        return Response.json({
          id: 1, midia_url: '/api/reproducoes/1/midia', posicao_ms: bookmark, duracao_ms: 30_000,
          qualidades: ['SD', 'HD', '4K'],
        });
      }
      if (path === '/api/reproducoes/1/progresso') {
        const event = JSON.parse(String(request?.body));
        events.push(event);
        bookmark = event.posicao_ms;
        return new Response(null, { status: 204 });
      }
    });
    render(<App />);
    await openDemo();
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir vídeo' }));
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    const seletor = screen.getByRole('combobox', { name: 'Qualidade do vídeo' });
    expect(within(seletor).getByRole('option', { name: '4K (2160p)' })).toBeTruthy();
    seletor.focus();
    const sd = playerAtMetadata();
    sd.currentTime = 8;
    Object.defineProperty(sd, 'paused', { value: false });

    fill('Qualidade do vídeo', '4K');
    const ultraHd = screen.getByLabelText('Vídeo demonstrativo do Trama, sem áudio') as HTMLVideoElement;
    ultraHd.play = vi.fn().mockResolvedValue(undefined);
    playerAtMetadata();
    expect(ultraHd.play).toHaveBeenCalledOnce();
    expect(ultraHd.getAttribute('src')).toBe('/api/reproducoes/1/midia?qualidade=4K');
    expect(ultraHd.currentTime).toBe(8);
    expect(document.activeElement).toBe(seletor);
    ultraHd.currentTime = 11.5;
    fireEvent.pause(ultraHd);
    expect(events.at(-1)).toMatchObject({ evento: 'progresso', qualidade: '4K', posicao_ms: 11_500 });

    fill('Qualidade do vídeo', 'HD');
    const hd = screen.getByLabelText('Vídeo demonstrativo do Trama, sem áudio') as HTMLVideoElement;
    hd.play = vi.fn().mockResolvedValue(undefined);
    playerAtMetadata();
    expect(hd.getAttribute('src')).toBe('/api/reproducoes/1/midia?qualidade=HD');
    expect(hd.currentTime).toBe(11.5);
    expect(hd.play).not.toHaveBeenCalled();
    fill('Qualidade do vídeo', 'SD');
    expect(playerAtMetadata().currentTime).toBe(11.5);
    expect(callsTo('filmes/31/reproducoes')).toHaveLength(1);
    expect(events.every((event) => event.evento === 'progresso')).toBe(true);

    fill('Qualidade do vídeo', '4K');
    const saida = playerAtMetadata();
    saida.currentTime = 13.25;
    fireEvent.timeUpdate(saida);
    click(/Voltar ao catálogo/);
    expect(events.at(-1)).toMatchObject({ evento: 'encerrar', qualidade: '4K', posicao_ms: 13_250 });
    await openDemo();
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir vídeo' }));
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    expect(playerAtMetadata().currentTime).toBe(13.25);
  });

  it('Continuar assistindo retoma do ponto gravado e remove a faixa após a escrita final', async () => {
    sessionStorage.setItem('sessao', bearer);
    const encerramento = pendingResponse();
    const conclusao = pendingResponse();
    const saves: string[] = [];
    let bookmark = 0;
    let playbackId = 0;
    setupFetch((path, request) => {
      if (path === '/api/conta') return Response.json(profile);
      if (path === '/api/carrosseis') return Response.json([{ ...genre, itens: [demo] }]);
      if (path === '/api/continuar-assistindo') {
        expect(authHeader(request)).toBe(`Bearer ${bearer}`);
        return Response.json(bookmark ? [{ ...demo, posicao_ms: bookmark }] : []);
      }
      if (path === '/api/filmes/31') return Response.json(detail);
      if (path === '/api/filmes/31/preferencias') return Response.json({ favorito: false, nota: null });
      if (path === '/api/filmes/31/reproducoes') {
        const id = ++playbackId;
        return Response.json({ id, midia_url: `/api/reproducoes/${id}/midia`, posicao_ms: bookmark, duracao_ms: 30_000, qualidades: ['SD'] });
      }
      if (path === '/api/reproducoes/1/progresso' || path === '/api/reproducoes/2/progresso') {
        const event = JSON.parse(String(request?.body));
        saves.push(event.evento);
        if (event.evento === 'encerrar') {
          expect(request?.keepalive).toBe(true);
          expect(event.posicao_ms).toBe(9_750);
          return encerramento.promise;
        }
        if (event.evento === 'concluir') return conclusao.promise;
        return new Response(null, { status: 204 });
      }
    });
    render(<App />);
    await openDemo();
    expect(callsTo('continuar-assistindo')).toHaveLength(1);
    expect(screen.queryByRole('heading', { name: 'Continuar assistindo' })).toBeNull();
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir vídeo' }));
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    const original = playerAtMetadata();
    original.currentTime = 9.75;
    fireEvent.timeUpdate(original);
    click(/Voltar ao catálogo/);
    await screen.findByRole('heading', { name: genre.tipo });
    expect(saves.at(-1)).toBe('encerrar');
    expect(callsTo('continuar-assistindo')).toHaveLength(1);
    await act(async () => {
      bookmark = 9_750;
      encerramento.respond(new Response(null, { status: 204 }));
    });

    const faixa = await screen.findByRole('region', { name: 'Continuar assistindo' });
    fireEvent.click(within(faixa).getByRole('button', { name: /Filme de demonstração.*Continuar de 0:09/ }));
    await screen.findByLabelText('Vídeo demonstrativo do Trama, sem áudio');
    const retomada = playerAtMetadata();
    expect(retomada.currentTime).toBe(9.75);
    expect(retomada.getAttribute('src')).toBe('/api/reproducoes/2/midia');
    expect(callsTo('filmes/31/reproducoes')).toHaveLength(2);
    expect(document.activeElement).toBe(retomada);
    fireEvent.ended(retomada);
    click(/Voltar ao catálogo/);
    await screen.findByRole('heading', { name: genre.tipo });
    expect(saves.filter((event) => event === 'concluir')).toHaveLength(1);
    expect(callsTo('continuar-assistindo')).toHaveLength(2);
    await act(async () => {
      bookmark = 0;
      conclusao.respond(new Response(null, { status: 204 }));
    });
    expect(callsTo('continuar-assistindo')).toHaveLength(3);
    expect(screen.queryByRole('heading', { name: 'Continuar assistindo' })).toBeNull();
  });
});

describe('favoritos e avaliações', () => {
  const movie = {
    id: 24, titulo: 'Uma longa viagem', ano_lancamento: 2020, duracao: 100,
    classificacao_indicativa: 12, sinopse: 'Uma aventura.', idioma_original: 'Português',
    produtora: 'Estúdio', generos: [{ id: 7, tipo: 'Aventura' }],
  };

  it('persiste favorito e nota e abre a coleção pela conta', async () => {
    sessionStorage.setItem('sessao', bearer);
    let favorite = false;
    let rating: number | null = null;
    setupFetch((path, request) => {
      if (path === '/api/carrosseis') return Response.json([{ ...movie.generos[0], itens: [movie] }]);
      if (path === '/api/filmes/24') {
        return Response.json({ ...movie, avaliacoes: { media: rating, quantidade: rating ? 1 : 0 } });
      }
      expect(request).toBeDefined();
      if (!['/api/conta', '/api/filmes/24/preferencias', '/api/filmes/24/favorito',
        '/api/filmes/24/avaliacao', '/api/favoritos'].includes(path)) return;
      expect(authHeader(request)).toBe('Bearer ' + bearer);
      switch (path) {
        case '/api/conta':
          return Response.json(profile);
        case '/api/filmes/24/preferencias':
          return Response.json({ favorito: favorite, nota: rating });
        case '/api/filmes/24/favorito':
          expect(['PUT', 'DELETE']).toContain(request?.method);
          favorite = request?.method === 'PUT';
          return new Response(null, { status: 204 });
        case '/api/filmes/24/avaliacao':
          expect(request?.method).toBe('PUT');
          rating = JSON.parse(String(request?.body)).nota;
          return Response.json({ nota: rating, avaliacoes: { media: rating, quantidade: 1 } });
        case '/api/favoritos':
          return Response.json({ itens: favorite ? [{ ...movie, favoritado_em: '2026-12-04' }] : [],
            total: Number(favorite), por_pagina: 12 });
      }
    });
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Uma longa viagem/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Adicionar aos favoritos' }));
    await screen.findByText('Filme adicionado aos favoritos.');
    fill('Sua nota', '5');
    click('Salvar nota');
    await screen.findByText('Sua avaliação foi salva.');
    expect(screen.getByText('5 de 5')).toBeTruthy();
    expect(screen.getByText(/1 avaliação/)).toBeTruthy();

    click('Minha conta');
    fireEvent.click(await screen.findByRole('button', { name: 'Meus favoritos' }));
    expect(await screen.findByRole('heading', { name: 'Meus favoritos' })).toBeTruthy();
    fireEvent.click(await screen.findByRole('button', { name: /Uma longa viagem/ }));
    expect((await screen.findByLabelText('Sua nota') as HTMLSelectElement).value).toBe('5');
    click('Remover dos favoritos');
    await screen.findByText('Filme removido dos favoritos.');
    click(/Voltar aos favoritos/);
    expect(await screen.findByText('Nenhum filme nesta página.')).toBeTruthy();
  });

  it('mostra a média a visitantes e pede login para interagir', async () => {
    setupFetch((path) => {
      if (path === '/api/carrosseis') return Response.json([{ ...movie.generos[0], itens: [movie] }]);
      if (path === '/api/filmes/24') {
        return Response.json({ ...movie, avaliacoes: { media: 4.5, quantidade: 2 } });
      }
    });
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /Uma longa viagem/ }));
    expect(await screen.findByText('4,5 de 5')).toBeTruthy();
    expect(callsTo('filmes/24/preferencias')).toHaveLength(0);
    click('Entrar para favoritar ou avaliar');
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeTruthy();
  });
});
