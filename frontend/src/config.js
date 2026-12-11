// Where the site and the API live. Never hard-code "/" or a domain anywhere else.
//
// In production the backend serves index.html and adds
//   window.__HUSKYPOLL__ = { basePath: "/cse1010", apiBase: "/cse1010/api" }
// so one build works under any path prefix. apiBase may be a path or a full URL;
// it is turned into a full URL here.
// In development VITE_API_BASE (compose.yml) or the Vite proxy for /api is used.

const injected = typeof window !== 'undefined' ? window.__HUSKYPOLL__ : undefined

function trimSlash(s) {
  return s.replace(/\/+$/, '')
}

/** The router's basename, e.g. "" or "/cse1010". */
export const BASE_PATH = trimSlash(injected?.basePath || '')

/** Full address of the API without a trailing slash, always absolute (http://host/...). */
export const API_BASE = trimSlash(
  new URL(injected?.apiBase || import.meta.env.VITE_API_BASE || `${BASE_PATH}/api`, window.location.href).href,
)

/** A page path relative to the site: pagePath('/courses/3') -> '/cse1010/courses/3'. */
export function pagePath(path) {
  return `${BASE_PATH}/${path.replace(/^\/+/, '')}`
}

/** The WebSocket version of API_BASE (ws://host/... or wss://host/...).
 *  Must be absolute: Safari before 17 (iOS 16 and older) throws on a relative WebSocket URL. */
export const WS_BASE = API_BASE.replace(/^http/, 'ws')

/** Whether the developer login is on. The backend says so when it serves the pages; Disabled in production */
export const DEV_LOGIN = injected ? Boolean(injected.devLogin) : !import.meta.env.PROD
