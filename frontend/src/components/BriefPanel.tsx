import { ArrowRight, Check, SkipForward } from "lucide-react";
import { useEffect, useState } from "react";
import type { CreativeBrief } from "../types";

interface Props {
  brief: CreativeBrief | null;
  ignoredAnswers: string[];
  onGenerate: (answers: Record<string, string | string[]>, conceptId: string | null) => void;
  busy: boolean;
}

export function BriefPanel({ brief, ignoredAnswers, onGenerate, busy }: Props) {
  const [answers, setAnswers] = useState<Record<string, string | string[]>>({});
  const [conceptId, setConceptId] = useState<string | null>(null);

  useEffect(() => {
    if (!brief) return;
    const saved = localStorage.getItem("manim-brief-answers");
    if (saved) {
      try { setAnswers(JSON.parse(saved) as Record<string, string | string[]>); } catch { /* use defaults */ }
    }
    setConceptId(brief.concepts[0]?.id ?? null);
  }, [brief]);

  function choose(questionId: string, value: string, multi: boolean) {
    setAnswers((current) => {
      const next = multi
        ? { ...current, [questionId]: Array.from(new Set([...(Array.isArray(current[questionId]) ? current[questionId] : []), value])) }
        : { ...current, [questionId]: value };
      localStorage.setItem("manim-brief-answers", JSON.stringify(next));
      return next;
    });
  }

  if (!brief) return null;
  return (
    <div className="mt-5 rounded-xl border border-line bg-black/20 p-4">
      <p className="text-xs font-semibold uppercase tracking-[.16em] text-accent">Bước 2 · Brief</p>
      <p className="mt-3 leading-6 text-zinc-200">{brief.interpretation}</p>
      {brief.assumptions.length > 0 && <p className="mt-3 text-xs text-muted">Giả định: {brief.assumptions.join(" · ")}</p>}
      {brief.questions.map((question) => (
        <div className="mt-5" key={question.id}>
          <p className="text-sm font-semibold text-zinc-200">{question.question}</p>
          <div className="mt-2 grid gap-2">
            {question.options.map((option) => {
              const selected = question.kind === "multi" ? (answers[question.id] as string[] | undefined)?.includes(option.id) : answers[question.id] === option.id;
              return (
                <button className={`rounded-lg border p-3 text-left ${selected ? "border-accent bg-accent/10" : "border-line bg-black/20"}`} key={option.id} onClick={() => choose(question.id, option.id, question.kind === "multi")} type="button">
                  <span className="flex items-center gap-2 text-sm text-zinc-200">{selected && <Check size={14} className="text-accent" />}{option.label}</span>
                  <span className="mt-1 block text-xs text-muted">{option.implication}</span>
                </button>
              );
            })}
          </div>
        </div>
      ))}
      <div className="mt-5 grid gap-2 sm:grid-cols-2">
        {brief.concepts.map((concept) => (
          <button className={`rounded-lg border p-3 text-left ${conceptId === concept.id ? "border-accent" : "border-line"}`} key={concept.id} onClick={() => setConceptId(concept.id)} type="button">
            <span className="text-sm font-semibold text-zinc-200">{concept.title}</span>
            <span className="mt-1 block text-xs text-muted">~{concept.estimated_seconds}s · {concept.summary}</span>
          </button>
        ))}
      </div>
      {ignoredAnswers.length > 0 && <p className="mt-3 text-xs text-muted">Một lựa chọn không hợp lệ đã được thay bằng mặc định.</p>}
      <div className="mt-5 flex flex-wrap gap-2">
        <button className="btn-secondary" disabled={busy} onClick={() => onGenerate({}, null)} type="button"><SkipForward size={14} /> Bỏ qua & dùng mặc định</button>
        <button className="btn-primary" disabled={busy} onClick={() => onGenerate(answers, conceptId)} type="button"><ArrowRight size={14} /> Dựng video</button>
      </div>
    </div>
  );
}
