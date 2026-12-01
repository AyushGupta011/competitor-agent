"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { NavShell } from "@/components/NavShell";
import { AlertBanner, Button, INPUT_CLASS, PageHeader, StatusTag } from "@/components/ui";
import { api, Company, InterviewState, InterviewTurn } from "@/lib/api";

export default function InterviewPage() {
  const params = useParams<{ id: string }>();
  const companyId = params.id;

  const [company, setCompany] = useState<Company | null>(null);
  const [state, setState] = useState<InterviewState | null>(null);
  const [answerText, setAnswerText] = useState("");
  const [editingTurnId, setEditingTurnId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [profile, interview] = await Promise.all([
        api.getProfile(companyId),
        api.getInterview(companyId),
      ]);
      setCompany(profile.company);
      setState(interview);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load interview");
    }
  }, [companyId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleNextQuestion() {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.nextInterviewQuestion(companyId);
      setState(updated);
      setAnswerText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate question");
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmitAnswer(turn: InterviewTurn, skip: boolean) {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.answerInterviewTurn(companyId, turn.id, {
        answer: skip ? null : answerText,
        skip,
      });
      setState(updated);
      setAnswerText("");
      if (!updated.completed && !updated.pending_turn) {
        const nextState = await api.nextInterviewQuestion(companyId);
        setState(nextState);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit answer");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveEdit(turnId: string) {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.editInterviewTurn(companyId, turnId, {
        answer: editText,
        skip: false,
      });
      setState(updated);
      setEditingTurnId(null);
      setEditText("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update answer");
    } finally {
      setBusy(false);
    }
  }

  const completedTurns = state?.turns.filter((t) => t.id !== state.pending_turn?.id) ?? [];

  return (
    <NavShell companyId={companyId} companyName={company?.name}>
      <div className="space-y-8">
        <PageHeader
          eyebrow="02 / Adaptive Interview"
          title="10-Question Discovery Desk"
          description={`Questions are generated one turn at a time from ${company?.name || "the company"}'s profile and prior responses. Confidential questions can be skipped, and every answer stays editable.`}
          actions={
            state && (
              <div className="border border-[#ded9ce] bg-white px-4 py-2 font-mono text-xs">
                <div className="flex items-center gap-3">
                  <span className="tabular-nums font-semibold text-[#0f4c3a]">
                    {state.answered_count + state.skipped_count} / {state.total_target}
                  </span>
                  <span className="text-[#847e74]">
                    {state.answered_count} answered, {state.skipped_count} skipped
                  </span>
                </div>
                <div className="mt-2 flex gap-1">
                  {Array.from({ length: state.total_target }).map((_, i) => {
                    const turn = state.turns[i];
                    const bg = !turn
                      ? "bg-[#e6e1d6]"
                      : turn.skipped
                        ? "bg-[#d97706]"
                        : turn.answer
                          ? "bg-[#0f4c3a]"
                          : "bg-[#1e40af]";
                    return <span key={i} className={`h-1.5 w-4 ${bg}`} />;
                  })}
                </div>
              </div>
            )
          }
        />

        {error && <AlertBanner tone="danger">{error}</AlertBanner>}

        {state && !state.completed && !state.pending_turn && (
          <section className="border border-[#ded9ce] bg-white p-6">
            <div className="font-mono text-xs uppercase tracking-wider text-[#847e74]">
              Ready for Turn {state.turns.length + 1} of {state.total_target}
            </div>
            <p className="mt-1.5 text-sm text-[#57534e]">
              Generate the next tailored question based on research facts and prior answers.
            </p>
            <Button
              type="button"
              disabled={busy}
              onClick={() => void handleNextQuestion()}
              className="mt-4"
            >
              {busy ? "Generating question..." : `Ask Question ${state.turns.length + 1}`}
            </Button>
          </section>
        )}

        {state?.pending_turn && (
          <section className="border border-[#c7c0b1] border-l-4 border-l-[#0f4c3a] bg-white p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-xs uppercase tracking-wider text-[#0f4c3a]">
                Question {String(state.pending_turn.turn_number).padStart(2, "0")} of{" "}
                {state.total_target}
              </span>
              {state.pending_turn.follow_up_of && (
                <StatusTag tone="link">Follow-up question</StatusTag>
              )}
            </div>
            <h2 className="mt-3 font-serif text-2xl font-medium leading-snug text-[#141413]">
              {state.pending_turn.question}
            </h2>
            {state.pending_turn.rationale && (
              <p className="mt-2 text-xs leading-relaxed text-[#57534e]">
                <strong className="font-mono uppercase tracking-wider text-[#847e74]">
                  Why asking:{" "}
                </strong>
                {state.pending_turn.rationale}
              </p>
            )}
            <textarea
              value={answerText}
              onChange={(e) => setAnswerText(e.target.value)}
              rows={4}
              placeholder="Write the founder / strategy response..."
              className={`${INPUT_CLASS} mt-4`}
            />
            <div className="mt-4 flex flex-wrap gap-3">
              <Button
                type="button"
                disabled={busy || !answerText.trim()}
                onClick={() => void handleSubmitAnswer(state.pending_turn!, false)}
              >
                {busy ? "Submitting..." : "Submit & Continue"}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => void handleSubmitAnswer(state.pending_turn!, true)}
              >
                Skip (Confidential)
              </Button>
            </div>
          </section>
        )}

        {state?.completed && (
          <AlertBanner tone="positive">
            <strong>All 10 interview questions completed.</strong> Responses are saved below,
            editable anytime, and feed directly into Source Discovery and Signal Relevance scoring.
          </AlertBanner>
        )}

        {completedTurns.length > 0 && (
          <section className="border border-[#ded9ce] bg-white">
            <div className="border-b border-[#ded9ce] bg-[#efece5] px-6 py-3 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-[#57534e]">
              Interview Transcript ({completedTurns.length})
            </div>
            <div className="divide-y divide-[#ded9ce]">
              {completedTurns.map((t) => (
                <div key={t.id} className="p-6">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2 font-mono text-xs text-[#847e74]">
                      <span>TURN {String(t.turn_number).padStart(2, "0")}</span>
                      {t.follow_up_of && <StatusTag tone="link">follow-up</StatusTag>}
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingTurnId(t.id);
                        setEditText(t.answer || "");
                      }}
                      className="font-mono text-xs text-[#0f4c3a] hover:underline"
                    >
                      Edit Answer
                    </button>
                  </div>
                  <p className="mt-2 font-serif text-lg font-medium text-[#141413]">
                    {t.question}
                  </p>
                  {editingTurnId === t.id ? (
                    <div className="mt-3 space-y-2.5">
                      <textarea
                        value={editText}
                        onChange={(e) => setEditText(e.target.value)}
                        rows={3}
                        className={INPUT_CLASS}
                      />
                      <div className="flex gap-2">
                        <Button
                          type="button"
                          disabled={busy || !editText.trim()}
                          onClick={() => void handleSaveEdit(t.id)}
                        >
                          Save
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          onClick={() => setEditingTurnId(null)}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-2 border-l-2 border-[#ded9ce] pl-3.5 text-sm leading-relaxed text-[#57534e]">
                      {t.skipped ? (
                        <span className="font-mono text-xs italic text-[#7c3d0b]">
                          Skipped (confidential)
                        </span>
                      ) : (
                        t.answer
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </NavShell>
  );
}
