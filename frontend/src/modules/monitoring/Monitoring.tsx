import { useMemo, useState } from 'react'
import DashboardRoundedIcon from '@mui/icons-material/DashboardRounded'
import SensorsRoundedIcon from '@mui/icons-material/SensorsRounded'
import MapRoundedIcon from '@mui/icons-material/MapRounded'
import LayersRoundedIcon from '@mui/icons-material/LayersRounded'
import ScienceRoundedIcon from '@mui/icons-material/ScienceRounded'
import HistoryRoundedIcon from '@mui/icons-material/HistoryRounded'
import SlideshowRoundedIcon from '@mui/icons-material/SlideshowRounded'
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded'
import {
  Box, Button, Card, Chip, IconButton, MenuItem, Stack, Tab, Tabs, TextField, Tooltip, Typography,
} from '@mui/material'
import { monitor, type AccessView } from './api'
import { EventDialog, History } from './History'
import { useMonitoringUpdates, useRemote } from './hooks'
import { MonitorMap } from './MonitorMap'
import { Nearby } from './Nearby'
import { Overview } from './Overview'
import { Scenarios } from './Scenarios'
import { date, modalities, Pending, scenarios } from './shared'
import { Sources } from './Sources'
import { States } from './States'
import { WaterReplay } from './WaterReplay'
import type { ScenarioRun, SourceView } from './types'
import './monitoring.css'

const pages = [
  { id: 'overview', label: 'Обзор', icon: DashboardRoundedIcon },
  { id: 'sources', label: 'Источники', icon: SensorsRoundedIcon },
  { id: 'map', label: 'Карта', icon: MapRoundedIcon },
  { id: 'states', label: 'Состояния', icon: LayersRoundedIcon },
  { id: 'scenarios', label: 'Сценарии', icon: ScienceRoundedIcon },
  { id: 'replay', label: 'Воспроизведение', icon: SlideshowRoundedIcon },
  { id: 'history', label: 'Журнал', icon: HistoryRoundedIcon },
] as const
type Page = typeof pages[number]['id']

function belongs(source: SourceView, dataset: string) {
  if (dataset.startsWith('run:')) return source.source.source_id.startsWith(dataset.slice(4) + ':')
  if (dataset.startsWith('synthetic:')) return source.source.synthetic_dataset === dataset.slice(10)
  if (dataset.startsWith('demo-source:')) return source.source.source_id === dataset.slice(12)
  return source.source_type !== 'synthetic' && !source.source.synthetic_dataset
}
function runLabel(run: ScenarioRun) {
  return `${scenarios[run.config.kind]} · ${date(run.started_at)}`
}

const roles = { reader: 'Наблюдатель', operator: 'Оператор', admin: 'Администратор' }

