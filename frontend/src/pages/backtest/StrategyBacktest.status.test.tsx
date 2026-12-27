// @vitest-environment jsdom
// 回归: 预热/同步/修复期间 (stats_pending / indicators_ready=false) 统计为 null 是未知态,
// 不得误判"缺少指标数据"禁用运行回测按钮 (同 Dashboard 的 warmup 误判一族);
// 真实统计就绪且确无数据时仍要禁用 + 提示。
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { StrategyBacktest } from './StrategyBacktest'
import { strategyResultCandidate } from './researchCandidates'
import type { DataStatus, ResearchCandidate, StrategyBacktestResult, StrategyDetail } from '@/lib/api'
import { startBacktest, useBacktestTask } from '@/lib/backtestTask'
import { storage } from '@/lib/storage'
import { QK } from '@/lib/queryKeys'
import { waitForReact } from '@/test/waitForReact'
import { PRO_DYNAMIC_PRICE_PROVIDER } from '@/lib/engineJobTypes'

vi.mock('@/lib/api', () => ({
  api: {
  dataStatus: vi.fn(),
  enginePriceViews: vi.fn(),
  dataIntegrity: vi.fn(async () => ({ report: null, blocking_assets: [], data_revisions: {} })),
  screenerStrategies: vi.fn(async () => ({ presets: [] })),
  strategyGet: vi.fn(async () => ({})),
  watchlistList: vi.fn(async () => ({ items: [] })),
  watchlistGroups: vi.fn(async () => ({ groups: [] })),
  positionPolicyList: vi.fn(async () => ({ policies: [] })),
  etfSyncStatus: vi.fn(async () => ({ config: { allow_network: true, actions_source: 'route' }, direct_sources: [] })),
  factorColumns: vi.fn(async () => ({ columns: [] })),
  factorLibrary: vi.fn(async () => ({ factors: [] })),
  instrumentSearch: vi.fn(async () => ({ results: [] })),
  customSignalsList: vi.fn(async () => ({ signals: [] })),
  customSignalsOptions: vi.fn(async () => ({ fields: [], operators: [] })),
  extDataList: vi.fn(async () => ({ items: [] })),
  capabilities: vi.fn(async () => ({ capabilities: {} })),
  settings: vi.fn(async () => ({ onboarding_completed: true, mode: 'api_key', has_tickflow_key: true })),
  preferences: vi.fn(async () => ({})),
  dataSources: vi.fn(async () => []),
  regimeRecompute: vi.fn(async () => ({ ok: true, computed: 0 })),
  strategySaveConfig: vi.fn(async () => ({ ok: true })),
  strategyPatchConfig: vi.fn(async () => ({ ok: true })),
  researchCandidateCreate: vi.fn(async () => ({})),
  hs300Current: vi.fn(async () => ({
    count: 1, as_of: '2026-12-21', source: 'csindex', fetched_at: new Date().toISOString(),
    members: [{ symbol: '600001.SH', name: 'A' }],
  })),
  },
  REGIME_STATE_LABELS: { strong: '强势' } as Record<string, string>,
  REGIME_STATE_COLORS: {} as Record<string, string>,
}))
vi.mock('@/lib/backtestTask', () => ({
  startBacktest: vi.fn(),
  stopBacktest: vi.fn(async () => {}),
  tryReconnect: vi.fn(() => false),
  clearBacktest: vi.fn(),
  useBacktestTask: vi.fn(),
}))

let host: HTMLDivElement
let root: Root
let client: QueryClient

beforeEach(async () => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  sessionStorage.clear()
  localStorage.clear()
  vi.mocked(startBacktest).mockClear()
  const { api } = await import('@/lib/api')
  vi.mocked(api.strategyPatchConfig).mockClear()
  vi.mocked(api.enginePriceViews).mockResolvedValue([])
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [], load_errors: [], legacy_migration: undefined })
  vi.mocked(useBacktestTask).mockReturnValue(null)
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
})

afterEach(async () => {
  vi.useRealTimers()
  await act(async () => root.unmount())
  client.clear()
  host.remove()
  vi.restoreAllMocks()
})

const busy = {
  indicators_ready: false, stats_pending: true,
  daily: null, enriched: null, etf_enriched: null,
} as unknown as DataStatus
const readyNoData = {
  indicators_ready: true, stats_pending: false,
  daily: null, enriched: null, etf_enriched: null,
} as unknown as DataStatus

async function renderPage() {
  const errors: unknown[] = []
  const spy = vi.spyOn(console, 'error').mockImplementation((...args) => { errors.push(args) })
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}><StrategyBacktest /></QueryClientProvider></MemoryRouter>,
  ))
  await act(async () => { await new Promise(r => setTimeout(r, 80)) })
  spy.mockRestore()
  return errors
}

function runButton(): HTMLButtonElement | undefined {
  return [...host.querySelectorAll('button')].find(b => b.textContent?.includes('运行回测'))
}

it('叠加条件为空时隐藏回测过滤摘要', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(useBacktestTask).mockReturnValue({
    id: 1, isPending: false, progress: null, error: null, reconnecting: false,
    result: {
      run_id: 'empty-overlay',
      config: { overrides: { overlay_filter: [] } },
      strategy_info: { id: 'grouped', name: '观察组策略' } as StrategyBacktestResult['strategy_info'],
      stats: {}, equity_curve: [], drawdown_curve: [], trades: [], per_symbol_stats: [],
      elapsed_ms: 1, error: null,
    },
  })
  await renderPage()
  const filter = [...host.querySelectorAll('button')]
    .find(button => button.textContent?.startsWith('回测过滤'))!.parentElement!
  const unlabelledText = [...filter.childNodes]
    .filter(node => node.nodeType === Node.TEXT_NODE).map(node => node.textContent?.trim())
  expect(unlabelledText).not.toContain('0')
  expect(filter.textContent).not.toContain('本次回测过滤')
})

it('预热/同步期间统计为 null: 不提示缺数据, 回测按钮可用', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)

  const errors = await renderPage()
  // 核心误判: busy 未知态不得显示"缺少指标数据"横幅 (backtestDataUnavailable=false,
  // 按钮的 disabled 另受"未选策略"影响, 不在此断言)
  expect(host.textContent).not.toContain('缺少股票指标数据')
  // 渲染期 TypeError 防线 (与数据页崩溃修复同族守护)
  expect(errors.some(e => String(e).includes('TypeError'))).toBe(false)
})

it('真实统计就绪且确无数据: 提示缺数据并禁用回测', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(readyNoData)

  await renderPage()
  expect(host.textContent).toContain('缺少股票指标数据')
  expect(runButton()!.disabled).toBe(true)
})

const libraryStrategies = [
  { id: 'grouped', name: '观察组策略', source: 'custom', library: { group: 'g', group_name: '观察组', archived: false } },
  { id: 'ungrouped', name: '未分组策略', source: 'custom' },
  { id: 'archived', name: '归档策略', source: 'ai', library: { group: 'g', group_name: '观察组', archived: true } },
] as unknown as StrategyDetail[]

async function loadStrategyCandidate(config: Record<string, unknown>, minute = false, saved: Record<string, unknown> = {}, detail: Partial<StrategyDetail> = {}) {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], execution_backend: minute ? 'minute_filter' : 'polars_expr',
    params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: [minute ? '1m' : '1d'], ...detail,
  } as StrategyDetail)
  storage.strategyBacktestLast.set({
    selectedStrategy: 'grouped', hs300Enabled: true, positionSizing: 'policy', positionPolicyId: 'stale',
    fees: '9', stampTax: '2', maxExposure: '57', initialCapital: '345000', slippage: '16',
    maxPositions: '7', holdingDays: '4', entryFill: 'close_t', exitFill: 'close_t', ...saved,
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  const candidate = strategyResultCandidate({
    run_id: 'saved', config: { strategy_id: 'grouped', ...config }, stats: {}, elapsed_ms: 0,
    equity_curve: [], drawdown_curve: [], trades: [], per_symbol_stats: [], error: null,
    strategy_info: {
      id: 'grouped', name: '观察组策略', description: '', source: 'custom', entry_signals: [], exit_signals: [],
      stop_loss: null, take_profit: null, trailing_stop: null, trailing_take_profit_activate: null,
      trailing_take_profit_drawdown: null, score_min: null, score_max: null, max_hold_days: null,
    },
  }) as ResearchCandidate
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}><StrategyBacktest loadCandidate={candidate} /></QueryClientProvider></MemoryRouter>,
  ))
  vi.mocked(startBacktest).mockClear()
  return candidate
}

const composite: Partial<StrategyDetail> = {
  source: 'composite', execution_backend: 'composite',
  composite_children: [{ id: 'chosen', weight: 0.75, name: '已选策略', source: 'custom' }],
}

async function selectStrategy(id: string) {
  await act(async () => host.querySelector<HTMLButtonElement>('button[aria-label="选择策略"]')!.click())
  await act(async () => document.querySelector<HTMLButtonElement>(`[data-strategy-option="${id}"]`)!.click())
}

const refreshedStrategy = {
  ...libraryStrategies[1], ...composite,
  composite_children: [{ id: 'other', weight: 0.4, name: '另一策略', source: 'custom' }],
  params: [], params_defaults: { period: 21 }, basic_filter: {}, scoring: {}, scoring_directions: {},
  entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1d'], stop_loss: -0.05,
} as StrategyDetail

async function retryStrategyDetail() {
  await act(async () => [...host.querySelectorAll('button')].find(b => b.textContent === '重试加载策略详情')!.click())
  await waitForReact(() => expect(runButton()!.disabled).toBe(false))
  await act(async () => runButton()!.click())
}

it('切换策略后详情失败时禁止提交旧组合，重试成功只使用新策略参数与权重', async () => {
  const { api } = await import('@/lib/api')
  await loadStrategyCandidate({ params: { stale: 3 }, overrides: { stop_loss: -0.12 } }, false, {}, composite)
  vi.mocked(api.strategyGet).mockRejectedValueOnce(new Error('加载中断')).mockResolvedValueOnce(refreshedStrategy)
  await selectStrategy('ungrouped')
  await waitForReact(() => expect(client.getQueryState(QK.strategyDetail('ungrouped'))?.status).toBe('error'))
  await act(async () => runButton()!.click())
  expect(startBacktest).not.toHaveBeenCalled()
  expect(runButton()!.disabled).toBe(true)
  await retryStrategyDetail()
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'ungrouped', params: { period: 21 },
    overrides: expect.objectContaining({ stop_loss: -0.05, children: [{ strategy_id: 'other', weight: 0.4 }] }),
  }))
})

