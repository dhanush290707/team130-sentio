import { apiRequest } from './client.js';

export function fetchImpact({ signal } = {}) {
  return apiRequest('/api/impact', { signal });
}
