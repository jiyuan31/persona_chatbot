// Only these backend paths are reachable from the browser.
export const ALLOWED = [
  /^conversations(\/.*)?$/,
  /^chat(\/stream)?$/,
  /^users\/me(\/.*)?$/,
  /^(persona|user-profile|accessibility)\/schema$/,
  /^avatars\/catalog$/,
  /^games(\/.*)?$/,
  /^game-sessions\/.+$/,
  /^speech\/transcribe$/,
  /^community\/(groups|articles)$/,
  /^messages\/[0-9a-f-]{36}\/feedback$/,
  /^auth\/(me|config|logout|login\/start|welcome-event)$/,
];

/**
 * The backend path for the proxy's catch-all segments, or null when it must
 * not be forwarded: not on the allow-list, or written so that the request
 * would go somewhere else.
 *
 * Next.js decodes each segment, so `/api/games/..%2fhealth/database`
 * arrived as "games", "../health", "database". Joined, that matched
 * `^games(/.*)?$`, and fetch then resolved the ".." to /health/database,
 * outside the list. A segment that is "." or "..", or holds a slash, a
 * backslash or a "%" (still encoded after decoding: double encoding), is
 * refused, and the path fetch will request must be the one that was checked.
 */
export function backendPath(segments: string[], allowed: RegExp[] = ALLOWED): string | null {
  if (segments.some((segment) => segment === "" || segment === "." || segment === ".." || /[/\\%]/.test(segment))) {
    return null;
  }
  const path = segments.join("/");
  if (new URL(`/${path}`, "http://backend").pathname !== `/${path}`) return null;
  return allowed.some((rule) => rule.test(path)) ? path : null;
}