it('后台刷新策略详情失败后禁止运行和应用旧缓存，重试成功后使用新配置', async () => {
  const { api } = await import('@/lib/api')
  await loadStrategyCandidate({ overrides: { stop_loss: -0.12 } }, false, {}, composite)
  const buttons = () => [...host.querySelectorAll('button')]
  await act(async () => buttons().find(b => b.textContent?.startsWith('回测配置'))!.click())
  expect(buttons().find(b => b.textContent === '应用到策略')?.disabled).toBe(false)
  vi.mocked(api.strategyGet).mockRejectedValueOnce(new Error('加载中断')).mockResolvedValueOnce({ ...refreshedStrategy, id: 'grouped' })
  await act(async () => client.invalidateQueries({ queryKey: QK.strategyDetail('grouped') }))
  await waitForReact(() => expect(client.getQueryState(QK.strategyDetail('grouped'))?.status).toBe('error'))
  await act(async () => buttons().find(b => b.textContent === '应用到策略')?.click())
  expect(api.strategyPatchConfig).not.toHaveBeenCalled()
  expect(runButton()!.disabled).toBe(true)
  await retryStrategyDetail()
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'grouped', params: { period: 21 },
    overrides: expect.objectContaining({ stop_loss: -0.05, children: [{ strategy_id: 'other', weight: 0.4 }] }),
  }))
})

it('切换命中旧策略缓存时等待最新详情，切回原策略恢复其参数与组合', async () => {
  const { api } = await import('@/lib/api')
  await loadStrategyCandidate({}, false, {}, { ...composite, params_defaults: { lookback: 8 } })
  client.setQueryData(QK.strategyDetail('ungrouped'), refreshedStrategy)
  let resolveDetail!: (detail: StrategyDetail) => void
  vi.mocked(api.strategyGet).mockReturnValueOnce(new Promise(resolve => { resolveDetail = resolve }))
  await selectStrategy('ungrouped')
  expect(runButton()!.disabled).toBe(true)
  expect([...host.querySelectorAll('button')].find(b => b.textContent?.startsWith('回测配置'))!.disabled).toBe(true)
  await selectStrategy('grouped')
  await act(async () => resolveDetail(refreshedStrategy))
  await waitForReact(() => expect(runButton()!.disabled).toBe(false))
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'grouped', params: { lookback: 8 },
    overrides: expect.objectContaining({ children: [{ strategy_id: 'chosen', weight: 0.75 }] }),
  }))
})

it.each(['grouped', 'deleted'])('旧草稿选中 %s 时首次挂载命中详情缓存，保留有效候选及参数', async selectedStrategy => {
  const candidate = await loadStrategyCandidate({ params: { period: 15 }, overrides: { stop_loss: -0.12 } }, false, {}, composite)
  await act(async () => root.unmount())
  root = createRoot(host)
  storage.strategyBacktestLast.set({ selectedStrategy, assetType: 'stock' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  client.setQueryDefaults(QK.screenerStrategies('stock', 'all'), { staleTime: Infinity })
  client.setQueryDefaults(QK.strategyDetail('grouped'), { staleTime: Infinity })
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}><StrategyBacktest loadCandidate={candidate} /></QueryClientProvider></MemoryRouter>,
  ))
  await waitForReact(() => expect(runButton()!.disabled).toBe(false))
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'grouped', params: { period: 15 },
    overrides: expect.objectContaining({ stop_loss: -0.12, children: [{ strategy_id: 'chosen', weight: 0.75 }] }),
  }))
})

it('回测与参数扫描均使用策略设置中保存的子策略及权重', async () => {
  const { api } = await import('@/lib/api')
  const { buildDefaultOverrides } = await import('@/lib/strategyOverrides')
  const strategy = { ...libraryStrategies[0], ...composite, params: [], params_defaults: {},
    basic_filter: {}, scoring: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1d'] } as StrategyDetail
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [strategy], load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue(strategy)
  storage.strategyBacktestLast.set({ selectedStrategy: 'grouped' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  await act(async () => runButton()!.click())
  const children = [{ strategy_id: 'chosen', weight: 0.75 }]
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ overrides: expect.objectContaining({ children }) }))
  expect(buildDefaultOverrides(strategy).children).toEqual(children)
})

it('叠加策略复测优先使用候选内的子策略，应用其他参数时保留策略页的选择', async () => {
  const { api } = await import('@/lib/api')
  const children = [{ strategy_id: 'previous', weight: 0.25 }]
  await loadStrategyCandidate({ overrides: { children } }, false, {}, composite)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ overrides: expect.objectContaining({ children }) }))
  const buttons = () => [...host.querySelectorAll('button')]
  await act(async () => buttons().find(b => b.textContent?.startsWith('回测配置'))!.click())
  await act(async () => buttons().find(b => b.textContent === '应用到策略')!.click())
  expect(vi.mocked(api.strategyPatchConfig).mock.calls[0][1]).not.toHaveProperty('children')
})

it('从回测应用时只更新可编辑的参数和设置，并使策略详情与筛选缓存失效', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.strategyPatchConfig).mockClear()
  await loadStrategyCandidate({
    params: { days: 3 },
    overrides: { stop_loss: -0.05, display_limit: 8, name: '旧名称', description: '旧说明' },
  })
  client.setQueryData([...QK.screenerCachedPrefix, 'test'], {})
  vi.mocked(api.strategyGet).mockClear()
  const buttons = () => [...host.querySelectorAll('button')]
  await act(async () => buttons().find(b => b.textContent?.startsWith('回测配置'))!.click())
  await act(async () => buttons().find(b => b.textContent === '应用到策略')!.click())
  expect(api.strategyPatchConfig).toHaveBeenCalledExactlyOnceWith('grouped', expect.objectContaining({
    params: { days: 3 }, stop_loss: -0.05,
  }))
  const payload = vi.mocked(api.strategyPatchConfig).mock.calls[0][1]
  for (const key of ['name', 'description', 'display_limit']) expect(payload).not.toHaveProperty(key)
  expect(client.getQueryState([...QK.screenerCachedPrefix, 'test'])?.isInvalidated).toBe(true)
  expect(api.strategyGet).toHaveBeenCalledOnce()
})

it.each([{ start: '2025-02-29' }, { end: '2026-04-31' }])('候选包含不存在的日期时提示并阻止提交 %o', async config => {
  await loadStrategyCandidate(config)
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('日期无效')
  await act(async () => [...host.querySelectorAll('button')].find(b => b.textContent === '全部')!.click())
  expect(runButton()!.disabled).toBe(false)
})

it('沪深300候选在表单摘要和模拟参数中标明指定范围', async () => {
  await loadStrategyCandidate({ hs300: true, symbols: ['600001.SH', '600002.SH'] })
  expect(host.textContent?.match(/沪深300当前成分与指定的 2 只取交集/g)?.length).toBeGreaterThanOrEqual(2)
})

it('旧候选的显式空交集不能按全部当前成分运行', async () => {
  await loadStrategyCandidate({ hs300: true, symbols: [] })
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('指定股票池为空')
  await act(async () => runButton()!.click())
  expect(startBacktest).not.toHaveBeenCalled()
})

it('从结果保存并复测候选时保留小数费率、总仓位及检查开关', async () => {
  const values = { commission_pct: 0.00025, stamp_tax_pct: 0.0005, max_exposure_pct: 0.8765, audit_future_leak: false }
  await loadStrategyCandidate(values)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining(values))
})

it('旧候选使用引擎默认值和旧 fees_pct，不沿用上次仓位策略、股票池和交易费率', async () => {
  await loadStrategyCandidate({ fees_pct: 0.0006, commission_pct: null, stamp_tax_pct: null })
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    commission_pct: 0.0006, stamp_tax_pct: 0, hs300: false, position_sizing: 'equal',
    max_exposure_pct: 1, initial_capital: 1000000, slippage_bps: 5, max_positions: 10,
    holding_days: 5, entry_fill: 'open_t+1', exit_fill: 'open_t+1',
  }))
  expect(vi.mocked(startBacktest).mock.calls[0][0]).not.toHaveProperty('position_policy')
})

it('分钟策略阻止不支持的沪深300过滤，关闭后仍提交每日开仓上限 0', async () => {
  await loadStrategyCandidate({ hs300: true, max_new_positions_per_day: 0 }, true)
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('分钟策略暂不支持沪深300过滤')
  await act(async () => host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!.click())
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ hs300: false, max_new_positions_per_day: 0 }))
})

it('股票回测在自定义仓位策略未选择时阻止提交', async () => {
  await loadStrategyCandidate({ position_sizing: 'policy', position_policy: null })
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('请选择仓位策略')
})

it('恢复需要分钟成交的候选但能力已失效时允许主动关闭后继续', async () => {
  await loadStrategyCandidate({ minute_fill: true })
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('请关闭分钟成交')
  const toggle = host.querySelector<HTMLButtonElement>('button[aria-label="分钟成交"]')!
  expect(toggle.disabled).toBe(false)
  await act(async () => toggle.click())
  expect(toggle.disabled).toBe(true)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ minute_fill: false }))
})

it.each([
  [{ initial_capital: 0 }, '初始资金必须大于 0'],
  [{ max_positions: 1.5 }, '最大持仓数必须为正整数'],
  [{ max_exposure_pct: 1.01 }, '最大总仓位应在'],
  [{ commission_pct: -0.02 }, '佣金'],
  [{ stamp_tax_pct: -0.02 }, '印花税'],
  [{ slippage_bps: 10000 }, '滑点'],
] as const)('旧候选参数无效时阻止提交并指明字段 %s', async (config, field) => {
  await loadStrategyCandidate(config)
  expect(runButton()!.disabled).toBe(true)
  expect(host.querySelector('[role="alert"]')?.textContent).toContain(field)
  await act(async () => runButton()!.click())
  expect(startBacktest).not.toHaveBeenCalled()
})

it('日线回测默认范围使用北京时间，月底回溯到目标月的最后一天', async () => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-05-30T16:30:00Z'))
  await loadStrategyCandidate({})
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ start: '2026-02-28', end: '2026-05-31' }))
})

it('显式全历史的旧股票候选不沿用上次 ETF 范围和日期', async () => {
  await loadStrategyCandidate({ start: null, end: '2024-01-02' }, false, {
    assetType: 'etf', start: '2010-01-01', end: '2010-12-31',
  })
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    asset_type: 'stock', start: null, end: '2024-01-02',
  }))
})

