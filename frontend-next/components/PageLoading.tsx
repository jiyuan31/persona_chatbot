import Link from "next/link";

/**
 * Shown by a route's loading.tsx while Next.js fetches the page, so a click
 * changes the screen at once instead of leaving the old page up. It matches
 * the page's own header, so nothing jumps when the page arrives.
 */
export function PageLoading({ title, message = "Loading…" }: { title: string; message?: string }) {
  return (
    <>
      <header className="panel-header">
        <Link className="btn back-link" href="/chat">
          ← Conversations
        </Link>
        <h2>{title}</h2>
      </header>
      <div className="messages" aria-busy="true">
        <p className="empty" role="status">
          {message}
        </p>
      </div>
    </>
  );
}
