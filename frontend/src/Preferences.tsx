import { useEffect, useRef, useState, type FormEvent } from 'react';
import { HttpError, preferencesApi, type MoviePreferences, type RatingSummary } from './api';
import { MovieCard, useCatalogRequest, type FilmeResumo } from './Catalog';

type SessionProps = {
  token: string;
  onExpire: (token: string) => void;
};

const number = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });
const date = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeZone: 'UTC' });

function Rating({ summary }: { summary: RatingSummary }) {
  if (summary.media === null) return <p className="rating-summary">Este filme ainda não recebeu avaliações.</p>;
  const votes = summary.quantidade === 1 ? 'avaliação' : 'avaliações';
  return (
    <p className="rating-summary">
      <span aria-hidden="true">★ </span>
      <strong>{number.format(summary.media)} de 5</strong> · {summary.quantidade} {votes}
    </p>
  );
}

export function MovieInteractions({ movieId, summary, token, onSignIn, onExpire }: {
  movieId: number;
  summary: RatingSummary;
  token?: string;
  onSignIn: () => void;
  onExpire: SessionProps['onExpire'];
}) {
  return (
    <section className="preferences" aria-labelledby="preferences-title">
      <h2 id="preferences-title">Avaliações e favoritos</h2>
      {token ? (
        <SignedInteractions key={token + ':' + movieId} movieId={movieId} summary={summary}
          token={token} onExpire={onExpire} />
      ) : (
        <>
          <Rating summary={summary} />
          <button type="button" className="preference-action" onClick={onSignIn}>
            Entrar para favoritar ou avaliar
          </button>
        </>
      )}
    </section>
  );
}

function SignedInteractions({ movieId, summary, token, onExpire }: SessionProps & {
  movieId: number;
  summary: RatingSummary;
}) {
  const [attempt, setAttempt] = useState(0);
  const response = useCatalogRequest<MoviePreferences>(`filmes/${movieId}/preferencias`, attempt, token);
  const [saved, setSaved] = useState<MoviePreferences>();
  const [updatedSummary, setUpdatedSummary] = useState<RatingSummary>();
  const [selectedRating, setSelectedRating] = useState<number>();
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'status' | 'alert'; text: string }>();
  const expired = response.status === 'error' && response.httpStatus === 401;
  useEffect(() => { if (expired) onExpire(token); }, [expired, onExpire, token]);

  const current = saved ?? (response.status === 'ready' ? response.data : undefined);
  const rating = selectedRating ?? current?.nota ?? 0;

  async function update(action: 'favorite' | 'rate') {
    if (!current || busy) return;
    setBusy(true);
    setFeedback(undefined);
    try {
      if (action === 'favorite') {
        const favorite = !current.favorito;
        await preferencesApi.favorite(movieId, favorite, token);
        setSaved({ ...current, favorito: favorite });
        setFeedback({ type: 'status', text: favorite ? 'Filme adicionado aos favoritos.' : 'Filme removido dos favoritos.' });
      } else {
        const result = await preferencesApi.rate(movieId, rating, token);
        setSaved({ ...current, nota: result.nota });
        setSelectedRating(undefined);
        setUpdatedSummary(result.avaliacoes);
        setFeedback({ type: 'status', text: 'Sua avaliação foi salva.' });
      }
    } catch (error) {
      if (error instanceof HttpError && error.status === 401) {
        onExpire(token);
      } else {
        setFeedback({ type: 'alert', text: 'Não foi possível salvar. Tente novamente.' });
      }
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (rating >= 1 && rating <= 5 && rating !== current?.nota) void update('rate');
  }

  return (
    <>
      <Rating summary={updatedSummary ?? summary} />
      {response.status === 'loading' ? <p role="status">Carregando suas preferências…</p> : null}
      {response.status === 'error' && !expired ? (
        <p role="alert">Não foi possível consultar suas preferências.{' '}
          <button onClick={() => setAttempt((previous) => previous + 1)}>Tentar novamente</button>
        </p>
      ) : null}
      {current ? (
        <div className="preference-controls">
          <button type="button" className="preference-action" disabled={busy}
            onClick={() => void update('favorite')}>
            {current.favorito ? 'Remover dos favoritos' : 'Adicionar aos favoritos'}
          </button>
          <form className="rating-form" onSubmit={submit}>
            <label>Sua nota
              <select value={rating} disabled={busy} onChange={(event) => setSelectedRating(Number(event.target.value))}>
                <option value={0}>Escolha de 1 a 5</option>
                {[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>{value}</option>)}
              </select>
            </label>
            <button type="submit" className="preference-action" disabled={busy || rating === 0 || rating === current.nota}>
              Salvar nota
            </button>
          </form>
        </div>
      ) : null}
      {feedback ? <p role={feedback.type}>{feedback.text}</p> : null}
    </>
  );
}

type Collection = { itens: (FilmeResumo & { favoritado_em: string })[]; total: number; por_pagina: number };

export function FavoriteCollection({ token, onExpire, onSelect, onClose }: SessionProps & {
  onSelect: (id: number) => void;
  onClose: () => void;
}) {
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const response = useCatalogRequest<Collection>(`favoritos?pagina=${page}`, attempt, token);
  const title = useRef<HTMLHeadingElement>(null);
  const expired = response.status === 'error' && response.httpStatus === 401;
  useEffect(() => { if (expired) onExpire(token); }, [expired, onExpire, token]);
  useEffect(() => { title.current?.focus(); }, []);

  return (
    <section className="collection">
      <button type="button" className="back" onClick={onClose}>← Voltar à conta</button>
      <h1 ref={title} tabIndex={-1}>Meus favoritos</h1>
      {response.status === 'loading' ? <p role="status">Carregando favoritos…</p> : null}
      {response.status === 'error' && !expired ? (
        <p role="alert">Não foi possível carregar seus favoritos.{' '}
          <button onClick={() => setAttempt((previous) => previous + 1)}>Tentar novamente</button>
        </p>
      ) : null}
      {response.status === 'ready' ? (
        <>
          {response.data.itens.length ? (
            <ul className="grid collection-grid">
              {response.data.itens.map((movie) => (
                <li key={movie.id}>
                  <MovieCard movie={movie} onSelect={onSelect} />
                  <span>Salvo em <time dateTime={movie.favoritado_em}>{date.format(new Date(movie.favoritado_em))}</time></span>
                </li>
              ))}
            </ul>
          ) : <p>Nenhum filme nesta página.</p>}
          {response.data.total > response.data.por_pagina || page > 1 ? (
            <div className="pagination">
              <button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>← Anterior</button>
              <span>Página {page}</span>
              <button type="button" disabled={page * response.data.por_pagina >= response.data.total}
                onClick={() => setPage(page + 1)}>Próxima →</button>
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
