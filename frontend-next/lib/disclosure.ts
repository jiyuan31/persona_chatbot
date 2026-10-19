/**
 * Finds details in a message that could identify the user or someone else,
 * and suggests a redacted version. Runs in the browser before sending, so
 * anything the user removes never reaches the server or the AI provider.
 *
 * Heuristic by design: it aims to catch obvious identifiers without flagging
 * ordinary talk about relationships ("my mother", "my husband has diabetes").
 * Nothing is changed unless the user accepts the suggestion.
 */
import { COMMON_FIRST_NAMES } from "./commonFirstNames";

export type DisclosureKind =
  | "name"
  | "phone"
  | "email"
  | "address"
  | "government_id"
  | "medical_record"
  | "clinical_detail";

export const KIND_LABELS: Record<DisclosureKind, string> = {
  name: "Full name",
  phone: "Phone number",
  email: "Email address",
  address: "Street address",
  government_id: "Government or insurance ID number",
  medical_record: "Medical record number",
  clinical_detail: "Detailed health information about another person",
};

/** Replace text[start, end) with `replacement` in the suggested version. */
export type Edit = { start: number; end: number; replacement: string };

export type Finding = {
  kind: DisclosureKind;
  /** The text that triggered it, as shown to the user. */
  text: string;
  start: number;
  end: number;
  /** Suggested changes; empty when there is nothing safe to change automatically. */
  edits: Edit[];
};

const RELATIONS =
  "mother|mom|mum|father|dad|husband|wife|partner|spouse|son|daughter|brother|sister|" +
  "grandson|granddaughter|grandchild|grandmother|grandma|grandfather|grandpa|friend|" +
  "neighbou?r|aunt|uncle|cousin|nephew|niece|carer|caregiver|nurse|doctor|dentist|" +
  "therapist|patient|colleague|boss|roommate|fianc[eé]e?|boyfriend|girlfriend|" +
  "(?:mother|father|son|daughter|brother|sister)-in-law";
