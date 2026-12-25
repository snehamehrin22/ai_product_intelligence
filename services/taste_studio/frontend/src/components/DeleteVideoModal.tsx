import { FolderMinus, Loader2, Trash2, X } from "lucide-react";
import { useState } from "react";

interface DeleteVideoModalProps {
  title: string;
  dropboxPath?: string | null;
  allowLibraryOnly?: boolean;
  onClose: () => void;
  onConfirm: (deleteDropbox: boolean) => Promise<void>;
}

export function DeleteVideoModal({
  title,
  dropboxPath,
  allowLibraryOnly = true,
  onClose,
  onConfirm,
}: DeleteVideoModalProps) {
  const [busy, setBusy] = useState<"library" | "dropbox" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handle = async (deleteDropbox: boolean) => {
    setBusy(deleteDropbox ? "dropbox" : "library");
    setError(null);
    try {
      await onConfirm(deleteDropbox);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
      setBusy(null);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      onClick={() => !busy && onClose()}
    >
      <div
        className="w-full max-w-md rounded-xl border border-studio-line bg-studio-panel p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-white">Delete video</h2>
            <p className="mt-1 line-clamp-2 text-xs text-studio-muted">{title}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy !== null}
            className="text-studio-muted hover:text-white disabled:opacity-40"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {dropboxPath && (
          <div className="mb-4 truncate rounded-md border border-studio-line bg-studio-card px-2.5 py-1.5 font-mono text-[10px] text-studio-subtle">
            {dropboxPath}
          </div>
        )}

        <p className="mb-3 text-xs text-gray-300">How would you like to delete this item?</p>

        <div className="space-y-2.5">
          <button
            type="button"
            disabled={!allowLibraryOnly || busy !== null}
            onClick={() => void handle(false)}
            className="flex w-full items-start gap-3 rounded-lg border border-studio-line bg-studio-card p-3 text-left transition-colors hover:border-amber-500/60 hover:bg-studio-hover disabled:cursor-not-allowed disabled:opacity-45"
          >
            <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-amber-500/15 text-amber-300">
              {busy === "library" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <FolderMinus className="h-4 w-4" />
              )}
            </div>
            <div>
              <div className="text-xs font-semibold text-white">Delete from this library only</div>
              <div className="mt-0.5 text-[11px] leading-snug text-studio-muted">
                {allowLibraryOnly
                  ? "Removes it and its Taste Studio notes/keyframes from this app, while keeping the original file safe in Dropbox."
                  : "This file is only in Dropbox and hasn't been added to your Taste Studio library yet."}
              </div>
            </div>
          </button>

          <button
            type="button"
            disabled={busy !== null}
            onClick={() => void handle(true)}
            className="flex w-full items-start gap-3 rounded-lg border border-rose-500/35 bg-rose-950/25 p-3 text-left transition-colors hover:border-rose-500/70 hover:bg-rose-950/45 disabled:cursor-not-allowed disabled:opacity-45"
          >
            <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-rose-500/20 text-rose-300">
              {busy === "dropbox" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Trash2 className="h-4 w-4" />
              )}
            </div>
            <div>
              <div className="text-xs font-semibold text-rose-200">Delete from Dropbox & library</div>
              <div className="mt-0.5 text-[11px] leading-snug text-rose-200/75">
                Deletes the file permanently from Dropbox and removes all linked Taste Studio notes and metadata.
              </div>
            </div>
          </button>
        </div>

        {error && (
          <div className="mt-3 rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            {error}
          </div>
        )}

        <div className="mt-4 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            disabled={busy !== null}
            className="rounded-md px-3 py-1.5 text-xs text-studio-muted hover:text-white disabled:opacity-40"
          >
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