it('缺日期的旧候选恢复页面默认区间，兼容旧草稿的数值字段', async () => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-05-30T16:30:00Z'))
  await loadStrategyCandidate({}, false, { start: '2010-01-01', end: '2010-12-31', fees: 1.5, maxExposure: 85 })
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ start: '2026-02-28', end: '2026-05-31' }))
})

it('全量模式独立保留合法参数并标明日线样本收益口径', async () => {
  await loadStrategyCandidate({ mode: 'full', initial_capital: 420000, max_positions: 0, max_exposure_pct: 0.75 })
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    mode: 'full', initial_capital: 420000, max_positions: 10, max_exposure_pct: 0.75,
  }))
  expect(host.textContent).toContain('按退出日')
  expect(host.textContent).not.toContain('等权盯市')
})

it('全量模式兜底天数非法时允许重新选择，仓位模式不提交非法隐藏值', async () => {
  await loadStrategyCandidate({ mode: 'full', holding_days: -1 })
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('兜底上限必须为正整数')
  const buttons = () => [...host.querySelectorAll('button')]
  await act(async () => buttons().find(b => b.textContent === '仓位模拟')!.click())
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ holding_days: 5 }))
  await act(async () => buttons().find(b => b.textContent === '全量模拟')!.click())
  await act(async () => buttons().find(b => b.textContent === '10天')!.click())
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ holding_days: 10 }))
})

it('全量 ETF 分钟模拟校验每笔预算并说明每日盯市口径', async () => {
  await loadStrategyCandidate({ mode: 'full', asset_type: 'etf', max_exposure_pct: 0 }, true)
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('ETF 分钟策略的最大总仓位必须大于 0')
  expect(host.textContent).toContain('单笔预算')
  expect(host.textContent).toContain('等权盯市')
  expect(host.textContent).not.toContain('每日新开仓上限')
})

it('合法零费率和零仓位不会被替换为默认值', async () => {
  const values = { commission_pct: 0, stamp_tax_pct: 0, slippage_bps: 0, max_exposure_pct: 0 }
  await loadStrategyCandidate(values)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining(values))
})

it('回测过滤可从模拟模式下方直接配置', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1d'],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({ selectedStrategy: 'grouped' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()

  const buttons = () => [...host.querySelectorAll<HTMLButtonElement>('button')]
  const trigger = buttons().find(button => button.textContent?.startsWith('回测过滤'))!
  const mode = buttons().find(button => button.textContent === '仓位模拟')!
  expect(mode.closest('section')?.contains(trigger)).toBe(true)
  expect(trigger.getAttribute('aria-expanded')).toBe('false')
  await act(async () => trigger.click())
  expect(trigger.getAttribute('aria-expanded')).toBe('true')
  expect(host.querySelector('[role="dialog"]')).toBeNull()

  const source = [...host.querySelectorAll<HTMLSelectElement>('select')]
    .find(control => control.labels?.[0]?.textContent?.includes('市场来源'))!
  await act(async () => {
    source.value = 'builtin'
    source.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await act(async () => buttons().find(button => button.textContent === '强势')!.click())
  await act(async () => trigger.click())
  expect(trigger.textContent).toContain('内置市场环境')
  expect(trigger.getAttribute('aria-expanded')).toBe('false')

  await act(async () => buttons().find(button => button.textContent?.startsWith('回测配置'))!.click())
  const settings = host.querySelector('[role="dialog"]')!
  expect(settings.querySelector('nav')?.textContent).not.toContain('回测过滤')
  await act(async () => host.querySelector<HTMLButtonElement>('[aria-label="关闭回测配置"]')!.click())
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ regime_filter: { states: ['strong'] } }))
})

it('策略回测隐藏新选择中的归档策略并支持搜索与自定义分组', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  await renderPage()
  const pickerBtn = host.querySelector<HTMLButtonElement>('button[aria-label="选择策略"]')!
  await act(async () => pickerBtn.click())
  const modal = document.body.querySelector('[role="dialog"]')!
  expect(modal.textContent).toContain('观察组策略')
  expect(modal.textContent).toContain('未分组策略')
  expect(modal.textContent).not.toContain('归档策略')

  const groupBtn = [...modal.querySelectorAll<HTMLButtonElement>('[role="tablist"][aria-label="策略分组"] button')]
    .find(button => button.textContent?.includes('观察组'))!
  await act(async () => groupBtn.click())
  expect(modal.textContent).not.toContain('未分组策略')
  expect(modal.textContent).toContain('观察组策略')

  const allGroupBtn = [...modal.querySelectorAll<HTMLButtonElement>('[role="tablist"][aria-label="策略分组"] button')]
    .find(button => button.textContent?.includes('全部分组'))!
  await act(async () => allGroupBtn.click())
  const searchInput = modal.querySelector<HTMLInputElement>('input[aria-label="搜索策略"]')!
  const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  await act(async () => {
    setValue.call(searchInput, '未分组')
    searchInput.dispatchEvent(new Event('input', { bubbles: true }))
  })
  expect(modal.textContent).toContain('未分组策略')
  expect(modal.textContent).not.toContain('观察组策略')

  await act(async () => modal.querySelector<HTMLButtonElement>('[data-strategy-option="ungrouped"]')!.click())
  expect(document.body.querySelector('[role="dialog"]')).toBeNull()
  expect(pickerBtn.textContent).toContain('未分组策略')
})

it('已保存的归档策略仍能载入, 恢复后缓存刷新可重新选择', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[2], params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1d'],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({ selectedStrategy: 'archived' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  expect(host.textContent).toContain('归档策略（已归档）')
  expect(api.strategyGet).toHaveBeenCalledWith('archived')
  await act(async () => client.setQueryData(QK.screenerStrategies('stock', 'all'), {
    presets: libraryStrategies.map(item => item.id === 'archived' ? { ...item, library: { ...item.library, archived: false } } : item),
  }))
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)) })
  expect(host.textContent).not.toContain('归档策略（已归档）')
})


it('普通回测默认前复权，可直接选择后复权运行', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1d'],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({ selectedStrategy: 'grouped' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  const select = [...host.querySelectorAll<HTMLSelectElement>('select')]
    .find(control => control.closest('label')?.textContent?.includes('复权方式'))!
  expect([...select.options].map(option => option.textContent)).toEqual(['前复权', '后复权'])
  expect(select.value).toBe('qfq')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ price_basis: 'qfq' }))

  await act(async () => { select.value = 'hfq'; select.dispatchEvent(new Event('change', { bubbles: true })) })
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ price_basis: 'hfq' }))
})

it('普通分钟回测区分买入次日开盘和收盘，模拟盘说明不覆盖已选时点', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], execution_backend: 'minute_filter', max_hold_days: 1,
    minute_display: { summary: '模拟盘在下一交易日收盘卖出。' },
    params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1m'],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({
    selectedStrategy: 'grouped', exitFill: 'open_t+1',
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  expect(host.textContent).toContain('模拟盘在下一交易日收盘卖出。')
  expect(host.textContent).toContain('到期按买入次日开盘价卖出')
  const select = [...host.querySelectorAll('select')].find(control => control.textContent?.includes('买入次日收盘'))!
  expect(select.value).toBe('open_t+1')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ exit_fill: 'open_t+1' }))
  await act(async () => { select.value = 'close_t'; select.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(host.textContent).toContain('到期按买入次日收盘价卖出')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ exit_fill: 'close_t' }))
})

it.each([false, true])('限价分钟策略允许调整最长持仓并保留开盘退出，封板提前退出 %s', async exitOnSeal => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.enginePriceViews).mockResolvedValue([
    { provider_id: PRO_DYNAMIC_PRICE_PROVIDER, mode: 'extension', state: 'available', ordinary_backtest: true },
  ])
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], execution_backend: 'minute_filter', minute_entry: 'next_minute_limit',
    minute_position_limit: 2, exit_on_entry_seal: exitOnSeal, max_hold_days: exitOnSeal ? 2 : 1,
    params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1m'],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({
    selectedStrategy: 'grouped', entryFill: 'close_t', exitFill: 'close_t', minuteFill: true,
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  expect(host.textContent).toContain('下一分钟限价')
  expect(host.textContent).toContain(exitOnSeal ? '未封板则 T+2 开盘' : 'T+1 开盘')
  expect(host.textContent).not.toContain('信号分钟收盘')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    exit_fill: 'open_t+1', minute_fill: false, overrides: expect.objectContaining({ max_hold_days: exitOnSeal ? 2 : 1 }),
  }))
  const buttons = () => [...host.querySelectorAll('button')]
  await act(async () => buttons().find(button => button.textContent?.startsWith('回测配置'))!.click())
  await act(async () => buttons().find(button => button.textContent === '风控触发')!.click())
  const input = [...host.querySelectorAll('input')].find(el => el.labels?.[0]?.textContent?.includes('最长持仓'))!
  expect(input.value).toBe(exitOnSeal ? '2' : '1')
  const editDays = (value: string) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new Event('focusout', { bubbles: true }))
  })
  await editDays('3')
  expect(input.value).toBe('3')
  expect(host.textContent).toContain(`策略默认 ${exitOnSeal ? 2 : 1} 个交易日`)
  await editDays('')
  expect(input.value).toBe(exitOnSeal ? '2' : '1')
  await editDays('3')
  await act(async () => buttons().find(button => button.textContent === '完成')!.click())
  expect(host.textContent).toContain(exitOnSeal ? '当天封板则 T+1 开盘退出，未封板则 T+3 开盘' : 'T+3 开盘退出')
  expect(api.strategySaveConfig).not.toHaveBeenCalled()
  expect(api.strategyPatchConfig).not.toHaveBeenCalled()
  const price = [...host.querySelectorAll<HTMLSelectElement>('select')]
    .find(control => control.closest('label')?.textContent?.includes('复权方式'))!
  await act(async () => { price.value = 'dynamic'; price.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(host.textContent).not.toContain('动态复权支持 A 股日线策略')
  expect(host.textContent).toContain('原始分钟价')
  expect(runButton()?.disabled).toBe(false)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    price_basis: 'dynamic', exit_fill: 'open_t+1', minute_fill: false, overrides: expect.objectContaining({ max_hold_days: 3 }),
  }))
})

