import axios from 'axios';

// Axios instance with a configurable base URL (set VITE_API_BASE_URL in .env)
const axiosClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000',
});

// Attach the JWT token (saved after login) to every request
axiosClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Removes the saved login (token + email). Used by Logout and when the token stops working.
export function clearSession() {
  localStorage.removeItem('token');
  localStorage.removeItem('userEmail');
}

// True if there is a saved token and it has not expired yet.
// The JWT payload is readable without the secret; the server still checks the signature.
export function hasValidToken() {
  const token = localStorage.getItem('token');
  if (!token) return false;
  try {
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return !payload.exp || payload.exp * 1000 > Date.now();
  } catch {
    return false;
  }
}

// If the token is missing, invalid or expired, clear it and go back to login
axiosClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const isAuthCall = error.config?.url?.startsWith('/auth/');
    if (error.response?.status === 401 && !isAuthCall) {
      clearSession();
      window.location.assign('/login');
    }
    return Promise.reject(error);
  },
);

// FastAPI returns errors as { detail: "..." }, or { detail: [...] } for validation errors (422)
export function getErrorMessage(err, fallback) {
  // No response at all: the backend is not running, or crashed before answering (e.g. database down)
  if (err.request && !err.response) {
    return `Cannot reach the server at ${axiosClient.defaults.baseURL}. Check that the backend and the database are running.`;
  }
  // The backend's own message comes first (e.g. "GEMINI_API_KEY is not configured on the server.")
  const detail = err.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
  // Unexpected crash with no message: the answer is in the backend terminal
  if (err.response?.status >= 500) {
    return 'Server error. Check the backend terminal: the database may be stopped or need `alembic upgrade head`.';
  }
  return fallback;
}

export default axiosClient;
