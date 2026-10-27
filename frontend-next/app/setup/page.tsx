"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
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

type SetupData = {
  status: OnboardingStatus;
  schema: PersonaSchema;
  catalog: AvatarCatalog;
  profileSchema: ProfileSchema;
  profile: UserProfile | null;
};

/**
 * First-time setup: choose a picture, answer the persona questions, then a
 * few about the user. All come from the backend (/avatars/catalog,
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
    <SetupForm
      data={setup.data}
      onDone={(status) => {
        // The /chat gate caches onboarding; update it or it sends us straight back here.
        qc.setQueryData(keys.onboarding, status);
        router.replace("/chat");
      }}
    />
  );
}

function SetupForm({ data, onDone }: { data: SetupData; onDone: (s: OnboardingStatus) => void }) {
  const { status, schema, catalog, profileSchema } = data;
  const qc = useQueryClient();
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
  // The picture suggests a name until the user types their own.
  const [nameEdited, setNameEdited] = useState(Boolean(status.persona));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // Set when the country and city seem to disagree; the save waits for an answer.
  const [placeQuestion, setPlaceQuestion] = useState<string | null>(null);

  const chooseAvatar = (id: string) => {
    setAvatarId(id);
    setErrors(({ avatar: _, ...rest }) => rest);
    const defaults = avatars.find((a) => a.id === id)?.persona_defaults ?? {};
    if (!nameEdited && defaults.display_name !== undefined) {
      setValues((v) => ({ ...v, display_name: defaults.display_name }));
    }
  };

  const setValue = (key: string, value: PersonaFieldValue) => {
    if (key === "display_name") setNameEdited(true);
    setValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
  };

  const setProfileValue = (key: string, value: ProfileFieldValue) => {
    setProfileValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const found: Record<string, string> = {};
    if (avatarId === undefined) found.avatar = "Please choose a picture, or choose no picture.";
    Object.assign(found, checkPersonaValues(schema.fields, values));
    Object.assign(found, checkProfileValues(profileSchema.fields, profileValues));

    setErrors(found);
    if (Object.keys(found).length) {
      setFormError("Please check the highlighted questions.");
      return;
    }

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
      if (fieldErrors) setErrors(fieldErrors);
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
      <h1>{schema.title}</h1>
      <p>{schema.introduction}</p>

      <form onSubmit={submit} noValidate>
        <fieldset className="setup-step" aria-describedby={errors.avatar ? "avatar-error" : undefined}>
          <legend>{catalog.title}</legend>
          <p className="hint">{catalog.instruction}</p>
          <div className="avatar-grid">
            {avatars.map((a) => {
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
                  <span className="choice-description">{a.description}</span>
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

        <PersonaFields fields={schema.fields} values={values} errors={errors} onChange={setValue} />

        <h2>{profileSchema.title}</h2>
        <p>{profileSchema.introduction}</p>
        <ProfileFields
          fields={profileSchema.fields}
          values={profileValues}
          errors={errors}
          onChange={setProfileValue}
        />

        {formError && (
          <p className="notice error" role="alert">
            {formError}
          </p>
        )}
        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? "Saving…" : "Save and start chatting"}
        </button>
      </form>
      <PlaceConfirm message={placeQuestion} busy={saving} onKeep={() => saveAll(true)} onFix={fixPlace} />
    </main>
  );
}