it('动态复权结果按已完成的分钟回测标注成交价，不受当前表单切换影响', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(useBacktestTask).mockReturnValue({
    id: 1, isPending: false, progress: null, error: null, reconnecting: false,
    result: {
      run_id: 'minute-dynamic',
      config: { price_basis: 'dynamic', mode: 'position' },
      strategy_info: { id: 'grouped', name: '分钟策略回放', execution_backend: 'minute_filter' } as StrategyBacktestResult['strategy_info'],
      stats: {}, equity_curve: [], drawdown_curve: [], trades: [], per_symbol_stats: [],
      elapsed_ms: 1, error: null,
    },
  })
  await renderPage()
  expect(host.textContent).toContain('按原始分钟价买入、原始日 K 卖出')
  const title = [...host.querySelectorAll('span')].find(span => span.textContent === '分钟策略回放')
  expect(title?.parentElement?.textContent).toContain('动态复权')
})

it.each([
  [{}, {}, '按退出日计算已完成交易的平均收益'],
  [{ minute_exit: 'etf_intraday' }, {}, '按每日样本等权盯市'],
  [{}, { execution_price_basis: 'raw_etf_minute' }, '按每日样本等权盯市'],
  [{ minute_exit: 'custom' }, {}, '独立执行每个候选'],
] as const)('已完成的全量结果和 CSV 采用实际执行口径 %j %j', async (config, stats, expected) => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(useBacktestTask).mockReturnValue({
    id: 1, isPending: false, progress: null, error: null, reconnecting: false,
    result: {
      run_id: 'full-curve', config: { mode: 'full', ...config },
      strategy_info: { id: 'grouped', name: '策略,A' } as StrategyBacktestResult['strategy_info'],
      stats: { mode: 'full', full_kind: 'candidate_execution', ...stats },
      equity_curve: [], drawdown_curve: [], trades: [], per_symbol_stats: [], elapsed_ms: 1, error: null,
    },
  })
  await renderPage()
  const note = [...host.querySelectorAll('p')].find(p => p.textContent?.includes('样本收益曲线'))?.textContent
  expect(note).toContain(expected)
  if ('minute_exit' in config) expect(note).not.toContain('按退出日')
  let file!: Blob
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { file = blob; return 'blob:download' }
    static revokeObjectURL() {}
  })
  try {
    await act(async () => [...host.querySelectorAll('button')].find(b => b.textContent === '导出 CSV')!.click())
    const csv = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = reject
      reader.readAsText(file)
    })
    expect(csv).toContain('策略名称,"策略,A"')
    expect(csv).toContain('收益口径,' + note)
    expect(csv.includes('benchmark,receivable')).toBe(expected.includes('盯市'))
  } finally {
    vi.unstubAllGlobals()
  }
})

it('普通日线载入旧开盘口径时展示并提交次日开盘，保留独立清仓口径', async () => {
  await loadStrategyCandidate({ matching: 'open_t', entry_fill: 'open_t', exit_fill: 'close_t' })
  expect(host.querySelector('option[value="open_t"]')).toBeNull()
  const selected = host.querySelector('option[value="open_t+1"]')?.closest('select')
  expect(selected?.value).toBe('open_t+1')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    matching: 'open_t+1', entry_fill: 'open_t+1', exit_fill: 'close_t',
  }))
})

it('09:26 竞价策略展示并提交固定的连续竞价成交口径', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], entry_execution: 'post_auction', params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1d'],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({
    selectedStrategy: 'grouped', entryFill: 'close_t', exitFill: 'close_t', minuteFill: true,
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  expect(host.textContent).toContain('09:30 连续竞价限价')
  expect(host.textContent).toContain('到期日开盘')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    entry_fill: 'open_t', exit_fill: 'open_t+1', minute_fill: false,
  }))
})

it('runs authorized dynamic adjustment in the existing strategy form', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], params: [], params_defaults: {}, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1d'],
  } as StrategyDetail)
  vi.mocked(startBacktest).mockClear()
  storage.strategyBacktestLast.set({ selectedStrategy: 'grouped', symbols: '600000.SH',
    start: '2024-01-02', end: '2024-01-12' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  vi.mocked(api.enginePriceViews).mockResolvedValue([
    { provider_id: PRO_DYNAMIC_PRICE_PROVIDER, mode: 'extension', state: 'needs_license' },
  ])
  const priceControl = () => [...host.querySelectorAll<HTMLSelectElement>('select')]
    .find(control => control.closest('label')?.textContent?.includes('复权方式'))!
  const changePrice = (value: string) => act(async () => {
    priceControl().value = value
    priceControl().dispatchEvent(new Event('change', { bubbles: true }))
  })
  await renderPage()
  expect([...priceControl().options].map(option => option.value)).toEqual(['qfq', 'hfq'])
  await act(async () => {
    client.setQueryData(QK.enginePriceViews, [
      { provider_id: PRO_DYNAMIC_PRICE_PROVIDER, mode: 'extension', state: 'available', ordinary_backtest: false },
    ])
    await new Promise(resolve => setTimeout(resolve, 0))
  })
  expect([...priceControl().options].map(option => option.value)).toEqual(['qfq', 'hfq'])
  await act(async () => {
    client.setQueryData(QK.enginePriceViews, [
      { provider_id: PRO_DYNAMIC_PRICE_PROVIDER, mode: 'extension', state: 'available', ordinary_backtest: true },
    ])
    await new Promise(resolve => setTimeout(resolve, 0))
  })
  expect([...priceControl().options].map(option => option.value)).toEqual(['qfq', 'hfq', 'dynamic'])
  await changePrice('dynamic')
  expect(host.textContent).toContain('按原始日 K 撮合')
  expect(host.textContent).not.toContain('选择回测归档')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'grouped', price_basis: 'dynamic', symbols: ['600000.SH'],
    start: '2024-01-02', end: '2024-01-12', minute_fill: false,
  }))
  await changePrice('hfq')
  expect(runButton()).toBeDefined()
})

it('选定策略未运行前展示策略就绪概览，且支持展开交易费率设置', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0],
    description: '放量站上均线买入',
    params: [],
    params_defaults: {},
    basic_filter: {},
    scoring: {},
    scoring_directions: {},
    entry_signals: ['limit_up'],
    exit_signals: [],
    stop_loss: -0.05,
    asset_types: ['stock'],
    timeframes: ['1d'],
  } as unknown as StrategyDetail)
  storage.strategyBacktestLast.set({ selectedStrategy: 'grouped' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()

  expect(host.textContent).toContain('就绪 · 待运行')
  expect(host.textContent).toContain('放量站上均线买入')
  expect(host.textContent).toContain('止损 5%')

  // 交易费率默认折叠，点击后展开输入框
  const feeToggle = [...host.querySelectorAll<HTMLButtonElement>('button')]
    .find(b => b.textContent?.includes('交易费率'))!
  expect(feeToggle.getAttribute('aria-expanded')).toBe('false')
  expect(host.textContent).not.toContain('印花税 ‰')
  await act(async () => feeToggle.click())
  expect(feeToggle.getAttribute('aria-expanded')).toBe('true')
  expect(host.textContent).toContain('印花税 ‰')
})

it('支持切换未来数据检查开关并在运行回测时透传 audit_future_leak', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0],
    description: '放量站上均线买入',
    params: [],
    params_defaults: {},
    basic_filter: {},
    scoring: {},
    scoring_directions: {},
    entry_signals: ['limit_up'],
    exit_signals: [],
    asset_types: ['stock'],
    timeframes: ['1d'],
  } as unknown as StrategyDetail)
  storage.strategyBacktestLast.set({ selectedStrategy: 'grouped' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()

  const checkbox = [...host.querySelectorAll('label')]
    .find(label => label.textContent?.includes('未来数据检查'))
    ?.querySelector<HTMLInputElement>('input[type="checkbox"]')
  expect(checkbox?.checked).toBe(true)

  await act(async () => { checkbox!.click() })
  expect(checkbox?.checked).toBe(false)
  expect(host.textContent).toContain('省内存快速模式')

  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'grouped',
    audit_future_leak: false,
  }))
})

it('支持在回测配置中切换涨停锁仓与止盈时机并透传 overrides', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0],
    params: [],
    params_defaults: {},
    basic_filter: {},
    scoring: {},
    scoring_directions: {},
    entry_signals: ['limit_up'],
    exit_signals: [],
    take_profit: 0.08,
    hold_limit_up: false,
    take_profit_mode: 'intraday',
    asset_types: ['stock'],
    timeframes: ['1d'],
  } as unknown as StrategyDetail)
  vi.mocked(startBacktest).mockClear()
  storage.strategyBacktestLast.set({ selectedStrategy: 'grouped' } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()

  const settingsBtn = [...host.querySelectorAll<HTMLButtonElement>('button')]
    .find(button => button.textContent?.startsWith('回测配置'))!
  await act(async () => settingsBtn.click())

  const dialog = host.querySelector('[role="dialog"]')!
  const lockCheckbox = [...dialog.querySelectorAll('label')]
    .find(l => l.textContent?.includes('涨停锁仓不卖'))!
    .querySelector<HTMLInputElement>('input[type="checkbox"]')!
  const tpSelect = [...dialog.querySelectorAll('label')]
    .find(l => l.textContent?.includes('固定止盈时机'))!
    .querySelector<HTMLSelectElement>('select')!

  await act(async () => { lockCheckbox.click() })
  await act(async () => {
    tpSelect.value = 'close'
    tpSelect.dispatchEvent(new Event('change', { bubbles: true }))
  })
  await act(async () => host.querySelector<HTMLButtonElement>('[aria-label="关闭回测配置"]')!.click())

  expect(host.textContent).toContain('涨停锁仓')
  expect(host.textContent).toContain('收盘止盈 8%')

  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'grouped',
    overrides: expect.objectContaining({
      hold_limit_up: true,
      take_profit_mode: 'close',
    }),
  }))
})

