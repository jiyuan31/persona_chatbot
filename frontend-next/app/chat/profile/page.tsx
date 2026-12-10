"use client";

import { LoadingLine } from "@/components/LoadingLine";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { CitySuggestion } from "@/components/CitySuggestion";
import { focusCountryQuestion, PlaceConfirm, placeMismatchMessage } from "@/components/PlaceConfirm";
import { ProfileFields } from "@/components/ProfileFields";
import { api, ApiError } from "@/lib/api";
import { splitMemoriesBySubject, stoppedBeingCaregiver } from "@/lib/memories";
import { checkProfileValues, initialProfileValues, isProfileFieldShown, profileValuesToSave } from "@/lib/profile";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { ProfileFieldValue, ProfileSchema, UserProfile } from "@/lib/types";
import { BackLink } from "@/components/BackLink";
import { MenuIcon } from "@/components/MenuIcons";
import { UnsavedChanges } from "@/components/UnsavedChanges";
import { hasUnsavedChanges } from "@/lib/unsaved";
import { ReportProblem } from "@/components/ReportProblem";
import { CAREGIVER_SETTING_HASH } from "@/components/SessionStart";
import { LOCATION_SETTING_HASH } from "@/lib/groups";
import { LANGUAGE_SETTING_HASH } from "@/lib/speech";
import { PageIntro } from "@/components/PageIntro";

/** Links that open this page at one question (the focus goes there, not to the heading). */
const QUESTION_HASHES: Record<string, string> = {
  [CAREGIVER_SETTING_HASH]: "caregiver_role",
  [LOCATION_SETTING_HASH]: "location",
  [LANGUAGE_SETTING_HASH]: "language",
};

/** "About you": who the support is for, language, country and so on (/users/me/profile). */
export default function ProfilePage() {
  const heading = useRef<HTMLHeadingElement>(null);
  const schema = useQuery(pageQueries.profileSchema);
  const profile = useQuery(pageQueries.profile);

  // Opened at the caregiver question, focus goes there instead (ProfileForm).
  useEffect(() => {
    if (!(window.location.hash in QUESTION_HASHES)) heading.current?.focus();
  }, []);

  return (
    <>
      <header className="panel-header">
        <BackLink toSettings />
        <h2 ref={heading} tabIndex={-1}>
          About you
        </h2>
      </header>
      <div className="messages settings">
        {(schema.isPending || profile.isPending) && <LoadingLine className="empty">Loading your answers…</LoadingLine>}
        {(schema.isError || profile.isError) && (
          <div className="empty" role="alert">
            <p>We could not load your answers. <ReportProblem area="settings" /></p>
            <button
              className="btn btn-primary"
              onClick={() => {
                schema.refetch();
                profile.refetch();
              }}
            >
              Try again
            </button>
          </div>
        )}
        {schema.data && profile.isSuccess && <ProfileForm schema={schema.data} profile={profile.data} />}
      </div>
    </>
  );
}

