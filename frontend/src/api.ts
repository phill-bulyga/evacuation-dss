import type {
  DecisionRequest,
  DecisionResult,
  RobustnessReport,
  RunDetail,
  RunSummary,
  SuiteOutcome,
  ValidationReport,
} from './types'

async function request<T>(path: string, options?: RequestInit): Promise<{ data: T; response: Response }> {
  const response = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options?.headers },
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    const message = typeof detail === 'string'
      ? detail
      : Array.isArray(detail)
        ? detail.map((issue: { msg: string }) => issue.msg).join('; ')
        : `Ошибка сервера: ${response.status}`
    throw new Error(message)
  }
  return { data: data as T, response }
}

export const api = {
  validate: (payload: DecisionRequest) =>
    request<ValidationReport>('/api/v1/decision/validate', {
      method: 'POST', body: JSON.stringify(payload),
    }).then(({ data }) => data),
  evaluate: (payload: DecisionRequest) =>
    request<DecisionResult>('/api/v1/decision/evaluate', {
      method: 'POST', body: JSON.stringify(payload),
    }).then(({ data, response }) => ({ data, runId: response.headers.get('X-Decision-Run-Id') })),
  runs: () => request<{ items: RunSummary[]; total: number }>('/api/v1/decision/runs?limit=20')
    .then(({ data }) => data),
  run: (id: string) => request<RunDetail>(`/api/v1/decision/runs/${encodeURIComponent(id)}`)
    .then(({ data }) => data),
  robustness: (id: string) =>
    request<RobustnessReport>(`/api/v1/decision/runs/${encodeURIComponent(id)}/robustness`, {
      method: 'POST',
    }).then(({ data }) => data),
  testSuite: (payload: object) => request<SuiteOutcome>('/api/v1/decision/testing/run', {
    method: 'POST', body: JSON.stringify(payload),
  }).then(({ data }) => data),
}
