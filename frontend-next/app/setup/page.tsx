"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { AppLoading } from "@/components/AppLoading";
import { checkPersonaValues, PersonaFields, personaValuesToSave } from "@/components/PersonaFields";
import { CitySuggestion } from "@/components/CitySuggestion";
import { focusCountryQuestion, PlaceConfirm, placeMismatchMessage } from "@/components/PlaceConfirm";
import { ProfileFields } from "@/components/ProfileFields";
import { GoogleLogo } from "@/components/GoogleLogo";
import { MenuIcon } from "@/components/MenuIcons";
import { PasswordAuth, type PasswordAuthKind } from "@/components/PasswordAuth";
import { useSignInFlow } from "@/hooks/useSignInFlow";
import { api, ApiError } from "@/lib/api";
import { mediaUrl } from "@/lib/media";
import { pageQueries } from "@/lib/pageQueries";
import { SIGN_IN_NOT_STARTED, startSignIn, WELCOME_ANSWERED_KEY } from "@/lib/signIn";
import { usePageRestore } from "@/hooks/usePageRestore";
import { SWITCH_ACCOUNT_PARAM } from "@/lib/signOut";
import { checkProfileValues, initialProfileValues, profileValuesToSave } from "@/lib/profile";
import { keys } from "@/lib/queryKeys";
import { CHECK_IN_HREF } from "@/lib/appNav";
import type {
  AvatarCatalog,
  OnboardingStatus,
  PersonaFieldValue,
  PersonaSchema,
  ProfileFieldValue,
  ProfileSchema,
  SessionUser,
  UserProfile,
} from "@/lib/types";

const NO_PICTURE = "none";
// The chosen picture is marked by a class, not by CSS :has(): its radio is
// hidden, and phone browsers without :has() showed no choice at all.
const avatarChoiceClass = (checked: boolean) => `choice avatar-choice${checked ? " is-checked" : ""}`;
const STYLE_KEY = "speaking_style";
const NAME_KEY = "display_name";

type SetupData = {
  user?: SessionUser;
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
      const { user } = await api.session(); // /setup can be the first page a visitor opens
      const [status, schema, catalog, profileSchema, profile] = await Promise.all([
        api.onboarding(),
        api.personaSchema(),
        api.avatarCatalog(),
        api.profileSchema(),
        api.profile(),
      ]);
      return { user, status, schema, catalog, profileSchema, profile };
    },
    staleTime: Infinity,
    retry: 1,
  });
  const config = useQuery(pageQueries.authConfig);

  // The welcome: sign in, or start as a guest. Asked once; null until read.
  const [welcomeAnswered, setWelcomeAnswered] = useState<boolean | null>(null);
  useEffect(() => setWelcomeAnswered(readWelcomeAnswered()), []);
  const [signInNotice, setSignInNotice] = useState<{ text: string; error: boolean } | null>(null);
  // A returning user's account has finished setup: the effect below then
  // goes to /chat. A new account carries on here.
  const { flow, cancel } = useSignInFlow(
    ({ text, error, completed }) =>
      setSignInNotice({ text: completed ? "You are signed in. Now set up your assistant." : text, error }),
    // Only once this page's data (and so the guest session) has loaded: see the hook.
    { ready: setup.isSuccess },
  );

  useEffect(() => {
    if (setup.data?.status.completed) router.replace(CHECK_IN_HREF);
  }, [setup.data, router]);

  if (setup.isPending || config.isPending || welcomeAnswered === null) {
    return <AppLoading />;
  }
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

  const guest = setup.data.user?.account_type === "guest";
  if (guest && flow) return <SignInPending url={flow.url} onCancel={cancel} />;
  // Asked of every new visitor: a username and password needs no provider.
  if (guest && !welcomeAnswered) {
    return (
      <Welcome
        pictures={setup.data.catalog.avatars.filter((a) => a.enabled && a.thumbnail_url).slice(0, 3)}
        googleEnabled={Boolean(config.data?.account_login_enabled)}
        provider={config.data?.account_login_provider}
        notice={signInNotice}
        onDismissNotice={() => setSignInNotice(null)}
        onPasswordDone={async (kind) => {
          setSignInNotice({
            text:
              kind === "register"
                ? "Your account is ready. Now set up your assistant."
                : "You are logged in. Now set up your assistant.",
            error: false,
          });
          // Everything now belongs to the account: setup data, onboarding
          // (a returning account has finished setup and goes on to the app).
          await qc.invalidateQueries();
        }}
        onGuest={() => {
          // Only counted; setup goes on whether or not it reaches the server.
          api.welcomeEvent("guest").catch(() => {});
          writeWelcomeAnswered();
          setSignInNotice(null);
          setWelcomeAnswered(true);
        }}
      />
    );
  }

  return (
    // useSearchParams (the step) needs a Suspense boundary.
    <Suspense>
      <SetupForm
        notice={signInNotice}
        data={setup.data}
        onDone={(status) => {
          // The /chat gate caches onboarding; update it or it sends us straight back here.
          qc.setQueryData(keys.onboarding, status);
          // Setting up ends where every visit starts: the mood check-in.
          router.replace(CHECK_IN_HREF);
        }}
      />
    </Suspense>
  );
}

