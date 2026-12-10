import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { getJson, HttpError, type Pais, type RatingSummary } from './api';

export type FilmeResumo = {
  id: number;
  titulo: string;
  ano_lancamento: number;
  duracao: number;
};

export type Genero = { id: number; tipo: string };
type Faixa = Genero & { itens: FilmeResumo[] };
type FilmeEmAndamento = FilmeResumo & { posicao_ms: number };
type WaitForPlayback = (token?: string) => Promise<void> | undefined;
type Pagina = { itens: FilmeResumo[]; total: number; pagina: number; por_pagina: number };
type RequestState<T> =
  | { status: 'loading' }
  | { status: 'error'; httpStatus?: number }
  | { status: 'ready'; data: T };

export type Filme = FilmeResumo & {
  classificacao_indicativa: number;
  sinopse: string;
  idioma_original: string;
  produtora: string;
  generos: Genero[];
  avaliacoes: RatingSummary;
  midia_demo: boolean;
};

type CatalogAccess = {
  token?: string;
  onExpire?: (token: string) => void;
};

export function useCatalogRequest<T>(
  path: string, attempt: number, token?: string, onExpire?: CatalogAccess['onExpire'], waitForPlayback?: WaitForPlayback,
): RequestState<T> {
  const key = path + '#' + attempt;
  const [response, setResponse] = useState<{ key: string; token?: string; state: RequestState<T> }>();
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function load() {
      try {
        const pending = waitForPlayback?.(token);
        if (pending) await pending;
        if (signal.aborted) return;
        const data = await getJson<T>(path, { signal, token });
        if (!signal.aborted) setResponse({ key, token, state: { status: 'ready', data } });
      } catch (error) {
        if (signal.aborted) return;
        if (token && error instanceof HttpError && error.status === 401) onExpire?.(token);
        setResponse({
          key, token, state: { status: 'error', httpStatus: error instanceof HttpError ? error.status : undefined },
        });
      }
    }
    void load();
    return () => controller.abort();
  }, [key, path, token, onExpire, waitForPlayback]);
  return response?.key === key && response.token === token ? response.state : { status: 'loading' };
}

const colors = ['#b68a6c', '#b5a989', '#73958d', '#ac7772', '#8c94a5', '#a4a37f'];

function formatDuration(minutes: number) {
  const hours = Math.floor(minutes / 60);
  const remaining = minutes % 60;
  if (hours === 0) return `${minutes} min`;
  return remaining === 0 ? `${hours}h` : `${hours}h ${remaining} min`;
}

