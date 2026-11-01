"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { focusCountryQuestion, PlaceConfirm, placeMismatchMessage } from "@/components/PlaceConfirm";
import { ProfileFields } from "@/components/ProfileFields";
import { api, ApiError } from "@/lib/api";
import { splitMemoriesBySubject, stoppedBeingCaregiver } from "@/lib/memories";
import { checkProfileValues, initialProfileValues, profileValuesToSave } from "@/lib/profile";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { ProfileFieldValue, ProfileSchema, UserProfile } from "@/lib/types";
import { BackLink } from "@/components/BackLink";

/** "About you": who the support is for, language, country and so on (/users/me/profile). */
export default function ProfilePage() {
  const heading = useRef<HTMLHeadingElement>(null);
  const schema = useQuery(pageQueries.profileSchema);
  const profile = useQuery(pageQueries.profile);

  useEffect(() => heading.current?.focus(), []);

  return (
    <>
      <header className="panel-header">
        <BackLink />
        <h2 ref={heading} tabIndex={-1}>
          About you
        </h2>
      </header>
      <div className="messages settings">
        {(schema.isPending || profile.isPending) && <p className="empty">Loading your answers…</p>}
        {(schema.isError || profile.isError) && (
          <div className="empty" role="alert">
            <p>We could not load your answers.</p>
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
  const [values, setValues] = useState(() => initialProfileValues(schema, profile?.values));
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

  useEffect(() => {
    // Not when already open: older Chrome throws on a second showModal().
    if (careMemoryCount > 0 && !forgetDialog.current?.open) forgetDialog.current?.showModal();
    else forgetDialog.current?.close();
  }, [careMemoryCount]);

  const offerToForgetCareMemories = async () => {
    try {
      const list = await qc.fetchQuery({ queryKey: keys.memories, queryFn: api.memories, staleTime: 0 });
      setCareMemoryCount(splitMemoriesBySubject(list.memories).careRecipient.length);
    } catch {
      // Not being asked is safe: the memories stay listed on the memories page.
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
  };

  const save = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const found = checkProfileValues(schema.fields, values);
    setErrors(found);
    if (Object.keys(found).length) {
      setFormError("Please check the highlighted questions.");
      return;
    }
    return saveValues();
  };

  const saveValues = async (confirmPlace = false) => {
    setSaving(true);
    try {
      const saved = await api.saveProfile(profileValuesToSave(schema.fields, values), { confirmPlace });
      setPlaceQuestion(null);
      qc.setQueryData(keys.profile, saved);
      setValues(initialProfileValues(schema, saved.values));
      setAnnouncement("Your answers were saved.");
      const switchedOff = stoppedBeingCaregiver(savedRole.current, saved.values.caregiver_role);
      savedRole.current = saved.values.caregiver_role;
      if (switchedOff) await offerToForgetCareMemories();
    } catch (err) {
      const mismatch = placeMismatchMessage(err);
      if (mismatch) {
        setPlaceQuestion(mismatch);
        return;
      }
      setPlaceQuestion(null);
      const fieldErrors = ((err as ApiError).detail as { errors?: Record<string, string> } | undefined)?.errors;
      if (fieldErrors) setErrors(fieldErrors);
      setFormError(
        fieldErrors ? "Please check the highlighted questions." : "We could not save your answers. Please try again.",
      );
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
    <form className="setup settings-form" onSubmit={save} noValidate>
      <p>{schema.introduction}</p>
      <ProfileFields fields={schema.fields} values={values} errors={errors} onChange={setValue} />
      {formError && (
        <p className="notice error" role="alert">
          {formError}
        </p>
      )}
      <div>
        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? "Saving…" : "Save answers"}
        </button>
      </div>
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
