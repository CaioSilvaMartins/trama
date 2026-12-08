import { useEffect, useRef, useState } from 'react';
import { HttpError, subscriptionsApi, type Assinaturas, type PeriodoAssinatura } from './api';

type LoadState =
  | { status: 'loading' | 'error' }
  | { status: 'ready'; data: Assinaturas };

const currency = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const localTime = new Intl.DateTimeFormat('pt-BR', {
  dateStyle: 'short',
  timeStyle: 'medium',
});

const periodLabels: Record<PeriodoAssinatura['situacao'], string> = {
  vigente: 'Vigente',
  encerrada: 'Encerrada',
  programada: 'Programada',
};

function PeriodTime({ value }: { value: string }) {
  return <time dateTime={value}>{localTime.format(new Date(value))}</time>;
}

function actionError(error: unknown) {
  if (error instanceof HttpError && error.status === 404) return 'Este plano não está disponível.';
  if (error instanceof HttpError && error.status === 409) {
    return 'Não foi possível alterar a vigência. Atualize a assinatura e tente novamente.';
  }
  return 'Não foi possível confirmar a alteração. Atualize a assinatura para conferir a situação.';
}

export function Subscriptions({ token, onExpire }: { token: string; onExpire: (token: string) => void }) {
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const keepButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    subscriptionsApi.list(token, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ status: 'ready', data });
      },
      (reason: unknown) => {
        if (controller.signal.aborted) return;
        if (reason instanceof HttpError && reason.status === 401) onExpire(token);
        else setState({ status: 'error' });
      },
    );
    return () => controller.abort();
  }, [attempt, token, onExpire]);

  useEffect(() => {
    if (confirmCancel) keepButton.current?.focus();
  }, [confirmCancel]);

  function retry() {
    setError(null);
    setFeedback(null);
    setConfirmCancel(false);
    setState({ status: 'loading' });
    setAttempt((current) => current + 1);
  }

  async function change(planId: number | null) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const data = await (planId === null
        ? subscriptionsApi.cancel(token)
        : subscriptionsApi.select(token, planId));
      setState({ status: 'ready', data });
      setConfirmCancel(false);
      setFeedback(planId === null ? 'Assinatura cancelada.' : 'Plano atualizado.');
      heading.current?.focus();
    } catch (reason) {
      if (reason instanceof HttpError && reason.status === 401) onExpire(token);
      else setError(actionError(reason));
    } finally {
      setBusy(false);
    }
  }

  const data = state.status === 'ready' ? state.data : null;
  const current = data?.planos.find((plan) => plan.id === data.vigente?.id_plano);
  const planNames = new Map(data?.planos.map((plan) => [plan.id, plan.nome]));

  return (
    <section className="subscriptions" aria-labelledby="subscriptions-title">
      <h2 id="subscriptions-title" ref={heading} tabIndex={-1}>Assinatura</h2>
      {state.status === 'loading' ? <p role="status">Carregando assinatura…</p> : null}
      {state.status === 'error' ? (
        <>
          <p role="alert">Não foi possível carregar a assinatura.</p>
          <button type="button" className="preference-action" onClick={retry}>Recarregar assinatura</button>
        </>
      ) : null}
      {data ? (
        <>
          <p>{current ? <>Plano vigente <strong>{current.nome}</strong></> : 'Sem plano vigente.'}</p>
          {busy ? <p role="status">Atualizando assinatura…</p> : null}
          {feedback ? <p role="status">{feedback}</p> : null}
          {error ? (
            <>
              <p role="alert">{error}</p>
              <button type="button" className="preference-action" onClick={retry}>Recarregar assinatura</button>
            </>
          ) : null}
          {current ? (
            <div className="subscription-cancel">
              <button type="button" className="preference-action" ref={cancelButton} disabled={busy}
                aria-expanded={confirmCancel} aria-controls="subscription-cancel-confirm"
                onClick={() => setConfirmCancel((open) => !open)}>
                Cancelar assinatura
              </button>
              <div id="subscription-cancel-confirm" hidden={!confirmCancel}>
                <p>O cancelamento encerra a vigência imediatamente.</p>
                <div className="subscription-actions">
                  <button type="button" className="preference-action" ref={keepButton} disabled={busy}
                    onClick={() => { setConfirmCancel(false); cancelButton.current?.focus(); }}>
                    Manter plano
                  </button>
                  <button type="button" className="preference-action" disabled={busy}
                    onClick={() => change(null)}>
                    Confirmar cancelamento
                  </button>
                </div>
              </div>
            </div>
          ) : null}
          <h3 id="subscription-plans-title">Planos demonstrativos</h3>
          <p>Sem cobrança. Contratações e trocas entram em vigor imediatamente.</p>
          {data.planos.length ? (
            <ul className="subscription-plans" aria-labelledby="subscription-plans-title">
              {data.planos.map((plan) => (
                <li key={plan.id} role="listitem">
                  <h4>{plan.nome}</h4>
                  <p>{currency.format(plan.valor_mensal)} por mês</p>
                  <p>{plan.quantidade_dispositivos} {plan.quantidade_dispositivos === 1 ? 'dispositivo' : 'dispositivos'}
                    {' · '}{plan.qualidade_maxima === 'FULL_HD' ? 'Full HD' : plan.qualidade_maxima}</p>
                  {plan.id === current?.id ? <p><strong>Plano atual</strong></p> : (
                    <button type="button" className="preference-action" disabled={busy || confirmCancel}
                      onClick={() => change(plan.id)}>
                      {current ? 'Trocar para' : 'Contratar'} {plan.nome}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : <p>Nenhum plano disponível.</p>}
          <h3 id="subscription-history-title">Histórico de assinaturas</h3>
          {data.historico.length ? (
            <ol className="subscription-history" aria-labelledby="subscription-history-title">
              {data.historico.map((period) => (
                <li key={period.id} role="listitem">
                  <strong>{planNames.get(period.id_plano)}</strong>
                  <span>{periodLabels[period.situacao]}</span>
                  <span>Início <PeriodTime value={period.inicio} /></span>
                  <span>{period.termino ? <>Término <PeriodTime value={period.termino} /></> : 'Sem término definido'}</span>
                </li>
              ))}
            </ol>
          ) : <p>Nenhuma assinatura no histórico.</p>}
        </>
      ) : null}
    </section>
  );
}
