import type { TranscriptSegment } from "../types";

export function formatTimecode(seconds: number | null | undefined, tenths = true): string {
  const s = Math.max(0, Number.isFinite(seconds) ? (seconds as number) : 0);
  const mins = Math.floor(s / 60);
  const secs = Math.floor(s % 60);
  const base = `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  if (!tenths) return base;
  const dec = Math.floor((s - Math.floor(s)) * 10);
  return `${base}.${dec}`;
}

export function formatCount(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return "-";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(Math.round(n));
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) return "-";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Snap an In/Out clip window around a paused timestamp using transcript lines or scene cuts. */
export function snapWindow(
  pauseTime: number,
  duration: number,
  segments: TranscriptSegment[],
  sceneCuts: number[],
): { start: number; end: number; excerpt: string } {
  const dur = Math.max(0.5, duration || pauseTime + 2);
  const t = Math.min(Math.max(0, pauseTime), dur);

  // 1. Prefer matching spoken transcript line
  const seg = segments.find((s) => t >= s.start - 0.15 && t <= s.end + 0.15);
  if (seg && seg.end - seg.start >= 0.4) {
    return {
      start: round2(Math.max(0, seg.start)),
      end: round2(Math.min(dur, seg.end)),
      excerpt: seg.text.trim(),
    };
  }

  // 2. Otherwise snap to surrounding scene cuts if tight and sensible (0.5s - 8s)
  if (sceneCuts.length > 0) {
    const sorted = [...sceneCuts].sort((a, b) => a - b);
    const prev = [...sorted].reverse().find((c) => c <= t) ?? 0;
    const next = sorted.find((c) => c > t) ?? dur;
    if (next - prev >= 0.6 && next - prev <= 8.0) {
      return { start: round2(prev), end: round2(next), excerpt: "" };
    }
  }

  // 3. Fallback: ±2 seconds around the pause
  return {
    start: round2(Math.max(0, t - 2.0)),
    end: round2(Math.min(dur, Math.max(t + 2.0, t + 0.5))),
    excerpt: "",
  };
}

export function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

export const ASPECT_COLORS: Record<string, string> = {
  song: "bg-pink-500/20 text-pink-300 border-pink-500/30",
  edit: "bg-indigo-500/20 text-indigo-300 border-indigo-500/30",
  captions: "bg-amber-500/20 text-amber-300 border-amber-500/30",
  hook: "bg-rose-500/20 text-rose-300 border-rose-500/30",
  pacing: "bg-cyan-500/20 text-cyan-300 border-cyan-500/30",
  framing: "bg-emerald-500/20 text-emerald-300 border-emerald-500/30",
  color: "bg-orange-500/20 text-orange-300 border-orange-500/30",
  transition: "bg-violet-500/20 text-violet-300 border-violet-500/30",
  script: "bg-sky-500/20 text-sky-300 border-sky-500/30",
  vibe: "bg-fuchsia-500/20 text-fuchsia-300 border-fuchsia-500/30",
};

export const ASPECT_BAR_COLORS: Record<string, string> = {
  song: "#EC4899",
  edit: "#6366F1",
  captions: "#F59E0B",
  hook: "#F43F5E",
  pacing: "#06B6D4",
  framing: "#10B981",
  color: "#F97316",
  transition: "#8B5CF6",
  script: "#0EA5E9",
  vibe: "#D946EF",
};
