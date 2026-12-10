import { useCallback, useEffect, useRef, useState } from 'react';
import { Account } from './Account';
import { type Pais } from './api';
import { Catalog, initialFilters, MovieDetail, useCatalogRequest, type Genero } from './Catalog';
import { MoviePlayback } from './Playback';
import { FavoriteCollection, MovieInteractions } from './Preferences';
import { useAuthSession } from './useAuthSession';

export function App() {
  const [resetToken, setResetToken] = useState(() =>
    new URLSearchParams(window.location.search).get('recuperacao'),
  );
  const auth = useAuthSession(resetToken === null);
  const account = auth.state.status === 'authenticated' ? auth.state : null;
  const token = account?.token;
  const catalogReady = auth.state.status === 'anonymous' || account !== null;
  const catalogScope = account ? `${account.token}:${account.account.id_pais}` : 'visitor';
  const [accountOpen, setAccountOpen] = useState(() => resetToken !== null);
  const [catalog, setCatalog] = useState({ scope: catalogScope, filters: initialFilters });
  const [selected, setSelected] = useState<{ id: number; resumeToken?: string } | null>(null);
  const [favoritesOpen, setFavoritesOpen] = useState(false);
  const [retry, setRetry] = useState(0);
  const accountButton = useRef<HTMLButtonElement>(null);
  const pendingPlayback = useRef<{ token: string; settled: Promise<void> }>(null);
  const scopeChanged = catalogReady && catalog.scope !== catalogScope;
  const filters = scopeChanged ? { ...catalog.filters, pagina: 1 } : catalog.filters;
  if (scopeChanged) setCatalog({ scope: catalogScope, filters });

  const generos = useCatalogRequest<Genero[]>('generos', retry);
  const paises = useCatalogRequest<Pais[]>('paises', retry);
  const countries = paises.status === 'ready'
    ? { status: paises.status, items: paises.data }
    : { status: paises.status === 'error' ? 'unavailable' as const : 'loading' as const };

  const onPlaybackFinishing = useCallback((savedToken: string, saving: Promise<void>) => {
    const previous = pendingPlayback.current;
    const writes = previous?.token === savedToken ? [previous.settled, saving] : [saving];
    const settled = Promise.allSettled(writes).then(() => {});
    const pending = { token: savedToken, settled };
    pendingPlayback.current = pending;
    void settled.then(() => {
      if (pendingPlayback.current === pending) pendingPlayback.current = null;
    });
  }, []);

  const waitForPlayback = useCallback((catalogToken?: string) => {
    const pending = pendingPlayback.current;
    return pending && pending.token === catalogToken ? pending.settled : undefined;
  }, []);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (!url.searchParams.has('recuperacao')) return;
    url.searchParams.delete('recuperacao');
    window.history.replaceState(window.history.state, '', url);
  }, []);

  function openAccount() {
    if (accountOpen) return;
    auth.checkAccount();
    setAccountOpen(true);
  }

  function closeAccount() {
    if (auth.state.status === 'unchecked') auth.checkAccount();
    setResetToken(null);
    setAccountOpen(false);
    accountButton.current?.focus();
  }

  function retryRequest() {
    setRetry((attempt) => attempt + 1);
  }

  function closeMovie() {
    setSelected(null);
    if (!favoritesOpen) window.requestAnimationFrame(() => document.getElementById('catalog-title')?.focus());
  }

  function openMovie(id: number) {
    setSelected({ id });
  }

  function openFavorites() {
    setSelected(null);
    setAccountOpen(false);
    setFavoritesOpen(true);
  }

  function closeFavorites() {
    setFavoritesOpen(false);
    setAccountOpen(true);
  }

  return (
    <>
      <header>
        <a className="brand" href="/" aria-label="Trama, início"><span aria-hidden="true">◒</span> TRAMA</a>
        <button type="button" className="header-account" ref={accountButton} onClick={openAccount}>
          Minha conta <span aria-hidden="true">↗</span>
        </button>
      </header>
      <main>
        {accountOpen || (favoritesOpen && !token) ? (
          <Account auth={auth} countries={countries} onRetryCountries={retryRequest}
            resetToken={resetToken} onDiscardReset={() => setResetToken(null)}
            onClose={() => {
              if (favoritesOpen && !token) {
                setFavoritesOpen(false);
                setSelected(null);
              }
              closeAccount();
            }} onOpenFavorites={openFavorites} />
        ) : !catalogReady ? (
          <section className="catalog">
            {auth.state.status === 'account-unavailable' ? (
              <p role="alert">Não foi possível carregar sua conta. <button onClick={auth.checkAccount}>Tentar novamente</button></p>
            ) : <p role="status">Carregando sua conta…</p>}
          </section>
        ) : selected !== null ? (
          <MovieDetail key={selected.id} id={selected.id} pais={filters.pais} attempt={retry}
            token={token} onExpire={auth.expireSession}
            fromFavorites={favoritesOpen} onRetry={retryRequest} onClose={closeMovie}
            renderPlayback={(movie, back) => (
              <MoviePlayback movieId={movie.id} token={token} onSignIn={openAccount} onExpire={auth.expireSession}
                initialBack={token && selected.resumeToken === token ? back : undefined} onFinishing={onPlaybackFinishing} />
            )}
            renderPreferences={(movie) => (
              <MovieInteractions movieId={movie.id} summary={movie.avaliacoes} token={token}
                onSignIn={openAccount} onExpire={auth.expireSession} />
            )} />
        ) : favoritesOpen && token ? (
          <FavoriteCollection token={token} onExpire={auth.expireSession} onSelect={openMovie} onClose={closeFavorites} />
        ) : (
          <Catalog filters={filters} generos={generos.status === 'ready' ? generos.data : []}
            paises={paises.status === 'ready' ? paises.data : []}
            optionsFailed={generos.status === 'error' || (!token && paises.status === 'error')}
            token={token} onExpire={auth.expireSession}
            attempt={retry} onRetry={retryRequest}
            onChange={(next) => setCatalog({ scope: catalogScope, filters: next })} onSelect={openMovie}
            onResume={(id) => setSelected({ id, resumeToken: token })} waitForPlayback={waitForPlayback} />
        )}
      </main>
      <footer><span><span aria-hidden="true">◒</span> &nbsp; TRAMA</span></footer>
    </>
  );
}
