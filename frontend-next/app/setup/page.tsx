"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { checkPersonaValues, PersonaFields, personaValuesToSave } from "@/components/PersonaFields";
import { focusCountryQuestion, PlaceConfirm, placeMismatchMessage } from "@/components/PlaceConfirm";
import { ProfileFields } from "@/components/ProfileFields";
import { api, ApiError } from "@/lib/api";
import { mediaUrl } from "@/lib/media";
import { checkProfileValues, initialProfileValues, profileValuesToSave } from "@/lib/profile";
import { keys } from "@/lib/queryKeys";
import type {
  AvatarCatalog,
  OnboardingStatus,
  PersonaFieldValue,
  PersonaSchema,
  ProfileFieldValue,
  ProfileSchema,
  UserProfile,
} from "@/lib/types";

const NO_PICTURE = "none";
const STYLE_KEY = "speaking_style";

type SetupData = {
  status: OnboardingStatus;
  schema: PersonaSchema;
  catalog: AvatarCatalog;
  profileSchema: ProfileSchema;
  profile: UserProfile | null;
};

/**
 * First-time setup, on two pages: choose a picture and answer the persona
 * questions, then a few about the user. All come from the backend (/avatars/catalog,
 * /persona/schema, /user-profile/schema), so new
 * fields or pictures appear here without code changes.
 */
export default function SetupPage() {
  const router = useRouter();
  const qc = useQueryClient();

  const setup = useQuery({
    queryKey: ["setup"],
    queryFn: async (): Promise<SetupData> => {
      await api.session(); // /setup can be the first page a visitor opens
      const [status, schema, catalog, profileSchema, profile] = await Promise.all([
        api.onboarding(),
        api.personaSchema(),
        api.avatarCatalog(),
        api.profileSchema(),
        api.profile(),
      ]);
      return { status, schema, catalog, profileSchema, profile };
    },
    staleTime: Infinity,
    retry: 1,
  });

  useEffect(() => {
    if (setup.data?.status.completed) router.replace("/chat");
  }, [setup.data, router]);

  if (setup.isPending) return <p className="page">Getting things ready…</p>;
  if (setup.isError) {
    return (
      <main className="page" id="main">
        <p className="notice error" role="alert">
          We could not load the setup questions. Please check your connection and try again.
        </p>
        <button className="btn btn-primary" onClick={() => setup.refetch()}>
          Try again
        </button>
      </main>
    );
  }
  if (setup.data.status.completed) return null;

  return (
    // useSearchParams (the step) needs a Suspense boundary.
    <Suspense>
      <SetupForm
        data={setup.data}
        onDone={(status) => {
          // The /chat gate caches onboarding; update it or it sends us straight back here.
          qc.setQueryData(keys.onboarding, status);
          router.replace("/chat");
        }}
      />
    </Suspense>
  );
}

// Two pages: the assistant (/setup), then the user (/setup?step=you). The
// answers stay in this component across both, and everything is saved at the
// end, so a setup left halfway is never marked complete.
type Step = "assistant" | "you";
const STEP_TITLES: Record<Step, string> = { assistant: "Your assistant", you: "About you" };