it('动态分钟卖点独立于日线退出设置，保留单仓和最多两日的回测参数', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[0], execution_backend: 'minute_filter', minute_entry: 'next_minute_limit',
    minute_position_limit: 1, minute_exit: 'sample_exit', max_hold_days: 2,
    minute_display: {
      entry_label: '示例入场', exit_label: '示例出场', exit_hint: '示例时点',
      options: [{ days: 2, label: '示例两天', rule: '示例退出规则' }, { days: 1, label: '示例一天' }],
      preset: { capital: 31000, positions: 1, exposure: 85, label: '示例仓位' },
    },
    params: [], params_defaults: { wait_minutes: 1 }, basic_filter: {}, scoring: {},
    scoring_directions: {}, entry_signals: [], exit_signals: [], asset_types: ['stock'], timeframes: ['1m'],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({
    selectedStrategy: 'grouped', entryFill: 'close_t', exitFill: 'close_t', minuteFill: true, mode: 'position',
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  const buttons = () => [...host.querySelectorAll('button')]
  expect(host.textContent).toContain('示例出场')
  expect(host.textContent).toContain('示例时点')
  expect(host.textContent).toContain('示例入场')
  expect(host.textContent).toContain('示例退出规则')
  expect(host.textContent).not.toContain('仅按风控/持仓上限退出')
  expect(host.textContent).not.toContain('T+2 开盘退出')
  await act(async () => buttons().find(b => b.textContent?.includes('示例仓位'))!.click())
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    max_positions: 1, initial_capital: 31000, max_exposure_pct: 0.85, minute_fill: false,
    overrides: expect.objectContaining({ max_hold_days: 2 }),
  }))
  await act(async () => buttons().find(b => b.textContent?.startsWith('回测配置'))!.click())
  await act(async () => buttons().find(b => b.textContent === '风控触发')!.click())
  const hold = [...host.querySelectorAll('select')].find(el => el.textContent?.includes('示例两天'))!
  expect(hold.value).toBe('2')
  await act(async () => { hold.value = '1'; hold.dispatchEvent(new Event('change', { bubbles: true })) })
  await act(async () => buttons().find(b => b.textContent === '完成')!.click())
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({ overrides: expect.objectContaining({ max_hold_days: 1 }) }))
})

it('ETF 回测只导入同类自选，使用零印花税，保留股票费率', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.watchlistList).mockResolvedValue({ symbols: [
    { symbol: '510300.SH', added_at: '', asset_type: 'etf' },
    { symbol: '600000.SH', added_at: '', asset_type: 'stock' },
    { symbol: '000001.SH', added_at: '', asset_type: 'index' },
  ] })
  storage.strategyBacktestLast.set({
    assetType: 'etf', selectedStrategy: 'grouped', stampTax: '0.5', symbols: '510300.SH',
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  const etfStrategy = { ...libraryStrategies[0], id: 'grouped', asset_types: ['etf'], params: [],
    params_defaults: {}, basic_filter: {}, entry_signals: [], exit_signals: [], timeframes: ['1d'] } as StrategyDetail
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [etfStrategy], load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue(etfStrategy)
  await renderPage()
  const buttons = () => [...host.querySelectorAll('button')]
  expect(host.textContent).toContain('税0‰')
  await act(async () => buttons().find(b => b.textContent?.startsWith('回测配置'))!.click())
  await act(async () => { await new Promise(r => setTimeout(r, 40)) })
  expect(host.textContent).toContain('导入自选(1)')
  expect(host.querySelector('input[placeholder="搜索 ETF 名称或代码"]')).not.toBeNull()
  await act(async () => buttons().find(b => b.textContent === 'ETF')!.click())
  expect(host.textContent).toContain('510300')
  await act(async () => buttons().find(b => b.textContent === '股票')!.click())
  expect(host.textContent).toContain('税0.5‰')
})

it('ETF 配置载入越界分钟时不能把空白的离场时间作为合法值提交', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  const strategy = { ...libraryStrategies[0], asset_types: ['etf'], timeframes: ['1m'],
    execution_backend: 'minute_filter', params: [], params_defaults: {}, basic_filter: {},
    etf_exit_time: '09:69', scoring: {}, entry_signals: [], exit_signals: [] } as StrategyDetail
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [strategy], load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue(strategy)
  storage.strategyBacktestLast.set({
    assetType: 'etf', selectedStrategy: 'grouped', start: '2026-12-01', end: '2026-12-17',
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  expect(host.querySelector<HTMLInputElement>('input[aria-label="T+0 离场信号时间"]')!.value).toBe('')
  expect(runButton()!.disabled).toBe(true)
  expect(host.textContent).toContain('可选 09:30')
  const time = host.querySelector<HTMLInputElement>('input[aria-label="T+0 离场信号时间"]')!
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(time, '11:00')
    time.dispatchEvent(new Event('input', { bubbles: true }))
  })
  expect(runButton()!.disabled).toBe(false)
})

it('ETF 分钟回测按基金覆盖日期校验并传递日内离场时间', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    ...busy,
    minute: { earliest_date: '2021-01-01', latest_date: '2026-12-18', trading_days: 900 },
    etf_minute: { earliest_date: '2026-12-16', latest_date: '2026-12-17', trading_days: 2 },
  } as DataStatus)
  const strategy = { ...libraryStrategies[0], id: 'grouped', asset_types: ['etf'], timeframes: ['1m'],
    execution_backend: 'minute_filter', params: [], params_defaults: {}, basic_filter: {},
    scoring: {}, entry_signals: [], exit_signals: [] } as StrategyDetail
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [strategy], load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue(strategy)
  storage.strategyBacktestLast.set({
    assetType: 'etf', selectedStrategy: 'grouped', start: '2026-12-01', end: '2026-12-17',
    minuteFill: true, mode: 'position',
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  const buttons = () => [...host.querySelectorAll('button')]
  expect(host.textContent).toContain('本地 ETF 分钟K 2026-12-16')
  expect(host.textContent).not.toContain('2021-01-01')
  expect(host.textContent).toContain('T+1 基金最早下一交易日卖出')
  expect(runButton()!.disabled).toBe(true)
  await act(async () => buttons().find(b => b.textContent === '从 2026-12-16 开始')!.click())
  expect(runButton()!.disabled).toBe(false)
  await act(async () => buttons().find(b => b.textContent === '全部')!.click())
  const time = host.querySelector<HTMLInputElement>('input[aria-label="T+0 离场信号时间"]')!
  expect(time.value).toBe('14:50')
  async function setTime(value: string) {
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(time, value)
      time.dispatchEvent(new Event('input', { bubbles: true }))
    })
  }
  await setTime('12:00')
  expect(runButton()!.disabled).toBe(true)
  await setTime('11:00')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    asset_type: 'etf', stamp_tax_pct: 0, minute_fill: false, start: '2026-12-16',
    overrides: expect.objectContaining({ etf_exit_time: '11:00' }),
  }))
  await act(async () => buttons().find(b => b.textContent?.startsWith('回测配置'))!.click())
  await act(async () => buttons().find(b => b.textContent === '风控触发')!.click())
  expect(host.textContent).toContain('11:00 确认')
  await act(async () => buttons().find(b => b.textContent === '完成')!.click())
  const toggle = [...host.querySelectorAll('label')].find(label => label.textContent?.includes('T+0 定时离场'))!
  await act(async () => toggle.querySelector('input')!.click())
  expect(time.disabled).toBe(true)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    overrides: expect.objectContaining({ etf_exit_time: null }),
  }))
})

