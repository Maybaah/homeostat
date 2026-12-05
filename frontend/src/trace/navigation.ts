import { useCallback } from "react";
import { useNavigate } from "react-router";

export function traceHref(traceId: string): string {
  return `/processes?trace=${encodeURIComponent(traceId)}`;
}

export function moduleHref(moduleId: string): string {
  return `/processes?module=${encodeURIComponent(moduleId)}`;
}

export function openTrace(traceId: string): void {
  void import("@/app/router").then(({ router }) => router.navigate(traceHref(traceId)));
}

export function useOpenTrace(): (traceId: string) => void {
  const navigate = useNavigate();
  return useCallback((traceId: string) => void navigate(traceHref(traceId)), [navigate]);
}
