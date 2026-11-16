import { LoadingLine } from "./LoadingLine";
import { BackLink } from "./BackLink";

/**
 * Shown by a route's loading.tsx while Next.js fetches the page, so a click
 * changes the screen at once instead of leaving the old page up. It matches
 * the page's own header, so nothing jumps when the page arrives.
 */
export function PageLoading({
  title,
  message = "Loading…",
  toSettings = false,
}: {
  title: string;
  message?: string;
  /** A page opened from Settings: its Back goes there (BackLink). */
  toSettings?: boolean;
}) {
  return (
    <>
      <header className="panel-header">
        <BackLink toSettings={toSettings} />
        <h2>{title}</h2>
      </header>
      <div className="messages" aria-busy="true">
        <LoadingLine className="empty">{message}</LoadingLine>
      </div>
    </>
  );
}
