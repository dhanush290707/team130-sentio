import { apiRequest, setCsrfToken } from './client.js';

export async function loginRequest({ username, password }) {
  const data = await apiRequest('/api/auth/login', {
    method: 'POST',
    body: { username, password },
    skipCsrf: true,
    suppressUnauthorizedCallback: true,
  });
  setCsrfToken(data?.user?.csrf_token ?? null);
  return data;
}

export async function getMeRequest() {
  const user = await apiRequest('/api/auth/me', {
    method: 'GET',
    suppressUnauthorizedCallback: true,
  });
  setCsrfToken(user?.csrf_token ?? null);
  return user;
}

export async function logoutRequest() {
  try {
    return await apiRequest('/api/auth/logout', {
      method: 'POST',
      suppressUnauthorizedCallback: true,
    });
  } finally {
    setCsrfToken(null);
  }
}
