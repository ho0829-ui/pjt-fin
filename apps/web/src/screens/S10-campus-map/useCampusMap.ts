import { queryOptions, useQuery } from "@tanstack/react-query";

import { coreApi, request } from "@/lib/api";

export const campusMapQuery = queryOptions({
  queryKey: ["campus", "map"],
  queryFn: async () => {
    const body = await request(() => coreApi.GET("/api/v1/campus/map"));
    return body.data.buildings;
  },
  // 지도는 CDN 캐시 대상이고 거의 바뀌지 않는다 (04-api.md)
  staleTime: 5 * 60_000,
});

export function useCampusMap() {
  return useQuery(campusMapQuery);
}