function ProfileForm({ schema, profile }: { schema: ProfileSchema; profile: UserProfile | null }) {
  const qc = useQueryClient();
  const [savedValues, setSavedValues] = useState(() => initialProfileValues(schema, profile?.values));
  const [values, setValues] = useState(savedValues);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  // The caregiver answer as last saved, to notice caregiver mode being switched off.
  const savedRole = useRef(profile?.values?.caregiver_role);
  // How many saved memories are about the person they cared for; > 0 shows
  // "Also forget what I saved about the person you care for?".
  const [careMemoryCount, setCareMemoryCount] = useState(0);
  const [forgetting, setForgetting] = useState(false);
  const forgetDialog = useRef<HTMLDialogElement>(null);
  // Set when the country and city seem to disagree; the save waits for an answer.
  const [placeQuestion, setPlaceQuestion] = useState<string | null>(null);

  // Opened from "Caring for someone? Turn on caregiver support" (#caregiver-role):
  // bring "Who are you looking for support for?" into view, mark it, and put
  // the focus on its current answer. Marked by the page, not CSS :target,
  // which in-app navigation does not set.
  const [markedKey, setMarkedKey] = useState<string | undefined>(undefined);
  useEffect(() => {
    // Also "Add your city" on Support and resources (#location). The city is
    // asked once a country is chosen; until then the country question is where
    // to start.
    let key = QUESTION_HASHES[window.location.hash];
    const field = schema.fields.find((f) => f.key === key);
    if (field && !isProfileFieldShown(field, savedValues)) key = field.show_if?.field ?? key;
    if (key) setMarkedKey(key);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on arrival
  }, []);
  // Once marked (the mark can change what is drawn around the question).
  useEffect(() => {
    if (!markedKey) return;
    const question = document.getElementById(`question-${markedKey}`);
    question?.scrollIntoView({ block: "center" });
    // The current answer, else the first option. One selector for both found
    // whichever came first on the page, so it focused "United States" when
    // "Prefer not to say" was chosen.
    (question?.querySelector<HTMLElement>("input:checked") ?? question?.querySelector<HTMLElement>("input"))?.focus();
  }, [markedKey]);

  useEffect(() => {
    // Not when already open: older Chrome throws on a second showModal().
    if (careMemoryCount > 0 && !forgetDialog.current?.open) forgetDialog.current?.showModal();
    else forgetDialog.current?.close();
  }, [careMemoryCount]);

  /** How many memories the question is about; 0 when it is not asked. */
  const offerToForgetCareMemories = async () => {
    try {
      const list = await qc.fetchQuery({ queryKey: keys.memories, queryFn: api.memories, staleTime: 0 });
      const count = splitMemoriesBySubject(list.memories).careRecipient.length;
      setCareMemoryCount(count);
      return count;
    } catch {
      // Not being asked is safe: the memories stay listed on the memories page.
      return 0;
    }
  };

  const forgetCareMemories = async () => {
    setForgetting(true);
    try {
      await api.deleteAllMemories("care_recipient");
      setAnnouncement("I forgot what I saved about the person you cared for.");
    } catch {
      setFormError("We could not forget those memories. You can delete them on the Memories page.");
    } finally {
      setCareMemoryCount(0);
      setForgetting(false);
      qc.invalidateQueries({ queryKey: keys.memories });
    }
  };

  const keepCareMemories = () => {
    setCareMemoryCount(0);
    setAnnouncement("Your answers were saved. Memories about the person you cared for are kept but not used.");
  };

  const setValue = (key: string, value: ProfileFieldValue) => {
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
    const found = checkProfileValues(schema.fields, values);
    setErrors(found);
    if (Object.keys(found).length) {
      setFormError("Please check the highlighted questions.");
      return false;
    }
    return saveValues();
  };

  // "Did you mean Bethlehem?": a near-miss city would quietly find no local
  // groups (backend/community/local.py suggest_city). Saved as typed; the
  // suggestion is only offered.
  const [citySuggestion, setCitySuggestion] = useState<{ typed: string; suggested: string } | null>(null);

  /** True when saved with nothing left to answer here (so leaving is fine). */
  const saveValues = async (
    confirmPlace = false,
    toSave: Record<string, ProfileFieldValue> = values,
  ): Promise<boolean> => {
    setSaving(true);
    try {
      const saved = await api.saveProfile(profileValuesToSave(schema.fields, toSave), { confirmPlace });
      setPlaceQuestion(null);
      qc.setQueryData(keys.profile, saved);
      // The city and country decide which groups Support and resources lists.
      qc.invalidateQueries({ queryKey: keys.groups });
      const savedNow = initialProfileValues(schema, saved.values);
      setSavedValues(savedNow);
      setValues(savedNow);
      setAnnouncement("Your answers were saved.");
      const typedCity = typeof saved.values.location === "string" ? saved.values.location : "";
      setCitySuggestion(saved.city_suggestion ? { typed: typedCity, suggested: saved.city_suggestion } : null);
      const switchedOff = stoppedBeingCaregiver(savedRole.current, saved.values.caregiver_role);
      savedRole.current = saved.values.caregiver_role;
      // Stay for "Also forget what I saved about the person you care for?".
      if (switchedOff && (await offerToForgetCareMemories()) > 0) return false;
      // Stay for "Did you mean…?" too.
      return !saved.city_suggestion;
    } catch (err) {
      const mismatch = placeMismatchMessage(err);
      if (mismatch) {
        setPlaceQuestion(mismatch);
        return false;
      }
      setPlaceQuestion(null);
      const fieldErrors = ((err as ApiError).detail as { errors?: Record<string, string> } | undefined)?.errors;
      if (fieldErrors) setErrors(fieldErrors);
      setFormError(
        fieldErrors ? "Please check the highlighted questions." : "We could not save your answers. Please try again.",
      );
      return false;
    } finally {
      setSaving(false);
    }
  };

  const fixPlace = () => {
    setPlaceQuestion(null);
    setFormError("Nothing was saved. Please check your country and city.");
    // After the dialog has closed.
    setTimeout(focusCountryQuestion, 0);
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
      {/* As on the other settings pages: the explanation above the box, a short line in it. */}
      <PageIntro text={schema.introduction} />
      {/* The questions in the grey settings box; Save stays outside it, at the bottom. */}
      <section className="memory-group memory-group-keep settings-section" aria-labelledby="profile-heading">
        <div className="memory-group-title settings-box-head">
          <span className="memory-group-icon" aria-hidden="true">
            <MenuIcon name="profile" />
          </span>
          <div>
            <h3 id="profile-heading">Your details</h3>
            <p className="memory-group-sub">Your name, language, country and what you would like help with.</p>
          </div>
        </div>
        <ProfileFields
          fields={schema.fields}
          values={values}
          errors={errors}
          onChange={setValue}
          markedKey={markedKey}
        />
      </section>
      {citySuggestion && (
        <CitySuggestion
          typed={citySuggestion.typed}
          suggested={citySuggestion.suggested}
          busy={saving}
          onUse={() => saveValues(false, { ...values, location: citySuggestion.suggested })}
          onKeep={() => setCitySuggestion(null)}
        />
      )}
      {formError && (
        <p className="notice error" role="alert">
          {formError}
        </p>
      )}
      <UnsavedChanges
        dirty={hasUnsavedChanges(values, savedValues)}
        saving={saving}
        saveLabel="Save answers"
        onSave={save}
        onUndo={undo}
      />
      {announcement && !saving && (
        <p className="memory-confirmation" role="status">
          {announcement}
        </p>
      )}
      <LiveAnnouncer message={announcement} />

      <PlaceConfirm message={placeQuestion} busy={saving} onKeep={() => saveValues(true)} onFix={fixPlace} />
      <dialog ref={forgetDialog} aria-labelledby="forget-care-title" onClose={() => setCareMemoryCount(0)}>
        <h2 id="forget-care-title">Also forget what I saved about the person you care for?</h2>
        <p>
          {careMemoryCount === 1
            ? "I have 1 saved memory about them. I won’t use it now that support is just for you. If you keep it, it comes back if you switch this on again."
            : `I have ${careMemoryCount} saved memories about them. I won’t use them now that support is just for you. If you keep them, they come back if you switch this on again.`}{" "}
          Forgetting cannot be undone.
        </p>
        <div className="actions">
          <button type="button" className="btn" onClick={keepCareMemories} autoFocus disabled={forgetting}>
            Keep them
          </button>
          <button type="button" className="btn btn-danger" onClick={forgetCareMemories} disabled={forgetting}>
            {forgetting ? "Forgetting…" : "Forget them"}
          </button>
        </div>
      </dialog>
    </form>
  );
}
