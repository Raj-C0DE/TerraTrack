import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { CircleMarker, MapContainer, Popup, TileLayer } from "react-leaflet";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, Device, Hotspot, LiveEvent, logout, Overview, Report, Settings, token, websocketUrl } from "./api";

type Page = "overview" | "live" | "map" | "analytics" | "devices" | "reports" | "settings";

const navItems: { id: Page; label: string; icon: string }[] = [
  { id: "overview", label: "Overview", icon: "???" },
  { id: "live", label: "Live monitoring", icon: "???" },
  { id: "map", label: "Pothole map", icon: "???" },
  { id: "analytics", label: "Analytics", icon: "???" },
  { id: "devices", label: "Devices", icon: "???" },
  { id: "reports", label: "Reports", icon: "???" },
  { id: "settings", label: "Admin settings", icon: "???" },
];

const severityColors: Record<string, string> = {
  critical: "#e45f50",
  high: "#e89a4f",
  medium: "#e6c458",
  low: "#65b6a9",
};

function formatDate(value: string | null): string {
  return value ? new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "???";
}

function Login({ onLogin }: { onLogin: () => void }): JSX.Element {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    try {
      const result = await api.login(email, password);
      localStorage.setItem("terratrack_token", result.access_token);
      onLogin();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in");
    }
  };
  return (
    <main className="login-shell">
      <div className="login-card">
        <div className="brand-mark">TT</div>
        <p className="eyebrow">CLOUD ROAD INTELLIGENCE</p>
        <h1>See the road<br /><em>as it changes.</em></h1>
        <p className="muted">Sign in to your TerraTrack operations console.</p>
        <form onSubmit={submit} className="login-form">
          <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></label>
          <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></label>
          {error && <div className="error-banner">{error}</div>}
          <button className="primary-button" type="submit">Open console <span>???</span></button>
        </form>
        <p className="login-foot">TerraTrack ?? sensor-estimated locations require field verification</p>
      </div>
      <div className="login-art"><div className="art-grid" /><div className="art-copy"><span>01</span><strong>Every bump<br />tells a story.</strong><small>Turn crowdsourced motion into safer roads.</small></div></div>
    </main>
  );
}

function MetricCard({ label, value, note, accent = "teal", icon }: { label: string; value: string | number; note: string; accent?: string; icon: string }): JSX.Element {
  return <article className={`metric-card ${accent}`}><div className="metric-top"><span>{label}</span><span className="metric-icon">{icon}</span></div><strong>{value}</strong><small>{note}</small></article>;
}

