const API_BASE_URL = (import.meta.env?.VITE_API_BASE_URL || '').replace(/\/$/, '');

const STATE_CHANGING_METHODS = new Set(['POST', 'PATCH', 'PUT', 'DELETE']);

// In-memory CSRF token only — never persisted to localStorage or sessionStorage.
let inMemoryCsrfToken = null;
let onUnauthorizedHandler = null;

export class ApiError extends Error {
  constructor(message, status, detail = null, isTimeout = false) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.isTimeout = isTimeout;
  }
}

export function setCsrfToken(token) {
  inMemoryCsrfToken = token || null;
}

export function getCsrfToken() {
  return inMemoryCsrfToken;
}

export function setUnauthorizedHandler(handler) {
  onUnauthorizedHandler = handler;
}

function getDefaultTimeoutMs(path, method) {
  if (path.startsWith('/api/auth/')) return 10000;
  if (
    method === 'POST' &&
    (path.includes('/approve') || path.includes('/sync') || path.includes('/retry'))
  ) {
    return 45000;
  }
  // Support actions (26 SQL queries incl. N+1 Student lookups) and dashboard (6 queries)
  // measured ~7.6s–8.0s sequentially against remote PostgreSQL and can exceed 15s concurrently.
  if (path.startsWith('/api/support-actions') || path.startsWith('/api/dashboard')) {
    return 30000;
  }
  return 15000;
}

export async function apiRequest(
  path,
  {
    method = 'GET',
    body = undefined,
    headers = {},
    timeoutMs = undefined,
    skipCsrf = false,
    suppressUnauthorizedCallback = false,
    signal = undefined,
  } = {},
) {
  const upperMethod = method.toUpperCase();
  const effectiveTimeout = timeoutMs ?? getDefaultTimeoutMs(path, upperMethod);
  const controller = new AbortController();
  const timerId = window.setTimeout(() => controller.abort(new DOMException('Timeout', 'TimeoutError')), effectiveTimeout);

  const onExternalAbort = () => controller.abort(signal.reason);
  if (signal) {
    if (signal.aborted) {
      window.clearTimeout(timerId);
      throw new DOMException('Aborted', 'AbortError');
    }
    signal.addEventListener('abort', onExternalAbort, { once: true });
  }

  const requestHeaders = {
    Accept: 'application/json',
    ...headers,
  };

  if (body !== undefined) {
    requestHeaders['Content-Type'] = 'application/json';
  }

  if (STATE_CHANGING_METHODS.has(upperMethod) && !skipCsrf && inMemoryCsrfToken) {
    requestHeaders['X-CSRF-Token'] = inMemoryCsrfToken;
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: upperMethod,
      credentials: 'include',
      headers: requestHeaders,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch (err) {
    window.clearTimeout(timerId);
    if (signal) signal.removeEventListener('abort', onExternalAbort);
    if (signal?.aborted) {
      throw err;
    }
    if (err?.name === 'AbortError' || err?.name === 'TimeoutError') {
      throw new ApiError('Request timed out. Please try again.', 0, null, true);
    }
    throw new ApiError(
      'Unable to reach the Sentio service. Check your connection and try again.',
      0,
      null,
      false,
    );
  }
  window.clearTimeout(timerId);
  if (signal) signal.removeEventListener('abort', onExternalAbort);

  let payload = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const detail =
      typeof payload?.detail === 'string'
        ? payload.detail
        : Array.isArray(payload?.detail)
          ? payload.detail.map((item) => item?.msg).filter(Boolean).join('; ')
          : null;

    if (response.status === 401 && !suppressUnauthorizedCallback && onUnauthorizedHandler) {
      inMemoryCsrfToken = null;
      onUnauthorizedHandler();
    }

    throw new ApiError(
      detail || `Request failed with status ${response.status}.`,
      response.status,
      detail,
      false,
    );
  }

  return payload;
}
