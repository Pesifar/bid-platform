import { clearAuth, getToken } from "../auth";

const BASE = "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  const token = getToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!headers.has("Content-Type") && init?.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (res.status === 401 && !path.includes("/auth/login")) {
    clearAuth();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
  }
  if (!res.ok) {
    const text = await res.text();
    let message = text;
    try {
      const json = JSON.parse(text);
      message = json.detail || json.message || text;
    } catch {
      /* use raw text */
    }
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

export const IMAGE_TYPE_LABELS: Record<string, string> = {
  social_security: "社保截图",
  site_photo: "场地照片",
  contract_page: "合同关键页",
  qualification_scan: "资质扫描",
  general: "通用",
};

export const api = {
  health: () => request<{ status: string }>("/health"),

  login: (username: string, password: string) =>
    request<{ token: string; user: { username: string; role: string } }>(
      "/api/auth/login",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      }
    ),

  me: () =>
    request<{ username: string; role: string }>("/api/auth/me"),

  listTasks: (opts: { limit?: number; status?: string; q?: string } = {}) => {
    const q = new URLSearchParams();
    if (opts.limit) q.set("limit", String(opts.limit));
    if (opts.status) q.set("status", opts.status);
    if (opts.q) q.set("q", opts.q);
    const qs = q.toString();
    return request<import("../types").BidTask[]>(`/api/bids${qs ? `?${qs}` : ""}`);
  },

  uploadTender: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<import("../types").BidTask>("/api/bids/upload", {
      method: "POST",
      body: form,
    });
  },

  getTask: (id: string) => request<import("../types").BidTask>(`/api/bids/${id}`),

  getParse: (id: string) =>
    request<import("../types").TenderParseResult>(`/api/bids/${id}/parse`),

  getEvaluation: (id: string) =>
    request<import("../types").BidEvaluationResponse>(`/api/bids/${id}/evaluation`),

  getDuplicateCheck: (id: string) =>
    request<import("../types").DuplicateCheckResponse>(`/api/bids/${id}/duplicate-check`),

  getEvidenceChains: (id: string, mode = "reference") =>
    request<import("../types").EvidenceChainListResponse>(
      `/api/bids/${id}/evidence-chains?mode=${mode}`
    ),

  getTenderDiff: (id: string) =>
    request<import("../types").TenderDiffResponse>(`/api/bids/${id}/tender-diff`),

  getComprehensiveReview: (id: string) =>
    request<import("../types").ComprehensiveReviewResponse>(
      `/api/bids/${id}/comprehensive-review`
    ),

  parseAndScore: (
    id: string,
    body: {
      domain?: string;
      partial_credit?: boolean;
      use_history_match?: boolean;
    } = {}
  ) =>
    request<import("../types").ParseAndScoreResult>(
      `/api/bids/${id}/parse-and-score`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          domain: "general",
          partial_credit: true,
          use_history_match: false,
          ...body,
        }),
      }
    ),

  getOutline: (id: string) =>
    request<import("../types").OutlineResponse>(`/api/bids/${id}/outline`),

  getScoring: (id: string) =>
    request<import("../types").ScoringResult>(`/api/scoring/${id}`),

  getSummary: (id: string) =>
    request<import("../types").ScoringSummary>(`/api/bids/${id}/summary`),

  getBusinessChecklist: (id: string) =>
    request<import("../types").BusinessChecklistResponse>(
      `/api/bids/${id}/business-checklist`
    ),

  getRiskReview: (id: string) =>
    request<import("../types").RiskReviewResponse>(`/api/bids/${id}/risk-review`),

  getHistoricalPackages: (id: string) =>
    request<{ packages: Array<{ id: string; name: string; domain: string }> }>(
      `/api/bids/${id}/historical-packages`
    ),

  confirm: (id: string, approved: boolean, comment = "") =>
    request<{ approved: boolean; message: string }>(`/api/bids/${id}/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approved, comment }),
    }),

  generate: (
    id: string,
    opts: {
      output_mode?: string;
      evidence_mode?: string;
      include_images?: boolean;
      use_tender_template?: boolean;
      domain?: string;
    } = {}
  ) =>
    request<import("../types").BidOutputResponse>(`/api/bids/${id}/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        output_mode: "hybrid",
        evidence_mode: "reference",
        include_images: true,
        use_tender_template: false,
        ...opts,
      }),
    }),

  getOutput: (id: string) =>
    request<import("../types").BidOutputResponse>(`/api/bids/${id}/output`),

  generateChapter: (
    id: string,
    requirementId: string,
    customInstruction = ""
  ) =>
    request<{
      requirement_id: string;
      title: string;
      path: string;
      satisfied: boolean;
    }>(`/api/bids/${id}/chapter`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        requirement_id: requirementId,
        output_mode: "hybrid",
        custom_instruction: customInstruction,
      }),
    }),

  // 带鉴权拉取生成的 Word 文件。下载接口受 get_current_user 保护，
  // 浏览器原生 <a download> / iframe 不会带 Authorization 头，故必须走 fetch。
  downloadBlob: async (taskId: string, file = "merged"): Promise<Blob> => {
    const headers = new Headers();
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(`${BASE}/api/bids/${taskId}/download?file=${file}`, {
      headers,
    });
    if (res.status === 401) {
      clearAuth();
      if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
        window.location.href = "/login";
      }
      throw new Error("登录已过期，请重新登录");
    }
    if (!res.ok) {
      throw new Error(`下载失败 (${res.status})`);
    }
    return res.blob();
  },

  listImages: (params: { image_type?: string; domain?: string } = {}) => {
    const q = new URLSearchParams();
    if (params.image_type) q.set("image_type", params.image_type);
    if (params.domain) q.set("domain", params.domain);
    const qs = q.toString();
    return request<import("../types").ImageAsset[]>(
      `/api/images${qs ? `?${qs}` : ""}`
    );
  },

  imageFileUrl: (imageId: string) => `/api/images/${imageId}/file`,

  uploadImage: async (
    file: File,
    opts: {
      image_type?: string;
      domain?: string;
      requires_fresh?: boolean;
    } = {}
  ) => {
    const form = new FormData();
    form.append("file", file);
    if (opts.image_type) form.append("image_type", opts.image_type);
    form.append("domain", opts.domain || "general");
    form.append("requires_fresh", String(opts.requires_fresh ?? false));
    return request<import("../types").ImageAsset>("/api/images/upload", {
      method: "POST",
      body: form,
    });
  },

  knowledgeStats: () =>
    request<import("../types").KnowledgeStats>("/api/knowledge/stats"),

  knowledgeSearch: (
    query: string,
    opts: { top_k?: number; category?: string; domain?: string } = {}
  ) =>
    request<
      Array<{
        asset_id: string;
        title: string;
        category: string;
        snippet: string;
        score: number;
      }>
    >("/api/knowledge/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query,
        top_k: opts.top_k ?? 5,
        category: opts.category,
        domain: opts.domain,
      }),
    }),

  // ── 模型管理 ──────────────────────────────────────────────────────────────
  listModelConfigs: () =>
    request<import("../types").ModelConfig[]>("/api/models/"),

  createModelConfig: (body: import("../types").ModelConfigForm) =>
    request<import("../types").ModelConfig>("/api/models/", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateModelConfig: (id: string, body: import("../types").ModelConfigForm) =>
    request<import("../types").ModelConfig>(`/api/models/${id}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  deleteModelConfig: (id: string) =>
    request<void>(`/api/models/${id}`, { method: "DELETE" }),

  activateModelConfig: (id: string) =>
    request<import("../types").ModelConfig>(`/api/models/${id}/activate`, {
      method: "POST",
    }),

  testModelConfig: (id: string) =>
    request<import("../types").TestResult>(`/api/models/${id}/test`, {
      method: "POST",
    }),

  modelTokenStats: () =>
    request<import("../types").ModelStatsOut>("/api/models/stats/tokens"),
};
