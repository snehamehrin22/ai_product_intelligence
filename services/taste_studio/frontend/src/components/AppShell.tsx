import { FolderOpen, Search, Sparkles, Download, LogOut, Film } from "lucide-react";
import type { ReactNode } from "react";
import type { NavTab } from "../types";

interface AppShellProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  authRequired: boolean;
  onLogout: () => void;
  children: ReactNode;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: typeof FolderOpen }> = [
  { id: "library", label: "Library", icon: FolderOpen },
  { id: "search", label: "Search", icon: Search },
  { id: "profile", label: "Taste Profile", icon: Sparkles },
  { id: "exports", label: "Exports", icon: Download },
];

export function AppShell({ activeTab, onSelectTab, authRequired, onLogout, children }: AppShellProps) {
  return (
    <div className="flex h-screen w-screen overflow-hidden bg-studio-canvas text-studio-text">
      <aside className="flex w-14 shrink-0 flex-col items-center justify-between border-r border-studio-line bg-studio-rail py-3">
        <div className="flex flex-col items-center gap-2">
          <button
            onClick={() => onSelectTab("library")}
            title="Taste Studio"
            className="mb-3 flex h-9 w-9 items-center justify-center rounded-lg bg-studio-accent text-white shadow-sm"
          >
            <Film className="h-4.5 w-4.5" />
          </button>

          {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                onClick={() => onSelectTab(id)}
                title={label}
                aria-label={label}
                className={`group relative flex h-10 w-10 items-center justify-center rounded-lg transition-colors ${
                  active
                    ? "bg-studio-accent/20 text-indigo-300"
                    : "text-studio-muted hover:bg-studio-hover hover:text-studio-text"
                }`}
              >
                <Icon className="h-5 w-5" />
                {active && (
                  <span className="absolute -left-2 h-5 w-1 rounded-r bg-studio-accent" />
                )}
              </button>
            );
          })}
        </div>

        {authRequired && (
          <button
            onClick={onLogout}
            title="Sign out"
            aria-label="Sign out"
            className="flex h-9 w-9 items-center justify-center rounded-lg text-studio-subtle transition-colors hover:bg-studio-hover hover:text-studio-text"
          >
            <LogOut className="h-4 w-4" />
          </button>
        )}
      </aside>

      <main className="flex min-w-0 flex-1 flex-col overflow-hidden">{children}</main>
    </div>
  );
}
