import type { DecisionRequest, FuzzyValue } from './types'

const fuzzy = (score: number): FuzzyValue => ({
  low: Math.max(0, score - 0.08),
  mode: score,
  high: Math.min(1, score + 0.08),
})

export function demoRequest(): DecisionRequest {
  const experts = [
    { id: 'Эксперт 1', base_weight: 1 },
    { id: 'Эксперт 2', base_weight: 1 },
    { id: 'Эксперт 3', base_weight: 1 },
  ]
  const alternatives = [
    { id: 'route-a', name: 'Маршрут через центр', feasible: true },
    { id: 'route-b', name: 'Объездной маршрут', feasible: true },
    { id: 'route-c', name: 'Резервный маршрут', feasible: true },
  ]
  const scores = [
    [0.85, 0.62, 0.4],
    [0.78, 0.7, 0.46],
    [0.7, 0.8, 0.5],
  ]
  return {
    experts,
    alternatives,
    evaluations: experts.flatMap((expert, expertIndex) =>
      alternatives.map((alternative, alternativeIndex) => ({
        expert_id: expert.id,
        alternative_id: alternative.id,
        value: fuzzy(scores[expertIndex][alternativeIndex]),
      })),
    ),
    trust_relations: [
      { source_expert_id: 'Эксперт 1', target_expert_id: 'Эксперт 2', value: 0.8 },
      { source_expert_id: 'Эксперт 2', target_expert_id: 'Эксперт 3', value: 0.65 },
      { source_expert_id: 'Эксперт 3', target_expert_id: 'Эксперт 1', value: 0.7 },
    ],
  }
}
