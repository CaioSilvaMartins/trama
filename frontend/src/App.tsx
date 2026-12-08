import { useEffect, useRef, useState } from 'react';
import { Account } from './Account';
import { type Pais } from './api';
import { Catalog, initialFilters, MovieDetail, useCatalogRequest, type Genero } from './Catalog';
import { FavoriteCollection, MovieInteractions } from './Preferences';
import { useAuthSession } from './useAuthSession';

export function App() {
  const auth = useAuthSession();
  const [resetToken, setResetToken] = useState(() =>
    new URLSearchParams(window.location.search).get('recuperacao'),
  );
  const [accountOpen, setAccountOpen] = useState(() => resetToken !== null);
  const [filters, setFilters] = useState(initialFilters);
  const [selected, setSelected] = useState<number | null>(null);
  const [favoritesOpen, setFavoritesOpen] = useState(false);
  const [retry, setRetry] = useState(0);
  const accountButton = useRef<HTMLButtonElement>(null);
  const token = auth.state.status === 'authenticated' ? auth.state.token : undefined;

  const generos = useCatalogRequest<Genero[]>('generos', retry);
  const paises = useCatalogRequest<Pais[]>('paises', retry);
  const countries = paises.status === 'ready'
    ? { status: paises.status, items: paises.data }
    : { status: paises.status === 'error' ? 'unavailable' as const : 'loading' as const };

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
    if (auth.state.status === 'unchecked') auth.checkAccount();
    setSelected(id);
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
        {accountOpen || (favoritesOpen && !token && selected === null) ? (
          <Account auth={auth} countries={countries} onRetryCountries={retryRequest}
            resetToken={resetToken} onDiscardReset={() => setResetToken(null)}
            onClose={() => {
              if (!token) setFavoritesOpen(false);
              closeAccount();
            }} onOpenFavorites={openFavorites} />
        ) : selected !== null ? (
          <MovieDetail key={selected} id={selected} pais={favoritesOpen ? '' : filters.pais} attempt={retry}
            fromFavorites={favoritesOpen} onRetry={retryRequest} onClose={closeMovie}
            renderPreferences={(movie) => (
              <MovieInteractions movieId={movie.id} summary={movie.avaliacoes} token={token}
                checking={auth.state.status === 'checking'} onSignIn={openAccount} onExpire={auth.expireSession} />
            )} />
        ) : favoritesOpen && token ? (
          <FavoriteCollection token={token} onExpire={auth.expireSession} onSelect={openMovie} onClose={closeFavorites} />
        ) : (
          <Catalog filters={filters} generos={generos.status === 'ready' ? generos.data : []}
            paises={paises.status === 'ready' ? paises.data : []}
            optionsFailed={generos.status === 'error' || paises.status === 'error'}
            attempt={retry} onRetry={retryRequest} onChange={setFilters} onSelect={openMovie} />
        )}
      </main>
      <footer><span><span aria-hidden="true">◒</span> &nbsp; TRAMA</span></footer>
    </>
  );
}
