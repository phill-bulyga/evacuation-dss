import { useState } from 'react'
import UploadFileRoundedIcon from '@mui/icons-material/UploadFileRounded'
import {
  Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem,
  Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { monitor } from './api'
import { useRemote } from './hooks'
import { date, Empty, errorText, modalities, num, parameters, Pending, short, unit, waterStatuses } from './shared'
import type { ImportResult, SourceView } from './types'

type Journal = 'events' | 'rejections' | 'errors'
const labels: Record<Journal, string> = {
  events: 'События', rejections: 'Отклонения', errors: 'Ошибки обработки',
}

export function ImportDialog({ close, refresh }: { close: () => void; refresh: () => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [format, setFormat] = useState<'json' | 'csv' | 'geojson'>('json')
  const [result, setResult] = useState<ImportResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function upload() {
    if (!file) return
    setBusy(true); setError(''); setResult(null)
    try { setResult(await monitor.importFile(file, format)); refresh() }
    catch (reason) { setError(errorText(reason)) }
    finally { setBusy(false) }
  }
  return <Dialog open onClose={busy ? undefined : close} maxWidth="sm" fullWidth>
    <DialogTitle>Импорт наблюдений</DialogTitle>
    <DialogContent dividers>
      <Stack spacing={2}>
        <TextField select label="Формат файла" value={format} onChange={event => setFormat(event.target.value as typeof format)}>
          <MenuItem value="json">JSON</MenuItem><MenuItem value="csv">CSV</MenuItem><MenuItem value="geojson">GeoJSON</MenuItem>
        </TextField>
        <Button component="label" variant="outlined" startIcon={<UploadFileRoundedIcon />}>
          {file?.name ?? 'Выбрать файл'}
          <input hidden type="file" accept=".json,.csv,.geojson" onChange={event => {
            const next = event.target.files?.[0] ?? null
            setFile(next); setResult(null)
            const suffix = next?.name.split('.').pop()?.toLowerCase()
            if (suffix === 'json' || suffix === 'csv' || suffix === 'geojson') setFormat(suffix)
          }} />
        </Button>
        {error && <Alert severity="error">{error}</Alert>}
        {result && <Alert severity={result.items.some(row => row.status === 'rejected' || row.status === 'conflict') ? 'warning' : 'success'}>
          Импорт {result.import_id}. Принято {result.items.filter(row => row.status === 'accepted').length},
          повторы {result.items.filter(row => row.status === 'duplicate').length},
          отклонено {result.items.filter(row => row.status === 'rejected' || row.status === 'conflict').length}.
        </Alert>}
      </Stack>
    </DialogContent>
    <DialogActions><Button onClick={close} disabled={busy}>Закрыть</Button>
      <Button variant="contained" onClick={() => void upload()} disabled={!file || busy}>Импортировать</Button></DialogActions>
  </Dialog>
}

export function EventDialog({ rawId, close, version }: { rawId: number; close: () => void; version: number }) {
  const event = useRemote(signal => monitor.event(rawId, signal), String(rawId), version)
  const processed = useRemote(signal => event.data?.processed ? monitor.processed(rawId, signal) : Promise.resolve(null),
    `${rawId}:${Boolean(event.data?.processed)}`, version)
  const entry = event.data
  const water = processed.data?.water_assessment
  return <Dialog open onClose={close} maxWidth="sm" fullWidth>
    <DialogTitle>Событие {rawId}</DialogTitle>
    <DialogContent dividers>
      <Stack spacing={2}>
        <Pending remote={event} />
        {entry && <>
          <Stack direction="row" flexWrap="wrap" gap={1}>
            <Chip size="small" label={modalities[entry.event.modality]} />
            <Chip size="small" label={entry.processed ? 'Обработано' : 'Принято'} />
            {entry.synthetic && <Chip size="small" color="warning" label="Синтетические данные" />}
          </Stack>
          <Typography variant="body2">Источник: {short(entry.event.source_id)} · {entry.event.event_id}</Typography>
          <Typography variant="body2" color="text.secondary">Событие: {date(entry.event.event_time)}<br />
            Принято: {date(entry.received_at)}<br />Обработано: {date(entry.processed_at)}</Typography>
          {entry.event.message && <Typography>{entry.event.message}</Typography>}
          {!!entry.event.measurements?.length && <Typography variant="body2">
            {entry.event.measurements.map(value => `${parameters[value.parameter] ?? value.parameter}: ${num(value.value, 3)} ${unit(value.unit)}`).join(' · ')}
          </Typography>}
        </>}
        {entry?.processed && <Pending remote={processed} />}
        {processed.data && <>
          {water && <Alert severity={water.status === 'corroborated_high' ? 'info' : 'warning'}>
            <Typography fontWeight={700}>{waterStatuses[water.status]}</Typography>
            <Typography variant="body2">
              Станция {water.station_id} · {num(water.value_m, 3)} м · порог {num(water.high_m, 3)} м
            </Typography>
            {!!water.evidence_raw_ids.length && <Typography variant="body2">
              Наблюдения для проверки: {water.evidence_raw_ids.join(', ')}
            </Typography>}
          </Alert>}
          <Typography fontWeight={700}>Нормализация и окна</Typography>
          {processed.data.measurements.map(value => <Typography variant="body2" key={value.parameter}>
            {parameters[value.parameter] ?? value.parameter}: {num(value.original_value, 3)} {unit(value.original_unit)}
            {' → '}{num(value.value, 3)} {unit(value.unit)}{value.flags.length ? ' · ' + value.flags.join(', ') : ''}
          </Typography>)}
          {processed.data.windows.map(window => <Typography variant="body2" key={window.zone_id + window.window_start}>
            {short(window.zone_id)} · {date(window.window_start)} · {window.state_revision
              ? `версия ${window.state_revision}` : 'получено после закрытия'}
          </Typography>)}
          {!processed.data.windows.length && <Typography color="text.secondary" variant="body2">Состояния зон не затронуты.</Typography>}
        </>}
      </Stack>
    </DialogContent>
    <DialogActions><Button onClick={close}>Закрыть</Button></DialogActions>
  </Dialog>
}

export function History({ dataset, sources, initialSource, version, inspect, refresh, canOperate }: {
  canOperate: boolean; dataset: string; sources: SourceView[]; initialSource: string
  version: number; inspect: (id: number) => void; refresh: () => void
}) {
  const [journal, setJournal] = useState<Journal>('events')
  const [source, setSource] = useState(initialSource)
  const [modality, setModality] = useState('')
  const [search, setSearch] = useState('')
  const [submitted, setSubmitted] = useState('')
  const [pages, setPages] = useState<number[]>([])
  const [importing, setImporting] = useState(false)
  const before = pages.at(-1)
  const runId = dataset.startsWith('run:') ? dataset.slice(4) : undefined
  const key = [dataset, source, modality, submitted, before, journal].join('|')
  const events = useRemote(signal => journal === 'events' ?
    monitor.events({ dataset, source_id: source, modality, q: submitted, before, limit: 20 }, signal) : Promise.resolve([]),
  key, version)
  const rejected = useRemote(signal => journal === 'rejections' ?
    monitor.rejections(before, runId, signal) : Promise.resolve([]), key, version)
  const errors = useRemote(signal => journal === 'errors' ? monitor.errors(before, signal) : Promise.resolve([]), key, version)
  const last = journal === 'events' ? events.data?.at(-1)?.raw_id :
    journal === 'rejections' ? rejected.data?.at(-1)?.id : errors.data?.at(-1)?.id
  const records = journal === 'events' ? events.data : journal === 'rejections' ? rejected.data : errors.data
  return <Card className="monitor-panel">
    <div className="monitor-panel-head">
      <Typography variant="h6">Журнал мониторинга</Typography>
      {canOperate && <Button startIcon={<UploadFileRoundedIcon />} variant="outlined" onClick={() => setImporting(true)}>Импорт файла</Button>}
    </div>
    <Stack direction="row" gap={1} flexWrap="wrap" my={1.5}>
      {Object.entries(labels).map(([key, label]) => <Button key={key} onClick={() => {
        setJournal(key as Journal); setPages([])
      }} variant={journal === key ? 'contained' : 'text'}>{label}</Button>)}
    </Stack>
    {journal === 'events' && <Box component="form" className="monitor-form-row" mb={2} onSubmit={event => {
      event.preventDefault(); setSubmitted(search.trim()); setPages([])
    }}>
      <TextField size="small" label="Поиск события" value={search} onChange={event => setSearch(event.target.value)}
        slotProps={{ htmlInput: { maxLength: 120 } }} />
      <TextField size="small" label="Источник" select value={source} onChange={event => { setSource(event.target.value); setPages([]) }}>
        <MenuItem value="">Все источники</MenuItem>
        {source && !sources.some(item => item.source.source_id === source) && <MenuItem value={source}>{short(source)}</MenuItem>}
        {sources.map(item => <MenuItem key={item.source.source_id} value={item.source.source_id}>{item.source.name} · {short(item.source.source_id)}</MenuItem>)}
      </TextField>
      <TextField size="small" label="Модальность" select value={modality}
        onChange={event => { setModality(event.target.value); setPages([]) }}>
        <MenuItem value="">Все модальности</MenuItem>
        {Object.entries(modalities).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
      </TextField>
      <Button type="submit" variant="outlined">Найти</Button>
    </Box>}
    {journal === 'events' && <Pending remote={events} />}
    {journal === 'rejections' && <><Pending remote={rejected} />
      {!runId && <Typography variant="caption" color="text.secondary">Отклонения при приёме по всей системе.</Typography>}</>}
    {journal === 'errors' && <><Pending remote={errors} />
      <Typography variant="caption" color="text.secondary">Ошибки обработки по всей системе.</Typography></>}
    {records?.length === 0 && <Empty>Записей для этого фильтра нет.</Empty>}
    {!!records?.length && <div className="monitor-scroll"><Table size="small">
      <TableHead>{journal === 'events' ?
        <TableRow><TableCell>Событие</TableCell><TableCell>Источник</TableCell><TableCell>Модальность</TableCell><TableCell>Принято</TableCell><TableCell>Статус</TableCell></TableRow> :
        <TableRow><TableCell>Запись</TableCell><TableCell>Время</TableCell><TableCell>Причина</TableCell><TableCell>Детали</TableCell></TableRow>}
      </TableHead>
      <TableBody>
        {journal === 'events' && events.data?.map(row => <TableRow hover key={row.raw_id}>
          <TableCell><Button onClick={() => inspect(row.raw_id)}>{row.event.event_id}</Button></TableCell>
          <TableCell>{short(row.event.source_id)}</TableCell><TableCell>{modalities[row.event.modality]}</TableCell>
          <TableCell>{date(row.received_at)}</TableCell>
          <TableCell>{row.processed ? 'Обработано' : 'В очереди'}{row.synthetic ? ' · тест' : ''}</TableCell>
        </TableRow>)}
        {journal === 'rejections' && rejected.data?.map(row => <TableRow hover key={row.id}>
          <TableCell>{row.id}</TableCell><TableCell>{date(row.received_at)}</TableCell>
          <TableCell className="monitor-break">{row.reason}</TableCell><TableCell>{row.import_id ? `Импорт ${row.import_id}` : '—'}</TableCell>
        </TableRow>)}
        {journal === 'errors' && errors.data?.map(row => <TableRow hover key={row.id}>
          <TableCell><Button onClick={() => inspect(row.raw_id)}>Событие {row.raw_id}</Button></TableCell>
          <TableCell>{date(row.occurred_at)}</TableCell><TableCell>{row.error_type}</TableCell>
          <TableCell>Попытка {row.attempt}{row.terminal ? ' · исчерпаны' : ''}</TableCell>
        </TableRow>)}
      </TableBody>
    </Table></div>}
    <Stack direction="row" justifyContent="flex-end" mt={1}>
      <Button disabled={!pages.length} onClick={() => setPages(pages.slice(0, -1))}>Назад</Button>
      <Button disabled={records?.length !== 20 || last === undefined} onClick={() => {
        if (last !== undefined) setPages([...pages, last])
      }}>Далее</Button>
    </Stack>
    {importing && <ImportDialog refresh={refresh} close={() => setImporting(false)} />}
  </Card>
}
