import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { HttpError, playbackApi, type EventoReproducao, type QualidadeDemo, type Reproducao } from './api';

const SAVE_INTERVAL_MS = 5_000;
const QUALITY_LABELS: Record<QualidadeDemo, string> = {
  SD: 'SD (360p)',
  HD: 'HD (720p)',
  '4K': '4K (2160p)',
};

type PlayerState =
  | { status: 'idle' | 'opening' | 'finishing' | 'finished' }
  | { status: 'playing'; media: Reproducao }
  | { status: 'error'; message: string };

type PlaybackSession = {
  id: number;
  sequencia: number;
  position: number;
  duration: number;
  loaded: boolean;
  quality: QualidadeDemo;
  resumeOnLoad: boolean;
  finalEvent?: EventoReproducao;
  finalSave?: Promise<void>;
  lastSent: number;
  lastSentAt: number;
};

type FocusTarget = 'video' | 'action' | 'retry';

function openingError(error: unknown) {
  if (error instanceof HttpError) {
    if (error.code === 'limite_reproducoes') {
      return 'Seu plano atingiu o limite de reproduções simultâneas. Feche outro player ou aguarde um espaço e tente novamente.';
    }
    if (error.code === 'reproducao_inativa') return 'Esta reprodução expirou por inatividade. Reabra o vídeo para continuar.';
    if (error.code === 'qualidade_do_plano') return 'Seu plano atual não inclui essa qualidade. Reabra o vídeo para continuar.';
    if (error.status === 403) return 'Você precisa de uma assinatura vigente para assistir.';
    if (error.status === 404) return 'Vídeo indisponível nesta seleção.';
  }
  return 'Não foi possível abrir o vídeo. Tente novamente.';
}

type PlayerOptions = {
  movieId: number;
  onExpire: (token: string) => void;
  initialBack?: RefObject<HTMLButtonElement | null>;
  onFinishing: (token: string, saving: Promise<void>) => void;
};

export function MoviePlayback({ token, onSignIn, ...options }: PlayerOptions & {
  token?: string;
  onSignIn: () => void;
}) {
  return (
    <section className="playback" aria-labelledby="playback-title">
      <h2 id="playback-title">Vídeo demonstrativo</h2>
      {token ? <SignedPlayer key={token} token={token} {...options} /> : (
        <button type="button" className="preference-action" onClick={onSignIn}>Entrar para assistir</button>
      )}
    </section>
  );
}

