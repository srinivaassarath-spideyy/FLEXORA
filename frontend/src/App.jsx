import { useState } from 'react';
import { Zap, LayoutDashboard, Activity } from 'lucide-react';
import CommandCenter from './pages/CommandCenter';
import SchedulingLab from './pages/SchedulingLab';
import './index.css';
import './flexora-v2.css';

export default function App() {
  const [page, setPage] = useState('planner');
  const switchPage = (next) => { setPage(next); window.scrollTo(0, 0); };
  return (
    <div className="app-shell">
      <header className="topbar v2-topbar">
        <div className="brand">
          <div className="brand-icon"><Zap size={22} /></div>
          <div><h1>FLEXORA</h1><span>ENERGY ORCHESTRATION</span></div>
        </div>
        <nav className="workspace-nav" aria-label="Workspaces">
          <button className={page === 'planner' ? 'current' : ''} onClick={() => switchPage('planner')}><LayoutDashboard size={17} /> Scheduling lab</button>
          <button className={page === 'live' ? 'current' : ''} onClick={() => switchPage('live')}><Activity size={17} /> Live system</button>
        </nav>
        <span className="version-label">V6.0</span>
      </header>
      {page === 'planner' ? <SchedulingLab /> : <CommandCenter />}
    </div>
  );
}
