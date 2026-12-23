import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { DailyResultStaleNotice } from '@/components/data/DailyDataHealthNotice'
import { motion } from 'framer-motion'
import { Play, BarChart3, BookmarkPlus, Clock } from 'lucide-react'
import { api, type FactorColumn, type GroupStat } from '@/lib/api'
import { fmtPct, priceColorClass } from '@/lib/format'
import { EmptyState } from '@/components/EmptyState'
import { DatePicker } from '@/components/DatePicker'
import { toast } from '@/components/Toast'
import { QK } from '@/lib/queryKeys'
import { useHS300Current, isHs300Factor } from '@/lib/useHS300Universe'
import { HS300FilterToggle } from '@/components/hs300/HS300FilterToggle'
import { selectableDefinitions, definitionOptionLabel } from '@/lib/definitionOptions'
import { FactorICChart } from './charts/FactorICChart'
import { FactorGroupNavChart } from './charts/FactorGroupNavChart'
import { HS300ResultScope } from './HS300ResultScope'
import { factorResultCandidate } from './researchCandidates'
import { scaleRate, tradingCostProblem } from './backtestInputs'
import { cnToday, klineDateRange } from '@/lib/kline'

export type FactorRunOptions = Omit<Parameters<typeof api.factorRun>[0], 'factor_name'>
export function rebalanceLabel(value: unknown) {
  return value === 'daily' ? '日度调仓' : value === 'weekly' ? '周度调仓' : value === 'monthly' ? '月度调仓' : '调仓频率未记录'
}

/** 只有真正留空才使用默认范围。输入分隔符或空交集时，禁止扩大成整个市场。 */
export function factorPool(text: string | null, hs300: boolean, members: string[]) {
  const symbols = text === null ? [] : text ? [...new Set(text.split(/[,，;；、\s]+/).filter(Boolean))] : null
  const hint = hs300 ? '留空使用沪深300当前成分' : '留空使用全市场'
  const error = symbols && !symbols.length ? '未识别到标的，请填写代码或清空输入框'
    : hs300 && members.length && symbols && !symbols.some(s => members.includes(s))
      ? '指定股票池与当前沪深300无交集' : null
  return { symbols, hint, error }
}

const INPUT_CLS = `w-full px-2.5 py-1.5 rounded-input bg-surface border border-border text-xs
  focus:outline-none focus:border-accent transition-colors duration-150 ease-smooth`

function StatCard({ label, value, highlight }: {
  label: string
  value: string | null | undefined
  highlight?: 'bull' | 'bear' | 'neutral'
}) {
  const colorCls = highlight === 'bull'
    ? 'text-bull' : highlight === 'bear' ? 'text-bear' : ''
  return (
    <div>
      <div className="text-[11px] text-muted">{label}</div>
      <div className={`mt-1 text-lg font-mono font-semibold tracking-tight num ${colorCls}`}>
        {value ?? '—'}
      </div>
    </div>
  )
}

