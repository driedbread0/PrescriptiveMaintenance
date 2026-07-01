import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Cpu,
  Database,
  Gauge,
  Pause,
  Play,
  RefreshCcw,
  Server,
  Thermometer,
  Waves,
  Wifi,
  Zap
} from 'lucide-react';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '';
const DEFAULT_DEVICE = 'ESP32-DEMO-001';

function format(value, digits = 2) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(digits) : '--';
}

function compact(value) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'number') return Number.isInteger(value) ? value : value.toFixed(4);
  const text = String(value);
  return text.length > 44 ? `${text.slice(0, 44)}...` : text;
}

async function api(path, options) {
  const response = await fetch(`${API_BASE}${path}`, options);
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!response.ok) {
    throw new Error(data?.error || data?.detail || text || response.statusText);
  }
  return data;
}

function Sparkline({ series, colors = ['#137f75'], className = '' }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const draw = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const width = Math.max(1, Math.floor(rect.width * dpr));
      const height = Math.max(1, Math.floor(rect.height * dpr));
      canvas.width = width;
      canvas.height = height;

      const ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, width, height);

      const normalized = Array.isArray(series?.[0]) ? series : [series || []];
      const all = normalized.flat().map(Number).filter(Number.isFinite);
      if (!all.length) return;

      const min = Math.min(...all);
      const max = Math.max(...all);
      const pad = (max - min) * 0.12 || 1;
      const lo = min - pad;
      const hi = max + pad;

      ctx.strokeStyle = 'rgba(25, 32, 39, 0.09)';
      ctx.lineWidth = dpr;
      for (let index = 1; index < 4; index += 1) {
        const y = (height * index) / 4;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(width, y);
        ctx.stroke();
      }

      normalized.forEach((values, index) => {
        const nums = values.map(Number).filter(Number.isFinite);
        if (!nums.length) return;
        ctx.strokeStyle = colors[index % colors.length];
        ctx.lineWidth = 2.2 * dpr;
        ctx.beginPath();
        nums.forEach((value, valueIndex) => {
          const x = nums.length === 1 ? 0 : (valueIndex / (nums.length - 1)) * width;
          const y = height - ((value - lo) / (hi - lo)) * height;
          if (valueIndex === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();
      });
    };

    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [series, colors]);

  return <canvas ref={canvasRef} className={`chart ${className}`} />;
}

function Spectrum({ bins, bearingMarkers = [] }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const draw = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const width = Math.max(1, Math.floor(rect.width * dpr));
      const height = Math.max(1, Math.floor(rect.height * dpr));
      canvas.width = width;
      canvas.height = height;

      const ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, width, height);
      const usable = Array.isArray(bins) ? bins.slice(0, 80) : [];
      if (!usable.length) return;

      const maxFreq = Math.max(...usable.map((bin) => Number(bin.frequency_hz) || 0), 1);
      const max = Math.max(...usable.map((bin) => Number(bin.amplitude) || 0), 1e-9);
      const gap = 2 * dpr;
      const barWidth = Math.max(2 * dpr, width / usable.length - gap);

      usable.forEach((bin, index) => {
        const amplitude = Number(bin.amplitude) || 0;
        const barHeight = (amplitude / max) * height * 0.92;
        const x = index * (barWidth + gap);
        const y = height - barHeight;
        ctx.fillStyle = index % 5 === 0 ? '#d06431' : '#137f75';
        ctx.fillRect(x, y, barWidth, barHeight);
      });

      const markerColors = {
        shaft: '#2e5aac',
        ftf: '#69727d',
        bpfo: '#d06431',
        bpfi: '#b83242',
        bsf: '#c9911d'
      };

      bearingMarkers.forEach((marker) => {
        const frequency = Number(marker.hz);
        if (!Number.isFinite(frequency) || frequency <= 0) return;
        const x = (frequency / maxFreq) * width;
        ctx.strokeStyle = markerColors[marker.label] || '#2e5aac';
        ctx.lineWidth = 1.5 * dpr;
        ctx.setLineDash([4 * dpr, 4 * dpr]);
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, height);
        ctx.stroke();
        ctx.setLineDash([]);
      });
    };

    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [bins, bearingMarkers]);

  return <canvas ref={canvasRef} className="chart" />;
}

function parseJsonArray(value) {
  if (!value) return [];
  if (Array.isArray(value)) return value;
  try {
    return JSON.parse(value);
  } catch {
    return [];
  }
}