function SignedPlayer({ movieId, token, onExpire, initialBack, onFinishing }: PlayerOptions & { token: string }) {
  const [state, setState] = useState<PlayerState>({ status: 'idle' });
  const [failed, setFailed] = useState<EventoReproducao>();
  const [quality, setQuality] = useState<QualidadeDemo>('SD');
  const tentativa = useRef<string>(null);
  const active = useRef<PlaybackSession>(null);
  const video = useRef<HTMLVideoElement>(null);
  const qualityPicker = useRef<HTMLSelectElement>(null);
  const action = useRef<HTMLButtonElement>(null);
  const retry = useRef<HTMLButtonElement>(null);
  const nextFocus = useRef<{ source: HTMLElement; target: FocusTarget }>(null);
  const mounted = useRef(false);
  const opened = useRef(false);

  const transferFocus = useCallback((source: HTMLElement | null, target: FocusTarget) => {
    if (source && document.activeElement === source) nextFocus.current = { source, target };
  }, []);

  useLayoutEffect(() => {
    const move = nextFocus.current;
    nextFocus.current = null;
    if (move && (document.activeElement === document.body || document.activeElement === move.source)) {
      const destination = { video: video.current, action: action.current, retry: retry.current };
      destination[move.target]?.focus();
    }
  }, [state, failed]);

  const persist = useCallback((
    session: PlaybackSession, event: EventoReproducao, background = false,
  ) => {
    const saving = playbackApi.save(session.id, token, event, background).then(
      () => {
        if (background || !mounted.current || active.current !== session || session.sequencia !== event.sequencia) return;
        transferFocus(retry.current, event.evento === 'concluir' ? 'action' : 'video');
        setFailed(undefined);
        if (event.evento === 'concluir') {
          active.current = null;
          tentativa.current = null;
          setState({ status: 'finished' });
        }
      },
      (error: unknown) => {
        if (background || !mounted.current || active.current !== session || session.sequencia !== event.sequencia) return;
        if (error instanceof HttpError && error.status === 401) {
          onExpire(token);
        } else if (error instanceof HttpError && [403, 404, 409].includes(error.status)) {
          if (error.code === 'qualidade_do_plano' && (event.qualidade ?? 'SD') !== session.quality) return;
          transferFocus(video.current, 'action');
          transferFocus(qualityPicker.current, 'action');
          transferFocus(retry.current, 'action');
          setFailed(undefined);
          setState({ status: 'error', message: openingError(error) });
        } else {
          if (event.evento === 'concluir') transferFocus(action.current, 'retry');
          setFailed(event);
        }
      },
    );
    if (event.evento !== 'progresso') {
      session.finalSave = saving;
      onFinishing(token, saving);
      void saving.then(() => {
        if (session.finalSave === saving) session.finalSave = undefined;
      });
    }
  }, [onExpire, onFinishing, token, transferFocus]);

  useEffect(() => {
    mounted.current = true;
    function close(persisted: boolean, leavingPage = false) {
      const session = active.current;
      if (!session) return;
      if (session.finalEvent) {
        if (!persisted && (!session.finalSave || leavingPage)) persist(session, session.finalEvent, true);
        return;
      }
      if (persisted) video.current?.pause();
      const event: EventoReproducao = {
        evento: persisted ? 'progresso' : 'encerrar',
        posicao_ms: session.position,
        sequencia: ++session.sequencia,
        ...(session.quality !== 'SD' ? { qualidade: session.quality } : {}),
      };
      if (!persisted) session.finalEvent = event;
      persist(session, event, true);
    }
    function pageHide(event: PageTransitionEvent) {
      close(event.persisted, true);
    }
    window.addEventListener('pagehide', pageHide);
    return () => {
      mounted.current = false;
      window.removeEventListener('pagehide', pageHide);
      close(false);
    };
  }, [persist]);

  const actionBusy = state.status === 'opening' || state.status === 'finishing';

  const open = useCallback(async (focusFrom?: HTMLButtonElement | null) => {
    if (actionBusy) return;
    opened.current = true;
    setState({ status: 'opening' });
    setFailed(undefined);
    try {
      tentativa.current ??= crypto.randomUUID();
      let media: Reproducao;
      try {
        media = await playbackApi.start(movieId, token, tentativa.current);
      } catch (error) {
        if (!(error instanceof HttpError) || error.status !== 409 || error.code || !mounted.current) throw error;
        tentativa.current = crypto.randomUUID();
        media = await playbackApi.start(movieId, token, tentativa.current);
      }
      if (!mounted.current) {
        void playbackApi.save(media.id, token, {
          evento: 'encerrar', posicao_ms: media.posicao_ms, sequencia: 1,
        }, true).catch(() => {});
        return;
      }
      const previous = active.current;
      active.current = {
        id: media.id,
        sequencia: previous?.id === media.id ? previous.sequencia : 0,
        position: previous?.id === media.id ? previous.position : media.posicao_ms,
        duration: media.duracao_ms,
        loaded: false,
        quality: 'SD',
        resumeOnLoad: false,
        lastSent: media.posicao_ms,
        lastSentAt: performance.now(),
      };
      transferFocus(focusFrom ?? action.current, 'video');
      setQuality('SD');
      setState({ status: 'playing', media });
    } catch (error) {
      if (!mounted.current) return;
      if (error instanceof HttpError && error.status === 401) onExpire(token);
      else setState({ status: 'error', message: openingError(error) });
    }
  }, [actionBusy, movieId, onExpire, token, transferFocus]);

  useEffect(() => {
    if (!initialBack || opened.current) return;
    const timer = window.setTimeout(() => {
      if (!opened.current) void open(initialBack.current);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [initialBack, open]);

  function remember(player: HTMLVideoElement, immediate: boolean, playingAgain = false) {
    const session = active.current;
    if (!session?.loaded || player !== video.current || session.finalEvent ||
        player.seeking || !Number.isFinite(player.currentTime)) return;
    session.position = Math.min(session.duration, Math.round(player.currentTime * 1000));
    const now = performance.now();
    if (!playingAgain && (session.position === session.lastSent || (!immediate && now - session.lastSentAt < SAVE_INTERVAL_MS))) return;
    session.lastSent = session.position;
    session.lastSentAt = now;
    persist(session, {
      evento: 'progresso', posicao_ms: session.position, sequencia: ++session.sequencia,
      ...(session.quality !== 'SD' ? { qualidade: session.quality } : {}),
    });
  }

  function changeQuality(next: QualidadeDemo) {
    const session = active.current;
    const player = video.current;
    if (!session || !player || next === session.quality) return;
    if (session.loaded) session.resumeOnLoad = !player.paused && !player.ended;
    remember(player, true);
    session.loaded = false;
    session.quality = next;
    setQuality(next);
  }

  function complete() {
    const session = active.current;
    if (!session || session.finalEvent) return;
    session.finalEvent = {
      evento: 'concluir',
      posicao_ms: session.duration,
      sequencia: ++session.sequencia,
      ...(session.quality !== 'SD' ? { qualidade: session.quality } : {}),
    };
    transferFocus(video.current, 'action');
    setState({ status: 'finishing' });
    persist(session, session.finalEvent);
  }

  return (
    <>
      {state.status === 'error' ? <p role="alert">{state.message}</p> : null}
      {state.status === 'opening' ? <p role="status">Carregando vídeo…</p> : null}
      {state.status === 'finished' ? <p role="status">Vídeo concluído.</p> : null}
      {state.status === 'finishing' && !failed ? <p role="status">Salvando a conclusão…</p> : null}
      {state.status !== 'playing' ? (
        <button
          ref={action}
          type="button"
          className="preference-action"
          aria-disabled={actionBusy || undefined}
          onClick={() => void open()}
        >
          {{
            idle: 'Abrir vídeo',
            opening: 'Abrir vídeo',
            finishing: 'Assistir novamente',
            finished: 'Assistir novamente',
            error: 'Tentar abrir vídeo novamente',
          }[state.status]}
        </button>
      ) : null}
      {state.status === 'playing' ? (
        <>
        {state.media.qualidades.length > 1 ? (
          <label className="playback-quality">
            Qualidade do vídeo
            <select ref={qualityPicker} value={quality} onChange={(event) => changeQuality(event.target.value as QualidadeDemo)}>
              {state.media.qualidades.map((option) => (
                <option key={option} value={option}>{QUALITY_LABELS[option]}</option>
              ))}
            </select>
          </label>
        ) : null}
        <video
          key={quality}
          ref={video}
          tabIndex={0}
          aria-label="Vídeo demonstrativo do Trama, sem áudio"
          src={quality === 'SD' ? state.media.midia_url : `${state.media.midia_url}?qualidade=${quality}`}
          controls
          playsInline
          preload="metadata"
          onLoadedMetadata={(event) => {
            const session = active.current;
            const player = event.currentTarget;
            if (!session || player !== video.current) return;
            if (session.position && session.position / 1000 < player.duration) player.currentTime = session.position / 1000;
            session.loaded = true;
            if (session.resumeOnLoad) {
              session.resumeOnLoad = false;
              void player.play().catch(() => {});
            }
          }}
          onTimeUpdate={(event) => remember(event.currentTarget, false)}
          onPlay={(event) => remember(event.currentTarget, true, true)}
          onSeeked={(event) => remember(event.currentTarget, true)}
          onPause={(event) => remember(event.currentTarget, true)}
          onEnded={complete}
          onError={() => {
            transferFocus(video.current, 'action');
            transferFocus(qualityPicker.current, 'action');
            transferFocus(retry.current, 'action');
            setFailed(undefined);
            setState({ status: 'error', message: 'Não foi possível carregar o vídeo. Tente novamente.' });
          }}
        />
        </>
      ) : null}
      {failed ? (
        <>
          <p role="alert">Não foi possível salvar o progresso.</p>
          <button ref={retry} type="button" className="preference-action" onClick={() => {
            if (active.current && active.current.sequencia === failed.sequencia) persist(active.current, failed);
          }}>Tentar salvar novamente</button>
        </>
      ) : null}
    </>
  );
}
