import { useState } from 'react'
import { Alert, Button, Card, Stack, Table, TableBody, TableCell, TableContainer,
  TableHead, TableRow, Typography } from '@mui/material'
import { api } from './api'
import type { RobustnessReport } from './types'

export function RobustnessPanel({ runId, names }: {
  runId: string
  names: Record<string, string>
}) {
  const [report, setReport] = useState<RobustnessReport | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function check() {
    setBusy(true)
    setError('')
    try { setReport(await api.robustness(runId)) }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Не удалось проверить устойчивость') }
    finally { setBusy(false) }
  }

  const name = (id: string) => names[id] ?? id
  const shifts = report?.omitted_experts.filter(item => item.leader_id !== report.baseline_leader_id) ?? []
  const rows = report ? [
    { label: `Изменение оценок до ±${report.max_score_shift.toLocaleString('ru-RU')}`, result: report.noise },
    { label: 'Исключение одного эксперта', result: report.omission },
  ] : []

  return <Card className="section-card">
    <Stack spacing={1.5}>
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'start', sm: 'center' }} gap={1}>
        <Typography variant="h6">Устойчивость выбора</Typography>
        <Button variant="outlined" disabled={busy} onClick={() => void check()}>
          {busy ? 'Проверяем…' : 'Проверить устойчивость'}
        </Button>
      </Stack>
      {error && <Alert severity="error">{error}</Alert>}
      {report && <>
        <Typography variant="body2">
          Лидер базового расчёта: <strong>{name(report.baseline_leader_id)}</strong>.
        </Typography>
        {report.saved_leader_id !== report.baseline_leader_id && <Alert severity="warning">
          В сохранённом запуске лидировал маршрут «{name(report.saved_leader_id)}».
          Проверка выполнена на текущей версии движка {report.engine_version}.
        </Alert>}
        <TableContainer><Table size="small">
          <TableHead><TableRow>
            <TableCell>Проверка</TableCell><TableCell>Смена лидера</TableCell><TableCell>Первые места</TableCell>
          </TableRow></TableHead>
          <TableBody>{rows.map(({ label, result }) => <TableRow key={label}>
            <TableCell>{label}</TableCell>
            <TableCell>{result.cases ? `${result.changed} из ${result.cases}` : 'Один эксперт'}</TableCell>
            <TableCell>{Object.entries(result.leader_counts).map(([id, count]) =>
              <Typography variant="body2" key={id}>{name(id)} · {count}</Typography>
            )}</TableCell>
          </TableRow>)}</TableBody>
        </Table></TableContainer>
        <Typography variant="caption" color="text.secondary">
          Частоты относятся к проверенным вариантам исходных данных.
        </Typography>
        {report.omission.cases > 0 && report.omission.cases < report.expert_count &&
          <Typography variant="body2" color="text.secondary">
            Проверена выборка из {report.omission.cases} экспертов группы из {report.expert_count}.
          </Typography>}
        {shifts.length > 0 && <Alert severity="warning">
          Смена лидера при исключении: {shifts.map(item => `${item.expert_id} → ${name(item.leader_id)}`).join(' · ')}.
        </Alert>}
      </>}
    </Stack>
  </Card>
}
