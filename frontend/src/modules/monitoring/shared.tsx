import type { ReactNode } from 'react'
import { Alert, Box, Chip, LinearProgress, Typography } from '@mui/material'
import type { Remote } from './hooks'
import type { Modality, ScenarioKind, ScenarioRun, SourceStatus, WaterAssessment } from './types'

export const scenarios: Record<ScenarioKind, string> = {
  fire: 'Пожар', flood: 'Наводнение', industrial: 'Промышленная авария', normal: 'Штатная работа',
}
export const modalities: Record<Modality, string> = {
  sensor: 'Датчик', geospatial: 'Геоданные', telemetry: 'Телеметрия', report: 'Сообщение',
}
export const parameters: Record<string, string> = {
  gas_concentration: 'Концентрация газа', smoke: 'Дым', speed: 'Скорость',
  temperature: 'Температура', water_level: 'Уровень воды',
}
export const waterStatuses: Record<WaterAssessment['status'], string> = {
  unconfirmed_high: 'Высокое показание, ожидает подтверждения',
  corroborated_high: 'Высокий уровень подтверждён независимым каналом',
  conflicting_readings: 'Независимые каналы расходятся',
  persistent_single_source: 'Высокое показание держится на одном датчике',
  isolated_possible_fault: 'Одиночный всплеск, возможен сбой датчика',
  outside_range: 'Показание вне диапазона измерения',
  ambiguous_timestamp: 'У датчика несколько отсчётов в один момент',
  context_limit: 'Высокое показание, превышен лимит контекста проверки',
}
export const runStatuses: Record<ScenarioRun['status'], string> = {
  scheduled: 'В очереди', running: 'Идёт воспроизведение', draining: 'Обработка событий',
  completed: 'Завершён', stopped: 'Остановлен',
}
const statuses: Record<SourceStatus, [string, 'success' | 'default' | 'warning' | 'error']> = {
  active: ['Активен', 'success'], inactive: ['Выключен', 'default'],
  degraded: ['Требует внимания', 'warning'], unavailable: ['Недоступен', 'error'],
}
export const num = (value: number | null | undefined, digits = 1) =>
  value === null || value === undefined ? '—' : new Intl.NumberFormat('ru-RU', { maximumFractionDigits: digits }).format(value)
export const date = (value: string | null | undefined) =>
  value ? new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'medium' }).format(new Date(value)) : '—'
export const time = (value: string) =>
  new Intl.DateTimeFormat('ru-RU', { hour: '2-digit', minute: '2-digit' }).format(new Date(value))
export const short = (id: string) => id.includes(':') ? id.slice(id.lastIndexOf(':') + 1) : id
export const unit = (name: string) => ({ degC: '°C', cm: 'см', m: 'м', 'm/s': 'м/с' }[name] ?? name)
export const errorText = (reason: unknown) => reason instanceof Error ? reason.message : 'Не удалось выполнить запрос'
export const runActive = (run: ScenarioRun) => ['scheduled', 'running', 'draining'].includes(run.status)

export function Status({ value }: { value: SourceStatus }) {
  const [label, color] = statuses[value]
  return <Chip size="small" color={color} variant="outlined" label={label} />
}
export function Pending<T>({ remote }: { remote: Remote<T> }) {
  return <>
    {remote.loading && <LinearProgress aria-label="Загрузка" />}
    {remote.error && <Alert severity={remote.data === undefined ? 'error' : 'warning'}>
      {remote.data === undefined ? remote.error : `Показан последний снимок. ${remote.error}`}
    </Alert>}
  </>
}
export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <Box className="monitor-empty">
    <Typography color="text.secondary">{children}</Typography>{action}
  </Box>
}
export function download(name: string, contents: string, type: string) {
  const url = URL.createObjectURL(new Blob([contents], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
