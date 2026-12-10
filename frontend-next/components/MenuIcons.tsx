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
  | "signout"
  | "switch"
  | "back"
  | "forward"
  | "care"
  | "chart"
  | "calendar"
  | "device"
  | "sent"
  | "voice"
  | "help"
  | "gear"
  | "assistant"
  | "alert"
  | "flag"
  | "speaker"
  | "stop"
  | "pencil"
  | "thumbUp"
  | "thumbDown"
  | "close"
  | "check"
  | "info"
  | "chevron"
  | "plus"
  | "more"
  | "history"
  | "private"
  | "badge"
  | "star"
  | "leaf"
  | "food"
  | "globe"
  | "flask"
  | "wellbeing"
  | "photo";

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
  // A name badge: a card with a portrait and two lines. Someone's details
  // (name, picture, language), on setup's "Who they are" and "Your details"
  // cards, apart from the step headings' own icons.
  badge: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2" {...STROKE} />
      <circle cx="8.5" cy="10.5" r="2" {...STROKE} />
      <path d="M5.5 16c.4-1.5 1.6-2.4 3-2.4s2.6.9 3 2.4" {...STROKE} />
      <path d="M14 10.5h4M14 14.5h3" {...STROKE} />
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
  // A clock with an arrow turning back: kept in your history (Saved conversation).
  history: (
    <>
      <path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3" {...STROKE} />
      <path d="M4 4.5v3.5h3.5" {...STROKE} />
      <path d="M12 8v4.5l3 2" {...STROKE} />
    </>
  ),
  // An eye struck through: not kept (Private session). Not the padlock, which is Account.
  private: (
    <>
      <path d="M3 12s3.3-6 9-6 9 6 9 6-3.3 6-9 6-9-6-9-6Z" {...STROKE} />
      <circle cx="12" cy="12" r="2.6" {...STROKE} />
      <path d="M4.5 4.5l15 15" {...STROKE} />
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
  // Two arrows going opposite ways: swap one for the other (Switch account).
  switch: (
    <>
      <path d="M4 8h15M15 4l4 4-4 4" {...STROKE} />
      <path d="M20 16H5M9 12l-4 4 4 4" {...STROKE} />
    </>
  ),
  // Back: a wide head on a short line, bolder than the others, like the
  // scroll buttons' arrows (the font's ← was mostly line, its head small).
  back: <path d="M18 12H6M12 5l-7 7 7 7" {...STROKE} strokeWidth={2.5} />,
  // Forward: the same arrow pointing on (the Welcome screen's choices).
  forward: <path d="M6 12h12M12 5l7 7-7 7" {...STROKE} strokeWidth={2.5} />,
  // A gear: "Your settings" on the Settings page (its "Your assistant" row
  // keeps the sliders, so the two differ). A ring, eight square teeth, a hole.
  gear: (
    <>
      <circle cx="12" cy="12" r="7.2" {...STROKE} />
      <circle cx="12" cy="12" r="2.8" {...STROKE} />
      <path d="M19.20 12.00L21.60 12.00M17.09 17.09L18.79 18.79M12.00 19.20L12.00 21.60M6.91 17.09L5.21 18.79M4.80 12.00L2.40 12.00M6.91 6.91L5.21 5.21M12.00 4.80L12.00 2.40M17.09 6.91L18.79 5.21" {...STROKE} strokeWidth={3.2} strokeLinecap="butt" />
    </>
  ),
  // A rounded speech bubble with eyes and a smile: your assistant, the one
  // who talks with you (the plain bubble with lines is a message you write).
  assistant: (
    <>
      <path d="M6 4h12a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3h-6l-4.5 3.5V17H6a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3Z" {...STROKE} />
      <path d="M9 8.8v.4M15 8.8v.4" {...STROKE} strokeWidth={2.6} />
      <path d="M8.8 12a4 4 0 0 0 6.4 0" {...STROKE} />
    </>
  ),
  // Chat buttons, drawn like the rest instead of emoji (which every device
  // draws its own way, in its own colours).
  // A speaker with sound waves: Listen (read a reply aloud).
  speaker: (
    <>
      <path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4Z" {...STROKE} />
      <path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11" {...STROKE} />
    </>
  ),
  // A filled square: Stop (reading aloud, or recording).
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor" stroke="none" />,
  // A pencil: Edit your last message.
  pencil: (
    <>
      <path d="M4 20l1-4.5L15.5 5a2.1 2.1 0 0 1 3 3L8 18.5Z" {...STROKE} />
      <path d="M13.5 7l3 3" {...STROKE} />
    </>
  ),
  // A check mark: something was done (the saved-summary note).
  check: <path d="M5 12.5l4.5 4.5L19 7.5" {...STROKE} strokeWidth={2.5} />,
  // A five-pointed star: a personal best.
  star: <path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9Z" {...STROKE} />,
  // Quiz topics (Friendly Quiz). A leaf: nature and animals.
  leaf: (
    <>
      <path d="M5 19C5 10 10 5 19.5 4.5 19.5 14 15 19 5 19Z" {...STROKE} />
      <path d="M5 19 13 11" {...STROKE} />
    </>
  ),
  // A cup with steam: food and drink.
  food: (
    <>
      <path d="M4.5 10.5h12v4a5 5 0 0 1-5 5h-2a5 5 0 0 1-5-5Z" {...STROKE} />
      <path d="M16.5 12h1.5a2.2 2.2 0 0 1 0 4.4h-1.8" {...STROKE} />
      <path d="M8.5 3.5c-1 1 1 2 0 3M12.5 3.5c-1 1 1 2 0 3" {...STROKE} />
    </>
  ),
  // A globe: places.
  globe: (
    <>
      <circle cx="12" cy="12" r="8.5" {...STROKE} />
      <path d="M3.5 12h17M12 3.5c-3 3-3 14 0 17M12 3.5c3 3 3 14 0 17" {...STROKE} />
    </>
  ),
  // A flask: science and the home.
  flask: (
    <>
      <path d="M9.5 3.5h5M10.5 3.5v6L5 19a1.2 1.2 0 0 0 1 1.5h12a1.2 1.2 0 0 0 1-1.5l-5.5-9.5v-6" {...STROKE} />
      <path d="M7.5 15.5h9" {...STROKE} />
    </>
  ),
  // An arrow pointing down: a show/hide toggle (turned up while open, as the
  // Support sections' arrow; styles/layout.css .toggle-chevron).
  chevron: <path d="M6 9l6 6 6-6" {...STROKE} strokeWidth={2.5} />,
  // A plus: add something (a memory, a reminder, a picture).
  plus: <path d="M12 5.5v13M5.5 12h13" {...STROKE} strokeWidth={2.5} />,
  // Three dots: a conversation's options (Rename, Delete).
  more: (
    <>
      <circle cx="5.5" cy="12" r="1.9" fill="currentColor" />
      <circle cx="12" cy="12" r="1.9" fill="currentColor" />
      <circle cx="18.5" cy="12" r="1.9" fill="currentColor" />
    </>
  ),
  // An "i" in a circle: a note for information (a reply without checked sources).
  info: (
    <>
      <circle cx="12" cy="12" r="9" {...STROKE} />
      <path d="M12 11v5.5M12 7.8v.2" {...STROKE} strokeWidth={2.4} />
    </>
  ),
  // A cross: close a pop-up (the saved-summary one).
  close: <path d="M6.5 6.5l11 11M17.5 6.5l-11 11" {...STROKE} strokeWidth={2.5} />,
  // Thumbs up / down: rating a reply.
  thumbUp: (
    <>
      <path d="M7 10.5V20H4v-9.5Z" {...STROKE} />
      <path d="M7 10.5 11 3.5a2 2 0 0 1 2.6 2.4L12.8 9.5h5.5a2 2 0 0 1 2 2.4l-1.4 6.5a2 2 0 0 1-2 1.6H7" {...STROKE} />
    </>
  ),
  thumbDown: (
    <g transform="rotate(180 12 12)">
      <path d="M7 10.5V20H4v-9.5Z" {...STROKE} />
      <path d="M7 10.5 11 3.5a2 2 0 0 1 2.6 2.4L12.8 9.5h5.5a2 2 0 0 1 2 2.4l-1.4 6.5a2 2 0 0 1-2 1.6H7" {...STROKE} />
    </g>
  ),
  // A small flag on a pole: a step to aim for (Plan a small next step).
  flag: (
    <>
      <path d="M6 21V4" {...STROKE} />
      <path d="M6 4.5h11l-2.5 4 2.5 4H6" {...STROKE} />
    </>
  ),
  // A warning triangle: help in an emergency (Send feedback's note).
  alert: (
    <>
      <path d="M12 3.5 2.5 20h19Z" {...STROKE} />
      <path d="M12 10v4.5M12 17.2v.3" {...STROKE} />
    </>
  ),
  // A question mark in a circle: Help (Settings).
  help: (
    <>
      <circle cx="12" cy="12" r="9" {...STROKE} />
      <path d="M9.6 9.3a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.1-2.4 3.6M12 16.8v.2" {...STROKE} />
    </>
  ),
  // A microphone: voice messages and replies read aloud (Text and voice).
  voice: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" {...STROKE} />
      <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" {...STROKE} />
    </>
  ),
  // A paper plane: messages you've sent (Send feedback).
  sent: (
    <>
      <path d="M21 3 3 10.5l7 3 3 7.5Z" {...STROKE} />
      <path d="M10 13.5 21 3" {...STROKE} />
    </>
  ),
  // A phone: notifications on this device (Reminders).
  device: (
    <>
      <rect x="7" y="3" width="10" height="18" rx="2" {...STROKE} />
      <path d="M11 17.5h2" {...STROKE} />
    </>
  ),
  // A calendar page: the last two weeks (Your mood).
  calendar: (
    <>
      <rect x="4" y="5.5" width="16" height="14.5" rx="2" {...STROKE} />
      <path d="M4 10h16M8.5 3.5v4M15.5 3.5v4" {...STROKE} />
    </>
  ),
  // A line chart: your mood over time (Memories).
  chart: (
    <>
      <path d="M4 4v16h16" {...STROKE} />
      <path d="M7.5 15l4-4.5 3 3 5-6" {...STROKE} />
    </>
  ),
  // A heart: the person you care for (Memories).
  care: <path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.8C19.5 15.4 12 20 12 20Z" {...STROKE} />,
  // A heart with a pulse through it: how the user themself is doing (Wellbeing),
  // apart from the plain heart, which is the person they care for.
  wellbeing: (
    <>
      <path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.8C19.5 15.4 12 20 12 20Z" {...STROKE} />
      <path d="M6 12.5h3l1.5-2.5 2 4 1.5-2h4" {...STROKE} />
    </>
  ),
  // A framed picture: hills and the sun (Photo album).
  photo: (
    <>
      <rect x="3.5" y="5" width="17" height="14" rx="2" {...STROKE} />
      <path d="M3.5 16.5l5-5 4 4 2.5-2.5 5.5 5" {...STROKE} />
      <circle cx="15.5" cy="9.5" r="1.6" {...STROKE} />
    </>
  ),
};

/** Decorative: the link's text names the page. */
/** Whether a name from the server (a game level's icon) is one of these icons. */
export function isMenuIconName(name: string | null | undefined): name is MenuIconName {
  return !!name && (name === "games" || Object.prototype.hasOwnProperty.call(PATHS, name));
}

export function MenuIcon({ name, className }: { name: MenuIconName; className?: string }) {
  if (name === "games") return <GameControllerIcon />;
  return (
    <svg className={className ? `btn-icon ${className}` : "btn-icon"} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {PATHS[name]}
    </svg>
  );
}
