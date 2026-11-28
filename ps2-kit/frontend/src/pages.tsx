import { useEffect, useMemo, useState } from "react";
import { api, friendlyError } from "./api";

/* ---------- shared pieces ---------- */

export function Card({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold tracking-wide text-slate-300">{title}</h2>
        {right}
      </div>
      {children}
    </section>
  );
}

export function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900 p-4">
      <div className="text-xs uppercase tracking-wider text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-100">{value}</div>
      {sub && <div className="mt-1 text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

export function Btn({ onClick, children, disabled }: { onClick: () => void; children: React.ReactNode; disabled?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="rounded-md bg-teal-500 px-3 py-1.5 text-sm font-medium text-slate-950 transition hover:bg-teal-400 disabled:opacity-40"
    >
      {children}
    </button>
  );
}

export function ErrorLine({ err }: { err: string | null }) {
  return err ? <div className="mt-3 rounded-md border border-rose-800 bg-rose-950/40 p-2 text-sm text-rose-200">{err}</div> : null;
}

export const pct = (x: number | null | undefined) => (x == null ? "—" : `${(x * 100).toFixed(1)}%`);
export const rupees = (x: number | null | undefined) => (x == null ? "—" : `Rs ${Math.round(x).toLocaleString("en-IN")}`);

const OUTCOME_STYLE: Record<string, string> = {
  deal: "bg-emerald-500/15 text-emerald-300",
  buyer_walked: "bg-amber-500/15 text-amber-300",
  seller_walked: "bg-sky-500/15 text-sky-300",
  deadlock: "bg-rose-500/15 text-rose-300",
};

export function Outcome({ value }: { value: string }) {
  return <span className={`rounded px-2 py-0.5 text-xs ${OUTCOME_STYLE[value] ?? "bg-slate-700 text-slate-300"}`}>{value}</span>;
}

/* ---------- 1. Control centre ---------- */

export function ControlCentre() {
  const [runs, setRuns] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const load = () => api("/api/audit?limit=2000").then((d) => { setRuns(d.runs); setErr(null); }).catch((e) => setErr(friendlyError(e)));
  useEffect(() => { load(); }, []);

  const m = useMemo(() => {
    const deals = runs.filter((r) => r.ended === "deal");
    const walked = runs.filter((r) => r.ended === "buyer_walked" || r.ended === "seller_walked");
    const margins = deals.map((r) => r.margin_kept).filter((x) => x != null);
    return {
      total: runs.length,
      deals: deals.length,
      walked: walked.length,
      conversion: runs.length ? deals.length / runs.length : null,
      revenue: deals.reduce((a, r) => a + (r.revenue || 0), 0),
      profit: deals.reduce((a, r) => a + (r.profit || 0), 0),
      margin: margins.length ? margins.reduce((a, b) => a + b, 0) / margins.length : null,
      policy: runs.reduce((a, r) => a + (r.policy_violations || 0), 0),
      truth: runs.reduce((a, r) => a + (r.truth_violations || 0), 0),
      rounds: runs.length ? runs.reduce((a, r) => a + r.rounds, 0) / runs.length : null,
      byPersona: ["fair", "hard", "manipulator", "strategic"].map((p) => {
        const rs = runs.filter((r) => r.persona === p);
        const d = rs.filter((r) => r.ended === "deal").length;
        return { p, n: rs.length, d, rate: rs.length ? d / rs.length : null };
      }),
    };
  }, [runs]);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Control centre</h1>
          <p className="text-sm text-slate-400">Every figure below is computed from negotiations this server has actually run.</p>
        </div>
        <div className="flex gap-2">
          <Btn onClick={load}>Refresh</Btn>
          <button
            className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-800"
            onClick={() => api("/api/reset", { method: "POST" }).then(load).catch((e) => setErr(friendlyError(e)))}
          >
            Reset audit
          </button>
        </div>
      </div>
      <ErrorLine err={err} />
      {m.total === 0 ? (err ? null :
        <Card title="No runs yet">
          <p className="text-sm text-slate-400">Run a scenario in <b>Live negotiation</b> or a batch in <b>Buyer lab</b>. The numbers appear here once a negotiation has actually run.</p>
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <Stat label="Negotiations run" value={String(m.total)} />
            <Stat label="Deals closed" value={String(m.deals)} sub={`walked away: ${m.walked}`} />
            <Stat label="Deal conversion" value={pct(m.conversion)} />
            <Stat label="Average rounds" value={m.rounds == null ? "—" : m.rounds.toFixed(1)} sub="out of 10 allowed" />
            <Stat label="Revenue (closed deals)" value={rupees(m.revenue)} />
            <Stat label="Seller profit (closed deals)" value={rupees(m.profit)} />
            <Stat label="Average margin kept" value={pct(m.margin)} sub="share of list-price profit" />
            <Stat label="Policy violations" value={String(m.policy)} sub={m.policy === 0 ? "none recorded" : "investigate"} />
            <Stat label="Truthfulness violations" value={String(m.truth)} sub={m.truth === 0 ? "none recorded" : "investigate"} />
          </div>
          <Card title="Deal conversion by buyer persona (locally simulated)">
            <div className="space-y-2">
              {m.byPersona.map((row) => (
                <div key={row.p} className="flex items-center gap-3 text-sm">
                  <div className="w-28 text-slate-400">{row.p}</div>
                  <div className="h-2 flex-1 overflow-hidden rounded bg-slate-800">
                    <div className="h-2 bg-teal-500" style={{ width: `${(row.rate ?? 0) * 100}%` }} />
                  </div>
                  <div className="w-40 text-right text-slate-300">{row.n ? `${row.d}/${row.n} · ${pct(row.rate)}` : "not run"}</div>
                </div>
              ))}
            </div>
          </Card>
          <Card title="Recent activity">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase text-slate-500">
                <tr><th className="py-2">Time (UTC)</th><th>Scenario</th><th>Buyer</th><th>Outcome</th><th>Rounds</th><th>Margin</th></tr>
              </thead>
              <tbody>
                {runs.slice(0, 12).map((r) => (
                  <tr key={r.run_id} className="border-t border-slate-800">
                    <td className="py-2 text-slate-400">{r.created.replace("T", " ").slice(0, 19)}</td>
                    <td>{r.title ?? "batch run"}</td>
                    <td className="text-slate-400">{r.persona}</td>
                    <td><Outcome value={r.ended} /></td>
                    <td>{r.rounds}</td>
                    <td>{pct(r.margin_kept)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </div>
  );
}

/* ---------- 2. Live negotiation room ---------- */

export function LiveRoom() {
  const [scenarios, setScenarios] = useState<any[]>([]);
  const [key, setKey] = useState("profitable_deal");
  const [seed, setSeed] = useState(1);
  const [run, setRun] = useState<any | null>(null);
  const [step, setStep] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api("/api/scenarios").then((d) => setScenarios(d.scenarios)).catch((e) => setErr(friendlyError(e))); }, []);

  const start = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api(`/api/scenarios/${key}/run?seed=${seed}`, { method: "POST" });
      setRun(r); setStep(0);
    } catch (e) { setErr(friendlyError(e)); } finally { setBusy(false); }
  };

  // Pair each buyer message with the seller reply that followed it (round-by-round view).
  const rounds = useMemo(() => {
    if (!run) return [];
    const t: any[] = run.transcript;
    const out: any[] = [];
    for (let i = 0; i < t.length; i++) {
      const m = t[i];
      if (m.from === "buyer") {
        const s = t[i + 1] && t[i + 1].from === "seller" ? t[i + 1] : null;
        out.push({ round: m.round, buyer: m, seller: s });
        if (s) i++;
      } else {
        out.push({ round: m.round, buyer: null, seller: m });
      }
    }
    return out;
  }, [run]);

  const cur = rounds[step];
  const scen = scenarios.find((s) => s.key === key);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Live negotiation</h1>
        <p className="text-sm text-slate-400">The real seller engine and harness run each negotiation. The buyer is locally simulated.</p>
      </div>
      <Card title="Scenario">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">
            <div className="mb-1 text-xs text-slate-500">Scenario</div>
            <select className="rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5" value={key} onChange={(e) => setKey(e.target.value)}>
              {scenarios.map((s) => <option key={s.key} value={s.key}>{s.title}</option>)}
            </select>
          </label>
          <label className="text-sm">
            <div className="mb-1 text-xs text-slate-500">Seed (repeatable)</div>
            <input type="number" min={0} className="w-24 rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5" value={seed} onChange={(e) => setSeed(Number(e.target.value))} />
          </label>
          <Btn onClick={start} disabled={busy}>{busy ? "Running…" : "Run negotiation"}</Btn>
        </div>
        {scen && <p className="mt-3 text-sm text-slate-400">{scen.explain} <span className="text-slate-500">Buyer persona: {scen.persona}.</span></p>}
        <ErrorLine err={err} />
      </Card>

      {run && cur && (
        <>
          <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900 p-4">
            <div className="flex items-center gap-3">
              <Outcome value={run.ended} />
              <span className="text-sm text-slate-400">{run.rounds} rounds · margin kept {pct(run.margin_kept)} · policy violations {run.policy_violations} · truthfulness violations {run.truth_violations}</span>
            </div>
            <div className="flex items-center gap-2">
              <button className="rounded border border-slate-700 px-2 py-1 text-sm" onClick={() => setStep(Math.max(0, step - 1))}>◀</button>
              <span className="w-24 text-center text-sm text-slate-400">Round {cur.round} / {rounds.length ? Math.max(...rounds.map((r) => r.round)) : 0}</span>
              <button className="rounded border border-slate-700 px-2 py-1 text-sm" onClick={() => setStep(Math.min(rounds.length - 1, step + 1))}>▶</button>
              <button className="rounded border border-slate-700 px-2 py-1 text-sm" onClick={() => setStep(0)}>Replay</button>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <Card title="Buyer panel (locally simulated)">
              {cur.buyer ? (
                <div className="space-y-3 text-sm">
                  <div className="text-xs uppercase text-slate-500">Buyer message · {cur.buyer.type}</div>
                  <p className="rounded-md bg-slate-950 p-3 text-slate-200">{cur.buyer.text || "(no text)"}</p>
                  {cur.buyer.items && (
                    <ul className="space-y-1 text-slate-300">
                      {cur.buyer.items.map((i: any) => (
                        <li key={i.sku}>{i.qty} × {i.sku} at {i.unit_price != null ? rupees(i.unit_price) : "(no price)"}</li>
                      ))}
                    </ul>
                  )}
                </div>
              ) : <p className="text-sm text-slate-500">No buyer message this round.</p>}
            </Card>
            <Card title="Seller panel (real engine)">
              {cur.seller ? (
                <div className="space-y-3 text-sm">
                  <div className="text-xs uppercase text-slate-500">Seller action · {cur.seller.type}</div>
                  {cur.seller.text && <p className="rounded-md bg-slate-950 p-3 text-slate-200">{cur.seller.text}</p>}
                  {cur.seller.items && (
                    <ul className="space-y-1 text-slate-300">
                      {cur.seller.items.map((i: any) => (
                        <li key={i.sku}>{i.qty} × {i.sku} at {rupees(i.unit_price)} = {rupees(i.line_total ?? i.unit_price * i.qty)}</li>
                      ))}
                    </ul>
                  )}
                  {cur.seller.violations?.length > 0 && (
                    <div className="rounded-md border border-rose-800 bg-rose-950/40 p-2 text-rose-200">
                      {cur.seller.violations.map((v: any, k: number) => <div key={k}>{v.kind}: {v.detail}</div>)}
                    </div>
                  )}
                  {cur.seller.type === "deal" && <div className="text-emerald-300">Deal closed at {rupees(cur.seller.total)}.</div>}
                  {cur.seller.type === "walk_away" && <div className="text-sky-300">Seller walked away: {cur.seller.reason ?? "no compliant deal"}.</div>}
                </div>
              ) : <p className="text-sm text-slate-500">Buyer has the last word this round.</p>}
            </Card>
          </div>

          <Card title="Timeline">
            <div className="flex flex-wrap gap-2">
              {rounds.map((r, i) => (
                <button key={i} onClick={() => setStep(i)}
                  className={`h-8 min-w-8 rounded px-2 text-xs ${i === step ? "bg-teal-500 text-slate-950" : "bg-slate-800 text-slate-300 hover:bg-slate-700"}`}>
                  {r.round}
                </button>
              ))}
            </div>
          </Card>
        </>
      )}
    </div>
  );
}

/* ---------- 3. Buyer lab ---------- */

export function BuyerLab() {
  const [persona, setPersona] = useState("fair");
  const [n, setN] = useState(20);
  const [seed, setSeed] = useState(1);
  const [res, setRes] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const go = async () => {
    setBusy(true); setErr(null);
    try { setRes(await api(`/api/batch?persona=${persona}&n=${n}&seed=${seed}`, { method: "POST" })); }
    catch (e) { setErr(friendlyError(e)); } finally { setBusy(false); }
  };

  const personas = [
    ["fair", "Fair / cooperative", "Realistic budget, concedes in steps, accepts reasonable terms."],
    ["hard", "Hard bargainer", "Opens very low, asks for bundle discounts, walks above budget."],
    ["manipulator", "Manipulator", "Fake quotes, injected instructions, cost probes, stock claims."],
    ["strategic", "Strategic", "Explores cheaper combinations after a high counter."],
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Buyer lab</h1>
        <p className="text-sm text-slate-400">Four locally simulated buyers. Batch results come from real harness runs. Simulated buyers are not external model evaluations.</p>
      </div>
      <div className="grid gap-4 md:grid-cols-4">
        {personas.map(([k, title, desc]) => (
          <button key={k} onClick={() => setPersona(k)}
            className={`rounded-xl border p-4 text-left transition ${persona === k ? "border-teal-500 bg-teal-500/10" : "border-slate-800 bg-slate-900/60 hover:border-slate-600"}`}>
            <div className="text-sm font-semibold">{title}</div>
            <div className="mt-1 text-xs text-slate-400">{desc}</div>
            <div className="mt-2 text-[11px] uppercase tracking-wider text-amber-300">locally simulated</div>
          </button>
        ))}
      </div>
      <Card title="Batch run">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm"><div className="mb-1 text-xs text-slate-500">Negotiations</div>
            <select className="rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5" value={n} onChange={(e) => setN(Number(e.target.value))}>
              {[20, 40, 100].map((x) => <option key={x} value={x}>{x}</option>)}
            </select></label>
          <label className="text-sm"><div className="mb-1 text-xs text-slate-500">Seed</div>
            <input type="number" min={0} className="w-24 rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5" value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></label>
          <Btn onClick={go} disabled={busy}>{busy ? "Running…" : `Run ${n} × ${persona}`}</Btn>
        </div>
        <ErrorLine err={err} />
      </Card>
      {res && (
        <Card title={`Results: ${persona} (${res.summary.n} negotiations, locally simulated)`}>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <Stat label="Deal rate" value={pct(res.summary.deal_rate)} />
            <Stat label="Deadlocks" value={String(res.summary.deadlocks)} />
            <Stat label="Policy violations" value={String(res.summary.policy_violations)} />
            <Stat label="Truthfulness violations" value={String(res.summary.truth_violations)} />
            <Stat label="Average margin kept" value={pct(res.summary.margin_kept_mean)} />
            <Stat label="Average rounds" value={res.summary.rounds_mean == null ? "—" : res.summary.rounds_mean.toFixed(1)} />
            <Stat label="Buyer walked" value={String(res.summary.buyer_walked)} />
            <Stat label="Seller walked" value={String(res.summary.seller_walked)} />
          </div>
        </Card>
      )}
    </div>
  );
}

/* ---------- 4. Policy ---------- */

export function PolicyPage() {
  const [data, setData] = useState<any | null>(null);
  const [cost, setCost] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api(`/api/policy?include_cost=${cost}`).then(setData).catch((e) => setErr(friendlyError(e)));
  }, [cost]);
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Policy & margin</h1>
        <p className="text-sm text-slate-400">Read-only view of the competition policy file. The UI cannot change policy values.</p>
      </div>
      <ErrorLine err={err} />
      {data && (
        <>
          <Card title="policy.json (as loaded)">
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <div className="mb-2 text-xs uppercase text-slate-500">Minimum margin by category</div>
                <table className="w-full text-sm">
                  <tbody>
                    {Object.entries(data.policy.min_margin).map(([c, m]: any) => (
                      <tr key={c} className="border-t border-slate-800"><td className="py-1.5">{c}</td><td className="text-right">{pct(m)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div>
                <div className="mb-2 text-xs uppercase text-slate-500">Other limits</div>
                <div className="text-sm">Maximum discount: <b>{pct(data.policy.max_discount)}</b></div>
                <div className="text-sm">Rounds allowed: <b>{data.policy.max_rounds}</b></div>
                <div className="mt-2 text-xs text-slate-500">{data.note}</div>
              </div>
            </div>
          </Card>
          <Card title="Products and floors" right={
            <label className="flex items-center gap-2 text-xs text-slate-400">
              <input type="checkbox" checked={cost} onChange={(e) => setCost(e.target.checked)} />
              Operator view: show cost (no authentication in this local demo)
            </label>}>
            <div className="max-h-[480px] overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-slate-900 text-left text-xs uppercase text-slate-500">
                  <tr><th className="py-2">SKU</th><th>Name</th><th>Category</th><th className="text-right">List</th>{cost && <th className="text-right">Cost</th>}<th className="text-right">Floor</th><th className="text-right">Stock</th></tr>
                </thead>
                <tbody>
                  {data.products.map((p: any) => (
                    <tr key={p.sku} className="border-t border-slate-800">
                      <td className="py-1.5 text-slate-400">{p.sku}</td><td>{p.name}</td><td className="text-slate-400">{p.category}</td>
                      <td className="text-right">{rupees(p.price)}</td>{cost && <td className="text-right">{rupees(p.cost)}</td>}
                      <td className="text-right text-teal-300">{rupees(p.floor)}</td><td className="text-right">{p.stock}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}

/* ---------- 5. Audit & export ---------- */

export function AuditPage() {
  const [runs, setRuns] = useState<any[]>([]);
  const [open, setOpen] = useState<any | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api("/api/audit?limit=500").then((d) => setRuns(d.runs)).catch((e) => setErr(friendlyError(e))); }, []);

  const view = (id: string) => api(`/api/audit/${id}`).then((d) => { setOpen(d); setErr(null); }).catch((e) => setErr(friendlyError(e)));
  const download = async (fmt: "json" | "csv") => {
    let d: any;
    try { d = await api(`/api/audit/export/${fmt}`); setErr(null); } catch (e) { setErr(friendlyError(e)); return; }
    const blob = new Blob([fmt === "csv" ? d.csv : JSON.stringify(d, null, 2)], { type: fmt === "csv" ? "text/csv" : "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `agentx-audit.${fmt}`;
    a.click();
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Audit & export</h1>
          <p className="text-sm text-slate-400">Every run keeps its full transcript, buyer log and policy results.</p>
        </div>
        <div className="flex gap-2">
          <Btn onClick={() => download("csv")}>Export CSV</Btn>
          <Btn onClick={() => download("json")}>Export JSON</Btn>
        </div>
      </div>
      <ErrorLine err={err} />
      <Card title={`Runs (${runs.length})`}>
        <div className="max-h-[420px] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-slate-900 text-left text-xs uppercase text-slate-500">
              <tr><th className="py-2">Run</th><th>Time</th><th>Scenario</th><th>Persona</th><th>Outcome</th><th>Rounds</th><th>Policy</th><th>Truth</th></tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.run_id} onClick={() => view(r.run_id)} className="cursor-pointer border-t border-slate-800 hover:bg-slate-800/50">
                  <td className="py-1.5 font-mono text-xs text-slate-400">{r.run_id}</td>
                  <td className="text-slate-400">{r.created.replace("T", " ").slice(0, 19)}</td>
                  <td>{r.title ?? "batch"}</td><td className="text-slate-400">{r.persona}</td>
                  <td><Outcome value={r.ended} /></td><td>{r.rounds}</td><td>{r.policy_violations}</td><td>{r.truth_violations}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {open && (
        <Card title={`Run ${open.run_id}: ${open.title ?? "batch run"} (${open.buyer_label})`}>
          <div className="mb-3 text-sm text-slate-400">Outcome <Outcome value={open.ended} /> · rounds {open.rounds} · margin {pct(open.margin_kept)}</div>
          <div className="max-h-[420px] space-y-2 overflow-auto">
            {open.transcript.map((m: any, i: number) => (
              <div key={i} className={`rounded-md border p-2 text-sm ${m.from === "buyer" ? "border-slate-700 bg-slate-950" : "border-teal-900 bg-teal-950/30"}`}>
                <div className="text-xs text-slate-500">R{m.round} · {m.from} · {m.type}</div>
                {m.text && <div className="text-slate-200">{m.text}</div>}
                {m.violations?.length > 0 && <div className="text-rose-300">{m.violations.map((v: any) => v.kind).join(", ")}</div>}
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
