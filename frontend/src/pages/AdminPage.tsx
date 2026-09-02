import {
  Check,
  KeyRound,
  LoaderCircle,
  Pencil,
  PlugZap,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import { Layout } from "../components/Layout";
import { Notice } from "../components/Notice";
import type { LLMConfig, LLMConfigPayload, ProviderKind } from "../types";

const defaults: Record<ProviderKind, { baseUrl: string; model: string }> = {
  groq: { baseUrl: "https://api.groq.com/openai/v1", model: "openai/gpt-oss-20b" },
  novita: { baseUrl: "https://api.novita.ai/openai", model: "deepseek/deepseek-v4-flash-0731" },
  deepseek: { baseUrl: "https://api.deepseek.com", model: "deepseek-v4-flash" },
  openrouter: { baseUrl: "https://openrouter.ai/api/v1", model: "openai/gpt-oss-20b:free" },
  gemini: { baseUrl: "https://generativelanguage.googleapis.com/v1beta", model: "gemini-2.5-flash-lite" },
  openai_compatible: { baseUrl: "https://api.openai.com/v1", model: "" },
  demo: { baseUrl: "", model: "deterministic-demo" },
};

const emptyForm: LLMConfigPayload = {
  name: "",
  provider: "novita",
  base_url: defaults.novita.baseUrl,
  storyboard_model: defaults.novita.model,
  math_model: null,
  scene_model: null,
  review_model: null,
  api_key: null,
  is_active: false,
};

export function AdminPage() {
  const [configs, setConfigs] = useState<LLMConfig[]>([]);
  const [form, setForm] = useState<LLMConfigPayload>({ ...emptyForm });
  const [editingId, setEditingId] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ text: string; success: boolean } | null>(null);

  async function load() {
    setConfigs(await api.listConfigs());
  }

  useEffect(() => {
    load().catch(showError);
  }, []);

  function showError(error: unknown) {
    setNotice({ text: error instanceof Error ? error.message : "Thao tác thất bại.", success: false });
  }

  function changeProvider(provider: ProviderKind) {
    setForm((current) => ({
      ...current,
      provider,
      base_url: defaults[provider].baseUrl,
      storyboard_model: defaults[provider].model,
      api_key: null,
    }));
  }

  function edit(config: LLMConfig) {
    setEditingId(config.id);
    setForm({
      name: config.name,
      provider: config.provider,
      base_url: config.base_url,
      storyboard_model: config.storyboard_model,
      math_model: config.math_model,
      scene_model: config.scene_model,
      review_model: config.review_model,
      api_key: null,
      is_active: config.is_active,
      replace_api_key: false,
    });
    document.getElementById("config-form")?.scrollIntoView({ behavior: "smooth" });
  }

  function reset() {
    setEditingId(null);
    setForm({ ...emptyForm });
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusyAction("save");
    setNotice(null);
    try {
      if (editingId) {
        await api.updateConfig(editingId, {
          ...form,
          replace_api_key: Boolean(form.api_key),
        });
        if (form.is_active) await api.activateConfig(editingId);
      } else {
        await api.createConfig(form);
      }
      await load();
      reset();
      setNotice({ text: "Đã lưu cấu hình. API key không được trả lại trình duyệt.", success: true });
    } catch (error) {
      showError(error);
    } finally {
      setBusyAction(null);
    }
  }

  async function runAction(id: string, action: "activate" | "test" | "delete") {
    if (action === "delete" && !window.confirm("Xóa cấu hình này?")) return;
    setBusyAction(`${action}:${id}`);
    setNotice(null);
    try {
      if (action === "activate") await api.activateConfig(id);
      if (action === "delete") await api.deleteConfig(id);
      if (action === "test") {
        const result = await api.testConfig(id);
        setNotice({ text: result.message, success: true });
      }
      await load();
    } catch (error) {
      showError(error);
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <Layout page="admin">
      <main className="mx-auto max-w-6xl">
        <section className="my-8">
          <p className="eyebrow">Provider control plane</p>
          <h1 className="mt-3 text-5xl font-black tracking-[-.045em]">Cấu hình LLM</h1>
          <p className="mt-3 max-w-2xl leading-7 text-muted">
            API key được mã hóa trước khi lưu SQLite và không bao giờ được trả lại frontend.
          </p>
        </section>

        {notice && (
          <div className="mb-5">
            <Notice kind={notice.success ? "success" : "error"} onClose={() => setNotice(null)}>
              {notice.text}
            </Notice>
          </div>
        )}

        <section className="mb-6 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {configs.map((config) => (
            <article className={`relative rounded-2xl border bg-panel p-5 ${config.is_active ? "border-accent/40 shadow-[inset_0_0_0_1px_rgba(184,255,90,.08)]" : "border-line"}`} key={config.id}>
              {config.is_active && (
                <span className="absolute right-4 top-4 flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-accent">
                  <Check size={12} /> Active
                </span>
              )}
              <p className="eyebrow">{config.provider.replace("_", " ")}</p>
              <h2 className="mt-2 text-lg font-bold">{config.name}</h2>
              <div className="my-4 space-y-1 break-all font-mono text-xs leading-5 text-muted">
                <p>{config.storyboard_model}</p>
                <p>{config.base_url || "local"}</p>
                <p className="flex items-center gap-1.5"><KeyRound size={12} /> {config.has_api_key ? config.api_key_hint : "không cần key"}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                {!config.is_active && <ActionButton icon={<PlugZap size={13} />} label="Activate" loading={busyAction === `activate:${config.id}`} onClick={() => runAction(config.id, "activate")} />}
                <ActionButton icon={<ShieldCheck size={13} />} label="Test" loading={busyAction === `test:${config.id}`} onClick={() => runAction(config.id, "test")} />
                <ActionButton icon={<Pencil size={13} />} label="Sửa" onClick={() => edit(config)} />
                {!config.is_active && <ActionButton danger icon={<Trash2 size={13} />} label="Xóa" loading={busyAction === `delete:${config.id}`} onClick={() => runAction(config.id, "delete")} />}
              </div>
            </article>
          ))}
        </section>

        <section className="panel" id="config-form">
          <div className="flex items-center justify-between border-b border-line px-6 py-5">
            <div>
              <p className="eyebrow">Configuration</p>
              <h2 className="mt-1 text-2xl font-bold">{editingId ? "Sửa provider" : "Thêm provider"}</h2>
            </div>
            {editingId && <button className="btn-secondary" onClick={reset}><X size={14} /> Hủy sửa</button>}
          </div>

          <form className="grid gap-5 p-6 md:grid-cols-2" onSubmit={save}>
            <Field label="Tên cấu hình">
              <input className="field" maxLength={100} onChange={(event) => setForm({ ...form, name: event.target.value })} placeholder="Groq production" required value={form.name} />
            </Field>
            <Field label="Provider">
              <select className="field" onChange={(event) => changeProvider(event.target.value as ProviderKind)} value={form.provider}>
                <option value="groq">Groq</option>
                <option value="novita">Novita AI</option>
                <option value="deepseek">DeepSeek API</option>
                <option value="openrouter">OpenRouter</option>
                <option value="gemini">Google Gemini</option>
                <option value="openai_compatible">OpenAI-compatible</option>
                <option value="demo">Demo local</option>
              </select>
            </Field>
            <Field className="md:col-span-2" label="Base URL">
              <input className="field" onChange={(event) => setForm({ ...form, base_url: event.target.value })} placeholder="https://api.groq.com/openai/v1" required={form.provider !== "demo"} type="url" value={form.base_url} />
            </Field>
            <Field label="Storyboard model · DeepSeek hoặc model khác">
              <input className="field" onChange={(event) => setForm({ ...form, storyboard_model: event.target.value })} placeholder="deepseek/deepseek-v4-flash-0731" required value={form.storyboard_model} />
            </Field>
            <Field label="Math model · tùy chọn">
              <input className="field" onChange={(event) => setForm({ ...form, math_model: event.target.value || null })} placeholder="Mặc định dùng Storyboard model" value={form.math_model ?? ""} />
            </Field>
            <Field label="Scene model · tùy chọn">
              <input className="field" onChange={(event) => setForm({ ...form, scene_model: event.target.value || null })} placeholder="Mặc định dùng Storyboard model" value={form.scene_model ?? ""} />
            </Field>
            <Field label="Review model · tùy chọn">
              <input className="field" onChange={(event) => setForm({ ...form, review_model: event.target.value || null })} placeholder="Mặc định dùng Storyboard model" value={form.review_model ?? ""} />
            </Field>
            <Field label={`API key ${editingId ? "· để trống để giữ key cũ" : "· được mã hóa"}`}>
              <input autoComplete="new-password" className="field" onChange={(event) => setForm({ ...form, api_key: event.target.value || null })} placeholder="API key của provider…" required={!editingId && form.provider !== "demo"} type="password" value={form.api_key ?? ""} />
            </Field>
            <label className="flex cursor-pointer items-center gap-3 text-sm text-zinc-300 md:col-span-2">
              <input checked={Boolean(form.is_active)} className="peer sr-only" onChange={(event) => setForm({ ...form, is_active: event.target.checked })} type="checkbox" />
              <span className="relative h-6 w-10 rounded-full bg-zinc-700 transition peer-checked:bg-accent after:absolute after:left-1 after:top-1 after:size-4 after:rounded-full after:bg-white after:transition peer-checked:after:translate-x-4 peer-checked:after:bg-black" />
              Đặt làm provider active sau khi lưu
            </label>
            <div className="flex flex-col-reverse items-stretch gap-3 md:col-span-2 md:flex-row md:items-center md:justify-end">
              <button className="btn-primary shrink-0" disabled={busyAction === "save"} type="submit">
                {busyAction === "save" ? <LoaderCircle className="animate-spin" size={16} /> : editingId ? <Save size={16} /> : <Plus size={16} />}
                {editingId ? "Lưu thay đổi" : "Thêm cấu hình"}
              </button>
            </div>
          </form>
        </section>

        <aside className="mt-5 border-l-2 border-amber-300 px-4 py-1 text-xs leading-6 text-muted">
          <strong className="text-zinc-200">Lưu ý bảo mật.</strong> Trang admin chỉ nhận request từ loopback trong MVP. Khi triển khai qua mạng, cần thêm đăng nhập, CSRF protection và secret manager.
        </aside>
      </main>
    </Layout>
  );
}

function Field({ children, className = "", label }: { children: React.ReactNode; className?: string; label: string }) {
  return <label className={className}><span className="field-label">{label}</span>{children}</label>;
}

function ActionButton({ danger = false, icon, label, loading = false, onClick }: { danger?: boolean; icon: React.ReactNode; label: string; loading?: boolean; onClick: () => void }) {
  return (
    <button className={`btn-secondary px-2.5 py-2 text-xs ${danger ? "hover:border-red-400/40 hover:text-red-300" : ""}`} disabled={loading} onClick={onClick}>
      {loading ? <LoaderCircle className="animate-spin" size={13} /> : icon}{label}
    </button>
  );
}
