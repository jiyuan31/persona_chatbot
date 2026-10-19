/**
 * Avatar `portrait_url` is absolute (http://localhost:8000/media/...) while
 * activity `media_url` is relative (/media/...). Both are served through the
 * Next.js `/media/*` rewrite, so reduce either to a same-origin path.
 */
export function mediaUrl(url?: string | null): string | null {
  if (!url) return null;
  if (url.startsWith("/media/")) return url;
  try {
    const u = new URL(url);
    return u.pathname.startsWith("/media/") ? u.pathname : url;
  } catch {
    return null;
  }
}
