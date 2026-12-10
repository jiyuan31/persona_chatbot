"use client";

import { useId, useRef, useState, type ReactNode } from "react";
import { MenuIcon } from "@/components/MenuIcons";
import { api, ApiError, SessionReplacedError } from "@/lib/api";
import type { SessionUser } from "@/lib/types";

export type PasswordAuthKind = "register" | "login";

/**
 * One box, as on most sites: Log in first, then (under "or") the other
 * ways in, such as Google, and at the bottom "New here? Create an account",
 * which turns the same box into the sign-up form (and back). After either
 * one the browser is signed in: the cookie is set by app/api/auth/register
 * or app/api/auth/password-login.
 */
export function PasswordAuth({
  onDone,
  headingLevel = 2,
  alternatives,
  footer,
}: {
  onDone: (kind: PasswordAuthKind, user: SessionUser) => void | Promise<void>;
  /** 2 on the Welcome screen (under its h1), 4 on Account (under its box's h3). */
  headingLevel?: 2 | 3 | 4;
  /** Shown under "or", below the button: e.g. Continue with Google. */
  alternatives?: ReactNode;
  /** Last in the box, under "New here? Create an account": e.g. trying it
      without an account. */
  footer?: ReactNode;
}) {
  const [kind, setKind] = useState<PasswordAuthKind>("login");
  const text = TEXT[kind];
  const base = useId();
  const id = (part: string) => `${base}-${part}`;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const usernameInput = useRef<HTMLInputElement>(null);
  const passwordInput = useRef<HTMLInputElement>(null);
  const Heading = (["h2", "h3", "h4"] as const)[headingLevel - 2];

  // The other form, in the same box. The username carries over (it is
  // often typed before noticing); the password does not.
  const switchTo = (next: PasswordAuthKind) => {
    setKind(next);
    setPassword("");
    setErrors({});
    setFormError(null);
    setTimeout(() => heading.current?.focus(), 0);
  };

  const showErrors = (found: Record<string, string>) => {
    setErrors(found);
    if (found.username) usernameInput.current?.focus();
    else if (found.password) passwordInput.current?.focus();
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    const found: Record<string, string> = {};
    if (!username.trim()) found.username = kind === "register" ? "Please choose a username." : "Please enter your username.";
    if (!password) found.password = kind === "register" ? "Please choose a password." : "Please enter your password.";
    showErrors(found);
    if (Object.keys(found).length) return;

    setBusy(true);
    try {
      const { user } =
        kind === "register" ? await api.register(username, password) : await api.passwordLogin(username, password);
      await onDone(kind, user);
    } catch (err) {
      const problem = problemText(err);
      if (problem.fields) showErrors(problem.fields);
      if (problem.form) setFormError(problem.form);
      setBusy(false);
    }
  };

  const describedBy = (field: "username" | "password", hint?: string) =>
    [hint ? id(`${field}-hint`) : null, errors[field] ? id(`${field}-error`) : null].filter(Boolean).join(" ") ||
    undefined;

  return (
    <section className={`auth-card auth-card-${kind}`} aria-labelledby={id("title")}>
      {/* The icon inside the heading, centred on its line. */}
      <div className="auth-card-head">
        <Heading id={id("title")} ref={heading} tabIndex={-1}>
          <MenuIcon name={kind === "register" ? "profile" : "account"} />
          {text.title}
        </Heading>
        {text.sub && <p className="memory-group-sub">{text.sub}</p>}
      </div>
      <form onSubmit={submit} noValidate>
        <div className="auth-field">
          <label htmlFor={id("username")} className="question">
            Username
          </label>
          {text.usernameHint && (
            <p id={id("username-hint")} className="hint">
              {text.usernameHint}
            </p>
          )}
          <input
            ref={usernameInput}
            id={id("username")}
            className="text-input"
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={30}
            value={username}
            aria-invalid={Boolean(errors.username)}
            aria-describedby={describedBy("username", text.usernameHint)}
            onChange={(e) => {
              setUsername(e.target.value);
              setErrors(({ username: _, ...rest }) => rest);
            }}
          />
          {errors.username && (
            <p id={id("username-error")} className="field-error">
              {errors.username}
            </p>
          )}
        </div>
        <div className="auth-field">
          <label htmlFor={id("password")} className="question">
            Password
          </label>
          {text.passwordHint && (
            <p id={id("password-hint")} className="hint">
              {text.passwordHint}
            </p>
          )}
          <input
            ref={passwordInput}
            id={id("password")}
            className="text-input"
            name="password"
            type={showPassword ? "text" : "password"}
            autoComplete={kind === "register" ? "new-password" : "current-password"}
            maxLength={128}
            value={password}
            aria-invalid={Boolean(errors.password)}
            aria-describedby={describedBy("password", text.passwordHint)}
            onChange={(e) => {
              setPassword(e.target.value);
              setErrors(({ password: _, ...rest }) => rest);
            }}
          />
          {errors.password && (
            <p id={id("password-error")} className="field-error">
              {errors.password}
            </p>
          )}
          <label className="auth-show-password">
            <input type="checkbox" checked={showPassword} onChange={(e) => setShowPassword(e.target.checked)} />
            Show password
          </label>
        </div>
        {formError && (
          <p className="notice error" role="alert">
            {formError}
          </p>
        )}
        <button type="submit" className="btn btn-primary auth-submit" disabled={busy}>
          {busy ? text.busy : text.button}
        </button>
      </form>

      {alternatives && (
        <>
          <p className="auth-or">
            <span>or</span>
          </p>
          <div className="auth-alternatives">{alternatives}</div>
        </>
      )}

      <p className="auth-switch">
        {text.switchQuestion}{" "}
        <button
          type="button"
          className="btn-link"
          disabled={busy}
          onClick={() => switchTo(kind === "login" ? "register" : "login")}
        >
          {text.switchAction}
        </button>
      </p>
      {footer}
    </section>
  );
}

const TEXT: Record<
  PasswordAuthKind,
  {
    title: string;
    sub?: string;
    button: string;
    busy: string;
    usernameHint?: string;
    passwordHint?: string;
    switchQuestion: string;
    switchAction: string;
  }
> = {
  // "Sign in", as everywhere else (the menu's account corner, "Sign in with
  // Google", "Sign out"): "Log in" beside them read as a different thing.
  login: {
    title: "Sign in",
    button: "Sign in",
    busy: "Signing in…",
    switchQuestion: "New here?",
    switchAction: "Create an account",
  },
  register: {
    title: "Create an account",
    sub: "Choose a username and a password. Use them to sign in next time, on any device.",
    button: "Create account",
    busy: "Creating your account…",
    usernameHint: "At least 3 letters or numbers, for example Mary Smith.",
    passwordHint: "At least 8 characters. Keep it somewhere safe: it cannot be reset.",
    switchQuestion: "Already have an account?",
    switchAction: "Sign in",
  },
};

function problemText(err: unknown): { fields?: Record<string, string>; form?: string } {
  if (err instanceof SessionReplacedError) return { form: "Something went wrong. Please try again." };
  if (err instanceof ApiError) {
    const fields = (err.detail as { errors?: Record<string, string> } | undefined)?.errors;
    if (fields) return { fields };
    if (err.status === 429) return { form: "Too many tries. Please wait a minute, then try again." };
    if (err.code === "LOGIN_FAILED" && err.message) return { form: err.message };
  }
  return { form: "We could not reach the app. Please check your connection and try again." };
}
