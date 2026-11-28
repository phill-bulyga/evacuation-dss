import { useState } from 'react'
import AddRoundedIcon from '@mui/icons-material/AddRounded'
import EditRoundedIcon from '@mui/icons-material/EditRounded'
import {
  Alert, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
  MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { monitor } from './api'
import type { Remote } from './hooks'
import { date, Empty, errorText, modalities, Pending, short, Status } from './shared'
import type { Modality, SourceInput, SourceView } from './types'

const blank: SourceInput = {
  source_id: '', name: '', modality: 'sensor', location: null, reliability: 1,
  sampling_interval: null, expected_parameters: [], connection_config: null, synthetic_dataset: null,
}

function SourceDialog({ item, onClose, onSaved }: {
  item: SourceInput; onClose: () => void; onSaved: () => void
}) {
  const [form, setForm] = useState(item)
  const [longitude, setLongitude] = useState(item.location?.coordinates[0]?.toString() ?? '')
  const [latitude, setLatitude] = useState(item.location?.coordinates[1]?.toString() ?? '')
  const [parameterList, setParameterList] = useState(item.expected_parameters.join(', '))
  const [transport, setTransport] = useState<'manual' | 'rest' | 'mqtt'>(item.connection_config?.type ?? 'manual')
  const [connector, setConnector] = useState(item.connection_config?.connector_id ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const editing = Boolean(item.source_id)
  const submit = async () => {
    if (Boolean(longitude) !== Boolean(latitude)) {
      setError('Укажите долготу и широту вместе.')
      return
    }
    setBusy(true); setError('')
    try {
      await monitor.saveSource({
        ...form,
        location: longitude && latitude ? { type: 'Point', coordinates: [Number(longitude), Number(latitude)] } : null,
        connection_config: transport === 'manual' ? null : { type: transport, connector_id: connector.trim() },
        expected_parameters: parameterList.split(',').map(item => item.trim()).filter(Boolean),
      }, editing)
      onSaved()
    } catch (reason) { setError(errorText(reason)) }
    finally { setBusy(false) }
  }
  return <Dialog open onClose={busy ? undefined : onClose} maxWidth="sm" fullWidth>
    <Box component="form" onSubmit={event => { event.preventDefault(); void submit() }}>
      <DialogTitle>{editing ? 'Редактирование источника' : 'Новый источник'}</DialogTitle>
      <DialogContent dividers>
        <Stack spacing={2} pt={.5}>
          {error && <Alert severity="error">{error}</Alert>}
          <TextField label="Идентификатор" required disabled={editing} value={form.source_id}
            onChange={event => setForm({ ...form, source_id: event.target.value })}
            slotProps={{ htmlInput: { pattern: '[A-Za-z0-9_.:\\-]+', maxLength: 128 } }} />
          <TextField label="Название" required value={form.name} onChange={event => setForm({ ...form, name: event.target.value })} />
          <div className="monitor-form-row">
            <TextField label="Модальность" select disabled={editing} value={form.modality}
              onChange={event => setForm({ ...form, modality: event.target.value as Modality })}>
              {Object.entries(modalities).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
            </TextField>
            <TextField label="Подключение" select value={transport}
              onChange={event => setTransport(event.target.value as typeof transport)}>
              <MenuItem value="manual">Ручной ввод</MenuItem><MenuItem value="rest">REST</MenuItem><MenuItem value="mqtt">MQTT</MenuItem>
            </TextField>
          </div>
          {transport !== 'manual' && <TextField label="Идентификатор подключения" value={connector} required
            helperText="Подключение предварительно задаёт оператор."
            onChange={event => setConnector(event.target.value)} />}
          <div className="monitor-form-row">
            <TextField label="Долгота" type="number" value={longitude} onChange={event => setLongitude(event.target.value)}
              slotProps={{ htmlInput: { min: -180, max: 180, step: 'any' } }} />
            <TextField label="Широта" type="number" value={latitude} onChange={event => setLatitude(event.target.value)}
              slotProps={{ htmlInput: { min: -90, max: 90, step: 'any' } }} />
            <TextField label="Период, с" type="number" value={form.sampling_interval ?? ''}
              onChange={event => setForm({ ...form, sampling_interval: event.target.value ? Number(event.target.value) : null })}
              slotProps={{ htmlInput: { min: .01, step: 'any' } }} />
            <TextField label="Надёжность" type="number" required value={form.reliability}
              onChange={event => setForm({ ...form, reliability: Number(event.target.value) })}
              slotProps={{ htmlInput: { min: 0, max: 1, step: 'any' } }} />
          </div>
          <TextField label="Ожидаемые параметры" value={parameterList} helperText="Через запятую, например temperature, smoke"
            onChange={event => setParameterList(event.target.value)} />
        </Stack>
      </DialogContent>
      <DialogActions><Button onClick={onClose} disabled={busy}>Отмена</Button>
        <Button type="submit" variant="contained" disabled={busy}>Сохранить</Button></DialogActions>
    </Box>
  </Dialog>
}

export function Sources({ remote, refresh, inspect, canManage }: {
  canManage: boolean; remote: Remote<SourceView[]>; refresh: () => void; inspect: (source: string) => void
}) {
  const [editor, setEditor] = useState<SourceInput | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const rows = remote.data?.filter(row =>
    `${row.source.name} ${row.source.source_id}`.toLowerCase().includes(search.trim().toLowerCase())) ?? []
  const toggle = async (row: SourceView) => {
    setBusy(row.source.source_id); setError('')
    try { await monitor.activate(row.source.source_id, !row.active); refresh() }
    catch (reason) { setError(errorText(reason)) }
    finally { setBusy('') }
  }
  return <Card className="monitor-panel">
    <div className="monitor-panel-head">
      <Box><Typography variant="h6">Реестр источников</Typography>
        <Typography variant="body2" color="text.secondary">Подключения, состояние и последнее наблюдение</Typography></Box>
      {canManage && <Button variant="contained" startIcon={<AddRoundedIcon />} onClick={() => setEditor(blank)}>Добавить источник</Button>}
    </div>
    <TextField fullWidth size="small" label="Поиск по имени или идентификатору" value={search}
      onChange={event => setSearch(event.target.value)} sx={{ my: 1.75, maxWidth: 440 }} />
    <Pending remote={remote} />
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {!!rows.length ? <div className="monitor-scroll"><Table size="small">
      <TableHead><TableRow><TableCell>Источник</TableCell><TableCell>Статус</TableCell><TableCell>Последнее событие</TableCell>
        <TableCell>События</TableCell><TableCell align="right">Действия</TableCell></TableRow></TableHead>
      <TableBody>{rows.map(row => <TableRow key={row.source.source_id} hover>
        <TableCell>
          <Typography variant="body2" fontWeight={700}>{row.source.name}</Typography>
          <Typography variant="caption" color="text.secondary">{short(row.source.source_id)} · {modalities[row.source.modality]}</Typography>
        </TableCell>
        <TableCell><Status value={row.status} />
          {row.last_error && <Typography display="block" variant="caption" color="error.main">{row.last_error}</Typography>}
        </TableCell>
        <TableCell><Typography variant="body2">{date(row.last_event_at)}</Typography>
          {row.last_contact_at && <Typography display="block" variant="caption" color="text.secondary">Связь: {date(row.last_contact_at)}</Typography>}
        </TableCell>
        <TableCell><Button onClick={() => inspect(row.source.source_id)}>{row.event_count}</Button>
          {row.rejected_count > 0 && <Chip size="small" label={`${row.rejected_count} ошибок`} color="warning" />}
        </TableCell>
        <TableCell align="right">
          {canManage && row.source_type !== 'synthetic' && <Stack direction="row" spacing={.5} justifyContent="flex-end">
            <Button startIcon={<EditRoundedIcon />} onClick={() => setEditor(row.source)}>Изменить</Button>
            <Button disabled={Boolean(busy)} onClick={() => void toggle(row)}>{row.active ? 'Выключить' : 'Включить'}</Button>
          </Stack>}
        </TableCell>
      </TableRow>)}</TableBody>
    </Table></div> : remote.data && <Empty>Источники не найдены.</Empty>}
    {editor && <SourceDialog item={editor} onClose={() => setEditor(null)} onSaved={() => { setEditor(null); refresh() }} />}
  </Card>
}
