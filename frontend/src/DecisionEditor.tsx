import { useState } from 'react'
import {
  Alert, Box, Button, Card, Checkbox, Chip, Divider, FormControlLabel, IconButton,
  MenuItem, Stack, Switch, Table, TableBody, TableCell, TableContainer, TableHead,
  TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import AddRoundedIcon from '@mui/icons-material/AddRounded'
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import FactCheckRoundedIcon from '@mui/icons-material/FactCheckRounded'
import RestartAltRoundedIcon from '@mui/icons-material/RestartAltRounded'
import type { DecisionRequest, FuzzyValue, ValidationReport } from './types'

type Props = {
  value: DecisionRequest
  onChange: (next: DecisionRequest) => void
  onValidate: () => void
  onEvaluate: () => void
  onReset: () => void
  busy: boolean
  validation: ValidationReport | null
}

const initialValue: FuzzyValue = { low: 0.5, mode: 0.5, high: 0.5 }
const bounded = (value: number) => Math.min(1, Math.max(0, Number.isFinite(value) ? value : 0))

export function DecisionEditor({ value, onChange, onValidate, onEvaluate, onReset, busy, validation }: Props) {
  const [fuzzyMode, setFuzzyMode] = useState(false)
  const nextId = (prefix: string, ids: string[]) => {
    let index = 1
    while (ids.includes(`${prefix}-${index}`)) index += 1
    return `${prefix}-${index}`
  }
  const addExpert = () => {
    const id = nextId('Эксперт', value.experts.map((item) => item.id))
    onChange({
      ...value,
      experts: [...value.experts, { id, base_weight: 1 }],
      evaluations: [
        ...value.evaluations,
        ...value.alternatives.map((alternative) => ({
          expert_id: id, alternative_id: alternative.id, value: { ...initialValue },
        })),
      ],
    })
  }
  const removeExpert = (id: string) => onChange({
    ...value,
    experts: value.experts.filter((item) => item.id !== id),
    evaluations: value.evaluations.filter((item) => item.expert_id !== id),
    trust_relations: value.trust_relations.filter(
      (item) => item.source_expert_id !== id && item.target_expert_id !== id,
    ),
  })
  const renameExpert = (oldId: string, id: string) => onChange({
    ...value,
    experts: value.experts.map((item) => item.id === oldId ? { ...item, id } : item),
    evaluations: value.evaluations.map((item) => item.expert_id === oldId ? { ...item, expert_id: id } : item),
    trust_relations: value.trust_relations.map((item) => ({
      ...item,
      source_expert_id: item.source_expert_id === oldId ? id : item.source_expert_id,
      target_expert_id: item.target_expert_id === oldId ? id : item.target_expert_id,
    })),
  })
  const addAlternative = () => {
    const id = nextId('route', value.alternatives.map((item) => item.id))
    onChange({
      ...value,
      alternatives: [...value.alternatives, { id, name: `Новый маршрут ${value.alternatives.length + 1}`, feasible: true }],
      evaluations: [
        ...value.evaluations,
        ...value.experts.map((expert) => ({
          expert_id: expert.id, alternative_id: id, value: { ...initialValue },
        })),
      ],
    })
  }
  const removeAlternative = (id: string) => onChange({
    ...value,
    alternatives: value.alternatives.filter((item) => item.id !== id),
    evaluations: value.evaluations.filter((item) => item.alternative_id !== id),
  })
  const renameAlternative = (oldId: string, id: string) => onChange({
    ...value,
    alternatives: value.alternatives.map((item) => item.id === oldId ? { ...item, id } : item),
    evaluations: value.evaluations.map((item) => item.alternative_id === oldId ? { ...item, alternative_id: id } : item),
  })
  const updateEvaluation = (expertId: string, alternativeId: string, part: keyof FuzzyValue, raw: number) => {
    const score = bounded(raw)
    onChange({
      ...value,
      evaluations: value.evaluations.map((item) => {
        if (item.expert_id !== expertId || item.alternative_id !== alternativeId) return item
        return {
          ...item,
          value: fuzzyMode ? { ...item.value, [part]: score } : { low: score, mode: score, high: score },
        }
      }),
    })
  }
  const addTrust = () => {
    if (value.experts.length < 2) return
    const source = value.experts[0].id
    const target = value.experts[1].id
    onChange({
      ...value,
      trust_relations: [...value.trust_relations, {
        source_expert_id: source, target_expert_id: target, value: 0.7,
      }],
    })
  }

  return <Stack spacing={3}>
    <Card className="section-card">
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'start', sm: 'center' }} gap={2}>
        <Box>
          <Typography variant="h6">Эксперты</Typography>
          <Typography color="text.secondary" variant="body2">Участники и их исходный вес</Typography>
        </Box>
        <Button startIcon={<AddRoundedIcon />} onClick={addExpert}>Добавить эксперта</Button>
      </Stack>
      <Stack spacing={1.5} mt={2}>
        {value.experts.map((expert, index) => <Stack key={index} direction="row" spacing={1.5} alignItems="center">
          <TextField size="small" label="Имя или ID" value={expert.id} fullWidth
            onChange={(event) => renameExpert(expert.id, event.target.value)} />
          <TextField size="small" label="Вес" type="number" value={expert.base_weight}
            slotProps={{ htmlInput: { min: 0.01, step: 0.1 } }} sx={{ width: 110, flexShrink: 0 }}
            onChange={(event) => onChange({ ...value, experts: value.experts.map((item, current) =>
              current === index ? { ...item, base_weight: Number(event.target.value) } : item) })} />
          <Tooltip title="Удалить эксперта"><span><IconButton color="error" disabled={value.experts.length === 1}
            onClick={() => removeExpert(expert.id)}><DeleteOutlineRoundedIcon /></IconButton></span></Tooltip>
        </Stack>)}
      </Stack>
    </Card>

    <Card className="section-card">
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'start', sm: 'center' }} gap={2}>
        <Box>
          <Typography variant="h6">Альтернативы</Typography>
          <Typography color="text.secondary" variant="body2">В ранжирование попадают только допустимые маршруты</Typography>
        </Box>
        <Button startIcon={<AddRoundedIcon />} onClick={addAlternative}>Добавить маршрут</Button>
      </Stack>
      <Stack spacing={1.5} mt={2}>
        {value.alternatives.map((alternative, index) => <Stack key={index} direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ xs: 'stretch', sm: 'center' }}>
          <TextField size="small" label="ID" value={alternative.id} sx={{ minWidth: 125 }}
            onChange={(event) => renameAlternative(alternative.id, event.target.value)} />
          <TextField size="small" label="Название маршрута" value={alternative.name} fullWidth
            onChange={(event) => onChange({ ...value, alternatives: value.alternatives.map((item, current) =>
              current === index ? { ...item, name: event.target.value } : item) })} />
          <FormControlLabel sx={{ flexShrink: 0 }} label="Допустим" control={<Checkbox checked={alternative.feasible}
            onChange={(event) => onChange({ ...value, alternatives: value.alternatives.map((item, current) =>
              current === index ? { ...item, feasible: event.target.checked } : item) })} />} />
          <Tooltip title="Удалить маршрут"><span><IconButton color="error" disabled={value.alternatives.length === 1}
            onClick={() => removeAlternative(alternative.id)}><DeleteOutlineRoundedIcon /></IconButton></span></Tooltip>
        </Stack>)}
      </Stack>
    </Card>

    <Card className="section-card">
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'start', sm: 'center' }} gap={2}>
        <Box>
          <Typography variant="h6">Оценки</Typography>
          <Typography color="text.secondary" variant="body2">Шкала от 0 до 1: чем выше оценка, тем предпочтительнее маршрут</Typography>
        </Box>
        <FormControlLabel label="Нечёткие интервалы" control={<Switch checked={fuzzyMode} onChange={(_, checked) => setFuzzyMode(checked)} />} />
      </Stack>
      <TableContainer className="scroll-x" sx={{ mt: 2 }}>
        <Table size="small">
          <TableHead><TableRow><TableCell>Эксперт</TableCell>{value.alternatives.map((alternative) =>
            <TableCell key={alternative.id}>{alternative.name}</TableCell>)}</TableRow></TableHead>
          <TableBody>{value.experts.map((expert) => <TableRow key={expert.id}>
            <TableCell sx={{ fontWeight: 650, whiteSpace: 'nowrap' }}>{expert.id}</TableCell>
            {value.alternatives.map((alternative) => {
              const evaluation = value.evaluations.find((item) => item.expert_id === expert.id && item.alternative_id === alternative.id)
              return <TableCell key={alternative.id}>
                <Stack direction="row" spacing={0.5} className={`score-cell ${fuzzyMode ? 'wide' : ''}`}>
                  {(fuzzyMode ? ['low', 'mode', 'high'] as const : ['mode'] as const).map((part) =>
                    <TextField key={part} size="small" type="number" label={fuzzyMode ? ({ low: 'Мин.', mode: 'Оценка', high: 'Макс.' }[part]) : undefined}
                      aria-label={`${expert.id}: ${alternative.name}: ${part}`}
                      value={evaluation?.value[part] ?? 0.5} slotProps={{ htmlInput: { min: 0, max: 1, step: 0.05 } }}
                      onChange={(event) => updateEvaluation(expert.id, alternative.id, part, Number(event.target.value))} />)}
                </Stack>
              </TableCell>
            })}
          </TableRow>)}</TableBody>
        </Table>
      </TableContainer>
      {fuzzyMode && <Alert severity="info" sx={{ mt: 2 }}>Для каждой оценки задайте минимум ≤ основная оценка ≤ максимум.</Alert>}
    </Card>

    <Card className="section-card">
      <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ xs: 'start', sm: 'center' }} gap={2}>
        <Box>
          <Typography variant="h6">Доверие между экспертами</Typography>
          <Typography color="text.secondary" variant="body2">Необязательно. Направление имеет значение.</Typography>
        </Box>
        <Button startIcon={<AddRoundedIcon />} disabled={value.experts.length < 2} onClick={addTrust}>Добавить связь</Button>
      </Stack>
      {value.trust_relations.length === 0 && <Alert severity="info" sx={{ mt: 2 }}>Связей нет. Расчёт использует исходные веса экспертов.</Alert>}
      <Stack spacing={1.5} mt={2}>
        {value.trust_relations.map((relation, index) => <Stack key={index} direction={{ xs: 'column', sm: 'row' }} spacing={1.5} alignItems={{ xs: 'stretch', sm: 'center' }}>
          <TextField select size="small" label="Кто доверяет" value={relation.source_expert_id} fullWidth
            onChange={(event) => onChange({ ...value, trust_relations: value.trust_relations.map((item, current) =>
              current === index ? { ...item, source_expert_id: event.target.value } : item) })}>
            {value.experts.map((expert) => <MenuItem key={expert.id} value={expert.id}>{expert.id}</MenuItem>)}
          </TextField>
          <Typography color="text.secondary" sx={{ alignSelf: 'center' }}>→</Typography>
          <TextField select size="small" label="Кому" value={relation.target_expert_id} fullWidth
            onChange={(event) => onChange({ ...value, trust_relations: value.trust_relations.map((item, current) =>
              current === index ? { ...item, target_expert_id: event.target.value } : item) })}>
            {value.experts.map((expert) => <MenuItem key={expert.id} value={expert.id}>{expert.id}</MenuItem>)}
          </TextField>
          <TextField size="small" label="Уровень" type="number" value={relation.value}
            slotProps={{ htmlInput: { min: 0, max: 1, step: 0.05 } }} sx={{ width: 110, flexShrink: 0 }}
            onChange={(event) => onChange({ ...value, trust_relations: value.trust_relations.map((item, current) =>
              current === index ? { ...item, value: bounded(Number(event.target.value)) } : item) })} />
          <IconButton color="error" aria-label="Удалить связь" onClick={() => onChange({ ...value,
            trust_relations: value.trust_relations.filter((_, current) => current !== index) })}><DeleteOutlineRoundedIcon /></IconButton>
        </Stack>)}
      </Stack>
    </Card>

    <Card className="section-card">
      <Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" alignItems={{ xs: 'stretch', md: 'center' }} gap={2}>
        <Stack direction="row" alignItems="center" spacing={1}>
          <Chip label={`${value.experts.length} экспертов`} />
          <Chip label={`${value.alternatives.length} маршрутов`} />
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <Button variant="text" startIcon={<RestartAltRoundedIcon />} onClick={onReset}>Вернуть пример</Button>
          <Button variant="outlined" startIcon={<FactCheckRoundedIcon />} disabled={busy} onClick={onValidate}>Проверить данные</Button>
          <Button variant="contained" startIcon={<PlayArrowRoundedIcon />} disabled={busy} onClick={onEvaluate}>Рассчитать решение</Button>
        </Stack>
      </Stack>
      {validation && <Box mt={2}><Divider sx={{ mb: 2 }} />
        <Alert severity={validation.valid ? 'success' : 'error'}>
          {validation.valid ? 'Данные готовы к расчёту' : `Найдены ошибки: ${validation.errors.length}`}
        </Alert>
        {[...validation.errors, ...validation.warnings].map((issue, index) => <Typography key={index} variant="body2" sx={{ mt: 1 }}>
          {issue.location}: {issue.message}
        </Typography>)}
      </Box>}
    </Card>
  </Stack>
}
