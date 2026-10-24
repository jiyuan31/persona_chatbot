"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { ProfileFields } from "@/components/ProfileFields";
import { api, ApiError } from "@/lib/api";
import { checkProfileValues, initialProfileValues, profileValuesToSave } from "@/lib/profile";
import { keys } from "@/lib/queryKeys";
import type { ProfileFieldValue, ProfileSchema, UserProfile } from "@/lib/types";

/** "About you": who the support is for, language, country and so on (/users/me/profile). */
export default function ProfilePage() {
  const heading = useRef<HTMLHeadingElement>(null);
  const schema = useQuery({ queryKey: keys.profileSchema, queryFn: api.profileSchema, staleTime: Infinity });
  const profile = useQuery({ queryKey: keys.profile, queryFn: api.profile, staleTime: 5 * 60_000 });

  useEffect(() => heading.current?.focus(), []);

  return (
    <>
      <header className="panel-header">
        <Link className="btn back-link" href="/chat">
          ← Conversations
        </Link>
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

  const setValue = (key: string, value: ProfileFieldValue) => {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const found = checkProfileValues(schema.fields, values);
    setErrors(found);
    if (Object.keys(found).length) {
      setFormError("Please check the highlighted questions.");
      return;
    }
    setSaving(true);
    try {
      const saved = await api.saveProfile(profileValuesToSave(schema.fields, values));
      qc.setQueryData(keys.profile, saved);
      setValues(initialProfileValues(schema, saved.values));
      setAnnouncement("Your answers were saved.");
    } catch (err) {
      const fieldErrors = ((err as ApiError).detail as { errors?: Record<string, string> } | undefined)?.errors;
      if (fieldErrors) setErrors(fieldErrors);
      setFormError(
        fieldErrors ? "Please check the highlighted questions." : "We could not save your answers. Please try again.",
      );
    } finally {
      setSaving(false);
    }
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
    </form>
  );
}
