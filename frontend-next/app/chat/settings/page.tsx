"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { checkPersonaValues, PersonaFields, personaValuesToSave } from "@/components/PersonaFields";
import { api, ApiError } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { OnboardingStatus, PersonaFieldValue, PersonaSchema } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { MenuIcon } from "@/components/MenuIcons";
import { UnsavedChanges } from "@/components/UnsavedChanges";
import { hasUnsavedChanges } from "@/lib/unsaved";
import { LANGUAGE_SETTING_HASH } from "@/lib/speech";
import { ReportProblem } from "@/components/ReportProblem";

/** Change how the assistant talks, including how often it asks questions. */
export default function AssistantSettingsPage() {
  const heading = useRef<HTMLHeadingElement>(null);
  const schema = useQuery(pageQueries.personaSchema);
  const onboarding = useQuery(pageQueries.onboarding);

  useEffect(() => heading.current?.focus(), []);

  return (
    <>
      <header className="panel-header">
        <BackLink toSettings />
        <h2 ref={heading} tabIndex={-1}>
          Your assistant
        </h2>
      </header>
      <div className="messages settings">
        {(schema.isPending || onboarding.isPending) && <LoadingLine className="empty">Loading your settings…</LoadingLine>}
        {(schema.isError || onboarding.isError) && (
          <div className="empty" role="alert">
            <p>We could not load your settings. <ReportProblem area="settings" /></p>
            <button
              className="btn btn-primary"
              onClick={() => {
                schema.refetch();
                onboarding.refetch();
              }}
            >
              Try again
            </button>
          </div>
        )}
        {schema.data && onboarding.data && <SettingsForm schema={schema.data} status={onboarding.data} />}
      </div>
    </>
  );
}

/**
 * The reply language, shown here because it changes how I talk, but kept on
 * About you: safety messages and read-aloud follow it too, whatever the
 * assistant's settings.
 */
function ReplyLanguage() {
  const profile = useQuery(pageQueries.profile);
  const profileSchema = useQuery(pageQueries.profileSchema);
  const field = profileSchema.data?.fields.find((f) => f.key === "language");
  // The profile is null until first saved; replies then use the default.
  const value = profile.data?.values?.language ?? field?.default;
  const label = field?.options.find((o) => o.value === value)?.label;
  if (!label) return null;
  // An info card, not a question: nothing to choose here, only where to change it.
  return (
    <div className="setting-info">
      <span className="setting-info-icon" aria-hidden="true">
        <MenuIcon name="globe" />
      </span>
      <p className="setting-info-text">
        Replies in <strong>{label}</strong>
      </p>
      <Link className="btn btn-quiet btn-with-icon" href={`/chat/profile${LANGUAGE_SETTING_HASH}`}>
        Change in About you
        <MenuIcon name="forward" className="btn-icon" />
      </Link>
    </div>
  );
}

function SettingsForm({ schema, status }: { schema: PersonaSchema; status: OnboardingStatus }) {
  const qc = useQueryClient();
  const [savedValues, setSavedValues] = useState<Record<string, PersonaFieldValue>>(() => ({
    // Settings added after setup (like follow-up questions) show their default.
    ...schema.defaults,
    ...(status.persona?.values as Record<string, PersonaFieldValue> | undefined),
  }));
  const [values, setValues] = useState(savedValues);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [announcement, setAnnouncement] = useState("");

  const setValue = (key: string, value: PersonaFieldValue) => {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
    setAnnouncement(""); // "were saved" is no longer true
  };

  const undo = () => {
    setValues(savedValues);
    setErrors({});
    setFormError(null);
  };

  const save = async (): Promise<boolean> => {
    setFormError(null);
    const found = checkPersonaValues(schema.fields, values);
    setErrors(found);
    if (Object.keys(found).length) {
      setFormError("Please check the highlighted questions.");
      return false;
    }
    setSaving(true);
    try {
      const saved = await api.savePersona(personaValuesToSave(schema.fields, values));
      // The chat reads the assistant's name and settings from this cache.
      qc.setQueryData<OnboardingStatus>(keys.onboarding, (s) =>
        s && { ...s, persona: { ...(s.persona ?? {}), values: saved.values } },
      );
      setSavedValues(values);
      setAnnouncement("Your assistant settings were saved.");
      return true;
    } catch (err) {
      const fieldErrors = ((err as ApiError).detail as { errors?: Record<string, string> } | undefined)?.errors;
      if (fieldErrors) setErrors(fieldErrors);
      setFormError(
        fieldErrors ? "Please check the highlighted questions." : "We could not save your settings. Please try again.",
      );
      return false;
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      className="setup settings-form"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
      noValidate
    >
      {/* The questions in the grey settings box; Save stays outside it, at the bottom. */}
      <section className="memory-group memory-group-keep settings-section" aria-labelledby="assistant-heading">
        <div className="memory-group-title settings-box-head">
          <span className="memory-group-icon" aria-hidden="true">
            <MenuIcon name="assistant" />
          </span>
          <div>
            {/* "Your assistant", as in its questions (backend/persona/definition.py),
                not "I": the page said "How I talk" over "What would you like to
                call your assistant?". */}
            <h3 id="assistant-heading">How your assistant talks</h3>
            <p className="memory-group-sub">Its language, name, style and how long its replies are.</p>
          </div>
        </div>
        {/* First, so it is seen without scrolling past the questions. */}
        <ReplyLanguage />
        {/* One sample reply, the chosen style's: all of them made this the longest page. */}
        <PersonaFields fields={schema.fields} values={values} errors={errors} onChange={setValue} examples="chosen" />
      </section>
      {formError && (
        <p className="notice error" role="alert">
          {formError}
        </p>
      )}
      <UnsavedChanges
        dirty={hasUnsavedChanges(values, savedValues)}
        saving={saving}
        saveLabel="Save settings"
        onSave={save}
        onUndo={undo}
      />
      {announcement && !saving && (
        <p className="memory-confirmation" role="status">
          {announcement}
        </p>
      )}
      <LiveAnnouncer message={announcement} />
    </form>
  );
}
