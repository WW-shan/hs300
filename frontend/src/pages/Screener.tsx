import { lazy, Suspense, useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { mutationOptions, useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { ScanSearch, Clock, TrendingUp, Star, Filter, Layers, Network, Sparkles, RefreshCw, Settings2, Store, RotateCcw, X, SlidersHorizontal, ChevronLeft, ChevronRight, ChevronLast } from 'lucide-react'
import { api, genRuleId, type ScreenerStrategy, type ScreenerResult, type ScreenerRunAllSummary } from '@/lib/api'
import { useMinuteBatchQuery } from '@/lib/useMinuteBatchQuery'
import { fetchDailyBatchChunked } from '@/lib/klineBatchChunked'
import { cnToday } from '@/lib/kline'
import { extendDailyTail } from '@/lib/dailyTailExtend'
import { DEFAULT_STRATEGY_NOTIFY_EVENTS } from '@/lib/strategyMonitorEvents'
import { toast } from '@/components/Toast'
import { usePreferences, useCapabilities, useQuoteStatus } from '@/lib/useSharedQueries'
import { useWatchlistBatchAdd } from '@/lib/useSharedMutations'
import { QK } from '@/lib/queryKeys'
import { pendingStrategyIds, pollingInterval, useDocumentVisible } from '@/lib/refreshPolicy'
import { useQuoteStreamStatus } from '@/lib/useQuoteStream'
import { storage } from '@/lib/storage'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/EmptyState'
import { DatePicker } from '@/components/DatePicker'
import { StockPreviewDialog } from '@/components/StockPreviewDialog'
import { type NavItem } from '@/lib/listNav'
import { WatchlistAddMenu } from '@/components/WatchlistAddMenu'
import { useStrategyPool } from '@/lib/useStrategyPool'
import { invalidateScreenerResults, subscribeStrategyLibraryChanges } from '@/lib/strategyLibrary'
import { isHs300Strategy, useHS300Current } from '@/lib/useHS300Universe'
import { HS300FilterToggle } from '@/components/hs300/HS300FilterToggle'
import { StrategyCard, CardSize, loadCardSize, cardWrapCls } from '@/components/screener/StrategyCard'
import { ScreenerTable } from '@/components/screener/ScreenerTable'
import type { MiniIntradayYMode } from '@/components/stock-table/MiniIntraday'
import {
  ScreenerFilter as ScreenerFilterType,
  defaultFilter,
  filterActive,
  countActiveFilters,
  hasAnyFilterConfig,
  applyFilter,
  loadScreenerFilter,
  saveScreenerFilter,
  mergeExtColumnsParam,
  hasPendingFilterExtData,
  FilterPanel,
} from '@/components/screener/ScreenerFilter'
import { StrategySettingsDialog } from '@/components/screener/StrategySettingsDialog'
import { DefaultStrategyParamsDialog } from '@/components/screener/DefaultStrategyParamsDialog'
import { ResourceTransferButton } from '@/components/ResourceTransferDialog'
import { StrategyPoolDialog } from '@/components/screener/StrategyPoolDialog'
import { cn } from '@/lib/cn'
import { StrategyBuilderDialog } from '@/components/screener/StrategyBuilderDialog'
import { StrategyStoreDialog } from '@/components/screener/StrategyStoreDialog'
import { CompositeStrategyDialog } from '@/components/screener/CompositeStrategyDialog'
import { useResultExt, type ProjectedResult } from '@/components/screener/useResultExt'
import { useTableSort } from '@/components/stock-table/useTableSort'
import { resolveCandleConfig } from '@/lib/list-columns'
import { useAuctionConfig, useAuctionSeries } from '@/lib/intraday-auction'
import {
  buildScreenerRunAllKey,
  planScreenerRunAll,
  tryReserveScreenerRunAll,
} from '@/lib/screenerRunScheduler'
import { buildExtColumnsParam, refreshExtColumns, type ColumnConfig } from '@/lib/screener-columns'
import { columnProfilesQuery, createProfileResolver, localDefaultColumns } from '@/lib/screenerColumnProfiles'

const ColumnProfilesDialog = lazy(() => import('@/components/screener/ColumnProfilesDialog'))

// 获取策略为占位功能, 暂时隐藏入口; 恢复时改回 true
const SHOW_STRATEGY_STORE = false

type ScreenerRunAllVars = {
  date?: string
  strategyIds?: string[]
  poolIdsForKey?: string[]
  ensure?: boolean
}

type StrategySession = { assetType: 'stock' | 'etf'; date: string; scope?: string }
type BatchSession = StrategySession & { generation: number }
type RunAllMutationVars = BatchSession & { strategyIds?: string[]; poolIdsForKey?: string[]; ensure?: boolean }

function resultForDate(result: ScreenerResult, date: string) {
  if (result.as_of !== date) throw new Error(`所选日期为 ${date}，返回的策略结果日期为 ${result.as_of}，请重新运行。`)
  return result
}

function checkMembership(rows: ScreenerResult['rows'], members: Set<string> | null) {
  if (members && rows.some(row => !members.has(row.symbol))) {
    throw new Error('策略结果与当前沪深300成分不一致，请刷新名单后重试')
  }
}

function TradingDayArrow({ direction, date, onChange }: {
  direction: 'previous' | 'next'
  date: string | undefined
  onChange: (date: string) => void
}) {
  const previous = direction === 'previous'
  const label = previous ? '上一个交易日' : '下一个交易日'
  const Icon = previous ? ChevronLeft : ChevronRight
  return (
    <button
      type="button"
      aria-label={label}
      title={date ? `${label}（${date}）` : label}
      disabled={!date}
      onClick={() => { if (date) onChange(date) }}
      className={`inline-flex h-7 w-7 items-center justify-center border border-border bg-elevated text-secondary
        enabled:hover:border-accent/50 enabled:hover:text-accent focus-visible:outline-none focus-visible:ring-2
        focus-visible:ring-inset focus-visible:ring-accent/60 disabled:cursor-not-allowed disabled:text-muted/40
        ${previous ? 'rounded-l-input border-r-0' : 'rounded-r-input border-l-0'}`}
    >
      <Icon aria-hidden="true" className="h-3.5 w-3.5" />
    </button>
  )
}

export function Screener() {
  const [assetType, setAssetType] = useState<'stock' | 'etf'>('stock')
  // 周期与分组共同决定卡片和扫描范围，切换视图不修改策略池。
  const [tfFilter, setTfFilter] = useState<'all' | '1d' | '1m'>('all')
  const [activeStrategy, setActiveStrategy] = useState<string | null>(null)
  const [receivedResult, setResult] = useState<(ProjectedResult & { scope?: string }) | null>(null)
  const tradingDates = useQuery({
    queryKey: QK.screenerTradingDates(assetType),
    queryFn: () => api.screenerTradingDates(assetType),
    staleTime: 60_000,
  })
  const orderedDates = tradingDates.data?.available_dates
  const availableDates = useMemo(() => new Set(orderedDates), [orderedDates])
  const holidays = useMemo(() => new Set(tradingDates.data?.holiday_dates), [tradingDates.data])
  const latestDate = orderedDates?.at(-1) ?? ''
  const [pickedDate, setPickedDate] = useState('')
  const asOf = availableDates.has(pickedDate) ? pickedDate : latestDate
  const dateIndex = useMemo(() => orderedDates?.indexOf(asOf) ?? -1, [orderedDates, asOf])
  const today = cnToday()
  const historical = !!asOf && asOf < today
  const [hs300Requested, setHs300Requested] = useState(false)
  const hs300 = useHS300Current()
  const hs300Enabled = assetType === 'stock' && hs300Requested
  const membershipReady = !hs300Enabled || (!hs300.error && !hs300.isLoading && hs300.symbols.length > 0)
  const members = useMemo(() => hs300Enabled ? new Set(hs300.symbols) : null, [hs300Enabled, hs300.symbols])
  // 抓取时间精度到秒，同一秒内刷新也可能得到不同名单。
  const scope = useMemo(() => members ? 'hs300:' + hs300.fetchedAt + ':' + [...members].sort().join(',') : undefined,
    [members, hs300.fetchedAt])
  const selectedResult = membershipReady && receivedResult?.as_of === asOf && receivedResult.scope === scope
    && receivedResult.strategy === activeStrategy ? receivedResult : null
  const selectedSession = useRef<StrategySession>({ assetType, date: asOf, scope })
  selectedSession.current = { assetType, date: asOf, scope }
  const isSelectedSession = ({ assetType, date, scope }: StrategySession) =>
    assetType === selectedSession.current.assetType && date === selectedSession.current.date && scope === selectedSession.current.scope
  const [batchMsg, setBatchMsg] = useState<string>('')
  const [preview, setPreview] = useState<{ symbol: string; name?: string; date: string; navList?: NavItem[] } | null>(null)
  const closePreview = useCallback(() => setPreview(null), [])
  const [settingsStrategyId, setSettingsStrategyId] = useState<string | null>(null)
  const [showPoolDialog, setShowPoolDialog] = useState(false)
  const [showBuilder, setShowBuilder] = useState(false)
  const [builderMode, setBuilderMode] = useState<'create' | 'modify'>('create')
  const [showStore, setShowStore] = useState(false)
  const [showDefaultParams, setShowDefaultParams] = useState(false)
  const [showComposite, setShowComposite] = useState(false)
  const strategyPool = useStrategyPool()
  const { pool, addToPool, removeFromPool, prune, metaMap, groups, handleStrategyDeleted } = strategyPool
  const [cardSize, setCardSize] = useState<CardSize>(loadCardSize)
  // 日k蜡烛图显示开关（仅当 candle 列可见时才有意义；持久化）
  const [dailyKChartVisible, setDailyKChartVisible] = useState<boolean>(() => storage.screenerCandle.get(true))
  const toggleDailyKChart = useCallback(() => {
    setDailyKChartVisible(v => {
      const next = !v
      storage.screenerCandle.set(next)
      return next
    })
  }, [])
  // 分时图显示开关（仅当 intraday 列可见时才有意义；持久化）
  const [intradayChartVisible, setIntradayChartVisible] = useState<boolean>(() => storage.screenerIntraday.get(true))
  const toggleIntradayChart = useCallback(() => {
    setIntradayChartVisible(v => {
      const next = !v
      storage.screenerIntraday.set(next)
      return next
    })
  }, [])
  // 分时纵轴模式: adaptive=实际价格区间, limit=按涨跌停带 (持久化)
  const [intradayYMode, setIntradayYMode] = useState<MiniIntradayYMode>(() =>
    storage.screenerIntradayYMode.get('adaptive') === 'limit' ? 'limit' : 'adaptive')
  const toggleIntradayYMode = useCallback(() => {
    setIntradayYMode(v => {
      const next: MiniIntradayYMode = v === 'adaptive' ? 'limit' : 'adaptive'
      storage.screenerIntradayYMode.set(next)
      return next
    })
  }, [])
  // 策略列标签全表展开/收起（命中多策略时行会很高；默认收起, 每行可单独展开；持久化）
  const [strategyTagsExpanded, setStrategyTagsExpanded] = useState<boolean>(() => storage.screenerStrategyTags.get(false))
  const toggleStrategyTags = useCallback(() => {
    setStrategyTagsExpanded(v => {
      const next = !v
      storage.screenerStrategyTags.set(next)
      return next
    })
  }, [])
  // 截断提示可关闭 (仅本次会话, 不持久化)
  const [intradayCapDismissed, setIntradayCapDismissed] = useState(false)
  const [showAll, setShowAll] = useState(false)
  const [showFilter, setShowFilter] = useState(false)
  const [filter, setFilter] = useState<ScreenerFilterType>(loadScreenerFilter)
  const runAllDateRef = useRef<string | null>(null)
  const minuteRuns = useRef(new Set<string>())
  const batchGeneration = useRef(0)
  const qc = useQueryClient()

  // 全页只加载一次。策略绑定按稳定 ID 解析，未绑定和「全部」跟随全局。
  const [customizerOpen, setCustomizerOpen] = useState(false)
  const closeCustomizer = useCallback(() => setCustomizerOpen(false), [])
  const profiles = useQuery(columnProfilesQuery)
  const profileFor = useMemo(() => createProfileResolver(profiles.data ?? {
    revision: '', columns: localDefaultColumns(), profiles: [], bindings: {},
  }), [profiles.data])
  const activeProfile = profileFor(showAll ? null : activeStrategy)

  // 扩展表 schema: 用实时字段标签刷新 ext 列显示名，同时为条件过滤面板提供扩展字段目录。
  // 与列定制弹窗同一 query key, 共享缓存; 无 ext 列、未展开过滤且无 ext 过滤条件时不请求。
  const hasExtColumns = activeProfile.columns.some(c => c.source.type === 'ext')
  const hasExtFilter = filter.conditions.some(c => c.field.type === 'ext')
  const extSchema = useQuery({
    queryKey: QK.extDataSchemaAll,
    queryFn: api.extDataSchemaAll,
    enabled: hasExtColumns || showFilter || hasExtFilter,
    staleTime: 60_000,
  })
  const extTables = extSchema.data?.items
  const columns = useMemo(() => refreshExtColumns(activeProfile.columns, extTables), [activeProfile, extTables])
  const candleColumn = columns.find(c => c.source.type === 'builtin' && c.source.key === 'candle' && c.visible)
  const { days: candleDays, eventColors } = resolveCandleConfig(candleColumn?.candleConfig)
  const dailyKVisible = !!candleColumn && dailyKChartVisible
  const includeCandleEvents = dailyKVisible && eventColors

  // 过滤字段也要取。列的拖动顺序不影响请求或缓存键。
  const fieldsFor = useCallback((cols: ColumnConfig[]) =>
    mergeExtColumnsParam(buildExtColumnsParam(cols, extTables), filter, cols, extTables)
      .split(',').sort().join(','), [filter, extTables])
  const extColumnsParam = useMemo(() => fieldsFor(columns), [fieldsFor, columns])

  // 各策略命中数 (进入页面自动跑)
  const [hitCounts, setHitCounts] = useState<Record<string, number>>({})
  const clearHitCounts = useCallback((ids: string[]) => {
    setHitCounts(prev => {
      if (!ids.some(id => id in prev)) return prev
      const next = { ...prev }
      for (const id of ids) delete next[id]
      return next
    })
  }, [])
  // 各策略失效数 (今日曾命中 - 当前命中)
  const [expiredCounts, setExpiredCounts] = useState<Record<string, number>>({})
  // run_all 渐进式返回后仍在后台计算的策略 (startedAt 为后端时钟, 用于判断缓存新旧)
  const [pendingRun, setPendingRun] = useState<{ ids: string[]; startedAt: number; taskId?: string } | null>(null)
  const pendingRunIds = useMemo(() => new Set(pendingRun?.ids ?? []), [pendingRun])
  const [batchFailures, setBatchFailures] = useState<Record<string, string>>({})
  const invalidatePendingBatchRuns = useCallback(() => {
    batchGeneration.current += 1
    runAllDateRef.current = null
    minuteRuns.current.clear()
    setPendingRun(null)
    setBatchFailures({})
  }, [])

  useEffect(() => {
    // 手动换日、数据更新和切换资产都可能改变当前交易日。
    setHitCounts({})
    setExpiredCounts({})
    setPendingRun(null)
    setBatchFailures({})
    runAllDateRef.current = null
    minuteRuns.current.clear()
  }, [assetType, asOf, scope])

  // 条件过滤全局持久化（跨策略卡片切换与刷新保持生效）
  useEffect(() => {
    saveScreenerFilter(filter)
  }, [filter])

  const { data: prefs } = usePreferences()
  const screenerAutoRun = prefs?.screener_auto_run ?? true

  // 统一列表: 不按周期过滤, 日线+分钟策略合并返回, 分钟策略带 timeframes 标识
  const strategies = useQuery({
    queryKey: [...QK.screenerStrategies('all'), 'all'],
    queryFn: () => api.screenerStrategies(undefined, 'all'),
    staleTime: 60_000,  // 策略池清单慢变 (与 Paper 同款), 减少切页重拉
  })

  const strategyPresets = useMemo(
    () => (strategies.data?.presets ?? []).filter(s => s.asset_types.includes(assetType)),
    [strategies.data, assetType],
  )

  // 策略 ID → 名称映射
  const strategyIdToName = useMemo(() => {
    const map: Record<string, string> = {}
    for (const p of strategyPresets) {
      map[p.id] = p.name
    }
    return map
  }, [strategyPresets])

  // 策略 ID → 完整对象映射（避免每张卡片 find 遍历）
  const strategyMap = useMemo(() => {
    const map = new Map<string, (typeof strategyPresets)[number]>()
    for (const p of strategyPresets) {
      map.set(p.id, p)
    }
    return map
  }, [strategyPresets])

  const allStrategyIds = useMemo(
    () => new Set((strategies.data?.presets ?? []).map(s => s.id)),
    [strategies.data],
  )
  const availableStrategyIds = useMemo(
    () => new Set(strategyPresets.map(s => s.id)),
    [strategyPresets],
  )
  const visiblePool = useMemo(() => pool.filter(id => id.trim() && availableStrategyIds.has(id)), [pool, availableStrategyIds])

  // 卡片显示: 按周期筛选 (all=全部, 1d=仅日线, 1m=仅分钟); 未声明 timeframes 视为日线
  // 顺序 = 池顺序 (排序/分组/归档在策略池弹窗左侧管理)
  const displayPool = useMemo(() => visiblePool.filter(id => {
    if (tfFilter === 'all') return true
    const isMinute = strategyMap.get(id)?.timeframes?.includes('1m') ?? false
    return tfFilter === '1m' ? isMinute : !isMinute
  }), [visiblePool, strategyMap, tfFilter])

  // 空分组可独立显示，只记录视图偏好，不向策略池添加占位成员。
  const [visibleEmptyGroups, setVisibleEmptyGroups] = useState(() => {
    const saved = storage.screenerVisibleEmptyGroups.get([])
    return new Set<string>(Array.isArray(saved) ? saved : [])
  })
  const [poolGroupTab, setPoolGroupTab] = useState<string>(() => storage.screenerPoolGroupTab.get('all'))
  const changePoolGroupTab = (tab: string) => {
    setPoolGroupTab(tab)
    storage.screenerPoolGroupTab.set(tab)
  }
  const changeEmptyGroupVisibility = (id: string, visible: boolean) => {
    const next = new Set(visibleEmptyGroups)
    if (visible) next.add(id)
    else next.delete(id)
    setVisibleEmptyGroups(next)
    storage.screenerVisibleEmptyGroups.set([...next])
    if (!visible && poolGroupTab === id && !visiblePool.some(sid => metaMap.get(sid)?.group === id)) {
      changePoolGroupTab('all')
    }
  }
  const poolGroupTabs = useMemo(() => {
    if (groups.length === 0) return null
    const groupIdSet = new Set(groups.map(g => g.id))
    const tabs = groups
      .map(g => ({ key: g.id, name: g.name, ids: visiblePool.filter(id => metaMap.get(id)?.group === g.id) }))
      .filter(tab => tab.ids.length > 0 || visibleEmptyGroups.has(tab.key))
    const ungrouped = visiblePool.filter(id => {
      const g = metaMap.get(id)?.group
      return !g || !groupIdSet.has(g)
    })
    if (ungrouped.length > 0) tabs.unshift({ key: 'none', name: '未分组', ids: ungrouped })
    // 按周期筛选后保留空分组，避免换日时误回退到“全部”。
    const displayed = new Set(displayPool)
    return tabs.map(tab => ({ ...tab, empty: tab.ids.length === 0, ids: tab.ids.filter(id => displayed.has(id)) }))
  }, [groups, visiblePool, visibleEmptyGroups, displayPool, metaMap])
  const activeGroup = poolGroupTabs?.find(tab => tab.key === poolGroupTab)
  const activePoolTab = activeGroup?.key ?? 'all'
  const activePoolIds = activeGroup?.ids ?? displayPool

  // 日线只补算当前组缺少缓存的策略，分钟策略按当前组单独批算。
  const dailyPoolIds = useMemo(
    () => activePoolIds.filter(id => !(strategyMap.get(id)?.timeframes?.includes('1m') ?? false)),
    [activePoolIds, strategyMap],
  )
  const minutePoolIds = useMemo(
    () => activePoolIds.filter(id => strategyMap.get(id)?.timeframes?.includes('1m') ?? false),
    [activePoolIds, strategyMap],
  )

  const activeStrategyTimeframe = activeStrategy && strategyMap.get(activeStrategy)?.timeframes?.includes('1m') ? '1m' : '1d'
  // 按成员划分查询缓存，切组或移动策略都不能沿用上一组的命中和明细。
  const groupScope = activePoolTab === 'all' ? undefined : activePoolIds.join(',')
  const scopeReady = membershipReady && activePoolIds.length > 0 && strategies.isSuccess
    && !strategyPool.isLoading && !strategyPool.isError

  // 卡片首屏只读取轻量摘要；明细在点击策略或“全部”时按需加载。
  // 摘要包括日线缓存和已完成的分钟任务。
  // run_all 渐进式返回后后台仍在算 → 轮询摘要, 算完的策略逐个点亮。
  //
  // 明细接口会用同日行情覆盖展示价格。SSE 正常时低频兜底，断开时盘中恢复轮询。
  const quoteStatus = useQuoteStatus()
  const documentVisible = useDocumentVisible()
  const streamStatus = useQuoteStreamStatus()
  const resultPollInterval = pollingInterval(
    quoteStatus.data?.is_trading_hours !== false ? 6_000 : 60_000,
    prefs?.realtime_quotes_enabled === true && streamStatus === 'connected',
    documentVisible,
  )
  const summaryQuery = useQuery({
    queryKey: QK.screenerSummaryForDate(asOf, pendingRun?.taskId, groupScope),
    queryFn: () => api.screenerCachedSummary(pendingRun?.taskId, asOf, groupScope),
    meta: { historicalScreener: historical },
    placeholderData: (previous, query) => query?.queryKey[2] === asOf && query.queryKey[4] === groupScope ? previous : undefined,
    enabled: scopeReady && assetType === 'stock' && !hs300Enabled && !!asOf,
    refetchInterval: pendingRun ? pollingInterval(2000, false, documentVisible) : false,
  })

  // 全市场日线以外的视图按当前组直接算明细，避免混用全市场缓存或轮询重算。
  const directBatch = hs300Enabled || assetType === 'etf' || tfFilter === '1m'
  const fullCachedQuery = useQuery({
    queryKey: directBatch
      ? ['screener-batch', assetType, asOf, extColumnsParam, scope, dailyPoolIds, minutePoolIds, showAll && scopeReady]
      : QK.screenerCached(asOf, extColumnsParam, includeCandleEvents, groupScope),
    queryFn: async context => {
      if (!directBatch) return api.screenerCached(extColumnsParam || undefined, includeCandleEvents, asOf, groupScope)
      // 切组、换日、收起全部或刷新名单后，旧日线响应不能再启动分钟计算。
      const { signal } = context
      const results: Awaited<ReturnType<typeof api.screenerBatchResults>>['results'] = {}
      // 两个周期共用策略引擎，串行执行。空 id 列表在服务端代表所有策略。
      for (const [tf, ids] of [['1d', dailyPoolIds], ['1m', minutePoolIds]] as const) {
        if (!ids.length) continue
        const batch = await api.screenerBatchResults(asOf, ids, assetType, tf, hs300Enabled, extColumnsParam || undefined)
        signal.throwIfAborted()
        if (batch.as_of !== asOf) throw new Error('返回的策略结果与当前交易日不一致')
        for (const id of ids) {
          const item = batch.results[id]
          if (item?.as_of !== asOf) throw new Error('缺少当前交易日的策略结果：' + id)
          checkMembership(item.rows, members)
          results[id] = item
        }
      }
      return { as_of: asOf, results }
    },
    meta: { historicalScreener: historical },
    enabled: scopeReady && !profiles.isPending && showAll && !!asOf,
    placeholderData: (prev, prevQuery) => !directBatch && prevQuery?.queryKey[0] === 'screener-cached'
      && prevQuery.queryKey[2] === asOf && prevQuery.queryKey[3] === extColumnsParam && prevQuery.queryKey[4] === groupScope ? prev : undefined,
    refetchInterval: directBatch || historical ? false : resultPollInterval,
    ...(directBatch && { retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false, gcTime: 0 }),
  })

  const hasCachedDetail = scopeReady && !hs300Enabled && assetType === 'stock' && activeStrategyTimeframe === '1d' && !showAll
    && !!activeStrategy && activePoolIds.includes(activeStrategy) && !batchFailures[activeStrategy] && summaryQuery.data?.results[activeStrategy]?.as_of === asOf
  const singleCachedQuery = useQuery({
    queryKey: QK.screenerCachedResult(activeStrategy ?? '', asOf, extColumnsParam, includeCandleEvents, groupScope),
    queryFn: async ({ signal }) => {
      const id = activeStrategy!
      const cached = await api.screenerCachedResult(id, extColumnsParam || undefined, includeCandleEvents, asOf, groupScope)
      signal.throwIfAborted()
      if (cached.result?.as_of === asOf) return { ...cached, result: { ...cached.result, requestedExt: extColumnsParam } }
      // 摘要与明细之间，另一轮批算可能已将磁盘缓存切换到其他交易日。
      const computed = await api.screenerRunPreset(id, undefined, asOf, extColumnsParam || undefined, 'stock', '1d', true)
      return { ...cached, result: { ...resultForDate(computed, asOf), requestedExt: extColumnsParam }, today_ever_rows: null, strategy_ids_by_symbol: {} }
    },
    meta: { historicalScreener: historical },
    enabled: !profiles.isPending && hasCachedDetail,
    placeholderData: (prev, prevQuery) =>
      prevQuery?.queryKey[2] === (activeStrategy ?? '') && prevQuery.queryKey[3] === asOf && prevQuery.queryKey[5] === groupScope ? prev : undefined,
    refetchInterval: historical ? false : resultPollInterval,
  })

  const { result, projection } = useResultExt(selectedResult, assetType, extColumnsParam, hasCachedDetail)
  const filteredRows = useMemo(
    () => (result ? applyFilter(result.rows, filter, extTables) : []),
    [result, filter, extTables],
  )

  // 策略列表加载后,自动清除池中失效的自定义策略(如本地开发残留的、
  // 当前后端已不存在的策略 ID),避免"策略池"对话框持续显示失效项。
  // 关键: 仅当本次拉取成功且返回非空列表时才 prune。
  // 拉取中/失败/返回空(如引擎 reload 瞬时把某策略跳过)时一律不碰池,
  // 否则会把用户池里仍有效的 ID 永久清空并写入 localStorage,导致卡片全没。
  // 日线/分钟已共用一个池, 必须用完整列表清理, 不按当前周期误删。
  useEffect(() => {
    if (strategies.isError) return        // 拉取失败: 不 prune
    if (!strategies.isSuccess) return     // 加载中: 不 prune
    if (allStrategyIds.size === 0) return  // 空列表: 不 prune
    prune(allStrategyIds)
  }, [allStrategyIds, prune, strategies.isError, strategies.isSuccess])

  // 去内置化一次性迁移提示: 后端启动时自动种入原内置策略/默认信号/归档失效策略,
  // 摘要只在首次见到时提示一次 (localStorage 记录迁移指纹)。
  const legacyMigration = strategies.data?.legacy_migration
  useEffect(() => {
    if (!legacyMigration) return
    const fingerprint = JSON.stringify(legacyMigration)
    const key = 'tsp-legacy-migration-v1'
    try {
      if (localStorage.getItem(key) === fingerprint) return
      localStorage.setItem(key, fingerprint)
    } catch { /* 隐私模式等存储不可用: 退化为每次提示 */ }
    const parts: string[] = []
    if (legacyMigration.seeded_strategies) {
      parts.push(`已补回 ${legacyMigration.seeded_strategies} 个原内置策略为自定义策略(可在策略页编辑或删除)`)
    }
    if (legacyMigration.seeded_signals) {
      parts.push(`已将 ${legacyMigration.seeded_signals} 个原内置信号转为自定义信号(可在信号库编辑)`)
    }
    if (legacyMigration.archived_files?.length) {
      parts.push(`已归档 ${legacyMigration.archived_files.length} 个无法加载的旧策略文件(位于 data/strategies/*/_archive_unloadable/)`)
    }
    if (parts.length) toast(`旧版数据自动迁移完成：${parts.join('；')}`, 'success')
  }, [legacyMigration])

  // 策略文件加载失败时提示用户(避免"策略静默消失"被误判为正常)。
  // 多个失败聚合为一条, 避免旧数据目录升级后 (内置模块移除/叠加断链) 刷屏。
  const loadErrors = strategies.data?.load_errors ?? []
  useEffect(() => {
    if (loadErrors.length === 0) return
    if (loadErrors.length === 1) {
      toast(`策略「${loadErrors[0].file}」加载失败：${loadErrors[0].error}`, 'error')
      return
    }
    const files = loadErrors.slice(0, 3)
      .map(e => String(e.file).split('/').pop())
      .join('、')
    toast(
      `${loadErrors.length} 个策略文件加载失败（${files}${loadErrors.length > 3 ? ' 等' : ''}）。` +
      '常见原因：文件引用了已移除的内置模块、或叠加策略的子策略不存在 —— 请在 data/strategies/ 下更新或删除这些文件',
      'error',
    )
  }, [loadErrors])

  // 轮询返回的是累积错误，只处理本次刚完成的策略，避免覆盖之后的单独重试。
  const reportedBatchError = useRef<string>()
  const recordCompleted = useCallback((
    ids: string[], { error, errors = {} }: Pick<ScreenerRunAllSummary, 'error' | 'errors'>, taskId?: string,
  ) => {
    if (error && (!taskId || reportedBatchError.current !== taskId)) {
      reportedBatchError.current = taskId
      toast(`策略计算失败：${error}`, 'error')
    }
    setBatchFailures(prev => {
      if (!ids.some(id => id in errors || id in prev)) return prev
      const next = { ...prev }
      for (const id of ids) {
        if (id in errors) next[id] = errors[id].trim() || '未返回具体原因'
        else delete next[id]
      }
      return next
    })
  }, [])
  const failedIds = activePoolIds.filter(id => batchFailures[id])

  // 进入页面自动跑策略池中的策略，获取命中数 (日线走盘后缓存/渐进式 runAll;
  // 分钟策略结果不落缓存, 由 runAllMinute 异步批量计算后合入 hitCounts)
  const runAll = useMutation({
    mutationFn: ({ date, assetType, strategyIds, ensure = false }: RunAllMutationVars) =>
      api.screenerRunAll(
        date,
        strategyIds ?? dailyPoolIds,
        assetType,
        '1d',
        ensure,
      ),
    onSuccess: (data, vars) => {
      // 批量计算可能在切换日期后才完成。它可以更新缓存，但不可切回旧日期或写入旧命中数。
      if (vars.generation !== batchGeneration.current || !isSelectedSession(vars) || data.as_of !== vars.date) return
      void invalidateScreenerResults(qc, true, 'cached')
      if (vars.poolIdsForKey?.length) {
        runAllDateRef.current = buildScreenerRunAllKey(data.as_of, vars.poolIdsForKey)
      }
      const counts: Record<string, number> = {}
      for (const [id, item] of Object.entries(data.results)) {
        counts[id] = item.total
      }
      setHitCounts(prev => ({ ...prev, ...counts }))
      // 渐进式返回: 慢策略后台继续算, 开启摘要轮询逐个点亮
      setPendingRun(
        data.pending?.length
          ? { ids: [...data.pending], startedAt: data.started_at ?? 0, taskId: data.task_id }
          : null,
      )
      recordCompleted([...Object.keys(counts), ...Object.keys(data.errors ?? {})], data, data.task_id)
      // 策略池残留的失效 ID (如内置策略移除后的旧数据目录): 后端已跳过,
      // 这里从池中清掉并提示一次, 空库场景 prune(按有效列表) 清不掉的兜底。
      if (data.skipped_unknown?.length) {
        for (const id of data.skipped_unknown) removeFromPool(id)
        toast(`已跳过 ${data.skipped_unknown.length} 个不存在的策略，并从策略池移除`, 'success')
      }
    },
  })

  // 分钟策略批量计算: 结果不落盘后缓存 (strategy_cache 为日线语义), 只取 total
  // 合入 hitCounts 点亮卡片。批量和单跑都使用页面的交易日。
  // 与日线同走渐进式: 慢策略转后台, 结果经 cached-summary 合入, pending 复用
  // 同一套 2s 轮询点亮 (arrived 判据用 computed_at)。
  const runAllMinute = useMutation({
    mutationFn: ({ date, assetType, strategyIds }: BatchSession & { strategyIds: string[] }) =>
      api.screenerRunAll(date, strategyIds, assetType, '1m', true),
    onSuccess: (data, vars) => {
      if (vars.generation !== batchGeneration.current || !isSelectedSession(vars) || data.as_of !== vars.date) return
      const counts: Record<string, number> = {}
      for (const [id, item] of Object.entries(data.results)) {
        counts[id] = item.total
      }
      if (Object.keys(counts).length) setHitCounts(prev => ({ ...prev, ...counts }))
      recordCompleted([...Object.keys(counts), ...Object.keys(data.errors ?? {})], data, data.task_id)
      setPendingRun(
        data.pending?.length
          ? { ids: [...data.pending], startedAt: data.started_at ?? 0, taskId: data.task_id }
          : null,
      )
    },
    onError: (e, vars) => {
      if (vars.generation === batchGeneration.current && isSelectedSession(vars)) toast(`分钟策略计算失败：${e.message}`, 'error')
    },
  })
  const minuteMutate = runAllMinute.mutate

  const missingStrategyIds = useMemo(
    () => dailyPoolIds.filter(id => summaryQuery.data?.results[id]?.as_of !== asOf),
    [dailyPoolIds, summaryQuery.data, asOf],
  )
  const cacheCoversPool = dailyPoolIds.length > 0 && missingStrategyIds.length === 0

  // 防止 reload / auto-run / StrictMode 叠出并发 run_all（后端 Numba 会崩溃）
  // 用 ref 同步门闩，避免同一渲染周期内 isPending 尚未更新导致重复触发
  const runAllPendingRef = useRef(false)
  const requestRunAll = useCallback((
    vars: ScreenerRunAllVars = {},
    options?: Parameters<typeof runAll.mutate>[1],
    scheduleKey?: string,
    allowSameKey = false,
  ): boolean => {
    if (!vars.date || assetType !== 'stock' || hs300Enabled || !(vars.strategyIds ?? dailyPoolIds).length) return false
    if (scheduleKey) {
      if (!tryReserveScreenerRunAll(
        runAllDateRef,
        runAllPendingRef,
        runAll.isPending,
        scheduleKey,
        { allowSameKey },
      )) {
        return false
      }
    } else {
      if (runAllPendingRef.current || runAll.isPending) return false
      runAllPendingRef.current = true
    }
    runAll.mutate({ ...vars, date: vars.date, assetType, generation: batchGeneration.current }, {
      ...options,
      onSettled: (...args) => {
        runAllPendingRef.current = false
        options?.onSettled?.(...args)
      },
    })
    return true
  }, [runAll, assetType, hs300Enabled, dailyPoolIds])

  const scheduleDailyPoolRun = useCallback((
    dailyIds: string[],
    forcedIds: string[] = [],
    options: { allowSameKey?: boolean } = {},
  ) => {
    const cachedAsOfById = Object.fromEntries(
      dailyIds.map(id => [id, summaryQuery.data?.results[id]?.as_of]),
    )
    const plan = planScreenerRunAll({
      asOf: asOf || undefined,
      dailyPoolIds: dailyIds,
      cachedAsOfById,
      forcedIds,
    })
    if (!plan) return false
    return requestRunAll(
      {
        date: asOf || undefined,
        strategyIds: plan.strategyIds,
        poolIdsForKey: plan.dailyPoolIds,
      },
      undefined,
      plan.runKey ?? undefined,
      options.allowSameKey,
    )
  }, [asOf, requestRunAll, summaryQuery.data])

  // 摘要只同步当前日期的卡片数量，避免旧日期缓存短暂显示成当前结果。
  useEffect(() => {
    if (assetType !== 'stock' || !summaryQuery.data || !asOf || hs300Enabled) return
    const counts: Record<string, number> = {}
    const expired: Record<string, number> = {}
    for (const [id, r] of Object.entries(summaryQuery.data.results)) {
      if (r.as_of !== asOf) continue
      counts[id] = r.total
      const everCount = summaryQuery.data.today_ever_counts[id] ?? r.total
      const expiredCount = Math.max(everCount - r.total, 0)
      if (expiredCount > 0) expired[id] = expiredCount
    }
    // 摘要只含日线缓存结果; 分钟命中数来自 runAllMinute/单跑, 不在缓存里 —
    // 摘要每次刷新 (轮询/失效重取) 都会整表替换, 必须保留分钟策略已有数字,
    // 否则分钟卡片会被周期性冲掉退回「待计算」
    setHitCounts(prev => {
      const next = { ...counts }
      for (const id of Object.keys(prev)) {
        if (next[id] == null && strategyMap.get(id)?.timeframes?.includes('1m')) {
          next[id] = prev[id]
        }
      }
      return next
    })
    setExpiredCounts(expired)
    // 渐进式: computed_at 晚于本轮起点的策略已算完, 从 pending 中移除;
    // 无 computed_at (监控实时叠加/旧缓存) 视为新鲜。容差吸收前后端时钟差。
    if (pendingRun) {
      const rest = pendingStrategyIds(pendingRun, summaryQuery.data, asOf)
      if (rest === null) {
        toast('计算状态已过期，请重新运行', 'error')
        setPendingRun(null)
        return
      }
      const task = summaryQuery.data.task
      if (task && task.id === pendingRun.taskId) {
        if (task.complete || task.pending.length < pendingRun.ids.length) {
          recordCompleted(pendingRun.ids.filter(id => !task.pending.includes(id)), task, task.id)
          setPendingRun(task.complete || !task.pending.length ? null : { ...pendingRun, ids: task.pending })
        }
        return
      }
      if (rest.length !== pendingRun.ids.length) {
        setPendingRun(rest.length ? { ...pendingRun, ids: rest } : null)
      }
    }
  }, [summaryQuery.data, summaryQuery.dataUpdatedAt, asOf, assetType, hs300Enabled, pendingRun, strategyMap, recordCompleted])

  useEffect(() => {
    if (directBatch && showAll && fullCachedQuery.isError) clearHitCounts(activePoolIds)
  }, [directBatch, showAll, fullCachedQuery.isError, activePoolIds, clearHitCounts])

  useEffect(() => {
    if (!directBatch || !showAll || !fullCachedQuery.isSuccess || fullCachedQuery.data.as_of !== asOf) return
    const counts = Object.fromEntries(Object.entries(fullCachedQuery.data.results).map(([id, item]) => [id, item.total]))
    recordCompleted(Object.keys(counts), {})
    setHitCounts(prev => ({ ...prev, ...counts }))
  }, [directBatch, showAll, fullCachedQuery.data, fullCachedQuery.dataUpdatedAt, fullCachedQuery.isSuccess, asOf, recordCompleted])

  // 渐进式兜底: 后台计算最长等 8 分钟, 防止异常时无限轮询
  useEffect(() => {
    if (!pendingRun) return
    const t = setTimeout(() => setPendingRun(null), 8 * 60 * 1000)
    return () => clearTimeout(t)
  }, [pendingRun])

  // 当前单策略缓存更新后同步明细；参数保存的强制重算结果仍由 run 直接覆盖。
  useEffect(() => {
    const cached = singleCachedQuery.data?.result
    if (hs300Enabled || assetType !== 'stock' || activeStrategyTimeframe !== '1d' || !cached || showAll
      || cached.strategy !== activeStrategy || cached.as_of !== asOf) return
    setResult(cached)
    if (activeStrategy) {
      setHitCounts(prev => ({ ...prev, [activeStrategy]: cached.total }))
    }
  }, [singleCachedQuery.data, singleCachedQuery.dataUpdatedAt, showAll, activeStrategy, activeStrategyTimeframe, assetType, asOf, hs300Enabled])

  const effectiveResults = useMemo(() => {
    if (!showAll || !scopeReady || fullCachedQuery.isError || fullCachedQuery.data?.as_of !== asOf) return null
    const entries = Object.entries(fullCachedQuery.data.results)
      .filter(([id, item]) => item.as_of === asOf && activePoolIds.includes(id))
    return Object.fromEntries(entries)
  }, [fullCachedQuery.data, fullCachedQuery.isError, asOf, showAll, scopeReady, activePoolIds])

  // symbol → 所属策略列表。单策略接口同时返回轻量归属映射，保留策略列原有展示。
  const symbolStrategyMap = useMemo(() => {
    const map = new Map<string, string[]>()
    if (showAll) {
      for (const [sid, r] of Object.entries(effectiveResults ?? {})) {
        for (const row of r.rows) {
          const arr = map.get(row.symbol)
          if (arr) arr.push(sid)
          else map.set(row.symbol, [sid])
        }
      }
      return map
    }
    const cached = singleCachedQuery.data
    const membership = hasCachedDetail && cached?.result?.as_of === asOf ? cached.strategy_ids_by_symbol : {}
    for (const [symbol, ids] of Object.entries(membership)) {
      map.set(symbol, ids)
    }
    if (activeStrategy && result) {
      for (const row of result.rows) {
        if (!map.has(row.symbol)) map.set(row.symbol, [activeStrategy])
      }
    }
    return map
  }, [showAll, effectiveResults, singleCachedQuery.data, activeStrategy, result, hasCachedDetail, asOf])

  // "全部" 模式: 合并所有策略的去重个股
  const allRows = useMemo(() => {
    if (!effectiveResults) return []
    const seen = new Set<string>()
    const merged: any[] = []
    for (const r of Object.values(effectiveResults)) {
      for (const row of r.rows) {
        if (!seen.has(row.symbol)) {
          seen.add(row.symbol)
          merged.push(row)
        }
      }
    }
    return merged
  }, [effectiveResults])

  // 计算当前策略的失效行: 今日曾命中但当前已不命中。
  const expiredRows = useMemo(() => {
    const everRows = singleCachedQuery.data?.today_ever_rows
    if (!hasCachedDetail || !everRows || !result || singleCachedQuery.data?.result?.as_of !== asOf
      || singleCachedQuery.data.result.requestedExt !== extColumnsParam) return []
    const currentSymbols = new Set(result.rows.map((row: any) => row.symbol))
    return Object.entries(everRows)
      .filter(([symbol]) => !currentSymbols.has(symbol))
      .map(([, row]) => ({ ...row, _expired: true }))
  }, [singleCachedQuery.data, result, asOf, hasCachedDetail, extColumnsParam])

  // 表头排序（受控）：用户点击列则按该列；未点时下方按评分默认降序
  const { sort: currentSort, toggle, sortRows } = useTableSort(undefined, activeProfile.id)
  const sort = currentSort && columns.some(c => c.id === currentSort.key && c.visible) ? currentSort : null

  // 当前显示的行数据 (全部模式 或 单策略模式) + 失效行
  const displayRows = useMemo(() => {
    let rows = showAll
      ? applyFilter(allRows, filter, extTables)
      : filteredRows
    // 排序：用户点了表头则按该列，否则默认评分降序
    rows = sort
      ? sortRows(rows, columns)
      : [...rows].sort((a, b) => (b.score ?? -Infinity) - (a.score ?? -Infinity))
    const limit = !showAll && activeStrategy
      ? strategyMap.get(activeStrategy)?.display_limit ?? null
      : null
    const mainRows = limit != null ? rows.slice(0, limit) : rows

    // 追加当前策略的失效行 (灰色)
    if (!showAll && activeStrategy) {
      if (expiredRows.length > 0) {
        return [...mainRows, ...expiredRows]
      }
    }
    return mainRows
  }, [showAll, allRows, filteredRows, filter, extTables, activeStrategy, strategyMap, expiredRows, sort, sortRows, columns])

  // 批量日k数据 (仅当蜡烛图可见时加载，省请求)
  const dailyKSymbols = useMemo(
    () => [...new Set(displayRows.map((r: any) => r.symbol as string))].sort(),
    [displayRows],
  )
  const resultSymbolsKey = dailyKSymbols.join(',')
  const candleDate = showAll ? asOf : result?.as_of ?? ''
  const hasDailyBatch = dailyKVisible && !!candleDate && dailyKSymbols.length > 0
  const klineBatch = useQuery({
    queryKey: QK.screenerKlineBatch(candleDate, resultSymbolsKey, candleDays, eventColors),
    queryFn: () => fetchDailyBatchChunked(dailyKSymbols, candleDays, eventColors, { asOf: candleDate }),
    enabled: hasDailyBatch,
    staleTime: 5 * 60_000,
    placeholderData: (prev, query) => query?.queryKey[1] === candleDate && query.queryKey[2] === candleDays
      && query.queryKey[3] === eventColors ? prev : undefined,
  })
  // 分钟策略行描述命中的分钟，日 K 末根单独读取同日行情快照。
  // 与策略明细共用行情推送的节流刷新，只回传当前一根 OHLCV。
  const minuteResult = !showAll && activeStrategyTimeframe === '1m'
  const dailyTail = useQuery({
    queryKey: QK.screenerDailyTail(candleDate, resultSymbolsKey, eventColors),
    queryFn: () => fetchDailyBatchChunked(dailyKSymbols, 1, eventColors, { asOf: candleDate, latestOnly: true }),
    enabled: hasDailyBatch && minuteResult && !historical,
    refetchInterval: resultPollInterval,
  })
  const klineData = useMemo(() => {
    const base = dailyKVisible ? (klineBatch.data?.data ?? {}) : {}
    if (minuteResult) {
      if (historical) return base
      const live = Object.entries(dailyTail.data?.data ?? {}).flatMap(([symbol, bars]) => {
        const bar = bars.at(-1)
        return bar?.date === candleDate ? [{ ...bar, symbol, candle_events: bar }] : []
      })
      return extendDailyTail(base, live, undefined, eventColors, candleDays)
    }
    if (!includeCandleEvents) return base
    return extendDailyTail(base, displayRows.filter(row => row.candle_events?.date === candleDate), undefined, true, candleDays)
  }, [dailyKVisible, klineBatch.data, minuteResult, historical, dailyTail.data, candleDate, candleDays, eventColors, includeCandleEvents, displayRows])

  // 分时列是否启用 → 决定是否加载批量分时数据 (需 kline.minute.batch 能力)
  const intradayColumn = useMemo(() =>
    columns.find(c => c.source.type === 'builtin' && c.source.key === 'intraday' && c.visible),
    [columns],
  )
  // 分时图依赖分钟K批量数据 (kline.minute.batch), 无数据时开了列也不拉
  const caps = useCapabilities()
  // 全量分钟服务健康 (freshness 契约): 健康时本地分区按配置间隔持续落盘,
  // 分时读本地不受批量上限约束 → 不截断 + prefer_local; 与监控设置页共享缓存
  const refreshStatus = useQuery({
    queryKey: ['minute-refresh-status'],
    queryFn: api.minuteRefreshStatus,
    refetchInterval: 15000,
  })
  const fullMinuteHealthy = !!refreshStatus.data?.healthy
  const hasMinuteBatch = !!caps.data?.capabilities?.['kline.minute.batch']
  const hasFullMinute = !!caps.data?.capabilities?.['intraday.universe']
  const intradayVisible = !!intradayColumn && (hasMinuteBatch || hasFullMinute) && intradayChartVisible

  // 分时数据加载策略 (与自选页一致, 简洁优先):
  //  - 全量加载当前列表 symbol, 但按数据源 batch 上限截断,
  //    超出时只取前 batch 只并提示用户, 避免一次性发太多请求打爆 rpm 配额
  //  - 刷新: minute_intraday_refresh 偏好开启时按用户设定间隔轮询; 否则仅首次加载,
  //    用户可点表头刷新按钮手动更新
  const minuteBatchCap = caps.data?.capabilities?.['kline.minute.batch']?.batch ?? 100
  const realtimeRunning = quoteStatus.data?.running ?? false
  const intradayRefreshEnabled = prefs?.minute_intraday_refresh ?? false
  const intradayRefreshInterval = prefs?.minute_intraday_refresh_interval ?? 6

  const allIntradaySymbols = useMemo(
    () => displayRows.map((r: any) => r.symbol),
    [displayRows],
  )
  // 拉模型 (走批量接口) 才截断到 batch 上限; 全量分钟健康或仅全量分钟时读本地分区无上限
  const intradayTruncated = intradayVisible && hasMinuteBatch && !fullMinuteHealthy && allIntradaySymbols.length > minuteBatchCap
  const intradaySymbols = useMemo(
    () => intradayTruncated ? allIntradaySymbols.slice(0, minuteBatchCap) : allIntradaySymbols,
    [allIntradaySymbols, intradayTruncated, minuteBatchCap],
  )
  const intradayRequestSymbols = useMemo(
    () => [...new Set(intradaySymbols)].sort(),
    [intradaySymbols],
  )
  const symbolsWithinMinuteCap = useMemo(
    () => intradayTruncated ? new Set(intradaySymbols) : null,
    [intradayTruncated, intradaySymbols],
  )

  const intradayAutoRefresh = !historical && intradayRefreshEnabled && realtimeRunning
  const minuteBatch = useMinuteBatchQuery(intradayRequestSymbols, {
    // 共享增量缓存; 切换列表时立即补拉当前标的, 不依赖轮询是否开启。
    enabled: intradayVisible && documentVisible && !!candleDate,
    date: candleDate || undefined,
    preferLocal: fullMinuteHealthy || !hasMinuteBatch,
    // 仅当开启分时刷新偏好 且 盘中实时行情运行时 才轮询 (省 rpm)
    refetchInterval: intradayAutoRefresh
      ? pollingInterval(intradayRefreshInterval * 1000, false, documentVisible) : false,
  })
  const minuteData = intradayVisible ? (minuteBatch.data?.data ?? {}) : {}
  function minuteEmptyLabel(symbol: string) {
    if (symbolsWithinMinuteCap && !symbolsWithinMinuteCap.has(symbol)) return '超出分时加载上限'
    if (caps.isPending || minuteBatch.isFetching) return '分时加载中…'
    if (!hasMinuteBatch && !hasFullMinute) return '分时数据源不可用'
    return minuteBatch.isError ? '分时加载失败' : '当日暂无分时'
  }

  // 扩展列迷你图按本列显示周期读取, 未指定时跟随数据表默认。
  const extChartColumns = useMemo(
    () => columns.filter(c =>
      c.visible && c.source.type === 'ext'
      && (c.extDisplay?.snapshotRender === 'bar' || c.extDisplay?.snapshotRender === 'line'))
      .sort((a, b) => a.id.localeCompare(b.id)),
    [columns],
  )
  const extChartColsKey = extChartColumns
    .map(c => {
      const src = c.source as { configId: string; fieldName: string }
      const granularity = c.extDisplay?.seriesGranularity
        ?? extSchema.data?.items.find(t => t.id === src.configId)?.granularity ?? 'auto'
      return `${src.configId}.${src.fieldName}:${c.extDisplay?.chartDays ?? 10}:${granularity}`
    })
    .join(',')
  const extChartSymbolsKey = useMemo(
    () => [...new Set(displayRows.map((r: any) => r.symbol as string))].sort().join(','),
    [displayRows],
  )
  const extSeriesQuery = useQuery({
    queryKey: QK.extSeries(extChartColsKey, asOf, extChartSymbolsKey),
    queryFn: async () => {
      const symbols = extChartSymbolsKey ? extChartSymbolsKey.split(',') : []
      const entries = await Promise.all(extChartColumns.map(async c => {
        const src = c.source as { type: 'ext'; configId: string; fieldName: string }
        const r = await api.extDataSeries(src.configId, src.fieldName, asOf || undefined, symbols, c.extDisplay?.chartDays || 10, c.extDisplay?.seriesGranularity)
        return [`${src.configId}.${src.fieldName}`, r.items ?? {}] as const
      }))
      return Object.fromEntries(entries) as Record<string, Record<string, [string, number][]>>
    },
    enabled: extChartColumns.length > 0 && extChartSymbolsKey.length > 0,
    staleTime: 5 * 60_000,
    placeholderData: (prev, previousQuery) => previousQuery?.queryKey[1] === extChartColsKey
      && previousQuery.queryKey[2] === (asOf ?? '') ? prev : undefined,
  })
  const extSeriesData = extChartColumns.length ? (extSeriesQuery.data ?? {}) : {}

  // 分时列集合竞价叠加: 左侧窄栏价格/匹配量/未匹配量 (按 asOf 取同日分区)
  const auctionCfg = useAuctionConfig(columns)
  const auctionSymbols = useMemo(() => displayRows.map((r: any) => r.symbol as string), [displayRows])
  const auctionData = useAuctionSeries(auctionCfg, auctionSymbols, asOf)

  // asOf 确定后 + 策略列表就绪 + 策略池非空 → 自动跑一次 (受系统设置开关控制)
  // 缓存命中时秒加载; 未命中时, 仅当 screener_auto_run 开启才自动触发 runAll
  useEffect(() => {
    // ETF 模式无股票盘后缓存/ runAll, 单策略走实时单跑, 不触发 runAll
    // 分钟筛选视图下不跑日线缓存 (切回 全部/日线 视图时本 effect 会重新评估)
    // 与分钟 runAll 互斥: 后端并发 run_all 会崩 Numba, 分钟在跑时先让路,
    // 其结束后 isPending 翻转, 本 effect 重新评估
    if (!scopeReady || !documentVisible || assetType !== 'stock' || tfFilter === '1m' || hs300Enabled) return
    if (runAllMinute.isPending || pendingRun) return
    if (!asOf || strategyPresets.length === 0 || !summaryQuery.isSuccess || runAll.isPending || dailyPoolIds.length === 0) return
    const runKey = buildScreenerRunAllKey(asOf, dailyPoolIds)
    if (runAllDateRef.current === runKey) return
    // 缓存已覆盖当前策略池 → 秒加载, 不触发 runAll
    if (cacheCoversPool) {
      runAllDateRef.current = runKey
      return
    }
    // 未覆盖: 受系统开关控制
    if (!screenerAutoRun) return
    runAllDateRef.current = runKey
    requestRunAll({ date: asOf, strategyIds: missingStrategyIds, ensure: true })
  }, [scopeReady, documentVisible, asOf, strategyPresets.length, summaryQuery.isSuccess, dailyPoolIds, cacheCoversPool, missingStrategyIds, screenerAutoRun, assetType, tfFilter, hs300Enabled, runAll.isPending, runAllMinute.isPending, pendingRun, requestRunAll])

  // 分钟策略自动计算: 结果不落盘后缓存, 每次进入页面/池变化后异步跑一轮点亮卡片。
  // 与日线 runAll 串行 (并发 run_all 会崩 Numba); 分钟卡片不可见 (日线视图) 时不白算。
  useEffect(() => {
    if (!scopeReady || !documentVisible || assetType !== 'stock' || tfFilter === '1d' || hs300Enabled) return
    if (runAll.isPending || runAllPendingRef.current || pendingRun) return
    if (!asOf || strategyPresets.length === 0 || runAllMinute.isPending || minutePoolIds.length === 0) return
    // 同日切回已扫描的组或切到「全部」时，保留已有分钟命中数，只补算新出现的策略。
    if (!screenerAutoRun) return
    const ids = minutePoolIds.filter(id => !minuteRuns.current.has(id))
    if (!ids.length) return
    for (const id of ids) minuteRuns.current.add(id)
    // 分钟视图打开“全部”时已按当前日期和分组请求明细，直接用明细点亮卡片。
    if (showAll && tfFilter === '1m') return
    minuteMutate({ date: asOf, assetType, strategyIds: ids, generation: batchGeneration.current })
  }, [scopeReady, documentVisible, asOf, strategyPresets.length, minutePoolIds, screenerAutoRun, assetType, tfFilter, showAll, hs300Enabled, runAll.isPending, runAllMinute.isPending, pendingRun, minuteMutate])

  // 执行周期由策略自身声明决定: 日线走盘后缓存/单跑, 分钟走本地分钟K分区实时跑
  const presetOptions = (runGeneration: { current: number }) => mutationOptions({
    mutationFn: async ({ id, date, assetType, scope, timeframe: tf, ensure = false }: StrategySession & { id: string; timeframe: '1d' | '1m'; ensure?: boolean }) => {
      const generation = ++runGeneration.current
      // 点击时 setActiveStrategy 尚未生效，必须按目标卡片选列。首屏沿用正在加载的请求。
      let resolve = profileFor
      if (profiles.isPending) {
        const loaded = await qc.ensureQueryData(columnProfilesQuery).catch(() => null)
        // 读取列方案期间可能已经切换卡片、日期或范围，旧请求不应继续进入引擎。
        if (generation !== runGeneration.current) return null
        if (loaded) resolve = createProfileResolver(loaded)
      }
      const requestedExt = fieldsFor(resolve(id).columns)
      const data = await api.screenerRunPreset(id, undefined, date, requestedExt || undefined, assetType, tf, ensure, !!scope)
      if (generation !== runGeneration.current) return null
      if (data.strategy !== id) throw new Error('返回结果与所选策略不一致，请重新运行。')
      checkMembership(data.rows, members)
      return { ...resultForDate(data, date), requestedExt, scope }
    },
    onSuccess: (data, vars) => {
      if (!data) return
      // 单策略重跑后刷新摘要和当前按需明细，避免参数保存后回退到旧缓存。
      if (vars.assetType === 'stock' && !vars.scope && vars.timeframe === '1d' && isSelectedSession(vars)) {
        void invalidateScreenerResults(qc, true, 'cached')
      }
    },
  })
  // 保存另一张卡时只需更新它的命中数，不能替换当前单卡仍在等待的明细订阅。
  const runGeneration = useRef(0)
  const savedGeneration = useRef(0)
  const run = useMutation(presetOptions(runGeneration))
  const savedRun = useMutation(presetOptions(savedGeneration))
  const resetRun = useCallback(() => {
    runGeneration.current += 1
    savedGeneration.current += 1
    run.reset()
    savedRun.reset()
  }, [run.reset, savedRun.reset])
  useEffect(() => subscribeStrategyLibraryChanges(() => {
    // 跨窗口通知没有策略 ID，旧配置的单跑和批算结果均需作废。
    resetRun()
    invalidatePendingBatchRuns()
    setResult(null)
    setHitCounts({})
    setExpiredCounts({})
  }), [resetRun, invalidatePendingBatchRuns])
  const rerunAfterConfigChange = (id: string | null) => {
    if (!id) return
    setResult(prev => prev?.strategy === id ? null : prev)
    clearHitCounts([id])
    setExpiredCounts(prev => {
      if (!(id in prev)) return prev
      const next = { ...prev }
      delete next[id]
      return next
    })
    if (!scopeReady || !asOf || !activePoolIds.includes(id)) return
    // 同一窗口的配置保存不会触发 storage 事件，也要让旧批次响应失效。
    invalidatePendingBatchRuns()
    // 全部视图有活跃的范围批算，设置弹窗会统一刷新它，不另起单跑。
    if (showAll && directBatch) return
    if (activeStrategy === id) {
      // 同卡保存后，旧明细不能在新的单跑结果之后迟到覆盖。跨卡保存则保留当前卡的加载。
      if (hasCachedDetail) {
        void qc.cancelQueries({
          queryKey: QK.screenerCachedResult(id, asOf, extColumnsParam, includeCandleEvents, groupScope),
          exact: true,
        })
      }
    }
    const timeframe = strategyMap.get(id)?.timeframes?.includes('1m') ? '1m' : '1d'
    if (activeStrategy && activeStrategy !== id) {
      savedRun.mutate({ id, date: asOf, assetType, scope, timeframe }, {
        onSuccess: (data, vars) => {
          if (!data || !isSelectedSession(vars)) return
          recordCompleted([id], {})
          setHitCounts(prev => ({ ...prev, [id]: data.total }))
        },
        onError: (error, vars) => {
          if (!isSelectedSession(vars)) return
          clearHitCounts([id])
          recordCompleted([id], { errors: { [id]: error.message } })
        },
      })
    } else run.mutate({ id, date: asOf, assetType, scope, timeframe })
    return 'rerunning' as const
  }
  useEffect(() => {
    resetRun()
    setResult(null)
    setActiveStrategy(null)
    if (!membershipReady) setShowAll(false)
    setPreview(null)
  }, [scope, membershipReady, resetRun])
  useEffect(() => {
    if (!activeStrategy || strategyPool.isLoading || strategyPool.isError || !strategies.isSuccess) return
    if (activePoolIds.includes(activeStrategy)) return
    // 切组或移出池后解除旧卡片订阅，换日时不再单跑隐藏策略。
    resetRun()
    setActiveStrategy(null)
    setResult(null)
  }, [activeStrategy, activePoolIds, strategyPool.isLoading, strategyPool.isError, strategies.isSuccess, resetRun])

  // 命中数和明细订阅同一次运行，切换卡片后迟到的成功响应不能复活旧计数。
  useEffect(() => {
    const vars = run.variables
    if (!vars || vars.assetType !== assetType || vars.scope !== scope || vars.date !== asOf) return
    const selected = vars.id === activeStrategy && !showAll
    if (run.isError) {
      clearHitCounts([vars.id])
      if (selected) setResult(null)
      return
    }
    const data = run.data
    if (!data || data.as_of !== asOf) return
    recordCompleted([vars.id], {})
    setHitCounts(prev => ({ ...prev, [vars.id]: data.total }))
    if (selected) setResult(data)
  }, [run.data, run.isError, run.variables, activeStrategy, asOf, assetType, showAll, scope, recordCompleted, clearHitCounts])

  const rawResultRows = showAll ? allRows : (result?.rows ?? [])
  const readingSelection = run.isPending || singleCachedQuery.isFetching || summaryQuery.isFetching
    || profiles.isPending || runAll.isPending || (!!activeStrategy && pendingRunIds.has(activeStrategy))
  const extFilterPending = useMemo(
    () => hasPendingFilterExtData(rawResultRows, filter, extTables)
      && (showAll ? fullCachedQuery.isFetching : (singleCachedQuery.isFetching || run.isPending || projection.isFetching)),
    [rawResultRows, filter, extTables, showAll, fullCachedQuery.isFetching, singleCachedQuery.isFetching, run.isPending, projection.isFetching],
  )
  const isFilterActive = useMemo(() => filterActive(filter, extTables), [filter, extTables])
  const activeFilterCount = useMemo(() => countActiveFilters(filter, extTables), [filter, extTables])

  const handleRun = (s: ScreenerStrategy) => {
    if (!scopeReady || !asOf || (run.isPending && run.variables.id === s.id && run.variables.date === asOf)) return
    // 缓存命中时不会发起新计算，须主动清除上个卡片的错误和订阅。
    resetRun()
    setActiveStrategy(s.id)
    setShowAll(false)
    if (result?.strategy !== s.id || result.as_of !== asOf) setResult(null)
    const tf = s.timeframes?.includes('1m') ? '1m' as const : '1d' as const
    if (batchFailures[s.id]) {
      setResult(null)
      run.mutate({ id: s.id, date: asOf, assetType, scope, timeframe: tf })
      return
    }
    // ETF 模式无股票盘后缓存、分钟策略走本地分钟分区 → 始终实时单跑。
    if (assetType !== 'stock' || tf === '1m') {
      run.mutate({ id: s.id, date: asOf, assetType, scope, timeframe: tf, ensure: true })
      return
    }
    // 摘要命中时由 singleCachedQuery 按需加载明细；缺失时才单独计算。
    // 查询结果可能已进入缓存，订阅通知还在下一帧。HS300 池过滤结果与全局缓存口径不同，必须实时单跑。
    const summary = summaryQuery.data ?? qc.getQueryData<NonNullable<typeof summaryQuery.data>>(
      QK.screenerSummaryForDate(asOf, pendingRun?.taskId, groupScope),
    )
    if (!hs300Enabled && (summary?.results[s.id]?.as_of === asOf
      || (runAll.isPending && runAll.variables?.date === asOf) || pendingRunIds.has(s.id))) return
    run.mutate({ id: s.id, date: asOf, assetType, scope, timeframe: tf, ensure: true })
  }

  // 自动批算会补齐日线缓存，其余模式直接重算当前打开的策略。
  const handleDateChange = (newDate: string) => {
    if (newDate === asOf || !availableDates.has(newDate)) return
    resetRun()
    setPendingRun(null)
    setPickedDate(newDate === latestDate ? '' : newDate)
    setResult(null)
    if (scopeReady && activeStrategy && activePoolIds.includes(activeStrategy) && !showAll && (hs300Enabled || assetType !== 'stock' || activeStrategyTimeframe === '1m' || !screenerAutoRun)) {
      run.mutate({ id: activeStrategy, date: newDate, assetType, scope, timeframe: activeStrategyTimeframe, ensure: true })
    }
  }

  const dayRestriction = (day: string, weekday: number) => {
    if (weekday === 0 || weekday === 6 || holidays.has(day)) return { reason: '休市' }
    if (day > today) return { reason: '未来日期' }
    if (!availableDates.has(day)) {
      return {
        reason: assetType === 'stock' ? '无本地股票行情' : '无本地 ETF 行情',
        className: 'underline decoration-dotted underline-offset-4',
      }
    }
  }

  const batchAdd = useWatchlistBatchAdd()

  // 自选列表 (用于判断是否在自选中)
  const watchlist = useQuery({
    queryKey: QK.watchlist,
    queryFn: api.watchlistList,
    staleTime: 30_000,
  })
  const watchlistSet = useMemo(() => {
    const symbols = watchlist.data?.symbols ?? []
    return new Set(symbols.map((s: any) => s.symbol))
  }, [watchlist.data])

  // 单只股票加入/移出自选
  const toggleWatchlist = useMutation({
    mutationFn: ({
      symbol,
      action,
      groupId,
    }: {
      symbol: string
      action: 'add' | 'remove'
      groupId?: string | null
    }) => action === 'remove'
      ? api.watchlistRemove(symbol)
      : api.watchlistAdd(symbol, '', groupId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: QK.watchlist })
      qc.invalidateQueries({ queryKey: ['watchlist-enriched'] })
    },
  })

  // 重载策略文件后只刷新当前分组和周期。
  const reloadStrategies = useMutation({
    mutationFn: api.strategyReload,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['screener-strategies'] })
      if (scopeReady && asOf) {
        if (!directBatch) requestRunAll({ date: asOf })
        else if (showAll) void invalidateScreenerResults(qc, true, 'batch')
        else if (activeStrategy && activePoolIds.includes(activeStrategy)) {
          run.mutate({ id: activeStrategy, date: asOf, assetType, scope, timeframe: activeStrategyTimeframe })
        }
      }
      // 文件重载后，分钟策略需要重新扫描。
      minuteRuns.current.clear()
    },
  })

  // 策略监控: 查询规则, 建立 assetType:strategyId → ruleId 映射 (只看 type=strategy 且 enabled)
  const monitorRules = useQuery({ queryKey: QK.monitorRules, queryFn: api.monitorRulesList })
  const strategyMonitorMap = useMemo(() => {
    const m = new Map<string, string>()
    for (const r of monitorRules.data?.rules ?? []) {
      if (r.type === 'strategy' && r.enabled && r.strategy_id) {
        m.set(`${r.asset_type ?? 'stock'}:${r.strategy_id}`, r.id)
      }
    }
    return m
  }, [monitorRules.data])

  const toggleStrategyMonitor = (strategyId: string, strategyName: string) => {
    const existingRuleId = strategyMonitorMap.get(`${assetType}:${strategyId}`)
    if (existingRuleId) {
      // 已监控 → 删除规则
      api.monitorRuleDelete(existingRuleId).then(() =>
        qc.invalidateQueries({ queryKey: QK.monitorRules }),
      )
    } else {
      // 未监控 → 直接创建 type=strategy 规则; 必须带当前页资产类型,
      // 否则 ETF 页点监控会默认 stock, 引擎在股票轮评估, ETF 命中永不告警。
      api.monitorRuleSave({
        id: genRuleId(),
        name: `策略监控 · ${strategyName}`,
        enabled: true,
        type: 'strategy',
        asset_type: assetType,
        scope: 'all',
        symbols: [],
        sector: null,
        strategy_id: strategyId,
        direction: 'entry',
        notify_events: [...DEFAULT_STRATEGY_NOTIFY_EVENTS],
        conditions: [],
        logic: 'or',
        cooldown_seconds: 3600,
        severity: 'info',
        message: '',
      }).then(() => qc.invalidateQueries({ queryKey: QK.monitorRules }))
    }
  }

  const handleBatchAdd = (groupId: string | null) => {
    if (!displayRows.length) return
    const symbols = displayRows.map((r: any) => r.symbol)
    batchAdd.mutate({ symbols, groupId }, {
      onSuccess: (data) => {
        setBatchMsg(`已添加 ${data.added} 只到自选`)
        setTimeout(() => setBatchMsg(''), 3000)
      },
      onError: () => {
        setBatchMsg('添加失败')
        setTimeout(() => setBatchMsg(''), 3000)
      },
    })
  }

  // 策略卡片渲染 (分组分区与平铺共用); 归档/分组在策略池弹窗左侧管理
  const renderPoolCards = (ids: string[]) => ids.map(id => {
    const s = strategyMap.get(id)
    if (!s) return null
    const isMinute = s.timeframes?.includes('1m') ?? false
    const selfRunning = (run.isPending && run.variables.id === s.id) || (savedRun.isPending && savedRun.variables.id === s.id)
    // 分钟批量计算中: 卡片脉冲占位, 算完数字自动点亮
    const minuteRunning = isMinute && runAllMinute.isPending
    return (
      <StrategyCard
        key={s.id}
        name={s.name}
        description={s.description}
        source={s.source}
        active={activeStrategy === s.id}
        count={!scopeReady || batchFailures[id] || (showAll && directBatch && !effectiveResults) ? undefined : hitCounts[id]}
        expiredCount={!scopeReady || batchFailures[id] || hs300Enabled || assetType === 'etf' ? undefined : expiredCounts[id]}
        loading={runAll.isPending}
        computing={pendingRunIds.has(id) || selfRunning || minuteRunning}
        awaitRun={!batchFailures[id] && hitCounts[id] == null && isMinute && !selfRunning && !minuteRunning}
        cardSize={cardSize}
        onRun={() => handleRun(s)}
        disabled={!scopeReady || !asOf || (run.isPending && activeStrategy === s.id)}
        onSettings={() => setSettingsStrategyId(s.id)}
        monitored={strategyMonitorMap.has(`${assetType}:${s.id}`)}
        onToggleMonitor={() => toggleStrategyMonitor(s.id, s.name)}
        timeframeBadge={isMinute ? '分钟' : undefined}
      />
    )
  })

  return (
    <>
      <PageHeader
        title="策略"
        subtitle="基于本地 enriched 表 · 毫秒级 SQL"
        right={
          /* 工具栏 10 组控件总宽会超过标题栏 (窄屏实测溢出 148px)。
             不能靠 overflow-x-auto + 隐藏滚动条 —— 那样右侧按钮被静默裁掉,
             用户既看不到也滚不到 (「创建策略 · AI」曾整块消失)。
             改用 flex-wrap: 空间不足时折到第二行, 全部控件始终可达。
             间距取 1.5 (6px): 1440px 宽下总占位 939+54=993px, 刚好单行放下;
             8px 间距则是 1011px, 会在 1440 只剩一个按钮孤零零折行。 */
          <div className="flex flex-wrap items-center justify-end gap-1.5">
            {/* 资产类型切换: 股票 / ETF (分钟策略 asset_types 仅股票, ETF 列表自然不含) */}
            <div className="flex items-center h-7 rounded-btn border border-border overflow-hidden">
              {(['stock', 'etf'] as const).map(t => (
                <button
                  key={t}
                  onClick={() => {
                    resetRun()
                    setPendingRun(null)
                    setAssetType(t)
                    setActiveStrategy(null)
                    setResult(null)
                    setShowAll(false)
                  }}
                  className={`h-full px-2.5 text-xs font-medium transition-colors
                    cursor-pointer ${assetType === t
                      ? 'bg-accent/10 text-accent'
                      : 'text-muted hover:text-secondary hover:bg-elevated'
                    }`}
                >
                  {t === 'stock' ? '股票' : 'ETF'}
                </button>
              ))}
            </div>
            {/* 周期筛选同时限制自动计算范围 */}
            <div className="flex items-center h-7 rounded-btn border border-border overflow-hidden">
              {(['all', '1d', '1m'] as const).map(tf => (
                <button
                  key={tf}
                  onClick={() => {
                    if (tfFilter === tf) return
                    resetRun()
                    setTfFilter(tf)
                    setActiveStrategy(null); setResult(null); setShowAll(false)
                  }}
                  className={`h-full px-2.5 text-xs font-medium transition-colors cursor-pointer
                    ${tfFilter === tf
                      ? 'bg-accent/10 text-accent'
                      : 'text-muted hover:text-secondary hover:bg-elevated'
                    }`}
                >
                  {tf === 'all' ? '全部' : tf === '1d' ? '日线' : '分钟'}
                </button>
              ))}
            </div>
            <button
              onClick={() => reloadStrategies.mutate()}
              disabled={reloadStrategies.isPending}
              title="重新加载策略并刷新当前分组和周期的结果"
              className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-btn
                border border-border bg-surface text-xs font-medium text-muted
                hover:text-accent hover:border-accent/50 transition-colors cursor-pointer
                disabled:opacity-50 disabled:cursor-wait"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${reloadStrategies.isPending ? 'animate-spin' : ''}`} />
              重载
            </button>
            {tradingDates.data ? (
              <div role="group" aria-label="策略日期" className="inline-flex max-w-full flex-wrap items-center justify-end gap-1.5">
                <div className="inline-flex shrink-0 items-center">
                  <TradingDayArrow direction="previous" date={orderedDates?.[dateIndex - 1]} onChange={handleDateChange} />
                  <DatePicker
                    value={asOf}
                    onChange={handleDateChange}
                    max={today}
                    today={today}
                    getDayRestriction={dayRestriction}
                    hint="休市日置灰，缺行情的日期带点线。"
                    placeholder="暂无可选交易日"
                    buttonClassName="!rounded-none"
                    onOpen={() => { if (tradingDates.isStale) void tradingDates.refetch() }}
                  />
                  <TradingDayArrow direction="next" date={orderedDates?.[dateIndex + 1]} onChange={handleDateChange} />
                </div>
                <button
                  type="button"
                  aria-label="回到最新交易日"
                  disabled={!latestDate || asOf === latestDate}
                  title={latestDate ? `回到最新交易日（${latestDate}）` : '暂无可选交易日'}
                  onClick={() => handleDateChange(latestDate)}
                  className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-input border border-border bg-surface text-secondary
                    enabled:hover:border-accent/50 enabled:hover:text-accent focus-visible:outline-none focus-visible:ring-2
                    focus-visible:ring-inset focus-visible:ring-accent/60 disabled:cursor-not-allowed disabled:text-muted/40"
                >
                  <ChevronLast aria-hidden="true" className="h-4 w-4" />
                </button>
              </div>
            ) : tradingDates.isError ? (
              <button type="button" className="h-7 px-2 text-xs text-accent" onClick={() => void tradingDates.refetch()}>
                交易日读取失败，重试
              </button>
            ) : <span role="status" className="text-xs text-muted">正在读取交易日…</span>}
            {/* 全部切换 */}
            <button
              disabled={!asOf || !scopeReady}
              onClick={() => {
                resetRun()
                setActiveStrategy(null)
                setResult(null)
                setShowAll(!showAll)
              }}
              title={activePoolTab === 'all' ? '显示全部策略个股' : '显示当前分组策略个股'}
              className={`inline-flex items-center justify-center h-7 w-7 rounded-btn border transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed
                ${showAll
                  ? 'border-accent/50 bg-accent/10 text-accent'
                  : 'border-border bg-surface text-muted hover:text-secondary hover:border-accent/40'
                }`}
            >
              <Network className="h-3.5 w-3.5" />
            </button>
            {/* 卡片尺寸切换 */}
            <div className="flex items-center h-7 rounded-btn border border-border overflow-hidden">
              {(['hidden', 'mini', 'normal', 'large'] as const).map(sz => (
                <button
                  key={sz}
                  onClick={() => { setCardSize(sz); storage.screenerCardSize.set(sz) }}
                  className={`h-full px-2 text-[10px] font-medium transition-colors cursor-pointer
                    ${cardSize === sz
                      ? 'bg-accent/10 text-accent'
                      : 'text-muted hover:text-secondary hover:bg-elevated'
                    }`}
                >
                  {sz === 'hidden' ? '隐藏' : sz === 'mini' ? '紧凑' : sz === 'normal' ? '标准' : '详细'}
                </button>
              ))}
            </div>
            {/* 策略库按钮 */}
            <button
              onClick={() => setShowPoolDialog(true)}
              className="inline-flex items-center gap-1.5 h-7 px-3 rounded-btn
                border border-border bg-surface text-xs font-medium text-secondary
                hover:text-accent hover:border-accent/50 transition-colors cursor-pointer"
            >
              <Layers className="h-3.5 w-3.5" />
              策略库
              <span className="ml-0.5 min-w-[28px] h-4 flex items-center justify-center rounded-full bg-accent/15 text-accent text-[10px] font-bold">
                {visiblePool.length}/{strategyPresets.length}
              </span>
            </button>
            {/* 创建叠加策略 */}
            <button
              onClick={() => setShowComposite(true)}
              className="inline-flex items-center gap-1.5 h-7 px-3 rounded-btn
                text-xs font-medium text-teal-400 border border-teal-500/20 bg-teal-500/5
                hover:bg-teal-500/15 transition-colors cursor-pointer"
            >
              <Layers className="h-3.5 w-3.5" />
              叠加策略
            </button>
            {/* 创建策略 */}
            <button
              onClick={() => { setBuilderMode('create'); setShowBuilder(true) }}
              className="inline-flex items-center gap-1.5 h-7 px-3 rounded-btn
                text-xs font-medium text-amber-400 border border-amber-400/20 bg-amber-400/5
                hover:bg-amber-400/15 transition-colors cursor-pointer"
            >
              <Sparkles className="h-3.5 w-3.5" />
              创建策略 · AI
            </button>
            {/* 获取策略（占位，敬请期待）— 暂时隐藏 */}
            {SHOW_STRATEGY_STORE && (
              <button
                onClick={() => setShowStore(true)}
                className="inline-flex items-center gap-1.5 h-7 px-3 rounded-btn
                  border border-border bg-surface text-xs font-medium text-secondary
                  hover:text-accent hover:border-accent/50 transition-colors cursor-pointer"
              >
                <Store className="h-3.5 w-3.5" />
                获取策略
              </button>
            )}
            {/* 默认基础参数: 之后新建策略默认使用的基础过滤配置 */}
            <div className="flex shrink-0 items-center gap-1.5">
              <ResourceTransferButton kind="strategy" />
              <button
                onClick={() => setShowDefaultParams(true)}
                title="默认基础参数 — 新建策略默认使用的基础过滤配置"
                className="inline-flex items-center justify-center h-7 w-7 rounded-btn
                  border border-border bg-surface text-muted
                  hover:text-accent hover:border-accent/50 transition-colors cursor-pointer"
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        }
      />

      <div className="px-8 py-4 space-y-3">
        {/* HS300 动态筛选 — 服务端按官方当前名单过滤单策略运行 */}
        {assetType === 'stock' && (
          <HS300FilterToggle
            enabled={hs300Enabled}
            onChange={enabled => {
              setActiveStrategy(null)
              setShowAll(false)
              setHs300Requested(enabled)
            }}
            memberCount={hs300.count}
            asOf={hs300.asOf}
            source={hs300.source}
            isLoading={hs300.isLoading}
            error={hs300.error?.message ?? null}
            onRefresh={hs300.refresh}
            isRefreshing={hs300.isRefreshing}
          />
        )}
        {assetType === 'stock' && !hs300Enabled && activeStrategy && isHs300Strategy(strategyMap.get(activeStrategy)) && (
          <p role="status" className="text-sm text-amber-500">
            沪深300策略当前按全市场筛选。若只筛选当前成分股，请勾选「只看沪深300」后重新选择策略。
          </p>
        )}

        {/* 策略卡片 */}
        {cardSize !== 'hidden' && (
        <section>
          {strategies.isLoading && <div className="text-sm text-muted">加载中…</div>}
          {!strategies.isLoading && strategies.isError && (
            <div className="flex flex-col items-center gap-2 py-4 text-center border border-dashed border-danger/40 rounded-btn">
              <span className="text-sm text-secondary">策略列表加载失败，请重试；策略池配置本身不受影响。</span>
              <button
                type="button"
                onClick={() => strategies.refetch()}
                disabled={strategies.isFetching}
                className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1 text-xs text-accent transition-colors hover:bg-elevated disabled:opacity-50"
              >
                重试
              </button>
            </div>
          )}
          {poolGroupTabs && (
            <div className="mb-2 flex flex-wrap items-center gap-1 border-b border-border/60 pb-2" role="tablist" aria-label="策略分组">
              <button type="button" role="tab" aria-selected={activePoolTab === 'all'} onClick={() => changePoolGroupTab('all')}
                className={cn('rounded-btn px-2.5 py-1 text-[11px] transition-colors', activePoolTab === 'all' ? 'bg-accent/10 font-medium text-accent' : 'text-secondary hover:bg-elevated hover:text-foreground')}>
                全部<span className="ml-1 tabular-nums text-muted">{displayPool.length}</span>
              </button>
              {poolGroupTabs.map(tab => (
                <button key={tab.key} type="button" role="tab" aria-selected={activePoolTab === tab.key} onClick={() => changePoolGroupTab(tab.key)}
                  className={cn('rounded-btn px-2.5 py-1 text-[11px] transition-colors', activePoolTab === tab.key ? 'bg-accent/10 font-medium text-accent' : 'text-secondary hover:bg-elevated hover:text-foreground')}>
                  {tab.name}<span className="ml-1 tabular-nums text-muted">{tab.ids.length}</span>
                </button>
              ))}
            </div>
          )}
          {!strategies.isLoading && !strategies.isError && activePoolIds.length === 0 && (
            <div className="py-4 text-center border border-dashed border-border rounded-btn">
              <div className="text-sm text-muted">
                {activeGroup?.empty
                  ? <>本组暂无已选策略<button type="button" className="ml-2 text-accent hover:underline" onClick={() => setShowPoolDialog(true)}>打开策略库</button></>
                  : pool.length === 0
                    ? '策略池为空，点击右上角「策略库」按钮添加策略'
                    : '当前周期下没有策略，请切换周期或分组'}
              </div>
              {/* 池空时补文档入口: 用户此刻最需要的是「怎么造一个策略」, 而文档路径
                  在界面上不可发现 —— 补上下文提到的三份指南, 与其它页引用 docs 同款
                  (等宽文本而非链接: 这些是仓库内文件, 浏览器里点不开)。 */}
              {!activeGroup && pool.length === 0 && (
                <div className="mt-2 flex flex-wrap items-center justify-center gap-x-1.5 gap-y-1 text-[11px] leading-relaxed text-muted/80">
                  <span>自己写策略看</span>
                  <code className="rounded bg-elevated/70 px-1 py-px font-mono text-[10px] text-secondary">docs/strategy.md</code>
                  <span>（三种扩展方式：自定义信号 / AI 生成 / 手写代码）</span>
                  <span className="text-border" aria-hidden="true">·</span>
                  <span>用 AI 迭代已有策略看</span>
                  <code className="rounded bg-elevated/70 px-1 py-px font-mono text-[10px] text-secondary">docs/strategy-iteration.md</code>
                </div>
              )}
            </div>
          )}
          <div className={cardWrapCls(cardSize)}>{renderPoolCards(activePoolIds)}</div>
        </section>
        )}

        {/* 结果 */}
        <section>
          {failedIds.length > 0 && (
            <div role="alert" className="mb-3 max-h-48 overflow-y-auto rounded-btn border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger">
              <p className="font-medium">{asOf} 有 {failedIds.length} 条策略计算失败</p>
              <ul className="mt-1 space-y-1">
                {failedIds.map(id => (
                  <li key={id} className="flex items-start gap-3">
                    <span className="min-w-0 flex-1 break-words">「{strategyIdToName[id]}」{batchFailures[id]}</span>
                    <button type="button" className="shrink-0 underline disabled:opacity-50"
                      aria-label={`重试${strategyIdToName[id]}`}
                      disabled={!scopeReady || run.isPending || pendingRunIds.has(id) || runAll.isPending || runAllMinute.isPending}
                      onClick={() => handleRun(strategyMap.get(id)!)}>重试</button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {showAll && !effectiveResults && (profiles.isPending || fullCachedQuery.isFetching) && (
            <div role="status" className="py-8 text-center text-sm text-muted">
              {profiles.isPending ? '正在读取列方案…' : `正在读取 ${asOf} 的策略结果…`}
            </div>
          )}
          {showAll && scopeReady && !effectiveResults && fullCachedQuery.isError && (
            <div role="alert" className="flex items-center gap-2 text-sm text-danger">
              {asOf} 的策略结果读取失败。{fullCachedQuery.error.message}
              <button type="button" className="text-accent" onClick={() => void fullCachedQuery.refetch()}>重试</button>
            </div>
          )}
          {run.isError && (
            <div className="text-sm text-danger bg-danger/10 border border-danger/30 rounded-btn px-3 py-2">
              {String((run.error as any).message)}
            </div>
          )}
          {!showAll && !result && !run.isError && hasCachedDetail && singleCachedQuery.isError && (
            <div role="alert" className="flex items-center gap-2 text-sm text-danger">
              {asOf} 的策略结果读取失败。{singleCachedQuery.error.message}
              <button type="button" className="text-accent" onClick={() => void singleCachedQuery.refetch()}>重试</button>
            </div>
          )}

          {(showAll ? !!effectiveResults : !!result) && (
            <motion.div
              key={showAll ? `all-${asOf}` : `${result!.as_of}-${result!.strategy}`}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
              className="space-y-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-medium text-foreground flex flex-wrap items-center gap-2">
                  {!showAll && activeStrategy && (
                    <span className="text-secondary">{strategyIdToName[activeStrategy] ?? ''}</span>
                  )}
                  <TrendingUp className="h-4 w-4 text-accent" />
                  {showAll ? (activePoolTab === 'all' ? '全部' : '本组') : ''}命中 <span className="text-accent num">{displayRows.length}</span> 只
                  {isFilterActive && displayRows.length !== (showAll ? allRows.length : result!.total) && (
                    <span className="text-muted text-xs">/ {showAll ? allRows.length : result!.total}</span>
                  )}
                  <span className="text-[11px] text-muted font-normal">
                    · <time dateTime={asOf}>{asOf}</time> · {activePoolIds.length} 策略
                    {!showAll && activePoolIds.length > 0 && (
                      <> · 共 {activePoolIds.reduce((sum, id) => sum + (hitCounts[id] ?? 0), 0)} 只</>
                    )}
                  </span>
                  {runAll.isPending && (
                    <span className="text-[11px] text-muted animate-pulse">扫描中…</span>
                  )}
                </h2>
                <div className="flex flex-wrap items-center gap-3">
                  {(showAll ? allRows.length > 0 : !!result?.rows.length) && (
                    <div className="inline-flex items-stretch h-7 rounded-btn border border-border bg-surface overflow-hidden">
                      <button
                        onClick={() => setShowFilter(v => !v)}
                        className={`inline-flex items-center gap-1.5 px-2.5 text-xs font-medium transition-colors duration-150 cursor-pointer
                          ${isFilterActive
                            ? 'bg-accent/15 text-accent'
                            : showFilter
                              ? 'bg-accent/8 text-accent'
                              : 'text-secondary hover:bg-elevated hover:text-foreground'
                          }`}
                      >
                        <Filter className="h-3 w-3" />
                        条件过滤
                        {isFilterActive && (
                          <span className="bg-accent text-white rounded-full min-w-4 h-4 px-1 flex items-center justify-center text-[10px] font-bold leading-none">
                            {activeFilterCount}
                          </span>
                        )}
                      </button>
                      {hasAnyFilterConfig(filter) && (
                        <>
                          <span className="w-px self-stretch my-1 bg-border" />
                          <button
                            onClick={() => setFilter({ ...defaultFilter, boards: [], conditions: [] })}
                            title="清空条件过滤"
                            className="inline-flex items-center gap-1 px-2 text-muted
                              hover:bg-danger/10 hover:text-danger transition-colors duration-150 cursor-pointer"
                          >
                            <RotateCcw className="h-3 w-3" />
                          </button>
                        </>
                      )}
                    </div>
                  )}
                  {displayRows.length > 0 && (
                    <WatchlistAddMenu
                      onSelect={handleBatchAdd}
                      disabled={batchAdd.isPending}
                      align="right"
                      title="批量加自选"
                      ariaLabel="批量加入自选"
                      triggerClassName="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-btn
                        border border-accent/40 bg-accent/10 text-accent text-xs font-medium
                        hover:bg-accent/20 disabled:opacity-50 transition-colors duration-150 cursor-pointer"
                    >
                      <Star className="h-3 w-3" />
                      {batchAdd.isPending ? '添加中…' : '批量加自选'}
                    </WatchlistAddMenu>
                  )}
                  <button
                    onClick={() => profiles.isError ? void profiles.refetch() : setCustomizerOpen(true)}
                    disabled={profiles.isFetching}
                    title="列表配置"
                    aria-label={profiles.isError ? '列方案读取失败，点击重试' : '列表配置'}
                    className={`inline-flex items-center justify-center gap-1.5 h-7 px-2 rounded-btn border text-xs font-medium transition-colors cursor-pointer disabled:opacity-60
                      ${customizerOpen
                        ? 'border-accent/50 bg-accent/10 text-accent'
                        : 'border-border bg-surface text-secondary hover:text-accent hover:border-accent/50'
                      }`}
                  >
                    <Settings2 className="h-3.5 w-3.5 shrink-0" />
                    <span title={activeProfile.name} className={cn('truncate max-w-32', profiles.isError && 'text-warning')}>
                      {profiles.isFetching ? '读取列方案…' : profiles.isError ? '列方案读取失败，重试' : activeProfile.name}
                    </span>
                  </button>
                  {batchMsg && (
                    <span className="text-xs text-accent animate-pulse">{batchMsg}</span>
                  )}
                  {!showAll && result && result.elapsed_ms > 0 && (
                    <div className="flex items-center gap-2 text-xs text-muted">
                      <Clock className="h-3 w-3" />
                      <span className="num">{result.elapsed_ms.toFixed(1)} ms</span>
                    </div>
                  )}
                  {/* 分时截断提示: 超数据源批量上限时在工具栏内联显示, 可关闭 */}
                  {intradayTruncated && !intradayCapDismissed && (
                    <span className="inline-flex items-center gap-1 text-xs text-warning/90">
                      分时仅前 {minuteBatchCap}/{allIntradaySymbols.length} · 受数据源批量上限限制
                      <button
                        type="button"
                        onClick={() => setIntradayCapDismissed(true)}
                        className="text-warning/50 hover:text-warning transition-colors"
                        title="关闭提示"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </span>
                  )}
                </div>
              </div>

              {(projection.isError || (!showAll && result && result.requestedExt !== extColumnsParam && hasCachedDetail && singleCachedQuery.isError)) && (
                <div role="alert" className="flex gap-2 text-xs text-warning">
                  扩展字段读取失败
                  <button className="text-accent" onClick={() => projection.isError ? void projection.refetch() : void singleCachedQuery.refetch()}>重试</button>
                </div>
              )}
              {/* 条件过滤面板: 只要原始结果有数据就显示 (哪怕滤完后为空, 用户才能改条件) */}
              {showFilter && (showAll ? allRows.length > 0 : !!result?.rows.length) && (
                <FilterPanel
                  value={filter}
                  onChange={setFilter}
                  onClose={() => setShowFilter(false)}
                  onReset={() => setFilter({ ...defaultFilter, boards: [], conditions: [] })}
                  extTables={extTables}
                  extSchemaLoading={extSchema.isLoading}
                  extSchemaError={extSchema.isError}
                  extDataLoading={extFilterPending}
                />
              )}

              {showAll && effectiveResults && Object.keys(effectiveResults).length === 0 ? (
                <EmptyState icon={ScanSearch} title={`${asOf} 暂无已计算的策略结果`} hint="点击策略卡片可以计算该交易日的结果。" />
              ) : displayRows.length === 0 ? (
                <EmptyState
                  icon={ScanSearch}
                  title={extFilterPending ? '正在加载扩展字段…' : isFilterActive ? '过滤后无命中' : `${asOf} 无命中`}
                  hint={extFilterPending
                    ? '正在按当前过滤条件拉取扩展数据，请稍候。'
                    : isFilterActive
                      ? '当前条件过滤过严或所选扩展字段缺失数据，试试调整、暂停或清空条件。'
                      : '该交易日没有符合当前策略条件的标的。'}
                />
              ) : (
                <>
                  <ScreenerTable
                    rows={displayRows}
                    columns={columns}
                    strategyIdToName={strategyIdToName}
                    symbolStrategyMap={symbolStrategyMap}
                    activeStrategy={activeStrategy}
                    activeSymbol={preview?.symbol}
                    watchlistSet={watchlistSet}
                    onPreview={(symbol, name, navList) => setPreview({ symbol, name, navList, date: asOf })}
                    onAddToWatchlist={(symbol, groupId) => toggleWatchlist.mutate({ symbol, action: 'add', groupId })}
                    onRemoveFromWatchlist={symbol => toggleWatchlist.mutate({ symbol, action: 'remove' })}
                    watchlistPending={toggleWatchlist.isPending}
                    klineData={klineData}
                    historicalCandleDate={historical && klineBatch.isSuccess && !klineBatch.isPlaceholderData ? candleDate : undefined}
                    dailyKChartVisible={dailyKChartVisible}
                    onToggleDailyKChart={toggleDailyKChart}
                    minuteData={minuteData}
                    minuteEmptyLabel={historical ? minuteEmptyLabel : undefined}
                    intradayChartVisible={intradayChartVisible}
                    onToggleIntradayChart={toggleIntradayChart}
                    intradayAutoRefresh={intradayAutoRefresh}
                    onRefreshIntraday={() => minuteBatch.refetch()}
                    intradayRefreshing={minuteBatch.isFetching}
                    intradayYMode={intradayYMode}
                    onToggleIntradayYMode={toggleIntradayYMode}
                    assetType={assetType}
                    strategyTagsExpanded={strategyTagsExpanded}
                    onToggleStrategyTags={toggleStrategyTags}
                    sort={sort}
                    onSortToggle={toggle}
                    extSeriesData={extSeriesData}
                    auctionData={auctionData}
                  />
                </>
              )}
            </motion.div>
          )}

          {!showAll && scopeReady && asOf && !result && !run.isError && (!hasCachedDetail || !singleCachedQuery.isError) && activeStrategy && (
            <div role="status" className="py-8 text-center text-sm text-muted">
              {readingSelection ? (profiles.isPending ? '正在读取列方案…' : `正在读取 ${asOf} 的策略结果…`) : (
                <button type="button" className="text-accent" onClick={() => run.mutate({
                  id: activeStrategy, date: asOf, assetType, scope, timeframe: activeStrategyTimeframe, ensure: true,
                })}>计算 {asOf} 的策略结果</button>
              )}
            </div>
          )}
          {!activeGroup?.empty && !showAll && !activeStrategy && !result && !run.isPending && !run.isError && (
            <div className="flex flex-col items-center justify-center py-16 gap-4">
              <div className="w-16 h-16 rounded-2xl bg-accent/5 border border-border flex items-center justify-center">
                <ScanSearch className="h-7 w-7 text-accent/40" />
              </div>
              <div className="flex flex-col items-center gap-1.5">
                {/* 池空时没有卡片可点, 原文案「点击策略卡片」会指向不存在的操作 */}
                {pool.length === 0 ? (
                  <>
                    <span className="text-sm text-secondary">还没有策略，先添加或创建一个</span>
                    <span className="text-[11px] text-muted">用右上角「创建策略 · AI」生成，或按上方文档手写</span>
                  </>
                ) : (
                  <>
                  <span className="text-sm text-secondary">{tradingDates.data && !asOf ? '暂无可选交易日，请先同步行情' : '点击策略卡片查看策略结果'}</span>
                  </>
                )}
              </div>
            </div>
          )}
        </section>
      </div>

      {customizerOpen && profiles.data && (
        <Suspense fallback={<div role="status" className="fixed inset-0 z-50 grid place-items-center bg-black/40 text-sm text-foreground">正在打开列表配置…</div>}>
          <ColumnProfilesDialog
            initial={profiles.data}
            currentId={showAll ? null : activeStrategy}
            strategies={strategies.data?.presets ?? []}
            pool={pool}
            groups={groups}
            metaMap={metaMap}
            onClose={closeCustomizer}
          />
        </Suspense>
      )}

      <StockPreviewDialog
        symbol={preview?.symbol ?? null}
        strategyDate={preview?.date}
        name={preview?.name}
        onClose={closePreview}
        navList={preview?.navList}
        onNavigate={(symbol, name) => setPreview(prev => prev && { ...prev, symbol, name })}
      />

      <DefaultStrategyParamsDialog
        show={showDefaultParams}
        onClose={() => setShowDefaultParams(false)}
        onApplied={ids => {
          // 沪深300和分钟单卡片没有查询缓存，需显式重跑已成功更新的当前策略。
          if (!showAll && activeStrategy && ids.includes(activeStrategy)) return rerunAfterConfigChange(activeStrategy)
        }}
      />

      <StrategySettingsDialog
        key={settingsStrategyId}
        strategyId={settingsStrategyId}
        onClose={() => setSettingsStrategyId(null)}
        onRemoveFromPool={settingsStrategyId && pool.includes(settingsStrategyId)
          ? () => removeFromPool(settingsStrategyId, `「${strategyIdToName[settingsStrategyId] ?? settingsStrategyId}」已移出，可在策略库重新勾选`)
          : undefined}
        onSaved={() => rerunAfterConfigChange(settingsStrategyId)}
        onAiModify={async () => {
          if (!settingsStrategyId) return
          try {
            const [src, detail] = await Promise.all([
              api.strategyGetSource(settingsStrategyId),
              api.strategyGet(settingsStrategyId),
            ])
            storage.strategyModify.set({
              name: detail.name ?? '',
              description: detail.description ?? '',
              direction: 'long',
              rules: storage.strategyRules.get({})[settingsStrategyId] ?? '',
              code: src.code, step: 2, strategyId: settingsStrategyId, source: src.source as any,
            })
            setSettingsStrategyId(null)
            setBuilderMode('modify')
            setShowBuilder(true)
          } catch {}
        }}
        onDeleted={() => {
          if (settingsStrategyId) {
            handleStrategyDeleted(settingsStrategyId)
            const rules = storage.strategyRules.get({})
            delete rules[settingsStrategyId]; storage.strategyRules.set(rules)
            qc.invalidateQueries({ queryKey: ['screener-strategies'] })
          }
        }}
      />

      {showPoolDialog && (
        <StrategyPoolDialog
          pool={strategyPool}
          emptyGroups={{ visible: visibleEmptyGroups, onChange: changeEmptyGroupVisibility }}
          onAdded={(addedIds) => {
            // 新勾选的日线策略立即自动扫描, 免去手动点刷新; 纯排序/归档/删除不重跑
            if (assetType === 'stock' && addedIds.length > 0 && !hs300Enabled) {
              const addedDaily = addedIds.filter(
                id => !(strategyMap.get(id)?.timeframes?.includes('1m') ?? false),
              )
              if (addedDaily.length > 0) requestRunAll({ date: asOf, strategyIds: addedDaily, ensure: true })
            }
          }}
          onClose={() => setShowPoolDialog(false)}
        />
      )}
      <StrategyBuilderDialog
        open={showBuilder}
        onClose={() => setShowBuilder(false)}
        mode={builderMode}
        existingStrategyIds={allStrategyIds}
        onSavedId={async (id, researchOnly) => {
          if (researchOnly) {
            // AI 策略保存为 research_only 草稿, 不进入策略池, 提示用户去策略池发布
            toast('AI 策略已保存为草稿，请在策略池「AI」标签发布后使用', 'success')
            return
          }
          const data = await qc.fetchQuery({ queryKey: [...QK.screenerStrategies('all'), 'all'], queryFn: () => api.screenerStrategies(undefined, 'all'), staleTime: 0 })
          if (!data.presets.some(s => s.id === id)) {
            throw new Error(`策略 ${id} 已保存但未加载，请检查策略代码`)
          }
          const preset = data.presets.find(s => s.id === id)
          addToPool(id)
          // 新建策略为日线时立即扫描, 免去手动点刷新 (分钟策略仍手动单跑)
          if (assetType === 'stock' && preset && !preset.timeframes?.includes('1m')) {
            const nextPool = [...new Set([...pool, id])]
            const nextDailyPool = nextPool.filter(
              poolId => poolId === id || !(strategyMap.get(poolId)?.timeframes?.includes('1m') ?? false),
            )
            scheduleDailyPoolRun(nextDailyPool, [id], { allowSameKey: true })
          }
        }}
      />

      <CompositeStrategyDialog
        open={showComposite}
        onClose={() => setShowComposite(false)}
        onSavedId={async id => {
          const data = await qc.fetchQuery({ queryKey: [...QK.screenerStrategies('all'), 'all'], queryFn: () => api.screenerStrategies(undefined, 'all'), staleTime: 0 })
          // 新建叠加策略为日线时立即扫描, 免去手动点刷新 (分钟策略仍手动单跑)
          const preset = data.presets.find(s => s.id === id)
          if (!preset) throw new Error('策略库暂未加载新建的叠加策略')
          addToPool(id)
          if (assetType === 'stock' && !preset.timeframes?.includes('1m')) {
            const nextPool = [...new Set([...pool, id])]
            const nextDailyPool = nextPool.filter(
              poolId => poolId === id || !(strategyMap.get(poolId)?.timeframes?.includes('1m') ?? false),
            )
            scheduleDailyPoolRun(nextDailyPool, [id], { allowSameKey: true })
          }
        }}
      />

      <StrategyStoreDialog
        open={showStore}
        onClose={() => setShowStore(false)}
      />
    </>
  )
}