function LoadingPanel({ symbolsText }: { symbolsText: string }) {
  return (
    <div className="space-y-4">
      <div className="rounded-card border border-accent/25 bg-accent/[0.04] p-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-sm font-medium text-foreground">正在计算因子分析</div>
            <div className="mt-1 text-xs text-muted">{symbolsText} · 完成后会一次性刷新 IC、分层收益和净值曲线。</div>
          </div>
          <div className="h-8 w-8 rounded-full border-2 border-accent/25 border-t-accent animate-spin" />
        </div>
        <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-base">
          <div className="h-full w-1/2 rounded-full bg-accent/70 animate-pulse" />
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {['读取因子', '计算 IC', '分层回测', '汇总指标'].map(item => (
          <div key={item} className="rounded-btn border border-border bg-surface p-3">
            <div className="h-2 w-10 rounded bg-accent/30 animate-pulse" />
            <div className="mt-3 text-xs text-secondary">{item}</div>
          </div>
        ))}
      </div>

      <div className="rounded-card border border-border bg-surface p-4">
        <div className="flex items-center justify-between">
          <div className="text-xs font-medium text-secondary">分层净值预览</div>
          <div className="text-[11px] text-muted">等待后端返回完整结果</div>
        </div>
        <div className="mt-4 h-[260px] rounded-btn border border-border bg-base/60 p-4">
          <div className="flex h-full items-end gap-2 opacity-70">
            {[46, 38, 54, 50, 64, 58, 74, 68, 84, 78, 90, 86].map((h, i) => (
              <div key={i} className="flex-1 rounded-t bg-accent/20 animate-pulse" style={{ height: `${h}%` }} />
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

type FactorBacktestProps = {
  initialFactorName?: string
  initialConfig?: FactorRunOptions
  autoRun?: boolean
}

export function FactorBacktest(props: FactorBacktestProps) {
  return <FactorBacktestForm key={JSON.stringify([props.initialFactorName, props.initialConfig])} {...props} />
}

function FactorBacktestForm({ initialFactorName = 'momentum_20d', initialConfig, autoRun = false }: FactorBacktestProps) {
  const queryClient = useQueryClient()
  const [factorName, setFactorName] = useState(initialFactorName)
  // null 表示历史结果显式记录了空池，只有用户主动清空输入框才允许使用默认池。
  const [symbols, setSymbols] = useState(() => initialConfig?.symbols == null ? '' : initialConfig.symbols.join(',') || null)
  const [assetType, setAssetType] = useState<'stock' | 'etf'>(initialConfig?.asset_type === 'etf' ? 'etf' : 'stock')
  const columns = useQuery({
    queryKey: QK.factorColumns,
    queryFn: api.factorColumns,
  })

  // HS300 动态筛选: 后端按官方当前名单过滤, symbols 只代表用户自选池。
  // 选中沪深300专属因子 (ext_alt_hs300_* 或 HS300核心研究 分组) 时自动开启, 同时保留手动取消与切回普通因子自动复位。
  const initialFactorCol = columns.data?.columns.find(c => c.id === initialFactorName)
  const initialHs300 = initialConfig?.hs300 ?? isHs300Factor(initialFactorName, initialFactorCol)
  const [hs300Enabled, setHs300Enabled] = useState(initialHs300)
  const hs300AutoEnabledRef = useRef(initialHs300 && !initialConfig)
  const hs300ManualTouchedRef = useRef(initialConfig?.hs300 != null)
  const hs300 = useHS300Current()
  const today = cnToday()
  const monthsAgo = (months: number) => klineDateRange(months, today).start
  const [start, setStart] = useState(initialConfig?.start === null ? '' : initialConfig?.start ?? monthsAgo(3))
  const [end, setEnd] = useState(initialConfig?.end ?? today)
  const hs300Active = hs300Enabled && assetType === 'stock'
  const hs300Blocked = hs300Active && (hs300.isLoading || !!hs300.error || hs300.count === 0)

  const pool = factorPool(symbols, hs300Active, hs300.symbols)

  // 用户已改选因子或资产后，不再自动执行原报告的检验。
  const autoRunRef = useRef(false)
  const handleFactorChange = (nextFactor: string) => {
    autoRunRef.current = true
    if (nextFactor !== factorName) resetCosts()
    setFactorName(nextFactor)
    hs300ManualTouchedRef.current = false
    if (assetType !== 'stock') return
    const nextCol = columns.data?.columns.find(c => c.id === nextFactor)
    if (isHs300Factor(nextFactor, nextCol)) {
      hs300AutoEnabledRef.current = true
      setHs300Enabled(true)
    } else if (hs300AutoEnabledRef.current) {
      hs300AutoEnabledRef.current = false
      setHs300Enabled(false)
    }
  }

  const handleHs300Toggle = (next: boolean) => {
    hs300ManualTouchedRef.current = true
    hs300AutoEnabledRef.current = false
    setHs300Enabled(next)
  }

  // 初始挂载或列目录异步返回后, 若当前因子属于 HS300核心研究 分组且用户尚未手动改动开关, 自动开启 HS300 过滤
  useEffect(() => {
    if (assetType !== 'stock' || hs300ManualTouchedRef.current || !columns.data) return
    const col = columns.data.columns.find(c => c.id === factorName)
    if (isHs300Factor(factorName, col)) {
      if (!hs300Enabled) {
        hs300AutoEnabledRef.current = true
        setHs300Enabled(true)
      }
    } else if (hs300AutoEnabledRef.current && hs300Enabled) {
      hs300AutoEnabledRef.current = false
      setHs300Enabled(false)
    }
  }, [assetType, columns.data, factorName, hs300Enabled])

  const [nGroups, setNGroups] = useState(initialConfig?.n_groups ?? 5)
  const [weight, setWeight] = useState(initialConfig?.weight ?? 'equal')
  const [rebalance, setRebalance] = useState(initialConfig?.rebalance ?? 'daily')
  const initialRate = initialConfig?.commission_pct ?? initialConfig?.fees_pct ?? 0.0002
  const [fees, setFees] = useState(String(scaleRate(initialRate, 4)))
  const [slippage, setSlippage] = useState(String(initialConfig?.slippage_bps ?? 5))
  // 旧报告可能分别记录了基础费率、佣金和印花税，重放时保留原始拆分。
  const [costSplit, setCostSplit] = useState(() => initialConfig && ({
    fees: initialConfig.fees_pct, commission: initialConfig.commission_pct, stamp: initialConfig.stamp_tax_pct,
  }))
  const resetCosts = () => {
    setCostSplit(undefined)
    setFees('2')
    setSlippage('5')
  }
  const run = useMutation({ mutationFn: api.factorRun })
  const result = run.data

  // 按 group 分类的因子
  const factorGroups = useMemo(() => {
    const cols = selectableDefinitions(columns.data?.columns ?? [], [factorName])
    const groups: Record<string, FactorColumn[]> = {}
    for (const c of cols) {
      ;(groups[c.group] ??= []).push(c)
    }
    return groups
  }, [columns.data, factorName])

  // 仅靠分组识别的沪深300因子，目录或默认范围未就绪时不能按全市场提交。
  const selectedFactor = columns.data?.columns.find(c => c.id === factorName)
  const scopePending = assetType === 'stock' && !hs300ManualTouchedRef.current
    && isHs300Factor(factorName, selectedFactor) && !hs300Enabled
  const factorReady = columns.isSuccess && !!selectedFactor && !scopePending

  const resultFactorLabel = useMemo(() => {
    const resultFactorName = String(result?.config.factor_name ?? factorName)
    return columns.data?.columns.find(c => c.id === resultFactorName)?.label ?? resultFactorName
  }, [columns.data, factorName, result])

  const feeRate = scaleRate(fees, -4)
  const inputProblem = start && end && start > end ? '开始日期不能晚于结束日期' : tradingCostProblem(fees, slippage)
  const request = {
    factor_name: factorName, asset_type: assetType, symbols: pool.symbols,
    start: start || null, end: end || undefined, n_groups: nGroups, rebalance, weight,
    fees_pct: costSplit?.commission == null ? feeRate : costSplit.fees,
    commission_pct: costSplit?.commission ?? null,
    stamp_tax_pct: assetType === 'etf' ? 0 : costSplit?.stamp ?? null,
    slippage_bps: Number(slippage), hs300: hs300Active,
  }
  const changed = !!result && JSON.stringify(request) !== JSON.stringify(run.variables)

  // 详情面板等嵌入场景: 待因子分组与 HS300 名单就绪后自动运行一次 (默认手动, 页面行为不变)
  useEffect(() => {
    if (!autoRun || autoRunRef.current || !factorReady || hs300Blocked) return
    autoRunRef.current = true
    if (!pool.error && !inputProblem) run.mutate(request)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoRun, factorReady, hs300Blocked])

  const saveCandidate = useMutation({
    mutationFn: () => {
      if (!result) throw new Error('暂无因子结果')
      return api.researchCandidateCreate(factorResultCandidate(result, resultFactorLabel))
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: QK.researchCandidates })
      toast('已保存到候选方案', 'success')
    },
    onError: error => toast(`保存失败 · ${String((error as Error).message || error)}`, 'error'),
  })

  const applyRange = (months: number) => {
    const range = klineDateRange(months)
    setStart(range.start)
    setEnd(range.end)
  }

  const applyAllRange = () => {
    setStart('')
    setEnd(cnToday())
  }

  const rangeKey = end === today && start === monthsAgo(3)
    ? '3m'
    : end === today && start === monthsAgo(6)
      ? '6m'
      : end === today && start === monthsAgo(12)
        ? '1y'
        : end === today && start === ''
          ? 'all'
          : 'custom'
  const rangeTitle = rangeKey === '3m'
    ? '近 3 个月'
    : rangeKey === '6m'
      ? '近 6 个月'
      : rangeKey === '1y'
        ? '近 1 年'
        : rangeKey === 'all'
          ? '全部历史'
          : '自定义区间'
  const rangeButtonCls = (key: string) => `rounded-btn px-2 py-1 text-[11px] font-medium transition-colors ${rangeKey === key
    ? 'bg-accent/15 text-accent'
    : 'text-muted hover:bg-elevated/70 hover:text-secondary'
  }`

  return (
    <div className="min-h-0 xl:h-full xl:overflow-hidden rounded-card border border-border bg-surface/80 grid grid-cols-1 xl:grid-cols-[18rem_minmax(0,1fr)]">
      {/* 配置面板 */}
      <section className="space-y-3 border-b xl:border-b-0 xl:border-r border-border bg-base/25 px-3 py-3 xl:overflow-y-auto">
        <div className="border-b border-border/70 pb-2">
          <div className="text-xs font-semibold text-foreground">因子配置</div>
          <div className="mt-0.5 text-[10px] leading-4 text-muted">选择因子、区间和分组方式。默认最近 3 个月。</div>
        </div>

        <div>
          <label className="text-xs font-medium text-secondary block mb-1.5">因子</label>
          <select
            value={factorName}
            onChange={e => handleFactorChange(e.target.value)}
            className={INPUT_CLS}
          >
            {!selectedFactor && <option value={factorName} disabled>{factorName}</option>}
            {Object.entries(factorGroups).map(([group, cols]) => (
              <optgroup key={group} label={group}>
                {cols.map(c => (
                  <option key={c.id} value={c.id}>{definitionOptionLabel(c)}</option>
                ))}
              </optgroup>
            ))}
          </select>
          {columns.isError ? (
            <p role="alert" className="mt-1 text-xs text-danger">
              因子目录加载失败，<button type="button" className="underline" onClick={() => void columns.refetch()}>重试加载因子目录</button>
            </p>
          ) : columns.isSuccess && !selectedFactor ? (
            <p role="alert" className="mt-1 text-xs text-danger">当前因子不可用，请重新选择</p>
          ) : selectedFactor?.desc && (
            <p className="mt-1 text-[11px] text-muted">{selectedFactor.desc}</p>
          )}
        </div>

        <div>
          <label className="text-xs font-medium text-secondary block mb-1.5">资产类型</label>
          <div className="inline-flex h-8 rounded-btn border border-border overflow-hidden mb-2">
            {(['stock', 'etf'] as const).map(t => (
              <button
                key={t}
                type="button"
                onClick={() => {
                  if (assetType === t) return
                  autoRunRef.current = true
                  resetCosts()
                  setAssetType(t)
                  setSymbols('')
                  hs300AutoEnabledRef.current = false
                  hs300ManualTouchedRef.current = false
                  setHs300Enabled(false)
                }}
                className={`h-full px-3 text-xs font-medium transition-colors cursor-pointer
                  ${assetType === t ? 'bg-accent/10 text-accent' : 'text-muted hover:text-foreground'}`}
              >
                {t === 'stock' ? '股票' : 'ETF'}
              </button>
            ))}
          </div>
          <label className="text-xs font-medium text-secondary block mb-1.5">
            标的(逗号分隔，{pool.hint}{assetType === 'etf' ? ' ETF' : ''})
          </label>
          <input
            type="text"
            value={symbols ?? ''}
            onChange={e => setSymbols(e.target.value)}
            placeholder={pool.hint}
            className={`w-full px-2.5 py-1.5 rounded-input bg-surface border border-border text-xs font-mono
              focus:outline-none focus:border-accent transition-colors duration-150 ease-smooth`}
          />
          {symbols === null ? (
            <p role="alert" className="mt-1 text-xs text-danger">
              原结果的标的池为空，请填写代码或
              <button type="button" className="underline" onClick={() => setSymbols('')}>使用默认范围</button>
            </p>
          ) : pool.error && <p role="alert" className="mt-1 text-xs text-danger">{pool.error}</p>}
          {assetType === 'stock' && (
            <div className="mt-2">
              <HS300FilterToggle
                enabled={hs300Enabled}
                onChange={handleHs300Toggle}
                memberCount={hs300.count}
                asOf={hs300.asOf}
                source={hs300.source}
                isLoading={hs300.isLoading}
                error={hs300.error?.message ?? null}
                onRefresh={hs300.refresh}
                isRefreshing={hs300.isRefreshing}
              />
            </div>
          )}
        </div>

        <div className="rounded-btn border border-border bg-surface p-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="text-xs font-medium text-foreground">回测区间</div>
            <span className="shrink-0 rounded-full border border-accent/25 bg-accent/10 px-2 py-0.5 text-[10px] font-medium text-accent">
              {rangeTitle}
            </span>
          </div>

          <div className="mt-2 grid grid-cols-2 gap-2">
            <div>
              <label className="text-[11px] text-secondary block mb-1">开始</label>
              <DatePicker
                value={start}
                onChange={setStart}
                max={end || undefined}
                placeholder="全部历史"
                className="w-full"
                buttonClassName="w-full justify-start"
                align="left"
              />
            </div>
            <div>
              <label className="text-[11px] text-secondary block mb-1">结束</label>
              <DatePicker
                value={end}
                onChange={setEnd}
                min={start || undefined}
                className="w-full"
                buttonClassName="w-full justify-start"
              />
            </div>
          </div>

          <div className="mt-2 flex rounded-input bg-base/60 p-0.5">
            <button type="button" onClick={() => applyRange(3)} className={`${rangeButtonCls('3m')} flex-1`}>3个月</button>
            <button type="button" onClick={() => applyRange(6)} className={`${rangeButtonCls('6m')} flex-1`}>6个月</button>
            <button type="button" onClick={() => applyRange(12)} className={`${rangeButtonCls('1y')} flex-1`}>1年</button>
            <button type="button" onClick={applyAllRange} className={`${rangeButtonCls('all')} flex-1`}>全部</button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="text-xs font-medium text-secondary block mb-1.5">分组数</label>
            <select value={nGroups} onChange={e => setNGroups(Number(e.target.value))} className={INPUT_CLS}>
              <option value={3}>3组</option>
              <option value={5}>5组</option>
              <option value={10}>10组</option>
            </select>
          </div>
          <div>
            <label className="text-xs font-medium text-secondary block mb-1.5">权重</label>
            <select value={weight} onChange={e => setWeight(e.target.value as any)} className={INPUT_CLS}>
              <option value="equal">等权</option>
              <option value="factor_weight">因子加权</option>
            </select>
          </div>
          <div>
            <label className="text-[11px] text-secondary block mb-1">调仓频率</label>
            <select value={rebalance} onChange={e => setRebalance(e.target.value as any)} className={INPUT_CLS}>
              <option value="daily">日度</option>
              <option value="weekly">周度</option>
              <option value="monthly">月度</option>
            </select>
          </div>
          <div>
            <label className="text-[11px] text-secondary block mb-1">佣金(万分之)</label>
            <input type="number" min="0" step="any" aria-label="佣金(万分之)" value={fees} onChange={e => { setCostSplit(undefined); setFees(e.target.value) }}
              className={INPUT_CLS} />
          </div>
          <div>
            <label className="text-[11px] text-secondary block mb-1">滑点(bp)</label>
            <input type="number" min="0" step="any" aria-label="滑点(bp)" value={slippage} onChange={e => setSlippage(e.target.value)}
              className={INPUT_CLS} />
          </div>
        </div>

        {inputProblem && <p role="alert" className="text-xs text-danger">{inputProblem}</p>}
        <button
          onClick={() => run.mutate(request)}
          disabled={!factorReady || run.isPending || hs300Blocked || !!pool.error || !!inputProblem}
          className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-btn
            bg-accent text-sm font-medium text-white hover:bg-accent/90
            transition-colors duration-150 ease-smooth disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" />
          {run.isPending ? '分析中…' : '开始因子分析'}
        </button>
      </section>

      {/* 结果面板 */}
      <section className="min-w-0 space-y-3 bg-base/15 px-3 py-3 xl:overflow-y-auto">
        {result?.error && (
          <div className="text-sm text-danger bg-danger/10 border border-danger/30 rounded-btn px-3 py-2">
            {result.error}
          </div>
        )}

        {run.isError && (
          <div className="text-sm text-danger bg-danger/10 border border-danger/30 rounded-btn px-3 py-2">
            {String((run.error as any).message)}
          </div>
        )}

        {run.isIdle && (
          <EmptyState
            icon={BarChart3}
            title="选择因子并开始分析"
            hint="因子回测度量因子的历史有效性 ( IC/IR ) 和分层收益差异。服务器建议优先使用最近3个月；长周期建议本机或 8GB 以上内存环境运行。"
          />
        )}

        {run.isPending && (
          <LoadingPanel symbolsText={run.variables.hs300 ? '沪深300当前成分' : run.variables.symbols ? '指定标的' : '全市场'} />
        )}

        <DailyResultStaleNotice result={result} assetType={result?.config.asset_type === 'etf' ? 'etf' : 'stock'} />
        {result && !result.error && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
            className="space-y-4"
          >
            {changed && <p role="status" className="text-xs text-warning">配置已更改，以下仍为上次运行结果，请重新分析。</p>}
            <HS300ResultScope result={result} />
            {/* IC/IR 指标 */}
            <div className="rounded-card border border-border bg-surface p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-medium text-foreground">{resultFactorLabel} · 因子历史有效性</h3>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => saveCandidate.mutate()}
                    disabled={saveCandidate.isPending}
                    className="inline-flex items-center gap-1 rounded-btn border border-border bg-base/50 px-2 py-1 text-[11px] text-secondary transition-colors hover:border-accent/40 hover:text-accent disabled:opacity-50"
                  >
                    <BookmarkPlus className="h-3 w-3" />
                    {saveCandidate.isPending ? '保存中' : '保存候选'}
                  </button>
                  <span className="text-[11px] text-muted">
                    Rank IC · {rebalanceLabel(result.config.rebalance)}
                  </span>
                  {result.elapsed_ms > 0 && (
                    <span className="flex items-center gap-1 text-[11px] text-muted">
                      <Clock className="h-3 w-3" />
                      <span className="num">{result.elapsed_ms.toFixed(0)} ms</span>
                    </span>
                  )}
                </div>
              </div>
              {result.ic_mean != null ? (
                <div className="grid grid-cols-[repeat(auto-fit,minmax(6.5rem,1fr))] gap-3">
                  <StatCard
                    label="IC 均值"
                    value={fmtPct(result.ic_mean)}
                    highlight={result.ic_mean > 0.03 ? 'bull' : result.ic_mean < -0.03 ? 'bear' : 'neutral'}
                  />
                  <StatCard label="IC 标准差" value={result.ic_std != null ? fmtPct(result.ic_std) : null} />
                  <StatCard
                    label="ICIR"
                    value={result.ir != null ? result.ir.toFixed(2) : null}
                    highlight={result.ir != null
                      ? Math.abs(result.ir) > 0.5 ? (result.ir > 0 ? 'bull' : 'bear') : 'neutral'
                      : undefined}
                  />
                  <StatCard label="IC 胜率" value={result.ic_win_rate != null ? fmtPct(result.ic_win_rate) : null} />
                </div>
              ) : (
                <div className="rounded-btn border border-border bg-base/40 px-3 py-3 text-xs text-muted">
                  标的数量过少，无法计算 IC/IR（需 ≥2 只）。请在当前范围内补充更多标的。
                </div>
              )}
            </div>

            {/* IC 时序图 */}
            {result.ic_series.length > 0 && (
              <div className="rounded-card border border-border overflow-hidden">
                <div className="bg-elevated px-4 py-2">
                  <span className="text-xs font-medium text-secondary">IC 时序</span>
                </div>
                <div className="p-2">
                  <FactorICChart result={result} />
                </div>
              </div>
            )}

            {/* 分层净值 */}
            {result.group_nav.length > 0 && (
              <div className="rounded-card border border-border overflow-hidden">
                <div className="bg-elevated px-4 py-2">
                  <span className="text-xs font-medium text-secondary">分层净值曲线</span>
                </div>
                <div className="p-2">
                  <FactorGroupNavChart result={result} />
                </div>
              </div>
            )}

            {/* 分层统计表 */}
            {result.group_stats.length > 0 && (
              <div className="overflow-x-auto rounded-card border border-border">
                <table className="w-full whitespace-nowrap text-sm">
                  <thead className="bg-elevated">
                    <tr className="text-left text-secondary">
                      <th className="px-4 py-2.5 font-medium">分组</th>
                      <th className="px-4 py-2.5 font-medium text-right">总收益</th>
                      <th className="px-4 py-2.5 font-medium text-right">年化</th>
                      <th className="px-4 py-2.5 font-medium text-right">最大回撤</th>
                      <th className="px-4 py-2.5 font-medium text-right">夏普</th>
                      <th className="px-4 py-2.5 font-medium text-right">胜率</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.group_stats.map((g: GroupStat) => (
                      <tr key={g.group} className="border-t border-border hover:bg-elevated/50 transition-colors">
                        <td className="px-4 py-2 text-sm font-medium">{g.label}</td>
                        <td className={`px-4 py-2 text-right num ${priceColorClass(g.total_return)}`}>
                          {fmtPct(g.total_return)}
                        </td>
                        <td className={`px-4 py-2 text-right num ${priceColorClass(g.annual_return)}`}>
                          {fmtPct(g.annual_return)}
                        </td>
                        <td className="px-4 py-2 text-right num text-bear">{fmtPct(g.max_drawdown)}</td>
                        <td className="px-4 py-2 text-right num">{g.sharpe?.toFixed(2)}</td>
                        <td className="px-4 py-2 text-right num">{fmtPct(g.win_rate)}</td>
                      </tr>
                    ))}
                    {/* 多空行 */}
                    {result.long_short_stats?.total_return != null && (
                      <tr className="border-t-2 border-accent/30 bg-accent/[0.03]">
                        <td className="px-4 py-2 text-sm font-medium text-accent">
                          多空({result.long_short_stats.top_group ?? ''}-{result.long_short_stats.bottom_group ?? ''})
                        </td>
                        <td className={`px-4 py-2 text-right num font-medium ${priceColorClass(result.long_short_stats.total_return)}`}>
                          {fmtPct(result.long_short_stats.total_return as number)}
                        </td>
                        <td className="px-4 py-2 text-right num">—</td>
                        <td className="px-4 py-2 text-right num text-bear">
                          {fmtPct(result.long_short_stats.max_drawdown as number)}
                        </td>
                        <td className="px-4 py-2 text-right num">—</td>
                        <td className="px-4 py-2 text-right num">—</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}

            {/* 数据概要 */}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted">
              <span>{result.n_symbols} 只标的</span>
              <span>{result.n_dates} 个交易日</span>
              <span>run_id: {result.run_id}</span>
            </div>
          </motion.div>
        )}
      </section>
    </div>
  )
}
