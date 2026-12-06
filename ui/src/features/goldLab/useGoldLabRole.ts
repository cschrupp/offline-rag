import { useQuery } from "@tanstack/react-query";
import { apiRequest } from "../../api/client";

export function useGoldLabRole(enabled = true) {
  return useQuery({
    queryKey: ["/v1/gold-lab/portable-assignments", "role"],
    queryFn: ({ signal }) => apiRequest<{ review_only: boolean }>("/v1/gold-lab/portable-assignments", { signal }),
    enabled,
    retry: false,
  });
}
