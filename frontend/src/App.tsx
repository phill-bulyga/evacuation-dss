import { useState } from 'react'
import { Alert, Box, Container, Snackbar, Stack, Tab, Tabs, Typography } from '@mui/material'
import RuleRoundedIcon from '@mui/icons-material/RuleRounded'
import HistoryRoundedIcon from '@mui/icons-material/HistoryRounded'
import ScienceRoundedIcon from '@mui/icons-material/ScienceRounded'
import { api } from './api'
import { DecisionEditor } from './DecisionEditor'
import { demoRequest } from './demo'
import { HistoryView } from './HistoryView'
import { ResultView } from './ResultView'
import { TestingView } from './TestingView'
import type { DecisionRequest, DecisionResult, ValidationReport } from './types'

export function App() {
  const [tab, setTab] = useState(0)
  const [form, setForm] = useState<DecisionRequest>(demoRequest)
  const [submitted, setSubmitted] = useState<DecisionRequest | null>(null)
  const [result, setResult] = useState<DecisionResult | null>(null)
  const [runId, setRunId] = useState<string | null>(null)
  const [validation, setValidation] = useState<ValidationReport | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const changeForm = (next: DecisionRequest) => { setForm(next); setValidation(null) }
  const validate = async () => {
    setBusy(true)
    try { setValidation(await api.validate(form)) }
    catch (reason) { setMessage(reason instanceof Error ? reason.message : 'Не удалось проверить данные') }
    finally { setBusy(false) }
  }
  const evaluate = async () => {
    setBusy(true)
    setValidation(null)
    try {
      const report = await api.validate(form)
      setValidation(report)
      if (!report.valid) return
      const { data, runId: newId } = await api.evaluate(form)
      setSubmitted(structuredClone(form))
      setResult(data)
      setRunId(newId)
      setMessage('Расчёт выполнен и сохранён')
      window.setTimeout(() => document.getElementById('result')?.scrollIntoView({ behavior: 'smooth' }), 100)
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : 'Не удалось выполнить расчёт') }
    finally { setBusy(false) }
  }
  return <Box minHeight="100vh" pb={8}>
    <Container maxWidth="lg" sx={{ pt: { xs: 2, md: 4 } }}>
      <Box className="hero">
        <Typography variant="overline" sx={{ opacity: .8, letterSpacing: '.16em' }}>МОДУЛЬ ПОДДЕРЖКИ РЕШЕНИЙ</Typography>
        <Typography variant="h4" sx={{ mt: 1, maxWidth: 720 }}>Групповое решение при чрезвычайной ситуации</Typography>
        <Typography sx={{ mt: 1.5, opacity: .84, maxWidth: 720 }}>
          Сравните эвакуационные альтернативы по оценкам экспертов, учитывая доверие и согласованность мнений.
        </Typography>
      </Box>
      <Box sx={{ borderBottom: 1, borderColor: 'divider', mt: 3, mb: 3 }}>
        <Tabs value={tab} onChange={(_, next: number) => setTab(next)} variant="scrollable" scrollButtons="auto">
          <Tab icon={<RuleRoundedIcon />} iconPosition="start" label="Новое решение" />
          <Tab icon={<HistoryRoundedIcon />} iconPosition="start" label="История" />
          <Tab icon={<ScienceRoundedIcon />} iconPosition="start" label="Проверка модуля" />
        </Tabs>
      </Box>
      {tab === 0 && <Stack spacing={3}>
        <DecisionEditor value={form} onChange={changeForm} onValidate={() => void validate()}
          onEvaluate={() => void evaluate()} onReset={() => { setForm(demoRequest()); setValidation(null); setResult(null) }}
          busy={busy} validation={validation} />
        {result && submitted && <Box id="result"><ResultView request={submitted} result={result} runId={runId} /></Box>}
      </Stack>}
      {tab === 1 && <HistoryView />}
      {tab === 2 && <TestingView />}
      <Typography variant="caption" color="text.secondary" display="block" textAlign="center" mt={5}>
        Исследовательский прототип. Допустимость и безопасность маршрутов задаются внешней подсистемой.
      </Typography>
    </Container>
    <Snackbar open={Boolean(message)} autoHideDuration={4500} onClose={() => setMessage('')}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
      <Alert severity={message.includes('выполнен') ? 'success' : 'error'} onClose={() => setMessage('')}>{message}</Alert>
    </Snackbar>
  </Box>
}
