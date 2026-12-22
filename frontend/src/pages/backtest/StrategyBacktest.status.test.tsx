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
import type { DataStatus, ResearchCandidate, StrategyBacktestResult, StrategyDetail } from '@/lib/api'
import { startBacktest, useBacktestTask } from '@/lib/backtestTask'
import { storage } from '@/lib/storage'
import { QK } from '@/lib/queryKeys'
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
  researchCandidateCreate: vi.fn(async () => ({})),
  hs300Current: vi.fn(async () => ({ count: 300, as_of: '2026-12-21', source: 'csindex', fetched_at: '2026-12-21T16:00:00', members: [] })),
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
  const { api } = await import('@/lib/api')
  vi.mocked(api.enginePriceViews).mockResolvedValue([])
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [], load_errors: [], legacy_migration: undefined })
  vi.mocked(useBacktestTask).mockReturnValue(null)
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
})

afterEach(async () => {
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
  } as unknown as Parameters<typeof storage.strategyBacktestLast.set>[0])

  await renderPage()
  expect(host.textContent).toContain('法定时刻表')
  await act(async () => runButton()!.click())
  expect(startBacktest).toHaveBeenLastCalledWith(expect.objectContaining({
    strategy_id: 'hs300_r813a_half_neutral_p15_c2',
    hs300: true,
    stamp_tax_schedule: 'ashare_statutory',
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

  // 模拟回测完成写入 strategyBacktestLast (持久化 hs300Enabled=true 与 hs300AutoEnabled=true)
  vi.mocked(useBacktestTask).mockReturnValue({
    id: 9,
    isPending: false,
    progress: null,
    error: null,
    reconnecting: false,
    result: {
      run_id: 'hs300-done',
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
