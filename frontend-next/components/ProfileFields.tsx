"use client";

import { toggleChoice, visibleProfileFields } from "@/lib/profile";
import type { ProfileField, ProfileFieldValue } from "@/lib/types";
import { LabelText } from "./LabelText";

type Props = {
  fields: ProfileField[];
  values: Record<string, ProfileFieldValue>;
  errors: Record<string, string>;
  onChange: (key: string, value: ProfileFieldValue) => void;
  /**
   * A question a link pointed at, lightly marked with the follow-up questions
   * its answer reveals (About you, from "Turn on caregiver support").
   */
  markedKey?: string;
};

/** Over the follow-up questions an answer reveals, when none of them is required. */
export const FOLLOW_UP_NOTE = "These are optional. Answer only what you are comfortable sharing.";

/** Each question's box; ``question-<key>`` lets a page bring one into view. */
const stepProps = (key: string) => ({ id: `question-${key}`, className: "setup-step" });

/**
 * The visible questions in order, each with the follow-ups it reveals
 * (fields whose ``show_if`` names it, e.g. the three about the person cared
 * for under "Who are you looking for support for?").
 */
export function groupFollowUps(fields: ProfileField[]): { field: ProfileField; followUps: ProfileField[] }[] {
  const groups: { field: ProfileField; followUps: ProfileField[] }[] = [];
  for (const f of fields) {
    const owner = f.show_if && groups.find((g) => g.field.key === f.show_if?.field);
    if (owner) owner.followUps.push(f);
    else groups.push({ field: f, followUps: [] });
  }
  return groups;
}

/** The "about you" questions from /user-profile/schema (setup and settings). */
export function ProfileFields({ fields, values, errors, onChange, markedKey }: Props) {
  const question = (f: ProfileField) => {
    const errorId = `profile-${f.key}-error`;
    const hintId = `profile-${f.key}-hint`;
    const describedBy = [f.instruction ? hintId : null, errors[f.key] ? errorId : null].filter(Boolean).join(" ") || undefined;
    const hint = f.instruction && (
      <p id={hintId} className="hint">
        {f.instruction}
      </p>
    );
    const error = errors[f.key] && (
      <p id={errorId} className="field-error">
        {errors[f.key]}
      </p>
    );

    if (f.field_type === "text") {
      return (
        <div key={f.key} {...stepProps(f.key)}>
          <label htmlFor={`profile-${f.key}`} className="question">
            {f.question}
          </label>
          {hint}
          <input
            id={`profile-${f.key}`}
            className="text-input"
            value={String(values[f.key] ?? "")}
            maxLength={f.max_length ?? undefined}
            required={f.required}
            aria-invalid={Boolean(errors[f.key])}
            aria-describedby={describedBy}
            onChange={(e) => onChange(f.key, e.target.value)}
          />
          {error}
        </div>
      );
    }

    if (f.field_type === "multiple_choice") {
      const chosen = Array.isArray(values[f.key]) ? (values[f.key] as string[]) : [];
      const full = f.maximum_selections != null && chosen.length >= f.maximum_selections;
      return (
        <fieldset key={f.key} {...stepProps(f.key)} aria-describedby={describedBy}>
          <legend className="question">{f.question}</legend>
          {hint}
          {f.maximum_selections != null && <p className="hint">Choose up to {f.maximum_selections}.</p>}
          <div className="choice-list">
            {f.options.map((o) => (
              <label key={o.value} className="choice">
                <input
                  type="checkbox"
                  name={f.key}
                  value={o.value}
                  checked={chosen.includes(o.value)}
                  disabled={full && !chosen.includes(o.value)}
                  onChange={() => onChange(f.key, toggleChoice(f, chosen, o.value))}
                />
                <span className="choice-label">
                  <LabelText text={o.label} />
                </span>
                {o.description && <span className="choice-description">{o.description}</span>}
              </label>
            ))}
          </div>
          {error}
        </fieldset>
      );
    }

    if (f.long_list) {
      // Too many options for radio buttons; a native select lets the user
      // type the first letters to jump, with keyboard and screen readers.
      return (
        <div key={f.key} {...stepProps(f.key)}>
          <label htmlFor={`profile-${f.key}`} className="question">
            {f.question}
          </label>
          {hint}
          <select
            id={`profile-${f.key}`}
            className="text-input"
            value={String(values[f.key] ?? "")}
            required={f.required}
            aria-invalid={Boolean(errors[f.key])}
            aria-describedby={describedBy}
            onChange={(e) => onChange(f.key, e.target.value)}
          >
            <option value="">Choose…</option>
            {f.options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          {error}
        </div>
      );
    }

    return (
      <fieldset key={f.key} {...stepProps(f.key)} aria-describedby={describedBy}>
        <legend className="question">{f.question}</legend>
        {hint}
        <div className="choice-list">
          {f.options.map((o) => (
            <label key={o.value} className="choice">
              <input
                type="radio"
                name={f.key}
                value={o.value}
                checked={values[f.key] === o.value}
                onChange={() => onChange(f.key, o.value)}
              />
              <span className="choice-label">
                <LabelText text={o.label} />
              </span>
              {o.description && <span className="choice-description">{o.description}</span>}
            </label>
          ))}
        </div>
        {error}
      </fieldset>
    );
  };

  // Questions that can reveal others always have their box, even while
  // nothing is revealed: added only then, it rebuilt the question just
  // answered, and the keyboard focus on that answer was lost.
  const revealing = new Set(fields.flatMap((f) => (f.show_if ? [f.show_if.field] : [])));

  return (
    <>
      {groupFollowUps(visibleProfileFields(fields, values)).map(({ field, followUps }) => {
        if (!revealing.has(field.key) && field.key !== markedKey) return question(field);
        // A question with the follow-ups its answer revealed: one box, so they
        // read as one topic, highlighted as a whole when a link pointed here.
        // Unmarked, the box adds nothing to the layout (layout.css).
        return (
          <div key={field.key} className={field.key === markedKey ? "setup-step-group is-target" : "setup-step-group"}>
            {question(field)}
            {followUps.length > 0 && followUps.every((f) => !f.required) && (
              <p className="hint follow-up-note">{FOLLOW_UP_NOTE}</p>
            )}
            {followUps.map(question)}
          </div>
        );
      })}
    </>
  );
}