function OverviewPage({ overview, hotspots }: { overview: Overview | null; hotspots: Hotspot[] }): JSX.Element {
  const chart = overview?.daily_series || [];
  return <div className="page-content">
    <div className="page-heading"><div><p className="eyebrow">FIELD PICTURE ?? TODAY</p><h2>Good morning, operator.</h2><p className="muted">A clear view of what the network is sensing across your roads.</p></div><div className="status-pill"><span className="pulse" /> Cloud systems nominal</div></div>
    <section className="metric-grid">
      <MetricCard label="Total detections" value={overview?.total_detections ?? "???"} note="All time ?? sensor events" accent="teal" icon="???" />
      <MetricCard label="Today's events" value={overview?.today_events ?? "???"} note="UTC observation window" accent="sun" icon="???" />
      <MetricCard label="Pothole clusters" value={overview?.total_clusters ?? "???"} note="Active estimated locations" accent="blue" icon="???" />
      <MetricCard label="Critical hotspots" value={overview?.critical_hotspots ?? "???"} note="Require field attention" accent="coral" icon="!" />
    </section>
    <section className="content-grid two-thirds">
      <article className="panel chart-panel"><div className="panel-heading"><div><p className="eyebrow">NETWORK ACTIVITY</p><h3>Detection rhythm</h3></div><span className="panel-note">Last 30 days</span></div><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chart}><defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#4ba99b" stopOpacity={0.34} /><stop offset="100%" stopColor="#4ba99b" stopOpacity={0.02} /></linearGradient></defs><CartesianGrid vertical={false} stroke="#e5eceb" /><XAxis dataKey="date" tickFormatter={(value) => value.slice(5)} tickLine={false} axisLine={false} /><YAxis allowDecimals={false} tickLine={false} axisLine={false} width={30} /><Tooltip /><Area type="monotone" dataKey="count" stroke="#287d76" fill="url(#area)" strokeWidth={2} /></AreaChart></ResponsiveContainer></div></article>
      <article className="panel hotspot-panel"><div className="panel-heading"><div><p className="eyebrow">PRIORITY LOCATIONS</p><h3>Top hotspots</h3></div><span className="panel-note">Live ranking</span></div>{hotspots.slice(0, 5).map((hotspot, index) => <div className="hotspot-row" key={hotspot.cluster_id}><span className="rank">0{index + 1}</span><div className="hotspot-location"><strong>{hotspot.latitude.toFixed(5)}, {hotspot.longitude.toFixed(5)}</strong><small>{hotspot.unique_device_count} vehicle{hotspot.unique_device_count === 1 ? "" : "s"} ?? {hotspot.detection_count} detections</small></div><span className={`severity ${hotspot.severity}`}>{hotspot.severity}</span></div>)}{hotspots.length === 0 && <EmptyState label="No hotspots have been processed yet." />}</article>
    </section>
  </div>;
}

function LivePage({ events, connection }: { events: LiveEvent[]; connection: boolean }): JSX.Element {
  return <div className="page-content"><div className="page-heading"><div><p className="eyebrow">STREAMING TELEMETRY</p><h2>Live monitoring</h2><p className="muted">Every accepted event appears here without a browser refresh.</p></div><div className={`status-pill ${connection ? "good" : "bad"}`}><span className="pulse" /> {connection ? "WebSocket connected" : "Reconnecting???"}</div></div><article className="panel table-panel"><div className="panel-heading"><div><h3>Incoming events</h3><span className="panel-note">Newest first ?? {events.length} loaded</span></div></div><EventTable events={events} /></article></div>;
}

function EventTable({ events }: { events: LiveEvent[] }): JSX.Element {
  if (!events.length) return <EmptyState label="Waiting for the first accepted sensor event." />;
  return <div className="table-scroll"><table><thead><tr><th>Event</th><th>Device</th><th>Location</th><th>Vibration</th><th>Classification</th><th>Observed</th></tr></thead><tbody>{events.map((event) => <tr key={event.event_id}><td><code>{event.event_id.slice(0, 18)}</code></td><td><strong>{event.device_id}</strong>{event.is_simulated && <span className="sim-label">SIM</span>}</td><td>{event.latitude.toFixed(5)}, {event.longitude.toFixed(5)}</td><td><strong>{event.vibration_magnitude.toFixed(2)}</strong> <small>m/s??</small></td><td><span className={`severity ${event.severity}`}>{event.classification.replaceAll("_", " ")}</span></td><td>{formatDate(event.timestamp)}</td></tr>)}</tbody></table></div>;
}

