import { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, Cpu, Fan, Droplets, Lightbulb, Power, ShieldCheck, SlidersHorizontal, Radio } from 'lucide-react';
import { motion } from 'framer-motion';
import LiveChart from '../components/LiveChart';
import DigitalTwin from '../components/DigitalTwin';
import { getTelemetry, getControlState, getSystemStatus, getAutonomousDecision, setControlMode, sendRelayCommand } from '../services/flexoraApi';

export default function CommandCenter() {
  const [snapshot, setSnapshot] = useState(null);
  const [history, setHistory] = useState([]);
  const [connectionError, setConnectionError] = useState('');
  const [commandError, setCommandError] = useState('');
  const [pending, setPending] = useState(false);
  const [simPump, setSimPump] = useState(false);
  const [simLed, setSimLed] = useState(false);
  const busy = useRef(false);
  const mounted = useRef(false);
  const version = useRef(0);
  const refresh = useCallback(async () => {
    const ticket = ++version.current;
    try {
      const [telemetry, control, status, decision] = await Promise.all([
        getTelemetry(), getControlState(), getSystemStatus(), getAutonomousDecision(),
      ]);
      if (!mounted.current || ticket !== version.current) return;
      setSnapshot({ telemetry, control, status, decision });
      setConnectionError('');
      if (telemetry.fresh && telemetry.last_updated) {
        setHistory((previous) => previous.some((item) => item.stamp === telemetry.last_updated)
          ? previous : [...previous, {
            stamp: telemetry.last_updated,
            time: new Date(telemetry.last_updated).toLocaleTimeString(),
            demand: telemetry.demand, power: telemetry.power,
          }].slice(-30));
      }
    } catch (error) {
      if (mounted.current && ticket === version.current) setConnectionError(error.message);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    const first = setTimeout(refresh, 0);
    const interval = setInterval(() => { if (!busy.current) refresh(); }, 2500);
    return () => { mounted.current = false; clearTimeout(first); clearInterval(interval); };
  }, [refresh]);

  const status = snapshot?.status;
  const control = snapshot?.control;
  const telemetry = snapshot?.telemetry;
  const decision = snapshot?.decision;
  const backendOnline = !!snapshot && !connectionError;
  const fresh = backendOnline && !!telemetry?.fresh && status?.hardware === 'CONNECTED';
  const mode = control?.mode;
  const commandOn = control?.relay === true;
  const hardwareEnabled = !!status?.control_enabled;
  const fanState = fresh ? (telemetry.relayState ? 'ACTIVE' : 'OFF') : 'UNKNOWN';
  const demand = fresh ? telemetry.demand : null;
  const pumpState = mode === 'MANUAL' ? (simPump ? 'ACTIVE' : 'OFF') : demand == null ? 'WAITING' : demand < 70 ? 'ACTIVE' : 'WAITING';
  const ledState = mode === 'MANUAL' ? (simLed ? 'ACTIVE' : 'OFF') : demand == null ? 'WAITING' : 'ACTIVE';
  const gridStatus = fresh ? (demand >= 75 ? 'HIGH' : demand >= 50 ? 'MEDIUM' : 'LOW') : 'OFFLINE';

  async function runCommand(action) {
    if (busy.current) return;
    busy.current = true;
    version.current++;
    setPending(true);
    setCommandError('');
    try {
      await action();
      await refresh();
    } catch (error) {
      if (mounted.current) setCommandError(error.message);
    } finally {
      busy.current = false;
      if (mounted.current) setPending(false);
    }
  }

  return (
    <main className="command-center live-workspace">
      <div className="workspace-heading">
        <div><p className="lab-eyebrow"><Activity size={15} /> DEVICE MONITORING</p><h2>Live system</h2><p>ESP32 telemetry and guarded single-relay control.</p></div>
        <div className={`connection-pill ${fresh ? 'connected' : ''}`}><span />{fresh ? 'Telemetry fresh' : backendOnline ? 'Awaiting hardware' : connectionError ? 'Backend unavailable' : 'Connecting…'}</div>
      </div>
      {!hardwareEnabled && <div className="lab-notice"><ShieldCheck size={18} /><div><strong>Physical control disabled</strong><p>The backend starts in monitoring-only mode. The scheduling lab works without hardware.</p></div></div>}
      {connectionError && <div className="lab-error" role="alert">Connection failed: {connectionError}</div>}
      <section className="hero-section">
        <div className="hero-left">
          <p className="eyebrow"><Activity size={16} /> RULE-BASED DEMAND POLICY</p>
          <h2>Energy,<br /><span>orchestrated intelligently.</span></h2>
          <p className="hero-description">Trend-based demand forecasting and a guarded relay policy. Actual measurements appear only while the telemetry stream is fresh.</p>
          <div className="ai-decision"><div className="ai-icon"><Cpu size={22} /></div><div><span>CONTROLLER ACTION</span><strong>{backendOnline ? decision?.action || 'Waiting for decision' : 'Awaiting backend'}</strong><p className="muted small-text">{fresh ? `Forecast: ${decision.predicted_demand}% • ${decision.trend} • ${decision.safety}` : 'No current telemetry available'}</p></div></div>
        </div>
        <div className="hero-right">
          <div className={`energy-orb ${gridStatus.toLowerCase()}`}><div className="orb-inner"><span className="orb-label">GRID LOAD</span><strong>{fresh ? `${demand}%` : '—'}</strong><span className="orb-status">{gridStatus}</span></div></div>
        </div>
      </section>
      <section className="metrics-section live-metrics">
        {[
          { label: 'VOLTAGE', value: fresh ? telemetry.voltage.toFixed(2) + ' V' : '—' },
          { label: 'CURRENT', value: fresh ? telemetry.current.toFixed(2) + ' mA' : '—' },
          { label: 'POWER', value: fresh ? telemetry.power.toFixed(4) + ' W' : '—' },
        ].map(({ label, value }) => <div className="metric-card" key={label}><span>{label}</span><strong>{value}</strong></div>)}
      </section>
      <section className="control-section">
        <div className="control-heading"><div><p>CONTROL OWNERSHIP</p><h3>Operating mode</h3></div><SlidersHorizontal size={22} /></div>
        <div className="mode-selector">
          {['AI', 'MANUAL'].map((m) => <button key={m} className={`mode-button ${mode === m ? 'selected' : ''}`} disabled={!backendOnline || pending} onClick={() => runCommand(() => setControlMode(m))}><Cpu size={20} /><div><strong>{m === 'AI' ? 'AUTONOMOUS POLICY' : 'MANUAL OVERRIDE'}</strong><span>{m === 'AI' ? 'Rule-based controller' : 'Operator requests relay state'}</span></div></button>)}
        </div>
        {commandError && <p className="lab-error" role="alert">{commandError}</p>}
        {mode === 'MANUAL' && <div className="manual-controls">
          <div className="manual-control-card"><div><Fan size={24} /><span>PHYSICAL FAN REQUEST</span></div><button className={`power-button ${commandOn ? 'on' : ''}`} disabled={pending || !backendOnline || (!commandOn && (!fresh || !hardwareEnabled || demand >= 90))} onClick={() => runCommand(() => sendRelayCommand(!commandOn))}><Power size={18} />{commandOn ? 'ON' : 'OFF'}</button></div>
          <div className="manual-control-card"><div><Droplets size={24} /><span>PUMP (SIMULATED)</span></div><button className={`power-button ${simPump ? 'on' : ''}`} onClick={() => setSimPump(!simPump)}>{simPump ? 'ON' : 'OFF'}</button></div>
          <div className="manual-control-card"><div><Lightbulb size={24} /><span>LIGHT (SIMULATED)</span></div><button className={`power-button ${simLed ? 'on' : ''}`} onClick={() => setSimLed(!simLed)}>{simLed ? 'ON' : 'OFF'}</button></div>
        </div>}
        <p className="muted small-text">Relay request: {backendOnline ? commandOn ? 'ON' : 'OFF' : 'unknown'} · reported physical state: {fanState}. A request is not confirmation of actuation.</p>
      </section>
      <section className="loads-section">
        <div className="section-heading"><div><p>DEVICE & SIMULATED LOADS</p><h3>Load status</h3></div><Radio size={22} /></div>
        <div className="load-grid">
          {[{ name: 'Cooling fan', state: fanState, Icon: Fan, type: 'Reported physical relay' }, { name: 'Water pump', state: pumpState, Icon: Droplets, type: 'Simulated only' }, { name: 'Smart lighting', state: ledState, Icon: Lightbulb, type: 'Simulated only' }].map(({ name, state, Icon, type }) =>
            <motion.div key={name} className={`load-card ${state.toLowerCase()}`} whileHover={{ y: -3 }}><div className="load-icon"><Icon size={26} /></div><h4>{name}</h4><span className={`load-state ${state.toLowerCase()}`}>{state}</span><p>{type}</p></motion.div>
          )}
        </div>
      </section>
      <DigitalTwin fanState={fanState} pumpState={pumpState} ledState={ledState} gridStatus={gridStatus} />
      <section className="telemetry-section">
        <div className="telemetry-heading"><div><p>DEDUPLICATED TELEMETRY</p><h3>Measurement history</h3></div><Activity size={22} /></div>
        <div className="telemetry-grid">
          <LiveChart data={history.map((p) => ({ time: p.time, value: p.demand }))} label="GRID DEMAND" unit="%" fresh={fresh} />
          <LiveChart data={history.map((p) => ({ time: p.time, value: p.power }))} label="SYSTEM POWER" unit=" W" fresh={fresh} />
        </div>
      </section>
    </main>
  );
}
