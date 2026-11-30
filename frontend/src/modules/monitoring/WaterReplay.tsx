import { useEffect, useState } from 'react'
import FastRewindRoundedIcon from '@mui/icons-material/FastRewindRounded'
import PauseRoundedIcon from '@mui/icons-material/PauseRounded'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import SkipNextRoundedIcon from '@mui/icons-material/SkipNextRounded'
import SkipPreviousRoundedIcon from '@mui/icons-material/SkipPreviousRounded'
import {
  Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton,
  MenuItem, Slider, Stack, TextField, Typography,
} from '@mui/material'
import { monitor } from './api'
import { useRemote } from './hooks'
import { ObservationMap } from './MonitorMap'
import { num, Pending, waterStatuses } from './shared'
import type { ReplayReading, WaterReplay as ReplayData, WaterReplayKind } from './types'

const names: Record<string, string> = { primary: 'Основной датчик', peer: 'Независимый датчик' }
const colors: Record<string, string> = { primary: '#146682', peer: '#7b53a5' }
const STEP_MS = 1600
function clock(seconds: number) {
  const whole = Math.round(seconds)
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}

function LevelChart({ data, received, elapsed }: {
  data: ReplayData; received: ReplayReading[]; elapsed: number
}) {
  const duration = Math.max(1, data.frames.at(-1)?.elapsed_seconds ?? 0)
  const upper = Math.max(3, Math.ceil(Math.max(data.high_m, ...received.map(item => item.level_m))))
  const y = (value: number) => 100 - 100 * value / upper
  const x = (seconds: number) => 100 * seconds / duration
  return <Card className="monitor-panel">
    <div className="monitor-panel-head">
      <Typography variant="h6">График уровня воды</Typography>
      <Stack direction="row" gap={1.25} flexWrap="wrap" aria-label="Легенда графика">
        {data.stations.map(({ source_id }) => <span className="replay-legend" key={source_id}>
          <span style={{ backgroundColor: colors[source_id] }} />{names[source_id]}
        </span>)}
      </Stack>
    </div>
    <div className="replay-chart" role="img"
      aria-label={`Уровень воды в метрах. Получено измерений: ${received.length}. Время сценария ${clock(elapsed)}.`}>
      {[0, upper / 3, upper * 2 / 3, upper].map(value =>
        <span className="replay-chart-line" key={value} style={{ top: `${y(value)}%` }}><span>{num(value)} м</span></span>)}
      <span className="replay-chart-threshold" style={{ top: `${y(data.high_m)}%` }}>
        <span>Порог {num(data.high_m)} м</span>
      </span>
      <span className="replay-chart-time" style={{ left: `${x(elapsed)}%` }} />
      {received.map(item => <span key={item.id} className={`replay-chart-dot replay-chart-dot-${item.source_id}`}
        title={`${names[item.source_id]} · ${clock(item.observed_seconds)} · ${num(item.level_m, 2)} м`}
        style={{ backgroundColor: colors[item.source_id], left: `${x(item.observed_seconds)}%`, top: `${y(item.level_m)}%` }} />)}
    </div>
    <div className="replay-chart-labels">
      {[0, duration / 4, duration / 2, duration * 3 / 4, duration].map(seconds =>
        <span key={seconds}>{clock(seconds)}</span>)}
    </div>
    <Typography variant="caption" color="text.secondary">
      Точка появляется при получении показания. Положение на оси соответствует времени измерения.
    </Typography>
  </Card>
}

