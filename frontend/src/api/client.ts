/**
 * Axios client — single instance used by all API calls.
 *
 * Key behaviours:
 * - withCredentials: true  → sends the httpOnly dc_api_token cookie on every request
 * - 401 interceptor        → attempts one silent token refresh before propagating the error
 * - Refresh queuing        → concurrent 401s share a single refresh, then all retry
 *
 * Base URL is intentionally empty so that requests use relative paths (e.g. /api/auth/signin).
 * In dev, Vite's proxy forwards /api → http://localhost:8000.
 * In production, Nginx applies the same rule.
 */
import axios, { type AxiosRequestConfig } from 'axios';

const client = axios.create({
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
});

// ── 401 interceptor with refresh + queue ─────────────────────────────────────

let isRefreshing = false;
type Resolver = () => void;
type Rejector  = (err: unknown) => void;
let waitQueue: Array<[Resolver, Rejector]> = [];

function drainQueue(error: unknown) {
  waitQueue.forEach(([resolve, reject]) => (error ? reject(error) : resolve()));
  waitQueue = [];
}

client.interceptors.response.use(
  (res) => res,
  async (error) => {
    const original = error.config as AxiosRequestConfig & { _retry?: boolean };

    // Only intercept 401s that haven't already retried.
    // Never intercept the refresh call itself — if it 401s the session is gone;
    // propagate the error so AuthContext's .catch() can set user=null and
    // call setLoading(false). Without this guard the interceptor deadlocks.
    const url = original.url ?? '';
    if (
      error.response?.status !== 401 ||
      original._retry ||
      url.includes('/api/auth/refresh')
    ) {
      return Promise.reject(error);
    }

    // If a refresh is already in-flight, queue this request.
    if (isRefreshing) {
      return new Promise<void>((resolve, reject) => {
        waitQueue.push([resolve, reject]);
      }).then(() => client(original));
    }

    original._retry = true;
    isRefreshing = true;

    try {
      await client.post('/api/auth/refresh');
      drainQueue(null);
      return client(original);
    } catch (refreshError) {
      drainQueue(refreshError);
      // Refresh failed → session is dead, redirect to login.
      window.location.replace('/login');
      return Promise.reject(refreshError);
    } finally {
      isRefreshing = false;
    }
  },
);

export default client;
