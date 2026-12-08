import { useCallback, useEffect, useState } from 'react';
import { accountApi, HttpError, type Conta, type Credenciais } from './api';

const SESSION_KEY = 'sessao';

type VerifiedSession =
  | { status: 'authenticated'; token: string; account: Conta; logoutFailed?: boolean }
  | { status: 'account-unavailable'; token: string; logoutFailed?: boolean };

type AuthState =
  | { status: 'anonymous'; notice?: 'expired' | 'signed-out' }
  | { status: 'signing-in' }
  | { status: 'unchecked' | 'checking' | 'signing-out'; token: string }
  | VerifiedSession;

function initialSession(verifyOnLoad: boolean): AuthState {
  const token = sessionStorage.getItem(SESSION_KEY);
  return token ? { status: verifyOnLoad ? 'checking' : 'unchecked', token } : { status: 'anonymous' };
}

export function useAuthSession(verifyOnLoad: boolean) {
  const [state, setState] = useState<AuthState>(() => initialSession(verifyOnLoad));

  useEffect(() => {
    if (state.status !== 'checking') return;

    const { token } = state;
    const controller = new AbortController();
    accountApi.conta(token, controller.signal).then(
      (account) => {
        if (controller.signal.aborted) return;
        setState((current) => current === state ? { status: 'authenticated', token, account } : current);
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof HttpError && error.status === 401) {
          if (sessionStorage.getItem(SESSION_KEY) === token) sessionStorage.removeItem(SESSION_KEY);
          setState((current) => current === state ? { status: 'anonymous', notice: 'expired' } : current);
          return;
        }
        setState((current) => current === state ? { status: 'account-unavailable', token } : current);
      },
    );
    return () => controller.abort();
  }, [state]);

  function checkAccount() {
    setState((current) => {
      switch (current.status) {
        case 'unchecked':
        case 'authenticated':
        case 'account-unavailable':
          return { status: 'checking', token: current.token };
        default:
          return current;
      }
    });
  }

  async function login(credentials: Credenciais) {
    setState({ status: 'signing-in' });
    try {
      const { token } = await accountApi.login(credentials);
      sessionStorage.setItem(SESSION_KEY, token);
      setState({ status: 'checking', token });
    } catch (error) {
      setState({ status: 'anonymous' });
      throw error;
    }
  }

  function discardSession(notice?: 'signed-out') {
    sessionStorage.removeItem(SESSION_KEY);
    setState({ status: 'anonymous', notice });
  }

  const expireSession = useCallback((token: string) => {
    if (sessionStorage.getItem(SESSION_KEY) !== token) return;
    sessionStorage.removeItem(SESSION_KEY);
    setState((current) => 'token' in current && current.token === token
      ? { status: 'anonymous', notice: 'expired' }
      : current);
  }, []);

  async function logout() {
    if (state.status !== 'authenticated' && state.status !== 'account-unavailable') return;

    setState({ status: 'signing-out', token: state.token });
    try {
      await accountApi.logout(state.token);
    } catch (error) {
      if (!(error instanceof HttpError && error.status === 401)) {
        setState({ ...state, logoutFailed: true });
        return;
      }
    }
    discardSession('signed-out');
  }

  return { state, checkAccount, login, logout, discardSession, expireSession };
}

export type AuthSession = ReturnType<typeof useAuthSession>;
