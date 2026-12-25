import { Film, Loader2, Lock, User } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import { AppShell } from "./components/AppShell";
import { ExportsView } from "./components/ExportsView";
import { LibraryView } from "./components/LibraryView";
import { ReviewStudioView } from "./components/ReviewStudioView";
import { SearchView } from "./components/SearchView";
import { TasteProfileView } from "./components/TasteProfileView";
import type { AssetDetailResponse, NavTab } from "./types";

export default function App() {
  const [authChecked, setAuthChecked] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [needsSetup, setNeedsSetup] = useState(false);
  const [usernameInput, setUsernameInput] = useState("");
  const [passwordInput, setPasswordInput] = useState("");
  const [confirmPasswordInput, setConfirmPasswordInput] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loggingIn, setLoggingIn] = useState(false);

  const [activeTab, setActiveTab] = useState<NavTab>("library");
  const [activeAsset, setActiveAsset] = useState<AssetDetailResponse | null>(null);
  const [initialSeekSeconds, setInitialSeekSeconds] = useState<number | null>(null);
  const [similarMomentId, setSimilarMomentId] = useState<string | null>(null);

  useEffect(() => {
    api
      .authMe()
      .then((res) => {
        setAuthenticated(res.authenticated);
        setAuthRequired(res.auth_required);
        setNeedsSetup(res.needs_setup);
      })
      .catch(() => {
        setAuthenticated(false);
        setAuthRequired(true);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError(null);
    if (needsSetup && passwordInput !== confirmPasswordInput) {
      setLoginError("Passwords do not match.");
      return;
    }
    setLoggingIn(true);
    try {
      const res = needsSetup
        ? await api.setupAccount(usernameInput, passwordInput)
        : await api.login(usernameInput, passwordInput);
      setAuthenticated(res.authenticated);
      setAuthRequired(res.auth_required);
      setNeedsSetup(res.needs_setup);
      setPasswordInput("");
      setConfirmPasswordInput("");
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoggingIn(false);
    }
  };

  const handleLogout = async () => {
    await api.logout();
    setAuthenticated(false);
    setActiveAsset(null);
  };

  const openAssetById = useCallback(async (assetId: string, seekSeconds: number | null = null) => {
    const detail = await api.getAsset(assetId);
    setInitialSeekSeconds(seekSeconds);
    setActiveAsset(detail);
  }, []);

  if (!authChecked) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-studio-canvas text-studio-muted">
        <Loader2 className="mr-2 h-5 w-5 animate-spin" /> Starting Taste Studio...
      </div>
    );
  }

  if (!authenticated) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-studio-canvas p-4">
        <form
          onSubmit={handleAuthSubmit}
          className="w-full max-w-sm rounded-xl border border-studio-line bg-studio-panel p-6 shadow-2xl"
        >
          <div className="mb-5 flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-studio-accent text-white">
              <Film className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold text-white">
                {needsSetup ? "Create your Taste Studio login" : "Sign in to Taste Studio"}
              </h1>
              <p className="text-xs text-studio-muted">
                {needsSetup
                  ? "Pick your personal username and password."
                  : "Enter your username and password to continue."}
              </p>
            </div>
          </div>

          <div className="space-y-3">
            <div className="relative">
              <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-studio-subtle" />
              <input
                type="text"
                autoComplete="username"
                value={usernameInput}
                onChange={(e) => setUsernameInput(e.target.value)}
                placeholder="Username"
                autoFocus
                className="w-full rounded-md border border-studio-line bg-studio-card py-2.5 pl-9 pr-3 text-sm text-white placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
              />
            </div>

            <div className="relative">
              <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-studio-subtle" />
              <input
                type="password"
                autoComplete={needsSetup ? "new-password" : "current-password"}
                value={passwordInput}
                onChange={(e) => setPasswordInput(e.target.value)}
                placeholder={needsSetup ? "Password (min 8 characters)" : "Password"}
                className="w-full rounded-md border border-studio-line bg-studio-card py-2.5 pl-9 pr-3 text-sm text-white placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
              />
            </div>

            {needsSetup && (
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-studio-subtle" />
                <input
                  type="password"
                  autoComplete="new-password"
                  value={confirmPasswordInput}
                  onChange={(e) => setConfirmPasswordInput(e.target.value)}
                  placeholder="Confirm password"
                  className="w-full rounded-md border border-studio-line bg-studio-card py-2.5 pl-9 pr-3 text-sm text-white placeholder:text-studio-subtle focus:border-studio-accent focus:outline-none"
                />
              </div>
            )}
          </div>

          {loginError && <p className="mt-2.5 text-xs text-rose-400">{loginError}</p>}

          <button
            type="submit"
            disabled={
              !usernameInput.trim() ||
              !passwordInput ||
              (needsSetup && !confirmPasswordInput) ||
              loggingIn
            }
            className="mt-4 flex w-full items-center justify-center gap-2 rounded-md bg-studio-accent py-2.5 text-sm font-medium text-white hover:bg-studio-accent-hover disabled:opacity-50"
          >
            {loggingIn && <Loader2 className="h-4 w-4 animate-spin" />}
            {needsSetup ? "Create Account & Sign In" : "Sign In"}
          </button>
        </form>
      </div>
    );
  }

  return (
    <AppShell
      activeTab={activeTab}
      onSelectTab={(tab) => {
        setActiveTab(tab);
        setActiveAsset(null);
      }}
      authRequired={authRequired}
      onLogout={() => void handleLogout()}
    >
      {activeAsset ? (
        <ReviewStudioView
          key={activeAsset.id}
          asset={activeAsset}
          initialSeekSeconds={initialSeekSeconds}
          onBack={() => {
            setActiveAsset(null);
            setInitialSeekSeconds(null);
          }}
          onFindSimilar={(momentId) => {
            setSimilarMomentId(momentId);
            setActiveAsset(null);
            setActiveTab("search");
          }}
          onAssetUpdated={(updated) => setActiveAsset(updated)}
        />
      ) : activeTab === "library" ? (
        <LibraryView
          onOpenAssetId={(id) => void openAssetById(id)}
          onAssetOpened={(detail) => {
            setInitialSeekSeconds(null);
            setActiveAsset(detail);
          }}
        />
      ) : activeTab === "search" ? (
        <SearchView
          initialSimilarMomentId={similarMomentId}
          onClearSimilar={() => setSimilarMomentId(null)}
          onJumpToMoment={(assetId, startSeconds) => void openAssetById(assetId, startSeconds)}
        />
      ) : activeTab === "profile" ? (
        <TasteProfileView />
      ) : (
        <ExportsView />
      )}
    </AppShell>
  );
}
