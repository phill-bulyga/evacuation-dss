import { useState } from 'react'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import StopRoundedIcon from '@mui/icons-material/StopRounded'
import ReplayRoundedIcon from '@mui/icons-material/ReplayRounded'
import { Alert, Button, Card, Chip, LinearProgress, MenuItem, Stack, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material'
import { monitor } from './api'
import { useRemote, type Remote } from './hooks'
import { date, Empty, errorText, num, parameters, Pending, runActive, runStatuses, scenarios } from './shared'
import type { RunMode, ScenarioConfig, ScenarioKind, ScenarioRun } from './types'

const defaults: ScenarioConfig = {
  kind: 'fire', seed: 42, sensor_count: 3, duration_seconds: 60, frequency_hz: 1,
  noise: .02, missing: 0, outliers: 0, duplicates: 0, conflicts: 0, max_delay_seconds: 0,
}
type NumberField = Exclude<keyof ScenarioConfig, 'kind' | 'start' | 'center' | 'stations' | 'zone' | 'intensity'>
const fields: { key: NumberField; label: string; min: number; max: number; step: number; ratio?: boolean }[] = [
  { key: 'seed', label: 'Seed', min: 0, max: Number.MAX_SAFE_INTEGER, step: 1 },
  { key: 'sensor_count', label: 'Датчики', min: 1, max: 100, step: 1 },
  { key: 'duration_seconds', label: 'Длительность, с', min: 1, max: 3600, step: 1 },
  { key: 'frequency_hz', label: 'Частота, Гц', min: .1, max: 10, step: .1 },
  { key: 'noise', label: 'Шум, %', min: 0, max: 100, step: 1, ratio: true },
  { key: 'missing', label: 'Пропуски, %', min: 0, max: 100, step: 1, ratio: true },
  { key: 'outliers', label: 'Выбросы, %', min: 0, max: 100, step: 1, ratio: true },
  { key: 'duplicates', label: 'Повторы, %', min: 0, max: 100, step: 1, ratio: true },
  { key: 'conflicts', label: 'Противоречия, %', min: 0, max: 100, step: 1, ratio: true },
  { key: 'max_delay_seconds', label: 'Запаздывание до, с', min: 0, max: 3600, step: 1 },
]

export function Scenarios({ runs, selected, onSelect, showStates, openReplay, refresh, version, canOperate }: {
  canOperate: boolean; runs: Remote<ScenarioRun[]>; selected: string; onSelect: (run: ScenarioRun) => void
  showStates: (run: ScenarioRun) => void; openReplay: () => void; refresh: () => void; version: number
}) {
  const [configuration, setConfiguration] = useState(defaults)
  const [advanced, setAdvanced] = useState(false)
  const [start, setStart] = useState('')
  const [center, setCenter] = useState(['', ''])
  const [intensity, setIntensity] = useState('1')
  const [positions, setPositions] = useState('')
  const [zone, setZone] = useState('')
  const [mode, setMode] = useState<RunMode>('accelerated')
  const [truth, setTruth] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const truthData = useRemote(signal => truth ? monitor.truth(truth, signal) : Promise.resolve([]), truth, version)
  const active = runs.data?.find(item => item.dataset === selected) ?? runs.data?.[0]
  const mutate = async (action: () => Promise<ScenarioRun>, choose: boolean) => {
    setBusy(true); setError('')
    try { const result = await action(); if (choose) onSelect(result); refresh() }
    catch (reason) { setError(errorText(reason)) }
    finally { setBusy(false) }
  }
  function advancedConfig(): ScenarioConfig {
    if (Boolean(center[0]) !== Boolean(center[1])) throw new Error('Укажите обе координаты центра.')
    return {
      ...configuration,
      intensity: Number(intensity),
      start: start.trim() || undefined,
      center: center[0] && center[1] ? [Number(center[0]), Number(center[1])] : undefined,
      stations: positions.trim() ? JSON.parse(positions) : undefined,
      zone: zone.trim() ? JSON.parse(zone) : undefined,
    }
  }

  return <Stack spacing={2}>
    {error && <Alert severity="error">{error}</Alert>}
    <Button variant="outlined" sx={{ alignSelf: 'start' }} onClick={openReplay}>Учебное воспроизведение</Button>
    <div className="monitor-two-cols">
      {canOperate && <Card className="monitor-panel" component="form" onSubmit={event => {
        event.preventDefault()
        void mutate(async () => monitor.start((await monitor.createScenario(advancedConfig())).id, mode), true)
      }}>
        <div className="monitor-panel-head">
          <Typography variant="h6">Новый запуск</Typography>
          <Chip size="small" color="warning" label="Синтетические данные" />
        </div>
        <div className="monitor-form-row">
          <TextField select label="Тип сценария" value={configuration.kind}
            onChange={event => setConfiguration({ ...configuration, kind: event.target.value as ScenarioKind })}>
            {Object.entries(scenarios).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
          </TextField>
          <TextField select label="Воспроизведение" value={mode} onChange={event => setMode(event.target.value as RunMode)}>
            <MenuItem value="accelerated">Ускоренное</MenuItem><MenuItem value="realtime">В реальном времени</MenuItem>
          </TextField>
          {fields.map(field => <TextField key={field.key} type="number" label={field.label}
            value={configuration[field.key] * (field.ratio ? 100 : 1)}
            onChange={event => setConfiguration({
              ...configuration,
              [field.key]: Number(event.target.value) / (field.ratio ? 100 : 1),
            })}
            slotProps={{ htmlInput: { min: field.min, max: field.max, step: field.step } }} />)}
        </div>
        <Button sx={{ mt: 1 }} onClick={() => setAdvanced(value => !value)}>
          {advanced ? 'Скрыть геометрию и время' : 'Геометрия и время сценария'}
        </Button>
        {advanced && <Stack spacing={1.25} mt={1}>
          <TextField label="Начало сценария (ISO 8601)" placeholder="2026-12-01T10:00:00Z"
            value={start} onChange={event => setStart(event.target.value)} />
          <div className="monitor-form-row">
            <TextField label="Долгота центра" type="number" value={center[0]}
              onChange={event => setCenter([event.target.value, center[1]])}
              slotProps={{ htmlInput: { min: -179.9, max: 179.9, step: 'any' } }} />
            <TextField label="Широта центра" type="number" value={center[1]}
              onChange={event => setCenter([center[0], event.target.value])}
              slotProps={{ htmlInput: { min: -89.9, max: 89.9, step: 'any' } }} />
            <TextField label="Интенсивность" type="number" value={intensity}
              onChange={event => setIntensity(event.target.value)}
              slotProps={{ htmlInput: { min: .01, max: 5, step: 'any' } }} />
          </div>
          <TextField label="Координаты станций (JSON)" placeholder="[[38.925,47.221]]"
            multiline value={positions} onChange={event => setPositions(event.target.value)} />
          <TextField label="Граница зоны (GeoJSON Polygon)"
            multiline value={zone} onChange={event => setZone(event.target.value)} />
        </Stack>}
        <Button type="submit" variant="contained" size="large" disabled={busy} startIcon={<PlayArrowRoundedIcon />} sx={{ mt: 2 }}>Запустить сценарий</Button>
      </Card>}
      <Card className="monitor-panel">
        <div className="monitor-panel-head"><Typography variant="h6">Ход запуска</Typography></div>
        <Pending remote={runs} />
        {!active && runs.data && <Empty>После запуска здесь появится прогресс обработки.</Empty>}
        {active && <Stack spacing={1.5}>
          <div>
            <Typography variant="h5">{scenarios[active.config.kind]}</Typography>
            <Typography variant="caption" color="text.secondary">{date(active.started_at)} · Seed {active.config.seed}</Typography>
          </div>
          <Chip sx={{ alignSelf: 'flex-start' }} size="small" color={runActive(active) ? 'info' : active.failed ? 'warning' : 'success'} label={runStatuses[active.status]} />
          <LinearProgress variant="determinate" aria-label="Прогресс отправки событий"
            value={active.manifest.event_count ? 100 * active.dispatched / active.manifest.event_count : 0} />
          <Typography variant="caption" color="text.secondary">Отправлено {active.dispatched} из {active.manifest.event_count}</Typography>
          <dl className="monitor-inline-stats"><div><dt>Обработано</dt><dd>{active.processed}</dd></div>
            <div><dt>Повторы</dt><dd>{active.duplicates}</dd></div>
            <div><dt>Ошибки</dt><dd>{active.failed + active.rejected}</dd></div></dl>
          <Stack direction="row" gap={1} flexWrap="wrap">
            {canOperate && (runActive(active) ? <Button color="warning" startIcon={<StopRoundedIcon />} disabled={busy}
              onClick={() => void mutate(() => monitor.stop(active.id), true)}>Остановить</Button> :
              <Button startIcon={<ReplayRoundedIcon />} disabled={busy}
                onClick={() => void mutate(() => monitor.start(active.scenario_id, active.mode), true)}>Повторить</Button>)}
            <Button variant="outlined" onClick={() => showStates(active)}>Состояния зон</Button>
            <Button onClick={() => setTruth(truth === active.id ? '' : active.id)}>{truth === active.id ? 'Скрыть эталон' : 'Эталонные данные'}</Button>
          </Stack>
          <Typography variant="caption" color="text.secondary" className="monitor-break" title={active.manifest.content_sha256}>SHA-256 {active.manifest.content_sha256.slice(0, 14)}…</Typography>
        </Stack>}
      </Card>
    </div>
    {truth && <Card className="monitor-panel">
      <div className="monitor-panel-head"><Typography variant="h6">Эталонные данные</Typography>
        <Typography variant="caption" color="text.secondary">Первые 30 измерений, до искажений</Typography></div>
      <Pending remote={truthData} />
      <div className="monitor-scroll"><Table size="small"><TableHead><TableRow><TableCell>Источник</TableCell>
        <TableCell>Смещение, с</TableCell><TableCell>Значения</TableCell><TableCell>Метки</TableCell></TableRow></TableHead>
        <TableBody>{truthData.data?.map(row => <TableRow key={row.source + row.event_id}>
          <TableCell>{row.source}</TableCell><TableCell>{num(row.offset)}</TableCell>
          <TableCell>{Object.entries(row.measurements).map(([key, value]) => `${parameters[key] ?? key}: ${num(value)}`).join(', ')}</TableCell>
          <TableCell>{row.flags.join(', ') || '—'}</TableCell>
        </TableRow>)}</TableBody></Table></div>
    </Card>}
    <Card className="monitor-panel">
      <div className="monitor-panel-head"><Typography variant="h6">История запусков</Typography></div>
      {runs.data?.length === 0 && <Empty>Сценарии ещё не запускались.</Empty>}
      {!!runs.data?.length && <div className="monitor-scroll"><Table size="small">
        <TableHead><TableRow><TableCell>Сценарий</TableCell><TableCell>Запуск</TableCell><TableCell>Статус</TableCell>
          <TableCell>Обработано</TableCell><TableCell /></TableRow></TableHead>
        <TableBody>{runs.data.map(run => <TableRow hover key={run.id} selected={run.dataset === selected}>
          <TableCell>{scenarios[run.config.kind]} · {run.config.seed}</TableCell>
          <TableCell>{date(run.started_at)}</TableCell><TableCell>{runStatuses[run.status]}</TableCell>
          <TableCell>{num(run.processed, 0)}</TableCell>
          <TableCell align="right"><Button onClick={() => { onSelect(run); setTruth('') }}>Выбрать</Button></TableCell>
        </TableRow>)}</TableBody>
      </Table></div>}
    </Card>
  </Stack>
}
