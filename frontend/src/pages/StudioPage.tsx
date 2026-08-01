import {
  ArrowRight,
  Braces,
  Clapperboard,
  Code2,
  Download,
  LoaderCircle,
  ScrollText,
  Play,
  WandSparkles,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Layout } from "../components/Layout";
import { Notice } from "../components/Notice";
import { BriefPanel } from "../components/BriefPanel";
import type {
  GenerateResult,
  GenerationJob,
  LLMConfig,
  Draft,
  VideoQuality,
} from "../types";

type Tab = "math" | "storyboard" | "spec" | "review" | "source" | "preview";

const initialPrompt =
  "Minh họa trực quan định lý Pythagoras với tam giác vuông và công thức a² + b² = c²";

export function StudioPage() {
  const [configs, setConfigs] = useState<LLMConfig[]>([]);
  const [prompt, setPrompt] = useState(initialPrompt);
  const [render, setRender] = useState(false);
  const [quality, setQuality] = useState<VideoQuality>("preview");
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [job, setJob] = useState<GenerationJob | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>("spec");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; success: boolean } | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [ignoredAnswers, setIgnoredAnswers] = useState<string[]>([]);

  useEffect(() => {
    api.listConfigs().then(setConfigs).catch((error: unknown) => {
      setNotice({ text: error instanceof Error ? error.message : "Không tải được provider.", success: false });
    });
  }, []);

  const activeProvider = useMemo(
    () => configs.find((config) => config.is_active),
    [configs],
  );

  async function launchDraft(draftId: string, answers: Record<string, string | string[]>, conceptId: string | null) {
    const resolved = await api.answerDraft(draftId, { answers, concept_id: conceptId });
    setIgnoredAnswers(resolved.ignored_answers);
    const launched = await api.generateDraft(draftId, { render, video_quality: quality });
    let currentJob = await api.getJob(launched.job_id);
    setJob(currentJob);
    let polls = 0;
    while (currentJob.status === "queued" || currentJob.status === "running") {
      await new Promise((resolve) => window.setTimeout(resolve, polls < 12 ? 400 : 1000));
      polls += 1;
      currentJob = await api.getJob(currentJob.id);
      setJob(currentJob);
    }
    if (currentJob.status === "failed" || !currentJob.result) throw new Error(currentJob.error ?? "Job không trả về kết quả.");
    const generated = currentJob.result;
    setResult(generated);
    setActiveTab(generated.artifacts ? "preview" : "spec");
    setNotice({ text: generated.artifacts ? `Đã tạo revision ${generated.artifacts.revision_id}.` : "SceneSpec và mã Manim đã sẵn sàng.", success: true });
  }

  async function analyze() {
    setBusy(true);
    setJob(null);
    setNotice(null);
    try {
      const created = await api.createDraft({ prompt });
      setDraft(created);
      if (!created.brief || created.brief.questions.length === 0) await launchDraft(created.id, {}, null);
    } catch (error) {
      setNotice({ text: error instanceof Error ? error.message : "Không thể phân tích yêu cầu.", success: false });
    } finally {
      setBusy(false);
    }
  }

  async function generateFromBrief(answers: Record<string, string | string[]>, conceptId: string | null) {
    if (!draft) return;
    setBusy(true);
    try { await launchDraft(draft.id, answers, conceptId); }
    catch (error) { setNotice({ text: error instanceof Error ? error.message : "Không thể dựng video.", success: false }); }
    finally { setBusy(false); }
  }

  return (
    <Layout
      page="studio"
      providerLabel={
        activeProvider
          ? `${activeProvider.name} · ${activeProvider.storyboard_model}`
          : "Chưa có provider active"
      }
    >
      <main className="grid gap-5 lg:grid-cols-[minmax(340px,.75fr)_minmax(520px,1.25fr)]">
        <section className="panel p-6 sm:p-8">
          <p className="eyebrow">Storyboard generator</p>
          <h1 className="mt-3 text-[clamp(2.1rem,4vw,3.5rem)] font-black leading-[1.01] tracking-[-.05em]">
            Biến một ý tưởng thành animation kỹ thuật.
          </h1>
          <p className="mb-8 mt-3 max-w-xl leading-7 text-muted">
            Mô tả nội dung, kiểm tra SceneSpec và mã Manim trước khi render.
          </p>

          <label className="field-label" htmlFor="prompt">Bạn muốn minh họa điều gì?</label>
          <textarea
            className="field min-h-44 resize-y leading-relaxed"
            id="prompt"
            onChange={(event) => setPrompt(event.target.value)}
            value={prompt}
          />

          <div className="my-5 flex flex-wrap items-center justify-between gap-4">
            <label className="flex cursor-pointer items-center gap-3 text-sm text-zinc-300">
              <input
                checked={render}
                className="peer sr-only"
                onChange={(event) => setRender(event.target.checked)}
                type="checkbox"
              />
              <span className="relative h-6 w-10 rounded-full bg-zinc-700 transition peer-checked:bg-accent after:absolute after:left-1 after:top-1 after:size-4 after:rounded-full after:bg-white after:transition peer-checked:after:translate-x-4 peer-checked:after:bg-black" />
              Render PNG + MP4
            </label>
            <select
              className="field w-auto py-2.5"
              onChange={(event) => setQuality(event.target.value as VideoQuality)}
              value={quality}
            >
              <option value="preview">Preview nhanh</option>
              <option value="final">Final 1080p</option>
            </select>
          </div>

          <button className="btn-primary w-full justify-between" disabled={busy} onClick={analyze}>
            <span className="flex items-center gap-2">
              {busy ? <LoaderCircle className="animate-spin" size={17} /> : <WandSparkles size={17} />}
              {busy ? "Đang phân tích yêu cầu…" : "Phân tích yêu cầu"}
            </span>
            <ArrowRight size={17} />
          </button>
          <p className="mt-3 text-xs leading-5 text-muted">
            Provider Demo hoạt động ngay. Render cần cài Manim và các thư viện hệ thống.
          </p>
          {notice && (
            <div className="mt-4">
              <Notice kind={notice.success ? "success" : "error"} onClose={() => setNotice(null)}>
                {notice.text}
              </Notice>
            </div>
          )}
          {draft?.brief && draft.brief.questions.length > 0 && (
            <BriefPanel brief={draft.brief} ignoredAnswers={ignoredAnswers} onGenerate={generateFromBrief} busy={busy} />
          )}
          {job && <JobProgress job={job} />}
        </section>

        <section className="panel min-h-[650px] overflow-hidden">
          <div className="flex flex-col justify-between gap-5 border-b border-line px-6 py-5 sm:flex-row sm:items-center">
            <div>
              <p className="eyebrow">Output inspector</p>
              <h2 className="mt-1 text-2xl font-bold tracking-tight">Kết quả</h2>
            </div>
            <div className="flex flex-wrap rounded-xl bg-black/40 p-1">
              <TabButton active={activeTab === "math"} icon={<Braces size={14} />} onClick={() => setActiveTab("math")}>MathPlan</TabButton>
              <TabButton active={activeTab === "storyboard"} icon={<ScrollText size={14} />} onClick={() => setActiveTab("storyboard")}>Storyboard</TabButton>
              <TabButton active={activeTab === "spec"} icon={<Braces size={14} />} onClick={() => setActiveTab("spec")}>SceneSpec</TabButton>
              <TabButton active={activeTab === "review"} icon={<ScrollText size={14} />} onClick={() => setActiveTab("review")}>Review</TabButton>
              <TabButton active={activeTab === "source"} icon={<Code2 size={14} />} onClick={() => setActiveTab("source")}>Manim code</TabButton>
              <TabButton active={activeTab === "preview"} icon={<Play size={14} />} onClick={() => setActiveTab("preview")}>Preview</TabButton>
            </div>
          </div>

          {!result ? (
            <div className="grid min-h-[530px] place-content-center justify-items-center px-5 text-center text-muted">
              <div className="relative grid size-20 place-items-center rounded-full border border-line">
                <Clapperboard className="text-accent" size={25} />
                <span className="absolute -right-1 top-2 size-2 rounded-full bg-accent shadow-[0_0_12px_#b8ff5a]" />
              </div>
              <strong className="mt-6 text-zinc-300">Chưa có storyboard</strong>
              <p className="mt-2 text-sm">Kết quả có cấu trúc sẽ xuất hiện ở đây.</p>
            </div>
          ) : (
            <>
              {activeTab === "math" && <CodeBlock value={JSON.stringify(result.math_plan, null, 2)} />}
              {activeTab === "storyboard" && <CodeBlock value={JSON.stringify(result.storyboard, null, 2)} />}
              {activeTab === "spec" && <CodeBlock value={JSON.stringify(result.scene_spec, null, 2)} />}
              {activeTab === "review" && <CodeBlock value={JSON.stringify(result.preview_review, null, 2)} />}
              {activeTab === "source" && <CodeBlock value={result.source} />}
              {activeTab === "preview" && (
                <div className="p-6">
                  {result.artifacts ? (
                    <>
                      <img className="mb-4 w-full rounded-xl bg-black" src={result.artifacts.preview_url} alt="Manim preview" />
                      <details className="mb-4 rounded-xl border border-line bg-black/20 p-3">
                        <summary className="cursor-pointer text-xs text-muted">Contact sheet đã dùng để visual review</summary>
                        <img className="mt-3 w-full rounded-lg bg-black" src={result.artifacts.contact_sheet_url} alt="Representative review frames" />
                      </details>
                      <video className="mb-4 w-full rounded-xl bg-black" src={result.artifacts.video_url} controls />
                      <div className="flex flex-wrap gap-2">
                        {[
                          ["SceneSpec", result.artifacts.scene_spec_url],
                          ["MathPlan", result.artifacts.math_plan_url],
                          ["Storyboard", result.artifacts.storyboard_url],
                          ["Review", result.artifacts.preview_review_url],
                          ["Contact sheet", result.artifacts.contact_sheet_url],
                          ["Render log", result.artifacts.render_log_url],
                          ["Source", result.artifacts.source_url],
                          ["PNG", result.artifacts.preview_url],
                          ["MP4", result.artifacts.video_url],
                        ].map(([label, url]) => (
                          <a className="btn-secondary" href={url} key={label} target="_blank" rel="noreferrer">
                            <Download size={14} /> {label}
                          </a>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="grid min-h-[450px] place-content-center justify-items-center text-center text-muted">
                      <Clapperboard size={28} />
                      <p className="mt-4">Bật “Render PNG + MP4” để tạo preview.</p>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      </main>
    </Layout>
  );
}

const stageLabels: Record<string, string> = {
  queued: "Đang chờ",
  planning: "Chọn provider",
  math_planning: "Lập MathPlan",
  storyboarding: "Tạo storyboard",
  scene_composing: "Soạn SceneSpec",
  repairing_scene_spec: "Repair SceneSpec",
  validating: "Kiểm tra SceneSpec",
  generating_code: "Sinh mã Manim",
  preparing_render: "Chuẩn bị render",
  rendering_preview: "Render preview PNG",
  rendering_review_draft: "Trích frame review",
  reviewing_preview: "Đánh giá preview",
  repairing_visual: "Repair bố cục",
  rendering_video: "Render video MP4",
  completed: "Hoàn tất",
  failed: "Thất bại",
  interrupted: "Backend đã restart",
  timeout: "Quá thời gian",
};

function JobProgress({ job }: { job: GenerationJob }) {
  return (
    <div className="mt-4 overflow-hidden rounded-xl border border-line bg-black/25">
      <div className="flex items-center justify-between px-3.5 py-3 text-xs">
        <span className="flex items-center gap-2 font-semibold text-zinc-300">
          {job.status === "running" && <LoaderCircle className="animate-spin text-accent" size={14} />}
          {stageLabels[job.stage] ?? job.stage}
        </span>
        <span className="font-mono text-muted">{job.progress}%</span>
      </div>
      <div className="h-1 bg-zinc-800">
        <div
          className={`h-full transition-[width] duration-500 ${job.status === "failed" ? "bg-red-400" : "bg-accent"}`}
          style={{ width: `${job.progress}%` }}
        />
      </div>
      <details className="group border-t border-line" open>
        <summary className="flex cursor-pointer list-none items-center gap-2 px-3.5 py-2.5 text-xs text-muted hover:text-zinc-300">
          <ScrollText size={13} />
          Log · {job.logs.length} events
        </summary>
        <div className="max-h-44 overflow-auto border-t border-line bg-[#080a0d] p-3 font-mono text-[11px] leading-5">
          {job.logs.map((entry, index) => (
            <div className={entry.level === "error" ? "text-red-300" : "text-zinc-400"} key={`${entry.created_at}-${index}`}>
              <span className="text-zinc-600">
                {new Date(entry.created_at).toLocaleTimeString("vi-VN")} · {entry.stage}
              </span>
              {" "}{entry.message}
            </div>
          ))}
        </div>
      </details>
    </div>
  );
}

function TabButton({
  active,
  children,
  icon,
  onClick,
}: {
  active: boolean;
  children: string;
  icon: React.ReactNode;
  onClick: () => void;
}) {
  return (
    <button
      className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs transition ${
        active ? "bg-zinc-800 text-white" : "text-muted hover:text-white"
      }`}
      onClick={onClick}
    >
      {icon}{children}
    </button>
  );
}

function CodeBlock({ value }: { value: string }) {
  return (
    <pre className="min-h-[540px] max-h-[68vh] overflow-auto bg-[#0b0e12] p-6 font-mono text-[12.5px] leading-7 text-zinc-300">
      {value}
    </pre>
  );
}
