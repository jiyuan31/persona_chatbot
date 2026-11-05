import { GameControllerIcon } from "./GameControllerIcon";

export type MenuIconName =
  | "memories"
  | "reminders"
  | "games"
  | "groups"
  | "summaries"
  | "profile"
  | "settings"
  | "text"
  | "feedback"
  | "account"
  | "signout";

const STROKE = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

/** Line drawings for the sidebar menu (24×24, drawn in the text colour). */
const PATHS: Record<Exclude<MenuIconName, "games">, React.ReactNode> = {
  // A bookmark: something kept.
  memories: <path d="M7 3h10a1 1 0 0 1 1 1v17l-6-4-6 4V4a1 1 0 0 1 1-1Z" {...STROKE} />,
  // A bell.
  reminders: (
    <>
      <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15Z" {...STROKE} />
      <path d="M10 20.5a2 2 0 0 0 4 0" {...STROKE} />
    </>
  ),
  // Two people.
  groups: (
    <>
      <circle cx="9" cy="8" r="3.2" {...STROKE} />
      <path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" {...STROKE} />
      <circle cx="17" cy="9" r="2.6" {...STROKE} />
      <path d="M16.5 14.1c2.6.2 4.5 2.6 4.5 5.4" {...STROKE} />
    </>
  ),
  // A page with lines of text.
  summaries: (
    <>
      <path d="M6 3h8l4 4v14H6Z" {...STROKE} />
      <path d="M9 11h6M9 15h6M9 19h4" {...STROKE} />
    </>
  ),
  // One person.
  profile: (
    <>
      <circle cx="12" cy="8" r="3.6" {...STROKE} />
      <path d="M5 21c0-3.9 3.1-7 7-7s7 3.1 7 7" {...STROKE} />
    </>
  ),
  // Sliders.
  settings: (
    <>
      <path d="M4 7h16M4 17h16" {...STROKE} />
      <circle cx="9" cy="7" r="2.4" fill="var(--surface-alt)" stroke="currentColor" strokeWidth={2} />
      <circle cx="15" cy="17" r="2.4" fill="var(--surface-alt)" stroke="currentColor" strokeWidth={2} />
    </>
  ),
  // A large and a small letter A: text size (and voice) settings.
  text: (
    <>
      <path d="M3 20 8.5 5 14 20M5.2 14.5h6.6" {...STROKE} />
      <path d="M14.5 20l3.25-8 3.25 8M15.7 17h4.1" {...STROKE} />
    </>
  ),
  // A speech bubble with lines of text: a message to the team.
  feedback: (
    <>
      <path d="M4 5h16v11H10l-4 4v-4H4Z" {...STROKE} />
      <path d="M8 9h8M8 12.5h5" {...STROKE} />
    </>
  ),
  // A padlock.
  account: (
    <>
      <rect x="5" y="10.5" width="14" height="10" rx="2" {...STROKE} />
      <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" {...STROKE} />
    </>
  ),
  // An arrow leaving a door frame.
  signout: (
    <>
      <path d="M10 4H6a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h4" {...STROKE} />
      <path d="M14 8l4 4-4 4M18 12H9" {...STROKE} />
    </>
  ),
};

/** Decorative: the link's text names the page. */
export function MenuIcon({ name }: { name: MenuIconName }) {
  if (name === "games") return <GameControllerIcon />;
  return (
    <svg className="btn-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {PATHS[name]}
    </svg>
  );
}
