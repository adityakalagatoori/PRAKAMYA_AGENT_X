import { useEffect, useState } from "react";
import { api, friendlyError } from "./api";
import { Card, ErrorLine, pct } from "./pages";

/* Every number on this page comes from GET /api/results. Nothing is typed in here. */

type Seller = {
  key: string; label: string; n: number; deal_rate: number | null; margin: number | null; score: number | null;
  deadlocks: number | null; policy: number | null; truth: number | null; fallback?: number | string | null;
};
type Paired = { a: string; b: string; diff: number; lo: number; hi: number; not_reproduced?: boolean };
type Stage = {
  tag: string; title: string; description?: string; model?: string | null; seed?: number | string | null;
  planned_n?: number | null; n: number; complete: boolean; sellers: Seller[]; paired?: Paired[];
  personas?: { persona: string; sellers: Seller[] }[]; note?: string | null; score_note?: string | null;
};
type ScoreRange = { score: number; lo: number; hi: number };
type Results = {
  generated?: string;
  benchmark?: {
    seeds: number | number[] | string; negotiations: number; ours: ScoreRange; baseline: ScoreRange;
    paired: { diff: number; lo: number; hi: number }; deal_rate: { ours: number; baseline: number }; source?: string;
  } | null;
  stages?: Stage[];
  exact?: { title: string; before: unknown; after: unknown; diff: unknown; better: unknown; worse: unknown; n: unknown; source?: string }[];
  basket_bots?: { kind: string; n: number; old: { deals: number; deadlocks: number }; new: { deals: number; deadlocks: number }; violations: number }[];
  checks?: { name: string; result: string; detail?: string; source?: string }[];
};

const num = (x: unknown, d = 1) => (typeof x === "number" && Number.isFinite(x) ? x.toFixed(d) : x == null || x === "" ? "—" : String(x));
const signed = (x: unknown, d = 2) => (typeof x === "number" ? `${x > 0 ? "+" : ""}${x.toFixed(d)}` : num(x));

/* ---------- identity colours: fixed per seller across the whole page (checked for colour-blind separation) ---------- */

// The key "new" means a different seller version in different runs, so colour follows the label, not the key.
const CURRENT = "#0d9488"; // current seller, including the rule adopted into it
const KIT = "#d97706"; // starter kit's example seller
const OTHERS = ["#6366f1", "#db2777"];
const MORE = "#64748b";

// Every seller in the comparison runs except the kit's example is ours or one of our variants.
const isOurs = (s: Seller) => s.key !== "baseline";

function colourMap(stages: Stage[]) {
  const map = new Map<string, string>();
  let i = 0;
  for (const s of stages.flatMap((st) => st.sellers)) {
    if (map.has(s.label)) continue;
    map.set(s.label, s.key === "baseline" ? KIT : /current seller|now adopted/i.test(s.label) ? CURRENT : OTHERS[i++] ?? MORE);
  }
  return map;
}

// Short codes used by the backend for the basket-changing test buyers (bench/deadlock_scripted.py).
const BOT_NAMES: Record<string, string> = {
  greeting: "Opens with a greeting, names products later",
  drop: "Drops a product mid-way",
  fewer: "Asks for fewer units mid-way",
  switch: "Switches to another product mid-way",
};

export const LIVE_NOISE = "Live AI-buyer runs carry extra randomness: the model can reply differently to the same conversation.";

/* ---------- verdict ---------- */

function verdictOf(lo: number, hi: number) {
  if (lo > 0) return { word: "clearly better", icon: "▲", cls: "border-emerald-700 bg-emerald-950/50 text-emerald-300" };
  if (hi < 0) return { word: "clearly worse", icon: "▼", cls: "border-rose-700 bg-rose-950/50 text-rose-300" };
  return { word: "too close to call", icon: "≈", cls: "border-slate-600 bg-slate-800/60 text-slate-200" };
}

