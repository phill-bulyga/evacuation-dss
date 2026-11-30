import type {
  EventView, ImportResult, NearbyObservation, ProcessedView, ProcessingError, Provenance, QualitySummary, QueueHealth,
  Rejection, RunMode, ScenarioConfig, ScenarioRun, SourceInput, SourceView,
  StateView, Statistics, Truth, WaterReplay, WaterReplayKind, Zone,
} from './types'

export interface AccessView {
  required: boolean
  user: string | null
  role: 'reader' | 'operator' | 'admin' | null
}

const base = '/api/v1/monitoring'
type Params = Record<string, string | number | undefined>
const id = (value: string | number) => encodeURIComponent(String(value))

function query(path: string, params: Params = {}) {
  const search = new URLSearchParams()
  for (const [name, value] of Object.entries(params)) if (value !== undefined && value !== '') {
    search.set(name, String(value))
  }
  return search.size ? path + '?' + search.toString() : path
}

async function request<T>(path: string, options?: RequestInit, allowUnavailable = false): Promise<T> {
  const response = await fetch(base + path, { cache: 'no-store', ...options })
  const body = await response.json().catch(() => null)
  if (response.status === 401 && !path.startsWith('/auth/')) {
    window.dispatchEvent(new Event('monitoring-session-expired'))
  }
  if (response.ok || (allowUnavailable && response.status === 503 && body?.transport)) return body
  const detail: unknown = body?.detail
  if (typeof detail === 'string') throw new Error(detail)
  if (Array.isArray(detail)) throw new Error(detail.map(item => String(item.msg ?? '')).join('; '))
  throw new Error(`Сервер вернул HTTP ${response.status}`)
}

const read = <T>(path: string, params?: Params, signal?: AbortSignal) =>
  request<T>(query(path, params), { signal })
const write = <T>(path: string, method: 'POST' | 'PATCH', body?: object) =>
  request<T>(path, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const monitor = {
  session: (signal: AbortSignal) => request<AccessView>('/auth/session', { signal }),
  signIn: (token: string) => request<AccessView>('/auth/session', {
    method: 'POST', headers: { Authorization: 'Bearer ' + token },
  }),
  signOut: () => request<void>('/auth/session', { method: 'DELETE' }),
  statistics: (dataset: string, signal: AbortSignal) => read<Statistics>('/statistics', { dataset }, signal),
  quality: (dataset: string, signal: AbortSignal) =>
    read<QualitySummary>('/quality/statistics', { dataset }, signal),
  seriesDownload: (dataset: string, zone: string, policy_id: string) =>
    base + query('/states/series/export', { dataset, zone_id: zone, policy_id, format: 'csv' }),
  health: (signal: AbortSignal) => request<QueueHealth>('/health', { signal }, true),
  sources: (signal?: AbortSignal) => read<SourceView[]>('/sources', { limit: 500 }, signal),
  saveSource: (input: SourceInput, editing: boolean) => {
    if (!editing) return write<SourceView>('/sources', 'POST', input)
    const { source_id, modality: _modality, ...patch } = input
    return write<SourceView>('/sources/' + id(source_id), 'PATCH', patch)
  },
  activate: (source: string, active: boolean) =>
    write<SourceView>(`/sources/${id(source)}/${active ? 'activate' : 'deactivate'}`, 'POST'),
  zones: (dataset: string, signal: AbortSignal) => read<Zone[]>('/zones', { dataset }, signal),
  events: (params: Params, signal: AbortSignal) => read<EventView[]>('/events', params, signal),
  nearby: (dataset: string, longitude: number, latitude: number, radius_m: number, signal: AbortSignal) =>
    read<NearbyObservation[]>('/events/nearby', { dataset, longitude, latitude, radius_m }, signal),
  event: (raw: number, signal: AbortSignal) => read<EventView>('/events/' + id(raw), {}, signal),
  processed: (raw: number, signal: AbortSignal) =>
    read<ProcessedView>(`/events/${id(raw)}/processed`, {}, signal),
  states: (dataset: string, zone: string, before: number | undefined, signal: AbortSignal) =>
    read<StateView[]>('/states', { dataset, zone_id: zone, before, limit: 12 }, signal),
  latest: (dataset: string, signal: AbortSignal) => read<StateView[]>('/states/latest', { dataset }, signal),
  series: (dataset: string, zone: string, signal: AbortSignal) =>
    read<StateView[]>('/states/series', { dataset, zone_id: zone, limit: 24 }, signal),
  provenance: (state: number, signal: AbortSignal) =>
    read<Provenance>(`/states/${id(state)}/provenance`, {}, signal),
  runs: (signal?: AbortSignal) => read<ScenarioRun[]>('/scenario-runs', { limit: 40 }, signal),
  waterReplay: (kind: WaterReplayKind, signal: AbortSignal) => read<WaterReplay>('/scenarios/water-replay', { kind }, signal),
  createScenario: (config: ScenarioConfig) => write<{ id: string }>('/scenarios', 'POST', config),
  start: (scenario: string, mode: RunMode) =>
    write<ScenarioRun>(`/scenarios/${id(scenario)}/runs`, 'POST', { mode }),
  stop: (run: string) => write<ScenarioRun>(`/scenario-runs/${id(run)}/stop`, 'POST'),
  truth: (run: string, signal: AbortSignal) =>
    read<Truth[]>(`/scenario-runs/${id(run)}/truth`, { limit: 30 }, signal),
  rejections: (before: number | undefined, run: string | undefined, signal: AbortSignal) =>
    read<Rejection[]>('/rejected-events', { limit: 20, before, run_id: run }, signal),
  errors: (before: number | undefined, signal: AbortSignal) =>
    read<ProcessingError[]>('/processing-errors', { limit: 20, before }, signal),
  importFile: (file: File, format: 'json' | 'csv' | 'geojson') =>
    request<ImportResult>(query('/imports', { format }), { method: 'POST', body: file }),
}
