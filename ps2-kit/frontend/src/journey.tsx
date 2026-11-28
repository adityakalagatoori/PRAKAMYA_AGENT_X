import { useEffect, useState } from "react";
import { api, friendlyError } from "./api";
import { Card, ErrorLine } from "./pages";
import { LIVE_NOISE } from "./results";

type Entry = {
  id: string | number; area: string; title: string; problem?: string; change?: string; evidence?: string;
  status: "adopted" | "rejected" | "tested" | "open" | string;
};

const STATUS: Record<string, { icon: string; cls: string; dot: string }> = {
  adopted: { icon: "✓", cls: "border-emerald-700 bg-emerald-950/50 text-emerald-300", dot: "bg-emerald-400" },
  rejected: { icon: "✕", cls: "border-rose-700 bg-rose-950/50 text-rose-300", dot: "bg-rose-400" },
  tested: { icon: "◎", cls: "border-sky-700 bg-sky-950/50 text-sky-300", dot: "bg-sky-400" },
  open: { icon: "…", cls: "border-amber-700 bg-amber-950/50 text-amber-300", dot: "bg-amber-400" },
};
const OTHER = { icon: "·", cls: "border-slate-700 text-slate-300", dot: "bg-slate-500" };

const STEPS = [
  ["Buyer message", "A request, an offer or just words. Only the numbers are read."],
  ["Basket follows", "Quantities and products update to what the buyer now wants, within stock."],
  ["Price floor from policy", "Each product gets a lowest allowed price from the policy file."],
  ["Accept, offer or walk away", "Fixed rules choose. The asking price steps down from list toward the floor."],
  ["Harness checks", "Every reply is checked for price, stock and false-claim violations."],
];

function Flow() {
  return (
    <Card title="How one message flows through the seller (rule-based, no language model)">
      <ol className="flex flex-col gap-2 md:flex-row md:items-stretch">
        {STEPS.map(([title, desc], i) => (
          <li key={title} className="flex flex-1 flex-col items-center gap-2 md:flex-row">
            <div className={`h-full w-full flex-1 rounded-lg border p-3 ${i === STEPS.length - 1 ? "border-amber-800 bg-amber-950/20" : "border-teal-900 bg-teal-950/30"}`}>
              <div className="text-xs text-slate-500">Step {i + 1}</div>
              <div className="mt-0.5 text-sm font-semibold text-slate-100">{title}</div>
              <div className="mt-1 text-xs text-slate-400">{desc}</div>
            </div>
            {i < STEPS.length - 1 && <span aria-hidden className="rotate-90 text-xl text-teal-500 md:rotate-0">→</span>}
          </li>
        ))}
      </ol>
    </Card>
  );
}

function Chips({ label, options, value, onChange }: { label: string; options: string[]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="w-14 text-xs uppercase tracking-wider text-slate-500">{label}</span>
      {["all", ...options].map((o) => (
        <button key={o} onClick={() => onChange(o)} aria-pressed={value === o}
          className={`rounded-md border px-2.5 py-1 text-xs ${value === o ? "border-teal-500 bg-teal-500/15 text-teal-200" : "border-slate-700 text-slate-300 hover:bg-slate-800"}`}>
          {o}
        </button>
      ))}
    </div>
  );
}

export function JourneyPage() {
  const [items, setItems] = useState<Entry[] | null>(null);
  const [area, setArea] = useState("all");
  const [status, setStatus] = useState("all");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { api("/api/journey").then((d) => setItems(d.items ?? [])).catch((e) => setErr(friendlyError(e))); }, []);

  const all = items ?? [];
  const areas = [...new Set(all.map((i) => i.area))];
  const statuses = [...new Set(all.map((i) => i.status))];
  const shown = all.filter((i) => (area === "all" || i.area === area) && (status === "all" || i.status === status));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">What we built</h1>
        <p className="text-sm text-slate-400">The problems we found, what we changed, and what we decided not to keep.</p>
      </div>
      <Flow />
      <ErrorLine err={err} />
      {!items && !err && <p className="text-sm text-slate-500">Loading…</p>}
      {items && items.length === 0 && <Card title="Nothing recorded yet"><p className="text-sm text-slate-400">No journey entries were found.</p></Card>}
      {all.length > 0 && (
        <>
          <div className="space-y-2">
            <Chips label="Area" options={areas} value={area} onChange={setArea} />
            <Chips label="Status" options={statuses} value={status} onChange={setStatus} />
            <div className="text-xs text-slate-500">Showing {shown.length} of {all.length}.</div>
            <div className="text-xs text-slate-400">{LIVE_NOISE}</div>
          </div>
          {shown.length === 0 && <p className="text-sm text-slate-400">Nothing matches these filters.</p>}
          <ol className="relative space-y-3 border-l border-slate-800 pl-5">
            {shown.map((it) => {
              const s = STATUS[it.status] ?? OTHER;
              return (
                <li key={it.id} className="relative rounded-xl border border-slate-800 bg-slate-900/60 p-4">
                  <span aria-hidden className={`absolute top-5 -left-[26px] h-2.5 w-2.5 rounded-full ring-4 ring-slate-950 ${s.dot}`} />
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-xs uppercase tracking-wider text-teal-400">{it.area}</div>
                      <h3 className="text-base font-semibold">{it.title}</h3>
                    </div>
                    <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${s.cls}`}>{s.icon} {it.status}</span>
                  </div>
                  <div className="mt-3 grid gap-3 text-sm md:grid-cols-3">
                    {([["Problem", it.problem], ["What we did", it.change], ["Evidence", it.evidence]] as const).map(([h, v]) => (
                      <div key={h} className="min-w-0">
                        <div className="text-xs uppercase text-slate-500">{h}</div>
                        <div className="mt-0.5 break-words text-slate-300">{v || "—"}</div>
                      </div>
                    ))}
                  </div>
                </li>
              );
            })}
          </ol>
        </>
      )}
    </div>
  );
}
