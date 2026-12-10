"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, Suspense, useEffect, useRef, useState } from "react";
import { LiveAnnouncer } from "@/components/LiveAnnouncer";
import { LoadingLine } from "@/components/LoadingLine";
import { MenuIcon } from "@/components/MenuIcons";
import { ReportProblem } from "@/components/ReportProblem";
import { WellbeingTabs } from "@/components/WellbeingTabs";
import { scrollBehavior } from "@/hooks/useReducedMotion";
import { api } from "@/lib/api";
import { pageQueries } from "@/lib/pageQueries";
import { keys } from "@/lib/queryKeys";
import type { Questionnaire, QuestionnaireResult } from "@/lib/types";
import {
  answeredDay,
  dueLine,
  lookOf,
  meterBands,
  meterPosition,
  questionCount,
  questionnaireMeta,
  shortDay,
  shownQuestionnaires,
  WELLBEING_HREF,
} from "@/lib/wellbeing";

// A moment to see the chosen answer before the next question comes.
const ADVANCE_MS = 350;

/**
 * Short, optional questionnaires about stress, worry, loneliness and (for
 * caregivers) their own needs. Opened from the Wellbeing tile, or from the
 * New conversation screen's card when one is suggested; never asked for in a
 * conversation. One question at a time, and a result that says what the
 * answers suggest and, when they suggest strain, where support is
 * (CareMirror, Shi et al. 2026, §7.3.1–7.3.2).
 */
