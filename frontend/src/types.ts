export type FuzzyValue = { low: number; mode: number; high: number }
export type Expert = { id: string; base_weight: number }
export type Alternative = { id: string; name: string; feasible: boolean }
export type Evaluation = { expert_id: string; alternative_id: string; value: FuzzyValue }
export type TrustRelation = { source_expert_id: string; target_expert_id: string; value: number }

export type DecisionRequest = {
  experts: Expert[]
  alternatives: Alternative[]
  evaluations: Evaluation[]
  trust_relations: TrustRelation[]
}

export type DecisionResult = {
  ranking: string[]
  alternative_scores: {
    alternative_id: string
    ranking_value: number
    rank: number
    close_to_previous: boolean
    value: FuzzyValue
  }[]
  expert_groups: { id: string; expert_ids: string[]; consensus: number; weight: number }[]
  expert_characteristics: {
    expert_id: string
    incoming_trust: number
    base_weight: number
    resulting_weight: number
    group_id: string
  }[]
  consensus: { integral: number; group: Record<string, number> }
  diagnostics: string[]
}

export type ValidationReport = {
  valid: boolean
  errors: { code: string; message: string; location: string }[]
  warnings: { code: string; message: string; location: string }[]
}

export type RunSummary = {
  id: string
  created_at: string
  expert_count: number
  alternative_count: number
  leader_id: string
  integral_consensus: number
}

export type RunDetail = { id: string; request: DecisionRequest; result: DecisionResult }

export type LeaderFrequencies = {
  cases: number
  changed: number
  leader_counts: Record<string, number>
}

export type RobustnessReport = {
  run_id: string
  engine_version: string
  saved_leader_id: string
  baseline_leader_id: string
  noise_seed: number
  max_score_shift: number
  noise: LeaderFrequencies
  expert_count: number
  omission: LeaderFrequencies
  omitted_experts: { expert_id: string; leader_id: string }[]
}

export type SuiteOutcome = {
  mode: 'dataset' | 'generated'
  checked: number
  passed: number
  failed: number
  results: { id: string; kind: string; passed: boolean; checks: string[]; error: string | null }[]
}
