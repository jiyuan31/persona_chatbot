"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { PersonaFields } from "@/components/PersonaFields";
import { useSpeakingId, useSpeechSupport } from "@/hooks/useSpeech";
import { api, ApiError } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import { profileVoiceLanguage, speak, speechRate, stopSpeaking } from "@/lib/speech";
import type { AccessibilitySchema, AccessibilityValues, PersonaFieldValue } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { UnsavedChanges } from "@/components/UnsavedChanges";
import { hasUnsavedChanges } from "@/lib/unsaved";
import { ReportProblem } from "@/components/ReportProblem";

const SAMPLE = {
  "en-US": "Hello. This is how your replies will sound.",
  "zh-CN": "您好。这是回复朗读出来的声音。",
} as Record<string, string>;
const SAMPLE_ID = "accessibility-sample";

/** Text size, contrast, voice messages and spoken replies. */
export default function TextAndVoicePage() {
  const heading = useRef<HTMLHeadingElement>(null);
  const schema = useQuery(pageQueries.accessibilitySchema);
  const saved = useQuery(pageQueries.accessibility);

  useEffect(() => heading.current?.focus(), []);
  useEffect(() => stopSpeaking, []); // leaving the page ends a sample

  return (
    <>
      <header className="panel-header">
        <BackLink toSettings />
        <h2 ref={heading} tabIndex={-1}>
          Text and voice
        </h2>
      </header>
      <div className="messages settings">
        {(schema.isPending || saved.isPending) && <p className="empty">Loading your settings…</p>}
        {(schema.isError || saved.isError) && (
          <div className="empty" role="alert">
            <p>We could not load your settings. <ReportProblem area="text_and_voice" /></p>
            <button
              className="btn btn-primary"
              onClick={() => {
                schema.refetch();
                saved.refetch();
              }}
            >
              Try again
            </button>
          </div>
        )}
        {schema.data && saved.data && <TextAndVoiceForm schema={schema.data} saved={saved.data} />}
      </div>
    </>
  );
}

function TextAndVoiceForm({ schema, saved }: { schema: AccessibilitySchema; saved: AccessibilityValues }) {
  const qc = useQueryClient();
  const [savedValues, setSavedValues] = useState<Record<string, PersonaFieldValue>>(() => ({
    ...(schema.defaults as Record<string, PersonaFieldValue>),
    ...(saved as Record<string, PersonaFieldValue>),
  }));
  const [values, setValues] = useState(savedValues);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [announcement, setAnnouncement] = useState("");

  // Replies are read in the language they are written in, which is the one
  // on About you; the language question here is only for voice messages.
  const profile = useQuery(pageQueries.profile);
  const language = profileVoiceLanguage(profile.data?.values?.language);
  const spoken = values.spoken_responses_enabled === true;
  const { supported, hasVoice } = useSpeechSupport(language);
  const speakingSample = useSpeakingId() === SAMPLE_ID;
  // The speed only matters once replies are read aloud.
  const fields = schema.fields.filter((f) => f.key !== "speech_rate" || spoken);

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

  const trySpeech = () => {
    if (speakingSample) return stopSpeaking();
    speak(SAMPLE_ID, SAMPLE[language] ?? SAMPLE["en-US"], {
      rate: speechRate(String(values.speech_rate)),
      language,
    });
  };

  const save = async (): Promise<boolean> => {
    setFormError(null);
    setSaving(true);
    try {
      const result = await api.saveAccessibility(values as AccessibilityValues);
      // Text size and contrast follow this cache (useApplyAccessibility), so they change at once.
      qc.setQueryData(keys.accessibility, result.values);
      if (!result.values.spoken_responses_enabled) stopSpeaking();
      setSavedValues(values);
      setAnnouncement("Your text and voice settings were saved.");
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
      {schema.introduction && <p className="hint">{schema.introduction}</p>}
      <PersonaFields fields={fields} values={values} errors={errors} onChange={setValue} />
      {spoken && (
        <div className="speech-check">
          {!supported ? (
            <p className="notice">This browser cannot read replies aloud. They will still appear as text.</p>
          ) : (
            <>
              {!hasVoice && (
                <p className="notice">
                  This device has no {language === "zh-CN" ? "Chinese" : "English"} voice installed, so replies may be
                  read in another voice or not at all. You can add one in your device’s speech settings.
                </p>
              )}
              <p className="hint">
                Replies are read in the language they are written in ({language === "zh-CN" ? "中文" : "English"}), which
                you can change on <Link href="/chat/profile">About you</Link>.
              </p>
              <button type="button" className="btn" onClick={trySpeech}>
                <span aria-hidden="true">{speakingSample ? "■" : "🔊"}</span> {speakingSample ? "Stop" : "Try it"}
              </button>
            </>
          )}
        </div>
      )}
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