export function Monitoring({ access, signOut }: { access: AccessView; signOut: () => void }) {
  const canManage = access.role === 'admin'
  const canOperate = canManage || access.role === 'operator'
  const { connection, version, refresh } = useMonitoringUpdates()
  const [page, setPage] = useState<Page>('overview')
  const [dataset, setDataset] = useState('live')
  const [eventId, setEventId] = useState<number | null>(null)
  const [focusSource, setFocusSource] = useState('')
  const [mapSource, setMapSource] = useState('')
  const [mapModality, setMapModality] = useState('')
  const sourceData = useRemote(signal => monitor.sources(signal), 'sources', version)
  const runs = useRemote(signal => monitor.runs(signal), 'runs', version)
  const zones = useRemote(signal => monitor.zones(dataset, signal), dataset, version)
  const usedSource = page === 'map' ? mapSource : ''
  const usedModality = page === 'map' ? mapModality : ''
  const events = useRemote(signal => page === 'overview' || page === 'map'
    ? monitor.events({ dataset, source_id: usedSource, modality: usedModality, limit: 60 }, signal)
    : Promise.resolve([]), `${page}:${dataset}:${usedSource}:${usedModality}`, version)
  const stats = useRemote(signal => page === 'overview' ? monitor.statistics(dataset, signal)
    : Promise.resolve(undefined), `${page}:${dataset}`, version)
  const quality = useRemote(signal => page === 'overview' ? monitor.quality(dataset, signal)
    : Promise.resolve(undefined), `${page}:${dataset}`, version)
  const queue = useRemote(signal => monitor.health(signal), 'health', version)
  const latest = useRemote(signal => page === 'overview' ? monitor.latest(dataset, signal)
    : Promise.resolve([]), `${page}:${dataset}`, version)
  const scoped = useMemo(() => sourceData.data?.filter(item => belongs(item, dataset)) ?? [],
    [sourceData.data, dataset])
  const datasets = useMemo(() => [
    { id: 'live', label: 'Рабочие данные' },
    ...Array.from(new Set(
      sourceData.data?.map(item => item.source.synthetic_dataset).filter((value): value is string => Boolean(value)) ?? []
    )).map(value => ({ id: `synthetic:${value}`, label: `Тестовый набор · ${value}` })),
    ...runs.data?.map(run => ({ id: run.dataset, label: runLabel(run) })) ?? [],
  ], [sourceData.data, runs.data])
  const changeDataset = (id: string) => {
    setDataset(id); setMapSource(''); setMapModality(''); setFocusSource('')
  }
  const showStates = (run: ScenarioRun) => { changeDataset(run.dataset); setPage('states') }
  const showHistory = (source: string) => {
    const row = sourceData.data?.find(item => item.source.source_id === source)
    if (row?.source_type === 'synthetic') setDataset('run:' + source.split(':')[0])
    else setDataset(row?.source.synthetic_dataset ? 'synthetic:' + row.source.synthetic_dataset : 'live')
    setFocusSource(source); setPage('history')
  }
  return <section aria-label="Мониторинг ЧС">
    <div className="monitor-hero">
      <div className="monitor-hero-copy">
        <Typography component="h1" variant="h4">Мониторинг ЧС</Typography>
        <Typography component="p">Источники, наблюдения и состояния зон</Typography>
      </div>
      <Stack direction="row" gap={.75} flexWrap="wrap" alignItems="center">
        {page !== 'replay' && <Chip variant="outlined" size="small" className="monitor-connection"
          label={connection === 'live' ? 'Автообновление' : connection === 'connecting' ? 'Подключение' : 'Обновление по опросу'} />}
        {access.required && access.role && <>
          <Chip size="small" className="monitor-connection" label={roles[access.role]} title={access.user ?? ''} />
          <Button size="small" sx={{ color: 'white' }} onClick={signOut}>Выйти</Button>
        </>}
      </Stack>
    </div>
    <div className="monitor-toolbar">
      <Tabs value={page} onChange={(_, value: Page) => { setPage(value); setFocusSource('') }}
        aria-label="Разделы мониторинга" variant="scrollable" scrollButtons="auto" allowScrollButtonsMobile>
        {pages.map(({ id, label, icon: Icon }) => <Tab key={id} value={id} label={label} icon={<Icon fontSize="small" />} iconPosition="start" />)}
      </Tabs>
      {page !== 'replay' && <Stack className="monitor-toolbar-actions" direction="row" gap={.5} alignItems="center">
        <TextField select size="small" label="Набор данных" value={dataset}
          onChange={event => changeDataset(event.target.value)} className="monitor-dataset">
          {!datasets.some(item => item.id === dataset) && <MenuItem value={dataset}>{dataset}</MenuItem>}
          {datasets.map(item => <MenuItem key={item.id} value={item.id}>{item.label}</MenuItem>)}
        </TextField>
        <Tooltip title="Обновить данные"><IconButton aria-label="Обновить данные" onClick={refresh}><RefreshRoundedIcon /></IconButton></Tooltip>
      </Stack>}
    </div>
    {page !== 'replay' && dataset !== 'live' && <Chip sx={{ mb: 1.75 }} size="small" color="warning" variant="outlined" label="Синтетические данные" />}
    {page === 'overview' && <Overview statistics={stats} health={queue} quality={quality} latest={latest}
      zones={zones.data ?? []} sources={scoped} events={events} dataset={dataset} open={setPage} onEvent={setEventId} />}
    {page === 'sources' && <Sources remote={sourceData} refresh={refresh} inspect={showHistory} canManage={canManage} />}
    {page === 'map' && <Nearby key={dataset} dataset={dataset} inspect={setEventId}>{pick =>
    <Card className="monitor-panel monitor-large-map">
      <div className="monitor-panel-head">
        <Box><Typography variant="h6">Карта наблюдений</Typography>
          <Typography variant="body2" color="text.secondary">Последние геометрии объектов, источников и зон</Typography></Box>
      </div>
      <div className="monitor-form-row" style={{ marginBlock: 14 }}>
        <TextField select size="small" label="Источник на карте" value={mapSource} onChange={event => setMapSource(event.target.value)}>
          <MenuItem value="">Все источники</MenuItem>{scoped.map(({ source }) => <MenuItem key={source.source_id}
            value={source.source_id}>{source.name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Модальность событий" value={mapModality} onChange={event => setMapModality(event.target.value)}>
          <MenuItem value="">Все модальности</MenuItem>{Object.entries(modalities).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
        </TextField>
      </div>
      <Pending remote={zones} /><Pending remote={events} />
      <MonitorMap zones={zones.data ?? []} sources={mapSource ? scoped.filter(item => item.source.source_id === mapSource) : scoped}
        events={events.data ?? []} dataset={dataset} pick={pick} />
    </Card>}</Nearby>}
    {page === 'states' && <States key={dataset} dataset={dataset} zones={zones.data ?? []} version={version} inspect={setEventId} />}
    {page === 'scenarios' && <Scenarios canOperate={canOperate} runs={runs} selected={dataset} onSelect={run => changeDataset(run.dataset)}
      showStates={showStates} openReplay={() => setPage('replay')} refresh={refresh} version={version} />}
    {page === 'replay' && <WaterReplay />}
    {page === 'history' && <History canOperate={canOperate} key={dataset + focusSource} dataset={dataset} sources={scoped} initialSource={focusSource}
      version={version} inspect={setEventId} refresh={refresh} />}
    {eventId !== null && <EventDialog rawId={eventId} close={() => setEventId(null)} version={version} />}
  </section>
}
