/** Decorative: the button's text names the action. Uses currentColor so it follows contrast settings. */
export function GameControllerIcon() {
  return (
    <svg className="btn-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path
        d="M7 6h10a5 5 0 0 1 4.9 4l1 5.2a2.6 2.6 0 0 1-4.5 2.2L16 15.5H8l-2.4 1.9a2.6 2.6 0 0 1-4.5-2.2l1-5.2A5 5 0 0 1 7 6Z"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <path d="M8 9v4M6 11h4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
      <circle cx="15.5" cy="10" r="1.3" fill="currentColor" />
      <circle cx="17.8" cy="12.6" r="1.3" fill="currentColor" />
    </svg>
  );
}
