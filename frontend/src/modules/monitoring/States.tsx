import { useState } from 'react'
import FileDownloadOutlinedIcon from '@mui/icons-material/FileDownloadOutlined'
import {
  Box, Button, Card, Chip, MenuItem, Stack, Table, TableBody, TableCell, TableHead,
  TableRow, TextField, Typography,
} from '@mui/material'
import { monitor } from './api'
import { useRemote } from './hooks'
import { date, download, Empty, num, parameters, Pending, short, time, unit } from './shared'
import type { StateView, Zone } from './types'

function exportState(state: StateView, format: 'json' | 'csv') {
  const base = `monitoring-state-${state.id}`
  if (format === 'json') {
    download(base + '.json', JSON.stringify(state, null, 2), 'application/json')
    return
  }
  const csv = [['parameter', 'value', 'unit', 'quality', 'min', 'max', 'available', 'raw_ids']]
  for (const [name, item] of Object.entries(state.snapshot.content.parameters)) csv.push([
    name, String(item.value ?? ''), item.unit, String(item.quality ?? ''), String(item.minimum ?? ''),
    String(item.maximum ?? ''), String(item.available), item.raw_ids.join(' '),
  ])
  download(base + '.csv', '\ufeff' + csv.map(row => row.map(value => '"' + value.replaceAll('"', '""') + '"').join(',')).join('\r\n'), 'text/csv;charset=utf-8')
}

