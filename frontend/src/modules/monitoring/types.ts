export type Modality = 'sensor' | 'geospatial' | 'telemetry' | 'report'
export type ScenarioKind = 'fire' | 'flood' | 'industrial' | 'normal'
export type RunMode = 'accelerated' | 'realtime'
export type SourceStatus = 'active' | 'inactive' | 'degraded' | 'unavailable'
export type Point = { type: 'Point'; coordinates: [number, number] }
export type Polygon = { type: 'Polygon'; coordinates: [number, number][][] }
export type Geometry = Point | Polygon | { type: 'LineString'; coordinates: [number, number][] }

export interface SourceInput {
  source_id: string
  name: string
  modality: Modality
  location: Point | null
  reliability: number
  sampling_interval: number | null
  expected_parameters: string[]
  connection_config: { type: 'rest' | 'mqtt'; connector_id: string } | null
  synthetic_dataset: string | null
}
export interface SourceView {
  source: SourceInput
  active: boolean
  source_type: 'manual' | 'synthetic' | 'rest' | 'mqtt'
  status: SourceStatus
  last_event_at: string | null
  last_contact_at: string | null
  last_error: string | null
  consecutive_failures: number
  event_count: number
  duplicate_count: number
  rejected_count: number
}
export interface Zone {
  zone_id: string
  name: string
  geometry: Polygon
}
export interface Measurement { parameter: string; value: number; unit: string }
export interface EventPayload {
  source_id: string
  event_id: string
  event_time: string
  modality: Modality
  location: Geometry | null
  metadata: Record<string, unknown>
  measurements?: Measurement[]
  speed?: Measurement
  category?: string
  message?: string
  object_id?: string
  road_status?: string
}
export interface EventView {
  raw_id: number
  event: EventPayload
  received_at: string
  run_id: string | null
  import_id: number | null
  logical_received_at: string | null
  synthetic: boolean
  processed_at: string | null
  processed: boolean
}
export interface ProcessedView {
  raw_id: number
  method_version: string
  measurements: (Measurement & { original_value: number; original_unit: string; flags: string[] })[]
  windows: { zone_id: string; window_start: string; state_revision: number | null }[]
  water_assessment?: WaterAssessment | null
}
export interface WaterAssessment {
  station_id: string
  value_m: number
  high_m: number
  evidence_raw_ids: number[]
  status: 'unconfirmed_high' | 'corroborated_high' | 'conflicting_readings' |
    'persistent_single_source' | 'isolated_possible_fault' | 'outside_range' |
    'ambiguous_timestamp' | 'context_limit'
}
export type WaterReplayKind = 'rise' | 'spike'
export interface ReplayReading {
  id: number
  source_id: string
  observed_seconds: number
  received_seconds: number
  level_m: number
}
export interface WaterReplay {
  kind: WaterReplayKind
  high_m: number
  peak_id: number
  zone: Polygon
  stations: { source_id: string; location: Point }[]
  frames: { elapsed_seconds: number; received: ReplayReading[]; assessment: WaterAssessment | null }[]
}
export interface ParameterState {
  unit: string
  value: number | null
  available: boolean
  minimum: number | null
  maximum: number | null
  quality: number | null
  source_ids: string[]
  raw_ids: number[]
  flagged_raw_ids: number[]
}
export interface Assessment {
  raw_id: number
  source_id: string
  measurement: Measurement
  quality: { score: number | null; flags: string[]; available: Record<string, boolean> }
}
export interface StateView {
  id: number
  zone_id: string
  dataset: string
  window_start: string
  window_end: string
  policy_id: string
  revision: number
  closed: boolean
  snapshot: {
    method_version: string
    content: {
      parameters: Record<string, ParameterState>
      events: { raw_id: number; event: EventPayload }[]
      assessments: Assessment[]
      missing: { raw_id: number; parameter: string; status: string; value: number | null }[]
    }
  }
}
export interface ScenarioConfig {
  start?: string
  center?: [number, number]
  stations?: [number, number][]
  zone?: Polygon | null
  intensity?: number
  kind: ScenarioKind
  seed: number
  sensor_count: number
  duration_seconds: number
  frequency_hz: number
  noise: number
  missing: number
  outliers: number
  duplicates: number
  conflicts: number
  max_delay_seconds: number
}
export interface ScenarioRun {
  id: string
  scenario_id: string
  dataset: string
  status: 'scheduled' | 'running' | 'draining' | 'completed' | 'stopped'
  mode: RunMode
  started_at: string
  dispatched: number
  accepted: number
  duplicates: number
  rejected: number
  processed: number
  failed: number
  manifest: { generator_version: string; content_sha256: string; event_count: number; truth_count: number }
  config: ScenarioConfig
}
export interface Truth {
  source: string
  event_id: string
  offset: number
  measurements: Record<string, number>
  flags: string[]
}
export interface Statistics {
  scope: string
  received: number
  processed: number
  rejected_global: number
  last_minute: number
  latency_median_ms: number | null
  latency_sample: number
  buckets: { start: string; count: number }[]
}
export interface QueueHealth {
  ready: boolean
  database: string
  transport: string
  broker: string
  queued: number | null
  delayed: number | null
  processing_errors: number | null
  terminal_errors: number | null
  stream_entries: number | null
  pending: number | null
}
export interface Rejection { id: number; received_at: string; reason: string; run_id: string | null; import_id: number | null }
export interface ProcessingError { id: number; raw_id: number; attempt: number; occurred_at: string; error_type: string; terminal: boolean }
export interface ImportResult {
  import_id: number
  items: { status: 'accepted' | 'duplicate' | 'conflict' | 'rejected'; raw_id: number | null; reason: string | null }[]
}
export interface Provenance { state_id: number; events: number[]; parameters: Record<string, number[]> }

export interface NearbyObservation {
  raw_id: number
  source_id: string
  event_id: string
  event_time: string
  modality: Modality
  distance_m: number
  location: Geometry
}

export interface QualitySummary {
  dataset: string
  zones_sampled: number
  assessments: number
  mean_score: number | null
  scored: number
  flagged: number
  missing: number
  carried: number
}
