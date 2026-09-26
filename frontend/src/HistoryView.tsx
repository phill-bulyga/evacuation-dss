import { useEffect, useState } from 'react'
import {
  Alert, Box, Button, Card, CircularProgress, Stack, Table, TableBody, TableCell,
  TableContainer, TableHead, TableRow, Typography,
} from '@mui/material'
import RefreshRoundedIcon from '@mui/icons-material/RefreshRounded'
import { api } from './api'
import { ResultView } from './ResultView'
import type { RunDetail, RunSummary } from './types'

export function HistoryView() {
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [selected, setSelected] = useState<RunDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const refresh = async () => {
    setBusy(true)
    setError('')
    try { setRuns((await api.runs()).items) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Не удалось загрузить историю') }
    finally { setBusy(false) }
  }
  useEffect(() => { void refresh() }, [])
  const open = async (id: string) => {
    setBusy(true)
    setError('')
    try { setSelected(await api.run(id)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Не удалось открыть запуск') }
    finally { setBusy(false) }
  }
  return <Stack spacing={3}>
    <Card className="section-card">
      <Stack direction="row" justifyContent="space-between" alignItems="center" gap={2}>
        <Box>
          <Typography variant="h6">История расчётов</Typography>
          <Typography variant="body2" color="text.secondary">Последние 20 сохранённых решений</Typography>
        </Box>
        <Button startIcon={<RefreshRoundedIcon />} disabled={busy} onClick={() => void refresh()}>Обновить</Button>
      </Stack>
      {busy && <CircularProgress size={24} sx={{ mt: 2 }} />}
      {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
      {!busy && runs.length === 0 && <Alert severity="info" sx={{ mt: 2 }}>Пока нет расчётов. Создайте первый на вкладке «Новое решение».</Alert>}
      {runs.length > 0 && <TableContainer sx={{ mt: 2 }}><Table size="small">
        <TableHead><TableRow><TableCell>Дата и время</TableCell><TableCell>Эксперты</TableCell><TableCell>Маршруты</TableCell><TableCell>Лидер</TableCell><TableCell>Консенсус</TableCell><TableCell /></TableRow></TableHead>
        <TableBody>{runs.map((run) => <TableRow key={run.id} hover>
          <TableCell>{new Date(run.created_at).toLocaleString('ru-RU')}</TableCell>
          <TableCell>{run.expert_count}</TableCell><TableCell>{run.alternative_count}</TableCell>
          <TableCell>{run.leader_id}</TableCell><TableCell>{(run.integral_consensus * 100).toFixed(1)}%</TableCell>
          <TableCell><Button size="small" onClick={() => void open(run.id)}>Открыть</Button></TableCell>
        </TableRow>)}</TableBody>
      </Table></TableContainer>}
    </Card>
    {selected && <ResultView request={selected.request} result={selected.result} runId={selected.id} />}
  </Stack>
}