function ReplayPlayer({ data }: { data: ReplayData }) {
  const [step, setStep] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [details, setDetails] = useState<ReplayReading | null>(null)
  const last = data.frames.length - 1
  const frame = data.frames[step]
  const received = data.frames.slice(0, step + 1).flatMap(item => item.received)
  const peakStep = data.frames.findIndex(item => item.received.some(reading => reading.id === data.peak_id))
  const assessment = frame.assessment
  const status = assessment ? waterStatuses[assessment.status] : 'Уровень ниже порога'
  const zoneColor = assessment?.status === 'corroborated_high' ? '#af3e32'
    : assessment?.status === 'isolated_possible_fault' ? '#79614d'
      : assessment ? '#ab6b17' : '#187b69'
  const isPlaying = playing && step < last

  useEffect(() => {
    if (!isPlaying) return
    const timer = window.setTimeout(() => setStep(step + 1), STEP_MS)
    return () => window.clearTimeout(timer)
  }, [isPlaying, step])

  function seek(index: number) {
    setPlaying(false)
    setStep(index)
  }

  function togglePlaying() {
    if (step === last) setStep(0)
    setPlaying(!isPlaying)
  }

  function inspect(item: ReplayReading) {
    setPlaying(false)
    setDetails(item)
  }

  const stations = data.stations.map(station => ({
    ...station,
    current: received.filter(item => item.source_id === station.source_id).at(-1),
  }))
  const evidence = assessment?.evidence_raw_ids.map(id => received.find(item => item.id === id))
    .filter((item): item is ReplayReading => item !== undefined) ?? []

  return <Stack spacing={2}>
    <Card className="monitor-panel replay-controls">
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={1}>
        <Box>
          <Typography variant="overline" color="text.secondary">Время сценария</Typography>
          <Typography className="replay-clock" component="div">{clock(frame.elapsed_seconds)}</Typography>
        </Box>
        <Stack direction="row" gap={0.75} alignItems="center" flexWrap="wrap">
          <IconButton aria-label="Сначала" title="Сначала" onClick={() => seek(0)} disabled={step === 0}>
            <FastRewindRoundedIcon />
          </IconButton>
          <IconButton aria-label="Предыдущий шаг" title="Предыдущий шаг" onClick={() => seek(step - 1)} disabled={step === 0}>
            <SkipPreviousRoundedIcon />
          </IconButton>
          <Button variant="contained" onClick={togglePlaying}
            startIcon={isPlaying ? <PauseRoundedIcon /> : <PlayArrowRoundedIcon />}>
            {isPlaying ? 'Пауза' : step === last ? 'Повторить' : 'Воспроизвести'}
          </Button>
          <IconButton aria-label="Следующий шаг" title="Следующий шаг" onClick={() => seek(step + 1)} disabled={step === last}>
            <SkipNextRoundedIcon />
          </IconButton>
          {peakStep >= 0 && <Button onClick={() => seek(peakStep)}>К скачку</Button>}
        </Stack>
      </Stack>
      <Slider min={0} max={last} step={1} marks value={step}
        aria-label="Шаг воспроизведения" getAriaValueText={value => `${value + 1} из ${last + 1}`}
        valueLabelDisplay="auto" valueLabelFormat={value => clock(data.frames[value].elapsed_seconds)}
        onChange={(_, value) => { if (typeof value === 'number') seek(value) }} />
      <Stack direction="row" justifyContent="space-between">
        <Typography variant="caption" color="text.secondary">Шаг {step + 1} из {last + 1}</Typography>
        <Typography variant="caption" color="text.secondary">{clock(data.frames[last].elapsed_seconds)}</Typography>
      </Stack>
    </Card>

    <div className="replay-grid">
      <Card className="monitor-panel replay-map-panel">
        <div className="monitor-panel-head"><Typography variant="h6">Карта зоны наблюдения</Typography></div>
        <ObservationMap dataset={data.kind} layerIds={['zones', 'sources']}
          label="Карта зоны наблюдения" caption="Учебная схема · WGS 84" grouped={{
            zones: [{ id: 'zone', kind: 'Зона наблюдения', label: 'Участок мониторинга', detail: status,
              geometry: data.zone, color: zoneColor }],
            sources: stations.map(({ source_id, location, current }) => ({
              id: source_id, kind: 'Датчик уровня воды',
              label: current ? `${names[source_id]} · ${num(current.level_m, 2)} м` : names[source_id],
              detail: current ? `Измерено в ${clock(current.observed_seconds)}` : 'Ожидается измерение',
              geometry: location, color: colors[source_id], labelOnMap: true,
            })),
          }} />
      </Card>
      <Stack spacing={2} minWidth={0}>
        <Card className="monitor-panel replay-assessment" style={{ borderLeftColor: zoneColor }}>
          <Typography variant="overline" color="text.secondary">Состояние зоны</Typography>
          <Typography variant="h6" aria-live="polite">{status}</Typography>
          <Typography variant="body2" color="text.secondary">
            Порог {num(data.high_m)} м{assessment && ` · Проверяемый скачок ${num(assessment.value_m)} м`}
          </Typography>
          {evidence.length > 0 && <Stack spacing={0.5} mt={1.5}>
            <Typography variant="body2" fontWeight={700}>Данные для вывода</Typography>
            {evidence.map(item => <Button key={item.id} sx={{ justifyContent: 'space-between', textAlign: 'left' }}
              onClick={() => inspect(item)}>
              <span>{names[item.source_id]} · {clock(item.observed_seconds)}</span><span>{num(item.level_m, 2)} м</span>
            </Button>)}
          </Stack>}
        </Card>
        <Card className="monitor-panel">
          <Typography variant="h6">Последние показания</Typography>
          {stations.map(({ source_id, current }) => <div className="replay-reading" key={source_id}>
            <div>
              <Typography variant="body2" fontWeight={700}>{names[source_id]}</Typography>
              <Typography variant="caption" color="text.secondary">
                {current ? `Измерено в ${clock(current.observed_seconds)}` : 'Нет показания'}
              </Typography>
            </div>
            {current && <Button onClick={() => inspect(current)}>{num(current.level_m, 2)} м</Button>}
          </div>)}
        </Card>
      </Stack>
    </div>
    <LevelChart data={data} received={received} elapsed={frame.elapsed_seconds} />
    {details && <Dialog open onClose={() => setDetails(null)} maxWidth="xs" fullWidth>
      <DialogTitle>{names[details.source_id]}</DialogTitle>
      <DialogContent dividers>
        <Typography variant="h5">{num(details.level_m, 2)} м</Typography>
        <Typography>Время измерения: {clock(details.observed_seconds)}</Typography>
        <Typography>Время получения: {clock(details.received_seconds)}</Typography>
        <Typography color="text.secondary" variant="body2">
          Задержка: {details.received_seconds - details.observed_seconds} с
        </Typography>
      </DialogContent>
      <DialogActions><Button onClick={() => setDetails(null)}>Закрыть</Button></DialogActions>
    </Dialog>}
  </Stack>
}

export function WaterReplay() {
  const [kind, setKind] = useState<WaterReplayKind>('rise')
  const replay = useRemote(signal => monitor.waterReplay(kind, signal), kind, 0)
  return <Stack spacing={2}>
    <Card className="monitor-panel replay-header">
      <div>
        <Chip label="Синтетические данные" size="small" variant="outlined" />
        <Typography variant="h5" component="h2" mt={1}>Наводнение</Typography>
        <Typography color="text.secondary" variant="body2">Два исхода одного скачка уровня воды.</Typography>
      </div>
      <TextField select label="Исход сценария" value={kind} size="small"
        onChange={event => setKind(event.target.value as WaterReplayKind)}>
        <MenuItem value="rise">Подъём воды</MenuItem>
        <MenuItem value="spike">Одиночный сбой</MenuItem>
      </TextField>
    </Card>
    <Pending remote={replay} />
    {replay.data && <ReplayPlayer key={kind} data={replay.data} />}
  </Stack>
}
