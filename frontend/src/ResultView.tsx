import {
  Alert, Box, Card, Chip, LinearProgress, Stack, Table, TableBody, TableCell,
  TableContainer, TableHead, TableRow, Typography,
} from '@mui/material'
import EmojiEventsRoundedIcon from '@mui/icons-material/EmojiEventsRounded'
import GroupsRoundedIcon from '@mui/icons-material/GroupsRounded'
import VerifiedRoundedIcon from '@mui/icons-material/VerifiedRounded'
import { RobustnessPanel } from './RobustnessPanel'
import type { DecisionRequest, DecisionResult } from './types'

type Props = { request: DecisionRequest; result: DecisionResult; runId?: string | null }

export function ResultView({ request, result, runId }: Props) {
  const names = Object.fromEntries(request.alternatives.map((item) => [item.id, item.name]))
  const scores = [...result.alternative_scores].sort((a, b) => a.rank - b.rank)
  const leader = scores[0]
  return <Stack spacing={3}>
    <Card className="section-card">
      <Stack direction="row" alignItems="center" spacing={2} mb={2}>
        <EmojiEventsRoundedIcon color="secondary" fontSize="large" />
        <Box>
          <Typography variant="overline" color="text.secondary">Предпочтительная альтернатива</Typography>
          <Typography variant="h5">{names[leader?.alternative_id] ?? leader?.alternative_id ?? 'Нет результата'}</Typography>
        </Box>
      </Stack>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <Box className="metric" flex={1}>
          <Typography variant="body2" color="text.secondary">Согласованность экспертов</Typography>
          <Typography variant="h5">{(result.consensus.integral * 100).toFixed(1)}%</Typography>
          <LinearProgress variant="determinate" value={result.consensus.integral * 100} sx={{ mt: 1.5, height: 8, borderRadius: 4 }} />
        </Box>
        <Box className="metric" flex={1}>
          <Typography variant="body2" color="text.secondary">Сформировано групп</Typography>
          <Typography variant="h5">{result.expert_groups.length}</Typography>
          <Stack direction="row" spacing={0.5} mt={1} flexWrap="wrap">
            {result.expert_groups.map((group) => <Chip key={group.id} size="small" label={`${group.id}: ${group.expert_ids.length}`} />)}
          </Stack>
        </Box>
      </Stack>
      {runId && <Typography variant="caption" color="text.secondary" display="block" mt={2}>Запуск сохранён: {runId}</Typography>}
    </Card>

    <Card className="section-card">
      <Stack direction="row" alignItems="center" spacing={1} mb={2}>
        <VerifiedRoundedIcon color="primary" />
        <Typography variant="h6">Ранжирование маршрутов</Typography>
      </Stack>
      <Stack spacing={1.5}>
        {scores.map((score) => <Box key={score.alternative_id} sx={{ p: 2, border: '1px solid #e7eeeb', borderRadius: 2 }}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1}>
            <Stack direction="row" alignItems="center" spacing={1.5}>
              <Chip label={`#${score.rank}`} color={score.rank === 1 ? 'primary' : 'default'} size="small" />
              <Typography fontWeight={650}>{names[score.alternative_id] ?? score.alternative_id}</Typography>
              {score.close_to_previous && <Chip size="small" color="warning" label="Близкий результат" />}
            </Stack>
            <Typography fontWeight={700}>{score.ranking_value.toFixed(3)}</Typography>
          </Stack>
          <LinearProgress variant="determinate" value={score.ranking_value * 100} sx={{ mt: 1.5, height: 7, borderRadius: 4 }} />
          <Typography variant="caption" color="text.secondary" display="block" mt={0.8}>
            Нечёткая оценка: {score.value.low.toFixed(3)} / {score.value.mode.toFixed(3)} / {score.value.high.toFixed(3)}
          </Typography>
        </Box>)}
      </Stack>
    </Card>

    {runId && scores.length > 1 && <RobustnessPanel key={runId} runId={runId} names={names} />}

    <Card className="section-card">
      <Stack direction="row" alignItems="center" spacing={1} mb={2}>
        <GroupsRoundedIcon color="primary" />
        <Typography variant="h6">Экспертные группы</Typography>
      </Stack>
      <TableContainer><Table size="small">
        <TableHead><TableRow><TableCell>Группа</TableCell><TableCell>Участники</TableCell><TableCell align="right">Вес</TableCell><TableCell align="right">Согласованность</TableCell></TableRow></TableHead>
        <TableBody>{result.expert_groups.map((group) => <TableRow key={group.id}>
          <TableCell>{group.id}</TableCell>
          <TableCell>{group.expert_ids.join(', ')}</TableCell>
          <TableCell align="right">{(group.weight * 100).toFixed(1)}%</TableCell>
          <TableCell align="right">{(group.consensus * 100).toFixed(1)}%</TableCell>
        </TableRow>)}</TableBody>
      </Table></TableContainer>
    </Card>
    {result.diagnostics.length > 0 && <Alert severity="info">{result.diagnostics.join(' · ')}</Alert>}
  </Stack>
}
