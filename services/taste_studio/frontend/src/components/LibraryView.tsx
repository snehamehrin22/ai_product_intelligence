import {
  ChevronRight,
  Folder,
  Film,
  Image as ImageIcon,
  Search,
  Upload,
  X,
  CheckCircle2,
  Loader2,
  AlertCircle,
  Instagram,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { DeleteVideoModal } from "./DeleteVideoModal";
import {
  ASPECT_CHOICES,
  type AssetRecord,
  type CreatorCount,
  type DropboxBrowseEntry,
  type ReelBrowseItem,
} from "../types";
import { formatBytes, formatCount, formatTimecode } from "../utils/time";

type LibrarySource =
  | { kind: "reviewed" }
  | { kind: "reels" }
  | { kind: "dropbox"; path: string }
  | { kind: "aspect"; aspect: string };

interface LibraryViewProps {
  onOpenAssetId: (assetId: string) => void;
  onAssetOpened: (asset: import("../types").AssetDetailResponse) => void;
}

const DROPBOX_SHORTCUTS = [
  { label: "Reels", path: "Reels" },
  { label: "Carousel", path: "Carousel" },
  { label: "Grid Visual Identity", path: "Grid Visual Identity" },
  { label: "Uploads", path: "Uploads" },
  { label: "Taste Clips", path: "Taste Clips" },
];

function StatusBadge({ status, count }: { status?: string | null; count: number }) {
  if (!status || status === "unreviewed") {
    return count > 0 ? (
      <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
        {count} notes
      </span>
    ) : null;
  }
  if (status === "indexing") {
    return (
      <span className="inline-flex items-center gap-1 rounded bg-indigo-500/25 px-1.5 py-0.5 text-[10px] font-medium text-indigo-300">
        <Loader2 className="h-2.5 w-2.5 animate-spin" /> Indexing
      </span>
    );
  }
  if (status === "indexed") {
    return (
      <span className="inline-flex items-center gap-1 rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
        <CheckCircle2 className="h-2.5 w-2.5" /> {count}
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="inline-flex items-center gap-1 rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-medium text-rose-300">
        <AlertCircle className="h-2.5 w-2.5" /> Retry
      </span>
    );
  }
  return (
    <span className="rounded bg-slate-500/25 px-1.5 py-0.5 text-[10px] font-medium text-slate-300">
      Saved ({count})
    </span>
  );
}

export function LibraryView({ onOpenAssetId, onAssetOpened }: LibraryViewProps) {
  const [source, setSource] = useState<LibrarySource>({ kind: "reels" });
  const [query, setQuery] = useState("");
  const [creatorFilter, setCreatorFilter] = useState("");
  const [sortBy, setSortBy] = useState("outlier_ratio");
  const [mediaFilter, setMediaFilter] = useState<"" | "video" | "image">("");

  const [assets, setAssets] = useState<AssetRecord[]>([]);
  const [reels, setReels] = useState<ReelBrowseItem[]>([]);
  const [creators, setCreators] = useState<CreatorCount[]>([]);
  const [dropboxEntries, setDropboxEntries] = useState<DropboxBrowseEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [openingKey, setOpeningKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploading, setUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<
    | { kind: "reel"; shortcode: string; title: string; dropboxPath: string | null; assetId: string | null }
    | { kind: "asset"; assetId: string; title: string; dropboxPath: string }
    | { kind: "dropbox"; path: string; title: string; assetId: string | null }
    | null
  >(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    api.listCreators().then(setCreators).catch(() => {});
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (source.kind === "reels") {
        const data = await api.listReels({
          creator_handle: creatorFilter || undefined,
          q: query.trim() || undefined,
          sort_by: sortBy,
          limit: 48,
        });
        setReels(data);
      } else if (source.kind === "reviewed") {
        const data = await api.listAssets({
          media_type: mediaFilter || undefined,
          q: query.trim() || undefined,
          limit: 60,
        });
        setAssets(data);
      } else if (source.kind === "aspect") {
        const data = await api.listAssets({
          aspect: source.aspect,
          media_type: mediaFilter || undefined,
          q: query.trim() || undefined,
          limit: 60,
        });
        setAssets(data);
      } else {
        const data = await api.listDropbox(source.path);
        setDropboxEntries(data);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load library");
    } finally {
      setLoading(false);
    }
  }, [source, creatorFilter, query, sortBy, mediaFilter]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void load();
    }, 180);
    return () => clearTimeout(timer);
  }, [load]);

  const handleOpenReel = async (shortcode: string) => {
    setOpeningKey(shortcode);
    setError(null);
    try {
      const detail = await api.openReelAsset(shortcode);
      onAssetOpened(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open reel");
    } finally {
      setOpeningKey(null);
    }
  };

  const handleOpenDropbox = async (entry: DropboxBrowseEntry) => {
    if (entry.is_dir) {
      setSource({ kind: "dropbox", path: entry.path });
      return;
    }
    setOpeningKey(entry.path);
    setError(null);
    try {
      const detail = await api.openDropboxAsset(entry.path);
      onAssetOpened(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open Dropbox file");
    } finally {
      setOpeningKey(null);
    }
  };

  const handleConfirmDelete = async (deleteDropbox: boolean) => {
    if (!deleteTarget) return;
    if (deleteTarget.kind === "reel") {
      await api.deleteReel(deleteTarget.shortcode, deleteDropbox);
      if (deleteTarget.assetId) localStorage.removeItem(`taste_studio_draft_${deleteTarget.assetId}`);
      setReels((prev) => prev.filter((r) => r.shortcode !== deleteTarget.shortcode));
    } else if (deleteTarget.kind === "asset") {
      await api.deleteAsset(deleteTarget.assetId, deleteDropbox);
      localStorage.removeItem(`taste_studio_draft_${deleteTarget.assetId}`);
      setAssets((prev) => prev.filter((a) => a.id !== deleteTarget.assetId));
    } else {
      await api.deleteDropboxFile(deleteTarget.path, deleteDropbox);
      if (deleteTarget.assetId) localStorage.removeItem(`taste_studio_draft_${deleteTarget.assetId}`);
      setDropboxEntries((prev) => prev.filter((e) => e.path !== deleteTarget.path));
    }
    const msg = deleteDropbox
      ? `Deleted "${deleteTarget.title}" from Dropbox & library.`
      : `Removed "${deleteTarget.title}" from this library (kept in Dropbox).`;
    setNotice(msg);
    setTimeout(() => setNotice((curr) => (curr === msg ? null : curr)), 4000);
  };

  const handleUploadSubmit = async () => {
    if (!uploadFile) return;
    setUploading(true);
    setError(null);
    try {
      const detail = await api.uploadAsset(uploadFile, uploadTitle.trim() || undefined);
      setUploadOpen(false);
      setUploadFile(null);
      setUploadTitle("");
      onAssetOpened(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  };

  const breadcrumbs =
    source.kind === "dropbox" && source.path ? source.path.split("/").filter(Boolean) : [];

  return (
    <div className="flex h-full min-h-0 flex-1 overflow-hidden">
      {/* Frame.io Assets & Collections Sidebar */}
      <aside className="flex w-60 shrink-0 flex-col overflow-y-auto border-r border-studio-line bg-studio-panel px-3 py-4">
        <div className="mb-4 px-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-studio-subtle">
            Assets
          </div>
          <div className="mt-2 space-y-0.5">
            <button
              onClick={() => setSource({ kind: "reels" })}
              className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-sm transition-colors ${
                source.kind === "reels"
                  ? "bg-studio-accent/20 text-white"
                  : "text-studio-muted hover:bg-studio-hover hover:text-studio-text"
              }`}
            >
              <Instagram className="h-4 w-4 shrink-0 text-pink-400" />
              <span className="truncate">Instagram Reels</span>
            </button>

            <button
              onClick={() => setSource({ kind: "reviewed" })}
              className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-sm transition-colors ${
                source.kind === "reviewed"
                  ? "bg-studio-accent/20 text-white"
                  : "text-studio-muted hover:bg-studio-hover hover:text-studio-text"
              }`}
            >
              <Sparkles className="h-4 w-4 shrink-0 text-amber-400" />
              <span className="truncate">Reviewed Library</span>
            </button>

            <div className="pt-2">
              <div className="px-2.5 pb-1 text-[10px] font-medium uppercase tracking-wider text-studio-subtle">
                Dropbox Folders
              </div>
              {DROPBOX_SHORTCUTS.map((f) => {
                const active = source.kind === "dropbox" && source.path.startsWith(f.path);
                return (
                  <button
                    key={f.path}
                    onClick={() => setSource({ kind: "dropbox", path: f.path })}
                    className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-sm transition-colors ${
                      active
                        ? "bg-studio-accent/20 text-white"
                        : "text-studio-muted hover:bg-studio-hover hover:text-studio-text"
                    }`}
                  >
                    <Folder className="h-3.5 w-3.5 shrink-0 text-studio-subtle" />
                    <span className="truncate">{f.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        <div className="mb-4 px-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-studio-subtle">
            Taste Collections
          </div>
          <div className="mt-2 space-y-0.5">
            {ASPECT_CHOICES.map((asp) => {
              const active = source.kind === "aspect" && source.aspect === asp;
              return (
                <button
                  key={asp}
                  onClick={() => setSource({ kind: "aspect", aspect: asp })}
                  className={`flex w-full items-center justify-between rounded-md px-2.5 py-1 text-left text-sm capitalize transition-colors ${
                    active
                      ? "bg-studio-accent/20 text-white"
                      : "text-studio-muted hover:bg-studio-hover hover:text-studio-text"
                  }`}
                >
                  <span>{asp}</span>
                </button>
              );
            })}
          </div>
        </div>

        {source.kind === "reels" && creators.length > 0 && (
          <div className="px-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-studio-subtle">
              Creators
            </div>
            <div className="mt-2 space-y-0.5">
              <button
                onClick={() => setCreatorFilter("")}
                className={`flex w-full items-center justify-between rounded-md px-2 py-1 text-xs transition-colors ${
                  creatorFilter === ""
                    ? "bg-studio-hover text-white"
                    : "text-studio-muted hover:bg-studio-hover"
                }`}
              >
                <span>All creators</span>
              </button>
              {creators.slice(0, 30).map((c) => (
                <button
                  key={c.handle}
                  onClick={() => setCreatorFilter(c.handle)}
                  className={`flex w-full items-center justify-between rounded-md px-2 py-1 text-xs transition-colors ${
                    creatorFilter === c.handle
                      ? "bg-studio-hover text-white"
                      : "text-studio-muted hover:bg-studio-hover"
                  }`}
                >
                  <span className="truncate">@{c.handle}</span>
                  <span className="text-studio-subtle">{c.reel_count}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top bar */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-studio-line bg-studio-panel/80 px-5">
          <div className="flex min-w-0 items-center gap-1.5 text-sm font-medium text-studio-text">
            {source.kind === "reels" && (
              <>
                <span>Instagram Reels</span>
                {creatorFilter && (
                  <>
                    <ChevronRight className="h-4 w-4 text-studio-subtle" />
                    <span className="text-indigo-300">@{creatorFilter}</span>
                  </>
                )}
              </>
            )}
            {source.kind === "reviewed" && <span>Reviewed Library</span>}
            {source.kind === "aspect" && (
              <>
                <span>Collections</span>
                <ChevronRight className="h-4 w-4 text-studio-subtle" />
                <span className="capitalize text-indigo-300">{source.aspect}</span>
              </>
            )}
            {source.kind === "dropbox" && (
              <div className="flex items-center gap-1">
                <button
                  onClick={() => setSource({ kind: "dropbox", path: "" })}
                  className="text-studio-muted hover:text-white"
                >
                  Instagram Reference
                </button>
                {breadcrumbs.map((part, idx) => {
                  const p = breadcrumbs.slice(0, idx + 1).join("/");
                  return (
                    <span key={p} className="flex items-center gap-1">
                      <ChevronRight className="h-3.5 w-3.5 text-studio-subtle" />
                      <button
                        onClick={() => setSource({ kind: "dropbox", path: p })}
                        className={idx === breadcrumbs.length - 1 ? "text-white" : "text-studio-muted hover:text-white"}
                      >
                        {part}
                      </button>
                    </span>
                  );
                })}
              </div>
            )}
          </div>

          <div className="flex items-center gap-2.5">
            {source.kind !== "dropbox" && (
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-studio-subtle" />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter by caption, script, handle..."
                  className="h-8 w-60 rounded-md border border-studio-line bg-studio-card pl-8 pr-3 text-xs text-studio-text placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
                />
              </div>
            )}

            {source.kind === "reels" && (
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="h-8 rounded-md border border-studio-line bg-studio-card px-2.5 text-xs text-studio-text focus:border-studio-accent focus:outline-none"
              >
                <option value="outlier_ratio">Outlier Ratio</option>
                <option value="views">Most Views</option>
                <option value="recent">Most Recent</option>
              </select>
            )}

            {(source.kind === "reviewed" || source.kind === "aspect") && (
              <select
                value={mediaFilter}
                onChange={(e) => setMediaFilter(e.target.value as "" | "video" | "image")}
                className="h-8 rounded-md border border-studio-line bg-studio-card px-2.5 text-xs text-studio-text focus:border-studio-accent focus:outline-none"
              >
                <option value="">All Media</option>
                <option value="video">Videos</option>
                <option value="image">Images</option>
              </select>
            )}

            <button
              onClick={() => setUploadOpen(true)}
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-studio-accent px-3 text-xs font-medium text-white transition-colors hover:bg-studio-accent-hover"
            >
              <Upload className="h-3.5 w-3.5" /> Upload
            </button>
          </div>
        </header>

        {/* Grid body */}
        <div className="flex-1 overflow-y-auto p-5">
          {error && (
            <div className="mb-4 flex items-center justify-between rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
              <span>{error}</span>
              <button onClick={() => setError(null)}>
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {notice && (
            <div className="mb-4 flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
              <span>{notice}</span>
              <button onClick={() => setNotice(null)}>
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {loading ? (
            <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading...
            </div>
          ) : source.kind === "reels" ? (
            reels.length === 0 ? (
              <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
                No reels match this filter.
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
                {reels.map((r) => (
                  <div
                    key={r.shortcode}
                    onClick={() => handleOpenReel(r.shortcode)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        void handleOpenReel(r.shortcode);
                      }
                    }}
                    className={`group relative flex cursor-pointer flex-col overflow-hidden rounded-lg border border-studio-line bg-studio-card text-left transition-all hover:border-studio-accent/70 hover:bg-studio-hover ${
                      openingKey === r.shortcode ? "pointer-events-none opacity-75" : ""
                    }`}
                  >
                    <button
                      type="button"
                      title="Delete video"
                      onClick={(e) => {
                        e.stopPropagation();
                        setDeleteTarget({
                          kind: "reel",
                          shortcode: r.shortcode,
                          title: (r.caption || `@${r.creator_handle} ${r.shortcode}`).slice(0, 90),
                          dropboxPath: r.dropbox_path,
                          assetId: r.asset_id,
                        });
                      }}
                      className="absolute right-2 top-2 z-10 flex h-7 w-7 items-center justify-center rounded-md bg-black/70 text-gray-300 opacity-0 transition-opacity hover:bg-rose-600 hover:text-white group-hover:opacity-100"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>

                    <div className="relative flex aspect-[9/11] w-full flex-col justify-between bg-gradient-to-br from-[#191C2B] to-[#0F111A] p-3">
                      <div className="flex items-start justify-between gap-2 pr-7">
                        <span className="truncate rounded bg-black/50 px-1.5 py-0.5 text-[10px] font-medium text-gray-200">
                          @{r.creator_handle}
                        </span>
                        {r.outlier_ratio != null && (
                          <span className="shrink-0 rounded bg-amber-500/20 px-1.5 py-0.5 timecode-chip text-[10px] font-semibold text-amber-300">
                            {r.outlier_ratio.toFixed(1)}x
                          </span>
                        )}
                      </div>

                      <div className="my-auto line-clamp-4 text-xs leading-relaxed text-gray-300/90">
                        {r.caption || r.shortcode}
                      </div>

                      <div className="flex items-center justify-between gap-2">
                        <span className="timecode-chip rounded bg-black/60 px-1.5 py-0.5 text-[10px] text-gray-200">
                          {r.duration_seconds ? formatTimecode(r.duration_seconds, false) : "Reel"}
                        </span>
                        {openingKey === r.shortcode ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-300" />
                        ) : (
                          <StatusBadge status={r.review_status} count={r.moment_count} />
                        )}
                      </div>
                    </div>

                    <div className="space-y-1.5 border-t border-studio-line p-2.5">
                      <div className="flex items-center justify-between text-[11px] text-studio-muted">
                        <span>{formatCount(r.views)} views</span>
                        <span>{r.cuts_per_minute ? `${r.cuts_per_minute} cpm` : r.visual_format?.replaceAll("_", " ") || "-"}</span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )
          ) : source.kind === "dropbox" ? (
            dropboxEntries.length === 0 ? (
              <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
                This folder is empty or not synced locally.
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
                {dropboxEntries.map((entry) => (
                  <div
                    key={entry.path}
                    onClick={() => void handleOpenDropbox(entry)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        void handleOpenDropbox(entry);
                      }
                    }}
                    className="group relative flex cursor-pointer flex-col gap-2 rounded-lg border border-studio-line bg-studio-card p-3 text-left transition-colors hover:border-studio-accent/70 hover:bg-studio-hover"
                  >
                    {!entry.is_dir && (
                      <button
                        type="button"
                        title="Delete file"
                        onClick={(e) => {
                          e.stopPropagation();
                          setDeleteTarget({
                            kind: "dropbox",
                            path: entry.path,
                            title: entry.name,
                            assetId: entry.asset_id,
                          });
                        }}
                        className="absolute right-2 top-2 z-10 flex h-6 w-6 items-center justify-center rounded-md bg-black/70 text-gray-300 opacity-0 transition-opacity hover:bg-rose-600 hover:text-white group-hover:opacity-100"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                    <div className="flex items-center justify-between pr-6">
                      {entry.is_dir ? (
                        <Folder className="h-6 w-6 text-indigo-300" />
                      ) : entry.media_type === "image" ? (
                        <ImageIcon className="h-6 w-6 text-emerald-300" />
                      ) : (
                        <Film className="h-6 w-6 text-amber-300" />
                      )}
                      {openingKey === entry.path ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-300" />
                      ) : (
                        <StatusBadge status={entry.review_status} count={entry.moment_count} />
                      )}
                    </div>
                    <div className="truncate text-xs font-medium text-studio-text">{entry.name}</div>
                    {!entry.is_dir && (
                      <div className="text-[10px] text-studio-subtle">{formatBytes(entry.size_bytes)}</div>
                    )}
                  </div>
                ))}
              </div>
            )
          ) : assets.length === 0 ? (
            <div className="flex h-64 flex-col items-center justify-center gap-2 text-sm text-studio-muted">
              <p>No reviewed assets here yet.</p>
              <button
                onClick={() => setSource({ kind: "reels" })}
                className="text-xs text-indigo-300 hover:underline"
              >
                Browse Instagram Reels to start a review
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
              {assets.map((a) => (
                <div
                  key={a.id}
                  onClick={() => onOpenAssetId(a.id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onOpenAssetId(a.id);
                    }
                  }}
                  className="group relative cursor-pointer overflow-hidden rounded-lg border border-studio-line bg-studio-card text-left transition-all hover:border-studio-accent/70 hover:bg-studio-hover"
                >
                  <button
                    type="button"
                    title="Delete video"
                    onClick={(e) => {
                      e.stopPropagation();
                      setDeleteTarget({
                        kind: "asset",
                        assetId: a.id,
                        title: a.title,
                        dropboxPath: a.dropbox_path,
                      });
                    }}
                    className="absolute right-2 top-2 z-10 flex h-7 w-7 items-center justify-center rounded-md bg-black/70 text-gray-300 opacity-0 transition-opacity hover:bg-rose-600 hover:text-white group-hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>

                  <div className="relative flex aspect-[9/11] w-full items-center justify-center bg-[#090A10]">
                    {a.thumbnail_url ? (
                      <img
                        src={a.thumbnail_url}
                        alt={a.title}
                        className="h-full w-full object-cover"
                      />
                    ) : a.media_type === "image" ? (
                      <ImageIcon className="h-8 w-8 text-studio-subtle" />
                    ) : (
                      <Film className="h-8 w-8 text-studio-subtle" />
                    )}
                    <div className="absolute bottom-2 left-2 right-2 flex items-center justify-between">
                      <span className="timecode-chip rounded bg-black/75 px-1.5 py-0.5 text-[10px] text-white">
                        {a.media_type === "image"
                          ? "IMG"
                          : a.duration_seconds
                            ? formatTimecode(a.duration_seconds, false)
                            : "VIDEO"}
                      </span>
                      <StatusBadge status={a.review_status} count={a.moment_count} />
                    </div>
                  </div>
                  <div className="space-y-1 border-t border-studio-line p-2.5">
                    <div className="truncate text-xs font-medium text-studio-text">{a.title}</div>
                    <div className="truncate text-[10px] text-studio-subtle">
                      {a.creator_handle ? `@${a.creator_handle}` : a.source_type}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {deleteTarget && (
        <DeleteVideoModal
          title={deleteTarget.title}
          dropboxPath={
            deleteTarget.kind === "dropbox"
              ? `Instagram Reference/${deleteTarget.path}`
              : deleteTarget.dropboxPath
          }
          allowLibraryOnly={deleteTarget.kind !== "dropbox" || deleteTarget.assetId !== null}
          onClose={() => setDeleteTarget(null)}
          onConfirm={handleConfirmDelete}
        />
      )}

      {/* Upload Modal */}
      {uploadOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div className="w-full max-w-md rounded-xl border border-studio-line bg-studio-panel p-5 shadow-2xl">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Upload Video or Reference Image</h2>
              <button onClick={() => setUploadOpen(false)} className="text-studio-muted hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const f = e.dataTransfer.files?.[0];
                if (f) {
                  setUploadFile(f);
                  if (!uploadTitle) setUploadTitle(f.name.replace(/\.[^.]+$/, ""));
                }
              }}
              className={`flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-8 text-center transition-colors ${
                dragActive
                  ? "border-studio-accent bg-studio-accent/10"
                  : "border-studio-line bg-studio-card"
              }`}
            >
              <Upload className="h-7 w-7 text-studio-subtle" />
              <div className="text-xs text-studio-muted">
                {uploadFile ? (
                  <span className="font-medium text-white">
                    {uploadFile.name} ({formatBytes(uploadFile.size)})
                  </span>
                ) : (
                  "Drag & drop .mp4, .mov, .jpg, .png, or .webp here"
                )}
              </div>
              <label className="mt-2 cursor-pointer rounded-md border border-studio-line bg-studio-hover px-3 py-1.5 text-xs text-white hover:bg-studio-line">
                Choose File
                <input
                  type="file"
                  accept="video/mp4,video/quicktime,video/webm,image/jpeg,image/png,image/webp"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) {
                      setUploadFile(f);
                      if (!uploadTitle) setUploadTitle(f.name.replace(/\.[^.]+$/, ""));
                    }
                  }}
                />
              </label>
            </div>

            <div className="mt-4">
              <label className="mb-1 block text-[11px] font-medium text-studio-muted">Title</label>
              <input
                value={uploadTitle}
                onChange={(e) => setUploadTitle(e.target.value)}
                placeholder="Optional label"
                className="w-full rounded-md border border-studio-line bg-studio-card px-3 py-2 text-xs text-white focus:border-studio-accent focus:outline-none"
              />
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <button
                onClick={() => setUploadOpen(false)}
                className="rounded-md px-3 py-1.5 text-xs text-studio-muted hover:text-white"
              >
                Cancel
              </button>
              <button
                onClick={handleUploadSubmit}
                disabled={!uploadFile || uploading}
                className="inline-flex items-center gap-1.5 rounded-md bg-studio-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-studio-accent-hover disabled:opacity-50"
              >
                {uploading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Upload to Dropbox & Open
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