// Two pages: the assistant (/setup), then the user (/setup?step=you). The
// answers stay in this component across both, and everything is saved at the
// end, so a setup left halfway is never marked complete.
type Step = "assistant" | "you";
const STEPS: Step[] = ["assistant", "you"];
const STEP_TITLES: Record<Step, string> = { assistant: "Your assistant", you: "About you" };

// Set once a visitor chose "Start without signing in", so the welcome is not
// asked again (a reload, or setup left halfway). Cleared on sign-out.
const WELCOME_KEY = WELCOME_ANSWERED_KEY;

function readWelcomeAnswered() {
  try {
    return localStorage.getItem(WELCOME_KEY) === "1";
  } catch {
    return false;
  }
}

function writeWelcomeAnswered() {
  try {
    localStorage.setItem(WELCOME_KEY, "1");
  } catch {
    /* asked again next time; nothing is lost */
  }
}

// Set once the Welcome screen was counted as shown (backend/auth/report.py).
const WELCOME_COUNTED_KEY = "pb.welcomeCounted";

/** True the first time only. Without storage: false, so it is not counted twice. */
function claimOnce(key: string) {
  try {
    if (localStorage.getItem(key)) return false;
    localStorage.setItem(key, "1");
    return true;
  } catch {
    return false;
  }
}

/**
 * The first screen, laid out like most sites' sign-in: Log in, then under
 * "or" Google (when the server has it), then "New here? Create an account"
 * (components/PasswordAuth), and under it "Just trying it? Start without an
 * account".
 */
