import { useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { CheckCircle2 } from 'lucide-react'
import type { StrategyDetail, StrategyParamDef } from '@/lib/api'
import { applyStrategyParams, invalidateStrategyConfig } from '@/lib/strategyOverrides'
import { toast } from '@/components/Toast'
import { paramDisplayLabel, visibleParams } from '@/lib/strategyParams'
import { HS300FilterToggle } from '@/components/hs300/HS300FilterToggle'
import { isHs300Strategy, useHS300Current } from '@/lib/useHS300Universe'
import { StrategyPicker } from '@/components/StrategyPicker'

/** 参数扫描配置的共享逻辑与 UI — 优化器与 walk-forward 复用。 */

export const INPUT_CLS =
  'w-full px-2.5 py-1.5 rounded-input bg-surface border border-border text-xs focus:outline-none focus:border-accent'

// 可选优化目标 (对齐后端 VALID_OBJECTIVES) + 中文标签
export const OBJECTIVES: { id: string; label: string }[] = [
  { id: 'sortino', label: '索提诺比率' },
  { id: 'sharpe', label: '夏普比率' },
  { id: 'calmar', label: 'Calmar 比率' },
  { id: 'total_return', label: '总收益' },
  { id: 'annual_return', label: '年化收益' },
  { id: 'win_rate', label: '胜率' },
  { id: 'profit_factor', label: '盈亏比' },
  { id: 'max_drawdown', label: '最大回撤(越小越好)' },
  { id: 'mc_maxdd_p95', label: '蒙卡回撤P95(越小越好)' },
  { id: 'avg_holding_days', label: '平均持仓天数' },
]

// 稳健优化主目标白名单 (对齐后端 guards.PRIMARY_OBJECTIVES): 交易数少时会退化的
// 指标 (胜率/持仓天数) 只作展示列, 不得作稳健排名主目标。
export const PRIMARY_OBJECTIVES: { id: string; label: string }[] = OBJECTIVES.filter(
  o => !['win_rate', 'avg_holding_days'].includes(o.id),
)

export const GRID_MAX_COMBINATIONS = 2000

export interface Sweep {
  enabled: boolean
  min: string
  max: string
  step: string
}

function defaultSweep(p: StrategyParamDef): Sweep {
  return {
    enabled: false,
    min: String(p.min ?? p.default ?? 0),
    max: String(p.max ?? p.default ?? 1),
    step: String(p.step ?? (p.type === 'int' ? 1 : 0.01)),
  }
}

/** 与 Python round 对齐，半整数取最近的偶数。 */
function roundEven(value: number) {
  const floor = Math.floor(value)
  return value - floor === 0.5 && floor % 2 === 0 ? floor : Math.round(value)
}

/** 与后端 _axis 一致，步长不整除时停在上限内。密集整数网格去重后再计数。 */
function candidateCount(p: StrategyParamDef, s: Sweep): number {
  if (p.type === 'bool') return 2
  if (p.type === 'select') return new Set(p.options).size
  const lo = Number(s.min), hi = Number(s.max), step = Number(s.step)
  if (!(step > 0) || hi < lo) return 0
  const steps = Math.floor((hi - lo) / step + 1e-9)
  if (p.type === 'int' && step <= 1) {
    const last = Math.min(hi, lo + steps * step)
    const stride = step === 1 && lo - Math.floor(lo) === 0.5 ? 2 : 1
    return Math.floor((roundEven(last) - roundEven(lo)) / stride) + 1
  }
  return steps + 1
}

function sweepError(p: StrategyParamDef, s: Sweep): string | null {
  if (p.type === 'bool') return null
  if (p.type === 'select') return p.options?.length ? null : p.label + ' 没有可用选项'
  if ([s.min, s.max, s.step].some(v => !v.trim() || !Number.isFinite(Number(v)))) {
    return p.label + ' 的范围和步长必须为有效数字'
  }
  const lo = Number(s.min), hi = Number(s.max), step = Number(s.step)
  if (!(step > 0)) return `${p.label}: 步长必须为正`
  if (hi < lo) return `${p.label}: max < min`
  if (p.min != null && lo < p.min - 1e-9) return `${p.label}: min 小于允许下限 ${p.min}`
  if (p.max != null && hi > p.max + 1e-9) return `${p.label}: max 超出允许上限 ${p.max}`
  return null
}

/** 管理策略选择 + 各参数扫描配置, 派生组合数 / 校验 / param_grid。 */
export function useParamSweep(strategies: StrategyDetail[], onStrategyChange?: (id?: string) => void) {
  const [strategyId, setStrategyId] = useState<string>('')
  const [sweeps, setSweeps] = useState<Record<string, Sweep>>({})

  const selected = strategies.find(s => s.id === strategyId)
  const members = useHS300Current()
  const [manualScope, setManualScope] = useState<boolean | null>(null)
  const supportsHs300 = !!selected && selected.execution_backend !== 'minute_filter'
    && (!selected.asset_types?.length || selected.asset_types.includes('stock'))
  const hs300 = supportsHs300 && (manualScope ?? isHs300Strategy(selected))
  const scopeBlocked = hs300 && (members.isLoading || !!members.error || !members.count)
  const changeScope = (enabled: boolean) => {
    setManualScope(enabled)
    onStrategyChange?.()
  }

  // 级联隐藏参数不参与扫描: 扫描面板未扫描参数固定为默认值, 按默认值判定显隐
  const params = useMemo(
    () => visibleParams(selected?.params ?? [], selected?.params_defaults ?? {}),
    [selected],
  )

  const selectStrategy = (id: string) => {
    if (id === strategyId) return
    setStrategyId(id)
    setManualScope(null)
    onStrategyChange?.(id)
    const s = strategies.find(x => x.id === id)
    const init: Record<string, Sweep> = {}
    for (const p of s?.params ?? []) init[p.id] = defaultSweep(p)
    setSweeps(init)
  }

  const updateSweep = (pid: string, patch: Partial<Sweep>) =>
    setSweeps(prev => ({ ...prev, [pid]: { ...prev[pid], ...patch } }))

  const combos = useMemo(() => {
    const enabled = params.filter(p => sweeps[p.id]?.enabled)
    if (!enabled.length) return 0
    return enabled.reduce((acc, p) => acc * candidateCount(p, sweeps[p.id]), 1)
  }, [params, sweeps])

  // 空白输入在 Number 转换时会变成零，应在提交前提示。
  const gridError = useMemo(() => {
    for (const p of params) {
      if (!sweeps[p.id]?.enabled) continue
      const err = sweepError(p, sweeps[p.id])
      if (err) return err
    }
    return null
  }, [params, sweeps])

  const buildGrid = (): Record<string, any> => {
    const grid: Record<string, any> = {}
    for (const p of params) {
      const s = sweeps[p.id]
      if (!s?.enabled) continue
      if (p.type === 'bool') grid[p.id] = [true, false]
      else if (p.type === 'select') grid[p.id] = p.options ?? []
      else if (p.type === 'float' || p.type === 'int') grid[p.id] = { min: Number(s.min), max: Number(s.max), step: Number(s.step) }
      // string 等类型不支持范围展开, 跳过不可扫描参数
    }
    return grid
  }

  // 因级联规则 (visible_if) 在默认配置下隐藏、不参与扫描的参数, 供 UI 提示
  // (paramDisplayLabel: 平铺列表无组上下文, 短标签需带组名才可区分)
  const hiddenParamLabels = useMemo(
    () => (selected?.params ?? []).filter(p => !params.includes(p)).map(p => paramDisplayLabel(p)),
    [selected, params],
  )

  return {
    strategyId, selected, selectStrategy, params, sweeps, updateSweep, combos, gridError, buildGrid, hiddenParamLabels,
    members, supportsHs300, hs300, changeScope, scopeBlocked,
  }
}

/** 结果只应用到任务原策略。表单可能在任务完成前被重置，或已经显示另一条策略。 */
export function ApplySweepParams({ strategies, strategyId, params, source, label }: {
  strategies: StrategyDetail[]
  strategyId: string
  params: Record<string, any>
  source: string
  label: string
}) {
  const qc = useQueryClient()
  const [applying, setApplying] = useState(false)
  const target = strategies.find(s => s.id === strategyId)
  const apply = async () => {
    if (!target || applying) return
    if (!window.confirm(`将参数应用到策略「${target.name}」？\n${source}\n可在策略页查看或还原。`)) return
    setApplying(true)
    try {
      await applyStrategyParams(target, params)
      await invalidateStrategyConfig(qc)
      toast('已应用到策略配置 (策略页可还原)', 'success')
    } catch (e) {
      toast(`应用失败 · ${String((e as Error)?.message || e)}`, 'error')
    } finally {
      setApplying(false)
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-[11px] text-secondary">
      <span>{target ? '目标策略 · ' + target.name : '原策略不可用 · ' + (strategyId || '缺少策略标识')}</span>
      <button
        onClick={apply}
        disabled={applying || !target}
        className="shrink-0 inline-flex items-center gap-1.5 rounded-btn bg-accent px-3 py-1.5 font-medium text-white hover:opacity-90 disabled:opacity-40"
      >
        <CheckCircle2 className="h-3.5 w-3.5" /> {applying ? '应用中…' : label}
      </button>
    </div>
  )
}

export function SweepUniverse({ sweep, disabled }: { sweep: ReturnType<typeof useParamSweep>; disabled?: boolean }) {
  if (!sweep.supportsHs300) return null
  const { members } = sweep
  return (
    <HS300FilterToggle className="mt-2" enabled={sweep.hs300} onChange={sweep.changeScope} disabled={disabled}
      memberCount={members.count} asOf={members.asOf} source={members.source} isLoading={members.isLoading}
      error={members.error?.message} onRefresh={members.refresh} isRefreshing={members.isRefreshing} />
  )
}

/** 策略选择器（搜索 + 分组弹窗）。 */
export function StrategySelect({ strategies, value, onChange }: {
  strategies: StrategyDetail[]
  value: string
  onChange: (id: string) => void
}) {
  return (
    <StrategyPicker
      strategies={strategies}
      value={value}
      onChange={onChange}
      variant="input"
      placeholder="选择策略…"
      ariaLabel="选择策略"
    />
  )
}

/** 可扫参数列表 (勾选 + min/max/step)。 */
export function SweepParamList({ params, sweeps, updateSweep, hiddenLabels = [] }: {
  params: StrategyParamDef[]
  sweeps: Record<string, Sweep>
  updateSweep: (pid: string, patch: Partial<Sweep>) => void
  /** 因级联规则 (visible_if) 在默认配置下隐藏的参数标签, 仅作提示 */
  hiddenLabels?: string[]
}) {
  if (!params.length) return null
  return (
    <div>
      <div className="mb-1.5 text-xs font-medium text-secondary">扫描参数 (勾选后设范围)</div>
      {hiddenLabels.length > 0 && (
        <div className="mb-1.5 text-[11px] text-muted">
          {hiddenLabels.length} 个参数因级联规则在默认配置下隐藏，不参与扫描：{hiddenLabels.join('、')}
        </div>
      )}
      <div className="space-y-2">
        {params.map(p => {
          const s = sweeps[p.id] ?? defaultSweep(p)
          const numeric = p.type === 'float' || p.type === 'int'
          const sweepable = numeric || p.type === 'bool' || p.type === 'select'
          if (!sweepable) {
            return (
              <div key={p.id} className="rounded-input border border-border/60 p-2">
                <div className="flex items-center gap-2 text-xs">
                  <span className="font-medium text-muted">{p.label}</span>
                  <span className="text-muted">({p.type})</span>
                  <span className="text-[11px] text-muted">文本参数不可扫描</span>
                </div>
              </div>
            )
          }
          return (
            <div key={p.id} className="rounded-input border border-border/60 p-2">
              <label className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={s.enabled} onChange={e => updateSweep(p.id, { enabled: e.target.checked })} />
                <span className="font-medium text-foreground">{paramDisplayLabel(p)}</span>
                <span className="text-secondary">({p.type})</span>
              </label>
              {s.enabled && numeric && (
                <div className="mt-2 grid grid-cols-3 gap-1.5">
                  <input type="number" value={s.min} onChange={e => updateSweep(p.id, { min: e.target.value })} placeholder="min" className={INPUT_CLS} />
                  <input type="number" value={s.max} onChange={e => updateSweep(p.id, { max: e.target.value })} placeholder="max" className={INPUT_CLS} />
                  <input type="number" value={s.step} onChange={e => updateSweep(p.id, { step: e.target.value })} placeholder="step" className={INPUT_CLS} />
                </div>
              )}
              {s.enabled && !numeric && (
                <div className="mt-1 text-[11px] text-secondary">
                  {p.type === 'bool' ? '扫描 [是 / 否]' : `扫描全部选项 (${p.options?.length ?? 0})`}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

/** 组合数 / 校验提示 (含上限与网格错误告警)。 */
export function CombosHint({ show, combos, gridError }: { show: boolean; combos: number; gridError?: string | null }) {
  if (!show) return null
  const bad = combos > GRID_MAX_COMBINATIONS || !!gridError
  return (
    <div className={`text-xs ${bad ? 'text-red-400' : 'text-secondary'}`}>
      {gridError
        ? gridError
        : combos === 0
          ? '请至少勾选一个参数'
          : `共 ${combos} 组参数组合${combos > GRID_MAX_COMBINATIONS ? ` — 超过上限 ${GRID_MAX_COMBINATIONS}, 请增大 step 或缩小范围` : ''}`}
    </div>
  )
}
