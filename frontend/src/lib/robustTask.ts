import { createOptimizationTask } from './optimizationTask'

/**
 * 稳健优化任务管理 (SSE + 重连 + 跨设备接回)。镜像 optimizerTask, 端点为
 * /optimize-robust/stream, 结果为 K 段稳健分排名 (设计: docs/robust-optimizer-plan.md)。
 */

export interface RobustProgress {
  type: string   // robust_optimizer_prepare | robust_optimizer_progress | robust_optimizer_stage2
  done: number
  total: number
  best_score?: number | null
  prepare_ms?: number
}

export interface RobustSegmentStat {
  start: string
  end: string
  objective_raw: number | null
  n_trades: number | null
  total_return?: number | null
  sharpe?: number | null
  max_drawdown?: number | null
}

export interface RobustResultRow {
  params: Record<string, any>
  rank: number
  score: number | null
  median: number | null
  worst: number | null
  spread: number | null
  oos_values: (number | null)[]
  segments: RobustSegmentStat[]
  trades_total: number | null
  disqualified?: boolean
  disqualify_reason?: string | null
  error?: string | null
  /** 阶段二全窗 IS 细化 (仅 Top-N 行有) */
  is_full?: { objective_raw?: number | null; score_norm?: number | null; n_trades?: number | null; total_return?: number | null; error?: string }
  degradation?: number
  degradation_pct?: number | null
}

export interface RobustConvergence {
  label: 'unanimous' | 'majority' | 'scattered' | 'no_data'
  champions: { segment: number; params: Record<string, any>; objective_raw: number }[]
  max_count: number
  k: number
}

export interface RobustPlateau {
  label: 'plateau' | 'slope' | 'peak' | 'isolated'
  ratio: number | null
  tolerance: number | null
  n_valid: number
  neighbors: { params: Record<string, any>; score: number | null; decay?: number; disqualified?: boolean; error?: string | null }[]
}

export interface RobustResult {
  resolved_symbols?: string[]
  objective: string
  direction: string
  k_segments: number
  windows: { start: string; end: string }[]
  n_combinations: number
  n_completed: number
  min_trades_total: number
  best_params: Record<string, any> | null
  best_score: number | null
  convergence: RobustConvergence
  plateau: RobustPlateau | null
  stage2: { top_n: number; evaluated: number }
  cancelled: boolean
  elapsed_ms: number
  results: RobustResultRow[]
}

export interface RobustTask {
  id: number
  strategyId: string
  isPending: boolean
  result: RobustResult | null
  progress: RobustProgress | null
  error: string | null
  reconnecting?: boolean
}

export interface StartRobustParams {
  strategy_id: string
  param_grid: Record<string, any>
  objective: string
  direction?: string
  k_segments?: number
  min_trades_total?: number
  stage2_top_n?: number
  max_workers?: number
  matrix_cache_max_mb?: number
  params?: Record<string, any> | null
  overrides?: Record<string, any> | null
  symbols?: string[] | null
  hs300?: boolean
  max_new_positions_per_day?: number
  start?: string | null
  end?: string | null
  matching?: string
  fees_pct?: number
  commission_pct?: number
  stamp_tax_pct?: number
  slippage_bps?: number
  max_positions?: number
  max_exposure_pct?: number
  initial_capital?: number
  position_sizing?: string
  mode?: 'position' | 'full'
  holding_days?: number
}

const task = createOptimizationTask<RobustProgress, RobustResult>(
  'robust_optimizer', '/api/backtest/optimize-robust', '稳健优化出错',
)

export function startRobust(params: StartRobustParams): void {
  task.start({
    strategy_id: params.strategy_id,
    param_grid: JSON.stringify(params.param_grid),
    objective: params.objective,
    direction: params.direction,
    k_segments: params.k_segments,
    min_trades_total: params.min_trades_total,
    stage2_top_n: params.stage2_top_n,
    max_workers: params.max_workers,
    matrix_cache_max_mb: params.matrix_cache_max_mb,
    params: params.params ? JSON.stringify(params.params) : undefined,
    overrides: params.overrides ? JSON.stringify(params.overrides) : undefined,
    symbols: params.symbols?.join(','),
    hs300: params.hs300 || undefined,
    max_new_positions_per_day: params.max_new_positions_per_day,
    start: params.start ?? undefined,
    end: params.end ?? undefined,
    matching: params.matching,
    fees_pct: params.fees_pct,
    commission_pct: params.commission_pct,
    stamp_tax_pct: params.stamp_tax_pct,
    slippage_bps: params.slippage_bps,
    max_positions: params.max_positions,
    max_exposure_pct: params.max_exposure_pct,
    initial_capital: params.initial_capital,
    position_sizing: params.position_sizing,
    mode: params.mode,
    holding_days: params.holding_days,
  })
}

export const stopRobust = task.stop
export const clearRobust = task.clear
export const tryReconnectRobust = task.reconnect

export function useRobustTask(): RobustTask | null {
  return task.useTask()
}
