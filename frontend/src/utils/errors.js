import { ApiError } from '../api/client.js';

export function formatApiError(err, fallback = 'An unexpected error occurred.') {
  if (!(err instanceof ApiError)) {
    return err?.message || fallback;
  }
  if (err.isTimeout) {
    return 'The request timed out before the server responded. Please try again.';
  }
  switch (err.status) {
    case 401:
      return err.detail || 'Authentication required. Please sign in.';
    case 403:
      return err.detail || 'Action blocked by session security checks. Refresh the page and try again.';
    case 409:
      return err.detail || 'This record was already updated or conflicts with its current status.';
    case 429:
      return err.detail || 'Too many requests. Please wait briefly before trying again.';
    case 500:
    case 502:
    case 503:
      return 'The Sentio service encountered an error. Please try again in a moment.';
    default:
      return err.detail || err.message || fallback;
  }
}
