import { type FormEvent, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import type { AxiosError } from 'axios';

type Mode = 'signin' | 'signup';

interface ApiError {
  detail: string;
}

export default function Login() {
  const { signIn, signUp } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode]       = useState<Mode>('signin');
  const [email, setEmail]     = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError]     = useState('');

  function toggleMode() {
    setMode((m) => (m === 'signin' ? 'signup' : 'signin'));
    setError('');
    setConfirm('');
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError('');

    if (mode === 'signup' && password !== confirm) {
      setError('Passwörter stimmen nicht überein.');
      return;
    }

    setLoading(true);
    try {
      if (mode === 'signin') {
        await signIn(email, password);
      } else {
        await signUp(email, password);
      }
      navigate('/', { replace: true });
    } catch (err) {
      const axiosErr = err as AxiosError<ApiError>;
      setError(
        axiosErr.response?.data?.detail ??
          'Ein Fehler ist aufgetreten. Bitte erneut versuchen.',
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-base px-4 py-12">
      <div className="w-full max-w-md animate-fade-in">
        {/* Card */}
        <div className="card p-10">

          {/* Pill */}
          <div className="mb-6">
            <span className="pill bg-brand/10 border border-brand/30 text-brand">
              ◈ Deal Catcher · M&amp;A Intelligence
            </span>
          </div>

          {/* Heading */}
          <h1 className="mb-1 text-2xl font-extrabold gradient-text">
            {mode === 'signin' ? 'Willkommen zurück' : 'Zugang anfordern'}
          </h1>
          <p className="mb-8 text-sm text-muted">
            {mode === 'signin'
              ? 'Melden Sie sich bei Ihrem privaten Agenten an.'
              : 'Erstellen Sie Ihr Konto für den Zugang zur Plattform.'}
          </p>

          {/* Form */}
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            {/* Email */}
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

            {/* Password */}
            <div>
              <label className="mb-1.5 block text-xs font-semibold tracking-widest uppercase text-muted">
                Passwort
              </label>
              <input
                className="input"
                type="password"
                placeholder="••••••••"
                autoComplete={mode === 'signin' ? 'current-password' : 'new-password'}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>

            {/* Confirm password — sign-up only */}
            {mode === 'signup' && (
              <div className="animate-fade-in">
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
            )}

            {/* Error */}
            {error && (
              <p className="rounded-lg border border-crisis-acute/30 bg-crisis-acute/10 px-4 py-3 text-sm text-crisis-acute animate-fade-in">
                {error}
              </p>
            )}

            {/* Submit */}
            <button type="submit" className="btn-primary px-6 py-2 mt-2" disabled={loading}>
              {loading ? (
                <span className="flex items-center justify-center gap-2">
                  <span className="h-4 w-4 animate-spin rounded-full border-2 border-base/40 border-t-base" />
                  {mode === 'signin' ? 'Anmeldung läuft…' : 'Konto wird erstellt…'}
                </span>
              ) : mode === 'signin' ? (
                'Anmelden'
              ) : (
                'Konto erstellen'
              )}
            </button>
          </form>

          {/* Forgot password link */}
          {mode === 'signin' && (
            <p className="mt-4 text-center text-xs text-footer">
              Passwort vergessen?{' '}
              <button
                type="button"
                className="text-brand hover:text-brand-dark underline-offset-2 hover:underline"
                onClick={() => navigate('/reset-password')}
              >
                Zurücksetzen
              </button>
            </p>
          )}

          {/* Mode toggle */}
          <div className="mt-8 border-t border-brand/10 pt-6 text-center text-sm text-muted">
            {mode === 'signin' ? 'Noch kein Konto?' : 'Bereits ein Konto vorhanden?'}{' '}
            <button
              type="button"
              className="font-semibold text-brand hover:text-brand-dark"
              onClick={toggleMode}
            >
              {mode === 'signin' ? 'Registrieren' : 'Anmelden'}
            </button>
          </div>
        </div>

        {/* Footer */}
        <p className="mt-6 text-center text-xs text-footer">
          Deal Catcher AI Agent · M&amp;A-Krisenradar
        </p>
      </div>
    </div>
  );
}
