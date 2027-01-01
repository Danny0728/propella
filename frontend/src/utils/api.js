import axios from 'axios';

const API_BASE = process.env.REACT_APP_BACKEND_URL || '';

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' }
});

// Add auth token to requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Handle 401 responses
api.interceptors.response.use(
  (response) => response,
  (error) => {
    // A 401 from the login form is a wrong password, not an expired session
    const isLogin = error.config?.url === '/api/auth/login';
    if (error.response?.status === 401 && !isLogin) {
      localStorage.removeItem('token');
      localStorage.removeItem('user');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

// Readable message from a failed request. Validation errors arrive as a list, not a string.
export function errorMessage(err, fallback = 'Something went wrong') {
  const detail = err.response?.data?.detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => `${d.loc?.[d.loc.length - 1]}: ${d.msg}`).join(', ') || fallback;
  }
  return typeof detail === 'string' ? detail : fallback;
}

export default api;