function SetupForm({ data, onDone }: { data: SetupData; onDone: (s: OnboardingStatus) => void }) {
  const { status, schema, catalog, profileSchema } = data;
  const qc = useQueryClient();
  const router = useRouter();
  const step: Step = useSearchParams().get("step") === "you" ? "you" : "assistant";
  const heading = useRef<HTMLHeadingElement>(null);
  const avatars = catalog.avatars.filter((a) => a.enabled);
  const savedAvatarId =
    status.avatar?.source === "none" ? NO_PICTURE : status.avatar?.configuration?.catalog_avatar_id;

  const [avatarId, setAvatarId] = useState<string | undefined>(savedAvatarId);
  const [values, setValues] = useState<Record<string, PersonaFieldValue>>(() => ({
    ...schema.defaults,
    ...(status.persona?.values as Record<string, PersonaFieldValue> | undefined),
  }));
  const [profileValues, setProfileValues] = useState(() =>
    initialProfileValues(profileSchema, data.profile?.values),
  );
  // The picture suggests its name and speaking style (its persona_defaults)
  // for every answer the user has not set themselves. Answers saved before
  // count as the user's own.
  const [edited, setEdited] = useState<Set<string>>(
    () => new Set(Object.keys(status.persona?.values ?? {})),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // Set when the country and city seem to disagree; the save waits for an answer.
  const [placeQuestion, setPlaceQuestion] = useState<string | null>(null);

  const chooseAvatar = (id: string) => {
    setAvatarId(id);
    setErrors(({ avatar: _, ...rest }) => rest);
    const defaults = avatars.find((a) => a.id === id)?.persona_defaults ?? {};
    const suggested = Object.fromEntries(Object.entries(defaults).filter(([key]) => !edited.has(key)));
    setValues((v) => ({ ...v, ...suggested }));
  };

  // Question 1 is the speaking style; question 2 shows the pictures made for
  // it (their persona_defaults set that style). Pictures without a style, or
  // a catalog with none for this style, are always shown.
  const styleField = schema.fields.find((f) => f.key === STYLE_KEY);
  const otherFields = schema.fields.filter((f) => f.key !== STYLE_KEY);
  const pictureStyle = (a: (typeof avatars)[number]) => a.persona_defaults?.[STYLE_KEY];
  const forStyle = avatars.filter((a) => pictureStyle(a) === undefined || pictureStyle(a) === values[STYLE_KEY]);
  const shownAvatars = styleField && forStyle.length ? forStyle : avatars;

  const setValue = (key: string, value: PersonaFieldValue) => {
    if (key === STYLE_KEY) {
      // A picture chosen for another style is no longer on screen: unchoose it.
      const picked = avatars.find((a) => a.id === avatarId);
      if (picked && pictureStyle(picked) !== undefined && pictureStyle(picked) !== value) setAvatarId(undefined);
    }
    setEdited((keys) => new Set(keys).add(key));
    setValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
  };

  const setProfileValue = (key: string, value: ProfileFieldValue) => {
    setProfileValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
  };

  const assistantErrors = () => {
    const found: Record<string, string> = {};
    if (avatarId === undefined) found.avatar = "Please choose a picture, or choose no picture.";
    return Object.assign(found, checkPersonaValues(schema.fields, values));
  };

  // A new step starts at the top, with its heading read out.
  useEffect(() => {
    window.scrollTo(0, 0);
    heading.current?.focus();
  }, [step]);

  // Opened at step 2 directly (a reload, a saved link) without the
  // assistant chosen yet: start at step 1.
  useEffect(() => {
    if (step === "you" && Object.keys(assistantErrors()).length) router.replace("/setup");
    // Only on arrival; later changes are checked when the user moves on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const goTo = (next: Step) => {
    setFormError(null);
    router.push(next === "you" ? "/setup?step=you" : "/setup");
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const found = step === "assistant" ? assistantErrors() : checkProfileValues(profileSchema.fields, profileValues);

    setErrors(found);
    if (Object.keys(found).length) {
      setFormError("Please check the highlighted questions.");
      return;
    }

    if (step === "assistant") return goTo("you");
    return saveAll();
  };

  const saveAll = async (confirmPlace = false) => {
    const persona = personaValuesToSave(schema.fields, values);

    setSaving(true);
    try {
      // The profile first: its 422 field errors can still be shown here.
      // (Persona and profile keys do not overlap, so one errors map serves both.)
      const profile = await api.saveProfile(profileValuesToSave(profileSchema.fields, profileValues), {
        confirmPlace,
      });
      setPlaceQuestion(null);
      qc.setQueryData(keys.profile, profile);
      const saved = await api.completeOnboarding(persona, avatarId === NO_PICTURE ? null : avatarId!);
      onDone(saved);
    } catch (err) {
      const mismatch = placeMismatchMessage(err);
      if (mismatch) {
        setPlaceQuestion(mismatch);
        setSaving(false);
        return;
      }
      setPlaceQuestion(null);
      const e = err as ApiError;
      const fieldErrors = (e.detail as { errors?: Record<string, string> } | undefined)?.errors;
      if (fieldErrors) {
        setErrors(fieldErrors);
        // The server found a problem with an assistant answer: show it there.
        const assistantKeys = new Set(["avatar", ...schema.fields.map((f) => f.key)]);
        if (Object.keys(fieldErrors).some((key) => assistantKeys.has(key))) router.push("/setup");
      }
      setFormError(
        fieldErrors
          ? "Please check the highlighted questions."
          : e.message || "We could not save your choices. Please try again.",
      );
      setSaving(false);
    }
  };

  const fixPlace = () => {
    setPlaceQuestion(null);
    setFormError("Nothing was saved. Please check your country and city.");
    setTimeout(focusCountryQuestion, 0);
  };

  return (
    <main id="main" className="page setup">
      <p className="setup-progress">
        Step {step === "assistant" ? 1 : 2} of 2
      </p>
      <h1 ref={heading} tabIndex={-1}>
        {STEP_TITLES[step]}
      </h1>
      <p>{step === "assistant" ? schema.introduction : profileSchema.introduction}</p>

      <form onSubmit={submit} noValidate>
        {step === "assistant" && (
          <>
            {/* 1. How the assistant talks (the persona). */}
            {styleField && (
              <PersonaFields fields={[styleField]} values={values} errors={errors} onChange={setValue} />
            )}

            {/* 2. A picture for that persona: two to choose from, or none. */}
            <fieldset className="setup-step" aria-describedby={errors.avatar ? "avatar-error" : undefined}>
              <legend>{catalog.title}</legend>
              <p className="hint">{catalog.instruction}</p>
              <div className="avatar-grid">
                {shownAvatars.map((a) => {
                  const src = mediaUrl(a.thumbnail_url);
                  return (
                    <label key={a.id} className="choice avatar-choice">
                      <input
                        type="radio"
                        name="avatar"
                        value={a.id}
                        checked={avatarId === a.id}
                        onChange={() => chooseAvatar(a.id)}
                      />
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      {src && <img src={src} alt={a.alt_text} width={120} height={120} />}
                      <span className="choice-label">{a.label}</span>
                    </label>
                  );
                })}
                {catalog.allow_no_avatar && (
                  <label className="choice avatar-choice">
                    <input
                      type="radio"
                      name="avatar"
                      value={NO_PICTURE}
                      checked={avatarId === NO_PICTURE}
                      onChange={() => chooseAvatar(NO_PICTURE)}
                    />
                    <span className="avatar-none" aria-hidden="true">
                      —
                    </span>
                    <span className="choice-label">No picture</span>
                  </label>
                )}
              </div>
              {errors.avatar && (
                <p id="avatar-error" className="field-error">
                  {errors.avatar}
                </p>
              )}
            </fieldset>

            <PersonaFields fields={otherFields} values={values} errors={errors} onChange={setValue} />
          </>
        )}

        {step === "you" && (
          <ProfileFields
            fields={profileSchema.fields}
            values={profileValues}
            errors={errors}
            onChange={setProfileValue}
          />
        )}

        {formError && (
          <p className="notice error" role="alert">
            {formError}
          </p>
        )}
        <div className="setup-actions">
          {step === "you" && (
            <button type="button" className="btn" disabled={saving} onClick={() => goTo("assistant")}>
              ← Back
            </button>
          )}
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {step === "assistant" ? "Next: About you" : saving ? "Saving…" : "Save and start chatting"}
          </button>
        </div>
      </form>
      <PlaceConfirm message={placeQuestion} busy={saving} onKeep={() => saveAll(true)} onFix={fixPlace} />
    </main>
  );
}
