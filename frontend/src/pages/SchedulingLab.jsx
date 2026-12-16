import { useEffect, useState } from 'react';
import { Activity, ArrowDown, CalendarClock, Download, Gauge, Play, Plus, RotateCcw, Trash2, Zap } from 'lucide-react';
import { CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { getPlannerScenario, optimizePlanner } from '../services/flexoraApi';

const HOURS = Array.from({ length: 24 }, (_, i) => i);
const clock = (h) => String(h).padStart(2, '0') + ':00';
const money = (value) => '₹' + Number(value).toFixed(2);
const kw = (w) => (w / 1000).toFixed(2) + ' kW';
const LOAD_COLORS = ['#e3f66a', '#52d5da', '#a69ef7', '#f5b96c', '#e692b2', '#8cb9f7'];

function ComparisonCard({ label, value, oldValue, note, positive }) {
  return <article className="lab-kpi">
    <span>{label}</span>
    <strong>{value}</strong>
    <div className="kpi-meta"><span className="muted">Baseline {oldValue}</span>{note && <span className={positive ? 'good' : 'muted'}>{note}</span>}</div>
  </article>;
}

function Schedule({ schedules, loads }) {
  return <div className="gantt-scroll">
    <div className="gantt-grid">
      <div className="gantt-label">Load / window</div>
      {HOURS.map((h) => <span className="gantt-hour" key={h}>{String(h).padStart(2, '0')}</span>)}
      {loads.map((load, idx) => {
        const execution = schedules?.find((task) => task.id === load.id);
        return <GanttRow key={load.id} load={load} execution={execution} color={LOAD_COLORS[idx % LOAD_COLORS.length]} />;
      })}
    </div>
  </div>;
}
function GanttRow({ load, execution, color }) {
  return <>
    <div className="gantt-label"><strong>{load.name}</strong><small>{load.power_w} W · {load.duration_hours} h</small></div>
    {HOURS.map((hour) => {
      const allowed = hour >= load.earliest_start && hour < load.deadline;
      const scheduled = execution && hour >= execution.start && hour < execution.end;
      return <div key={hour} className={`gantt-cell ${allowed ? 'allowed' : ''} ${scheduled ? 'scheduled' : ''}`}
        style={scheduled ? { '--load-color': color } : undefined}
        title={`${load.name} · ${clock(hour)} · ${scheduled ? 'Scheduled' : allowed ? 'Allowed window' : 'Outside window'}`} />;
    })}
  </>;
}

function DownloadButton({ result, scenario }) {
  function download() {
    const rows = ['hour,base_w,tariff_inr_per_kwh,baseline_w,optimized_w'];
    for (const h of HOURS) rows.push([clock(h), scenario.base_load_w[h], scenario.tariff_paise[h] / 100, result.baseline.profile_w[h], result.optimized?.profile_w[h] ?? ''].join(','));
    rows.push('', 'load_id,baseline_start,baseline_end,optimized_start,optimized_end,power_w');
    for (const job of result.baseline.schedule) {
      const opt = result.optimized?.schedule.find((x) => x.id === job.id);
      rows.push([job.id, clock(job.start), clock(job.end), opt ? clock(opt.start) : '', opt ? clock(opt.end) : '', job.power_w].join(','));
    }
    const url = URL.createObjectURL(new Blob([rows.join('\n')], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'flexora-simulated-schedule.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <button className="lab-button secondary" onClick={download}><Download size={16} /> Export CSV</button>;
}

export default function SchedulingLab() {
  const [scenario, setScenario] = useState(null);
  const [result, setResult] = useState(null);
  const [submitted, setSubmitted] = useState(null);
  const [busy, setBusy] = useState(true);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState('');
  const [sequence, setSequence] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    async function setup() {
      try {
        const initial = await getPlannerScenario(controller.signal);
        const output = await optimizePlanner(initial, controller.signal);
        if (!controller.signal.aborted) {
          setScenario(initial);
          setSubmitted(initial);
          setResult(output);
          setDirty(false);
        }
      } catch (e) {
        if (!controller.signal.aborted) setError(e.message);
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }
    setup();
    return () => controller.abort();
  }, [sequence]);

  function update(fn) {
    setScenario((previous) => fn(previous));
    setDirty(true);
  }
  function updateLoad(id, key, value) {
    update((s) => ({ ...s, loads: s.loads.map((load) => load.id === id ? { ...load, [key]: value } : load) }));
  }
  function addLoad() {
    update((s) => {
      let index = 1;
      while (s.loads.some((load) => load.id === 'load_' + index)) index++;
      return { ...s, loads: [...s.loads, { id: 'load_' + index, name: 'Flexible load ' + index, power_w: 300, duration_hours: 1, earliest_start: 8, deadline: 12 }] };
    });
  }
  async function run(e) {
    e?.preventDefault();
    setBusy(true);
    setError('');
    try {
      const output = await optimizePlanner(scenario);
      setResult(output);
      setSubmitted(scenario);
      setDirty(false);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  function reset() {
    setError('');
    setBusy(true);
    setSequence((v) => v + 1);
  }

  const base = result?.baseline;
  const opt = result?.optimized;
  const delta = result?.comparison;
  const profile = submitted ? [...HOURS, 24].map((hour) => {
    const slot = Math.min(hour, 23);
    return {
      hour: clock(hour),
      Baseline: base.profile_w[slot] / 1000,
      Optimized: opt ? opt.profile_w[slot] / 1000 : null,
      'Base load': submitted.base_load_w[slot] / 1000,
    };
  }) : [];

  return (
    <main className="lab-shell">
      <div className="workspace-heading">
        <div>
          <p className="lab-eyebrow"><CalendarClock size={16} /> DAY-AHEAD ENERGY PLANNING</p>
          <h2>Scheduling lab<span>.</span></h2>
          <p>Shift flexible loads into better operating windows without changing their required run time.</p>
        </div>
        <span className="simulation-pill"><span /> Simulation · no hardware control</span>
      </div>
      {error && <div className="lab-error" role="alert"><strong>Request failed</strong><p>{error}</p>{!scenario && <button className="lab-button secondary" onClick={reset}>Retry connection</button>}</div>}
      {!scenario && !error && <div className="lab-notice"><Activity size={20} /><p>Loading the benchmark scenario from the optimization API…</p></div>}
      {result && <div className="lab-results">
        <div className="result-toolbar">
          <span className={`result-status ${opt ? 'optimal' : 'infeasible'}`}><span /> {opt ? 'Optimal schedule found' : 'Infeasible scenario'}</span>
          <div className="result-actions"><span className="muted small-text">{dirty ? 'Inputs changed · showing last run' : 'Synthetic 24-hour scenario'}</span><DownloadButton result={result} scenario={submitted} /></div>
        </div>
        {opt ? <>
          <div className="lab-kpis">
            <ComparisonCard label="Daily energy cost" value={money(opt.energy_cost_inr)} oldValue={money(base.energy_cost_inr)} note={delta.energy_cost_saved_pct == null ? '' : `${delta.energy_cost_saved_pct >= 0 ? '−' : '+'}${Math.abs(delta.energy_cost_saved_pct).toFixed(2)}%`} positive={delta.energy_cost_saved_inr > 0} />
            <ComparisonCard label="Peak demand" value={kw(opt.peak_w)} oldValue={kw(base.peak_w)} note={`${delta.peak_reduced_pct >= 0 ? '−' : '+'}${Math.abs(delta.peak_reduced_pct).toFixed(2)}%`} positive={delta.peak_reduced_w > 0} />
            <ComparisonCard label="Energy delivered" value={opt.energy_kwh.toFixed(2) + ' kWh'} oldValue={base.energy_kwh.toFixed(2) + ' kWh'} note="Same workload" positive />
            <ComparisonCard label="Capacity violations" value={opt.capacity_violation_hours + ' h'} oldValue={base.capacity_violation_hours + ' h'} note="Within limit" positive />
          </div>
        </> : <div className="lab-notice danger"><Gauge size={24} /><div><strong>No feasible schedule</strong><p>{result.reason} Adjust the capacity or allowed operating windows.</p></div></div>}
        <section className="lab-panel profile-panel">
          <div className="lab-panel-heading"><div><h3>Demand profile (kW)</h3><p>Baseline vs optimized schedule · one-hour slots</p></div><div className="capacity-tag"><Gauge size={16} /> Limit {kw(submitted.capacity_w)}</div></div>
          <div className="lab-chart">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={profile} margin={{ top: 12, right: 24, bottom: 4, left: 0 }}>
                <CartesianGrid stroke="#263647" strokeDasharray="3 5" vertical={false} />
                <XAxis dataKey="hour" interval={2} tick={{ fill: '#abb9c9', fontSize: 11 }} tickLine={false} axisLine={{ stroke: '#314155' }} />
                <YAxis width={46} tick={{ fill: '#abb9c9', fontSize: 11 }} tickLine={false} tickFormatter={(value) => Number(value).toFixed(1)} domain={[0, (max) => Math.ceil(Math.max(max, submitted.capacity_w / 1000) * 1.1 * 2) / 2]} />
                <Tooltip contentStyle={{ background: '#101e2c', border: '1px solid #344959', borderRadius: 8 }} labelStyle={{ color: '#eef5f8' }} formatter={(value, name) => [Number(value).toFixed(2) + ' kW', name]} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <ReferenceLine y={submitted.capacity_w / 1000} stroke="#e8986e" strokeDasharray="6 5" label={{ value: 'Capacity', position: 'insideTopRight', fill: '#e8986e', fontSize: 11 }} />
                <Line type="stepAfter" dataKey="Base load" stroke="#687c91" dot={false} strokeDasharray="3 4" strokeWidth={1.5} isAnimationActive={false} />
                <Line type="stepAfter" dataKey="Baseline" stroke="#ec966b" dot={false} strokeWidth={2.2} isAnimationActive={false} />
                {opt && <Line type="stepAfter" dataKey="Optimized" stroke="#e3f66a" dot={false} strokeWidth={2.6} isAnimationActive={false} />}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          <div className="tariff-strip" title="Synthetic time-of-use prices, ₹/kWh">
            {HOURS.map((h) => <div key={h} className="tariff-cell" style={{ background: `rgba(90, 210, 217, ${0.12 + 0.68 * submitted.tariff_paise[h] / Math.max(1, ...submitted.tariff_paise)})` }} title={`${clock(h)}: ₹${(submitted.tariff_paise[h] / 100).toFixed(2)}/kWh`}><span>{(submitted.tariff_paise[h] / 100).toFixed(1)}</span></div>)}
          </div>
          <p className="muted small-text">Hourly tariff (₹/kWh) · illustrative prices, not actual utility rates.</p>
        </section>
        <section className="lab-panel gantt-panel">
          <div className="lab-panel-heading"><div><h3>Dispatch timeline</h3><p>Each load runs continuously within its allowed operating window.</p></div><div className="gantt-legend"><span className="legend-window" /> Allowed <span className="legend-run" /> Scheduled</div></div>
          <div className="timeline-title">Earliest-start baseline</div>
          <Schedule schedules={base.schedule} loads={submitted.loads} />
          <div className="timeline-title">{opt ? 'Optimized dispatch' : 'Permitted windows (no feasible solution)'}</div>
          <Schedule schedules={opt?.schedule} loads={submitted.loads} />
          {opt && <div className="schedule-summary">{opt.schedule.map((job) => <span key={job.id}>{job.name} <strong>{clock(job.start)}–{clock(job.end)}</strong></span>)}</div>}
        </section>
      </div>}
      {scenario && <form onSubmit={run}>
        <section className="lab-panel inputs-panel">
          <div className="lab-panel-heading"><div><h3>Scenario configuration</h3><p>Adjust the capacity, trade-off and each load’s required operation.</p></div><button type="button" className="lab-button secondary" disabled={busy} onClick={reset}><RotateCcw size={16} /> Reset example</button></div>
          <fieldset disabled={busy} className="lab-fields">
            <div className="constraint-grid">
              <label>Power capacity (W)<input type="number" min="1" max="100000" step="1" required value={scenario.capacity_w} onChange={(e) => update((s) => ({ ...s, capacity_w: Number(e.target.value) }))} /></label>
              <label>Peak penalty (₹/kW)<input type="number" min="0" max="1000" step=".01" required value={scenario.peak_weight_paise_per_kw / 100} onChange={(e) => update((s) => ({ ...s, peak_weight_paise_per_kw: Math.round(Number(e.target.value) * 100) }))} /></label>
              <div className="objective-info"><strong>Optimization objective</strong><span>Minimize energy cost + peak penalty, subject to all time and capacity constraints.</span></div>
            </div>
            <div className="load-editor-heading"><h4>Flexible loads</h4><button type="button" className="lab-button secondary" disabled={scenario.loads.length >= 6} onClick={addLoad}><Plus size={16} /> Add load</button></div>
            <div className="load-editor-scroll">
              <table className="load-editor"><thead><tr><th>Load name</th><th>Power (W)</th><th>Run time (h)</th><th>Earliest hour</th><th>Deadline hour</th><th>Remove</th></tr></thead><tbody>
                {scenario.loads.map((load) => <tr key={load.id}>
                  <td><input aria-label={load.name + ' name'} type="text" maxLength="60" required value={load.name} onChange={(e) => updateLoad(load.id, 'name', e.target.value)} /></td>
                  {[['power_w', 1, 100000, 'Power'], ['duration_hours', 1, 24, 'Run time'], ['earliest_start', 0, 23, 'Earliest hour'], ['deadline', 1, 24, 'Deadline hour']].map(([key, min, max, label]) => <td key={key}><input aria-label={load.name + ' ' + label} type="number" min={min} max={max} step="1" required value={load[key]} onChange={(e) => updateLoad(load.id, key, Number(e.target.value))} /></td>)}
                  <td><button type="button" aria-label={'Remove ' + load.name} className="remove-load" disabled={scenario.loads.length === 1} onClick={() => update((s) => ({ ...s, loads: s.loads.filter((x) => x.id !== load.id) }))}><Trash2 size={16} /></button></td>
                </tr>)}
              </tbody></table>
            </div>
            <p className="muted small-text">Hours use 0–24. Deadline is exclusive; all load run times must fit inside their windows. Search is bounded to 250,000 placement combinations.</p>
            <details className="profile-editor"><summary>Edit hourly base demand and tariff</summary>
              <div className="hour-editor-grid">{HOURS.map((h) => <div className="hour-editor" key={h}><strong>{clock(h)}</strong><label>Base (W)<input type="number" min="0" max="100000" step="1" required value={scenario.base_load_w[h]} onChange={(e) => update((s) => ({ ...s, base_load_w: s.base_load_w.map((v, i) => i === h ? Number(e.target.value) : v) }))} /></label><label>₹/kWh<input type="number" min="0" max="100" step=".01" required value={scenario.tariff_paise[h] / 100} onChange={(e) => update((s) => ({ ...s, tariff_paise: s.tariff_paise.map((v, i) => i === h ? Math.round(Number(e.target.value) * 100) : v) }))} /></label></div>)}</div>
            </details>
            <div className="run-row"><span className="muted">{dirty ? 'Changes ready to run' : 'Scenario ready'}</span><button type="submit" className="lab-button primary" disabled={busy}><Play size={18} />{busy ? 'Solving…' : 'Run optimizer'}</button></div>
          </fieldset>
        </section>
      </form>}
      {result && <section className="lab-panel search-panel"><div className="lab-panel-heading"><div><h3>Solver diagnostics</h3><p>{result.algorithm} · deterministic, no ML claims</p></div><ArrowDown size={20} /></div><div className="search-grid">
        {[['Candidate combinations', result.search.candidate_combinations], ['Search nodes visited', result.search.nodes_visited], ['Complete candidates evaluated', result.search.complete_candidates_evaluated], ['Capacity branches rejected', result.search.capacity_prunes], ['Objective branches pruned', result.search.bound_prunes]].map(([label, value]) => <div key={label}><strong>{value.toLocaleString()}</strong><span>{label}</span></div>)}
      </div><div className="methodology"><Zap size={18} /><p>{opt && <>Combined objective: {money(base.objective_inr)} baseline → {money(opt.objective_inr)} optimized. </>}Baseline starts every load as early as possible, even if this exceeds capacity. The optimizer enforces capacity, deadlines and duration while minimizing the combined cost/peak objective. Both schedules deliver the same modeled workload when feasible. Results are simulated and do not establish real-world savings.</p></div></section>}
    </main>
  );
}