function LegacyMapPage({ hotspots }: { hotspots: Hotspot[] }): JSX.Element {
  const [severity, setSeverity] = useState("");
  const visible = severity ? hotspots.filter((hotspot) => hotspot.severity === severity) : hotspots;
  return <div className="page-content map-page"><div className="page-heading"><div><p className="eyebrow">SPATIAL INTELLIGENCE</p><h2>Pothole map</h2><p className="muted">Clusters are estimated from geographically nearby accepted detections.</p></div><label className="compact-field">Severity<select value={severity} onChange={(event) => setSeverity(event.target.value)}><option value="">All levels</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label></div><div className="map-layout"><article className="panel map-card"><MapContainer center={[20, 78]} zoom={5} scrollWheelZoom className="map"><TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />{visible.map((hotspot) => <CircleMarker center={[hotspot.latitude, hotspot.longitude]} radius={Math.min(18, 7 + hotspot.detection_count)} pathOptions={{ color: severityColors[hotspot.severity] || severityColors.low, fillColor: severityColors[hotspot.severity] || severityColors.low, fillOpacity: 0.72 }} key={hotspot.cluster_id}><Popup><strong>{hotspot.severity.toUpperCase()} hotspot</strong><br />{hotspot.latitude.toFixed(6)}, {hotspot.longitude.toFixed(6)}<br />{hotspot.detection_count} detections ?? {hotspot.unique_device_count} devices<br />Confidence {(hotspot.confidence * 100).toFixed(0)}%<br /><a target="_blank" rel="noreferrer" href={`https://www.google.com/maps/search/?api=1&query=${hotspot.latitude},${hotspot.longitude}`}>Open in Google Maps ???</a></Popup></CircleMarker>)}</MapContainer></article><article className="panel map-list"><div className="panel-heading"><h3>Hotspot detail</h3><span className="panel-note">{visible.length} locations</span></div>{visible.map((hotspot, index) => <div className="map-list-row" key={hotspot.cluster_id}><div className="map-dot" style={{ background: severityColors[hotspot.severity] }} /><div><strong>{index + 1}. {hotspot.latitude.toFixed(5)}, {hotspot.longitude.toFixed(5)}</strong><small>{hotspot.detection_count} detections ?? {hotspot.unique_device_count} unique devices</small></div><span className={`severity ${hotspot.severity}`}>{hotspot.severity}</span></div>)}{!visible.length && <EmptyState label="No matching hotspots." />}</article></div></div>;
}

function MapPage({ hotspots, devices }: { hotspots: Hotspot[]; devices: Device[] }): JSX.Element {
  const [severity, setSeverity] = useState("");
  const [days, setDays] = useState(30);
  const [deviceId, setDeviceId] = useState("");
  const [search, setSearch] = useState("");
  const [filteredHotspots, setFilteredHotspots] = useState(hotspots);
  useEffect(() => { api.hotspots(days, severity, deviceId).then(setFilteredHotspots).catch(() => setFilteredHotspots([])); }, [days, severity, deviceId]);
  const visible = filteredHotspots.filter((hotspot) => !search || `${hotspot.latitude},${hotspot.longitude}`.includes(search.trim()));
  return <div className="page-content map-page">
    <div className="page-heading">
      <div><p className="eyebrow">SPATIAL INTELLIGENCE</p><h2>Pothole map</h2><p className="muted">Clusters are estimated from geographically nearby accepted detections.</p></div>
      <div className="map-filters"><input className="map-search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Find latitude / longitude" /><label className="compact-field">Window<select value={days} onChange={(event) => setDays(Number(event.target.value))}><option value={1}>24 hours</option><option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option></select></label><label className="compact-field">Device<select value={deviceId} onChange={(event) => setDeviceId(event.target.value)}><option value="">All devices</option>{devices.map((device) => <option key={device.device_id} value={device.device_id}>{device.device_id}</option>)}</select></label><label className="compact-field">Severity<select value={severity} onChange={(event) => setSeverity(event.target.value)}><option value="">All levels</option><option value="critical">Critical</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label></div>
    </div>
    <div className="map-layout"><article className="panel map-card"><MapContainer center={[20, 78]} zoom={5} scrollWheelZoom className="map"><TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />{visible.map((hotspot) => <CircleMarker center={[hotspot.latitude, hotspot.longitude]} radius={Math.min(18, 7 + hotspot.detection_count)} pathOptions={{ color: severityColors[hotspot.severity] || severityColors.low, fillColor: severityColors[hotspot.severity] || severityColors.low, fillOpacity: 0.72 }} key={hotspot.cluster_id}><Popup><strong>{hotspot.severity.toUpperCase()} hotspot</strong><br />{hotspot.latitude.toFixed(6)}, {hotspot.longitude.toFixed(6)}<br />{hotspot.detection_count} detections ?? {hotspot.unique_device_count} devices<br />Confidence {(hotspot.confidence * 100).toFixed(0)}%<br /><a target="_blank" rel="noreferrer" href={`https://www.google.com/maps/search/?api=1&query=${hotspot.latitude},${hotspot.longitude}`}>Open in Google Maps ???</a></Popup></CircleMarker>)}</MapContainer></article><article className="panel map-list"><div className="panel-heading"><h3>Hotspot detail</h3><span className="panel-note">{visible.length} locations ?? {days}d</span></div>{visible.map((hotspot, index) => <div className="map-list-row" key={hotspot.cluster_id}><div className="map-dot" style={{ background: severityColors[hotspot.severity] }} /><div><strong>{index + 1}. {hotspot.latitude.toFixed(5)}, {hotspot.longitude.toFixed(5)}</strong><small>{hotspot.detection_count} detections ?? {hotspot.unique_device_count} unique devices</small></div><span className={`severity ${hotspot.severity}`}>{hotspot.severity}</span></div>)}{!visible.length && <EmptyState label="No matching hotspots." />}</article></div>
  </div>;
}