function Welcome({
  pictures,
  googleEnabled,
  provider,
  notice,
  onDismissNotice,
  onPasswordDone,
  onGuest,
}: {
  /** A few of the assistant's pictures, to show who they will talk to. */
  pictures: AvatarCatalog["avatars"];
  googleEnabled: boolean;
  provider?: string | null;
  notice: { text: string; error: boolean } | null;
  onDismissNotice: () => void;
  onPasswordDone: (kind: PasswordAuthKind) => Promise<void>;
  onGuest: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => heading.current?.focus(), []);
  // Back from Google's page: the button was left on "Starting…".
  usePageRestore(() => setBusy(false));
  // Counted once per browser, so a reload or a failed sign-in is not a new visitor.
  useEffect(() => {
    if (claimOnce(WELCOME_COUNTED_KEY)) api.welcomeEvent("shown").catch(() => {});
  }, []);

  const signIn = async (source: "welcome" | "account" = "welcome") => {
    setError(null);
    setBusy(true);
    try {
      await startSignIn("/setup", source);
    } catch {
      setError(SIGN_IN_NOT_STARTED);
      setBusy(false);
    }
  };

  // "Switch account" on Account signed out and came here: go
  // straight on to the provider's account picker. The flag is removed first,
  // so Back from the provider shows this screen instead of starting again.
  const switching = useRef(false);
  useEffect(() => {
    const url = new URL(window.location.href);
    if (switching.current || url.searchParams.get(SWITCH_ACCOUNT_PARAM) !== "1") return;
    switching.current = true;
    url.searchParams.delete(SWITCH_ACCOUNT_PARAM);
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
    signIn("account");
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, on arrival
  }, []);

  const shown = error ? { text: error, error: true } : notice;
  // A message about an earlier sign-in ("Sign-in was cancelled") goes once
  // the person moves on: Close, or starting to use the box below.
  const dismiss = () => {
    setError(null);
    onDismissNotice();
  };
  return (
    <main id="main" className="page setup welcome">
      <section className="welcome-hero">
        <div className="welcome-hero-top">
          {pictures.length > 0 && (
            <div className="welcome-pictures" aria-hidden="true">
              {pictures.map((a) => (
                // eslint-disable-next-line @next/next/no-img-element
                <img key={a.id} src={mediaUrl(a.thumbnail_url) ?? undefined} alt="" width={52} height={52} />
              ))}
            </div>
          )}
          <h1 ref={heading} tabIndex={-1}>
            Welcome
          </h1>
        </div>
        <p className="welcome-lead">An AI companion to talk to, any time.</p>
      </section>

      {shown && (
        <div className={shown.error ? "notice error welcome-notice" : "notice welcome-notice"}>
          <p role={shown.error ? "alert" : "status"}>{shown.text}</p>
          <button type="button" className="btn-link" onClick={dismiss}>
            Close
          </button>
        </div>
      )}

      <div className="auth-column" onFocusCapture={shown ? dismiss : undefined}>
        <PasswordAuth
          onDone={(kind) => onPasswordDone(kind)}
          alternatives={
            googleEnabled && (
              <button className="btn btn-with-icon auth-alternative" disabled={busy} onClick={() => signIn()}>
                {provider === "Google" ? <GoogleLogo /> : <MenuIcon name="account" />}
                {busy ? "Starting…" : `Continue with ${provider ?? "another account"}`}
              </button>
            )
          }
          // With "New here? Create an account": both are for those who
          // cannot log in, and logging in stays what the page leads to.
          footer={
            <p className="auth-switch">
              Just trying it?{" "}
              <button type="button" className="btn-link" disabled={busy} onClick={onGuest}>
                Start without an account
              </button>
            </p>
          }
        />
      </div>
    </main>
  );
}

/** Back from the provider while the sign-in finishes, or back before the end. */
function SignInPending({ url, onCancel }: { url: string; onCancel: () => void }) {
  return (
    <main id="main" className="page setup welcome">
      <h1>Welcome</h1>
      <div role="status">
        <p>Finishing sign-in… Please wait. This page updates by itself.</p>
        <p>
          Closed the sign-in page too early? <a href={url}>Continue signing in</a>
        </p>
      </div>
      <button className="btn" onClick={onCancel}>
        Cancel sign-in
      </button>
    </main>
  );
}

