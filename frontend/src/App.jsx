import React, { useState, useEffect, useRef } from 'react';
import {
  Activity, Shield, TrendingUp, Navigation,
  Clock, Settings, Wifi, WifiOff, Car, AlertTriangle,
  Zap, ShieldAlert,
} from 'lucide-react';
import {
  Chart as ChartJS, CategoryScale, LinearScale,
  PointElement, LineElement, Title, Tooltip, Legend, Filler,
} from 'chart.js';
import { Line } from 'react-chartjs-2';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Legend, Filler);

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000').replace(/\/$/, '');
const WS_URL = import.meta.env.VITE_WS_URL ?? `${API_BASE.replace(/^http/, 'ws')}/ws/stats`;

const DEFAULT_STATE = {
  stats: {
    vehicle_count: 0, violations: 0, accidents: 0, density: 0,
    vehicle_breakdown: { bike: 0, auto: 0, car: 0, bus: 0, truck: 0 },
    tracking_enabled: false, profile: 'balanced', mode: 'unknown',
    line_crossings: { north_to_south: 0, south_to_north: 0 },
    alerts: [], quality: { score: 0, blur: 0, brightness: 0 },
  },
  risk: { level: 'Low', score: 0, trained_on_real_data: false },
};

const App = () => {
  const [data, setData]               = useState(DEFAULT_STATE);
  const [densityHistory, setDensityHistory] = useState([]);
  const [classHistory, setClassHistory]     = useState([]);
  const [currentTime, setCurrentTime]       = useState(new Date());
  const [isConnected, setIsConnected]       = useState(false);
  const wsRef = useRef(null);

  // -----------------------------------------------------------------------
  // Clock
  // -----------------------------------------------------------------------
  useEffect(() => {
    const t = setInterval(() => setCurrentTime(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  // -----------------------------------------------------------------------
  // WebSocket — real-time stats + class history
  // -----------------------------------------------------------------------
  useEffect(() => {
    let cancelled = false;
    let retryTimeout = null;

    const connect = () => {
      if (cancelled) return;
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!cancelled) setIsConnected(true);
      };

      ws.onmessage = (evt) => {
        if (cancelled) return;
        try {
          const msg = JSON.parse(evt.data);
          setData({ stats: msg.stats, risk: msg.risk });
          if (msg.class_history) setClassHistory(msg.class_history);
        } catch { /* ignore parse errors */ }
      };

      ws.onclose = () => {
        if (!cancelled) {
          setIsConnected(false);
          retryTimeout = setTimeout(connect, 3000);
        }
      };

      ws.onerror = () => {
        setIsConnected(false);
        ws.close();
      };
    };

    connect();
    return () => {
      cancelled = true;
      clearTimeout(retryTimeout);
      if (wsRef.current) wsRef.current.close();
    };
  }, []);

  // -----------------------------------------------------------------------
  // HTTP — density history (DB-backed, slower poll every 5 s)
  // -----------------------------------------------------------------------
  useEffect(() => {
    let cancelled = false;
    let timeoutId = null;

    const fetchDensity = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/density/history`);
        if (!res.ok) throw new Error(`History request failed: ${res.status}`);
        if (!cancelled) setDensityHistory(await res.json());
      } catch { /* silent */ }
      finally {
        if (!cancelled) timeoutId = setTimeout(fetchDensity, 5000);
      }
    };

    fetchDensity();
    return () => { cancelled = true; clearTimeout(timeoutId); };
  }, []);

  // -----------------------------------------------------------------------
  // Chart helpers
  // -----------------------------------------------------------------------
  const tsLabel = (raw, isUnix = false) => {
    const ms = isUnix ? raw * 1000 : raw;
    const d  = new Date(typeof ms === 'string' && !ms.endsWith('Z') ? ms + 'Z' : ms);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  };

  const densityChartData = {
    labels: densityHistory.map(d => tsLabel(d.timestamp)),
    datasets: [{
      label: 'Density %',
      data: densityHistory.map(d => Math.round(d.congestion_level * 100)),
      borderColor: '#818cf8', backgroundColor: 'rgba(129,140,248,0.12)',
      fill: true, tension: 0.4, pointRadius: 2, pointHitRadius: 10,
    }],
  };

  const classChartData = {
    labels: classHistory.map(h => tsLabel(h.timestamp, true)),
    datasets: [
      { label: 'Bikes',  data: classHistory.map(h => h.vehicle_breakdown?.bike  ?? 0), borderColor: '#22c55e', backgroundColor: 'rgba(34,197,94,0.08)',   tension: 0.35, pointRadius: 1 },
      { label: 'Autos',  data: classHistory.map(h => h.vehicle_breakdown?.auto  ?? 0), borderColor: '#f59e0b', backgroundColor: 'rgba(245,158,11,0.08)',  tension: 0.35, pointRadius: 1 },
      { label: 'Cars',   data: classHistory.map(h => h.vehicle_breakdown?.car   ?? 0), borderColor: '#60a5fa', backgroundColor: 'rgba(96,165,250,0.08)',  tension: 0.35, pointRadius: 1 },
      { label: 'Heavy',  data: classHistory.map(h => (h.vehicle_breakdown?.bus ?? 0) + (h.vehicle_breakdown?.truck ?? 0)), borderColor: '#a78bfa', backgroundColor: 'rgba(167,139,250,0.08)', tension: 0.35, pointRadius: 1 },
    ],
  };

  const baseOpts = {
    responsive: true, maintainAspectRatio: false, animation: { duration: 0 },
    scales: {
      y: { min: 0, grid: { color: 'rgba(148,163,184,0.1)' }, ticks: { color: '#94a3b8', font: { size: 10 } } },
      x: { grid: { display: false }, ticks: { color: '#94a3b8', font: { size: 10 }, maxRotation: 0, maxTicksLimit: 6 } },
    },
    plugins: { legend: { display: false } },
  };
  const densityOpts = { ...baseOpts, scales: { ...baseOpts.scales, y: { ...baseOpts.scales.y, max: 100 } } };
  const classOpts   = { ...baseOpts, plugins: { legend: { display: true, labels: { color: '#94a3b8', boxWidth: 12, font: { size: 11 } } } } };

  // -----------------------------------------------------------------------
  // Derived display values
  // -----------------------------------------------------------------------
  const { stats, risk } = data;
  const riskScore  = risk?.score  ?? 0;
  const riskLevel  = risk?.level  ?? 'Low';
  const riskColor  = riskLevel === 'High' ? 'var(--danger)' : riskLevel === 'Medium' ? 'var(--warning)' : 'var(--success)';
  const riskGradient = riskLevel === 'High'
    ? 'linear-gradient(90deg,#ef4444,#f97316)'
    : riskLevel === 'Medium'
    ? 'linear-gradient(90deg,#f59e0b,#eab308)'
    : 'linear-gradient(90deg,#10b981,#34d399)';

  return (
    <div className="dashboard">

      {/* ---------------------------------------------------------------- Top bar */}
      <header className="topbar">
        <div className="title-block">
          <div className="title-row">
            <Shield size={22} color="#818cf8" />
            <h1>Traffic Intelligence Dashboard</h1>
          </div>
          <p>Live AI monitoring · Indian urban traffic conditions</p>
        </div>
        <div className="topbar-meta">
          <div className="meta-chip"><Navigation size={13} />MG Road Corridor</div>
          <div className="meta-chip"><Clock size={13} />{currentTime.toLocaleTimeString()}</div>
          {risk?.trained_on_real_data && (
            <div className="meta-chip chip-ml"><Zap size={13} />ML: Real Data</div>
          )}
          {stats.mode === 'demo' && <div className="meta-chip chip-demo">Safe Demo</div>}
          <div className={`meta-chip ${isConnected ? 'chip-online' : 'chip-offline'}`}>
            {isConnected ? <Wifi size={13} /> : <WifiOff size={13} />}
            {isConnected ? 'Live' : 'Reconnecting…'}
          </div>
        </div>
      </header>

      {/* ---------------------------------------------------------------- KPI row */}
      <section className="kpi-row">
        <div className="kpi-card">
          <div className="kpi-label">Total Vehicles</div>
          <div className="kpi-value">{stats.vehicle_count}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Congestion</div>
          <div className="kpi-value">{Math.round((stats.density ?? 0) * 100)}%</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Violations</div>
          <div className="kpi-value" style={{ color: stats.violations > 0 ? 'var(--warning)' : 'inherit' }}>
            {stats.violations}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Accidents</div>
          <div className="kpi-value" style={{ color: stats.accidents > 0 ? 'var(--danger)' : 'inherit' }}>
            {stats.accidents}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Risk Level</div>
          <div className="kpi-value" style={{ color: riskColor }}>{riskLevel}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Risk Score</div>
          <div className="kpi-value">{Math.round(riskScore)}<span className="kpi-sub">/100</span></div>
        </div>
      </section>

      {/* ---------------------------------------------------------------- Main grid */}
      <main className="content-grid">

        {/* Live feed */}
        <section className="video-panel card">
          <div className="card-title"><Activity size={15} color="#818cf8" />Live Camera Feed</div>
          <div className="video-section">
            <img src={`${API_BASE}/video_feed`} alt="Live MJPEG stream" />
            <div className="feed-badge">
              <span className="pulse-dot" />
              {stats.mode === 'demo' ? 'SYNTHETIC CORRIDOR · SAFE DEMO' : 'CAMERA 04 · MG ROAD'}
            </div>
          </div>
        </section>

        {/* Sidebar */}
        <aside className="sidebar">

          {/* Vehicle breakdown */}
          <div className="card">
            <div className="card-title"><Car size={15} color="#818cf8" />Vehicle Breakdown</div>
            <div className="breakdown-grid">
              {[
                { label: 'Bikes',  key: 'bike',  color: '#22c55e' },
                { label: 'Autos',  key: 'auto',  color: '#f59e0b' },
                { label: 'Cars',   key: 'car',   color: '#60a5fa' },
                { label: 'Buses',  key: 'bus',   color: '#a78bfa' },
                { label: 'Trucks', key: 'truck', color: '#f472b6' },
              ].map(({ label, key, color }) => (
                <div className="break-item" key={key}>
                  <span style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                    <span className="break-dot" style={{ background: color }} />
                    {label}
                  </span>
                  <strong>{stats.vehicle_breakdown?.[key] ?? 0}</strong>
                </div>
              ))}
            </div>
          </div>

          {/* Risk index */}
          <div className="card">
            <div className="card-title"><TrendingUp size={15} color="#818cf8" />Risk Index</div>
            <div className="risk-head">
              <span style={{ color: riskColor }}>{riskLevel}</span>
              <strong>{Math.round(riskScore)}/100</strong>
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${Math.min(riskScore, 100)}%`, background: riskGradient }} />
            </div>
          </div>

          {/* Safety events */}
          <div className="card">
            <div className="card-title"><ShieldAlert size={15} color="#f59e0b" />Safety Events</div>
            <div className="status-list">
              <div>
                <span>Violations (session)</span>
                <strong className={stats.violations > 0 ? 'warn' : 'ok'}>{stats.violations}</strong>
              </div>
              <div>
                <span>Accidents (session)</span>
                <strong className={stats.accidents > 0 ? 'bad' : 'ok'}>{stats.accidents}</strong>
              </div>
            </div>
          </div>

          {/* System status */}
          <div className="card">
            <div className="card-title"><Settings size={15} color="#94a3b8" />System Status</div>
            <div className="status-list">
              <div>
                <span>Backend</span>
                <strong className={isConnected ? 'ok' : 'bad'}>{isConnected ? 'Connected' : 'Offline'}</strong>
              </div>
              <div>
                <span>Tracking</span>
                <strong>{stats.tracking_enabled ? 'ByteTrack' : 'Detection-only'}</strong>
              </div>
              <div>
                <span>Profile</span>
                <strong style={{ textTransform: 'capitalize' }}>{stats.profile ?? 'balanced'}</strong>
              </div>
              <div>
                <span>Feed Quality</span>
                <strong className={(stats.quality?.score ?? 0) >= 75 ? 'ok' : (stats.quality?.score ?? 0) >= 50 ? 'warn' : 'bad'}>
                  {Math.round(stats.quality?.score ?? 0)}/100
                </strong>
              </div>
              <div>
                <span>ML Model</span>
                <strong className={risk?.trained_on_real_data || stats.mode === 'demo' ? 'ok' : 'warn'}>
                  {stats.mode === 'demo' ? 'Demo Baseline' : risk?.trained_on_real_data ? 'Real Data' : 'Baseline'}
                </strong>
              </div>
            </div>
          </div>

          {/* Alerts */}
          <div className="card">
            <div className="card-title"><AlertTriangle size={15} color="#f59e0b" />Active Alerts</div>
            <div className="status-list">
              {(stats.alerts ?? []).length === 0
                ? <div><span>No active alerts</span><strong className="ok">Clear</strong></div>
                : (stats.alerts ?? []).map((a, i) => (
                    <div key={`${a.type}-${i}`}>
                      <span>{a.message}</span>
                      <strong className={a.severity === 'high' ? 'bad' : a.severity === 'medium' ? 'warn' : 'ok'}>
                        {a.severity}
                      </strong>
                    </div>
                  ))
              }
            </div>
          </div>

        </aside>

        {/* Density history chart */}
        <section className="card density-chart-panel">
          <div className="card-title"><TrendingUp size={15} color="#818cf8" />Traffic Density History</div>
          <div className="chart-container">
            <Line data={densityChartData} options={densityOpts} />
          </div>
          <div className="chart-footer">
            <span>{stats.mode === 'demo' ? 'Replay-safe deterministic history' : 'DB logged every 3 s · polled every 5 s'}</span>
            <span>Source: {stats.mode === 'demo' ? 'Safe Demo Engine' : 'Vision Engine'}</span>
          </div>
        </section>

        {/* Per-class trend chart */}
        <section className="card class-chart-panel">
          <div className="card-title"><TrendingUp size={15} color="#818cf8" />Per-Class Trend · Line Crossings</div>
          <div className="chart-container">
            <Line data={classChartData} options={classOpts} />
          </div>
          <div className="chart-footer">
            <span>N→S: {stats.line_crossings?.north_to_south ?? 0}</span>
            <span>S→N: {stats.line_crossings?.south_to_north ?? 0}</span>
          </div>
        </section>

      </main>
    </div>
  );
};

export default App;
