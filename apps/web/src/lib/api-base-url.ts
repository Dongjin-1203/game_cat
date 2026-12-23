const DEFAULT_API_BASE_URL = "http://localhost:8000";

/** 브라우저가 호출할 백엔드 주소. 끝의 `/`는 뺀다. */
export function apiBaseUrl(value = process.env.NEXT_PUBLIC_API_BASE_URL): string {
  const url = value?.trim() || DEFAULT_API_BASE_URL;
  return url.replace(/\/+$/, "");
}
