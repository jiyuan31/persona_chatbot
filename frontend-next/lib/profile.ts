import type { ProfileField, ProfileFieldValue, ProfileSchema } from "./types";

type Values = Record<string, ProfileFieldValue>;

/** Whether a field applies, e.g. care-recipient questions only for caregivers (`show_if`). */
export function isProfileFieldShown(field: ProfileField, values: Values) {
  if (!field.show_if) return true;
  const current = values[field.show_if.field];
  return typeof current === "string" && field.show_if.values.includes(current);
}

/** The fields to ask, in schema order, given the current answers. */
export function visibleProfileFields(fields: ProfileField[], values: Values) {
  return fields.filter((f) => isProfileFieldShown(f, values));
}

/** Schema defaults with any saved answers on top (new fields show their default). */
export function initialProfileValues(schema: ProfileSchema, saved: Values | undefined): Values {
  return { ...schema.defaults, ...saved };
}

/** Client-side checks the backend also makes, so the user sees them before saving. */
export function checkProfileValues(fields: ProfileField[], values: Values) {
  const found: Record<string, string> = {};
  for (const f of visibleProfileFields(fields, values)) {
    const v = values[f.key];
    if (f.field_type === "text") {
      const text = typeof v === "string" ? v.trim() : "";
      if (f.required && !text) found[f.key] = "Please answer this question.";
      else if (f.max_length != null && text.length > f.max_length)
        found[f.key] = `Please use no more than ${f.max_length} characters.`;
    } else if (f.field_type === "multiple_choice") {
      const chosen = Array.isArray(v) ? v : [];
      if (f.required && !chosen.length) found[f.key] = "Please answer this question.";
      else if (f.maximum_selections != null && chosen.length > f.maximum_selections)
        found[f.key] = `Please choose no more than ${f.maximum_selections} options.`;
    } else if (f.required && !v) {
      found[f.key] = "Please answer this question.";
    }
  }
  return found;
}

/**
 * The values to save: every schema field, text trimmed. Hidden fields are
 * sent as their default so a stale answer (e.g. care-recipient details after
 * switching to "Myself") is cleared, matching what the backend stores.
 */
export function profileValuesToSave(fields: ProfileField[], values: Values): Values {
  return Object.fromEntries(
    fields.map((f) => {
      if (!isProfileFieldShown(f, values)) return [f.key, f.default];
      const v = values[f.key] ?? f.default;
      return [f.key, typeof v === "string" ? v.trim() : v];
    }),
  );
}

/** Toggle one option of a multiple-choice answer, keeping schema order. */
export function toggleChoice(field: ProfileField, current: ProfileFieldValue | undefined, value: string) {
  const chosen = new Set(Array.isArray(current) ? current : []);
  if (chosen.has(value)) chosen.delete(value);
  else chosen.add(value);
  return field.options.map((o) => o.value).filter((o) => chosen.has(o));
}
