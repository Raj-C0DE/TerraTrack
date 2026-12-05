
export type Device = {
  device_id: string;
  status: "online" | "offline" | "degraded";
  registered_at: string;
  last_communication: string | null;
  last_successful_upload: string | null;
  firmware_version: string | null;
  network_registered: boolean;
  gps_fix: boolean;
  signal_strength: number | null;
  total_detections: number;
  is_simulated: boolean;
};

export type Hotspot = {
  cluster_id: string;
  latitude: number;
  longitude: number;
  detection_count: number;
  unique_device_count: number;
  average_vibration: number;
  maximum_vibration: number;
  severity: string;
  confidence: number;
  first_detected: string;
  last_detected: string;
};

export type Overview = {
  total_detections: number;
  total_clusters: number;
  active_devices: number;
  critical_hotspots: number;
  today_events: number;
  system_status: string;
  daily_series: { date: string; count: number }[];
  severity_distribution: { severity: string; count: number }[];
};

export type LiveEvent = {
  event_id: string;
  device_id: string;
  latitude: number;
  longitude: number;
  vibration_magnitude: number;
  classification: string;
  severity: string;
  confidence: number;
  timestamp: string;
  received_at: string;
  is_simulated: boolean;
};

export type ReportPeriod = "daily" | "weekly" | "monthly";

export type Report = {
  id: string;
  period_type: ReportPeriod;
  period_start: string;
  period_end: string;
  total_events: number;
  total_valid_events: number;
  total_clusters: number;
  generated_at: string;
  metrics: {
    top_hotspots?: Hotspot[];
    comparison?: {
      event_change: number;
      event_change_percent: number | null;
    };
    [key: string]: unknown;
  };
};

export type Settings = {
  event_threshold_mps2: number;
  max_gps_accuracy_meters: number;
  cluster_radius_meters: number;
  min_unique_device_confirmations: number;
  event_cooldown_seconds: number;
  report_time: string;
  report_timezone: string;
  data_retention_days: number;
  simulation_mode_enabled: boolean;
};

export type TrendSeries = {
  period: string;
  series: { label: string; count: number }[];
};

const API_ROOT = import.meta.env.VITE_API_BASE_URL || "";

export function token(): string | null {
  return localStorage.getItem("terratrack_token");
}

export function logout(): void {
  localStorage.removeItem("terratrack_token");
}

async function request<T>(
  path: string,
  init: RequestInit = {}
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");

  const auth = token();
  if (auth) {
    headers.set("Authorization", `Bearer ${auth}`);
  }

  const response = await fetch(`${API_ROOT}${path}`, {
    ...init,
    headers,
  });

  if (response.status === 401) {
    logout();
    window.dispatchEvent(new Event("terratrack-logout"));
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({
      detail: response.statusText,
    }));

    throw new Error(body.detail || "Request failed");
  }

  return response.json() as Promise<T>;
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  overview: () =>
    request<Overview>("/api/v1/analytics/overview"),

  hotspots: (days = 30, severity = "", deviceId = "") =>
    request<Hotspot[]>(
      `/api/v1/analytics/hotspots?days=${days}${
        severity ? `&severity=${encodeURIComponent(severity)}` : ""
      }${
        deviceId ? `&device_id=${encodeURIComponent(deviceId)}` : ""
      }`
    ),

  trends: (
    period: "hourly" | "daily" | "weekly" | "monthly" | "device",
    days = 30
  ) =>
    request<TrendSeries>(
      `/api/v1/analytics/trends?period=${period}&days=${days}`
    ),

  devices: () =>
    request<Device[]>("/api/v1/devices"),

  events: (limit = 50) =>
    request<LiveEvent[]>(`/api/v1/live/events?limit=${limit}`),

  // Fetch existing reports.
  reports: (type: ReportPeriod) =>
    request<Report[]>(`/api/v1/reports/${type}`),

  // Generate a daily, weekly or monthly report.
  generateReport: (period_type: ReportPeriod, anchor?: string) =>
    request<Report>(
      `/api/v1/admin/reports/generate?period_type=${encodeURIComponent(period_type)}${
        anchor ? `&anchor=${encodeURIComponent(anchor)}` : ""
      }`,
      { method: "POST" }
    ),

  settings: () =>
    request<Settings>("/api/v1/admin/settings"),

  updateSettings: (payload: Partial<Settings>) =>
    request<Settings>("/api/v1/admin/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  // Direct report download URLs.
  downloadUrl: (id: string, kind: "pdf" | "csv") =>
    `${API_ROOT}/api/v1/reports/${id}/${kind}`,
};

export function websocketUrl(): string {
  const base = API_ROOT || window.location.origin;
  const url = new URL(base);

  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";

  return `${url.origin}/api/v1/live/ws?token=${encodeURIComponent(
    token() || ""
  )}`;
}
