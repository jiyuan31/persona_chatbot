"use client";

import { toggleChoice, visibleProfileFields } from "@/lib/profile";
import type { ProfileField, ProfileFieldValue } from "@/lib/types";
import { LabelText } from "./LabelText";

type Props = {
  fields: ProfileField[];
  values: Record<string, ProfileFieldValue>;
  errors: Record<string, string>;
  onChange: (key: string, value: ProfileFieldValue) => void;
};

/** The "about you" questions from /user-profile/schema (setup and settings). */
export function ProfileFields({ fields, values, errors, onChange }: Props) {
  return (
    <>
      {visibleProfileFields(fields, values).map((f) => {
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
            <div key={f.key} className="setup-step">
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
            <fieldset key={f.key} className="setup-step" aria-describedby={describedBy}>
              <legend className="question">{f.question}</legend>
              {hint}
              {f.maximum_selections != null && (
                <p className="hint">Choose up to {f.maximum_selections}.</p>
              )}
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
            <div key={f.key} className="setup-step">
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
          <fieldset key={f.key} className="setup-step" aria-describedby={describedBy}>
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
                </label>
              ))}
            </div>
            {error}
          </fieldset>
        );
      })}
    </>
  );
}
