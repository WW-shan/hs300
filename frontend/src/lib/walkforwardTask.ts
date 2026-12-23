import { createOptimizationTask } from './optimizationTask'

/** Walk-forward 任务管理 (SSE + job_key 回吐 + 重连)。与 robustTask 同构。 */

export interface WFProgress {
  type: string
  done: number
  total: number
  fold: number
}

export interface WFFold {
  index: number
  train_start: string
  train_end: string
  test_start: string
  test_end: string
  oos_end?: string
  best_params: Record<string, any> | null
  is_score: number | null
  oos_objective: number | null
  oos_degraded: boolean | null
  oos_stats: Record<string, any>
}

export interface WFSummary {
  n_folds: number
  compounded_oos_return: number | null
  compounding_warning?: string | null
  avg_is_objective: number | null
  avg_oos_objective: number | null
  degradation: number | null
  consistency: number
  oos_equity_curve: { fold: number; date: string; value: number }[]
}

export interface WalkForwardResult {
  resolved_symbols?: string[]
  objective: string
  direction: string
  n_folds: number
  n_skipped: number
  n_planned_folds: number
  folds: WFFold[]
  skipped: { index: number; test_start: string; test_end: string; reason: string }[]
  summary: WFSummary
  elapsed_ms: number
}

export interface WalkForwardTask {
  id: number
  strategyId: string
  isPending: boolean
  result: WalkForwardResult | null
  progress: WFProgress | null
  error: string | null
  reconnecting?: boolean
}

export interface StartWalkForwardParams {
  strategy_id: string
  param_grid: Record<string, any>
  objective: string
  train_days: number
  test_days: number
  step_days: number
  params?: Record<string, any> | null       // 未扫描参数固定为用户当前值
  overrides?: Record<string, any> | null     // 策略当前的 basic_filter/信号/风控覆盖
  symbols?: string[] | null
  hs300?: boolean
  max_positions?: number
  stamp_tax_pct?: number
  max_new_positions_per_day?: number
  start?: string | null
  end?: string | null
  mode?: 'position' | 'full'
}

const task = createOptimizationTask<WFProgress, WalkForwardResult>(
  'walkforward', '/api/backtest/walkforward', 'walk-forward 出错',
)

export function startWalkForward(params: StartWalkForwardParams): void {
  task.start({
    strategy_id: params.strategy_id,
    param_grid: JSON.stringify(params.param_grid),
    objective: params.objective,
    train_days: params.train_days,
    test_days: params.test_days,
    step_days: params.step_days,
    params: params.params ? JSON.stringify(params.params) : undefined,
    overrides: params.overrides ? JSON.stringify(params.overrides) : undefined,
    symbols: params.symbols?.join(','),
    hs300: params.hs300 || undefined,
    max_positions: params.max_positions,
    stamp_tax_pct: params.stamp_tax_pct,
    max_new_positions_per_day: params.max_new_positions_per_day,
    start: params.start ?? undefined,
    end: params.end ?? undefined,
    mode: params.mode,
  })
}

export const stopWalkForward = task.stop
export const clearWalkForward = task.clear
export const tryReconnectWalkForward = task.reconnect

export function useWalkForwardTask(): WalkForwardTask | null {
  return task.useTask()
}
