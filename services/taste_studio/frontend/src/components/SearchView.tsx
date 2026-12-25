import { Download, ImagePlus, Loader2, Search, Sparkles, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { ASPECT_CHOICES, type ExportFormat, type MatchedMomentRecord } from "../types";
import { ASPECT_COLORS, formatTimecode } from "../utils/time";

interface SearchViewProps {
  initialSimilarMomentId?: string | null;
  onClearSimilar: () => void;
  onJumpToMoment: (assetId: string, startSeconds: number) => void;
}

export function SearchView({
  initialSimilarMomentId,
  onClearSimilar,
  onJumpToMoment,
}: SearchViewProps) {
  const [query, setQuery] = useState("");
  const [aspects, setAspects] = useState<string[]>([]);
  const [mediaType, setMediaType] = useState("");
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [similarId, setSimilarId] = useState<string | null>(initialSimilarMomentId || null);

  const [results, setResults] = useState<MatchedMomentRecord[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState<ExportFormat | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (initialSimilarMomentId) {
      setSimilarId(initialSimilarMomentId);
    }
  }, [initialSimilarMomentId]);

  useEffect(() => {
    if (!imageFile) {
      setImagePreview(null);
      return;
    }
    const url = URL.createObjectURL(imageFile);
    setImagePreview(url);
    return () => URL.revokeObjectURL(url);
  }, [imageFile]);

  const runSearch = useCallback(async () => {
    setLoading(true);
    setMessage(null);
    try {
      const data = await api.searchMoments({
        q: query.trim() || undefined,
        aspects: aspects.length > 0 ? aspects : undefined,
        media_type: mediaType || undefined,
        similar_to_moment_id: similarId || undefined,
        image: imageFile,
        limit: 30,
      });
      setResults(data);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  }, [query, aspects, mediaType, similarId, imageFile]);

  useEffect(() => {
    void runSearch();
  }, [runSearch]);

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleBatchExport = async (fmt: ExportFormat) => {
    if (selectedIds.length === 0) return;
    setExporting(fmt);
    try {
      const exported = await api.exportBatch(selectedIds, fmt);
      setMessage(`Exported ${exported.length} ${fmt.toUpperCase()} reference(s) to Dropbox Taste Clips/.`);
      setSelectedIds([]);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Batch export failed");
    } finally {
      setExporting(null);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
      <header className="shrink-0 space-y-3 border-b border-studio-line bg-studio-panel px-5 py-4">
        <div className="flex items-center justify-between gap-3">
          <h1 className="text-sm font-semibold text-white">Hybrid Reference Search</h1>
          {selectedIds.length > 0 && (
            <div className="flex items-center gap-2">
              <span className="text-xs text-amber-300">{selectedIds.length} selected</span>
              {(["mp4", "mp3", "jpg"] as ExportFormat[]).map((fmt) => (
                <button
                  key={fmt}
                  onClick={() => void handleBatchExport(fmt)}
                  disabled={exporting !== null}
                  className="inline-flex items-center gap-1 rounded-md bg-studio-accent px-2.5 py-1 text-[11px] font-medium uppercase text-white hover:bg-studio-accent-hover disabled:opacity-50"
                >
                  {exporting === fmt ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Download className="h-3 w-3" />
                  )}
                  Export {fmt}
                </button>
              ))}
            </div>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void runSearch();
          }}
          className="flex flex-wrap items-center gap-2.5"
        >
          <div className="relative min-w-[260px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-studio-subtle" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder='Search by taste ("music drop with clean serif captions")...'
              className="h-9 w-full rounded-md border border-studio-line bg-studio-card pl-9 pr-3 text-xs text-white placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
            />
          </div>

          <label className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-md border border-studio-line bg-studio-card px-3 text-xs text-studio-muted hover:text-white">
            <ImagePlus className="h-3.5 w-3.5" />
            {imageFile ? "Replace Image" : "Search by Image"}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0] || null;
                setImageFile(f);
                setSimilarId(null);
              }}
            />
          </label>

          <select
            value={mediaType}
            onChange={(e) => setMediaType(e.target.value)}
            className="h-9 rounded-md border border-studio-line bg-studio-card px-2.5 text-xs text-white focus:outline-none"
          >
            <option value="">All Media</option>
            <option value="video">Videos</option>
            <option value="image">Images</option>
          </select>

          <button
            type="submit"
            className="h-9 rounded-md bg-studio-accent px-4 text-xs font-medium text-white hover:bg-studio-accent-hover"
          >
            Search
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-1.5">
          {imagePreview && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-indigo-500/40 bg-indigo-500/10 px-2 py-1 text-[11px] text-indigo-200">
              <img src={imagePreview} alt="" className="h-4 w-4 rounded object-cover" />
              Visual query
              <button onClick={() => setImageFile(null)}>
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
          {similarId && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/15 px-2 py-1 text-[11px] text-amber-200">
              <Sparkles className="h-3 w-3" /> Visually similar to moment
              <button
                onClick={() => {
                  setSimilarId(null);
                  onClearSimilar();
                }}
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          )}
          {ASPECT_CHOICES.map((asp) => {
            const active = aspects.includes(asp);
            return (
              <button
                key={asp}
                onClick={() =>
                  setAspects((prev) =>
                    prev.includes(asp) ? prev.filter((x) => x !== asp) : [...prev, asp],
                  )
                }
                className={`rounded border px-2 py-0.5 text-[10px] capitalize ${
                  active
                    ? ASPECT_COLORS[asp]
                    : "border-studio-line bg-studio-card text-studio-muted hover:text-white"
                }`}
              >
                {asp}
              </button>
            );
          })}
        </div>
      </header>

      <div className="flex-1 overflow-y-auto p-5">
        {message && (
          <div className="mb-4 rounded-lg border border-indigo-500/40 bg-indigo-500/10 px-4 py-2 text-xs text-indigo-200">
            {message}
          </div>
        )}

        {loading ? (
          <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Searching vectors...
          </div>
        ) : results.length === 0 ? (
          <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
            No indexed moments match yet. Save & index a video review to populate search.
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {results.map((r) => {
              const selected = selectedIds.includes(r.id);
              return (
                <div
                  key={r.id}
                  className={`flex flex-col overflow-hidden rounded-lg border bg-studio-card transition-colors ${
                    selected ? "border-studio-accent" : "border-studio-line hover:border-studio-accent/50"
                  }`}
                >
                  <div className="relative h-44 bg-[#090A10]">
                    {r.keyframe_url ? (
                      <img
                        src={r.keyframe_url}
                        alt=""
                        onClick={() => onJumpToMoment(r.asset_id, r.start_seconds)}
                        className="h-full w-full cursor-pointer object-cover"
                      />
                    ) : (
                      <div
                        onClick={() => onJumpToMoment(r.asset_id, r.start_seconds)}
                        className="flex h-full cursor-pointer items-center justify-center text-xs text-studio-subtle"
                      >
                        No frame preview
                      </div>
                    )}
                    <input
                      type="checkbox"
                      checked={selected}
                      onChange={() => toggleSelect(r.id)}
                      className="absolute left-2.5 top-2.5 h-4 w-4 rounded accent-indigo-500"
                    />
                    <span className="timecode-chip absolute bottom-2 left-2 rounded bg-black/75 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                      {formatTimecode(r.start_seconds)} → {formatTimecode(r.end_seconds)}
                    </span>
                    <div className="absolute right-2 top-2 flex gap-1">
                      {r.taste_similarity != null && (
                        <span className="rounded bg-indigo-950/90 px-1.5 py-0.5 text-[9px] font-semibold text-indigo-300">
                          T {Math.round(r.taste_similarity * 100)}%
                        </span>
                      )}
                      {r.visual_similarity != null && (
                        <span className="rounded bg-emerald-950/90 px-1.5 py-0.5 text-[9px] font-semibold text-emerald-300">
                          V {Math.round(r.visual_similarity * 100)}%
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-1 flex-col p-3">
                    <div className="mb-1 truncate text-[11px] font-medium text-studio-muted">
                      {r.creator_handle ? `@${r.creator_handle} · ` : ""}
                      {r.asset_title}
                    </div>
                    <p className="mb-2 line-clamp-3 flex-1 text-xs leading-relaxed text-gray-100">
                      {r.note_text || r.ai_visual_breakdown?.visual_summary}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1">
                      <div className="flex flex-wrap gap-1">
                        {r.aspects.slice(0, 3).map((asp) => (
                          <span
                            key={asp}
                            className={`rounded border px-1.5 py-0.5 text-[9px] capitalize ${
                              ASPECT_COLORS[asp] || "border-studio-line text-studio-muted"
                            }`}
                          >
                            {asp}
                          </span>
                        ))}
                      </div>
                      <button
                        onClick={() => setSimilarId(r.id)}
                        className="inline-flex items-center gap-0.5 text-[10px] text-indigo-300 hover:underline"
                      >
                        <Sparkles className="h-2.5 w-2.5" /> Similar
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
