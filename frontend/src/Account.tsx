import { useEffect, useRef, useState, type FormEvent } from 'react';
import { accountApi, HttpError, type Pais } from './api';
import { Subscriptions } from './Subscriptions';
import type { AuthSession } from './useAuthSession';

type FormMode = 'login' | 'cadastro' | 'recuperacao' | 'redefinir';
type Feedback = { kind: 'success' | 'error'; message: string; field?: string };
type CountryOptions =
  | { status: 'loading' | 'unavailable' }
  | { status: 'ready'; items: Pais[] };

type Props = {
  auth: AuthSession;
  countries: CountryOptions;
  onRetryCountries: () => void;
  resetToken: string | null;
  onDiscardReset: () => void;
  onClose: () => void;
  onOpenFavorites: () => void;
};

const formTitles: Record<FormMode, string> = {
  login: 'Boas-vindas de volta',
  cadastro: 'Crie sua conta',
  recuperacao: 'Recuperar acesso',
  redefinir: 'Defina uma nova senha',
};

const submitLabels: Record<FormMode, string> = {
  login: 'Entrar',
  cadastro: 'Criar conta',
  recuperacao: 'Enviar instruções',
  redefinir: 'Alterar senha',
};

const validationMessages: Record<string, string> = {
  email: 'Informe um email válido.',
  senha: 'Informe uma senha de 10 a 128 caracteres.',
  nome_completo: 'Informe seu nome completo.',
  data_nascimento: 'Informe uma data de nascimento válida.',
  id_pais: 'Selecione um país válido.',
};

const invalidLink = 'Este link é inválido, expirou ou já foi usado. Solicite um novo link.';

function submissionError(error: unknown, mode: FormMode): Feedback {
  if (error instanceof HttpError) {
    switch (error.status) {
      case 401:
        if (mode === 'login') return { kind: 'error', message: 'Email ou senha inválidos.' };
        break;
      case 409:
        return { kind: 'error', message: 'Já existe uma conta com este email.', field: 'email' };
      case 422: {
        const field = error.field ?? (mode === 'recuperacao' ? 'email' : undefined);
        return {
          kind: 'error',
          field,
          message: (field && validationMessages[field]) || 'Confira os dados informados.',
        };
      }
      case 429:
        return { kind: 'error', message: 'Muitas tentativas. Aguarde e tente novamente.' };
      case 503:
        return {
          kind: 'error',
          message: mode === 'recuperacao'
            ? 'A recuperação está indisponível no momento. Tente novamente mais tarde.'
            : 'O serviço está indisponível no momento. Tente novamente mais tarde.',
        };
    }
  }
  return { kind: 'error', message: 'Não foi possível concluir a operação. Tente novamente.' };
}

function FeedbackMessage({ feedback }: { feedback: Feedback }) {
  return <p id="account-feedback" role={feedback.kind === 'error' ? 'alert' : 'status'}>{feedback.message}</p>;
}

function AccountDetails({ auth, onOpenFavorites }: { auth: AuthSession; onOpenFavorites: () => void }) {
  const { state } = auth;
  if (state.status === 'signing-out') return <p role="status">Encerrando sessão…</p>;
  if (state.status === 'checking' || state.status === 'unchecked') {
    return <p role="status">Carregando sua conta…</p>;
  }
  if (state.status !== 'authenticated' && state.status !== 'account-unavailable') return null;

  return (
    <div className="account-details">
      {state.status === 'authenticated' ? (
        <>
          <p>{state.account.email}</p>
          <p><button type="button" className="preference-action" onClick={onOpenFavorites}>Meus favoritos</button></p>
        </>
      ) : (
        <>
          <p role="alert">Não foi possível carregar sua conta. Tente novamente.</p>
          <button type="button" className="back" onClick={auth.checkAccount}>Tentar novamente</button>
        </>
      )}
      {state.logoutFailed ? (
        <p role="alert">Não foi possível encerrar a sessão. Tente sair novamente.</p>
      ) : null}
      <button type="button" className="account-action" onClick={auth.logout}>
        {state.logoutFailed ? 'Tentar sair novamente' : 'Sair da conta'}
      </button>
    </div>
  );
}

