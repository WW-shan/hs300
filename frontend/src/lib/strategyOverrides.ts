import type { QueryClient } from '@tanstack/react-query'
import { api, type StrategyDetail } from './api'
import { invalidateScreenerResults, invalidateStrategyLibrary, notifyStrategyLibraryChanged } from './strategyLibrary'

/** 信号 id 归一 (与策略回测页一致): 裸名补 signal_ 前缀。 */
export const toSignalId = (sig: string) =>
  sig.startsWith('signal_') || sig.startsWith('csg_') ? sig : `signal_${sig}`

export function compositeChildren(detail: StrategyDetail) {
  if (detail.execution_backend !== 'composite') return undefined
  return detail.composite_children?.map(({ id, weight }) => ({ strategy_id: id, weight }))
}

/** 从策略详情构建默认 overrides (basic_filter / 信号 / 风控)。
 * 优化器与策略回测页共用, 保证优化的就是用户当前配置的策略。 */
export function buildDefaultOverrides(detail: StrategyDetail): Record<string, any> {
  const children = compositeChildren(detail)
  return {
    ...(children && { children }),
    basic_filter: { ...detail.basic_filter },
    entry_signals: detail.entry_signals.map(toSignalId),
    exit_signals: detail.exit_signals.map(toSignalId),
    scoring: { ...detail.scoring },
    scoring_directions: { ...(detail.scoring_directions ?? {}) },
    scoring_replace: true,
    // 叠加条件随策略配置带入: 回测 runner 只读请求 overrides, 不回退落盘配置,
    // 缺了这一项策略页配置的叠加条件会在回测侧静默失效。
    overlay_filter: detail.overlay_filter ?? [],
    stop_loss: detail.stop_loss,
    take_profit: detail.take_profit,
    hold_limit_up: detail.hold_limit_up ?? false,
    take_profit_mode: detail.take_profit_mode ?? 'intraday',
    trailing_stop: detail.trailing_stop,
    trailing_take_profit_activate: detail.trailing_take_profit_activate,
    trailing_take_profit_drawdown: detail.trailing_take_profit_drawdown,
    score_min: null,
    score_max: null,
    max_hold_days: detail.max_hold_days,
  }
}

/** PATCH 只合并顶层字段。应用前重新读取未扫描参数，避免覆盖任务期间的编辑。 */
export async function applyStrategyParams(
  target: StrategyDetail,
  params: Record<string, any>,
): Promise<void> {
  const detail = await api.strategyGet(target.id)
  if (detail.id !== target.id || Object.keys(params).some(id => !detail.params.some(p => p.id === id))) {
    throw new Error('策略参数已变更，请重新运行后再应用')
  }
  const merged: Record<string, any> = { ...(detail.params_defaults ?? {}) }
  detail.params.forEach(p => {
    if (!(p.id in merged)) merged[p.id] = p.default
  })
  Object.assign(merged, params)
  await api.strategyPatchConfig(detail.id, { params: merged })
}

/** 策略配置也决定筛选结果，含沪深300等按范围直接计算的批量查询。 */
export async function invalidateStrategyConfig(qc: QueryClient, refetchResults = true) {
  notifyStrategyLibraryChanged()
  await Promise.all([invalidateStrategyLibrary(qc, false), invalidateScreenerResults(qc, refetchResults)])
}
