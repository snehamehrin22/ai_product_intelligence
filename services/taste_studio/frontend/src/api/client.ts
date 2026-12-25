import type {
  AssetDetailResponse,
  AssetRecord,
  CreatorCount,
  DropboxBrowseEntry,
  ExportFormat,
  ExportRecord,
  MatchedMomentRecord,
  ReelBrowseItem,
  ReviewSaveResponse,
  TasteProfileRecord,
} from "../types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    credentials: "include",
    ...init,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || data.message || msg;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(res.status, msg);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  authMe: () =>
    request<{
      authenticated: boolean;
      auth_required: boolean;
      needs_setup: boolean;
      username: string | null;
    }>("/v1/auth/me"),

  setupAccount: (username: string, password: string) =>
    request<{
      authenticated: boolean;
      auth_required: boolean;
      needs_setup: boolean;
      username: string | null;
    }>("/v1/auth/setup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }),

  login: (username: string, password: string) =>
    request<{
      authenticated: boolean;
      auth_required: boolean;
      needs_setup: boolean;
      username: string | null;
    }>("/v1/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    }),

  logout: () => request<{ authenticated: boolean }>("/v1/auth/logout", { method: "POST" }),

  listAssets: (params: {
    review_status?: string;
    media_type?: string;
    aspect?: string;
    q?: string;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request<AssetRecord[]>(`/v1/assets?${qs.toString()}`);
  },

  listReels: (params: {
    creator_handle?: string;
    q?: string;
    visual_format?: string;
    sort_by?: string;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request<ReelBrowseItem[]>(`/v1/library/reels?${qs.toString()}`);
  },

  listCreators: () => request<CreatorCount[]>("/v1/library/creators?limit=150"),

  listDropbox: (path: string) =>
    request<DropboxBrowseEntry[]>(`/v1/library/dropbox?path=${encodeURIComponent(path)}`),

  openReelAsset: (shortcode: string) =>
    request<AssetDetailResponse>(`/v1/assets/from-reel/${encodeURIComponent(shortcode)}`, {
      method: "POST",
    }),

  openDropboxAsset: (path: string) =>
    request<AssetDetailResponse>("/v1/assets/from-dropbox", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    }),

  uploadAsset: (file: File, title?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    return request<AssetDetailResponse>("/v1/assets/upload", {
      method: "POST",
      body: form,
    });
  },

  getAsset: (assetId: string) =>
    request<AssetDetailResponse>(`/v1/assets/${encodeURIComponent(assetId)}`),

  analyzeAsset: (assetId: string, force = false) =>
    request<AssetDetailResponse>(
      `/v1/assets/${encodeURIComponent(assetId)}/analyze?force=${force ? "true" : "false"}`,
      { method: "POST" },
    ),

  saveReview: (
    assetId: string,
    payload: {
      overall_note: string;
      moments: Array<{
        id?: string;
        start_seconds: number;
        end_seconds: number;
        pause_seconds: number;
        pin_x: number | null;
        pin_y: number | null;
        note_text: string;
        voice_transcript: string | null;
        aspects: string[];
        transcript_excerpt: string;
      }>;
      delete_moment_ids: string[];
    },
  ) =>
    request<ReviewSaveResponse>(`/v1/assets/${encodeURIComponent(assetId)}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  transcribeVoice: (blob: Blob, filename = "note.webm") => {
    const form = new FormData();
    form.append("file", blob, filename);
    return request<{ text: string; language: string | null; duration_seconds: number | null }>(
      "/v1/voice/transcribe",
      { method: "POST", body: form },
    );
  },

  searchMoments: (params: {
    q?: string;
    aspects?: string[];
    media_type?: string;
    similar_to_moment_id?: string;
    image?: File | null;
    limit?: number;
  }) => {
    if (params.image) {
      const form = new FormData();
      if (params.q) form.append("q", params.q);
      if (params.aspects && params.aspects.length > 0) form.append("aspects", params.aspects.join(","));
      if (params.media_type) form.append("media_type", params.media_type);
      if (params.similar_to_moment_id) form.append("similar_to_moment_id", params.similar_to_moment_id);
      form.append("limit", String(params.limit ?? 24));
      form.append("image", params.image);
      return request<MatchedMomentRecord[]>("/v1/search/moments", {
        method: "POST",
        body: form,
      });
    }
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.media_type) qs.set("media_type", params.media_type);
    if (params.similar_to_moment_id) qs.set("similar_to_moment_id", params.similar_to_moment_id);
    if (params.limit) qs.set("limit", String(params.limit));
    (params.aspects || []).forEach((a) => qs.append("aspect", a));
    return request<MatchedMomentRecord[]>(`/v1/search/moments?${qs.toString()}`);
  },

  exportMoment: (momentId: string, export_format: ExportFormat) =>
    request<ExportRecord>(`/v1/moments/${encodeURIComponent(momentId)}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ export_format }),
    }),

  exportBatch: (moment_ids: string[], export_format: ExportFormat) =>
    request<ExportRecord[]>("/v1/exports/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ moment_ids, export_format }),
    }),

  listExports: () => request<ExportRecord[]>("/v1/exports?limit=100"),

  getTasteProfile: (scope = "all") =>
    request<TasteProfileRecord | null>(`/v1/taste-profile?scope=${encodeURIComponent(scope)}`),

  refreshTasteProfile: (scope = "all") =>
    request<TasteProfileRecord>("/v1/taste-profile/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scope }),
    }),

  deleteAsset: (assetId: string, deleteDropbox: boolean) =>
    request<{
      deleted_from_library: boolean;
      deleted_from_dropbox: boolean;
      dropbox_path: string | null;
      asset_id: string | null;
      shortcode: string | null;
    }>(`/v1/assets/${encodeURIComponent(assetId)}?delete_dropbox=${deleteDropbox ? "true" : "false"}`, {
      method: "DELETE",
    }),

  deleteReel: (shortcode: string, deleteDropbox: boolean) =>
    request<{
      deleted_from_library: boolean;
      deleted_from_dropbox: boolean;
      dropbox_path: string | null;
      asset_id: string | null;
      shortcode: string | null;
    }>(
      `/v1/library/reels/${encodeURIComponent(shortcode)}?delete_dropbox=${deleteDropbox ? "true" : "false"}`,
      { method: "DELETE" },
    ),

  deleteDropboxFile: (path: string, deleteDropbox: boolean) =>
    request<{
      deleted_from_library: boolean;
      deleted_from_dropbox: boolean;
      dropbox_path: string | null;
      asset_id: string | null;
      shortcode: string | null;
    }>(
      `/v1/library/dropbox?path=${encodeURIComponent(path)}&delete_dropbox=${deleteDropbox ? "true" : "false"}`,
      { method: "DELETE" },
    ),
};