export function Account({ auth, countries, onRetryCountries, resetToken, onDiscardReset, onClose, onOpenFavorites }: Props) {
  const [formMode, setFormMode] = useState<FormMode | null>(() => resetToken === null ? null : 'redefinir');
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [busy, setBusy] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  const form = useRef<HTMLFormElement>(null);

  const { state } = auth;
  const anonymous = state.status === 'anonymous' || state.status === 'signing-in';
  const mode = formMode ?? (anonymous ? 'login' : 'conta');
  const heading = mode === 'conta'
    ? state.status === 'authenticated' ? `Olá, ${state.account.nome_completo}` : 'Minha conta'
    : formTitles[mode];
  const resetUnavailable = mode === 'redefinir' && !resetToken;
  const countriesUnavailable = mode === 'cadastro' && (
    countries.status !== 'ready' || countries.items.length === 0
  );

  useEffect(() => {
    title.current?.focus();
  }, [mode]);

  useEffect(() => {
    if (busy || !feedback?.field) return;
    const element = form.current?.elements.namedItem(feedback.field);
    if (element instanceof HTMLElement) element.focus();
  }, [busy, feedback]);

  function show(next: FormMode | null) {
    if (mode === 'redefinir') onDiscardReset();
    if (next === null && state.status === 'unchecked') auth.checkAccount();
    setFeedback(null);
    setFormMode(next);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || mode === 'conta' || resetUnavailable || countriesUnavailable) return;
    const element = event.currentTarget;
    const data = new FormData(element);
    const email = String(data.get('email') ?? '').trim();
    const senha = String(data.get('senha') ?? '');
    setBusy(true);
    setFeedback(null);
    try {
      switch (mode) {
        case 'login':
          await auth.login({ email, senha });
          element.reset();
          return;
        case 'cadastro': {
          const { mensagem } = await accountApi.cadastro({
            email,
            senha,
            nome_completo: String(data.get('nome_completo') ?? '').trim(),
            data_nascimento: String(data.get('data_nascimento') ?? ''),
            id_pais: Number(data.get('id_pais')),
          });
          show(null);
          setFeedback({ kind: 'success', message: mensagem });
          return;
        }
        case 'recuperacao': {
          const { mensagem } = await accountApi.recuperar(email);
          setFeedback({ kind: 'success', message: mensagem });
          return;
        }
        case 'redefinir': {
          if (resetToken === null) return;
          const { mensagem } = await accountApi.redefinir(resetToken, senha);
          auth.discardSession();
          show(null);
          setFeedback({ kind: 'success', message: mensagem });
        }
      }
    } catch (error) {
      if (mode === 'redefinir' && error instanceof HttpError && (
        error.status === 400 || (error.status === 422 && error.field === 'token')
      )) {
        onDiscardReset();
        return;
      }
      setFeedback(submissionError(error, mode));
    } finally {
      setBusy(false);
    }
  }

  function fieldProps(field: string, hint?: string) {
    const invalid = feedback?.kind === 'error' && feedback.field === field;
    return {
      name: field,
      'aria-invalid': invalid || undefined,
      'aria-describedby': invalid ? 'account-feedback' : hint,
    };
  }

  return (
    <section className="account" aria-labelledby="account-title">
      <button type="button" className="back" disabled={busy} onClick={onClose}>← Voltar ao catálogo</button>
      <p className="eyebrow">SUA CONTA</p>
      <h1 id="account-title" ref={title} tabIndex={-1}>{heading}</h1>
      {mode === 'login' && state.status === 'anonymous' && state.notice === 'expired' && !feedback ? (
        <p role="alert">Sessão inválida ou expirada. Entre novamente.</p>
      ) : null}
      {mode === 'login' && state.status === 'anonymous' && state.notice === 'signed-out' && !feedback ? (
        <p role="status">Sessão encerrada.</p>
      ) : null}

      {mode === 'conta' ? <AccountDetails auth={auth} onOpenFavorites={onOpenFavorites} /> : null}
      {mode === 'conta' && state.status === 'authenticated' ? (
        <Subscriptions key={state.token} token={state.token} onExpire={auth.expireSession} />
      ) : null}
      {resetUnavailable ? <p role="alert">{invalidLink}</p> : null}
      {mode !== 'conta' && !resetUnavailable ? (
        <form className="account-form" key={mode} onSubmit={submit} ref={form}>
          <fieldset disabled={busy} aria-busy={busy || undefined}>
            {mode === 'cadastro' ? (
              <>
                <label>
                  Nome completo
                  <input {...fieldProps('nome_completo')} autoComplete="name" required minLength={2} maxLength={150} />
                </label>
                <label>
                  Data de nascimento
                  <input {...fieldProps('data_nascimento')} type="date" autoComplete="bday" required />
                </label>
                <label>
                  País
                  <select {...fieldProps('id_pais')} autoComplete="country" required disabled={countriesUnavailable}>
                    <option value="">Selecione um país</option>
                    {countries.status === 'ready' ? countries.items.map((country) => (
                      <option value={country.id} key={country.id}>{country.nome}</option>
                    )) : null}
                  </select>
                </label>
                {countries.status === 'loading' ? <p role="status">Carregando países…</p> : null}
                {countries.status === 'unavailable' || (countries.status === 'ready' && !countries.items.length) ? (
                  <div>
                    <p role="alert">Não foi possível listar os países disponíveis.</p>
                    <button type="button" className="back" onClick={onRetryCountries}>Tentar novamente</button>
                  </div>
                ) : null}
              </>
            ) : null}
            {mode !== 'redefinir' ? (
              <label>
                Email
                <input
                  {...fieldProps('email')}
                  type="email"
                  autoComplete={mode === 'recuperacao' ? 'email' : 'username'}
                  required
                  maxLength={254}
                  spellCheck={false}
                />
              </label>
            ) : null}
            {mode !== 'recuperacao' ? (
              <div className="account-password">
                <label>
                  Senha
                  <input
                    {...fieldProps('senha', 'account-password-hint')}
                    type="password"
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    required
                    minLength={10}
                    maxLength={128}
                  />
                </label>
                <small id="account-password-hint">Mínimo de 10 caracteres.</small>
              </div>
            ) : null}
            {feedback ? <FeedbackMessage feedback={feedback} /> : null}
            <button className="account-action" type="submit" disabled={countriesUnavailable}>
              {busy ? 'Aguarde…' : submitLabels[mode]}
            </button>
          </fieldset>
          {busy ? <p role="status">Enviando dados…</p> : null}
        </form>
      ) : null}

      <div className="account-links">
        {mode === 'login' ? (
          <>
            <button type="button" disabled={busy} onClick={() => show('cadastro')}>Criar conta</button>
            <button type="button" disabled={busy} onClick={() => show('recuperacao')}>Esqueci minha senha</button>
          </>
        ) : null}
        {resetUnavailable ? (
          <button type="button" onClick={() => show('recuperacao')}>Solicitar novo link</button>
        ) : null}
        {mode !== 'login' && mode !== 'conta' ? (
          <button type="button" disabled={busy} onClick={() => show(null)}>
            {anonymous ? 'Voltar para entrar' : 'Voltar à conta'}
          </button>
        ) : null}
      </div>
    </section>
  );
}