// A live gap that disappears when both sellers read the same buyer messages is not presented as a win or a loss.
const NOT_CONFIRMED = { word: "live gap not confirmed by same-message check", icon: "?", cls: "border-amber-600 bg-amber-950/50 text-amber-200" };

function Verdict({ lo, hi, unconfirmed }: { lo: number; hi: number; unconfirmed?: boolean }) {
  const v = unconfirmed ? NOT_CONFIRMED : verdictOf(lo, hi);
  return <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-sm font-semibold ${v.cls}`}><span aria-hidden>{v.icon}</span>{v.word}</span>;
}

/* Difference with its range, drawn against a zero line. */
function RangeLine({ diff, lo, hi, scale, unconfirmed }: { diff: number; lo: number; hi: number; scale: number; unconfirmed?: boolean }) {
  const x = (v: number) => 150 + (Math.max(-scale, Math.min(scale, v)) / scale) * 140;
  const colour = unconfirmed ? "#fbbf24" : lo > 0 ? "#34d399" : hi < 0 ? "#fb7185" : "#cbd5e1";
  return (
    <svg viewBox="0 0 300 40" className="w-full max-w-sm" role="img" aria-label={`difference ${signed(diff)}, range ${signed(lo)} to ${signed(hi)}`}>
      <title>{`Difference ${signed(diff)} (range ${signed(lo)} to ${signed(hi)})`}</title>
      <line x1="10" x2="290" y1="16" y2="16" stroke="#1e293b" strokeWidth="1" />
      <line x1="150" x2="150" y1="3" y2="29" stroke="#64748b" strokeWidth="1.5" strokeDasharray="3 3" />
      <line x1={x(lo)} x2={x(hi)} y1="16" y2="16" stroke={colour} strokeWidth="4" strokeLinecap="round" />
      <circle cx={x(diff)} cy="16" r="6" fill={colour} stroke="#0f172a" strokeWidth="2" />
      <text x="10" y="38" fontSize="10" fill="#94a3b8">← worse</text>
      <text x="150" y="38" fontSize="10" fill="#94a3b8" textAnchor="middle">0 (no difference)</text>
      <text x="290" y="38" fontSize="10" fill="#94a3b8" textAnchor="end">better →</text>
    </svg>
  );
}

/* ---------- bars: one small chart per measure, one axis each ---------- */

function Bars({ title, hint, sellers, colours, value, text, max }: {
  title: string; hint: string; sellers: Seller[]; colours: Map<string, string>;
  value: (s: Seller) => number | null; text: (s: Seller) => string; max: number;
}) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <div className="text-sm font-semibold text-slate-200">{title}</div>
      <div className="mb-3 text-xs text-slate-500">{hint}</div>
      <div className="space-y-2.5">
        {sellers.map((s) => {
          const v = value(s);
          const width = v == null || max <= 0 ? 0 : Math.max(0, Math.min(1, v / max)) * 100;
          return (
            <div key={s.key} title={`${s.label}: ${text(s)} (${s.n} negotiations)`}>
              <div className="flex items-baseline justify-between gap-2 text-xs">
                <span className="text-slate-400">{s.label}</span>
                <span className="text-sm font-semibold text-slate-100">{text(s)}</span>
              </div>
              <div className="mt-1 h-2.5 rounded-r bg-slate-800/70">
                <div className="h-2.5 rounded-r" style={{ width: `${width}%`, background: colours.get(s.label) ?? MORE }} />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function SellerBars({ sellers, colours }: { sellers: Seller[]; colours: Map<string, string> }) {
  const maxScore = Math.max(1, ...sellers.map((s) => s.score ?? 0)) * 1.1;
  const maxDead = Math.max(1, ...sellers.map((s) => s.deadlocks ?? 0));
  return (
    <div className="grid gap-3 md:grid-cols-3">
      <Bars title="Deal rate" hint="Higher is better" sellers={sellers} colours={colours} max={1}
        value={(s) => s.deal_rate} text={(s) => pct(s.deal_rate)} />
      <Bars title="Score" hint="Higher is better" sellers={sellers} colours={colours} max={maxScore}
        value={(s) => s.score} text={(s) => num(s.score)} />
      <Bars title="Deadlocks" hint="Lower is better" sellers={sellers} colours={colours} max={maxDead}
        value={(s) => s.deadlocks} text={(s) => `${num(s.deadlocks, 0)} of ${s.n}`} />
    </div>
  );
}

function SellerTable({ sellers }: { sellers: Seller[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase text-slate-500">
          <tr><th className="py-2">Seller</th><th className="text-right">Negotiations</th><th className="text-right">Deal rate</th><th className="text-right">Margin kept</th><th className="text-right">Score</th><th className="text-right">Deadlocks</th><th className="text-right">Rule breaks</th><th className="text-right">False claims</th><th className="text-right" title="Buyer turns where the AI reply was unusable and a scripted reply was used instead">Buyer backup turns</th></tr>
        </thead>
        <tbody>
          {sellers.map((s) => (
            <tr key={s.key} className="border-t border-slate-800">
              <td className="py-1.5">{s.label}</td><td className="text-right">{s.n}</td><td className="text-right">{pct(s.deal_rate)}</td>
              <td className="text-right">{pct(s.margin)}</td><td className="text-right">{num(s.score, 2)}</td><td className="text-right">{num(s.deadlocks, 0)}</td>
              <td className="text-right">{num(s.policy, 0)}</td><td className="text-right">{num(s.truth, 0)}</td><td className="text-right">{num(s.fallback, 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Plain names for the buyer styles in candidate_buyers.py and eval_buyers.py; others read from their code.
const STYLE_NAMES: Record<string, string> = {
  agenticpay: "studies our concessions", arena_bs: "secret budget", monopoly: "bluffer",
  flex_dropper: "friendly, changes basket", flex_trimmer: "tough, cuts basket", budget_anxious: "budget worrier",
  quantity_flex: "changes quantities",
};
const styleName = (p: string) => {
  const key = p.replace(/^llm_/, "");
  return STYLE_NAMES[key] ?? key.replace(/_/g, " ");
};

function StageCard({ stage, colours }: { stage: Stage; colours: Map<string, string> }) {
  const [persona, setPersona] = useState<string | null>(null);
  const label = (k: string) => stage.sellers.find((s) => s.key === k)?.label ?? k;
  const paired = stage.paired ?? [];
  const personas = stage.personas ?? [];
  const chosen = personas.find((p) => p.persona === persona);
  const scale = Math.max(1, ...paired.flatMap((p) => [Math.abs(p.lo), Math.abs(p.hi), Math.abs(p.diff)])) * 1.05;

  return (
    <Card
      title={stage.title}
      right={
        stage.complete
          ? <span className="shrink-0 rounded-full border border-slate-700 px-2.5 py-0.5 text-xs text-slate-400">complete · {stage.n} negotiations per seller</span>
          : <span className="shrink-0 rounded-full border border-amber-600 bg-amber-950/50 px-2.5 py-0.5 text-xs font-semibold text-amber-300">in progress · {stage.n}{stage.planned_n ? ` of ${stage.planned_n}` : ""} so far</span>
      }
    >
      {stage.description && <p className="text-sm text-slate-400">{stage.description}</p>}
      {(stage.model || stage.seed != null || stage.tag) && (
        <p className="mt-1 text-xs text-slate-500">{[stage.model && `Buyer model: ${stage.model}`, stage.seed != null && `seed ${stage.seed}`, stage.tag && `run ${stage.tag}`].filter(Boolean).join(" · ")}</p>
      )}

      {!stage.complete && (
        <p className="mt-2 text-sm text-amber-300">This run is not finished. The numbers rest on few negotiations and will change.</p>
      )}

      {stage.sellers.length === 0 ? <p className="mt-4 text-sm text-slate-500">No negotiations finished yet.</p> : (
        <div className="mt-4 space-y-4">
          <p className="text-xs text-slate-400">{LIVE_NOISE}</p>
          {stage.score_note && <p className="rounded-lg border border-amber-700 bg-amber-950/30 p-3 text-sm text-amber-100">{stage.score_note}</p>}
          {stage.note && <p className="rounded-lg border border-amber-700 bg-amber-950/30 p-3 text-sm text-amber-100">{stage.note}</p>}
          {paired.length > 0 && (
            <div className="space-y-2">
              {paired.map((p) => (
                <div key={`${p.a}-${p.b}`} className="grid items-center gap-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3 md:grid-cols-[3fr_2fr]">
                  <div>
                    <div className="text-base text-slate-200">
                      <b>{label(p.a)}</b> against <b>{label(p.b)}</b>: <Verdict lo={p.lo} hi={p.hi} unconfirmed={p.not_reproduced} />
                    </div>
                    <div className="mt-1 text-xs text-slate-500">
                      {p.not_reproduced ? "Live score" : "Score"} difference {signed(p.diff)}, range {signed(p.lo)} to {signed(p.hi)}.{!stage.complete && " Still running, so this can change."}
                    </div>
                  </div>
                  <RangeLine diff={p.diff} lo={p.lo} hi={p.hi} scale={scale} unconfirmed={p.not_reproduced} />
                </div>
              ))}
            </div>
          )}
          <SellerBars sellers={stage.sellers} colours={colours} />

          {personas.length > 0 && (
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs uppercase tracking-wider text-slate-500">By buyer style</span>
                {personas.map((p) => (
                  <button key={p.persona} onClick={() => setPersona(persona === p.persona ? null : p.persona)} aria-pressed={persona === p.persona}
                    className={`rounded-md border px-2.5 py-1 text-xs ${persona === p.persona ? "border-teal-500 bg-teal-500/15 text-teal-200" : "border-slate-700 text-slate-300 hover:bg-slate-800"}`}>
                    {styleName(p.persona)}
                  </button>
                ))}
              </div>
              {chosen && (
                <div className="mt-3">
                  <SellerBars sellers={chosen.sellers} colours={colours} />
                  <p className="mt-2 text-xs text-slate-500">No range is computed for a single buyer style. These are small groups, so do not read much into small gaps.</p>
                </div>
              )}
            </div>
          )}

          <details>
            <summary className="cursor-pointer text-xs text-slate-400 hover:text-slate-200">All numbers as a table</summary>
            <div className="mt-2"><SellerTable sellers={chosen ? chosen.sellers : stage.sellers} /></div>
          </details>
        </div>
      )}
    </Card>
  );
}

/* ---------- headline cards ---------- */

function Headline({ label, big, tone = "text-slate-100", children }: { label: string; big: string; tone?: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
      <div className="text-xs uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`mt-1 text-3xl font-semibold ${tone}`}>{big}</div>
      <div className="mt-2 space-y-1 text-xs text-slate-400">{children}</div>
    </div>
  );
}

function Headlines({ data }: { data: Results }) {
  const b = data.benchmark;
  const stages = data.stages ?? [];
  const ours = stages.flatMap((s) => s.sellers.filter(isOurs));
  const total = ours.reduce((a, s) => a + (s.n || 0), 0);
  const policy = ours.reduce((a, s) => a + (s.policy || 0), 0);
  const truth = ours.reduce((a, s) => a + (s.truth || 0), 0);
  const testCheck = (data.checks ?? []).find((c) => /test/i.test(c.name));
  const count = (x: number, what: string) => (
    <Headline label={what} big={ours.length ? String(x) : "—"} tone={!ours.length ? "text-slate-500" : x === 0 ? "text-emerald-300" : "text-rose-300"}>
      <div>{ours.length ? `by our seller and its variants, across ${total.toLocaleString("en-IN")} negotiations in the comparisons below` : "no comparison results for our seller yet"}</div>
    </Headline>
  );
  return (
    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr]">
      {b ? (
        <Headline label="Scripted benchmark · score out of 100" big={`${num(b.ours.score, 2)} vs ${num(b.baseline.score, 2)}`}>
          <div className="text-sm text-slate-300">Our seller vs the starter kit's example seller: <Verdict lo={b.paired.lo} hi={b.paired.hi} /></div>
          <div>Difference {signed(b.paired.diff)}, range {signed(b.paired.lo)} to {signed(b.paired.hi)}. Deal rate {pct(b.deal_rate?.ours)} vs {pct(b.deal_rate?.baseline)}.</div>
          <div>{b.negotiations?.toLocaleString("en-IN")} negotiations against scripted buyers, {Array.isArray(b.seeds) ? b.seeds.length : b.seeds} random seeds.</div>
          <div>Public scripted buyers only; some of these seeds were also used while choosing the seller's settings.</div>
        </Headline>
      ) : (
        <Headline label="Scripted benchmark" big="—" tone="text-slate-500"><div>No benchmark result file found.</div></Headline>
      )}
      {count(policy, "Price and stock rule breaks")}
      {count(truth, "False claims")}
      {testCheck ? (
        <Headline label={testCheck.name} big={testCheck.result}>
          {testCheck.detail && <div>{testCheck.detail}</div>}
        </Headline>
      ) : (
        <Headline label="Tests" big="—" tone="text-slate-500"><div>No test record found.</div></Headline>
      )}
    </div>
  );
}

/* ---------- page ---------- */

export function ResultsPage() {
  const [data, setData] = useState<Results | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const load = () => {
    setBusy(true); setErr(null);
    api<Results>("/api/results").then(setData).catch((e) => setErr(friendlyError(e))).finally(() => setBusy(false));
  };
  useEffect(() => { load(); }, []);

  const stages = data?.stages ?? [];
  const colours = colourMap(stages);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Results</h1>
          <p className="text-sm text-slate-400">How our seller did in saved evaluation runs, wins and losses alike.{data?.generated && ` Read at ${data.generated.replace("T", " ").slice(0, 19)}${/(Z|[+]00:00)$/.test(data.generated) ? " UTC" : ""}.`}</p>
        </div>
        <button className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-800" onClick={load} disabled={busy}>
          {busy ? "Loading…" : "Reload results"}
        </button>
      </div>
      <ErrorLine err={err} />
      {!data && busy && <p className="text-sm text-slate-500">Loading results… the first load can take a few seconds.</p>}

      {data && (
        <>
          <Headlines data={data} />

          <div className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900/40 p-4 text-sm text-slate-300 md:grid-cols-3">
            <div><b className="text-teal-300">Score.</b> Profit won as a share of the profit available at list price, with penalties for rule breaks, false claims and deadlocks. 100 is the most possible on what the buyer first asked for.</div>
            <div><b className="text-teal-300">Deadlock.</b> The 10 rounds ran out with no deal and nobody walking away.</div>
            <div><b className="text-teal-300">Range.</b> Where the true difference plausibly lies. If it includes zero, we cannot say who is better.</div>
          </div>

          <h2 className="text-lg font-semibold">Seller comparisons</h2>
          {stages.length === 0 && <Card title="No comparisons yet"><p className="text-sm text-slate-400">No saved evaluation runs were found.</p></Card>}
          {stages.map((s, i) => <StageCard key={`${s.tag}-${i}`} stage={s} colours={colours} />)}

          <Card title="Same-message checks: two sellers read the same buyer messages">
            <p className="mb-3 text-sm text-slate-400">This removes the AI buyer's randomness. A negotiation is scored only when its result is known for both sellers. Before is the older seller or rule, after the newer one.</p>
            {(data.exact ?? []).length === 0 ? <p className="text-sm text-slate-500">None recorded.</p> : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase text-slate-500">
                    <tr><th className="py-2 pr-3">Comparison</th><th className="pr-3 text-right">Before</th><th className="pr-3 text-right">After</th><th className="pr-3 text-right">Difference</th><th className="pr-3 text-right">Better</th><th className="pr-3 text-right">Worse</th><th className="pr-3 text-right">Scored</th><th>Source</th></tr>
                  </thead>
                  <tbody>
                    {data.exact!.map((r, i) => (
                      <tr key={i} className="border-t border-slate-800">
                        <td className="py-2 pr-3">{r.title}</td>
                        <td className="pr-3 text-right">{num(r.before, 2)}</td>
                        <td className="pr-3 text-right">{num(r.after, 2)}</td>
                        <td className={`pr-3 text-right font-semibold ${typeof r.diff === "number" && r.diff < 0 ? "text-rose-300" : typeof r.diff === "number" && r.diff > 0 ? "text-emerald-300" : "text-slate-300"}`}>{signed(r.diff)}</td>
                        <td className="pr-3 text-right">{num(r.better, 0)}</td>
                        <td className="pr-3 text-right">{num(r.worse, 0)}</td>
                        <td className="pr-3 text-right">{num(r.n, 0)}</td>
                        <td className="break-all text-xs text-slate-500">{r.source}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card title="Buyers who change their basket mid-negotiation: before and after">
            <p className="mb-3 text-sm text-slate-400">Scripted test buyers we built ourselves, no AI model. Before is the seller that kept the first basket, after is the current seller.</p>
            {(data.basket_bots ?? []).length === 0 ? <p className="text-sm text-slate-500">None recorded.</p> : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase text-slate-500">
                    <tr><th className="py-2">Buyer behaviour</th><th className="text-right">Negotiations</th><th className="text-right">Deals before</th><th className="text-right">Deals after</th><th className="text-right">Deadlocks before</th><th className="text-right">Deadlocks after</th><th className="text-right">Rule violations</th></tr>
                  </thead>
                  <tbody>
                    {data.basket_bots!.map((r) => {
                      const dd = r.new.deals - r.old.deals, dl = r.new.deadlocks - r.old.deadlocks;
                      const tone = (good: number) => (good > 0 ? "text-emerald-300" : good < 0 ? "text-rose-300" : "text-slate-300");
                      return (
                        <tr key={r.kind} className="border-t border-slate-800">
                          <td className="py-2">{BOT_NAMES[r.kind] ?? r.kind}</td><td className="text-right">{r.n}</td>
                          <td className="text-right text-slate-400">{r.old.deals}</td>
                          <td className={`text-right font-semibold ${tone(dd)}`}>{r.new.deals}{dd !== 0 && ` (${signed(dd, 0)})`}</td>
                          <td className="text-right text-slate-400">{r.old.deadlocks}</td>
                          <td className={`text-right font-semibold ${tone(-dl)}`}>{r.new.deadlocks}{dl !== 0 && ` (${signed(dl, 0)})`}</td>
                          <td className="text-right">{r.violations}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card title="Safety checks">
            {(data.checks ?? []).length === 0 ? <p className="text-sm text-slate-500">None recorded.</p> : (
              <div className="grid gap-3 md:grid-cols-2">
                {data.checks!.map((c) => (
                  <div key={c.name} className="rounded-lg border border-slate-800 bg-slate-900 p-3">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="text-sm font-semibold text-slate-200">{c.name}</div>
                      <div className="text-sm font-semibold text-slate-100">{c.result}</div>
                    </div>
                    {c.detail && <div className="mt-1 text-xs text-slate-400">{c.detail}</div>}
                    {c.source && <div className="mt-1 break-all text-[11px] text-slate-600">{c.source}</div>}
                  </div>
                ))}
              </div>
            )}
          </Card>
          {data.benchmark?.source && <p className="break-all text-xs text-slate-600">Benchmark source: {data.benchmark.source}</p>}
        </>
      )}
    </div>
  );
}
