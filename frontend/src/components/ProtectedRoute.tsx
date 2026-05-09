import { Navigate, Outlet } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';

/**
 * Wraps any route that requires authentication.
 *
 * While the initial session check is in-flight, renders a full-screen
 * dark spinner so the user never sees a flash of the login page.
 * Once loading completes:
 *   - authenticated  → renders the nested <Outlet />
 *   - unauthenticated → redirects to /login (replacing history so back-button
 *                       doesn't loop through the guarded route)
 */
export function ProtectedRoute() {
  const { user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex h-full min-h-screen items-center justify-center bg-base">
        <span className="h-8 w-8 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
      </div>
    );
  }

  return user ? <Outlet /> : <Navigate to="/login" replace />;
}
