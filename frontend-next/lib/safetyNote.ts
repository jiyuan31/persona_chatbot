/**
 * The standing note under the message box: the app is not clinical care,
 * and where to turn in an emergency (CareMirror, Shi et al. 2026, §4.2).
 * Kept short so it stays at two lines on a phone.
 *
 * The numbers follow the profile's country, as safety replies do
 * (backend/user_profile/country.py): only the United States has its own
 * option, so everyone else is pointed to local emergency services.
 */
/** One row of the "If you need help now" box on Find a group. */
export type UrgentLine = {
  situation: string;
  action: string;
  tel: string;
  detail?: string;
  /** Danger to life right now: its button is red, the others the usual blue. */
  emergency?: boolean;
};

/**
 * The "If you need help now" box at the top of Find a group, so emergency
 * contacts come before groups (CareMirror's resources page, Fig. 2d).
 * U.S. only, like the safety replies; everyone else gets no rows and the page
 * says to call local emergency services. Emergencies only: the Alzheimer's
 * Association 24/7 Helpline was here too, but it is support rather than an
 * emergency, took a third of the box, and is already the first card under
 * "People to talk with" (resources/groups/alzheimers-caregiver-support-groups-en-us.json).
 */
export function urgentHelp(country: unknown): UrgentLine[] {
  if (country !== "united_states") return [];
  return [
    {
      situation: "Someone is in danger or needs emergency medical help",
      action: "Call 911",
      tel: "tel:911",
      emergency: true,
    },
    {
      situation: "Thoughts of suicide, or a mental health crisis",
      action: "Call 988",
      tel: "tel:988",
      detail: "988 Suicide & Crisis Lifeline. You can also text 988.",
    },
  ];
}

export function chatSafetyNote(country: unknown): string {
  const base = "Not a substitute for professional care.";
  // Non-breaking spaces keep each number on the same line as its label.
  if (country === "united_states") return `${base} Emergency: 911 · Crisis line: 988`;
  return `${base} In an emergency, call local emergency services.`;
}

/**
 * The same note for a phone, one line at the usual text size: the full note
 * took three lines there, under a message box that never scrolls away, and
 * left the conversation under half the screen. The numbers stay in view.
 */
export function chatSafetyNoteShort(country: unknown): string {
  if (country === "united_states") return "Not professional care · 911 · Crisis line 988";
  return "Not professional care · Emergency: local services";
}
