// Same-origin Vite proxy by default. A local explicit backend may be configured.
const BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

async function request(path, options = {}) {
  const response = await fetch(BASE + path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = body.detail;
    throw new Error(Array.isArray(detail)
      ? detail.map((x) => `${(x.loc || []).slice(1).join('.')}: ${x.msg}`).join('; ')
      : detail || `Request failed (${response.status})`);
  }
  return response.json();
}

const post = (path, data) => request(path, { method: 'POST', body: JSON.stringify(data) });
export const getTelemetry = () => request('/api/telemetry');
export const getControlState = () => request('/api/control');
export const getSystemStatus = () => request('/api/status');
export const getAutonomousDecision = () => request('/api/autonomous/decision');
export const setControlMode = (mode) => post('/api/mode', { mode });
export const sendRelayCommand = (relay) => post('/api/command', { relay });
export const getTelemetryHistory = (limit = 100) => request(`/api/telemetry/history?limit=${limit}`);
export const getAnalyticsSummary = (hours = 24) => request(`/api/analytics/summary?hours=${hours}`);
export const getEnergyAnalytics = (hours = 24) => request(`/api/analytics/energy?hours=${hours}`);
export const getPeakAnalytics = (hours = 24) => request(`/api/analytics/peaks?hours=${hours}`);
export const getAutonomousHistory = (limit = 100) => request(`/api/autonomous/history?limit=${limit}`);
export const applyAutonomousDecision = () => post('/api/autonomous/apply', {});
export const getPlannerScenario = (signal) => request('/api/planner/scenario', { signal });
export const optimizePlanner = (scenario, signal) => request('/api/planner/optimize', {
  method: 'POST', body: JSON.stringify(scenario), signal,
});