export function States({ dataset, zones, version, inspect }: {
  dataset: string; zones: Zone[]; version: number; inspect: (id: number) => void
}) {
  const [zone, setZone] = useState('')
  const effectiveZone = zones.some(item => item.zone_id === zone) ? zone : ''
  const [revision, setRevision] = useState<number | null>(null)
  const [parameter, setParameter] = useState('')
  const [pages, setPages] = useState<number[]>([])
  const before = pages.at(-1)
  const states = useRemote(signal => monitor.states(dataset, effectiveZone, before, signal),
    `${dataset}:${effectiveZone}:${before ?? ''}`, version)
  const list = states.data ?? []
  const current = list.find(item => item.id === revision) ?? list[0]
  const historyZone = current?.zone_id ?? ''
  const history = useRemote(signal => historyZone ? monitor.series(dataset, historyZone, signal)
    : Promise.resolve([]), dataset + ':' + historyZone, version)
  const provenance = useRemote(signal => current ? monitor.provenance(current.id, signal) : Promise.resolve(null),
    String(current?.id ?? ''), version)
  const contents = current?.snapshot.content
  const parametersList = Object.entries(contents?.parameters ?? {})
  const selectedParameter = contents?.parameters[parameter] ? parameter
    : parametersList.find(([, item]) => item.available)?.[0] ?? parametersList[0]?.[0]
  const observations = contents?.assessments.filter(item => item.measurement.parameter === selectedParameter) ?? []
  const series = new Map<string, number>()
  for (const row of history.data ?? []) {
    const value = selectedParameter ? row.snapshot.content.parameters[selectedParameter]?.value : null
    if (value !== null && value !== undefined && !series.has(row.window_end)) series.set(row.window_end, value)
  }
  const points = [...series.entries()].sort(([a], [b]) => new Date(a).getTime() - new Date(b).getTime())
  const bounds = points.map(([, value]) => Math.abs(value))
  const max = Math.max(1, ...bounds)
  return <Stack spacing={2}>
    <Card className="monitor-panel">
      <div className="monitor-panel-head">
        <Box><Typography variant="h6">Состояния среды</Typography>
          <Typography variant="body2" color="text.secondary">Снимки по зонам и временным окнам</Typography></Box>
        {current && <Stack direction="row" flexWrap="wrap">
          <Button startIcon={<FileDownloadOutlinedIcon />} onClick={() => exportState(current, 'json')}>JSON</Button>
          <Button startIcon={<FileDownloadOutlinedIcon />} onClick={() => exportState(current, 'csv')}>CSV</Button>
          <Button component="a" href={monitor.seriesDownload(dataset, current.zone_id, current.policy_id)}
            startIcon={<FileDownloadOutlinedIcon />}>Временной ряд</Button>
        </Stack>}
      </div>
      <div className="monitor-form-row" style={{ marginBlock: 16 }}>
        <TextField select label="Зона" value={effectiveZone} onChange={event => {
          setZone(event.target.value); setRevision(null); setPages([])
        }}>
          <MenuItem value="">Все зоны</MenuItem>
          {zones.map(item => <MenuItem key={item.zone_id} value={item.zone_id}>{item.name} · {short(item.zone_id)}</MenuItem>)}
        </TextField>
        <TextField select label="Окно и ревизия" disabled={!list.length} value={current?.id ?? ''}
          onChange={event => setRevision(Number(event.target.value))}>
          {!list.length && <MenuItem value="">Нет результатов</MenuItem>}
          {list.map(item => <MenuItem key={item.id} value={item.id}>{date(item.window_start)} – {time(item.window_end)} · версия {item.revision}</MenuItem>)}
        </TextField>
        {(pages.length > 0 || list.length === 12) && <Stack direction="row" alignItems="center">
          <Button disabled={!pages.length} onClick={() => { setPages(pages.slice(0, -1)); setRevision(null) }}>Назад</Button>
          <Button disabled={list.length !== 12} onClick={() => {
            setPages([...pages, list[list.length - 1].id]); setRevision(null)
          }}>Более ранние</Button>
        </Stack>}
      </div>
      <Pending remote={states} />
      {!list.length && states.data && <Empty>Состояний для выбранного набора пока нет.</Empty>}
      {current && <>
        <Stack direction="row" flexWrap="wrap" gap={1} mb={1.25}>
          <Chip size="small" label={current.closed ? 'Окно закрыто' : 'Окно открыто'} variant="outlined" />
          <Chip size="small" label={`${contents?.events.length ?? 0} событий`} variant="outlined" />
          <Chip size="small" label={`Версия ${current.revision}`} variant="outlined" />
          {!!contents?.missing?.length && <Chip size="small" color="warning" variant="outlined"
            label={`Пропуски: ${contents.missing.length} · восстановлено: ${contents.missing.filter(item => item.status === 'carried').length}`} />}
        </Stack>
        <div className="monitor-scroll"><Table size="small">
          <TableHead><TableRow><TableCell>Параметр</TableCell><TableCell>Значение</TableCell><TableCell>Мин. / макс.</TableCell>
            <TableCell>Качество</TableCell><TableCell>Флаги</TableCell><TableCell>Источники</TableCell></TableRow></TableHead>
          <TableBody>{parametersList.map(([key, value]) => <TableRow hover key={key} selected={selectedParameter === key}>
            <TableCell><Button onClick={() => setParameter(key)}>{parameters[key] ?? key}</Button></TableCell>
            <TableCell>{value.available ? `${num(value.value, 3)} ${unit(value.unit)}` : 'Нет значения'}</TableCell>
            <TableCell>{num(value.minimum)} / {num(value.maximum)}</TableCell>
            <TableCell>{value.quality === null ? '—' : `${num(value.quality * 100, 0)}%`}</TableCell>
            <TableCell>{value.flagged_raw_ids.length || '—'}</TableCell><TableCell>{value.source_ids.length}</TableCell>
          </TableRow>)}</TableBody>
        </Table></div>
      </>}
    </Card>
    {current && selectedParameter && <div className="monitor-two-cols">
      <Card className="monitor-panel">
        <Typography variant="h6">Динамика параметра</Typography>
        <Typography color="text.secondary" variant="body2">{parameters[selectedParameter] ?? selectedParameter} по последним окнам зоны</Typography>
        <Pending remote={history} />
        {!points.length ? <Empty>Нет значений для графика.</Empty> : <>
          <div className="monitor-bars" role="img" aria-label={`Значения по окнам: ${points.map(([, value]) => num(value)).join(', ')}`}>
            {points.map(([end, value]) => <div key={end} className="monitor-bar-slot">
              <span title={`${date(end)} · ${num(value, 3)}`} style={{
                height: `${Math.max(3, Math.abs(value) / max * 100)}%`,
                background: value < 0 ? '#b56736' : undefined,
              }} />
            </div>)}
          </div>
          <div className="monitor-bar-times"><span>{time(points[0][0])}</span><span>{time(points[points.length - 1][0])}</span></div>
          <Typography variant="caption" color="text.secondary">Высота столбца показывает модуль значения. Коричневый цвет обозначает отрицательные значения.</Typography>
        </>}
      </Card>
      <Card className="monitor-panel">
        <Typography variant="h6">Происхождение значения</Typography>
        <Typography color="text.secondary" variant="body2">Наблюдения для параметра и флаги качества</Typography>
        <Pending remote={provenance} />
        <Box mt={1.25}>
          {!!observations.length ? observations.slice(0, 20).map(item => <div className="monitor-provenance" key={item.raw_id}>
            <Button onClick={() => inspect(item.raw_id)}>Событие {item.raw_id}</Button>
            <span>{short(item.source_id)} · {num(item.measurement.value, 3)} {unit(item.measurement.unit)}
              {item.quality.flags.length ? ' · ' + item.quality.flags.join(', ') : ''}</span>
          </div>) : <Empty>Для этого параметра нет наблюдений.</Empty>}
          {(provenance.data?.parameters[selectedParameter]?.length ?? 0) > 20 &&
            <Typography variant="caption" color="text.secondary">Первые 20 наблюдений. Полный список доступен в JSON.</Typography>}
        </Box>
      </Card>
    </div>}
  </Stack>
}
