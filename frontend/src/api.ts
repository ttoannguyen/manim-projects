import type {
  GenerateResult,
  GenerationJob,
  LLMConfig,
  LLMConfigPayload,
  VideoQuality,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (response.status === 204) return undefined as T;
  const body = (await response.json()) as T & { detail?: string };
  if (!response.ok) throw new Error(body.detail ?? "Request thất bại.");
  return body;
}

function jsonInit(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

export const api = {
  async listConfigs(): Promise<LLMConfig[]> {
    const response = await request<{ items: LLMConfig[] }>("/api/llm-configs");
    return response.items;
  },

  createConfig(payload: LLMConfigPayload): Promise<LLMConfig> {
    return request("/api/llm-configs", jsonInit("POST", payload));
  },

  updateConfig(id: string, payload: LLMConfigPayload): Promise<LLMConfig> {
    return request(`/api/llm-configs/${id}`, jsonInit("PUT", payload));
  },

  activateConfig(id: string): Promise<LLMConfig> {
    return request(`/api/llm-configs/${id}/activate`, jsonInit("POST"));
  },

  deleteConfig(id: string): Promise<void> {
    return request(`/api/llm-configs/${id}`, jsonInit("DELETE"));
  },

  testConfig(id: string): Promise<{ ok: boolean; message: string }> {
    return request(`/api/llm-configs/${id}/test`, jsonInit("POST"));
  },

  generate(input: {
    prompt: string;
    render: boolean;
    video_quality: VideoQuality;
  }): Promise<GenerateResult> {
    return request("/api/generate", jsonInit("POST", input));
  },

  createJob(input: {
    prompt: string;
    render: boolean;
    video_quality: VideoQuality;
  }): Promise<GenerationJob> {
    return request("/api/jobs", jsonInit("POST", input));
  },

  getJob(id: string): Promise<GenerationJob> {
    return request(`/api/jobs/${id}`);
  },
};