function SetupForm({
  data,
  notice,
  onDone,
}: {
  data: SetupData;
  notice: { text: string; error: boolean } | null;
  onDone: (s: OnboardingStatus) => void;
}) {
  const { status, schema, catalog, profileSchema } = data;
  const qc = useQueryClient();
  const router = useRouter();
  const step: Step = useSearchParams().get("step") === "you" ? "you" : "assistant";
  const heading = useRef<HTMLHeadingElement>(null);
  const avatars = catalog.avatars.filter((a) => a.enabled);
  const savedAvatarId =
    status.avatar?.source === "none" ? NO_PICTURE : status.avatar?.configuration?.catalog_avatar_id;

  const [avatarId, setAvatarId] = useState<string | undefined>(savedAvatarId);
  // The name starts empty: the schema's default ("Mei") is one picture's
  // name, and showed up even when no picture, or another one, was chosen.
  // A picture suggests its own name; otherwise the user types one.
  const [values, setValues] = useState<Record<string, PersonaFieldValue>>(() => ({
    ...schema.defaults,
    [NAME_KEY]: "",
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
    // No picture suggests no name, so a name suggested by an earlier picture is cleared.
    const defaults = { [NAME_KEY]: "", ...avatars.find((a) => a.id === id)?.persona_defaults };
    const suggested = Object.fromEntries(Object.entries(defaults).filter(([key]) => !edited.has(key)));
    setValues((v) => ({ ...v, ...suggested }));
  };

  // Question 1 is the speaking style; question 2 shows the pictures made for
  // it (their persona_defaults set that style). Pictures without a style, or
  // a catalog with none for this style, are always shown.
  const styleField = schema.fields.find((f) => f.key === STYLE_KEY);
  const otherFields = schema.fields.filter((f) => f.key !== STYLE_KEY);
  // "Who they are" ends with the name; every other answer is about replies.
  const nameField = otherFields.find((f) => f.key === NAME_KEY);
  const replyFields = otherFields.filter((f) => f.key !== NAME_KEY);
  const pictureStyle = (a: (typeof avatars)[number]) => a.persona_defaults?.[STYLE_KEY];
  const forStyle = avatars.filter((a) => pictureStyle(a) === undefined || pictureStyle(a) === values[STYLE_KEY]);
  const shownAvatars = styleField && forStyle.length ? forStyle : avatars;

  const setValue = (key: string, value: PersonaFieldValue) => {
    if (key === STYLE_KEY) {
      // A picture chosen for another style is no longer on screen: unchoose it.
      const picked = avatars.find((a) => a.id === avatarId);
      if (picked && pictureStyle(picked) !== undefined && pictureStyle(picked) !== value) {
        setAvatarId(undefined);
        // Its suggested name goes with it, unless the user typed the name.
        if (!edited.has(NAME_KEY)) setValues((v) => ({ ...v, [NAME_KEY]: "" }));
      }
    }
    setEdited((keys) => new Set(keys).add(key));
    setValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
  };

  const setProfileValue = (key: string, value: ProfileFieldValue) => {
    setProfileValues((v) => ({ ...v, [key]: value }));
    setErrors(({ [key]: _, ...rest }) => rest);
    // A city typed again: the old "Did you mean…?" no longer applies.
    if (key === "location") setCitySuggestion(null);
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

  // "Did you mean Bethlehem?" (components/CitySuggestion.tsx): shown before
  // setup finishes, which would otherwise leave the page straight away.
  const [citySuggestion, setCitySuggestion] = useState<{ typed: string; suggested: string } | null>(null);

  /** ``toSave``: the profile answers to save (the suggested city, when chosen).
      ``cityChecked``: the suggestion was answered, so setup goes on. */
  const saveAll = async (confirmPlace = false, toSave = profileValues, cityChecked = false) => {
    const persona = personaValuesToSave(schema.fields, values);

    setSaving(true);
    try {
      // The profile first: its 422 field errors can still be shown here.
      // (Persona and profile keys do not overlap, so one errors map serves both.)
      const profile = await api.saveProfile(profileValuesToSave(profileSchema.fields, toSave), {
        confirmPlace,
      });
      setPlaceQuestion(null);
      qc.setQueryData(keys.profile, profile);
      if (!cityChecked && profile.city_suggestion) {
        const typed = typeof profile.values.location === "string" ? profile.values.location : "";
        setCitySuggestion({ typed, suggested: profile.city_suggestion });
        setSaving(false);
        return;
      }
      setCitySuggestion(null);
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
      {notice && (
        <p className={notice.error ? "notice error" : "notice"} role={notice.error ? "alert" : "status"}>
          {notice.text}
        </p>
      )}
      <header className="setup-header">
        <ol className="setup-steps" aria-label="Setup steps">
          {STEPS.map((s, index) => {
            const current = s === step;
            const done = STEPS.indexOf(step) > index;
            return (
              <li
                key={s}
                className={current ? "current" : done ? "done" : undefined}
                aria-current={current ? "step" : undefined}
              >
                <span className="setup-step-pill">
                  <span className="setup-step-number" aria-hidden="true">
                    {done ? <MenuIcon name="check" /> : index + 1}
                  </span>
                  <span>
                    <span className="sr-only">
                      Step {index + 1} of {STEPS.length}
                      {done ? ", done" : ""}:{" "}
                    </span>
                    <span className="setup-step-label">{STEP_TITLES[s]}</span>
                  </span>
                </span>
              </li>
            );
          })}
        </ol>
        {/* The step's picture, larger than the boxes' icons: the smiling bubble
            for the assistant, the person for you. */}
        <div className="setup-title">
          <span className="setup-title-icon" aria-hidden="true">
            <MenuIcon name={step === "assistant" ? "assistant" : "profile"} />
          </span>
          <h1 ref={heading} tabIndex={-1}>
            {STEP_TITLES[step]}
          </h1>
        </div>
        {/* Where to change the answers later is news here, not on About you
            itself, which shows the same introduction (backend/main.py). */}
        <p>
          {step === "assistant"
            ? schema.introduction
            : `${profileSchema.introduction} You can change your answers any time in Settings, under About you.`}
        </p>
      </header>

      <form onSubmit={submit} noValidate>
        {step === "assistant" && (
          <>
            <section className="setup-card" aria-labelledby="setup-who">
              <div className="memory-group-title setup-card-head">
                {/* A name badge: the step heading above has the assistant's own icon. */}
                <span className="memory-group-icon" aria-hidden="true">
                  <MenuIcon name="badge" />
                </span>
                <div>
                  <h2 id="setup-who">Who they are</h2>
                  <p className="memory-group-sub">How they speak, their picture and their name.</p>
                </div>
              </div>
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
                    // The whole portrait, where it is large enough to show the
                    // person and the setting; the face crop (thumbnail) is for
                    // the small picture beside each reply.
                    const src = mediaUrl(a.portrait_url ?? a.thumbnail_url);
                    return (
                      <label key={a.id} className={avatarChoiceClass(avatarId === a.id)}>
                        <input
                          type="radio"
                          name="avatar"
                          value={a.id}
                          checked={avatarId === a.id}
                          onChange={() => chooseAvatar(a.id)}
                        />
                        <span className="avatar-frame">
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          {src && <img src={src} alt={a.alt_text} width={120} height={120} />}
                          <span className="avatar-check" aria-hidden="true">
                            <MenuIcon name="check" />
                          </span>
                        </span>
                        <span className="choice-label">{a.label}</span>
                      </label>
                    );
                  })}
                  {catalog.allow_no_avatar && (
                    <label className={avatarChoiceClass(avatarId === NO_PICTURE)}>
                      <input
                        type="radio"
                        name="avatar"
                        value={NO_PICTURE}
                        checked={avatarId === NO_PICTURE}
                        onChange={() => chooseAvatar(NO_PICTURE)}
                      />
                      <span className="avatar-frame">
                        <span className="avatar-none" aria-hidden="true">
                          —
                        </span>
                        <span className="avatar-check" aria-hidden="true">
                          <MenuIcon name="check" />
                        </span>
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

              {/* 3. Its name. */}
              {nameField && <PersonaFields fields={[nameField]} values={values} errors={errors} onChange={setValue} />}
            </section>

            {replyFields.length > 0 && (
              <section className="setup-card" aria-labelledby="setup-replies">
                <div className="memory-group-title setup-card-head">
                  <span className="memory-group-icon" aria-hidden="true">
                    <MenuIcon name="feedback" />
                  </span>
                  <div>
                    <h2 id="setup-replies">How they reply</h2>
                    <p className="memory-group-sub">How long their answers are, advice, and follow-up questions.</p>
                  </div>
                </div>
                <PersonaFields fields={replyFields} values={values} errors={errors} onChange={setValue} />
              </section>
            )}
          </>
        )}

        {step === "you" && (
          <section className="setup-card" aria-labelledby="setup-you">
            {/* A name badge, as on "Who they are": the step heading above has the person. */}
            <div className="memory-group-title setup-card-head">
              <span className="memory-group-icon" aria-hidden="true">
                <MenuIcon name="badge" />
              </span>
              <div>
                <h2 id="setup-you">Your details</h2>
                <p className="memory-group-sub">Your name, language, country and what you would like help with.</p>
              </div>
            </div>
            <ProfileFields
              fields={profileSchema.fields}
              values={profileValues}
              errors={errors}
              onChange={setProfileValue}
            />
          </section>
        )}

        {citySuggestion && (
          <CitySuggestion
            typed={citySuggestion.typed}
            suggested={citySuggestion.suggested}
            busy={saving}
            onUse={() => {
              const fixed = { ...profileValues, location: citySuggestion.suggested };
              setProfileValue("location", citySuggestion.suggested);
              saveAll(false, fixed, true);
            }}
            onKeep={() => saveAll(false, profileValues, true)}
            keepLabel={`Keep “${citySuggestion.typed}” and start`}
          />
        )}
        {formError && (
          <p className="notice error" role="alert">
            {formError}
          </p>
        )}
        <div className="setup-actions">
          {step === "you" && (
            <button type="button" className="btn btn-with-icon" disabled={saving} onClick={() => goTo("assistant")}>
              <MenuIcon name="back" />
              Back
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