function formatPlaybackPosition(ms: number) {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

type CarouselMovie = FilmeResumo & { posicao_ms?: number };

export function MovieCard({ movie, onSelect }: { movie: CarouselMovie; onSelect: (id: number) => void }) {
  return (
    <button type="button" className="card" onClick={() => onSelect(movie.id)}>
      <div className="poster" style={{ backgroundColor: colors[movie.id % colors.length] }} aria-hidden="true">
        <div className="poster-shape" />
        <span className="poster-title">{movie.titulo}</span>
        <span className="poster-arrow">↗</span>
      </div>
      <div className="card-info">
        <strong>{movie.titulo}</strong>
        <span>{movie.ano_lancamento} · {formatDuration(movie.duracao)}</span>
        {movie.posicao_ms === undefined ? null : (
          <span className="card-resume">Continuar de {formatPlaybackPosition(movie.posicao_ms)}</span>
        )}
      </div>
    </button>
  );
}

function Carousel({
  headingId, title, movies, onSelect, onSeeAll,
}: {
  headingId: string;
  title: string;
  movies: CarouselMovie[];
  onSelect: (id: number) => void;
  onSeeAll?: () => void;
}) {
  const track = useRef<HTMLUListElement>(null);
  const [edges, setEdges] = useState({ previous: false, next: false });

  function measure() {
    const list = track.current;
    if (!list) return;
    const previous = list.scrollLeft > 1;
    const next = list.scrollLeft + list.clientWidth < list.scrollWidth - 1;
    setEdges((current) => current.previous === previous && current.next === next
      ? current
      : { previous, next });
  }

  useEffect(() => {
    measure();
    if (typeof ResizeObserver === 'undefined' || !track.current) return;
    const observer = new ResizeObserver(measure);
    observer.observe(track.current);
    return () => observer.disconnect();
  }, []);

  function move(direction: number) {
    const list = track.current;
    if (!list) return;
    const behavior = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth';
    list.scrollBy({ left: direction * list.clientWidth, behavior });
  }

  return (
    <section className="genre-row" aria-labelledby={headingId}>
      <div className="genre-header">
        <h3 id={headingId}>{title}</h3>
        <div className="genre-actions">
          {onSeeAll ? (
            <button type="button" className="genre-link" onClick={onSeeAll} aria-label={`Ver todos: ${title}`}>Ver todos</button>
          ) : null}
          {edges.previous || edges.next ? (
            <div className="genre-arrows">
              <button type="button" aria-label={`Voltar em ${title}`} aria-disabled={!edges.previous}
                onClick={() => edges.previous && move(-1)}>←</button>
              <button type="button" aria-label={`Avançar em ${title}`} aria-disabled={!edges.next}
                onClick={() => edges.next && move(1)}>→</button>
            </div>
          ) : null}
        </div>
      </div>
      <ul className="genre-track" ref={track} onScroll={measure}>
        {movies.map((movie) => <li key={movie.id}><MovieCard movie={movie} onSelect={onSelect} /></li>)}
      </ul>
    </section>
  );
}

type Filters = { busca: string; genero: string; pais: string; pagina: number };
export const initialFilters: Filters = { busca: '', genero: '', pais: '', pagina: 1 };

type CatalogProps = CatalogAccess & {
  filters: Filters;
  generos: Genero[];
  paises: Pais[];
  optionsFailed: boolean;
  attempt: number;
  onRetry: () => void;
  onChange: (filters: Filters) => void;
  onSelect: (id: number) => void;
  onResume: (id: number) => void;
  waitForPlayback: WaitForPlayback;
};

export function Catalog({
  filters, generos, paises, optionsFailed, attempt, token, onExpire, onRetry, onChange, onSelect, onResume, waitForPlayback,
}: CatalogProps) {
  const { busca, genero, pais, pagina } = filters;
  const term = busca.trim();
  const listing = Boolean(term || genero);
  const params = new URLSearchParams();
  if (listing) params.set('pagina', String(pagina));
  if (term) params.set('busca', term);
  if (genero) params.set('genero', genero);
  if (pais && !token) params.set('pais', pais);
  const query = params.size ? '?' + params : '';
  const catalogTitle = useRef<HTMLHeadingElement>(null);

  function changeGenre(id: string) {
    onChange({ ...filters, genero: id, pagina: 1 });
    catalogTitle.current?.focus();
  }

  return (
    <>
      <section className="hero">
        <div>
          <h1>Uma boa história<br /><em>encontra você.</em></h1>
          <p>Explore nosso catálogo, encontre novas perspectivas e escolha seu próximo filme.</p>
          <a className="hero-link" href="#catalogo">Explorar o catálogo <span aria-hidden="true">↘</span></a>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="sun" />
          <div className="arc" />
        </div>
      </section>

      <section className="catalog" id="catalogo" aria-labelledby="catalog-title">
        <h2 id="catalog-title" ref={catalogTitle} tabIndex={-1}>
          {listing ? 'Resultados do catálogo' : 'Explore por gênero'}<span>.</span>
        </h2>
        <div className={token ? 'filters filters-account' : 'filters'}>
          <label>Buscar por título
            <input type="search" maxLength={100} value={busca} placeholder="Qual história você procura?"
              onChange={(event) => onChange({ ...filters, busca: event.target.value, pagina: 1 })} />
          </label>
          <label>Gênero
            <select value={genero}
              onChange={(event) => onChange({ ...filters, genero: event.target.value, pagina: 1 })}>
              <option value="">Todos os gêneros</option>
              {generos.map((item) => <option key={item.id} value={item.id}>{item.tipo}</option>)}
            </select>
          </label>
          {token ? null : (
            <label>País
              <select value={pais}
                onChange={(event) => onChange({ ...filters, pais: event.target.value, pagina: 1 })}>
                <option value="">Todos os países</option>
                {paises.map((item) => <option key={item.id} value={item.id}>{item.nome}</option>)}
              </select>
            </label>
          )}
        </div>
        {optionsFailed ? (
          <p role="alert">Não foi possível carregar os filtros. <button onClick={onRetry}>Tentar novamente</button></p>
        ) : null}
        {listing ? (
          <>
            <button type="button" className="catalog-back" onClick={() => {
              onChange({ ...initialFilters, pais });
              catalogTitle.current?.focus();
            }}>← Voltar aos gêneros</button>
            <MovieList path={'filmes' + query} attempt={attempt} page={pagina} token={token} onExpire={onExpire}
              onPage={(next) => onChange({ ...filters, pagina: next })} onSelect={onSelect} onRetry={onRetry} />
          </>
        ) : (
          <>
            {token ? <ContinueWatching token={token} attempt={attempt} onExpire={onExpire}
              onSelect={onResume} waitForPlayback={waitForPlayback} /> : null}
            <GenreRows key={token ? 'conta' : pais} path={'carrosseis' + query} attempt={attempt} token={token} onExpire={onExpire}
              onSelect={onSelect} onGenre={changeGenre} onRetry={onRetry} />
          </>
        )}
      </section>
    </>
  );
}

function LoadingError({ onRetry }: { onRetry: () => void }) {
  return <p role="alert" className="state">Não foi possível carregar o catálogo. <button onClick={onRetry}>Tentar novamente</button></p>;
}

type ResultsProps = CatalogAccess & {
  path: string;
  attempt: number;
  onSelect: (id: number) => void;
  onRetry: () => void;
};

function GenreRows({ path, attempt, token, onExpire, onSelect, onGenre, onRetry }: ResultsProps & { onGenre: (genre: string) => void }) {
  const response = useCatalogRequest<Faixa[]>(path, attempt, token, onExpire);
  if (response.status === 'loading') return <p role="status" className="state">Carregando catálogo...</p>;
  if (response.status === 'error') return <LoadingError onRetry={onRetry} />;
  if (!response.data.length) return <p className="state">Nenhum filme disponível nesta seleção.</p>;
  return response.data.map((row) => (
    <Carousel key={row.id} headingId={`genero-${row.id}`} title={row.tipo} movies={row.itens}
      onSelect={onSelect} onSeeAll={() => onGenre(String(row.id))} />
  ));
}

function ContinueWatching({ token, attempt, onExpire, onSelect, waitForPlayback }: Pick<
  CatalogProps, 'attempt' | 'onExpire' | 'onSelect' | 'waitForPlayback'
> & { token: string }) {
  const response = useCatalogRequest<FilmeEmAndamento[]>('continuar-assistindo', attempt, token, onExpire, waitForPlayback);
  if (response.status !== 'ready' || !response.data.length) return null;
  return <Carousel headingId="continue-watching" title="Continuar assistindo" movies={response.data} onSelect={onSelect} />;
}

function MovieList({ path, attempt, token, onExpire, page, onPage, onSelect, onRetry }: ResultsProps & {
  page: number;
  onPage: (page: number) => void;
}) {
  const response = useCatalogRequest<Pagina>(path, attempt, token, onExpire);
  if (response.status === 'loading') return <p role="status" className="state">Carregando catálogo...</p>;
  if (response.status === 'error') return <LoadingError onRetry={onRetry} />;

  const { total, itens, por_pagina } = response.data;
  const pages = Math.max(1, Math.ceil(total / por_pagina));
  return (
    <>
      <p className="count" role="status">{total} {total === 1 ? 'resultado' : 'resultados'}</p>
      {itens.length ? (
        <div className="grid">
          {itens.map((movie) => <MovieCard key={movie.id} movie={movie} onSelect={onSelect} />)}
        </div>
      ) : <p className="state">Nenhum filme encontrado. Experimente outros filtros.</p>}
      {pages > 1 || page > 1 ? (
        <div className="pagination">
          <button type="button" disabled={page <= 1} onClick={() => onPage(page - 1)}>← Anterior</button>
          <span>Página {page} de {pages}</span>
          <button type="button" disabled={page >= pages} onClick={() => onPage(page + 1)}>Próxima →</button>
        </div>
      ) : null}
    </>
  );
}

export function MovieDetail({ id, pais, attempt, token, onExpire, fromFavorites, onRetry, onClose, renderPlayback, renderPreferences }: CatalogAccess & {
  id: number;
  pais: string;
  attempt: number;
  fromFavorites: boolean;
  onRetry: () => void;
  onClose: () => void;
  renderPlayback: (movie: Filme, back: RefObject<HTMLButtonElement | null>) => ReactNode;
  renderPreferences: (movie: Filme) => ReactNode;
}) {
  const path = 'filmes/' + id + (pais && !token ? '?' + new URLSearchParams({ pais }) : '');
  const response = useCatalogRequest<Filme>(path, attempt, token, onExpire);
  const back = useRef<HTMLButtonElement>(null);
  useEffect(() => { back.current?.focus(); }, []);

  return (
    <section className="detail">
      <button type="button" className="back" ref={back} onClick={onClose}>
        {fromFavorites ? '← Voltar aos favoritos' : '← Voltar ao catálogo'}
      </button>
      {response.status === 'loading' ? <p role="status">Carregando filme...</p> : null}
      {response.status === 'error' && response.httpStatus === 404 ? (
        <p role="status">Filme indisponível nesta seleção.</p>
      ) : response.status === 'error' ? (
        <div role="alert">Não foi possível carregar o filme. <button onClick={onRetry}>Tentar novamente</button></div>
      ) : null}
      {response.status === 'ready' ? (
        <>
          <h1>{response.data.titulo}</h1>
          <p className="meta">
            {response.data.ano_lancamento} <span>•</span> {formatDuration(response.data.duracao)} <span>•</span>{' '}
            {response.data.classificacao_indicativa === 0 ? 'Livre' : `${response.data.classificacao_indicativa} anos`}
          </p>
          <p className="synopsis">{response.data.sinopse}</p>
          <div className="facts">
            <p><b>Gêneros</b><br />{response.data.generos.map((item) => item.tipo).join(', ') || 'Não informado'}</p>
            <p><b>Idioma original</b><br />{response.data.idioma_original}</p>
            <p><b>Produtora</b><br />{response.data.produtora}</p>
          </div>
          {response.data.midia_demo ? renderPlayback(response.data, back) : null}
          {renderPreferences(response.data)}
        </>
      ) : null}
    </section>
  );
}