function LegacyAnalyticsPage({ overview, hotspots }: { overview: Overview | null; hotspots: Hotspot[] }): JSX.Element {
  return <div className="page-content"><div className="page-heading"><div><p className="eyebrow">PATTERN RECOGNITION</p><h2>Analytics</h2><p className="muted">Understand where signals concentrate and how they change over time.</p></div></div><section className="content-grid two-thirds"><article className="panel chart-panel"><div className="panel-heading"><div><p className="eyebrow">SEVERITY PROFILE</p><h3>Classifications</h3></div></div><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><BarChart data={overview?.severity_distribution || []}><CartesianGrid vertical={false} stroke="#e5eceb" /><XAxis dataKey="severity" tickLine={false} axisLine={false} /><YAxis allowDecimals={false} tickLine={false} axisLine={false} /><Tooltip /><Bar dataKey="count" radius={[5, 5, 0, 0]}>{(overview?.severity_distribution || []).map((entry) => <Cell key={entry.severity} fill={severityColors[entry.severity] || "#287d76"} />)}</Bar></BarChart></ResponsiveContainer></div></article><article className="panel"><div className="panel-heading"><div><p className="eyebrow">ROAD PRIORITY</p><h3>Most problematic locations</h3></div></div>{hotspots.slice(0, 10).map((hotspot, index) => <div className="priority-row" key={hotspot.cluster_id}><span>{String(index + 1).padStart(2, "0")}</span><div><strong>{hotspot.latitude.toFixed(5)}, {hotspot.longitude.toFixed(5)}</strong><small>{hotspot.detection_count} detections / {hotspot.unique_device_count} devices</small></div><b>{hotspot.maximum_vibration.toFixed(1)}</b></div>)}</article></section></div>;
}

