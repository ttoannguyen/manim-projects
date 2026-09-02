export type ProviderKind =
  | "demo"
  | "groq"
  | "novita"
  | "deepseek"
  | "openrouter"
  | "gemini"
  | "openai_compatible";
export type VideoQuality = "preview" | "final";
export type BriefVerdict = "ok" | "ambiguous" | "off_topic" | "out_of_scope";
export type BriefSource = "llm" | "triage" | "fallback";

export interface BriefOption { id: string; label: string; implication: string }
export interface BriefQuestion {
  id: string; question: string; kind: "single" | "multi";
  options: BriefOption[]; default_option_id: string;
}
export interface BriefConcept {
  id: string; title: string; summary: string;
  beats_preview: string[]; estimated_seconds: number;
}
export interface CreativeBrief {
  verdict: BriefVerdict; interpretation: string; domain?: string;
  assumptions: string[]; questions: BriefQuestion[]; concepts: BriefConcept[];
}
export interface Draft {
  id: string; status: "intake" | "ready" | "generating" | "done" | "failed";
  prompt: string; brief: CreativeBrief | null; brief_source: BriefSource;
  resolved_brief: Record<string, unknown> | null; ignored_answers: string[];
  latest_job_id: string | null;
}

export interface LLMConfig {
  id: string;
  name: string;
  provider: ProviderKind;
  base_url: string;
  storyboard_model: string;
  math_model: string | null;
  scene_model: string | null;
  review_model: string | null;
  is_active: boolean;
  has_api_key: boolean;
  api_key_hint: string | null;
  created_at: string;
  updated_at: string;
}

export interface LLMConfigPayload {
  name: string;
  provider: ProviderKind;
  base_url: string;
  storyboard_model: string;
  math_model?: string | null;
  scene_model?: string | null;
  review_model?: string | null;
  api_key: string | null;
  is_active?: boolean;
  replace_api_key?: boolean;
}

export interface ArtifactSet {
  revision_id: string;
  preview_url: string;
  video_url: string;
  source_url: string;
  scene_spec_url: string;
  math_plan_url: string;
  storyboard_url: string;
  preview_review_url: string;
  contact_sheet_url: string;
  render_log_url: string;
}

export interface GenerateResult {
  provider: LLMConfig;
  math_plan: Record<string, unknown>;
  storyboard: Record<string, unknown>;
  scene_spec: Record<string, unknown>;
  source: string;
  preview_review: PreviewReview | null;
  artifacts: ArtifactSet | null;
  brief: CreativeBrief | null;
  resolved_brief: Record<string, unknown> | null;
}

export interface PreviewReview {
  status: "approved" | "needs_repair";
  score: number;
  defects: string[];
  strengths: string[];
  repair_instructions: string[];
  skipped?: boolean;
}

export interface JobLog {
  created_at: string;
  level: "info" | "warning" | "error";
  stage: string;
  message: string;
}

export interface GenerationJob {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  stage: string;
  progress: number;
  result: GenerateResult | null;
  error: string | null;
  created_at: string;
  updated_at: string;
  logs: JobLog[];
}