const POSSESSIVE = "(?:my|our|his|her|their|a|the)";
const RELATION_BEFORE = new RegExp(`\\b${POSSESSIVE}\\s+(?:${RELATIONS})(\\s*,\\s*|\\s+)$`, "i");
const THIRD_PARTY = new RegExp(`\\b${POSSESSIVE}\\s+(?:${RELATIONS})\\b|\\b(?:he|she|him|his|her)\\b`, "i");
const NAMED_BEFORE = /\b(?:named|called|name is|name's|names are)\s+$/i;
const DOCTOR_BEFORE = /\b(?:dr|doctor)\.?\s+$/i;
const TITLE_BEFORE = /\b(?:mr|mrs|ms|miss|prof|professor)\.?\s+$/i;

const CAP_WORD = "[A-Z][a-z][a-zA-Z'’-]*";
const FULL_NAME = new RegExp(`\\b${CAP_WORD}(?:\\s+[A-Z]\\.)?(?:\\s+${CAP_WORD}){1,2}\\b`, "g");

// A capitalized pair containing one of these is a place, event or thing.
const NOT_A_SURNAME = new Set(
  (
    "street st road rd avenue ave lane ln drive dr boulevard blvd court ct way place pl " +
    "terrace circle highway hwy parkway park hospital clinic center centre church school " +
    "university college mall market lake river mount city county state states island beach " +
    "valley hills day eve christ christmas easter thanksgiving potter"
  ).split(" "),
);

const STREET_SUFFIX =
  "Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Boulevard|Blvd|Court|Ct|Way|Place|Pl|" +
  "Terrace|Ter|Circle|Cir|Highway|Hwy|Parkway|Pkwy|Trail|Trl";
const STREET_ADDRESS = new RegExp(
  `(?<!\\d)\\d{1,6}\\s+(?:[A-Z0-9][\\w'.-]*\\s+){1,4}(?:${STREET_SUFFIX})\\b` +
    `(?:,?\\s*(?:Apt|Apartment|Unit|Suite|Ste|#)\\.?\\s*[\\w-]+)?`,
  "g",
);
const PO_BOX = /\bP\.?\s?O\.?\s+Box\s+\d+\b/gi;
const LIVES_BEFORE = /\b(?:live|lives|lived|living|stay|stays|staying)\s+(?:at|on)\s+$/i;

const PHONE = /(?<![\d-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\d-])|(?<!\d)\d{10}(?!\d)/g;
const EMAIL = /\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b/g;
const SSN = /(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)/g;
const GOVERNMENT_ID =
  /\b(?:social security|ssn|passport|driver'?s licen[cs]e|licen[cs]e|state id|medicare|medicaid|tax id|itin|green card|member id|insurance id|policy)\s*(?:number|no\.?|num|#|id)?\s*(?:is|:|=)?\s*([A-Z0-9][A-Z0-9-]{4,})/gi;
const MEDICAL_RECORD =
  /\b(?:medical record|mrn|patient id|(?:patient|chart|record|hospital|case)\s+(?:number|no\.?|#))\s*(?:number|no\.?|num|#)?\s*(?:is|:|=)?\s*([A-Z0-9][A-Z0-9-]{3,})/gi;

// Kinds of clinical specifics. "Detailed" means at least two different kinds
// about a third party, or one kind about a named person.
const DOSE = /\b\d+(?:\.\d+)?\s?(?:mg|mcg|µg|ml|units?)\b(?:\s+of\b)?\s*/gi;
const LAB = /\b(?:a1c|hba1c|blood pressure|bp|cholesterol|glucose|blood sugar|ldl|hdl|psa|egfr|creatinine|inr)\b[^.!?\d]{0,20}(\d+(?:[./]\d+)?)/gi;
const PROCEDURE =
  /\b(?:biopsy|chemo(?:therapy)?|radiation therapy|dialysis|surgery|operated on|admitted to|discharged from|hospitali[sz]ed|icu|intensive care|(?:room|ward|bed)\s+\d+)\b/i;
const DIAGNOSIS =
  /\b(?:diagnosed with|diagnosis|prognosis|stage\s+[0-4iv]+|metastatic|cancer|tumou?r|dementia|alzheimer'?s|parkinson'?s|stroke|diabetes|hiv|aids|hepatitis|schizophrenia|bipolar|depression|epilepsy|copd|heart failure|kidney failure|leukemia|lymphoma)\b/i;

function matches(re: RegExp, text: string) {
  return [...text.matchAll(new RegExp(re.source, re.flags.includes("g") ? re.flags : re.flags + "g"))];
}

function findNames(text: string): Finding[] {
  const out: Finding[] = [];
  for (const m of matches(FULL_NAME, text)) {
    let start = m.index!;
    const end = start + m[0].length;
    let words = m[0].split(/\s+/).filter((w) => !/^[A-Z]\.$/.test(w));
    // "Ask Susan Miller": a capitalized sentence opener is not part of the name.
    while (words.length > 2 && !COMMON_FIRST_NAMES.has(words[0].toLowerCase()) && COMMON_FIRST_NAMES.has(words[1].toLowerCase())) {
      start = text.indexOf(words[1], start + words[0].length);
      words = words.slice(1);
    }
    const name = text.slice(start, end);
    if (words.some((w) => NOT_A_SURNAME.has(w.toLowerCase()))) continue;
    const before = text.slice(Math.max(0, start - 40), start);

    const relation = RELATION_BEFORE.exec(before);
    if (relation) {
      // "my mother, Jane Smith, lives…" -> "my mother lives…"
      const appositive = relation[1].includes(",");
      const removeFrom = start - relation[1].length;
      const trailingComma = appositive && text[end] === "," ? 1 : 0;
      out.push({ kind: "name", text: name, start, end, edits: [{ start: removeFrom, end: end + trailingComma, replacement: "" }] });
      continue;
    }
    if (DOCTOR_BEFORE.test(before)) {
      const title = before.match(/(?:dr|doctor)\.?\s+$/i)![0];
      out.push({ kind: "name", text: `${title}${name}`, start, end, edits: [{ start: start - title.length, end, replacement: "the doctor" }] });
      continue;
    }
    const contextual = NAMED_BEFORE.test(before) || TITLE_BEFORE.test(before);
    if (contextual || COMMON_FIRST_NAMES.has(words[0].toLowerCase())) {
      out.push({ kind: "name", text: name, start, end, edits: [{ start, end, replacement: "[name]" }] });
    }
  }
  return out;
}

function simple(kind: DisclosureKind, re: RegExp, text: string, replacement: string, group = 0): Finding[] {
  return matches(re, text).flatMap((m) => {
    const value = m[group];
    if (group && !/\d/.test(value)) return []; // ID-like values must contain a digit
    const start = m.index! + (group ? m[0].lastIndexOf(value) : 0);
    const end = start + value.length;
    return [{ kind, text: value, start, end, edits: [{ start, end, replacement }] }];
  });
}

function findAddresses(text: string): Finding[] {
  return [...matches(STREET_ADDRESS, text), ...matches(PO_BOX, text)].map((m) => {
    const start = m.index!;
    const end = start + m[0].length;
    const before = text.slice(Math.max(0, start - 20), start);
    const lives = LIVES_BEFORE.exec(before);
    // "lives at 12 Example Road" -> "lives nearby"; otherwise a placeholder.
    const edit = lives
      ? { start: start - (lives[0].length - lives[0].search(/(?:at|on)\s+$/i)), end, replacement: "nearby" }
      : { start, end, replacement: "[address]" };
    return { kind: "address" as const, text: m[0], start, end, edits: [edit] };
  });
}

function findClinicalDetail(text: string, names: Finding[]): Finding[] {
  const out: Finding[] = [];
  // Sentences; a "." inside a number ("9.2") does not end one.
  for (const s of text.matchAll(/(?:[^.!?\n]|\.(?=\d))+[.!?]?/g)) {
    const sentence = s[0];
    const offset = s.index!;
    const named = names.some((n) => n.start >= offset && n.end <= offset + sentence.length);
    if (!named && !THIRD_PARTY.test(sentence)) continue;
    const doses = matches(DOSE, sentence);
    const labs = matches(LAB, sentence);
    const kinds = [doses.length > 0, labs.length > 0, PROCEDURE.test(sentence), DIAGNOSIS.test(sentence)].filter(Boolean).length;
    if (kinds < 2 && !(named && kinds >= 1)) continue;
    const edits: Edit[] = [
      // "takes 10 mg of donepezil" -> "takes donepezil"
      ...doses.map((d) => ({ start: offset + d.index!, end: offset + d.index! + d[0].length, replacement: "" })),
      // "her A1C is 9.2" -> "her A1C is [result]"
      ...labs.map((l) => {
        const at = offset + l.index! + l[0].lastIndexOf(l[1]);
        return { start: at, end: at + l[1].length, replacement: "[result]" };
      }),
    ];
    const trimmed = sentence.trim();
    const start = offset + sentence.indexOf(trimmed);
    out.push({ kind: "clinical_detail", text: trimmed, start, end: start + trimmed.length, edits });
  }
  return out;
}

const overlaps = (a: Edit, b: Edit) => a.start < b.end && b.start < a.end;

/** Everything that looks identifying, in reading order. */
export function detectDisclosures(text: string): Finding[] {
  const names = findNames(text);
  const ordered: Finding[] = [
    ...simple("email", EMAIL, text, "[email address]"),
    ...simple("government_id", SSN, text, "[ID number]"),
    ...simple("government_id", GOVERNMENT_ID, text, "[ID number]", 1),
    ...simple("medical_record", MEDICAL_RECORD, text, "[record number]", 1),
    ...simple("phone", PHONE, text, "[phone number]"),
    ...findAddresses(text),
    ...names,
  ];
  // Earlier, more specific findings win when two cover the same text.
  const kept: Finding[] = [];
  for (const f of ordered) {
    const span = { start: f.start, end: f.end, replacement: "" };
    if (!kept.some((k) => overlaps({ start: k.start, end: k.end, replacement: "" }, span))) kept.push(f);
  }
  kept.push(...findClinicalDetail(text, kept.filter((f) => f.kind === "name")));
  return kept.sort((a, b) => a.start - b.start);
}

/** The suggested redacted message: apply every edit, then tidy spacing. */
export function suggestRedaction(text: string, findings: Finding[]): string {
  const edits: Edit[] = [];
  for (const e of findings.flatMap((f) => f.edits).sort((a, b) => a.start - b.start)) {
    if (!edits.some((k) => overlaps(k, e))) edits.push(e);
  }
  let result = text;
  for (const e of [...edits].reverse()) {
    result = result.slice(0, e.start) + e.replacement + result.slice(e.end);
  }
  return result
    .replace(/[ \t]{2,}/g, " ")
    .replace(/[ \t]+([,.!?;:])/g, "$1")
    .replace(/,\s*,/g, ",")
    .replace(/^\s*,\s*/, "")
    .trim();
}
