import { useState } from "react";
import { ControlCentre, LiveRoom, BuyerLab, PolicyPage, AuditPage } from "./pages";
import { ResultsPage } from "./results";
import { PlayPage } from "./play";
import { JourneyPage } from "./journey";
import { LABEL, LOCAL } from "./api";

type Page = "control" | "room" | "lab" | "policy" | "audit" | "results" | "play" | "journey";

const NAV: { key: Page; label: string }[] = [
  { key: "control", label: "Control centre" },
  { key: "room", label: "Live negotiation" },
  { key: "lab", label: "Buyer lab" },
  { key: "policy", label: "Policy & margin" },
  { key: "audit", label: "Audit & export" },
  { key: "results", label: "Results" },
  { key: "play", label: "Try to beat it" },
  { key: "journey", label: "What we built" },
];

// The default banner describes the simulated-buyer pages. The newer pages have different data, so they say so.
const BANNER: Partial<Record<Page, string>> = {
  results: "Results are read from files saved by earlier local evaluation runs.",
  play: "You are the buyer. Real seller engine and local rule checker.",
  journey: "Project record, read from the local backend.",
};

export default function App() {
  const [page, setPage] = useState<Page>("control");
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-950/90 px-6 py-4">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-lg font-semibold">
              <span className="text-teal-300">Vanik</span> · Team Prakamya
            </div>
            <div className="text-xs uppercase tracking-[0.15em] text-slate-400">AgentX · Challenge 2 · Seller intelligence console</div>
          </div>
          <nav className="flex flex-wrap gap-1">
            {NAV.map((n) => (
              <button
                key={n.key}
                onClick={() => setPage(n.key)}
                className={`rounded-md px-3 py-1.5 text-sm transition ${
                  page === n.key ? "bg-teal-500/15 text-teal-300 ring-1 ring-teal-500/40" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {n.label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <div className="border-b border-amber-900/40 bg-amber-950/30 px-6 py-2 text-xs text-amber-200">
        <div className="mx-auto max-w-7xl">{BANNER[page] ?? `${LABEL} No API keys are used.`} {LOCAL ? "Nothing leaves this machine." : "Online demo: records reset from time to time."}</div>
      </div>
      <main className="mx-auto max-w-7xl px-6 py-8">
        {page === "control" && <ControlCentre />}
        {page === "room" && <LiveRoom />}
        {page === "lab" && <BuyerLab />}
        {page === "policy" && <PolicyPage />}
        {page === "audit" && <AuditPage />}
        {page === "results" && <ResultsPage />}
        {page === "play" && <PlayPage />}
        {page === "journey" && <JourneyPage />}
      </main>
    </div>
  );
}