it('ETF 限价、盘口、仓位策略和分红选项提交到工作台回测', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    ...busy,
    minute: { earliest_date: '2021-01-01', latest_date: '2026-12-18', trading_days: 900 },
    etf_minute: { earliest_date: '2026-12-16', latest_date: '2026-12-17', trading_days: 2 },
  } as DataStatus)
  const strategy = { ...libraryStrategies[0], id: 'grouped', asset_types: ['etf'], timeframes: ['1m'],
    execution_backend: 'minute_filter', params: [], params_defaults: {}, basic_filter: {},
    scoring: {}, entry_signals: [], exit_signals: [] } as StrategyDetail
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [strategy], load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue(strategy)
  vi.mocked(api.positionPolicyList).mockResolvedValue({ policies: [
    { id: 'up_size', label: '半仓', params: [], description: '', source_file: '', builtin: false },
  ], errors: {} })
  storage.strategyBacktestLast.set({
    assetType: 'etf', selectedStrategy: 'grouped', start: '2026-12-16', end: '2026-12-17',
    mode: 'position', positionSizing: 'policy', positionPolicyId: 'up_size',
    positionPolicyParams: { scale: 0.4 },
  } as unknown as Parameters<typeof storage.strategyBacktestLast.set>[0])
  await renderPage()
  async function select(label: string, value: string) {
    const node = host.querySelector<HTMLSelectElement>(`select[aria-label="${label}"]`)!
    await act(async () => {
      node.value = value
      node.dispatchEvent(new Event('change', { bubbles: true }))
    })
  }
  async function number(label: string, value: string) {
    const node = host.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`)!
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(node, value)
      node.dispatchEvent(new Event('input', { bubbles: true }))
    })
  }
  await select('买入委托', 'ticks')
  await number('买入加减档数', '-1')
  await select('卖出委托', 'price')
  expect(runButton()!.disabled).toBe(true)
  await number('卖出限价', '7.591')
  await select('盘口排队', 'estimate')
  await number('前方排队手数', '20')
  expect(host.textContent).toContain('前方手数由你设定')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    position_sizing: 'policy', position_policy: 'up_size', position_policy_params: { scale: 0.4 },
    overrides: expect.objectContaining({
      etf_orders: { buy: { ticks: -1 }, sell: { price: 7.591 }, queue: 'estimate', ahead_lots: 20 },
    }),
  }))
  await select('买入委托', 'signal')
  await select('卖出委托', 'signal')
  expect(host.textContent).toContain('sell_limit_price')
  await select('盘口排队', 'depth')
  expect(host.textContent).toContain('etf_depth5')
  const toggle = [...host.querySelectorAll('label')].find(label => label.textContent?.includes('仅本次联网补查'))!
  await act(async () => toggle.querySelector('input')!.click())
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    overrides: expect.objectContaining({ etf_orders: expect.objectContaining({ buy: { signal: true }, sell: { signal: true }, queue: 'depth', public_actions: true }) }),
  }))
  expect(toggle.querySelector('input')!.checked).toBe(false)
})

it('股票回测恢复 hs300Enabled 与法定印花税时刻表并传递至回测请求', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    indicators_ready: true,
    stats_pending: false,
    daily: { earliest_date: '2022-01-04', latest_date: '2026-12-21', trading_days: 1200 },
    enriched: { earliest_date: '2022-01-04', latest_date: '2026-12-21', trading_days: 1200 },
    etf_enriched: null,
  } as unknown as DataStatus)
  const strategy = {
    ...libraryStrategies[0],
    id: 'hs300_r813a_half_neutral_p15_c2',
    asset_types: ['stock'],
    timeframes: ['1d'],
    params: [],
    params_defaults: {},
    basic_filter: {},
    scoring: {},
    entry_signals: [],
    exit_signals: [],
  } as StrategyDetail
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [strategy], load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue(strategy)
  storage.strategyBacktestLast.set({
    assetType: 'stock',
    selectedStrategy: 'hs300_r813a_half_neutral_p15_c2',
    start: '2022-05-05',
    end: '2026-12-21',
    hs300Enabled: true,
    stampTaxSchedule: 'ashare_statutory',
    maxNewPositionsPerDay: '2',
  } as unknown as Parameters<typeof storage.strategyBacktestLast.set>[0])

  await renderPage()
  expect(host.textContent).toContain('法定时刻表')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'hs300_r813a_half_neutral_p15_c2',
    hs300: true,
    stamp_tax_schedule: 'ashare_statutory',
    max_new_positions_per_day: 2,
  }))
})

it('选择 HS300 策略时自动启用沪深300过滤，支持手动关闭，切回普通策略自动复位', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    indicators_ready: true,
    stats_pending: false,
    daily: { earliest_date: '2018-01-02', latest_date: '2026-12-21', trading_days: 2177 },
    enriched: { earliest_date: '2018-01-02', latest_date: '2026-12-21', trading_days: 2177 },
    etf_enriched: null,
  } as unknown as DataStatus)

  const normalStrategy = {
    id: 'ungrouped',
    name: '普通全市场策略',
    source: 'custom',
    tags: ['动量'],
    asset_types: ['stock'],
    timeframes: ['1d'],
    params: [],
    params_defaults: {},
    basic_filter: {},
    scoring: {},
    scoring_directions: {},
    entry_signals: [],
    exit_signals: [],
  } as unknown as StrategyDetail
  const hs300IdStrategy = {
    ...normalStrategy,
    id: 'hs300_r814a_static13_cq_at_p15_c2',
    name: 'HS300 R814A 优选',
    library: { group: 'hs300_core', group_name: 'HS300核心研究优选', archived: false },
    tags: ['HS300', 'R814A'],
  } as unknown as StrategyDetail
  const hs300TagStrategy = {
    ...normalStrategy,
    id: 'custom_cn_tag_strat',
    name: '自定义沪深300标签策略',
    tags: ['质量', '沪深300'],
  } as unknown as StrategyDetail

  const byId: Record<string, StrategyDetail> = {
    [normalStrategy.id]: normalStrategy,
    [hs300IdStrategy.id]: hs300IdStrategy,
    [hs300TagStrategy.id]: hs300TagStrategy,
  }
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    presets: [normalStrategy, hs300IdStrategy, hs300TagStrategy],
    load_errors: [],
    legacy_migration: undefined,
  })
  vi.mocked(api.strategyGet).mockImplementation(async id => byId[id])
  vi.mocked(startBacktest).mockClear()

  await renderPage()
  const hs300Checkbox = () => host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!
  const pickStrategy = async (id: string) => {
    const pickerBtn = host.querySelector<HTMLButtonElement>('button[aria-label="选择策略"]')!
    await act(async () => pickerBtn.click())
    const modal = document.body.querySelector('[role="dialog"]')!
    await act(async () => modal.querySelector<HTMLButtonElement>(`[data-strategy-option="${id}"]`)!.click())
    await act(async () => { await new Promise(r => setTimeout(r, 40)) })
  }

  // 1. 普通策略保持 hs300=false
  await pickStrategy('ungrouped')
  expect(hs300Checkbox().checked).toBe(false)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'ungrouped',
    hs300: false,
  }))

  // 2. 选择 HS300 策略自动开启 hs300Enabled
  await pickStrategy('hs300_r814a_static13_cq_at_p15_c2')
  expect(hs300Checkbox().checked).toBe(true)
  expect(host.querySelector('dd')?.closest('dl')?.textContent).toContain('沪深300当前成分')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'hs300_r814a_static13_cq_at_p15_c2',
    hs300: true,
  }))

  // 3. 自动开启后切回普通策略，自动复位为 false，不污染全市场策略
  await pickStrategy('ungrouped')
  expect(hs300Checkbox().checked).toBe(false)

  // 4. 选择带「沪深300」标签的策略同样自动开启，且支持用户手动取消勾选后以 hs300=false 运行
  await pickStrategy('custom_cn_tag_strat')
  expect(hs300Checkbox().checked).toBe(true)
  await act(async () => hs300Checkbox().click())
  expect(hs300Checkbox().checked).toBe(false)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'custom_cn_tag_strat',
    hs300: false,
  }))
})

it('持久化恢复显式 hs300Enabled=false 的 HS300 策略时保留用户选择，不被自动开启覆盖', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    indicators_ready: true,
    stats_pending: false,
    daily: { earliest_date: '2022-01-04', latest_date: '2026-12-21', trading_days: 1200 },
    enriched: { earliest_date: '2022-01-04', latest_date: '2026-12-21', trading_days: 1200 },
    etf_enriched: null,
  } as unknown as DataStatus)
  const strategy = {
    ...libraryStrategies[0],
    id: 'paper_ready_hs300_sector_balanced_quality_v1',
    tags: ['HS300'],
    asset_types: ['stock'],
    timeframes: ['1d'],
    params: [],
    params_defaults: {},
    basic_filter: {},
    scoring: {},
    entry_signals: [],
    exit_signals: [],
  } as StrategyDetail
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [strategy], load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue(strategy)
  vi.mocked(startBacktest).mockClear()
  storage.strategyBacktestLast.set({
    assetType: 'stock',
    selectedStrategy: 'paper_ready_hs300_sector_balanced_quality_v1',
    hs300Enabled: false,
  } as unknown as Parameters<typeof storage.strategyBacktestLast.set>[0])

  await renderPage()
  const checkbox = host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!
  expect(checkbox.checked).toBe(false)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'paper_ready_hs300_sector_balanced_quality_v1',
    hs300: false,
  }))
})

it('自动开启 HS300 的策略完成回测并重新挂载后，切到普通策略仍会自动复位 hs300=false', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    indicators_ready: true,
    stats_pending: false,
    daily: { earliest_date: '2018-01-02', latest_date: '2026-12-21', trading_days: 2177 },
    enriched: { earliest_date: '2018-01-02', latest_date: '2026-12-21', trading_days: 2177 },
    etf_enriched: null,
  } as unknown as DataStatus)
  const normalStrategy = {
    id: 'ungrouped',
    name: '普通全市场策略',
    source: 'custom',
    tags: ['动量'],
    asset_types: ['stock'],
    timeframes: ['1d'],
    params: [],
    params_defaults: {},
    basic_filter: {},
    scoring: {},
    scoring_directions: {},
    entry_signals: [],
    exit_signals: [],
  } as unknown as StrategyDetail
  const hs300Strategy = {
    ...normalStrategy,
    id: 'hs300_r814a_static13_cq_at_p15_c2',
    name: 'HS300 R814A 优选',
    tags: ['HS300'],
  } as unknown as StrategyDetail
  const byId: Record<string, StrategyDetail> = {
    [normalStrategy.id]: normalStrategy,
    [hs300Strategy.id]: hs300Strategy,
  }
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    presets: [normalStrategy, hs300Strategy],
    load_errors: [],
    legacy_migration: undefined,
  })
  vi.mocked(api.strategyGet).mockImplementation(async id => byId[id])
  vi.mocked(startBacktest).mockClear()

  await renderPage()
  const pickStrategy = async (id: string) => {
    const pickerBtn = host.querySelector<HTMLButtonElement>('button[aria-label="选择策略"]')!
    await act(async () => pickerBtn.click())
    const modal = document.body.querySelector('[role="dialog"]')!
    await act(async () => modal.querySelector<HTMLButtonElement>(`[data-strategy-option="${id}"]`)!.click())
    await act(async () => { await new Promise(r => setTimeout(r, 40)) })
  }

  await pickStrategy('hs300_r814a_static13_cq_at_p15_c2')
  expect(host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!.checked).toBe(true)

  // 模拟 SSE 回传实际提交的上下文，包含自动启用标识。仅重连时没有该上下文。
  await act(async () => runButton()!.click())
  vi.mocked(useBacktestTask).mockReturnValue({
    id: 9,
    context: vi.mocked(startBacktest).mock.calls.at(-1)![0].context,
    isPending: false,
    progress: null,
    error: null,
    reconnecting: false,
    result: {
      run_id: 'hs300-done',
      resolved_symbols: ['600001.SH', '600002.SH'],
      config: { strategy_id: 'hs300_r814a_static13_cq_at_p15_c2', hs300: true, price_basis: 'qfq' },
      strategy_info: { id: 'hs300_r814a_static13_cq_at_p15_c2', name: 'HS300 R814A 优选' } as StrategyBacktestResult['strategy_info'],
      stats: {},
      equity_curve: [],
      drawdown_curve: [],
      trades: [],
      per_symbol_stats: [],
      elapsed_ms: 10,
      error: null,
    },
  })
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}><StrategyBacktest /></QueryClientProvider></MemoryRouter>,
  ))
  expect(storage.strategyBacktestLast.get(null)?.hs300AutoEnabled).toBe(true)
  expect(host.textContent).toContain('本次按沪深300当前成分筛选，股票池共 2 只')

  // 卸载并重新挂载页面 (模拟切页离开再回到策略回测)
  vi.mocked(useBacktestTask).mockReturnValue(null)
  await act(async () => root.unmount())
  root = createRoot(host)
  await renderPage()
  expect(host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!.checked).toBe(true)

  // 切换到普通策略后应自动复位为 false，不再残留沪深300筛选
  await pickStrategy('ungrouped')
  expect(host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!.checked).toBe(false)
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'ungrouped',
    hs300: false,
  }))
})

it('长区间慢任务展示排队加载与收尾校验提示，不出现 undefined 文案', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(useBacktestTask).mockReturnValue({
    id: 2, isPending: true, progress: null, error: null, reconnecting: false, result: null,
  })
  await renderPage()
  expect(host.textContent).toContain('正在等待计算槽位或加载历史矩阵')
  expect(host.textContent).not.toContain('undefined')

  vi.mocked(useBacktestTask).mockReturnValue({
    id: 2,
    isPending: true,
    progress: { day: 2177, total: 2177, date: '2026-12-21', equity: 1_200_000 },
    error: null,
    reconnecting: false,
    result: null,
  })
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}><StrategyBacktest /></QueryClientProvider></MemoryRouter>,
  ))
  expect(host.textContent).toContain('模拟撮合已完成，正在汇总统计与回测校验')
  expect(host.textContent).not.toContain('undefined')
})

it('载入无 overrides 的候选方案时彻底清除上一策略及同策略残留的脏 overrides/params', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    indicators_ready: true,
    stats_pending: false,
    daily: { earliest_date: '2018-01-02', latest_date: '2026-12-22', trading_days: 2178 },
    enriched: { earliest_date: '2018-01-02', latest_date: '2026-12-22', trading_days: 2178 },
    etf_enriched: null,
  } as unknown as DataStatus)

  const momentumStrategy: StrategyDetail = {
    id: 'momentum_builtin',
    name: '动量策略',
    description: '',
    tags: ['动量'],
    source: 'custom',
    execution_backend: 'polars_expr',
    asset_types: ['stock'],
    timeframes: ['1d'],
    version: '1',
    basic_filter: {},
    params: [{ id: 'lookback', label: '回看天数', type: 'int', default: 10 }],
    params_defaults: { lookback: 10 },
    scoring: {},
    scoring_directions: {},
    entry_signals: ['limit_up'],
    exit_signals: [],
    minute_exit_trigger_supported_signals: [],
    stop_loss: -0.05,
    take_profit: null,
    trailing_stop: null,
    trailing_take_profit_activate: null,
    trailing_take_profit_drawdown: null,
    max_hold_days: 10,
    order_by: 'score',
    descending: true,
    limit: 10,
  }

  const hs300CandidateStrategy: StrategyDetail = {
    id: 'hs300_r813a_half_neutral_p15_c2',
    name: 'HS300 行业半中性优选 (R813A p15/c2)',
    description: '',
    tags: ['HS300', 'R813A'],
    source: 'custom',
    execution_backend: 'matrix_native',
    asset_types: ['stock'],
    timeframes: ['1d'],
    version: '1',
    basic_filter: { exclude_st: true },
    params: [
      { id: 'entry_score', label: '入场分', type: 'float', default: 65 },
      { id: 'exit_score', label: '出场分', type: 'float', default: 35 },
      { id: 'top_rank', label: '候选排名', type: 'int', default: 25 },
      { id: 'max_industry_positions', label: '行业上限', type: 'int', default: 3 },
    ],
    params_defaults: {
      entry_score: 65,
      exit_score: 35,
      top_rank: 25,
      max_industry_positions: 3,
    },
    scoring: {},
    scoring_directions: {},
    entry_signals: [],
    exit_signals: [],
    minute_exit_trigger_supported_signals: [],
    stop_loss: -0.12,
    take_profit: null,
    trailing_stop: null,
    trailing_take_profit_activate: null,
    trailing_take_profit_drawdown: null,
    max_hold_days: 60,
    order_by: 'score',
    descending: true,
    limit: 15,
  }

  const byId: Record<string, StrategyDetail> = {
    [momentumStrategy.id]: momentumStrategy,
    [hs300CandidateStrategy.id]: hs300CandidateStrategy,
  }
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    presets: [momentumStrategy, hs300CandidateStrategy],
    load_errors: [],
    legacy_migration: undefined,
  })
  vi.mocked(api.strategyGet).mockImplementation(async id => byId[id])
  vi.mocked(startBacktest).mockClear()

  const momentumSignature = JSON.stringify({
    execution_backend: momentumStrategy.execution_backend,
    basic_filter: momentumStrategy.basic_filter,
    params: momentumStrategy.params,
    params_defaults: momentumStrategy.params_defaults,
    scoring: momentumStrategy.scoring,
    scoring_directions: momentumStrategy.scoring_directions,
    entry_signals: momentumStrategy.entry_signals,
    exit_signals: momentumStrategy.exit_signals,
    overlay_filter: [],
    stop_loss: momentumStrategy.stop_loss,
    take_profit: momentumStrategy.take_profit,
    hold_limit_up: false,
    take_profit_mode: 'intraday',
    trailing_stop: momentumStrategy.trailing_stop,
    trailing_take_profit_activate: momentumStrategy.trailing_take_profit_activate,
    trailing_take_profit_drawdown: momentumStrategy.trailing_take_profit_drawdown,
    max_hold_days: momentumStrategy.max_hold_days,
  })

  storage.strategyBacktestLast.set({
    assetType: 'stock',
    selectedStrategy: 'momentum_builtin',
    symbols: '600000.SH',
    hs300Enabled: false,
    maxPositions: '10',
    params: { lookback: 20 },
    overrides: {
      stop_loss: -0.08,
      max_hold_days: 20,
      basic_filter: { float_cap_max: 150e9, price_max: 200, price_min: 5, turnover_min: 1 },
      scoring: { change_pct: 0.3, momentum_60d: 0.4, vol_ratio_5d: 0.3 },
      scoring_replace: true,
    },
    strategyConfigSignature: momentumSignature,
  } as unknown as Parameters<typeof storage.strategyBacktestLast.set>[0])

  await renderPage()
  // 先确认旧策略的自定义 saved.overrides (-0.08 / 20天 / 1500亿 / momentum_60d) 已处于激活态
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'momentum_builtin',
    overrides: expect.objectContaining({
      stop_loss: -0.08,
      max_hold_days: 20,
      basic_filter: expect.objectContaining({ float_cap_max: 150e9 }),
      scoring: expect.objectContaining({ momentum_60d: 0.4 }),
    }),
  }))

  const makeCandidate = (): ResearchCandidate => ({
    id: 'cand-hs300-r813a',
    kind: 'strategy',
    name: 'R813A 动态HS300 行业半中性 p15/c2',
    source_id: 'hs300_r813a_half_neutral_p15_c2',
    status: 'validated',
    created_at: '2026-12-22T00:00:00',
    updated_at: '2026-12-22T00:00:00',
    data_as_of: '2026-12-22',
    metrics: {},
    config: {
      strategy_id: 'hs300_r813a_half_neutral_p15_c2',
      start: '2022-05-05',
      end: '2026-12-22',
      params: {
        entry_score: 70,
        exit_score: 40,
        top_rank: 30,
        max_industry_positions: 2,
      },
      matching: 'open_t+1',
      entry_fill: 'open_t+1',
      exit_fill: 'open_t+1',
      commission_pct: 0.0002,
      stamp_tax_pct: 0.0005,
      stamp_tax_schedule: 'ashare_statutory',
      max_new_positions_per_day: 2,
      slippage_bps: 5,
      max_positions: 15,
      max_exposure_pct: 1,
      initial_capital: 1000000,
      position_sizing: 'equal',
      mode: 'position',
      asset_type: 'stock',
      price_basis: 'qfq',
      hs300: true,
    },
  })

  // 场景 A: 跨策略载入无 overrides 的候选方案 -> 必须回落到目标策略默认 overrides，绝不残留 -0.08 / 20 / 1500亿 / momentum_60d
  const onConsumed = vi.fn()
  await act(async () => root.render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <StrategyBacktest loadCandidate={makeCandidate()} onLoadConsumed={onConsumed} />
      </QueryClientProvider>
    </MemoryRouter>,
  ))
  await act(async () => { await new Promise(r => setTimeout(r, 80)) })
  expect(onConsumed).toHaveBeenCalledTimes(1)
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}><StrategyBacktest /></QueryClientProvider></MemoryRouter>,
  ))

  vi.mocked(startBacktest).mockClear()
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'hs300_r813a_half_neutral_p15_c2',
    start: '2022-05-05',
    end: '2026-12-22',
    hs300: true,
    symbols: null,
    max_positions: 15,
    stamp_tax_schedule: 'ashare_statutory',
    max_new_positions_per_day: 2,
    params: {
      entry_score: 70,
      exit_score: 40,
      top_rank: 30,
      max_industry_positions: 2,
    },
    overrides: expect.objectContaining({
      stop_loss: -0.12,
      max_hold_days: 60,
      scoring: {},
      basic_filter: { exclude_st: true },
    }),
  }))
  const crossCall = vi.mocked(startBacktest).mock.calls[0][0]
  expect(crossCall.overrides?.basic_filter).not.toHaveProperty('float_cap_max')
  expect(crossCall.params).not.toHaveProperty('lookback')

  // 场景 B: 同一策略已选中且当前带有脏 overrides (-0.08 / 20天) 时再次载入无 overrides 的候选方案 -> 同样重置为干净默认 overrides
  const buttons = () => [...host.querySelectorAll<HTMLButtonElement>('button')]
  await act(async () => buttons().find(b => b.textContent?.startsWith('回测配置'))!.click())
  await act(async () => buttons().find(b => b.textContent === '风控触发')!.click())
  const stopLossInput = [...host.querySelectorAll<HTMLInputElement>('input')]
    .find(el => el.labels?.[0]?.textContent?.includes('止损(%)'))!
  const holdDaysInput = [...host.querySelectorAll<HTMLInputElement>('input')]
    .find(el => el.labels?.[0]?.textContent?.includes('最长持仓(天)'))!
  const setInput = (input: HTMLInputElement, val: string) => act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, val)
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new Event('focusout', { bubbles: true }))
  })
  await setInput(stopLossInput, '8')
  await setInput(holdDaysInput, '20')
  await act(async () => buttons().find(b => b.textContent === '完成')!.click())

  await act(async () => root.render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <StrategyBacktest loadCandidate={makeCandidate()} />
      </QueryClientProvider>
    </MemoryRouter>,
  ))
  await act(async () => { await new Promise(r => setTimeout(r, 40)) })

  vi.mocked(startBacktest).mockClear()
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'hs300_r813a_half_neutral_p15_c2',
    hs300: true,
    max_positions: 15,
    stamp_tax_schedule: 'ashare_statutory',
    max_new_positions_per_day: 2,
    overrides: expect.objectContaining({
      stop_loss: -0.12,
      max_hold_days: 60,
      scoring: {},
      basic_filter: { exclude_st: true },
    }),
  }))

  // 场景 C: 候选方案显式包含 overrides 时，保留候选自身的 overrides 并补全策略默认项
  const candidateWithOverrides: ResearchCandidate = {
    ...makeCandidate(),
    id: 'cand-hs300-r813a-custom-ov',
    config: {
      ...makeCandidate().config,
      overrides: { stop_loss: -0.10, max_hold_days: 45 },
    },
  }
  await act(async () => root.render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <StrategyBacktest loadCandidate={candidateWithOverrides} />
      </QueryClientProvider>
    </MemoryRouter>,
  ))
  await act(async () => { await new Promise(r => setTimeout(r, 40)) })
  vi.mocked(startBacktest).mockClear()
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'hs300_r813a_half_neutral_p15_c2',
    overrides: expect.objectContaining({
      stop_loss: -0.10,
      max_hold_days: 45,
      scoring: {},
      basic_filter: { exclude_st: true },
    }),
  }))

  // 场景 D: 跨页首次挂载直接传入 loadCandidate，且旧策略已在 QueryClient 缓存并含脏 saved.overrides 时不回流污染
  await act(async () => root.unmount())
  root = createRoot(host)
  client.setQueryData(QK.strategyDetail('momentum_builtin'), momentumStrategy)
  await act(async () => root.render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <StrategyBacktest loadCandidate={makeCandidate()} />
      </QueryClientProvider>
    </MemoryRouter>,
  ))
  await act(async () => { await new Promise(r => setTimeout(r, 80)) })
  vi.mocked(startBacktest).mockClear()
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    strategy_id: 'hs300_r813a_half_neutral_p15_c2',
    hs300: true,
    max_positions: 15,
    stamp_tax_schedule: 'ashare_statutory',
    max_new_positions_per_day: 2,
    overrides: expect.objectContaining({
      stop_loss: -0.12,
      max_hold_days: 60,
      scoring: {},
      basic_filter: { exclude_st: true },
    }),
  }))
})

it('手动切换 HS300 策略时按策略 limit 同步最大持仓数 (p15 vs p10)，普通策略不受影响', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue({
    indicators_ready: true,
    stats_pending: false,
    daily: { earliest_date: '2018-01-02', latest_date: '2026-12-22', trading_days: 2178 },
    enriched: { earliest_date: '2018-01-02', latest_date: '2026-12-22', trading_days: 2178 },
    etf_enriched: null,
  } as unknown as DataStatus)

  const baseStrategy: StrategyDetail = {
    id: 'normal_limit_20',
    name: '普通全市场策略',
    description: '',
    tags: ['动量'],
    source: 'custom',
    execution_backend: 'polars_expr',
    asset_types: ['stock'],
    timeframes: ['1d'],
    version: '1',
    basic_filter: {},
    params: [],
    params_defaults: {},
    scoring: {},
    scoring_directions: {},
    entry_signals: [],
    exit_signals: [],
    minute_exit_trigger_supported_signals: [],
    stop_loss: null,
    take_profit: null,
    trailing_stop: null,
    trailing_take_profit_activate: null,
    trailing_take_profit_drawdown: null,
    max_hold_days: null,
    order_by: 'score',
    descending: true,
    limit: 20,
  }
  const hs300P15: StrategyDetail = {
    ...baseStrategy,
    id: 'hs300_r813a_half_neutral_p15_c2',
    name: 'HS300 半中性 p15',
    tags: ['HS300'],
    limit: 15,
  }
  const hs300P10: StrategyDetail = {
    ...baseStrategy,
    id: 'hs300_r811a_static13_cq_p10_c3',
    name: 'HS300 现金质量 p10',
    tags: ['HS300'],
    limit: 10,
  }
  const byId: Record<string, StrategyDetail> = {
    [baseStrategy.id]: baseStrategy,
    [hs300P15.id]: hs300P15,
    [hs300P10.id]: hs300P10,
  }
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    presets: [baseStrategy, hs300P15, hs300P10],
    load_errors: [],
    legacy_migration: undefined,
  })
  vi.mocked(api.strategyGet).mockImplementation(async id => byId[id])
  vi.mocked(startBacktest).mockClear()

  await renderPage()
  const pickStrategy = async (id: string) => {
    const pickerBtn = host.querySelector<HTMLButtonElement>('button[aria-label="选择策略"]')!
    await act(async () => pickerBtn.click())
    const modal = document.body.querySelector('[role="dialog"]')!
    await act(async () => modal.querySelector<HTMLButtonElement>(`[data-strategy-option="${id}"]`)!.click())
    await act(async () => { await new Promise(r => setTimeout(r, 40)) })
  }

  // 普通策略保持默认 max_positions=10，不因 detail.limit=20 改写
  await pickStrategy('normal_limit_20')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'normal_limit_20',
    hs300: false,
    max_positions: 10,
  }))

  // 手动切换到 HS300 p15 策略 -> 自动同步 max_positions=15
  await pickStrategy('hs300_r813a_half_neutral_p15_c2')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'hs300_r813a_half_neutral_p15_c2',
    hs300: true,
    max_positions: 15,
  }))

  // 手动切换到 HS300 p10 策略 -> 自动同步回 max_positions=10
  await pickStrategy('hs300_r811a_static13_cq_p10_c3')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'hs300_r811a_static13_cq_p10_c3',
    hs300: true,
    max_positions: 10,
  }))
})

function completedTask(context?: unknown) {
  return {
    id: 35, context, isPending: false, progress: null, error: null, reconnecting: false,
    result: {
      run_id: 'first', config: { strategy_id: 'grouped', asset_type: 'stock', hs300: true },
      strategy_info: { id: 'grouped', name: '此前沪深300结果' } as StrategyBacktestResult['strategy_info'],
      stats: {}, equity_curve: [], drawdown_curve: [], trades: [], per_symbol_stats: [], elapsed_ms: 1, error: null,
    },
  }
}

it.each([true, false])('载入同策略全市场候选后忽略旧沪深300任务，提前完成 %s', async done => {
  const previous = await loadStrategyCandidate({ hs300: true })
  await renderPage() // 父页面已消费候选
  await act(async () => runButton()!.click())
  const context = vi.mocked(startBacktest).mock.calls.at(-1)![0].context
  const task = completedTask(context)
  vi.mocked(useBacktestTask).mockReturnValue(done ? task : { ...task, isPending: true, result: null })
  await renderPage()
  expect(host.textContent).toContain(done ? '此前沪深300结果' : '停止回测')
  const next = { ...previous, id: 'next', config: { strategy_id: 'grouped', hs300: false, start: '2024-06-03', end: '2024-06-07' } }
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}><StrategyBacktest loadCandidate={next} /></QueryClientProvider></MemoryRouter>,
  ))
  await renderPage()
  vi.mocked(useBacktestTask).mockReturnValue(task)
  await renderPage()
  expect(host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')?.checked).toBe(false)
  expect(host.textContent).not.toContain('此前沪深300结果')
  expect(host.textContent).not.toContain('保存候选')
  expect(runButton()?.disabled).toBe(false)
})

it('首次提交后切页再返回，仍能停止和接收原任务，按提交时的配置持久化', async () => {
  await loadStrategyCandidate({ hs300: true, start: '2024-03-04', end: '2024-03-08' })
  await renderPage()
  await act(async () => runButton()!.click())
  const task = completedTask(vi.mocked(startBacktest).mock.calls.at(-1)![0].context)
  await act(async () => root.unmount())
  localStorage.clear()
  root = createRoot(host)
  vi.mocked(useBacktestTask).mockReturnValue({ ...task, isPending: true, result: null })
  await renderPage()
  expect(host.textContent).toContain('停止回测')
  expect(host.textContent).toContain('2024-03-04')
  vi.mocked(useBacktestTask).mockReturnValue(task)
  await renderPage()
  expect(host.textContent).toContain('此前沪深300结果')
  expect(storage.strategyBacktestLast.get(null)).toMatchObject({ selectedStrategy: 'grouped', start: '2024-03-04', hs300Enabled: true })
})

it('浏览器刷新后接收未持久化的首次回测，不把空白表单存成提交配置', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  const task = completedTask()
  vi.mocked(useBacktestTask).mockReturnValue({ ...task, isPending: true, result: null })
  await renderPage()
  expect(host.textContent).toContain('停止回测')
  vi.mocked(useBacktestTask).mockReturnValue(task)
  await renderPage()
  expect(host.textContent).toContain('此前沪深300结果')
  expect(storage.strategyBacktestLast.get(null)).toBeNull()
})

it('重连任务的配置与遗留表单独立，不用另一策略的区间补算重跑', async () => {
  const { api } = await import('@/lib/api')
  vi.mocked(api.dataStatus).mockResolvedValue(busy)
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: libraryStrategies, load_errors: [], legacy_migration: undefined })
  vi.mocked(api.strategyGet).mockResolvedValue({
    ...libraryStrategies[1], execution_backend: 'polars_expr', params: [], params_defaults: {},
    basic_filter: {}, scoring: {}, scoring_directions: {}, entry_signals: [], exit_signals: [],
  } as StrategyDetail)
  storage.strategyBacktestLast.set({
    selectedStrategy: 'ungrouped', assetType: 'stock', start: '2023-01-05', end: '2023-02-01',
  } as Parameters<typeof storage.strategyBacktestLast.set>[0])
  const task = completedTask()
  vi.mocked(useBacktestTask).mockReturnValue({ ...task, result: null, error: '市场环境数据为空' })
  await renderPage()
  expect(host.textContent).toContain('市场环境数据为空')
  expect(host.textContent).not.toContain('补算环境数据并重跑')
  vi.mocked(useBacktestTask).mockReturnValue(task)
  await renderPage()
  expect(host.textContent).toContain('此前沪深300结果')
  expect(host.textContent).toContain('当前表单未同步原任务参数')
  expect(storage.strategyBacktestLast.get(null)).toMatchObject({ selectedStrategy: 'ungrouped', start: '2023-01-05' })
  await selectStrategy('grouped')
  expect(host.textContent).not.toContain('此前沪深300结果')
  expect(host.textContent).not.toContain('当前表单未同步原任务参数')
})

it.each(['unchanged', 'scope', 'unmount', 'manual'])('补算只在原回测表单未变且仍挂载时自动重跑 %s', async change => {
  const { api } = await import('@/lib/api')
  await loadStrategyCandidate({ hs300: false, start: '2024-03-04', end: '2024-03-08' })
  await renderPage()
  await act(async () => runButton()!.click())
  const context = vi.mocked(startBacktest).mock.calls.at(-1)![0].context
  vi.mocked(useBacktestTask).mockReturnValue({ ...completedTask(context), result: null, error: '市场环境数据为空' })
  await renderPage()
  let finish!: () => void
  vi.mocked(api.regimeRecompute).mockImplementationOnce(() => new Promise(resolve => {
    finish = () => resolve({ ok: true, computed: 3 })
  }))
  const recompute = [...host.querySelectorAll('button')].find(b => b.textContent === '补算环境数据并重跑')!
  await act(async () => recompute.click())
  expect(api.regimeRecompute).toHaveBeenCalledWith('2024-03-04', '2024-03-08')
  if (change === 'scope') {
    const toggle = host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!
    await act(async () => toggle.click())
    expect(toggle.checked).toBe(true)
  }
  if (change === 'unmount') await act(async () => root.render(null))
  if (change === 'manual') await act(async () => runButton()!.click())
  vi.mocked(startBacktest).mockClear()
  await act(async () => finish())
  if (change === 'unchanged') {
    expect(startBacktest).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ force: true, hs300: false }))
  } else expect(startBacktest).not.toHaveBeenCalled()
})
