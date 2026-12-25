export const ASPECT_CHOICES = [
  "song",
  "edit",
  "captions",
  "hook",
  "pacing",
  "framing",
  "color",
  "transition",
  "script",
  "vibe",
] as const;

export type Aspect = (typeof ASPECT_CHOICES)[number];
export type MediaType = "video" | "image";
export type ExportFormat = "mp4" | "mp3" | "jpg";
export type ReviewStatus = "unreviewed" | "saved" | "indexing" | "indexed" | "failed";
export type NavTab = "library" | "search" | "profile" | "exports";

export interface TranscriptSegment {
  start: number;
  end: number;
  text: string;
}

export interface VisualBreakdown {
  visual_summary?: string;
  caption_style?: string;
  framing?: string;
  lighting_color?: string;
  pacing_edit?: string;
  audio_cue?: string;
  suggested_aspects?: string[];
}

export interface MomentRecord {
  id: string;
  asset_id: string;
  start_seconds: number;
  end_seconds: number;
  pause_seconds: number;
  pin_x: number | null;
  pin_y: number | null;
  note_text: string;
  voice_transcript: string | null;
  aspects: string[];
  transcript_excerpt: string;
  ai_visual_breakdown: VisualBreakdown;
  keyframe_storage_path: string | null;
  strip_storage_path: string | null;
  keyframe_url: string | null;
  strip_url: string | null;
  exported_dropbox_path: string | null;
  indexing_status: "pending" | "indexing" | "indexed" | "failed";
  indexing_error: string | null;
  created_at: string | null;
  updated_at: string | null;
}

/** Local client-side draft item (persisted to localStorage until batch Save Review). */
export interface MomentDraft {
  localId: string;
  id?: string; // present if editing an already-saved moment
  start_seconds: number;
  end_seconds: number;
  pause_seconds: number;
  pin_x: number | null;
  pin_y: number | null;
  note_text: string;
  voice_transcript: string | null;
  aspects: string[];
  transcript_excerpt: string;
  dirty: boolean;
  isNew: boolean;
  // display metadata from saved record
  keyframe_url?: string | null;
  ai_visual_breakdown?: VisualBreakdown;
  exported_dropbox_path?: string | null;
  indexing_status?: "pending" | "indexing" | "indexed" | "failed";
  indexing_error?: string | null;
}

export interface AssetRecord {
  id: string;
  source_type: "ig_reel" | "dropbox_file" | "upload";
  ig_shortcode: string | null;
  media_type: MediaType;
  title: string;
  creator_handle: string | null;
  dropbox_path: string;
  content_hash: string | null;
  thumbnail_storage_path: string | null;
  thumbnail_url: string | null;
  duration_seconds: number | null;
  width: number | null;
  height: number | null;
  transcript_segments: TranscriptSegment[];
  scene_cuts: number[];
  overall_note: string;
  review_status: ReviewStatus;
  review_error: string | null;
  moment_count: number;
  created_at: string | null;
  updated_at: string | null;
  reviewed_at: string | null;
}

export interface AssetDetailResponse extends AssetRecord {
  stream_url: string;
  moments: MomentRecord[];
  ig_metadata: Record<string, unknown> | null;
}

export interface ReviewSaveResponse {
  asset: AssetRecord;
  moments: MomentRecord[];
  deleted_count: number;
  queued_for_indexing: number;
}

export interface ReelBrowseItem {
  shortcode: string;
  creator_handle: string;
  url: string;
  posted_at: string | null;
  views: number;
  likes: number | null;
  comments: number | null;
  duration_seconds: number | null;
  outlier_ratio: number | null;
  caption: string;
  dropbox_path: string | null;
  visual_format: string | null;
  audio_format: string | null;
  caption_style: string | null;
  avg_shot_seconds: number | null;
  cuts_per_minute: number | null;
  primary_pillar: string | null;
  reference_tier: string | null;
  asset_id: string | null;
  review_status: string | null;
  moment_count: number;
  thumbnail_url: string | null;
}

export interface DropboxBrowseEntry {
  name: string;
  path: string;
  is_dir: boolean;
  size_bytes: number;
  media_type: MediaType | null;
  modified_at: string | null;
  asset_id: string | null;
  review_status: string | null;
  moment_count: number;
}

export interface MatchedMomentRecord {
  id: string;
  asset_id: string;
  asset_title: string;
  asset_media_type: MediaType;
  creator_handle: string | null;
  ig_shortcode: string | null;
  dropbox_path: string;
  start_seconds: number;
  end_seconds: number;
  pause_seconds: number;
  pin_x: number | null;
  pin_y: number | null;
  note_text: string;
  voice_transcript: string | null;
  aspects: string[];
  transcript_excerpt: string;
  ai_visual_breakdown: VisualBreakdown;
  keyframe_storage_path: string | null;
  keyframe_url: string | null;
  exported_dropbox_path: string | null;
  indexing_status: string;
  created_at: string | null;
  taste_similarity: number | null;
  visual_similarity: number | null;
  similarity: number;
}

export interface ExportRecord {
  id: string;
  moment_id: string | null;
  asset_id: string;
  export_format: ExportFormat;
  primary_aspect: string;
  dropbox_path: string;
  sidecar_dropbox_path: string | null;
  file_size_bytes: number | null;
  download_url: string | null;
  created_at: string | null;
}

export interface TasteRule {
  category: string;
  rule: string;
  evidence: string;
  example_moment_ids: string[];
}

export interface TasteProfileRecord {
  id: string;
  scope: string;
  summary_md: string;
  rules: TasteRule[];
  moment_count: number;
  model_used: string | null;
  created_at: string | null;
}

export interface CreatorCount {
  handle: string;
  reel_count: number;
}
