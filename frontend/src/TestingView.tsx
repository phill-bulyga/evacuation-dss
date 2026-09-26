import { useState } from 'react'
import {
  Alert, Button, Card, Chip, CircularProgress, MenuItem,
  Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  TextField, Typography,
} from '@mui/material'
import ScienceRoundedIcon from '@mui/icons-material/ScienceRounded'
import { api } from './api'
import type { SuiteOutcome } from './types'

export function TestingView() {
  const [mode, setMode] = useState<'dataset' | 'generated'>('dataset')
  const [count, setCount] = useState(20)
  const [offset, setOffset] = useState(0)
  const [seed, setSeed] = useState(20260926)
  const [expertCount, setExpertCount] = useState(10)
  const [alternativeCount, setAlternativeCount] = useState(3)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [outcome, setOutcome] = useState<SuiteOutcome | null>(null)
  const run = async () => {
    setBusy(true)
    setError('')
    setOutcome(null)
    try {
      setOutcome(await api.testSuite({ mode, count, offset, seed, expert_count: expertCount,
        alternative_count: alternativeCount }))
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Проверка не выполнена') }
    finally { setBusy(false) }
  }
  return <Stack spacing={3}>
    <Card className="section-card">
      <Stack direction="row" spacing={1.5} alignItems="center" mb={1}>
        <ScienceRoundedIcon color="primary" />
        <Typography variant="h6">Проверка модуля</Typography>
      </Stack>
      <Typography color="text.secondary" variant="body2" mb={2}>
        Проверьте готовый набор из 300 случаев или создайте новую воспроизводимую серию. Эти прогоны не попадают в историю решений.
      </Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} alignItems={{ xs: 'stretch', md: 'center' }}>
        <TextField select label="Источник" size="small" value={mode} sx={{ minWidth: 210 }}
          onChange={(event) => { setMode(event.target.value as 'dataset' | 'generated'); setOutcome(null) }}>
          <MenuItem value="dataset">Готовый набор</MenuItem>
          <MenuItem value="generated">Новая серия</MenuItem>
        </TextField>
        <TextField label="Случаев" type="number" size="small" value={count}
          slotProps={{ htmlInput: { min: 1, max: 50 } }} sx={{ width: 120 }}
          onChange={(event) => setCount(Number(event.target.value))} />
        {mode === 'dataset'
          ? <TextField label="Начать с №" type="number" size="small" value={offset}
              slotProps={{ htmlInput: { min: 0, max: 299 } }} sx={{ width: 145 }}
              onChange={(event) => setOffset(Number(event.target.value))} />
          : <>
              <TextField label="Seed" type="number" size="small" value={seed} sx={{ width: 145 }}
                onChange={(event) => setSeed(Number(event.target.value))} />
              <TextField label="Экспертов" type="number" size="small" value={expertCount}
                slotProps={{ htmlInput: { min: 1, max: 50 } }} sx={{ width: 125 }}
                onChange={(event) => setExpertCount(Number(event.target.value))} />
              <TextField label="Маршрутов" type="number" size="small" value={alternativeCount}
                slotProps={{ htmlInput: { min: 1, max: 10 } }} sx={{ width: 125 }}
                onChange={(event) => setAlternativeCount(Number(event.target.value))} />
            </>}
      </Stack>
      <Stack direction="row" alignItems="center" spacing={2} mt={2}>
        <Button variant="contained" startIcon={<ScienceRoundedIcon />} disabled={busy || count < 1 || count > 50}
          onClick={() => void run()}>Запустить проверку</Button>
        {busy && <CircularProgress size={22} />}
      </Stack>
      {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
    </Card>
    {outcome && <Card className="section-card">
      <Stack direction="row" spacing={1} alignItems="center" mb={2}>
        <Chip color="primary" label={`Проверено: ${outcome.checked}`} />
        <Chip color="success" label={`Успешно: ${outcome.passed}`} />
        <Chip color={outcome.failed ? 'error' : 'default'} label={`Ошибок: ${outcome.failed}`} />
      </Stack>
      {outcome.failed === 0 && <Alert severity="success" sx={{ mb: 2 }}>Все выбранные случаи прошли проверку.</Alert>}
      <TableContainer><Table size="small">
        <TableHead><TableRow><TableCell>Случай</TableCell><TableCell>Тип</TableCell><TableCell>Статус</TableCell><TableCell>Проверки / ошибка</TableCell></TableRow></TableHead>
        <TableBody>{outcome.results.map((item) => <TableRow key={item.id}>
          <TableCell>{item.id}</TableCell><TableCell>{item.kind === 'valid' ? 'Корректный' : 'С ошибкой'}</TableCell>
          <TableCell><Chip size="small" color={item.passed ? 'success' : 'error'} label={item.passed ? 'Пройден' : 'Не пройден'} /></TableCell>
          <TableCell>{item.error ?? item.checks.join(', ')}</TableCell>
        </TableRow>)}</TableBody>
      </Table></TableContainer>
    </Card>}
  </Stack>
}
