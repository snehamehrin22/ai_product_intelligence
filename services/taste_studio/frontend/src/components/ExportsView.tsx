import { Download, Film, Image as ImageIcon, Loader2, Music } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ExportRecord } from "../types";
import { ASPECT_COLORS, formatBytes } from "../utils/time";

export function ExportsView() {
  const [exportsList, setExportsList] = useState<ExportRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listExports()
      .then(setExportsList)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load exports"))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-studio-line bg-studio-panel px-5">
        <h1 className="text-sm font-semibold text-white">Exported Reference Clips</h1>
        <span className="text-xs text-studio-muted">Dropbox → Instagram Reference / Taste Clips /</span>
      </header>

      <div className="flex-1 overflow-y-auto p-5">
        {error && (
          <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2 text-xs text-rose-200">
            {error}
          </div>
        )}
        {loading ? (
          <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading...
          </div>
        ) : exportsList.length === 0 ? (
          <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
            No exported clips yet. Export any saved moment from Review Studio or Search.
          </div>
        ) : (
          <div className="overflow-hidden rounded-lg border border-studio-line bg-studio-card">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-studio-line bg-studio-panel text-[10px] uppercase tracking-wider text-studio-subtle">
                <tr>
                  <th className="px-4 py-2.5">Format</th>
                  <th className="px-4 py-2.5">Aspect</th>
                  <th className="px-4 py-2.5">Dropbox Path</th>
                  <th className="px-4 py-2.5">Size</th>
                  <th className="px-4 py-2.5">Exported</th>
                  <th className="px-4 py-2.5 text-right">Download</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-studio-line">
                {exportsList.map((e) => (
                  <tr key={e.id} className="hover:bg-studio-hover/60">
                    <td className="px-4 py-3 font-medium uppercase text-white">
                      <span className="inline-flex items-center gap-1.5">
                        {e.export_format === "mp3" ? (
                          <Music className="h-3.5 w-3.5 text-pink-400" />
                        ) : e.export_format === "jpg" ? (
                          <ImageIcon className="h-3.5 w-3.5 text-emerald-400" />
                        ) : (
                          <Film className="h-3.5 w-3.5 text-indigo-400" />
                        )}
                        {e.export_format}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] capitalize ${
                          ASPECT_COLORS[e.primary_aspect] || "border-studio-line text-studio-muted"
                        }`}
                      >
                        {e.primary_aspect}
                      </span>
                    </td>
                    <td className="max-w-md truncate px-4 py-3 font-mono text-[11px] text-gray-300">
                      {e.dropbox_path}
                    </td>
                    <td className="px-4 py-3 text-studio-muted">{formatBytes(e.file_size_bytes)}</td>
                    <td className="px-4 py-3 text-studio-muted">
                      {e.created_at ? new Date(e.created_at).toLocaleString() : "-"}
                    </td>
                    <td className="px-4 py-3 text-right">
                      {e.download_url && (
                        <a
                          href={e.download_url}
                          className="inline-flex items-center gap-1 rounded bg-studio-hover px-2.5 py-1 text-[11px] font-medium text-white hover:bg-studio-line"
                        >
                          <Download className="h-3 w-3" /> Get
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