function parseBins(value) {
  return parseJsonArray(value);
}

function latestStateClass(state) {
  return String(state || '').toLowerCase();
}

function MetricCard({ icon: Icon, label, value, unit, detail, tone = 'neutral', children }) {
  return (
    <section className={`metric metric-${tone}`}>
      <header>
        <span className="metric-icon"><Icon size={18} /></span>
        <span>{label}</span>
      </header>
      <div className="metric-value">
        <strong>{value}</strong>
        {unit ? <em>{unit}</em> : null}
      </div>
      <p>{detail}</p>
      {children}
    </section>
  );
}

function StatusPill({ icon: Icon, label, ok, text }) {
  return (
    <div className={`status-pill ${ok ? 'is-ok' : 'is-warn'}`}>
      <Icon size={16} />
      <span>{label}</span>
      <strong>{text}</strong>
    </div>
  );
}

function DataTable({ rows, columns, empty = 'No rows yet' }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {columns.map((column) => <th key={column.key}>{column.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.length ? rows.map((row, index) => (
            <tr key={`${row.id || row.device_uid || 'row'}-${index}`}>
              {columns.map((column) => <td key={column.key}>{compact(row[column.key])}</td>)}
            </tr>
          )) : (
            <tr>
              <td colSpan={columns.length}>{empty}</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function SyntheticStreamButton({ running, onToggle }) {
  const Icon = running ? Pause : Play;
  return (
    <button type="button" className={running ? 'button button-danger' : 'button'} onClick={onToggle}>
      <Icon size={16} />
      <span>{running ? 'Stop Test Stream' : 'Start Test Stream'}</span>
    </button>
  );
}

export default function App() {
  const [view, setView] = useState('overview');
  const [devices, setDevices] = useState([]);
  const [selectedDevice, setSelectedDevice] = useState(DEFAULT_DEVICE);
  const [dbStatus, setDbStatus] = useState(null);
  const [mqttStatus, setMqttStatus] = useState(null);
  const [latest, setLatest] = useState({ latest: null, diagnostics: null });
  const [history, setHistory] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [diagnosticsRows, setDiagnosticsRows] = useState([]);
  const [sensorRows, setSensorRows] = useState([]);
  const [fftRows, setFftRows] = useState([]);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');
  const streamRef = useRef(null);
  const streamClockRef = useRef(0);

  const deviceOptions = devices.length ? devices : [{ device_uid: selectedDevice, machine_state: 'NO DATA' }];
  const row = latest.latest;
  const diag = latest.diagnostics;
  const bins = useMemo(() => parseBins(diag?.bins_json), [diag]);
  const bearingMatches = useMemo(() => parseJsonArray(diag?.bearing_matches_json), [diag]);
  const bearingMarkers = useMemo(() => {
    const markers = [
      { label: 'shaft', hz: diag?.shaft_frequency_hz },
      { label: 'ftf', hz: diag?.bearing_ftf_hz },
      { label: 'bpfo', hz: diag?.bearing_bpfo_hz },
      { label: 'bpfi', hz: diag?.bearing_bpfi_hz },
      { label: 'bsf', hz: diag?.bearing_bsf_hz }
    ];
    return markers.filter((marker) => Number(marker.hz) > 0);
  }, [diag]);

  async function refresh() {
    try {
      const [db, mqtt, deviceList] = await Promise.all([
        api('/api/db/status').catch((exc) => ({ connected: false, error: exc.message })),
        api('/api/mqtt/status').catch((exc) => ({ connected: false, last_error: exc.message })),
        api('/api/db/devices').catch(() => [])
      ]);

      const nextDevices = Array.isArray(deviceList) ? deviceList : [];
      const stillValid = nextDevices.some((device) => device.device_uid === selectedDevice);
      const nextDevice = stillValid ? selectedDevice : nextDevices[0]?.device_uid || selectedDevice || DEFAULT_DEVICE;

      setDbStatus(db);
      setMqttStatus(mqtt);
      setDevices(nextDevices);
      setSelectedDevice(nextDevice);

      const query = `device_uid=${encodeURIComponent(nextDevice)}`;
      const [nextLatest, nextHistory, nextAlerts, nextSensors, nextDiagnostics, nextFft] = await Promise.all([
        api(`/api/latest?${query}`),
        api(`/api/history?${query}&limit=256`),
        api(`/api/db/alerts?${query}&limit=10`),
        api(`/api/db/sensor-data?${query}&limit=100`),
        api(`/api/db/diagnostics?${query}&limit=100`),
        api(`/api/db/fft?${query}&limit=100`)
      ]);

      setLatest(nextLatest);
      setHistory(Array.isArray(nextHistory) ? nextHistory : []);
      setAlerts(Array.isArray(nextAlerts) ? nextAlerts : []);
      setSensorRows(Array.isArray(nextSensors) ? nextSensors : []);
      setDiagnosticsRows(Array.isArray(nextDiagnostics) ? nextDiagnostics : []);
      setFftRows(Array.isArray(nextFft) ? nextFft : []);
      setError('');
    } catch (exc) {
      setError(exc.message);
    }
  }

  async function sendSynthetic() {
    const deviceUid = selectedDevice || DEFAULT_DEVICE;
    streamClockRef.current += 0.05;
    const time = streamClockRef.current;
    const fault = time > 18 ? Math.min(1, (time - 18) / 20) : 0;
    const vibration = 0.32 * Math.sin(2 * Math.PI * 16 * time) + fault * 0.18 * Math.sin(2 * Math.PI * 33 * time);
    const noise = (scale) => (Math.random() - 0.5) * scale;

    await api('/api/data', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        device_uid: deviceUid,
        machine_name: 'Synthetic Compressor Rig',
        timestamp: new Date().toISOString(),
        temperature: 42 + Math.min(18, time * 0.018) + Math.sin(time / 8) + noise(0.18),
        current: 6.4 + 1.2 * Math.sin(time / 3) + fault * 1.8 + noise(0.2),
        accel: {
          x: vibration + noise(0.03),
          y: 0.72 * vibration + noise(0.03),
          z: 1 + 0.4 * vibration + noise(0.02)
        },
        gyro: {
          x: 2 * Math.sin(time / 4) + noise(0.25),
          y: 1.5 * Math.cos(time / 5) + noise(0.25),
          z: 1.2 * Math.sin(time / 6) + fault + noise(0.25)
        },
        bearing: {
          shaft_rpm: 1800,
          ball_count: 8,
          ball_diameter_mm: 7.94,
          pitch_diameter_mm: 39.0,
          contact_angle_deg: 0
        }
      })
    });
  }

  function toggleSynthetic() {
    if (streamRef.current) {
      clearInterval(streamRef.current);
      streamRef.current = null;
      setRunning(false);
      return;
    }

    streamRef.current = setInterval(() => {
      sendSynthetic().catch((exc) => setError(exc.message));
    }, 250);
    setRunning(true);
  }

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 1500);
    return () => {
      clearInterval(timer);
      if (streamRef.current) clearInterval(streamRef.current);
    };
  }, []);

  useEffect(() => {
    refresh();
  }, [selectedDevice]);

  const score = Number(diag?.health_score);
  const state = diag?.machine_state || 'NO DATA';
  const scoreStyle = {
    '--score': `${Number.isFinite(score) ? Math.max(0, Math.min(100, score)) : 0}%`
  };

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <Cpu size={24} />
          <div>
            <strong>Sentinel Machina</strong>
            <span>Predictive Maintenance</span>
          </div>
        </div>
        <nav>
          <button type="button" className={view === 'overview' ? 'nav-active' : ''} onClick={() => setView('overview')}>
            <Activity size={18} />
            <span>Overview</span>
          </button>
          <button type="button" className={view === 'database' ? 'nav-active' : ''} onClick={() => setView('database')}>
            <Database size={18} />
            <span>Database</span>
          </button>
        </nav>
      </aside>

      <section className="workspace">
        <header className="topbar">
          <div>
            <label htmlFor="device">Device</label>
            <select id="device" value={selectedDevice} onChange={(event) => setSelectedDevice(event.target.value)}>
              {deviceOptions.map((device) => (
                <option key={device.device_uid} value={device.device_uid}>
                  {device.device_uid} / {device.machine_state || 'NO STATE'}
                </option>
              ))}
            </select>
          </div>
          <div className="topbar-actions">
            <StatusPill icon={Server} label="DB" ok={dbStatus?.connected} text={dbStatus?.connected ? dbStatus.database_name : 'offline'} />
            <StatusPill icon={Wifi} label="MQTT" ok={mqttStatus?.connected} text={mqttStatus?.connected ? `${mqttStatus.host}:${mqttStatus.port}` : 'offline'} />
            <button type="button" className="button button-secondary" onClick={refresh}>
              <RefreshCcw size={16} />
              <span>Refresh</span>
            </button>
            <SyntheticStreamButton running={running} onToggle={toggleSynthetic} />
          </div>
        </header>

        {error ? (
          <div className="error-banner">
            <AlertTriangle size={18} />
            <span>{error}</span>
          </div>
        ) : null}

        {view === 'overview' ? (
          <section className="overview-grid">
            <section className="health-panel">
              <div className="health-gauge" style={scoreStyle}>
                <span>{Number.isFinite(score) ? Math.round(score) : '--'}</span>
              </div>
              <div>
                <p>Machine State</p>
                <h1 className={latestStateClass(state)}>{state}</h1>
                <dl>
                  <div><dt>Samples</dt><dd>{diag?.sample_count || history.length || 0}</dd></div>
                  <div><dt>Rate</dt><dd>{format(diag?.sample_rate_hz, 1)} Hz</dd></div>
                  <div><dt>Device IP</dt><dd>{devices.find((device) => device.device_uid === selectedDevice)?.ip_address || '--'}</dd></div>
                </dl>
              </div>
            </section>

            <MetricCard
              icon={Thermometer}
              label="Temperature"
              value={format(row?.temperature_c, 1)}
              unit="C"
              detail={`Trend ${format(diag?.temp_trend_c_per_min, 4)} C/min`}
              tone={Number(row?.temperature_c) >= 65 ? 'warning' : 'neutral'}
            >
              <Sparkline series={history.map((item) => Number(item.temperature_c) || 0)} colors={['#d06431']} />
            </MetricCard>

            <MetricCard
              icon={Zap}
              label="Current"
              value={format(row?.current_a, 2)}
              unit="A"
              detail={`RMS ${format(diag?.current_rms_a, 2)} A / crest ${format(diag?.current_crest_factor, 2)}`}
              tone={Number(row?.current_a) >= 10 ? 'warning' : 'neutral'}
            >
              <Sparkline series={history.map((item) => Number(item.current_a) || 0)} colors={['#2e5aac']} />
            </MetricCard>

            <MetricCard
              icon={Waves}
              label="Vibration"
              value={format(diag?.vibration_rms_g, 4)}
              unit="g RMS"
              detail={`Crest ${format(diag?.vibration_crest_factor, 2)} / kurtosis ${format(diag?.vibration_kurtosis, 2)} / peak ${format(diag?.vibration_peak_g, 4)} g`}
              tone={Number(diag?.vibration_rms_g) >= 0.7 ? 'danger' : 'neutral'}
            >
              <Sparkline
                series={[
                  history.map((item) => Number(item.accel_x) || 0),
                  history.map((item) => Number(item.accel_y) || 0),
                  history.map((item) => Number(item.accel_z) || 0)
                ]}
                colors={['#137f75', '#d06431', '#2e5aac']}
              />
            </MetricCard>

            <MetricCard
              icon={Gauge}
              label="Dominant Frequency"
              value={format(diag?.dominant_frequency_hz, 2)}
              unit="Hz"
              detail={`Entropy ${format(diag?.spectral_entropy, 3)} / centroid ${format(diag?.spectral_centroid_hz, 2)} Hz / bandwidth ${format(diag?.spectral_bandwidth_hz, 2)} Hz`}
            >
              <Spectrum bins={bins} bearingMarkers={bearingMarkers} />
            </MetricCard>

            <section className="bearing-panel">
              <header>
                <h2>Bearing Frequencies</h2>
                <span>{format((Number(diag?.bearing_match_score) || 0) * 100, 0)}% match</span>
              </header>
              <dl className="bearing-grid">
                <div><dt>Shaft</dt><dd>{format(diag?.shaft_frequency_hz, 2)} Hz</dd></div>
                <div><dt>FTF</dt><dd>{format(diag?.bearing_ftf_hz, 2)} Hz</dd></div>
                <div><dt>BPFO</dt><dd>{format(diag?.bearing_bpfo_hz, 2)} Hz</dd></div>
                <div><dt>BPFI</dt><dd>{format(diag?.bearing_bpfi_hz, 2)} Hz</dd></div>
                <div><dt>BSF</dt><dd>{format(diag?.bearing_bsf_hz, 2)} Hz</dd></div>
              </dl>
              <div className="bearing-matches">
                {bearingMatches.length ? bearingMatches.map((match) => (
                  <article key={`${match.label}-${match.target_hz}`} className="bearing-match">
                    <strong>{String(match.label || '').toUpperCase()}</strong>
                    <span>{format(match.matched_hz, 2)} Hz</span>
                    <p>Target {format(match.target_hz, 2)} Hz / amp {format(match.amplitude, 4)}</p>
                  </article>
                )) : (
                  <article className="bearing-match">
                    <strong>No aligned peaks yet</strong>
                    <span>waiting</span>
                    <p>Collect more vibration samples to compare spectrum peaks against bearing lines.</p>
                  </article>
                )}
              </div>
            </section>

            <section className="alerts-panel">
              <header>
                <h2>Alerts</h2>
                <span>{alerts.length}</span>
              </header>
              <div className="alerts-list">
                {alerts.length ? alerts.map((alert) => (
                  <article key={alert.id} className={`alert alert-${alert.severity}`}>
                    <strong>{alert.title}</strong>
                    <span>{alert.severity}</span>
                    <p>{alert.message}</p>
                  </article>
                )) : (
                  <article className="alert">
                    <strong>Waiting for readings</strong>
                    <span>idle</span>
                    <p>No active diagnostic rows are available for this device.</p>
                  </article>
                )}
              </div>
            </section>
          </section>
        ) : (
          <section className="database-grid">
            <section className="table-panel wide">
              <header><h2>Registered Devices</h2><span>{devices.length} rows</span></header>
              <DataTable
                rows={devices}
                columns={[
                  { key: 'id', label: 'ID' },
                  { key: 'device_uid', label: 'Device UID' },
                  { key: 'machine_name', label: 'Machine' },
                  { key: 'ip_address', label: 'IP' },
                  { key: 'status', label: 'Status' },
                  { key: 'health_score', label: 'Health' },
                  { key: 'machine_state', label: 'State' },
                  { key: 'last_seen', label: 'Last Seen' }
                ]}
              />
            </section>

            <section className="table-panel wide">
              <header><h2>Sensor Readings</h2><span>{sensorRows.length} rows</span></header>
              <DataTable
                rows={sensorRows}
                columns={[
                  { key: 'id', label: 'ID' },
                  { key: 'device_uid', label: 'Device UID' },
                  { key: 'recorded_at', label: 'Recorded' },
                  { key: 'temperature_c', label: 'Temp C' },
                  { key: 'current_a', label: 'Current A' },
                  { key: 'accel_x', label: 'Accel X' },
                  { key: 'accel_y', label: 'Accel Y' },
                  { key: 'accel_z', label: 'Accel Z' },
                  { key: 'gyro_magnitude_dps', label: 'Gyro DPS' }
                ]}
              />
            </section>

            <section className="table-panel">
              <header><h2>Diagnostics</h2><span>{diagnosticsRows.length} rows</span></header>
              <DataTable
                rows={diagnosticsRows}
                columns={[
                  { key: 'id', label: 'ID' },
                  { key: 'recorded_at', label: 'Recorded' },
                  { key: 'health_score', label: 'Health' },
                  { key: 'machine_state', label: 'State' },
                  { key: 'sample_rate_hz', label: 'Hz' },
                  { key: 'vibration_rms_g', label: 'Vib RMS' },
                  { key: 'vibration_crest_factor', label: 'Vib Crest' },
                  { key: 'vibration_kurtosis', label: 'Kurtosis' },
                  { key: 'spectral_entropy', label: 'Entropy' },
                  { key: 'bearing_match_score', label: 'Bearing Match' },
                  { key: 'temp_trend_c_per_min', label: 'Temp Trend' }
                ]}
              />
            </section>

            <section className="table-panel">
              <header><h2>FFT</h2><span>{fftRows.length} rows</span></header>
              <DataTable
                rows={fftRows}
                columns={[
                  { key: 'id', label: 'ID' },
                  { key: 'recorded_at', label: 'Recorded' },
                  { key: 'dominant_frequency_hz', label: 'Dominant Hz' },
                  { key: 'spectral_entropy', label: 'Entropy' },
                  { key: 'bearing_bpfo_hz', label: 'BPFO Hz' },
                  { key: 'bearing_bpfi_hz', label: 'BPFI Hz' },
                  { key: 'bearing_match_score', label: 'Match' },
                  { key: 'spectral_centroid_hz', label: 'Centroid Hz' }
                ]}
              />
            </section>
          </section>
        )}
      </section>
    </main>
  );
}
