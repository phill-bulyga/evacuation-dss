import ArrowForwardRoundedIcon from '@mui/icons-material/ArrowForwardRounded'
import SensorsRoundedIcon from '@mui/icons-material/SensorsRounded'
import BoltRoundedIcon from '@mui/icons-material/BoltRounded'
import LayersRoundedIcon from '@mui/icons-material/LayersRounded'
import ScheduleRoundedIcon from '@mui/icons-material/ScheduleRounded'
import { Alert, Box, Button, Card, Chip, Stack, Typography } from '@mui/material'
import type { Remote } from './hooks'
import { MonitorMap } from './MonitorMap'
import { date, Empty, modalities, num, parameters, Pending, short, time } from './shared'
import type { EventView, QualitySummary, QueueHealth, SourceView, StateView, Statistics, Zone } from './types'

interface OverviewProps {
  statistics: Remote<Statistics | undefined>
  health: Remote<QueueHealth>
  quality: Remote<QualitySummary | undefined>
  latest: Remote<StateView[]>
  zones: Zone[]
  sources: SourceView[]
  events: Remote<EventView[]>
  dataset: string
  open: (name: 'map' | 'states' | 'history' | 'scenarios') => void
  onEvent: (rawId: number) => void
}

export function Overview({ statistics, health, quality, latest, zones, sources, events, dataset, open, onEvent }: OverviewProps) {
  const data = statistics.data
  const queue = health.data
  const buckets = data?.buckets ?? []
  const max = Math.max(1, ...buckets.map(bucket => bucket.count))
  const last = latest.data?.[0]
  const measurements = Object.entries(last?.snapshot.content.parameters ?? {})
    .filter(([, parameter]) => parameter.available || parameter.flagged_raw_ids.length)
  const cards = [
    { label: 'Активные источники', value: sources.filter(row => row.status === 'active').length, hint: `Из ${sources.length} в этом наборе`, icon: SensorsRoundedIcon },
    { label: 'Поток за минуту', value: data?.last_minute, hint: 'Событий за последние 60 секунд', icon: BoltRoundedIcon },
    { label: 'Обработано', value: data?.processed, hint: `Принято: ${num(data?.received, 0)}`, icon: LayersRoundedIcon },
    { label: 'Медианная задержка', value: data?.latency_median_ms, hint: data?.latency_sample ? `мс · выборка из ${data.latency_sample} событий` : 'Нет измерений', icon: ScheduleRoundedIcon },
  ]
  return <Stack spacing={2}>
    <Pending remote={statistics} />
    <Pending remote={health} />
    {queue && !queue.ready && <Alert severity="warning">Очередь мониторинга недоступна или запускается.</Alert>}
    <div className="monitor-metrics">
      {cards.map(({ label, value, hint, icon: Icon }) => <Card className="monitor-metric" key={label}>
        <div className="monitor-metric-label"><Icon fontSize="small" />{label}</div>
        <div className="monitor-metric-value">{num(value, 0)}</div>
        <div className="monitor-caption">{hint}</div>
      </Card>)}
    </div>
    <div className="monitor-two-cols">
      <Card className="monitor-panel">
        <div className="monitor-panel-head">
          <Typography variant="h6">Карта наблюдений</Typography>
          <Button endIcon={<ArrowForwardRoundedIcon />} onClick={() => open('map')}>Открыть карту</Button>
        </div>
        <MonitorMap zones={zones} sources={sources} events={events.data ?? []} dataset={dataset} />
      </Card>
      <Stack spacing={2}>
        <Card className="monitor-panel">
          <div className="monitor-panel-head">
            <Typography variant="h6">Интенсивность потока</Typography>
          </div>
          <Typography variant="body2" color="text.secondary">Событий в минуту за последние 12 минут</Typography>
          <div className="monitor-bars" role="img" aria-label={`Число событий по минутам: ${buckets.map(item => item.count).join(', ')}`}>
            {buckets.map(bucket => <div key={bucket.start} className="monitor-bar-slot">
              <span title={`${time(bucket.start)} · ${bucket.count}`} style={{
                height: `${bucket.count ? (bucket.count / max) * 100 : 3}%`,
              }} />
            </div>)}
          </div>
          {buckets.length > 0 && <div className="monitor-bar-times"><span>{time(buckets[0].start)}</span><span>{time(buckets[buckets.length - 1].start)}</span></div>}
        </Card>
        <Card className="monitor-panel">
          <div className="monitor-panel-head">
            <Typography variant="h6">Очередь обработки</Typography>
            {queue && <Chip size="small" label={queue.transport === 'redis' ? 'Redis Streams' : 'Очередь БД'} />}
          </div>
          <dl className="monitor-inline-stats">
            <div><dt>Ожидают</dt><dd>{num(queue?.queued, 0)}</dd></div>
            <div><dt>Отложены</dt><dd>{num(queue?.delayed, 0)}</dd></div>
            <div><dt>Ошибки</dt><dd>{num(queue?.terminal_errors, 0)}</dd></div>
          </dl>
          <Typography variant="caption" color="text.secondary">По всей системе. Отклонено при приёме: {num(data?.rejected_global, 0)}.</Typography>
        </Card>
      </Stack>
    </div>
    <div className="monitor-two-cols">
      <Card className="monitor-panel">
        <div className="monitor-panel-head">
          <Typography variant="h6">Последние события</Typography>
          <Button endIcon={<ArrowForwardRoundedIcon />} onClick={() => open('history')}>Журнал</Button>
        </div>
        <Pending remote={events} />
        {events.data?.length === 0 && <Empty action={<Button onClick={() => open('scenarios')}>Открыть сценарии</Button>}>В этом наборе пока нет событий.</Empty>}
        {(events.data ?? []).slice(0, 5).map(row => <Button key={row.raw_id} className="monitor-event-line"
          onClick={() => onEvent(row.raw_id)} fullWidth>
          <Box component="span" minWidth={0} textAlign="left">
            <Typography noWrap component="span" display="block" variant="body2" fontWeight={700}>{row.event.message ?? short(row.event.source_id)}</Typography>
            <Typography component="span" display="block" variant="caption" color="text.secondary">{date(row.received_at)} · {modalities[row.event.modality]}</Typography>
          </Box>
          <Chip component="span" size="small" label={row.processed ? 'Обработано' : 'В очереди'} variant="outlined" />
        </Button>)}
      </Card>
      <Card className="monitor-panel">
        <div className="monitor-panel-head">
          <Typography variant="h6">Последнее состояние</Typography>
          <Button endIcon={<ArrowForwardRoundedIcon />} onClick={() => open('states')}>Состояния</Button>
        </div>
        <Pending remote={latest} />
        <Pending remote={quality} />
        {!!quality.data?.zones_sampled && <Typography variant="body2" color="text.secondary">
          Среднее качество по зонам: {quality.data.mean_score === null ? '—' : `${num(quality.data.mean_score * 100, 0)}%`}
          {' · '}{quality.data.flagged} с флагами · {quality.data.missing} пропусков · {quality.data.carried} восстановлено
        </Typography>}
        {latest.data?.length === 0 && <Empty>Состояние появится после обработки событий с пространственной привязкой.</Empty>}
        {last && <>
          <Typography color="text.secondary" variant="body2">{zones.find(zone => zone.zone_id === last.zone_id)?.name ?? short(last.zone_id)} · {date(last.window_end)}</Typography>
          <dl className="monitor-state-preview">
            {measurements.map(([key, value]) => <div key={key}>
              <dt>{parameters[key] ?? key}</dt><dd>{value.quality === null ? '—' : `${num(value.quality * 100, 0)}% качества`}
                {!!value.flagged_raw_ids.length && <span className="monitor-flag"> · {value.flagged_raw_ids.length} с флагами</span>}
              </dd>
            </div>)}
          </dl>
        </>}
      </Card>
    </div>
  </Stack>
}
