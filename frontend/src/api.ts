export type Pais = { id: number; nome: string; codigo: string };

export type Conta = {
  id: number;
  nome_completo: string;
  email: string;
  id_pais: number;
  perfil: string;
};

export type Credenciais = { email: string; senha: string };

type Cadastro = Credenciais & {
  nome_completo: string;
  data_nascimento: string;
  id_pais: number;
};

type Sessao = { token: string; tipo: 'bearer'; expira_em_segundos: number };
type Mensagem = { mensagem: string };
type RequestOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: object;
  token?: string;
  signal?: AbortSignal;
  keepalive?: boolean;
};

export class HttpError extends Error {
  constructor(readonly status: number, readonly field?: string, readonly code?: string) {
    super(`HTTP ${status}`);
  }
}

async function request(path: string, options: RequestOptions = {}) {
  const { method = 'GET', body, token, signal, keepalive } = options;
  const headers = new Headers();
  if (body) headers.set('Content-Type', 'application/json');
  if (token) headers.set('Authorization', `Bearer ${token}`);

  const response = await fetch(`/api/${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
    signal,
    keepalive,
  });
  if (!response.ok) {
    const field = response.status === 422 ? await validationField(response) : undefined;
    const problem = response.status === 403 || response.status === 409 ? await response.json().catch(() => null) : null;
    const code = problem?.detail?.codigo;
    throw new HttpError(response.status, field, typeof code === 'string' ? code : undefined);
  }
  return response;
}

async function validationField(response: Response): Promise<string | undefined> {
  const payload = await response.json().catch(() => null);
  const detail: unknown = payload?.detail;
  if (!Array.isArray(detail)) return undefined;
  const location: unknown = detail[0]?.loc;
  const field: unknown = Array.isArray(location) ? location.at(-1) : undefined;
  return typeof field === 'string' ? field : undefined;
}

export async function getJson<T>(path: string, options?: RequestOptions): Promise<T> {
  return (await request(path, options)).json();
}

export type RatingSummary = { media: number | null; quantidade: number };
export type MoviePreferences = { favorito: boolean; nota: number | null };

export type QualidadeDemo = 'SD' | 'HD' | '4K';
export type Reproducao = {
  id: number;
  midia_url: string;
  posicao_ms: number;
  duracao_ms: number;
  qualidades: QualidadeDemo[];
};
export type EventoReproducao = {
  sequencia: number;
  posicao_ms: number;
  evento: 'progresso' | 'encerrar' | 'concluir';
  qualidade?: QualidadeDemo;
};

export const playbackApi = {
  start: (movieId: number, token: string, tentativa: string) => getJson<Reproducao>(
    `filmes/${movieId}/reproducoes`, { method: 'POST', body: { tentativa }, token },
  ),
  async save(id: number, token: string, event: EventoReproducao, keepalive?: boolean) {
    await request(`reproducoes/${id}/progresso`, { method: 'PUT', body: event, token, keepalive });
  },
};

export const preferencesApi = {
  favorite: async (id: number, favorite: boolean, token: string) => {
    await request(`filmes/${id}/favorito`, { method: favorite ? 'PUT' : 'DELETE', token });
  },
  rate: (id: number, nota: number, token: string) =>
    getJson<{ nota: number; avaliacoes: RatingSummary }>(`filmes/${id}/avaliacao`, {
      method: 'PUT', body: { nota }, token,
    }),
};

export type Plano = {
  id: number;
  nome: string;
  valor_mensal: number;
  quantidade_dispositivos: number;
  qualidade_maxima: 'SD' | 'HD' | 'FULL_HD' | '4K';
};

export type PeriodoAssinatura = {
  id: number;
  id_plano: number;
  inicio: string;
  termino: string | null;
  situacao: 'vigente' | 'encerrada' | 'programada';
};

export type Assinaturas = {
  planos: Plano[];
  vigente: PeriodoAssinatura | null;
  historico: PeriodoAssinatura[];
};

export const subscriptionsApi = {
  list: (token: string, signal: AbortSignal) => getJson<Assinaturas>('assinaturas', { token, signal }),
  select: (token: string, id: number) =>
    getJson<Assinaturas>('assinaturas', { method: 'PUT', body: { id_plano: id }, token }),
  cancel: (token: string) => getJson<Assinaturas>('assinaturas', { method: 'DELETE', token }),
};

export const accountApi = {
  login: (body: Credenciais) => getJson<Sessao>('login', { method: 'POST', body }),
  cadastro: (body: Cadastro) => getJson<Mensagem>('cadastro', { method: 'POST', body }),
  recuperar: (email: string) =>
    getJson<Mensagem>('recuperacao', { method: 'POST', body: { email } }),
  redefinir: (token: string, senha: string) =>
    getJson<Mensagem>('redefinir-senha', { method: 'POST', body: { token, senha } }),
  conta: (token: string, signal: AbortSignal) => getJson<Conta>('conta', { token, signal }),
  async logout(token: string) {
    await request('logout', { method: 'POST', token });
  },
};