function AnalyticsPage({ overview, hotspots }: { overview: Overview | null; hotspots: Hotspot[] }): JSX.Element {
  const [period, setPeriod] = useState<"hourly" | "daily" | "weekly" | "monthly" | "device">("daily");
  const [trend, setTrend] = useState<{ period: string; series: { label: string; count: number }[] }>({ period: "daily", series: [] });
  useEffect(() => { api.trends(period, period === "hourly" ? 7 : period === "monthly" ? 365 : 30).then(setTrend).catch(() => setTrend({ period, series: [] })); }, [period]);
  const chartData = trend.series.map((entry) => ({ ...entry, label: period === "device" ? entry.label : entry.label.slice(5, 16) }));
  return <div className="page-content"><div className="page-heading"><div><p className="eyebrow">PATTERN RECOGNITION</p><h2>Analytics</h2><p className="muted">Understand where signals concentrate and how they change over time.</p></div><div className="segmented trend-tabs">{(["hourly", "daily", "weekly", "monthly", "device"] as const).map((item) => <button key={item} className={period === item ? "active" : ""} onClick={() => setPeriod(item)}>{item === "device" ? "By device" : item}</button>)}</div></div><section className="content-grid two-thirds"><article className="panel chart-panel"><div className="panel-heading"><div><p className="eyebrow">DETECTION TREND</p><h3>{period === "device" ? "Events by device" : `${period[0].toUpperCase()}${period.slice(1)} detections`}</h3></div><span className="panel-note">Cloud data</span></div><div className="chart-wrap"><ResponsiveContainer width="100%" height="100%"><AreaChart data={chartData}><defs><linearGradient id="trend-area" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#4ba99b" stopOpacity={0.34} /><stop offset="100%" stopColor="#4ba99b" stopOpacity={0.02} /></linearGradient></defs><CartesianGrid vertical={false} stroke="#e5eceb" /><XAxis dataKey="label" tickLine={false} axisLine={false} /><YAxis allowDecimals={false} tickLine={false} axisLine={false} /><Tooltip /><Area type="monotone" dataKey="count" stroke="#287d76" fill="url(#trend-area)" strokeWidth={2} /></AreaChart></ResponsiveContainer></div></article><article className="panel"><div className="panel-heading"><div><p className="eyebrow">SEVERITY PROFILE</p><h3>Classifications</h3></div></div><div className="chart-wrap short-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={overview?.severity_distribution || []}><CartesianGrid vertical={false} stroke="#e5eceb" /><XAxis dataKey="severity" tickLine={false} axisLine={false} /><YAxis allowDecimals={false} tickLine={false} axisLine={false} /><Tooltip /><Bar dataKey="count" radius={[5, 5, 0, 0]}>{(overview?.severity_distribution || []).map((entry) => <Cell key={entry.severity} fill={severityColors[entry.severity] || "#287d76"} />)}</Bar></BarChart></ResponsiveContainer></div></article></section><article className="panel"><div className="panel-heading"><div><p className="eyebrow">ROAD PRIORITY</p><h3>Most problematic locations</h3></div><span className="panel-note">Top 10</span></div><div className="priority-grid">{hotspots.slice(0, 10).map((hotspot, index) => <div className="priority-row" key={hotspot.cluster_id}><span>{String(index + 1).padStart(2, "0")}</span><div><strong>{hotspot.latitude.toFixed(5)}, {hotspot.longitude.toFixed(5)}</strong><small>{hotspot.detection_count} detections / {hotspot.unique_device_count} devices</small></div><b>{hotspot.maximum_vibration.toFixed(1)}</b></div>)}</div></article></div>;
}

function DevicesPage({ devices }: { devices: Device[] }): JSX.Element {
  return <div className="page-content"><div className="page-heading"><div><p className="eyebrow">FLEET HEALTH</p><h2>Devices</h2><p className="muted">Registration, cellular connection, GPS state, and upload recency.</p></div></div><article className="panel table-panel"><div className="panel-heading"><h3>Registered fleet</h3><span className="panel-note">{devices.length} devices</span></div><div className="table-scroll"><table><thead><tr><th>Device</th><th>State</th><th>Cellular</th><th>GPS</th><th>Signal</th><th>Last communication</th><th>Events</th></tr></thead><tbody>{devices.map((device) => <tr key={device.device_id}><td><strong>{device.device_id}</strong>{device.is_simulated && <span className="sim-label">SIM</span>}<small className="block">FW {device.firmware_version || "unknown"}</small></td><td><span className={`device-state ${device.status}`}><span />{device.status}</span></td><td>{device.network_registered ? "Registered" : "Not registered"}</td><td>{device.gps_fix ? "Fix" : "No fix"}</td><td>{device.signal_strength ?? "???"}</td><td>{formatDate(device.last_communication)}</td><td><strong>{device.total_detections}</strong></td></tr>)}</tbody></table></div>{!devices.length && <EmptyState label="Register a device to start receiving telemetry." />}</article></div>;
}

