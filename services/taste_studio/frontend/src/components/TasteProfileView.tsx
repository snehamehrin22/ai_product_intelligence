import { Loader2, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { TasteProfileRecord } from "../types";
import { ASPECT_COLORS } from "../utils/time";

export function TasteProfileView() {
  const [profile, setProfile] = useState<TasteProfileRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getTasteProfile("all")
      .then(setProfile)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load profile"))
      .finally(() => setLoading(false));
  }, []);

  const handleRefresh = async () => {
    setRefreshing(true);
    setError(null);
    try {
      const fresh = await api.refreshTasteProfile("all");
      setProfile(fresh);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not synthesize Taste Profile");
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden">
      <header className="flex h-14 shrink-0 items-center justify-between border-b border-studio-line bg-studio-panel px-5">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-amber-400" />
          <h1 className="text-sm font-semibold text-white">Your Taste Profile</h1>
          {profile && (
            <span className="rounded bg-studio-card px-2 py-0.5 text-[11px] text-studio-muted">
              From {profile.moment_count} indexed moments
            </span>
          )}
        </div>
        <button
          onClick={handleRefresh}
          disabled={refreshing}
          className="inline-flex h-8 items-center gap-1.5 rounded-md bg-studio-accent px-3 text-xs font-medium text-white hover:bg-studio-accent-hover disabled:opacity-50"
        >
          {refreshing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          Refresh Taste Profile
        </button>
      </header>

      <div className="flex-1 overflow-y-auto p-6">
        {error && (
          <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            {error}
          </div>
        )}

        {loading ? (
          <div className="flex h-64 items-center justify-center text-sm text-studio-muted">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading...
          </div>
        ) : !profile ? (
          <div className="mx-auto max-w-lg rounded-xl border border-dashed border-studio-line bg-studio-panel p-10 text-center">
            <Sparkles className="mx-auto mb-3 h-7 w-7 text-amber-400" />
            <h2 className="text-sm font-semibold text-white">No Taste Profile synthesized yet</h2>
            <p className="mt-1.5 text-xs text-studio-muted">
              Save and index at least one video review, then click{" "}
              <strong className="text-white">Refresh Taste Profile</strong> to extract the recurring
              patterns across your saved edits, captions, songs, and framing.
            </p>
          </div>
        ) : (
          <div className="mx-auto max-w-4xl space-y-6">
            <section className="rounded-xl border border-studio-line bg-studio-panel p-6">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-studio-subtle">
                  Taste Fingerprint Summary
                </h2>
                <span className="text-[11px] text-studio-subtle">
                  {profile.created_at ? new Date(profile.created_at).toLocaleString() : ""}
                </span>
              </div>
              <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-gray-200">
                {profile.summary_md}
              </pre>
            </section>

            {profile.rules.length > 0 && (
              <section>
                <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-studio-subtle">
                  Actionable Rules ({profile.rules.length})
                </h2>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {profile.rules.map((rule, i) => (
                    <div
                      key={i}
                      className="rounded-lg border border-studio-line bg-studio-card p-4"
                    >
                      <span
                        className={`inline-block rounded border px-1.5 py-0.5 text-[10px] font-medium capitalize ${
                          ASPECT_COLORS[rule.category] || "border-studio-line text-studio-muted"
                        }`}
                      >
                        {rule.category}
                      </span>
                      <p className="mt-2 text-sm font-medium text-white">{rule.rule}</p>
                      {rule.evidence && (
                        <p className="mt-1.5 text-xs leading-relaxed text-studio-muted">
                          {rule.evidence}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
