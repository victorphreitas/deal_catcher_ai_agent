import { type FormEvent, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import client from '../api/client';
import type { AxiosError } from 'axios';

interface ApiError {
  detail: string;
}

type Stage = 'request' | 'complete' | 'done';

export default function ResetPassword() {
  const navigate = useNavigate();
  const [params] = useSearchParams();

  // If a ?token= param is present (from the reset email link), jump straight to complete stage
  const initialToken = params.get('token') ?? '';
  const [stage, setStage]           = useState<Stage>(initialToken ? 'complete' : 'request');
  const [email, setEmail]           = useState('');
  const [token, setToken]           = useState(initialToken);
  const [newPassword, setNewPassword] = useState('');
  const [confirm, setConfirm]       = useState('');
  const [loading, setLoading]       = useState(false);
  const [error, setError]           = useState('');
  const [info, setInfo]             = useState('');

  async function handleRequest(e: FormEvent) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await client.post<{ message: string }>('/api/auth/reset-request', { email });
      setInfo(res.data.message);
      setStage('complete');
    } catch (err) {
      const axiosErr = err as AxiosError<ApiError>;
      setError(axiosErr.response?.data?.detail ?? 'Ein Fehler ist aufgetreten. Bitte erneut versuchen.');
    } finally {
      setLoading(false);
    }
  }

  async function handleComplete(e: FormEvent) {
    e.preventDefault();
    setError('');
    if (newPassword !== confirm) {
      setError('Passwörter stimmen nicht überein.');
      return;
    }
    setLoading(true);
    try {
      await client.post('/api/auth/reset-complete', { token, new_password: newPassword });
      setStage('done');
    } catch (err) {
      const axiosErr = err as AxiosError<ApiError>;
      setError(axiosErr.response?.data?.detail ?? 'Ungültiger oder abgelaufener Reset-Token.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-base px-4 py-12">
      <div className="w-full max-w-md animate-fade-in">
        <div className="card p-10">

          <div className="mb-6">
            <span className="pill bg-brand/10 border border-brand/30 text-brand">
              ◈ Deal Catcher · M&amp;A Intelligence
            </span>
          </div>

          <h1 className="mb-1 text-2xl font-extrabold gradient-text">
            {stage === 'done' ? 'Passwort zurückgesetzt' : 'Passwort zurücksetzen'}
          </h1>
          <p className="mb-8 text-sm text-muted">
            {stage === 'request' && 'E-Mail-Adresse eingeben, um einen Reset-Link zu erhalten.'}
            {stage === 'complete' && 'Token aus der E-Mail eingeben und neues Passwort wählen.'}
            {stage === 'done' && 'Ihr Passwort wurde erfolgreich aktualisiert.'}
          </p>

          {/* ── Stage: request ── */}
          {stage === 'request' && (
            <form onSubmit={handleRequest} className="space-y-4" noValidate>
              <div>
                <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                  E-Mail
                </label>
                <input
                  className="input"
                  type="email"
                  placeholder="you@example.com"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>

              {error && (
                <p className="rounded-lg border border-crisis-acute/30 bg-crisis-acute/10 px-4 py-3 text-sm text-crisis-acute animate-fade-in">
                  {error}
                </p>
              )}

              <button type="submit" className="btn-primary px-6 py-2 mt-2" disabled={loading}>
                {loading ? (
                  <span className="flex items-center justify-center gap-2">
                    <span className="h-4 w-4 animate-spin rounded-full border-2 border-base/40 border-t-base" />
                    Wird gesendet…
                  </span>
                ) : (
                  'Reset-Link senden'
                )}
              </button>
            </form>
          )}

          {/* ── Stage: complete ── */}
          {stage === 'complete' && (
            <form onSubmit={handleComplete} className="space-y-4" noValidate>
              {info && (
                <p className="rounded-lg border border-crisis-stable/30 bg-crisis-stable/10 px-4 py-3 text-sm text-crisis-stable animate-fade-in">
                  {info}
                </p>
              )}

              <div>
                <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                  Reset-Token
                </label>
                <input
                  className="input font-mono text-xs"
                  type="text"
                  placeholder="Token aus E-Mail einfügen"
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                />
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                  Neues Passwort
                </label>
                <input
                  className="input"
                  type="password"
                  placeholder="••••••••"
                  autoComplete="new-password"
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                  Passwort bestätigen
                </label>
                <input
                  className="input"
                  type="password"
                  placeholder="••••••••"
                  autoComplete="new-password"
                  required
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                />
              </div>

              {error && (
                <p className="rounded-lg border border-crisis-acute/30 bg-crisis-acute/10 px-4 py-3 text-sm text-crisis-acute animate-fade-in">
                  {error}
                </p>
              )}

              <button type="submit" className="btn-primary mt-2" disabled={loading}>
                {loading ? (
                  <span className="flex items-center justify-center gap-2">
                    <span className="h-4 w-4 animate-spin rounded-full border-2 border-base/40 border-t-base" />
                    Wird zurückgesetzt…
                  </span>
                ) : (
                  'Neues Passwort festlegen'
                )}
              </button>
            </form>
          )}

          {/* ── Stage: done ── */}
          {stage === 'done' && (
            <button
              type="button"
              className="btn-primary"
              onClick={() => navigate('/login', { replace: true })}
            >
              Zurück zur Anmeldung
            </button>
          )}

        </div>

        <p className="mt-4 text-center text-xs text-footer">
          <button
            type="button"
            className="text-brand hover:text-brand-dark"
            onClick={() => navigate('/login')}
          >
            ← Zurück zur Anmeldung
          </button>
        </p>

        <p className="mt-4 text-center text-xs text-footer">
          Deal Catcher AI Agent · M&amp;A-Krisenradar
        </p>
      </div>
    </div>
  );
}
