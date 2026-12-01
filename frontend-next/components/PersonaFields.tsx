"use client";

import type { PersonaField, PersonaFieldValue } from "@/lib/types";
import { LabelText } from "./LabelText";

type Props = {
  fields: PersonaField[];
  values: Record<string, PersonaFieldValue>;
  errors: Record<string, string>;
  onChange: (key: string, value: PersonaFieldValue) => void;
};

/** The assistant-persona questions from /persona/schema (setup and settings). */
export function PersonaFields({ fields, values, errors, onChange }: Props) {
  return (
    <>
      {fields.map((f) => {
        const errorId = `${f.key}-error`;
        const hintId = `${f.key}-hint`;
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
              <label htmlFor={`field-${f.key}`} className="question">
                {f.question}
              </label>
              {hint}
              <input
                id={`field-${f.key}`}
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

        // Sample replies (the speaking style): each option answers the same message.
        const exampleMessage = f.example_message && f.options.some((o) => o.example) ? f.example_message : null;
        return (
          <fieldset key={f.key} className="setup-step" aria-describedby={describedBy}>
            <legend className="question">{f.question}</legend>
            {hint}
            {exampleMessage && <p className="hint">To compare, each one answers the same message: “{exampleMessage}”</p>}
            <div className="choice-list">
              {f.options.map((o) => (
                <label key={String(o.value)} className="choice">
                  <input
                    type="radio"
                    name={f.key}
                    value={String(o.value)}
                    checked={values[f.key] === o.value}
                    onChange={() => onChange(f.key, o.value)}
                  />
                  <span className="choice-label">
                    <LabelText text={o.label} />
                  </span>
                  {o.description && <span className="choice-description">{o.description}</span>}
                  {exampleMessage && o.example && <span className="choice-example">“{o.example}”</span>}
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

/** Missing required text answers, keyed by field. */
export function checkPersonaValues(fields: PersonaField[], values: Record<string, PersonaFieldValue>) {
  const found: Record<string, string> = {};
  for (const f of fields) {
    if (f.field_type === "text" && f.required && !String(values[f.key] ?? "").trim()) found[f.key] = "Please fill this in.";
  }
  return found;
}

/** The values to save: every schema field, text trimmed. */
export function personaValuesToSave(fields: PersonaField[], values: Record<string, PersonaFieldValue>) {
  return Object.fromEntries(
    fields.map((f) => {
      const v = values[f.key];
      return [f.key, typeof v === "string" ? v.trim() : v];
    }),
  );
}
