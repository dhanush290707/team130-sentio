import { useQuery } from '@tanstack/react-query';
import {
  DEFAULT_PENDING_ALERTS_PARAMS,
  DEFAULT_SUPPORT_ACTIONS_PARAMS,
  fetchAlerts,
  fetchDashboard,
  fetchSupportActions,
} from '../api/overview.js';
import { queryKeys } from '../api/queryClient.js';

export function useDashboardQuery() {
  return useQuery({
    queryKey: queryKeys.dashboard(),
    queryFn: ({ signal }) => fetchDashboard({ signal }),
  });
}

export function usePendingAlertsQuery(params = DEFAULT_PENDING_ALERTS_PARAMS) {
  return useQuery({
    queryKey: queryKeys.alertsList(params),
    queryFn: ({ signal }) => fetchAlerts(params, { signal }),
  });
}

export function useSupportActionsQuery(params = DEFAULT_SUPPORT_ACTIONS_PARAMS) {
  return useQuery({
    queryKey: queryKeys.supportActionsList(params),
    queryFn: ({ signal }) => fetchSupportActions(params, { signal }),
  });
}
