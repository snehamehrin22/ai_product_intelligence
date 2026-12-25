import {
  ArrowLeft,
  CheckCircle2,
  Download,
  Loader2,
  MapPin,
  Mic,
  MicOff,
  Pause,
  Play,
  Repeat,
  Save,
  Search,
  Sparkles,
  Square,
  Trash2,
  Volume2,
  VolumeX,
  Wand2,
  X,
  AlertCircle,
  Grid3x3,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import { DeleteVideoModal } from "./DeleteVideoModal";
import {
  ASPECT_CHOICES,
  type AssetDetailResponse,
  type ExportFormat,
  type MomentDraft,
  type MomentRecord,
} from "../types";
import { ASPECT_BAR_COLORS, ASPECT_COLORS, formatTimecode, round2, snapWindow } from "../utils/time";

interface ReviewStudioViewProps {
  asset: AssetDetailResponse;
  initialSeekSeconds?: number | null;
  onBack: () => void;
  onFindSimilar: (momentId: string) => void;
  onAssetUpdated: (asset: AssetDetailResponse) => void;
}

interface StoredDraftState {
  overallNote: string;
  drafts: MomentDraft[];
  deletedIds: string[];
}

function recordToDraft(m: MomentRecord): MomentDraft {
  return {
    localId: m.id,
    id: m.id,
    start_seconds: m.start_seconds,
    end_seconds: m.end_seconds,
    pause_seconds: m.pause_seconds,
    pin_x: m.pin_x,
    pin_y: m.pin_y,
    note_text: m.note_text,
    voice_transcript: m.voice_transcript,
    aspects: m.aspects,
    transcript_excerpt: m.transcript_excerpt,
    dirty: false,
    isNew: false,
    keyframe_url: m.keyframe_url,
    ai_visual_breakdown: m.ai_visual_breakdown,
    exported_dropbox_path: m.exported_dropbox_path,
    indexing_status: m.indexing_status,
    indexing_error: m.indexing_error,
  };
}

function draftStorageKey(assetId: string) {
  return `taste_studio_draft_${assetId}`;
}

export function ReviewStudioView({
  asset: initialAsset,
  initialSeekSeconds,
  onBack,
  onFindSimilar,
  onAssetUpdated,
}: ReviewStudioViewProps) {
  const [asset, setAsset] = useState<AssetDetailResponse>(initialAsset);
  const [rightTab, setRightTab] = useState<"moments" | "transcript" | "fields">("moments");

  // Load local drafts if present so refresh never loses unsaved notes
  const loadInitialDraftState = useCallback((): StoredDraftState => {
    try {
      const raw = localStorage.getItem(draftStorageKey(initialAsset.id));
      if (raw) {
        const parsed = JSON.parse(raw) as StoredDraftState;
        if (parsed && Array.isArray(parsed.drafts)) {
          return parsed;
        }
      }
    } catch {
      // ignore corrupted localStorage
    }
    return {
      overallNote: initialAsset.overall_note || "",
      drafts: initialAsset.moments.map(recordToDraft),
      deletedIds: [],
    };
  }, [initialAsset.id, initialAsset.moments, initialAsset.overall_note]);

  const [overallNote, setOverallNote] = useState(() => loadInitialDraftState().overallNote);
  const [drafts, setDrafts] = useState<MomentDraft[]>(() => loadInitialDraftState().drafts);
  const [deletedIds, setDeletedIds] = useState<string[]>(() => loadInitialDraftState().deletedIds);

  // Player state
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const scrubberRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);

  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(initialAsset.duration_seconds || 0);
  const [loopActive, setLoopActive] = useState(false);
  const [pinMode, setPinMode] = useState(false);
  const [showGuides, setShowGuides] = useState(false);
  const [draggingHandle, setDraggingHandle] = useState<"in" | "out" | "scrub" | null>(null);

  // Active composer state (instant draft entry)
  const [inPoint, setInPoint] = useState(0);
  const [outPoint, setOutPoint] = useState(Math.min(initialAsset.duration_seconds || 4, 4));
  const [pausePoint, setPausePoint] = useState(0);
  const [pinPos, setPinPos] = useState<{ x: number; y: number } | null>(null);
  const [noteText, setNoteText] = useState("");
  const [voiceTranscript, setVoiceTranscript] = useState<string | null>(null);
  const [selectedAspects, setSelectedAspects] = useState<string[]>([]);
  const [activeExcerpt, setActiveExcerpt] = useState("");
  const [editingLocalId, setEditingLocalId] = useState<string | null>(null);

  // Voice recording (MediaRecorder -> Whisper)
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);

  // Saving / analyzing / exporting / feedback
  const [savingReview, setSavingReview] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [exportingId, setExportingId] = useState<string | null>(null);
  const [transcriptQuery, setTranscriptQuery] = useState("");
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [mediaError, setMediaError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    setMediaError(null);
  }, [asset.id]);

  const showToast = useCallback((kind: "ok" | "err", text: string) => {
    setToast({ kind, text });
    setTimeout(() => setToast((prev) => (prev?.text === text ? null : prev)), 3500);
  }, []);

  const unsavedCount = useMemo(() => {
    const dirtyCount = drafts.filter((d) => d.dirty || d.isNew).length;
    const noteDirty = overallNote !== (asset.overall_note || "") ? 1 : 0;
    return dirtyCount + deletedIds.length + noteDirty;
  }, [drafts, deletedIds.length, overallNote, asset.overall_note]);

  // Persist drafts in localStorage whenever they change (zero server spend until Save Review)
  useEffect(() => {
    try {
      if (unsavedCount > 0) {
        const state: StoredDraftState = { overallNote, drafts, deletedIds };
        localStorage.setItem(draftStorageKey(asset.id), JSON.stringify(state));
      } else {
        localStorage.removeItem(draftStorageKey(asset.id));
      }
    } catch {
      // ignore quota errors
    }
  }, [asset.id, drafts, deletedIds, overallNote, unsavedCount]);

  // Poll asset while background indexing is active after batch Save Review
  useEffect(() => {
    if (asset.review_status !== "indexing") return;
    const timer = setInterval(async () => {
      try {
        const fresh = await api.getAsset(asset.id);
        setAsset(fresh);
        onAssetUpdated(fresh);
        if (unsavedCount === 0) {
          setDrafts(fresh.moments.map(recordToDraft));
        } else {
          // Merge server thumbnails/breakdowns onto non-dirty items
          setDrafts((prev) =>
            prev.map((d) => {
              if (!d.id || d.dirty) return d;
              const match = fresh.moments.find((m) => m.id === d.id);
              return match ? recordToDraft(match) : d;
            }),
          );
        }
        if (fresh.review_status === "indexed") {
          showToast("ok", `Indexed ${fresh.moments.length} moments.`);
        } else if (fresh.review_status === "failed") {
          showToast("err", fresh.review_error || "Indexing failed.");
        }
      } catch {
        // transient poll failure
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [asset.id, asset.review_status, onAssetUpdated, showToast, unsavedCount]);

  // Seek to initialSeekSeconds when jumping from Search
  useEffect(() => {
    if (initialSeekSeconds == null || asset.media_type !== "video") return;
    const v = videoRef.current;
    if (!v) return;
    const seek = () => {
      v.currentTime = Math.max(0, initialSeekSeconds);
      setCurrentTime(initialSeekSeconds);
      setPausePoint(initialSeekSeconds);
      const win = snapWindow(
        initialSeekSeconds,
        v.duration || duration || 10,
        asset.transcript_segments,
        asset.scene_cuts,
      );
      setInPoint(win.start);
      setOutPoint(win.end);
      setActiveExcerpt(win.excerpt);
    };
    if (v.readyState >= 1) seek();
    else v.addEventListener("loadedmetadata", seek, { once: true });
  }, [initialSeekSeconds, asset.media_type, asset.scene_cuts, asset.transcript_segments, duration]);

  // Loop enforcement during playback
  useEffect(() => {
    if (!loopActive || !playing || asset.media_type !== "video") return;
    const v = videoRef.current;
    if (!v) return;
    if (currentTime >= outPoint && outPoint > inPoint + 0.1) {
      v.currentTime = inPoint;
      setCurrentTime(inPoint);
    }
  }, [currentTime, loopActive, playing, inPoint, outPoint, asset.media_type]);

  const snapComposerToTime = useCallback(
    (t: number) => {
      const dur = videoRef.current?.duration || duration || t + 2;
      const win = snapWindow(t, dur, asset.transcript_segments, asset.scene_cuts);
      setPausePoint(round2(t));
      setInPoint(win.start);
      setOutPoint(win.end);
      setActiveExcerpt(win.excerpt);
    },
    [asset.scene_cuts, asset.transcript_segments, duration],
  );

  const togglePlayPause = useCallback(() => {
    const v = videoRef.current;
    if (!v || asset.media_type !== "video") return;
    if (v.paused) {
      if (loopActive && (v.currentTime < inPoint || v.currentTime >= outPoint)) {
        v.currentTime = inPoint;
      }
      void v.play();
    } else {
      v.pause();
      const t = v.currentTime;
      setCurrentTime(t);
      snapComposerToTime(t);
      requestAnimationFrame(() => composerRef.current?.focus());
    }
  }, [asset.media_type, inPoint, outPoint, loopActive, snapComposerToTime]);

  const seekTo = useCallback((seconds: number) => {
    const dur = videoRef.current?.duration || duration || 1000;
    const clamped = Math.max(0, Math.min(dur, seconds));
    if (videoRef.current) videoRef.current.currentTime = clamped;
    setCurrentTime(clamped);
  }, [duration]);

  // Voice recording toggle (R)
  const toggleRecording = useCallback(async () => {
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      setRecording(false);
      return;
    }
    try {
      if (videoRef.current && !videoRef.current.paused) {
        videoRef.current.pause();
        snapComposerToTime(videoRef.current.currentTime);
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferred = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "audio/mp4";
      const recorder = new MediaRecorder(stream, { mimeType: preferred });
      chunksRef.current = [];
      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop());
        const blob = new Blob(chunksRef.current, { type: preferred });
        if (blob.size < 100) return;
        setTranscribing(true);
        try {
          const ext = preferred.includes("mp4") ? "m4a" : "webm";
          const res = await api.transcribeVoice(blob, `note.${ext}`);
          if (res.text) {
            setVoiceTranscript((prev) => (prev ? `${prev} ${res.text}` : res.text));
            setNoteText((prev) => (prev.trim() ? `${prev.trim()} ${res.text}` : res.text));
            composerRef.current?.focus();
          }
        } catch (err) {
          showToast("err", err instanceof Error ? err.message : "Voice transcription failed");
        } finally {
          setTranscribing(false);
        }
      };
      recorderRef.current = recorder;
      recorder.start();
      setRecording(true);
    } catch {
      showToast("err", "Microphone permission denied or unavailable.");
    }
  }, [recording, showToast, snapComposerToTime]);

  // Global keyboard shortcuts (guarded when typing in inputs/textareas)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inField =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);

      if (e.key === "Escape") {
        if (inField && target) target.blur();
        setPinMode(false);
        return;
      }

      if (inField) return;

      if (e.code === "Space") {
        e.preventDefault();
        togglePlayPause();
      } else if (e.key.toLowerCase() === "i") {
        setInPoint(round2(currentTime));
        if (currentTime > outPoint) setOutPoint(round2(currentTime + 0.5));
      } else if (e.key.toLowerCase() === "o") {
        setOutPoint(round2(Math.max(inPoint, currentTime)));
      } else if (e.key.toLowerCase() === "l") {
        setLoopActive((prev) => !prev);
      } else if (e.key.toLowerCase() === "m") {
        setMuted((prev) => !prev);
      } else if (e.key.toLowerCase() === "r") {
        e.preventDefault();
        void toggleRecording();
      } else if (e.key === ",") {
        e.preventDefault();
        seekTo(currentTime - 0.1);
      } else if (e.key === ".") {
        e.preventDefault();
        seekTo(currentTime + 0.1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [currentTime, inPoint, outPoint, seekTo, togglePlayPause, toggleRecording]);

  // Scrubber & In/Out handle drag logic
  useEffect(() => {
    if (!draggingHandle) return;
    const onMove = (e: MouseEvent) => {
      const rect = scrubberRef.current?.getBoundingClientRect();
      if (!rect || duration <= 0) return;
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const t = round2(ratio * duration);
      if (draggingHandle === "scrub") {
        seekTo(t);
      } else if (draggingHandle === "in") {
        setInPoint(Math.min(t, outPoint));
        seekTo(Math.min(t, outPoint));
      } else {
        setOutPoint(Math.max(t, inPoint));
        seekTo(Math.max(t, inPoint));
      }
    };
    const onUp = () => setDraggingHandle(null);
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [draggingHandle, duration, inPoint, outPoint, seekTo]);

  // Add or update draft moment locally (no server call!)
  const handleAddOrUpdateDraft = () => {
    const cleanNote = noteText.trim();
    if (!cleanNote && selectedAspects.length === 0 && !pinPos) {
      showToast("err", "Type/speak a note, pick an aspect, or drop a pin first.");
      return;
    }
    const start = asset.media_type === "image" ? 0 : round2(Math.min(inPoint, outPoint));
    const end = asset.media_type === "image" ? 0 : round2(Math.max(inPoint, outPoint));
    const pause = asset.media_type === "image" ? 0 : round2(Math.min(Math.max(pausePoint, start), end || pausePoint));

    if (editingLocalId) {
      setDrafts((prev) =>
        prev
          .map((d) =>
            d.localId === editingLocalId
              ? {
                  ...d,
                  start_seconds: start,
                  end_seconds: end,
                  pause_seconds: pause,
                  pin_x: pinPos?.x ?? null,
                  pin_y: pinPos?.y ?? null,
                  note_text: cleanNote,
                  voice_transcript: voiceTranscript,
                  aspects: [...selectedAspects],
                  transcript_excerpt: activeExcerpt,
                  dirty: true,
                }
              : d,
          )
          .sort((a, b) => a.start_seconds - b.start_seconds),
      );
      setEditingLocalId(null);
      showToast("ok", "Draft updated — click Save Review when done.");
    } else {
      const localId = `draft-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const newDraft: MomentDraft = {
        localId,
        start_seconds: start,
        end_seconds: end,
        pause_seconds: pause,
        pin_x: pinPos?.x ?? null,
        pin_y: pinPos?.y ?? null,
        note_text: cleanNote,
        voice_transcript: voiceTranscript,
        aspects: [...selectedAspects],
        transcript_excerpt: activeExcerpt,
        dirty: true,
        isNew: true,
      };
      setDrafts((prev) => [...prev, newDraft].sort((a, b) => a.start_seconds - b.start_seconds));
      showToast("ok", "Added draft moment.");
    }

    setNoteText("");
    setVoiceTranscript(null);
    setPinPos(null);
    setPinMode(false);
    setSelectedAspects([]);
    setActiveExcerpt("");
    composerRef.current?.blur();
  };

  const handleEditDraft = (d: MomentDraft) => {
    setEditingLocalId(d.localId);
    setInPoint(d.start_seconds);
    setOutPoint(d.end_seconds);
    setPausePoint(d.pause_seconds);
    setPinPos(d.pin_x != null && d.pin_y != null ? { x: d.pin_x, y: d.pin_y } : null);
    setNoteText(d.note_text);
    setVoiceTranscript(d.voice_transcript);
    setSelectedAspects(d.aspects);
    setActiveExcerpt(d.transcript_excerpt);
    if (asset.media_type === "video") seekTo(d.start_seconds);
    setRightTab("moments");
    requestAnimationFrame(() => composerRef.current?.focus());
  };

  const handleDeleteDraft = (d: MomentDraft) => {
    if (d.id) {
      setDeletedIds((prev) => (prev.includes(d.id!) ? prev : [...prev, d.id!]));
    }
    setDrafts((prev) => prev.filter((item) => item.localId !== d.localId));
    if (editingLocalId === d.localId) setEditingLocalId(null);
  };

  const handleDiscardDrafts = () => {
    localStorage.removeItem(draftStorageKey(asset.id));
    setOverallNote(asset.overall_note || "");
    setDrafts(asset.moments.map(recordToDraft));
    setDeletedIds([]);
    setEditingLocalId(null);
    showToast("ok", "Unsaved drafts discarded.");
  };

  // Single BATCH Save Review at the end of the video
  const handleSaveReview = async () => {
    setSavingReview(true);
    try {
      const res = await api.saveReview(asset.id, {
        overall_note: overallNote,
        moments: drafts.map((d) => ({
          id: d.id,
          start_seconds: d.start_seconds,
          end_seconds: d.end_seconds,
          pause_seconds: d.pause_seconds,
          pin_x: d.pin_x,
          pin_y: d.pin_y,
          note_text: d.note_text,
          voice_transcript: d.voice_transcript,
          aspects: d.aspects,
          transcript_excerpt: d.transcript_excerpt,
        })),
        delete_moment_ids: deletedIds,
      });
      localStorage.removeItem(draftStorageKey(asset.id));
      const updatedDetail: AssetDetailResponse = {
        ...asset,
        ...res.asset,
        stream_url: asset.stream_url,
        moments: res.moments,
        ig_metadata: asset.ig_metadata,
      };
      setAsset(updatedDetail);
      onAssetUpdated(updatedDetail);
      setOverallNote(res.asset.overall_note || "");
      setDrafts(res.moments.map(recordToDraft));
      setDeletedIds([]);
      setEditingLocalId(null);
      showToast(
        "ok",
        res.queued_for_indexing > 0
          ? `Saved! Indexing ${res.queued_for_indexing} moment(s) in background...`
          : "Review saved.",
      );
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Failed to save review");
    } finally {
      setSavingReview(false);
    }
  };

  const handleAnalyzeMedia = async () => {
    setAnalyzing(true);
    try {
      const fresh = await api.analyzeAsset(asset.id);
      setAsset(fresh);
      onAssetUpdated(fresh);
      showToast("ok", `Detected ${fresh.scene_cuts.length} cuts & ${fresh.transcript_segments.length} lines.`);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Analysis failed");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleExportMoment = async (momentId: string, fmt: ExportFormat) => {
    setExportingId(`${momentId}:${fmt}`);
    try {
      const rec = await api.exportMoment(momentId, fmt);
      setDrafts((prev) =>
        prev.map((d) => (d.id === momentId ? { ...d, exported_dropbox_path: rec.dropbox_path } : d)),
      );
      showToast("ok", `Exported ${fmt.toUpperCase()} to Dropbox (${rec.primary_aspect}/).`);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Export failed");
    } finally {
      setExportingId(null);
    }
  };

  const handleStageClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (asset.media_type === "video" && !pinMode) {
      togglePlayPause();
      return;
    }
    const rect = stageRef.current?.getBoundingClientRect();
    if (!rect) return;
    const x = round2(Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)));
    const y = round2(Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)));
    if (videoRef.current && !videoRef.current.paused) {
      videoRef.current.pause();
      snapComposerToTime(videoRef.current.currentTime);
    }
    setPinPos({ x, y });
    requestAnimationFrame(() => composerRef.current?.focus());
  };

  const filteredSegments = useMemo(() => {
    const q = transcriptQuery.trim().toLowerCase();
    if (!q) return asset.transcript_segments;
    return asset.transcript_segments.filter((s) => s.text.toLowerCase().includes(q));
  }, [asset.transcript_segments, transcriptQuery]);

  const pct = (t: number) => (duration > 0 ? Math.max(0, Math.min(100, (t / duration) * 100)) : 0);

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden bg-studio-canvas">
      {/* Top Breadcrumb & Batch Save Review Bar */}
      <header className="flex h-12 shrink-0 items-center justify-between gap-4 border-b border-studio-line bg-studio-panel px-4">
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            onClick={onBack}
            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-studio-muted transition-colors hover:bg-studio-hover hover:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Library
          </button>
          <span className="text-studio-line">/</span>
          {asset.creator_handle && (
            <>
              <span className="text-xs text-indigo-300">@{asset.creator_handle}</span>
              <span className="text-studio-line">/</span>
            </>
          )}
          <h1 className="truncate text-sm font-medium text-white">{asset.title}</h1>
        </div>

        <div className="flex items-center gap-2">
          {asset.review_status === "indexing" && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-500/20 px-2.5 py-1 text-[11px] font-medium text-indigo-300">
              <Loader2 className="h-3 w-3 animate-spin" /> Indexing moments...
            </span>
          )}
          {asset.review_status === "indexed" && unsavedCount === 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-1 text-[11px] font-medium text-emerald-300">
              <CheckCircle2 className="h-3 w-3" /> Indexed
            </span>
          )}
          {asset.review_status === "failed" && (
            <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/20 px-2.5 py-1 text-[11px] font-medium text-rose-300">
              <AlertCircle className="h-3 w-3" /> Index failed
            </span>
          )}
          {unsavedCount > 0 && (
            <>
              <span className="rounded-full bg-amber-500/20 px-2.5 py-1 text-[11px] font-medium text-amber-300">
                {unsavedCount} unsaved {unsavedCount === 1 ? "change" : "changes"}
              </span>
              <button
                onClick={handleDiscardDrafts}
                className="rounded-md px-2 py-1 text-xs text-studio-muted hover:bg-studio-hover hover:text-white"
              >
                Discard
              </button>
            </>
          )}
          <button
            onClick={() => setDeleteModalOpen(true)}
            title="Delete video"
            className="inline-flex items-center gap-1 rounded-md border border-studio-line bg-studio-card px-2.5 py-1.5 text-xs text-studio-muted transition-colors hover:border-rose-500/50 hover:bg-rose-950/40 hover:text-rose-200"
          >
            <Trash2 className="h-3.5 w-3.5" /> Delete
          </button>

          <button
            onClick={handleSaveReview}
            disabled={savingReview || (unsavedCount === 0 && asset.review_status !== "failed")}
            className="inline-flex items-center gap-1.5 rounded-md bg-studio-accent px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-studio-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
          >
            {savingReview ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            Save Review ({drafts.length})
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Center Player / Image Stage */}
        <section className="flex min-w-0 flex-1 flex-col overflow-hidden bg-[#090A0F]">
          <div className="relative flex min-h-0 flex-1 items-center justify-center p-4">
            <div
              ref={stageRef}
              onClick={handleStageClick}
              className={`relative flex max-h-full max-w-full items-center justify-center overflow-hidden rounded-lg bg-black shadow-2xl ${
                pinMode || asset.media_type === "image" ? "cursor-crosshair" : "cursor-pointer"
              }`}
            >
              {asset.media_type === "video" ? (
                <video
                  ref={videoRef}
                  src={asset.stream_url}
                  playsInline
                  muted={muted}
                  className="max-h-[calc(100vh-14.5rem)] max-w-full object-contain"
                  onLoadedMetadata={(e) => {
                    const v = e.currentTarget;
                    if (v.duration && Number.isFinite(v.duration)) {
                      setDuration(v.duration);
                      setOutPoint((prev) => (prev > 0 && prev <= v.duration ? prev : Math.min(4, v.duration)));
                    }
                    v.playbackRate = speed;
                  }}
                  onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                  onPlay={() => setPlaying(true)}
                  onPause={() => setPlaying(false)}
                  onError={() => setMediaError("Could not load video stream. Try refreshing or check Dropbox permissions.")}
                />
              ) : (
                <img
                  src={asset.stream_url}
                  alt={asset.title}
                  className="max-h-[calc(100vh-12rem)] max-w-full select-none object-contain"
                  onError={() => setMediaError("Could not load image from Dropbox.")}
                />
              )}

              {mediaError && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/85 p-6 text-center">
                  <AlertCircle className="h-7 w-7 text-rose-400" />
                  <p className="max-w-xs text-xs text-rose-200">{mediaError}</p>
                </div>
              )}

              {/* Optional Instagram 9:16 Safe-Zone Guide Overlay */}
              {showGuides && asset.media_type === "video" && (
                <div className="pointer-events-none absolute inset-0 border border-white/20">
                  <div className="absolute inset-x-0 top-0 h-[12%] border-b border-dashed border-amber-400/50 bg-amber-400/5" />
                  <div className="absolute inset-x-0 bottom-0 h-[20%] border-t border-dashed border-amber-400/50 bg-amber-400/5" />
                  <div className="absolute bottom-[20%] right-0 top-[12%] w-[15%] border-l border-dashed border-amber-400/40" />
                </div>
              )}

              {/* Saved / Draft Numbered Pins */}
              {drafts.map((d, idx) => {
                if (d.pin_x == null || d.pin_y == null) return null;
                const nearTime =
                  asset.media_type === "image" || Math.abs(currentTime - d.pause_seconds) <= 1.2;
                if (!nearTime) return null;
                return (
                  <button
                    key={d.localId}
                    type="button"
                    onClick={(ev) => {
                      ev.stopPropagation();
                      handleEditDraft(d);
                    }}
                    style={{ left: `${d.pin_x * 100}%`, top: `${d.pin_y * 100}%` }}
                    title={d.note_text || `Moment #${idx + 1}`}
                    className={`absolute flex h-7 w-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border-2 text-xs font-bold shadow-lg transition-transform hover:scale-110 ${
                      d.dirty || d.isNew
                        ? "border-amber-200 bg-amber-500 text-black"
                        : "border-white bg-indigo-600 text-white"
                    }`}
                  >
                    {idx + 1}
                  </button>
                );
              })}

              {/* Pending Composer Pin */}
              {pinPos && (
                <div
                  style={{ left: `${pinPos.x * 100}%`, top: `${pinPos.y * 100}%` }}
                  className="pointer-events-none absolute flex h-6 w-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border-2 border-white bg-rose-500 text-white shadow-lg"
                >
                  <MapPin className="h-3.5 w-3.5" />
                </div>
              )}
            </div>
          </div>

          {/* Video Timeline Scrubber + Transport Controls */}
          {asset.media_type === "video" && (
            <div className="shrink-0 border-t border-studio-line bg-studio-panel px-4 pb-3 pt-2.5">
              {/* Timeline with scene cuts, moment spans & draggable In/Out handles */}
              <div
                ref={scrubberRef}
                onMouseDown={(e) => {
                  const rect = scrubberRef.current?.getBoundingClientRect();
                  if (!rect || duration <= 0) return;
                  const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
                  seekTo(ratio * duration);
                  setDraggingHandle("scrub");
                }}
                className="relative mb-3 h-7 cursor-pointer select-none rounded bg-studio-card"
              >
                {/* Scene cut ticks */}
                {asset.scene_cuts.map((c) => (
                  <div
                    key={c}
                    style={{ left: `${pct(c)}%` }}
                    className="pointer-events-none absolute bottom-0 top-0 w-px bg-white/15"
                  />
                ))}

                {/* Saved & Draft Moment Bars */}
                {drafts.map((d) => {
                  const left = pct(d.start_seconds);
                  const width = Math.max(1.2, pct(d.end_seconds) - left);
                  const color = ASPECT_BAR_COLORS[d.aspects[0]] || (d.isNew ? "#F59E0B" : "#6366F1");
                  return (
                    <div
                      key={d.localId}
                      style={{ left: `${left}%`, width: `${width}%`, backgroundColor: color }}
                      title={`${formatTimecode(d.start_seconds)} - ${formatTimecode(d.end_seconds)}: ${d.note_text}`}
                      className={`pointer-events-none absolute bottom-1 h-2 rounded-full ${
                        d.dirty || d.isNew ? "opacity-90 ring-1 ring-amber-200/70" : "opacity-65"
                      }`}
                    />
                  );
                })}

                {/* Active Composer In/Out Range Highlight */}
                <div
                  style={{
                    left: `${pct(inPoint)}%`,
                    width: `${Math.max(0.8, pct(outPoint) - pct(inPoint))}%`,
                  }}
                  className="pointer-events-none absolute top-0 h-full border-x-2 border-amber-400 bg-amber-400/15"
                />

                {/* Draggable In Handle */}
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.stopPropagation();
                    setDraggingHandle("in");
                  }}
                  style={{ left: `${pct(inPoint)}%` }}
                  title="Drag In point (I)"
                  className="absolute -top-0.5 z-10 h-8 w-2.5 -translate-x-1/2 cursor-ew-resize rounded-sm bg-amber-400 shadow"
                />

                {/* Draggable Out Handle */}
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.stopPropagation();
                    setDraggingHandle("out");
                  }}
                  style={{ left: `${pct(outPoint)}%` }}
                  title="Drag Out point (O)"
                  className="absolute -top-0.5 z-10 h-8 w-2.5 -translate-x-1/2 cursor-ew-resize rounded-sm bg-amber-400 shadow"
                />

                {/* Playhead */}
                <div
                  style={{ left: `${pct(currentTime)}%` }}
                  className="pointer-events-none absolute -top-1 z-20 h-9 w-0.5 -translate-x-1/2 bg-white"
                />
              </div>

              {/* Transport Bar */}
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <button
                    onClick={togglePlayPause}
                    title="Play/Pause (Space)"
                    className="flex h-8 w-8 items-center justify-center rounded-md bg-studio-card text-white hover:bg-studio-hover"
                  >
                    {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                  </button>

                  <button
                    onClick={() => setLoopActive((p) => !p)}
                    title="Loop In/Out range (L)"
                    className={`flex h-8 items-center gap-1 rounded-md px-2 text-xs transition-colors ${
                      loopActive
                        ? "bg-amber-500/20 text-amber-300 ring-1 ring-amber-400/50"
                        : "bg-studio-card text-studio-muted hover:text-white"
                    }`}
                  >
                    <Repeat className="h-3.5 w-3.5" />
                  </button>

                  <select
                    value={speed}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      setSpeed(val);
                      if (videoRef.current) videoRef.current.playbackRate = val;
                    }}
                    className="h-8 rounded-md bg-studio-card px-2 text-xs text-studio-text focus:outline-none"
                  >
                    <option value={0.5}>0.5x</option>
                    <option value={0.75}>0.75x</option>
                    <option value={1}>1x</option>
                    <option value={1.25}>1.25x</option>
                    <option value={1.5}>1.5x</option>
                  </select>

                  <button
                    onClick={() => setMuted((p) => !p)}
                    title="Mute (M)"
                    className="flex h-8 w-8 items-center justify-center rounded-md bg-studio-card text-studio-muted hover:text-white"
                  >
                    {muted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
                  </button>
                </div>

                <div className="timecode-chip text-xs text-studio-muted">
                  <span className="font-semibold text-white">{formatTimecode(currentTime)}</span>
                  <span className="mx-1 text-studio-subtle">/</span>
                  <span>{formatTimecode(duration)}</span>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => setPinMode((p) => !p)}
                    title="Drop pin on frame"
                    className={`inline-flex h-8 items-center gap-1 rounded-md px-2.5 text-xs transition-colors ${
                      pinMode
                        ? "bg-rose-500/20 text-rose-300 ring-1 ring-rose-400/50"
                        : "bg-studio-card text-studio-muted hover:text-white"
                    }`}
                  >
                    <MapPin className="h-3.5 w-3.5" /> Pin
                  </button>

                  <button
                    onClick={() => setShowGuides((p) => !p)}
                    title="9:16 Safe-zone guides"
                    className={`inline-flex h-8 items-center gap-1 rounded-md px-2 text-xs transition-colors ${
                      showGuides
                        ? "bg-amber-500/20 text-amber-300"
                        : "bg-studio-card text-studio-muted hover:text-white"
                    }`}
                  >
                    <Grid3x3 className="h-3.5 w-3.5" />
                  </button>

                  <button
                    onClick={handleAnalyzeMedia}
                    disabled={analyzing}
                    title="Detect scene cuts & transcribe video"
                    className="inline-flex h-8 items-center gap-1 rounded-md bg-studio-card px-2.5 text-xs text-studio-muted hover:bg-studio-hover hover:text-white disabled:opacity-50"
                  >
                    {analyzing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />}
                    Auto-Cut
                  </button>
                </div>
              </div>
            </div>
          )}
        </section>

        {/* Right Frame.io Sidebar (Moments | Transcript | Fields) */}
        <aside className="flex w-[380px] shrink-0 flex-col border-l border-studio-line bg-studio-panel">
          <div className="flex h-11 shrink-0 border-b border-studio-line px-2">
            {(
              [
                ["moments", `Moments (${drafts.length})`],
                ["transcript", "Transcript"],
                ["fields", "Fields"],
              ] as const
            ).map(([tab, label]) => (
              <button
                key={tab}
                onClick={() => setRightTab(tab)}
                className={`flex-1 border-b-2 text-xs font-medium transition-colors ${
                  rightTab === tab
                    ? "border-studio-accent text-white"
                    : "border-transparent text-studio-muted hover:text-studio-text"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {rightTab === "moments" && (
            <div className="flex min-h-0 flex-1 flex-col">
              {/* Overall Video Note */}
              <div className="border-b border-studio-line px-3 py-2.5">
                <input
                  value={overallNote}
                  onChange={(e) => setOverallNote(e.target.value)}
                  placeholder="Overall takeaway for this video/image..."
                  className="w-full rounded-md border border-studio-line bg-studio-card px-2.5 py-1.5 text-xs text-white placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
                />
              </div>

              {/* Scrollable Moments List */}
              <div className="flex-1 space-y-2.5 overflow-y-auto p-3">
                {drafts.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-studio-line p-6 text-center text-xs text-studio-subtle">
                    Hit <kbd className="rounded bg-studio-card px-1.5 py-0.5 text-gray-300">Space</kbd> to pause
                    when something catches your eye, speak or type what you like, then click{" "}
                    <strong className="text-gray-200">Save Review</strong> when you finish the whole video.
                  </div>
                ) : (
                  drafts.map((d, idx) => (
                    <div
                      key={d.localId}
                      className={`rounded-lg border p-2.5 transition-colors ${
                        editingLocalId === d.localId
                          ? "border-studio-accent bg-studio-accent/10"
                          : d.dirty || d.isNew
                            ? "border-amber-500/40 bg-studio-card"
                            : "border-studio-line bg-studio-card"
                      }`}
                    >
                      <div className="mb-1.5 flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-studio-hover text-[10px] font-bold text-white">
                            {idx + 1}
                          </span>
                          <button
                            onClick={() => {
                              if (asset.media_type === "video") {
                                setInPoint(d.start_seconds);
                                setOutPoint(d.end_seconds);
                                seekTo(d.start_seconds);
                                setLoopActive(true);
                              }
                            }}
                            className="timecode-chip rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300 hover:bg-amber-500/25"
                          >
                            {asset.media_type === "image"
                              ? "Image pin"
                              : `${formatTimecode(d.start_seconds)} → ${formatTimecode(d.end_seconds)}`}
                          </button>
                          {(d.dirty || d.isNew) && (
                            <span className="rounded bg-amber-500/20 px-1 py-0.5 text-[9px] font-semibold uppercase text-amber-300">
                              Draft
                            </span>
                          )}
                          {d.indexing_status === "indexed" && !d.dirty && (
                            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                          )}
                          {d.indexing_status === "indexing" && (
                            <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-400" />
                          )}
                        </div>
                        <div className="flex items-center gap-1">
                          <button
                            onClick={() => handleEditDraft(d)}
                            className="rounded px-1.5 py-0.5 text-[10px] text-studio-muted hover:bg-studio-hover hover:text-white"
                          >
                            Edit
                          </button>
                          <button
                            onClick={() => handleDeleteDraft(d)}
                            className="rounded p-1 text-studio-subtle hover:bg-rose-500/20 hover:text-rose-300"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </div>

                      <div className="flex gap-2.5">
                        {d.keyframe_url && (
                          <img
                            src={d.keyframe_url}
                            alt=""
                            className="h-14 w-12 shrink-0 rounded object-cover"
                          />
                        )}
                        <div className="min-w-0 flex-1">
                          <p className="text-xs leading-relaxed text-gray-200">
                            {d.note_text || <span className="italic text-studio-subtle">(no note text)</span>}
                          </p>
                          {d.aspects.length > 0 && (
                            <div className="mt-1.5 flex flex-wrap gap-1">
                              {d.aspects.map((asp) => (
                                <span
                                  key={asp}
                                  className={`rounded border px-1.5 py-0.5 text-[9px] font-medium capitalize ${
                                    ASPECT_COLORS[asp] || "border-studio-line text-studio-muted"
                                  }`}
                                >
                                  {asp}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>

                      {d.ai_visual_breakdown?.visual_summary && (
                        <p className="mt-2 border-t border-studio-line/70 pt-1.5 text-[11px] leading-snug text-studio-muted">
                          {d.ai_visual_breakdown.visual_summary}
                        </p>
                      )}

                      {d.id && !d.isNew && (
                        <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-studio-line/70 pt-2">
                          {(asset.media_type === "image" ? (["jpg"] as ExportFormat[]) : (["mp4", "mp3", "jpg"] as ExportFormat[])).map(
                            (fmt) => (
                              <button
                                key={fmt}
                                onClick={() => handleExportMoment(d.id!, fmt)}
                                disabled={exportingId === `${d.id}:${fmt}`}
                                className="inline-flex items-center gap-1 rounded bg-studio-hover px-2 py-0.5 text-[10px] font-medium uppercase text-gray-200 hover:bg-studio-line disabled:opacity-50"
                              >
                                {exportingId === `${d.id}:${fmt}` ? (
                                  <Loader2 className="h-2.5 w-2.5 animate-spin" />
                                ) : (
                                  <Download className="h-2.5 w-2.5" />
                                )}
                                {fmt}
                              </button>
                            ),
                          )}
                          {d.indexing_status === "indexed" && (
                            <button
                              onClick={() => onFindSimilar(d.id!)}
                              className="ml-auto inline-flex items-center gap-1 rounded bg-indigo-500/20 px-2 py-0.5 text-[10px] font-medium text-indigo-300 hover:bg-indigo-500/30"
                            >
                              <Sparkles className="h-2.5 w-2.5" /> Similar
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>

              {/* Pinned Frame.io-Style Composer */}
              <div className="shrink-0 border-t border-studio-line bg-[#11131C] p-3">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <span className="timecode-chip rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                      {asset.media_type === "image"
                        ? "Image"
                        : `${formatTimecode(inPoint)} → ${formatTimecode(outPoint)}`}
                    </span>
                    {asset.media_type === "video" && (
                      <>
                        <button
                          onClick={() => setInPoint(round2(Math.min(currentTime, outPoint)))}
                          className="rounded bg-studio-card px-1.5 py-0.5 text-[10px] text-studio-muted hover:text-white"
                        >
                          In
                        </button>
                        <button
                          onClick={() => setOutPoint(round2(Math.max(currentTime, inPoint)))}
                          className="rounded bg-studio-card px-1.5 py-0.5 text-[10px] text-studio-muted hover:text-white"
                        >
                          Out
                        </button>
                      </>
                    )}
                    {pinPos && (
                      <button
                        onClick={() => setPinPos(null)}
                        className="inline-flex items-center gap-0.5 rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-300"
                      >
                        Pin <X className="h-2.5 w-2.5" />
                      </button>
                    )}
                  </div>
                  {editingLocalId && (
                    <button
                      onClick={() => {
                        setEditingLocalId(null);
                        setNoteText("");
                        setSelectedAspects([]);
                        setPinPos(null);
                      }}
                      className="text-[10px] text-studio-subtle hover:text-white"
                    >
                      Cancel edit
                    </button>
                  )}
                </div>

                <textarea
                  ref={composerRef}
                  rows={2}
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  onKeyDown={(e) => {
                    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                      e.preventDefault();
                      handleAddOrUpdateDraft();
                    }
                  }}
                  placeholder="What do you like about this moment? (Cmd+Enter to add draft)"
                  className="w-full resize-none rounded-md border border-studio-line bg-studio-card p-2 text-xs text-white placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
                />

                <div className="mt-2 flex flex-wrap gap-1">
                  {ASPECT_CHOICES.map((asp) => {
                    const active = selectedAspects.includes(asp);
                    return (
                      <button
                        key={asp}
                        type="button"
                        onClick={() =>
                          setSelectedAspects((prev) =>
                            prev.includes(asp) ? prev.filter((x) => x !== asp) : [...prev, asp],
                          )
                        }
                        className={`rounded border px-1.5 py-0.5 text-[10px] capitalize transition-colors ${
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

                <div className="mt-2.5 flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => void toggleRecording()}
                    disabled={transcribing}
                    title="Record voice note (R)"
                    className={`inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium transition-colors ${
                      recording
                        ? "animate-pulse bg-rose-600 text-white"
                        : "bg-studio-card text-studio-muted hover:bg-studio-hover hover:text-white"
                    }`}
                  >
                    {transcribing ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" /> Transcribing...
                      </>
                    ) : recording ? (
                      <>
                        <Square className="h-3 w-3 fill-current" /> Stop
                      </>
                    ) : (
                      <>
                        {navigator.mediaDevices ? <Mic className="h-3.5 w-3.5" /> : <MicOff className="h-3.5 w-3.5" />}
                        Speak (R)
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={handleAddOrUpdateDraft}
                    className="h-8 rounded-md bg-amber-500 px-3 text-xs font-semibold text-black transition-colors hover:bg-amber-400"
                  >
                    {editingLocalId ? "Update Draft" : "Add Draft"}
                  </button>
                </div>
              </div>
            </div>
          )}

          {rightTab === "transcript" && (
            <div className="flex min-h-0 flex-1 flex-col">
              <div className="border-b border-studio-line p-2.5">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-studio-subtle" />
                  <input
                    value={transcriptQuery}
                    onChange={(e) => setTranscriptQuery(e.target.value)}
                    placeholder="Search spoken lines..."
                    className="h-8 w-full rounded-md border border-studio-line bg-studio-card pl-8 pr-2 text-xs text-white placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
                  />
                </div>
              </div>
              <div className="flex-1 space-y-1 overflow-y-auto p-2.5">
                {filteredSegments.length === 0 ? (
                  <div className="p-6 text-center text-xs text-studio-subtle">
                    No transcript lines yet. Click <strong>Auto-Cut</strong> under the video to transcribe.
                  </div>
                ) : (
                  filteredSegments.map((seg, i) => {
                    const active = currentTime >= seg.start && currentTime <= seg.end;
                    return (
                      <div
                        key={`${seg.start}-${i}`}
                        className={`group rounded-md border p-2 transition-colors ${
                          active
                            ? "border-amber-400/50 bg-amber-500/10"
                            : "border-transparent hover:border-studio-line hover:bg-studio-card"
                        }`}
                      >
                        <div className="mb-1 flex items-center justify-between">
                          <button
                            onClick={() => {
                              setInPoint(round2(seg.start));
                              setOutPoint(round2(seg.end));
                              seekTo(seg.start);
                              setLoopActive(true);
                            }}
                            className="timecode-chip text-[10px] font-semibold text-amber-300"
                          >
                            {formatTimecode(seg.start)} → {formatTimecode(seg.end)}
                          </button>
                          <button
                            onClick={() => {
                              setInPoint(round2(seg.start));
                              setOutPoint(round2(seg.end));
                              setPausePoint(round2(seg.start));
                              setActiveExcerpt(seg.text);
                              seekTo(seg.start);
                              setRightTab("moments");
                              requestAnimationFrame(() => composerRef.current?.focus());
                            }}
                            className="rounded bg-studio-hover px-1.5 py-0.5 text-[10px] text-indigo-300 opacity-0 transition-opacity group-hover:opacity-100"
                          >
                            Capture line
                          </button>
                        </div>
                        <p
                          onClick={() => seekTo(seg.start)}
                          className="cursor-pointer text-xs leading-relaxed text-gray-200"
                        >
                          {seg.text}
                        </p>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}

          {rightTab === "fields" && (
            <div className="flex-1 space-y-2 overflow-y-auto p-3 text-xs">
              {[
                ["Source", asset.source_type],
                ["Creator", asset.creator_handle ? `@${asset.creator_handle}` : "-"],
                ["Media Type", asset.media_type],
                ["Duration", asset.duration_seconds ? `${asset.duration_seconds.toFixed(1)}s` : "-"],
                ["Resolution", asset.width && asset.height ? `${asset.width} × ${asset.height}` : "-"],
                ["Scene Cuts", String(asset.scene_cuts.length)],
                ["Dropbox Path", asset.dropbox_path],
                ...(asset.ig_metadata
                  ? [
                      ["Views", String(asset.ig_metadata.views ?? "-")],
                      ["Outlier Ratio", asset.ig_metadata.outlier_ratio ? `${Number(asset.ig_metadata.outlier_ratio).toFixed(2)}x` : "-"],
                      ["Visual Format", String(asset.ig_metadata.visual_format ?? "-")],
                      ["Audio Format", String(asset.ig_metadata.audio_format ?? "-")],
                      ["Caption Style", String(asset.ig_metadata.caption_style ?? "-")],
                      ["Cuts / Min", String(asset.ig_metadata.cuts_per_minute ?? "-")],
                      ["Avg Shot", asset.ig_metadata.avg_shot_seconds ? `${asset.ig_metadata.avg_shot_seconds}s` : "-"],
                      ["Primary Pillar", String(asset.ig_metadata.primary_pillar ?? "-")],
                      ["Hook Move", String(asset.ig_metadata.hook_move ?? "-")],
                      ["Narrative Shape", String(asset.ig_metadata.narrative_shape ?? "-")],
                      ["Thesis", String(asset.ig_metadata.thesis ?? "-")],
                    ]
                  : []),
              ].map(([k, v]) => (
                <div key={k} className="rounded-md border border-studio-line bg-studio-card p-2.5">
                  <div className="text-[10px] font-medium uppercase tracking-wider text-studio-subtle">{k}</div>
                  <div className="mt-0.5 break-words text-gray-200">{v}</div>
                </div>
              ))}
            </div>
          )}
        </aside>
      </div>

      {deleteModalOpen && (
        <DeleteVideoModal
          title={asset.title}
          dropboxPath={asset.dropbox_path}
          allowLibraryOnly={true}
          onClose={() => setDeleteModalOpen(false)}
          onConfirm={async (deleteDropbox) => {
            await api.deleteAsset(asset.id, deleteDropbox);
            localStorage.removeItem(draftStorageKey(asset.id));
            onBack();
          }}
        />
      )}

      {/* Subtle Toast */}
      {toast && (
        <div
          className={`fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-lg border px-4 py-2 text-xs font-medium shadow-xl ${
            toast.kind === "ok"
              ? "border-emerald-500/40 bg-emerald-950/95 text-emerald-200"
              : "border-rose-500/40 bg-rose-950/95 text-rose-200"
          }`}
        >
          {toast.text}
        </div>
      )}
    </div>
  );
}
