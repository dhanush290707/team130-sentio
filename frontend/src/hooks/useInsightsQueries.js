import { useQuery } from '@tanstack/react-query';
import { fetchImpact } from '../api/insights.js';
import { queryKeys } from '../api/queryClient.js';

export function useImpactQuery() {
  return useQuery({
    queryKey: queryKeys.impact(),
    queryFn: ({ signal }) => fetchImpact({ signal }),
  });
}