function Wellbeing() {
  const qc = useQueryClient();
  const router = useRouter();
  const startId = useSearchParams().get("start");
  const overview = useQuery(pageQueries.wellbeing);
  const [taking, setTaking] = useState<Questionnaire | null>(null);
  const [result, setResult] = useState<{ questionnaire: Questionnaire; result: QuestionnaireResult } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  // Whose past results are open: one at a time, in a panel under the cards.
  const [historyFor, setHistoryFor] = useState<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const resultHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), []);
  useEffect(() => {
    if (result) resultHeading.current?.focus();
  }, [result]);

  const start = (q: Questionnaire) => {
    setResult(null);
    setNotice(null);
    // Closed, not left open for afterwards: a panel open from before ("Answer
    // again" under it) came back with the result and scrolled the page down
    // to itself, away from the result at the top.
    setHistoryFor(null);
    setTaking(q);
  };

  // "Start" on the New conversation screen's card: open that one straight away, once.
  useEffect(() => {
    if (!startId || !overview.data) return;
    const q = overview.data.questionnaires.find((x) => x.id === startId);
    if (q) start(q);
    router.replace(WELLBEING_HREF);
  }, [startId, overview.data, router]);

  const finished = async (q: Questionnaire, saved: QuestionnaireResult) => {
    setResult({ questionnaire: q, result: saved });
    setTaking(null);
    setAnnouncement("Your answers are saved.");
    await qc.invalidateQueries({ queryKey: keys.wellbeing });
  };

  const remove = async (q: Questionnaire, entry: QuestionnaireResult) => {
    setNotice(null);
    try {
      await api.deleteQuestionnaireResult(entry.id);
      qc.setQueryData<QuestionnaireResult[]>(keys.questionnaireHistory(q.id), (d) => d?.filter((e) => e.id !== entry.id));
      if (result?.result.id === entry.id) setResult(null);
      setAnnouncement("Deleted that result.");
      await qc.invalidateQueries({ queryKey: keys.wellbeing, exact: true });
    } catch {
      setNotice("We could not delete that result. Please try again.");
    }
  };

  const followUp = result?.result.follow_up
    ? overview.data?.questionnaires.find((q) => q.id === result.result.follow_up)
    : undefined;
  const shown = overview.data ? shownQuestionnaires(overview.data.questionnaires) : [];
  const suggested = shown.filter((q) => q.due);

  return (
    <>
      {/* The tabs are the band (as Chat's): the heading, the menu item's
          name, is for screen readers and where focus lands. */}
      <header className="panel-header section-band">
        <h2 ref={heading} tabIndex={-1} className="sr-only">
          Check-in
        </h2>
        <WellbeingTabs current="check-ins" />
      </header>
      <LiveAnnouncer message={announcement} />

      {notice && (
        <p className="notice error" role="alert">
          {notice} <ReportProblem area="memories" />
        </p>
      )}

      <div className="messages wellbeing-page">

        {taking ? (
          <Stepper
            key={taking.id}
            questionnaire={taking}
            onCancel={() => setTaking(null)}
            onDone={(saved) => finished(taking, saved)}
            onError={() => setNotice("We could not save your answers. Please try again.")}
          />
        ) : (
          <>
            {result ? (
              <ResultCard
                questionnaire={result.questionnaire}
                result={result.result}
                headingRef={resultHeading}
                followUp={followUp}
                onFollowUp={(q) => start(q)}
                onClose={() => setResult(null)}
              />
            ) : (
              <section className="wellbeing-hero" aria-labelledby="wellbeing-hero-title">
                <span className="wellbeing-hero-icon" aria-hidden="true">
                  <MenuIcon name="wellbeing" />
                </span>
                <div>
                  <h3 id="wellbeing-hero-title">How are you, really?</h3>
                  <p>
                    A minute or two of questions about how you’ve been. Answer whenever you like; skip any time.
                  </p>
                  <p className="wellbeing-private">
                    <MenuIcon name="account" /> Only you can see your answers. They are not a diagnosis.
                  </p>
                  {overview.data && (
                    <p className="wellbeing-hero-status">
                      {suggested.length > 0
                        ? `${suggested.length} questionnaire${suggested.length === 1 ? "" : "s"} suggested for you now.`
                        : "You’re up to date. Come back whenever you like."}
                    </p>
                  )}
                </div>
              </section>
            )}

            {overview.isPending && <LoadingLine className="empty">Loading questionnaires…</LoadingLine>}
            {overview.isError && (
              <div className="empty" role="alert">
                <p>
                  We could not load the check-ins. <ReportProblem area="memories" />
                </p>
                <button className="btn btn-primary" onClick={() => overview.refetch()}>
                  Try again
                </button>
              </div>
            )}

            {shown.length > 0 && (
              // Past results come right after their card, a full row wide:
              // the grid fills the rest of the card's row first (dense), so
              // the other cards keep their place instead of stretching. On a
              // phone the panel is straight under its card.
              <div className="wellbeing-grid">
                {shown.map((q) => (
                  <Fragment key={q.id}>
                    <QuestionnaireCard
                      questionnaire={q}
                      onStart={() => start(q)}
                      historyOpen={historyFor === q.id}
                      onToggleHistory={() => setHistoryFor((open) => (open === q.id ? null : q.id))}
                    />
                    {historyFor === q.id && <PastResults questionnaire={q} onDelete={remove} />}
                  </Fragment>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </>
  );
}

export default function WellbeingPage() {
  return (
    <Suspense>
      <Wellbeing />
    </Suspense>
  );
}

/** One question at a time: tap an answer and the next one comes; Back to change one. */
function Stepper({
  questionnaire: q,
  onCancel,
  onDone,
  onError,
}: {
  questionnaire: Questionnaire;
  onCancel: () => void;
  onDone: (saved: QuestionnaireResult) => void;
  onError: () => void;
}) {
  const items = q.sections.flatMap((s) => s.items.map((item) => ({ item, prompt: s.prompt })));
  const [answers, setAnswers] = useState<(number | null)[]>(() => items.map(() => null));
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const question = useRef<HTMLHeadingElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const look = lookOf(q.id);
  const last = step === items.length - 1;
  const current = items[step];
  // Show the section's prompt where it starts (R-CWBS has two).
  const newPrompt = step === 0 || items[step - 1].prompt !== current.prompt;

  useEffect(() => question.current?.focus(), [step]);
  useEffect(() => () => clearTimeout(timer.current), []);

  const choose = (value: number) => {
    setAnswers((a) => a.map((v, i) => (i === step ? value : v)));
    clearTimeout(timer.current);
    if (!last) timer.current = setTimeout(() => setStep((s) => s + 1), ADVANCE_MS);
  };

  const submit = async () => {
    if (answers.some((a) => a === null)) return;
    setBusy(true);
    try {
      onDone(await api.answerQuestionnaire(q.id, answers as number[]));
    } catch {
      onError();
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className={`wellbeing-stepper wellbeing-accent-${look.accent}`} aria-labelledby="wellbeing-question">
      <div className="wellbeing-stepper-head">
        <span className="wellbeing-emoji" aria-hidden="true">
          {look.emoji}
        </span>
        <p className="wellbeing-stepper-title">{q.title}</p>
        <button type="button" className="btn wellbeing-close" onClick={onCancel} disabled={busy}>
          Not now
        </button>
      </div>
      <div
        className="wellbeing-progress"
        role="progressbar"
        aria-label="Progress"
        aria-valuemin={1}
        aria-valuemax={items.length}
        aria-valuenow={step + 1}
        aria-valuetext={`Question ${step + 1} of ${items.length}`}
      >
        <span style={{ width: `${((step + (answers[step] !== null ? 1 : 0)) / items.length) * 100}%` }} />
      </div>
      <p className="wellbeing-step-count">
        Question {step + 1} of {items.length}
      </p>
      {newPrompt && <p className="wellbeing-prompt">{current.prompt}</p>}
      <h3 id="wellbeing-question" ref={question} tabIndex={-1} className="wellbeing-question-text">
        {current.item}
      </h3>
      <div className="wellbeing-answers" role="group" aria-labelledby="wellbeing-question">
        {q.options.map((option) => (
          <button
            key={option.value}
            type="button"
            className="wellbeing-answer"
            aria-pressed={answers[step] === option.value}
            disabled={busy}
            onClick={() => choose(option.value)}
          >
            <span className="wellbeing-answer-dot" aria-hidden="true" />
            {option.label}
          </button>
        ))}
      </div>
      <div className="actions wellbeing-stepper-nav">
        {step > 0 && (
          <button type="button" className="btn btn-with-icon" disabled={busy} onClick={() => setStep((s) => s - 1)}>
            <MenuIcon name="back" />
            Back
          </button>
        )}
        {!last && answers[step] !== null && (
          <button type="button" className="btn btn-with-icon" onClick={() => setStep((s) => s + 1)}>
            Next
            <MenuIcon name="forward" />
          </button>
        )}
        {last && (
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy || answers.some((a) => a === null)}
            onClick={submit}
          >
            {busy ? "Saving…" : "See my result"}
          </button>
        )}
      </div>
      <p className="wellbeing-source">Source: {q.citation}</p>
    </section>
  );
}

/** Where the total sits among the bands: coloured segments and a marker. */
function ScoreMeter({ questionnaire: q, result }: { questionnaire: Questionnaire; result: QuestionnaireResult }) {
  const bands = meterBands(q);
  if (bands.length === 0) return null;
  return (
    <div className="wellbeing-meter" role="img" aria-label={`Result: ${result.name}`}>
      <div className="wellbeing-meter-bar">
        {bands.map((b) => (
          <span
            key={b.key}
            className={`wellbeing-meter-band tone-${b.tone}${b.key === result.band ? " is-current" : ""}`}
            style={{ width: `${b.width}%` }}
          />
        ))}
        <span className="wellbeing-meter-marker" style={{ left: `${meterPosition(q, result.total)}%` }} />
      </div>
      <div className="wellbeing-meter-labels" aria-hidden="true">
        {bands.map((b) => (
          <span key={b.key} style={{ width: `${b.width}%` }} className={b.key === result.band ? "is-current" : ""}>
            {b.label}
          </span>
        ))}
      </div>
    </div>
  );
}

function ResultCard({
  questionnaire: q,
  result,
  headingRef,
  followUp,
  onFollowUp,
  onClose,
}: {
  questionnaire: Questionnaire;
  result: QuestionnaireResult;
  headingRef: React.RefObject<HTMLHeadingElement | null>;
  followUp?: Questionnaire;
  onFollowUp: (q: Questionnaire) => void;
  onClose: () => void;
}) {
  const look = lookOf(q.id);
  return (
    <section className={`wellbeing-result tone-${result.tone}`} aria-labelledby="wellbeing-result-title">
      <p className="wellbeing-result-eyebrow">
        <span aria-hidden="true">{look.emoji}</span> {q.title} · your result
      </p>
      <h3 id="wellbeing-result-title" ref={headingRef} tabIndex={-1}>
        {result.name}
      </h3>
      <ScoreMeter questionnaire={q} result={result} />
      <p>{result.summary}</p>
      {result.highlights.length > 0 && (
        <>
          <p>Needs that may be going unmet:</p>
          <ul className="wellbeing-chips">
            {result.highlights.map((h) => (
              <li key={h}>{h}</li>
            ))}
          </ul>
        </>
      )}
      {result.support && <SupportNote />}
      <div className="actions">
        {followUp && (
          <button type="button" className="btn btn-primary" onClick={() => onFollowUp(followUp)}>
            {questionCount(followUp)} more questions about worry
          </button>
        )}
        <button type="button" className="btn" onClick={onClose}>
          Done
        </button>
      </div>
      {followUp && <p className="wellbeing-source">The extra questions can give a fuller picture, if you’d like.</p>}
    </section>
  );
}

/** Where to turn when the answers suggest strain: a next step, never a verdict. */
function SupportNote() {
  return (
    <div className="wellbeing-support" role="note">
      <p className="wellbeing-support-title">You don’t have to manage this alone</p>
      <ul>
        <li>Talk it over with your doctor, or someone you trust</li>
        <li>
          <Link href="/chat/groups">Find a group</Link> of people in a similar situation
        </li>
        <li>If you care for someone, ask about respite care so you can take a break</li>
      </ul>
      <p>If you ever feel you might harm yourself, contact emergency services or a crisis line right away.</p>
    </div>
  );
}

function QuestionnaireCard({
  questionnaire: q,
  onStart,
  historyOpen,
  onToggleHistory,
}: {
  questionnaire: Questionnaire;
  onStart: () => void;
  historyOpen: boolean;
  onToggleHistory: () => void;
}) {
  const look = lookOf(q.id);
  const status = dueLine(q);

  return (
    <section className={`wellbeing-card wellbeing-accent-${look.accent}`} aria-labelledby={`wellbeing-${q.id}`}>
      <div className="wellbeing-card-head">
        <span className="wellbeing-emoji" aria-hidden="true">
          {look.emoji}
        </span>
        <div>
          <h3 id={`wellbeing-${q.id}`}>{q.title}</h3>
          <p className="wellbeing-card-meta">{questionnaireMeta(q)}</p>
        </div>
      </div>
      <p className="wellbeing-card-about">{q.about}</p>
      {q.follow_up_only && q.due && (
        <p className="wellbeing-card-about">Suggested because your last stress and mood answers showed some worry.</p>
      )}
      {status && <p className={`wellbeing-status${q.due ? " is-due" : ""}`}>{status}</p>}
      {q.last && (
        <p className="wellbeing-last">
          <span className="wellbeing-last-when">Last time, {shortDay(q.last.created_at)}</span>
          <span className={`wellbeing-chip tone-${q.last.tone}`}>{q.last.name}</span>
        </p>
      )}
      <div className="actions wellbeing-card-actions">
        <button type="button" className={q.due ? "btn btn-primary" : "btn"} onClick={onStart}>
          {q.last ? "Answer again" : "Start"}
        </button>
        {q.last && (
          <button
            type="button"
            className="btn"
            aria-expanded={historyOpen}
            aria-controls={`wellbeing-history-${q.id}`}
            onClick={onToggleHistory}
          >
            {historyOpen ? "Hide past results" : "Past results"}
          </button>
        )}
      </div>
    </section>
  );
}

/** A questionnaire's past results, in a panel of their own under the cards. */
function PastResults({
  questionnaire: q,
  onDelete,
}: {
  questionnaire: Questionnaire;
  onDelete: (q: Questionnaire, entry: QuestionnaireResult) => void;
}) {
  const history = useQuery({
    queryKey: keys.questionnaireHistory(q.id),
    queryFn: () => api.questionnaireHistory(q.id),
  });
  const look = lookOf(q.id);
  const panel = useRef<HTMLElement>(null);
  // The row asking "Delete this result?": one at a time.
  const [confirming, setConfirming] = useState<string | null>(null);
  // Opened below the cards, it can start off the bottom of a laptop screen,
  // so "Past results" seemed to do nothing. Scrolled into view just enough
  // (the card stays on screen when it fits), once, when the results are in:
  // a second smooth scroll started while the first ran stopped both short.
  // Focus stays on the button, so "Hide" is one key away.
  useEffect(() => {
    if (history.isPending) return;
    panel.current?.scrollIntoView({ block: "nearest", behavior: scrollBehavior() });
  }, [history.isPending]);
  return (
    <section
      ref={panel}
      id={`wellbeing-history-${q.id}`}
      className={`wellbeing-history-panel wellbeing-accent-${look.accent}`}
      aria-labelledby={`wellbeing-history-title-${q.id}`}
    >
      <h3 id={`wellbeing-history-title-${q.id}`}>{q.title} · past results</h3>
      {history.isPending && <LoadingLine>Loading past results…</LoadingLine>}
      {history.isError && <p role="alert">We could not load past results.</p>}
      {history.data && history.data.length === 0 && <p>No past results.</p>}
      {history.data && history.data.length > 0 && (
        <ul className="wellbeing-history-list">
          {history.data.map((entry) => (
            <PastResultRow
              key={entry.id}
              entry={entry}
              confirming={confirming === entry.id}
              onAsk={() => setConfirming(entry.id)}
              onKeep={() => setConfirming(null)}
              onDelete={() => {
                setConfirming(null);
                onDelete(q, entry);
              }}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

/**
 * One past result. Delete asks first, in the row, as Reminders does: a result
 * cannot be brought back, and it sets when the questionnaire is next
 * suggested (and whether Worry is). "Keep it" has focus, so an accidental
 * Enter keeps the result; afterwards focus returns to Delete.
 */
function PastResultRow({
  entry,
  confirming,
  onAsk,
  onKeep,
  onDelete,
}: {
  entry: QuestionnaireResult;
  confirming: boolean;
  onAsk: () => void;
  onKeep: () => void;
  onDelete: () => void;
}) {
  const deleteButton = useRef<HTMLButtonElement>(null);
  const asked = useRef(false);
  useEffect(() => {
    if (confirming) asked.current = true;
    else if (asked.current) {
      asked.current = false;
      deleteButton.current?.focus();
    }
  }, [confirming]);
  const day = answeredDay(entry.created_at);
  return (
    <li>
      <span className="wellbeing-history-day">{shortDay(entry.created_at)}</span>
      <span className={`wellbeing-chip tone-${entry.tone}`}>{entry.name}</span>
      {confirming ? (
        <div className="wellbeing-delete-confirm" role="group" aria-label={`Delete the result from ${day}?`}>
          <span>Delete this result? This can’t be undone.</span>
          <button type="button" className="btn btn-danger" onClick={onDelete}>
            Yes, delete
          </button>
          <button type="button" className="btn" onClick={onKeep} autoFocus>
            Keep it
          </button>
        </div>
      ) : (
        // A link-style button: rarely wanted, so it does not compete with "Answer again".
        <button
          ref={deleteButton}
          type="button"
          className="btn-link wellbeing-delete"
          aria-label={`Delete the result from ${day}`}
          onClick={onAsk}
        >
          Delete
        </button>
      )}
    </li>
  );
}