function ReportsPage(): JSX.Element {
  const [type, setType] = useState<\"daily\" | \"weekly\" | \"monthly\">(\"daily\");
  const [reports, setReports] = useState<Report[]>([]);
  const [error, setError] = useState(\"\");
  const [generating, setGenerating] = useState(false);

  const loadReports = useCallback(async (period: \"daily\" | \"weekly\" | \"monthly\") => {
    try {
      const next = await api.reports(period);
      setReports(next);
      setError(\"\");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : \"Unable to load reports\");
    }
  }, []);

  useEffect(() => { void loadReports(type); }, [type, loadReports]);

  const downloadReport = useCallback(async (id: string, kind: \"pdf\" | \"csv\") => {
    const response = await fetch(api.downloadUrl(id, kind), { headers: { Authorization: `Bearer ${token()}` } });
    if (!response.ok) {
      setError(\"Unable to download report\");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement(\"a\");
    link.href = url;
    link.download = `terratrack-report.${kind}`;
    link.click();
    URL.revokeObjectURL(url);
  }, []);

  const generateTodayReport = async () => {
    setGenerating(true);
    setError(\"\");
    try {
      const today = new Date().toLocaleDateString(\"en-CA\"); // YYYY-MM-DD in local time
      const report = await api.generateReport(\"daily\", today);
      setType(\"daily\");
      await loadReports(\"daily\");
      await downloadReport(report.id, \"pdf\");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : \"Unable to generate today's report\");
    } finally {
      setGenerating(false);
    }
  };

  useEffect(() => {
    const downloadAuthenticated = async (event: MouseEvent) => {
      const anchor = (event.target as HTMLElement).closest<HTMLAnchorElement>(\"a[href*='/api/v1/reports/']\");
      if (!anchor) return;
      event.preventDefault();
      const href = anchor.getAttribute(\"href\") || \"\";
      const kind: \"pdf\" | \"csv\" = href.endsWith(\"/csv\") ? \"csv\" : \"pdf\";
      const id = href.split(\"/\").filter(Boolean).slice(-2, -1)[0];
      if (id) await downloadReport(id, kind);
    };
    document.addEventListener(\"click\", downloadAuthenticated);
    return () => document.removeEventListener(\"click\", downloadAuthenticated);
  }, [downloadReport]);

  return <div className=\"page-content\">
    <div className=\"page-heading\">
      <div><p className=\"eyebrow\">AUTOMATED BRIEFINGS</p><h2>Reports</h2><p className=\"muted\">Cloud-generated road summaries from actual stored observations.</p></div>
      <div className=\"report-header-actions\">
        <button className=\"primary-button report-day-button\" onClick={() => void generateTodayReport()} disabled={generating}>
          {generating ? \"Generating...\" : \"Get today's report\"} <span>↓</span>
        </button>
        <div className=\"segmented\"><button className={type === \"daily\" ? \"active\" : \"\"} onClick={() => setType(\"daily\")}>Daily</button><button className={type === \"weekly\" ? \"active\" : \"\"} onClick={() => setType(\"weekly\")}>Weekly</button><button className={type === \"monthly\" ? \"active\" : \"\"} onClick={() => setType(\"monthly\")}>Monthly</button></div>
      </div>
    </div>
    {error && <div className=\"error-banner\">{error}</div>}
    <article className=\"panel report-list\">{reports.map((report) => <div className=\"report-row\" key={report.id}><div className=\"report-date\"><span>{new Date(report.period_start).toLocaleDateString([], { month: \"short\" })}</span><strong>{new Date(report.period_start).getDate()}</strong></div><div><strong>{report.period_type} road report</strong><small>{report.total_events} events · {report.total_clusters} clusters · generated {formatDate(report.generated_at)}</small></div><div className=\"report-actions\"><a href={api.downloadUrl(report.id, \"csv\")}>CSV ↓</a><a className=\"primary-small\" href={api.downloadUrl(report.id, \"pdf\")}>PDF ↓</a></div></div>)}{!reports.length && <EmptyState label=\"No reports generated for this period yet.\" />}</article>
  </div>;
}

function SettingsPage(): JSX.Element {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [deviceId, setDeviceId] = useState("");
  const [firmware, setFirmware] = useState("1.0.0");
  const [key, setKey] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => { api.settings().then(setSettings).catch(() => setNotice("Unable to load settings")); }, []);
  const save = async (event: FormEvent) => { event.preventDefault(); if (!settings) return; try { setSettings(await api.updateSettings(settings)); setNotice("Settings saved"); } catch (cause) { setNotice(cause instanceof Error ? cause.message : "Unable to save settings"); } };
  const register = async (event: FormEvent) => { event.preventDefault(); try { const result = await fetch("/api/v1/admin/devices/register", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token()}` }, body: JSON.stringify({ device_id: deviceId, firmware_version: firmware, is_simulated: false }) }); const body = await result.json(); if (!result.ok) throw new Error(body.detail); setKey(body.api_key); setNotice("Device registered. Copy the key now; it will not be shown again."); } catch (cause) { setNotice(cause instanceof Error ? cause.message : "Unable to register device"); } };
  if (!settings) return <div className="page-content"><Loading /></div>;
  return <div className="page-content"><div className="page-heading"><div><p className="eyebrow">CONTROL PLANE</p><h2>Admin settings</h2><p className="muted">Tune detection and reporting without redeploying the service.</p></div>{notice && <div className="notice">{notice}</div>}</div><section className="settings-grid"><form className="panel settings-form" onSubmit={save}><div className="panel-heading"><div><p className="eyebrow">DETECTION ENGINE</p><h3>Signal rules</h3></div></div><label>Vibration threshold <span>m/s??</span><input type="number" step="0.1" value={settings.event_threshold_mps2} onChange={(e) => setSettings({ ...settings, event_threshold_mps2: Number(e.target.value) })} /></label><label>GPS accuracy ceiling <span>meters</span><input type="number" step="1" value={settings.max_gps_accuracy_meters} onChange={(e) => setSettings({ ...settings, max_gps_accuracy_meters: Number(e.target.value) })} /></label><label>Clustering radius <span>meters</span><input type="number" step="1" value={settings.cluster_radius_meters} onChange={(e) => setSettings({ ...settings, cluster_radius_meters: Number(e.target.value) })} /></label><label>Unique device confirmations<input type="number" min="1" value={settings.min_unique_device_confirmations} onChange={(e) => setSettings({ ...settings, min_unique_device_confirmations: Number(e.target.value) })} /></label><label>Same-device cooldown <span>seconds</span><input type="number" min="0" value={settings.event_cooldown_seconds} onChange={(e) => setSettings({ ...settings, event_cooldown_seconds: Number(e.target.value) })} /></label><button className="primary-button" type="submit">Save detection rules <span>???</span></button></form><div className="side-stack"><form className="panel settings-form" onSubmit={register}><div className="panel-heading"><div><p className="eyebrow">FLEET ONBOARDING</p><h3>Register device</h3></div></div><label>Device ID<input value={deviceId} onChange={(e) => setDeviceId(e.target.value)} placeholder="TT_DEVICE_001" required /></label><label>Firmware version<input value={firmware} onChange={(e) => setFirmware(e.target.value)} /></label><button className="secondary-button" type="submit">Issue device key</button>{key && <div className="key-box"><small>ONE-TIME API KEY</small><code>{key}</code></div>}</form><div className="panel info-panel"><p className="eyebrow">REPORT SCHEDULE</p><h3>{settings.report_time} <small>{settings.report_timezone}</small></h3><p>Daily reports run in the cloud. Weekly and monthly summaries are created at the end of their completed period.</p></div></div></section></div>;
}

function EmptyState({ label }: { label: string }): JSX.Element { return <div className="empty-state"><span>???</span>{label}</div>; }
function Loading(): JSX.Element { return <div className="loading"><span className="pulse" /> Loading TerraTrack???</div>; }

function App(): JSX.Element {
  const [signedIn, setSignedIn] = useState(Boolean(token()));
  const [page, setPage] = useState<Page>("overview");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [hotspots, setHotspots] = useState<Hotspot[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [connection, setConnection] = useState(false);
  const [error, setError] = useState("");
  const refresh = useCallback(async () => { try { const [nextOverview, nextHotspots, nextDevices, nextEvents] = await Promise.all([api.overview(), api.hotspots(), api.devices(), api.events()]); setOverview(nextOverview); setHotspots(nextHotspots); setDevices(nextDevices); setEvents(nextEvents); setError(""); } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to load TerraTrack data"); } }, []);
  useEffect(() => { if (signedIn) void refresh(); }, [signedIn, refresh]);
  useEffect(() => { const handler = () => setSignedIn(false); window.addEventListener("terratrack-logout", handler); return () => window.removeEventListener("terratrack-logout", handler); }, []);
  useEffect(() => { if (!signedIn) return; let socket: WebSocket; let retry: number; let keepalive: number; let stopped = false; const connect = () => { socket = new WebSocket(websocketUrl()); socket.onopen = () => { setConnection(true); keepalive = window.setInterval(() => { if (socket.readyState === WebSocket.OPEN) socket.send("ping"); }, 25000); }; socket.onclose = () => { setConnection(false); window.clearInterval(keepalive); if (!stopped) retry = window.setTimeout(connect, 3000); }; socket.onerror = () => socket.close(); socket.onmessage = (message) => { const data = JSON.parse(message.data) as LiveEvent & { type: string }; if (data.type === "event") { setEvents((current) => [data, ...current].slice(0, 100)); void refresh(); } else if (data.type === "device") { void refresh(); } }; }; connect(); return () => { stopped = true; window.clearTimeout(retry); window.clearInterval(keepalive); socket?.close(); }; }, [signedIn, refresh]);
  if (!signedIn) return <Login onLogin={() => setSignedIn(true)} />;
  const currentPage = page === "overview" ? <OverviewPage overview={overview} hotspots={hotspots} /> : page === "live" ? <LivePage events={events} connection={connection} /> : page === "map" ? <MapPage hotspots={hotspots} devices={devices} /> : page === "analytics" ? <AnalyticsPage overview={overview} hotspots={hotspots} /> : page === "devices" ? <DevicesPage devices={devices} /> : page === "reports" ? <ReportsPage /> : <SettingsPage />;
  return <div className="app-shell"><aside className="sidebar"><div className="sidebar-brand"><div className="brand-mark">TT</div><div><strong>TerraTrack</strong><small>ROAD INTELLIGENCE</small></div></div><div className="nav-label">OPERATIONS</div><nav>{navItems.slice(0, 5).map((item) => <button className={page === item.id ? "active" : ""} key={item.id} onClick={() => setPage(item.id)}><span>{item.icon}</span>{item.label}</button>)}</nav><div className="nav-label secondary-label">MANAGEMENT</div><nav>{navItems.slice(5).map((item) => <button className={page === item.id ? "active" : ""} key={item.id} onClick={() => setPage(item.id)}><span>{item.icon}</span>{item.label}</button>)}</nav><div className="sidebar-bottom"><div className="system-mini"><span className="pulse" /><div><strong>Cloud online</strong><small>All systems nominal</small></div></div><button className="logout" onClick={() => { logout(); setSignedIn(false); }}>Sign out <span>???</span></button></div></aside><main className="main-area"><header className="topbar"><div className="breadcrumb"><span>TerraTrack</span><b>/</b><strong>{navItems.find((item) => item.id === page)?.label}</strong></div><div className="topbar-actions"><span className="live-indicator"><span className="pulse" /> Live network</span><button className="avatar" title="Admin account">A</button></div></header>{error && <div className="global-error">{error} <button onClick={() => void refresh()}>Retry</button></div>}{currentPage}</main></div>;
}

export default App;
