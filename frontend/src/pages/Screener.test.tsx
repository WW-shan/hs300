// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Screener } from './Screener'
import { api, type KlineRow } from '@/lib/api'
import { toast } from '@/components/Toast'
import { useQuoteStream } from '@/lib/useQuoteStream'
import { QK } from '@/lib/queryKeys'
import { storage } from '@/lib/storage'

const state = vi.hoisted(() => ({
  pool: ['minute', 'daily'],
  groups: [] as { id: string; name: string }[],
  groupById: {} as Record<string, string>,
  addToPool: vi.fn(),
  removeFromPool: vi.fn<(id: string, successMessage?: string) => Promise<void>>(),
  prune: vi.fn(),
  builderSaved: null as null | ((id: string, researchOnly?: boolean) => Promise<void>),
  showCandle: false,
  prefs: { screener_auto_run: false },
}))
vi.mock('@/lib/api', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api')>()
  return { ...original, api: { ...original.api,
    screenerTradingDates: vi.fn(), screenerStrategies: vi.fn(), strategyList: vi.fn(), screenerCachedSummary: vi.fn(), screenerCachedResult: vi.fn(), screenerCached: vi.fn(),
    screenerRunPreset: vi.fn(), screenerRunAll: vi.fn(), screenerBatchResults: vi.fn(), strategyReload: vi.fn(), klineDailyBatch: vi.fn(),
    screenerColumnProfiles: vi.fn(), screenerResultExt: vi.fn(),
    strategyGet: vi.fn(async (id: string) => ({
      id, name: id === 'daily' ? '日线策略' : '分钟策略', source: 'custom', description: '', tags: [],
      execution_backend: id === 'daily' ? 'polars_expr' : 'minute_filter', asset_types: ['stock'],
      timeframes: [id === 'daily' ? '1d' : '1m'], version: '1', basic_filter: {}, params: [],
      params_defaults: {}, scoring: {}, scoring_directions: {}, entry_signals: [], exit_signals: [],
      minute_exit_trigger_supported_signals: [], stop_loss: null, take_profit: null, trailing_stop: null,
      trailing_take_profit_activate: null, trailing_take_profit_drawdown: null, max_hold_days: null,
      order_by: 'score', descending: true, limit: 50,
    })),
    strategySaveConfig: vi.fn(async () => ({ ok: true })),
    strategySaveComposite: vi.fn(),
    strategyPatchConfig: vi.fn(async () => ({ ok: true })),
    strategyResetConfig: vi.fn(async () => ({ ok: true })),
    customSignalsOptions: vi.fn(async () => ({ fields: [], groups: [], stringFields: [] })),
    customSignalsList: vi.fn(async () => ({ signals: [] })),
    factorColumns: vi.fn(async () => ({ columns: [] })),
    extDataSchemaAll: vi.fn(async () => ({ items: [] })),
    watchlistList: vi.fn(async () => ({ symbols: [] })),
    monitorRulesList: vi.fn(async () => ({ rules: [] })),
    minuteRefreshStatus: vi.fn(async () => ({ enabled: false, running: false })),
    hs300Current: vi.fn(async () => ({ as_of: '2026-11-06', source: 'csindex', count: 1,
      fetched_at: '2026-11-06T09:00:00+08:00', members: [{ symbol: '600519.SH', name: 'M' }] })),
  } }
})
vi.mock('@/lib/useSharedQueries', () => ({
  usePreferences: () => ({ data: state.prefs }),
  useCapabilities: () => ({ data: { capabilities: {} } }),
  useQuoteStatus: () => ({ data: { running: false, is_trading_hours: false } }),
}))
vi.mock('@/lib/useDataVersions', () => ({ useDataVersions: () => {} }))
vi.mock('@/lib/useStrategyPool', () => ({ useStrategyPool: () => ({
  pool: state.pool,
  groups: state.groups,
  groupNames: new Map(state.groups.map(g => [g.id, g.name])),
  metaMap: new Map(state.pool.map(id => [id, { group: state.groupById[id] ?? null, archived: false, archived_at: null, added_at: '2026-01-01T00:00:00' }])),
  archivedIds: [],
  isLoading: false,
  isError: false,
  addToPool: state.addToPool, removeFromPool: state.removeFromPool, reorderPool: vi.fn(),
  archiveStrategy: vi.fn(), unarchiveStrategy: vi.fn(), discardRecord: vi.fn(),
  setStrategyGroup: vi.fn(), createGroup: vi.fn(), renameGroup: vi.fn(),
  reorderGroups: vi.fn(), deleteGroup: vi.fn(),
  handleStrategyDeleted: vi.fn(),
  prune: state.prune, isInPool: (id: string) => state.pool.includes(id),
}) }))
vi.mock('@/lib/useSharedMutations', () => ({ useWatchlistBatchAdd: () => ({ mutate: vi.fn(), isPending: false }) }))
vi.mock('@/components/ListColumnCustomizer', () => ({ ListColumnCustomizer: () => null }))
vi.mock('@/components/screener/StrategyBuilderDialog', () => ({ StrategyBuilderDialog: (props: { onSavedId: typeof state.builderSaved }) => {
  state.builderSaved = props.onSavedId
  return null
} }))
vi.mock('@/components/StockPreviewDialog', () => ({ StockPreviewDialog: () => null }))
vi.mock('@/components/screener/ScreenerTable', () => ({
  ScreenerTable: ({ rows, klineData }: { rows: { symbol: string; close?: number; change_pct?: number; rank__bid?: number }[]; klineData: Record<string, KlineRow[]> }) => (
    <output data-candles={JSON.stringify(klineData)} data-bid={rows[0]?.rank__bid}>{rows.map(row => `${row.symbol} ${row.close ?? ''} ${row.change_pct ?? ''}`).join(',')}</output>
  ),
}))
vi.mock('@/components/Toast', () => ({ toast: vi.fn() }))

class MockQuoteSource extends EventTarget {
  static current: MockQuoteSource

  constructor() {
    super()
    MockQuoteSource.current = this
  }

  close() {}

  emit(event: string, revision: string) {
    this.dispatchEvent(new MessageEvent(event, { data: JSON.stringify({ revision }) }))
  }
}

function QuoteStream({ enabled }: { enabled: boolean }) {
  useQuoteStream(enabled, undefined)
  return null
}

let host: HTMLDivElement
let root: Root
let client: QueryClient
const day = '2026-11-06'
const errorMessage = '策略参数已变化，请重新计算'

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  vi.useFakeTimers()
  vi.setSystemTime(new Date(day + 'T10:00:00+08:00'))
  vi.clearAllMocks()
  vi.mocked(api.screenerBatchResults).mockReset().mockImplementation(async (date, ids) => batchFor(date, ids))
  state.showCandle = false
  state.pool = ['minute', 'daily']
  state.groups = []
  state.groupById = {}
  state.removeFromPool.mockReset().mockResolvedValue(undefined)
  state.prefs.screener_auto_run = false
  localStorage.clear()
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} unobserve() {} })
  vi.stubGlobal('fetch', vi.fn(() => { throw new Error('Unexpected network request in Screener test') }))
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  vi.mocked(api.screenerColumnProfiles).mockImplementation(async () => ({
    revision: '1', bindings: {}, profiles: [], columns: state.showCandle ? [{
      id: 'builtin:candle', visible: true, source: { type: 'builtin', key: 'candle' }, label: '日K',
      candleConfig: { days: 2, eventColors: true },
    }] : null,
  }))
  vi.mocked(api.screenerTradingDates).mockResolvedValue({ available_dates: ['2026-11-04', day], holiday_dates: ['2026-10-01'] })
  vi.mocked(api.screenerStrategies).mockResolvedValue({ presets: [
    { id: 'minute', name: '分钟策略', source: 'custom', asset_types: ['stock'], timeframes: ['1m'] },
    { id: 'daily', name: '日线策略', source: 'custom', asset_types: ['stock'], timeframes: ['1d'] },
  ] } as any)
  vi.mocked(api.screenerCachedSummary).mockResolvedValue({ as_of: day, results: {
    minute: { as_of: day, total: 5 }, daily: { as_of: day, total: 1 },
  }, today_ever_counts: {}, minute_pending: [] } as any)
  vi.mocked(api.screenerCachedResult).mockResolvedValue({ result: {
    as_of: day, strategy: 'daily', total: 1, rows: [{ symbol: '000001.SZ', score: 1 }], elapsed_ms: 0,
  }, strategy_ids_by_symbol: {}, today_ever_rows: null } as any)
  vi.mocked(api.screenerRunPreset).mockRejectedValue(new Error(errorMessage))
})

afterEach(async () => {
  await act(async () => root.unmount())
  client.clear()
  host.remove()
  vi.clearAllTimers()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

async function tick() {
  await act(async () => { await vi.advanceTimersByTimeAsync(20) })
}

async function render(realtimeEnabled?: boolean) {
  await act(async () => root.render(
    <MemoryRouter><QueryClientProvider client={client}>
      {realtimeEnabled !== undefined && <QuoteStream enabled={realtimeEnabled} />}
      <Screener />
    </QueryClientProvider></MemoryRouter>,
  ))
  await tick()
}

it('refreshes the complete daily and minute library before adding a saved minute strategy', async () => {
  const all = (await api.screenerStrategies(undefined, 'all')).presets
  vi.mocked(api.screenerStrategies).mockImplementation(async (_asset, timeframe = '1d') => ({
    presets: timeframe === 'all' ? all : all.filter(item => item.timeframes.includes('1d')),
    load_errors: [], legacy_migration: undefined,
  }))
  await render()
  await act(async () => { await state.builderSaved!('minute', false) })
  expect(api.screenerStrategies).toHaveBeenLastCalledWith(undefined, 'all')
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

async function clickCard(name: string) {
  const button = [...host.querySelectorAll('button')].find(el => el.textContent?.includes(name))
  expect(button).toBeTruthy()
  await act(async () => button!.click())
  await tick()
}

it('adds a new composite to the pool once and scans it after refreshing the library', async () => {
  await render()
  await clickCard('叠加策略')
  const choice = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('日线策略') && el.textContent.includes('daily'))!
  await act(async () => choice.click())
  const library = await api.screenerStrategies()
  const id = 'composite_new'
  vi.mocked(api.strategySaveComposite).mockResolvedValueOnce({ ok: true, strategy_id: id, path: '', source: 'composite', meta: {} })
  vi.mocked(api.screenerStrategies).mockResolvedValue({ ...library, presets: [...library.presets, { ...library.presets[1], id, name: '新叠加', source: 'composite' }] })
  vi.mocked(api.screenerRunAll).mockResolvedValueOnce({ as_of: day, results: { [id]: { total: 1, as_of: day } } })
  const create = [...host.querySelectorAll('button')].find(el => el.textContent === '创建')!
  await act(async () => create.click())
  await tick()
  expect(state.addToPool).toHaveBeenCalledExactlyOnceWith(id)
  expect(api.screenerRunAll).toHaveBeenCalledExactlyOnceWith(day, [id], 'stock', '1d', false)
})

it('requests only the selected columns on the first run and does not reload profiles per card', async () => {
  const ext = (fieldName: string) => ({
    id: 'ext:rank:' + fieldName, label: fieldName, visible: true,
    source: { type: 'ext' as const, configId: 'rank', fieldName },
  })
  vi.mocked(api.screenerColumnProfiles).mockResolvedValueOnce({
    revision: '1', columns: [ext('daily')], bindings: { minute: 'auction' },
    profiles: [{ id: 'auction', name: '竞价专用', columns: [ext('bid')] }],
  })
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    strategy: 'minute', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: 'A', rank__bid: 1 }],
  })
  await render()
  await clickCard('日线策略')
  expect(api.screenerCachedResult).toHaveBeenLastCalledWith('daily', 'rank.daily', false, day, undefined)
  await clickCard('分钟策略')
  expect(api.screenerRunPreset).toHaveBeenCalledWith('minute', undefined, day, 'rank.bid', 'stock', '1m', true, false)
  expect(host.querySelector('[title="列表配置"]')?.textContent).toContain('竞价专用')
  await clickCard('日线策略')
  expect(host.querySelector('[title="列表配置"]')?.textContent).toContain('全局默认')
  expect(api.screenerColumnProfiles).toHaveBeenCalledTimes(1)
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
  expect(api.screenerResultExt).not.toHaveBeenCalled()
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

it('reuses an in-flight preference read on a quick click, and projects changed fields without rescanning', async () => {
  const bid = (snapshotAt: string) => ({
    id: 'ext:rank:bid', label: '竞价', visible: true,
    source: { type: 'ext' as const, configId: 'rank', fieldName: 'bid' },
    extDisplay: { displayMode: 'text' as const, snapshotAt },
  })
  const dataAt = (time: string) => ({
    revision: time, columns: [], bindings: { minute: 'auction' },
    profiles: [{ id: 'auction', name: '竞价专用', columns: [bid(time)] }],
  })
  let ready!: (value: ReturnType<typeof dataAt>) => void
  vi.mocked(api.screenerColumnProfiles).mockImplementationOnce(() => new Promise(resolve => { ready = resolve }))
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    strategy: 'minute', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: 'A', rank__bid: 10 }],
  })
  await render()
  await clickCard('分钟策略')
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  expect(host.textContent).toContain('正在读取列方案')
  await act(async () => ready(dataAt('09:20')))
  await tick()
  expect(api.screenerColumnProfiles).toHaveBeenCalledTimes(1)
  expect(api.screenerRunPreset).toHaveBeenCalledWith('minute', undefined, day, 'rank.bid@09:20', 'stock', '1m', true, false)
  expect(host.querySelector('output')?.dataset.bid).toBe('10')

  let finish!: (value: Awaited<ReturnType<typeof api.screenerResultExt>>) => void
  vi.mocked(api.screenerResultExt).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  client.setQueryData(QK.screenerColumnProfiles, dataAt('09:25'))
  await tick()
  expect(api.screenerResultExt).toHaveBeenCalledWith(['A'], day, 'rank.bid@09:25')
  expect(host.querySelector('output')?.dataset.bid).toBeUndefined()
  await act(async () => finish({ values: { A: { rank__bid: 20 } } }))
  await tick()
  expect(host.querySelector('output')?.dataset.bid).toBe('20')
  client.setQueryData(QK.screenerColumnProfiles, dataAt('09:20'))
  await tick()
  expect(host.querySelector('output')?.dataset.bid).toBe('10')
  expect(api.screenerResultExt).toHaveBeenCalledTimes(1)
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

it('uses local defaults on read failure and retries without overwriting any profiles', async () => {
  vi.mocked(api.screenerColumnProfiles).mockRejectedValueOnce(new Error('offline'))
  localStorage.setItem('screener_result_columns', JSON.stringify([{
    id: 'ext:local:n', visible: true, label: '本地字段', source: { type: 'ext', configId: 'local', fieldName: 'n' },
  }]))
  await render()
  await clickCard('日线策略')
  expect(api.screenerCachedResult).toHaveBeenLastCalledWith('daily', 'local.n', false, day, undefined)
  await clickCard('列方案读取失败，重试')
  expect(api.screenerColumnProfiles).toHaveBeenCalledTimes(2)
  expect(host.querySelector('[title="列表配置"]')?.textContent).toContain('全局默认')
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
})

it.each(['ETF', 'HS300', 'date', 'card'])('drops a pending minute run when %s changes before profiles load', async change => {
  let finish!: (value: Awaited<ReturnType<typeof api.screenerColumnProfiles>>) => void
  vi.mocked(api.screenerColumnProfiles).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  vi.mocked(api.screenerRunPreset).mockImplementation(async (id, _pool, date) => ({
    strategy: id, as_of: date!, total: 1, rows: [{ symbol: '600519.SH' }], elapsed_ms: 0,
  }))
  await render()
  await clickCard('分钟策略')
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  if (change === 'ETF') await clickCard('ETF')
  if (change === 'HS300') await selectHs300()
  if (change === 'date') await act(async () => dateArrow('上一个交易日').click())
  if (change === 'card') await clickCard('日线策略')
  await tick()
  await act(async () => finish({ revision: '1', bindings: {}, profiles: [], columns: null }))
  await tick()
  expect(vi.mocked(api.screenerRunPreset).mock.calls.map(call => call[2])).toEqual(change === 'date' ? ['2026-11-04'] : [])
})

it('uses a bound ETF layout even with zero hits and does not request a second time for layout changes', async () => {
  const library = await api.screenerStrategies()
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    ...library, presets: library.presets.map(s => ({ ...s, asset_types: ['stock', 'etf'] })),
  })
  const columns = ['z', 'a'].map(fieldName => ({
    id: 'ext:fund:' + fieldName, visible: true, label: fieldName, source: { type: 'ext' as const, configId: 'fund', fieldName },
  }))
  const snapshot = {
    revision: '1', columns: [], profiles: [{ id: 'p', name: '基金', columns }], bindings: { daily: 'p' },
  }
  vi.mocked(api.screenerColumnProfiles).mockResolvedValueOnce(snapshot)
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    strategy: 'daily', as_of: day, total: 0, elapsed_ms: 0, rows: [],
  })
  await render()
  await clickCard('ETF')
  await clickCard('日线策略')
  expect(api.screenerRunPreset).toHaveBeenCalledWith('daily', undefined, day, 'fund.a,fund.z', 'etf', '1d', true, false)
  expect(host.querySelector('[title="列表配置"]')?.textContent).toContain('基金')
  expect(host.textContent).toContain('无命中')
  client.setQueryData(QK.screenerColumnProfiles, {
    ...snapshot, profiles: [{ id: 'p', name: '基金量价', columns: [...columns].reverse() }],
  })
  await tick()
  expect(host.querySelector('[title="列表配置"]')?.textContent).toContain('基金量价')
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
  expect(api.screenerCachedResult).not.toHaveBeenCalled()
  expect(api.screenerResultExt).not.toHaveBeenCalled()
})

async function openStrategySettings(name: string) {
  const card = [...host.querySelectorAll('button')].find(el => el.textContent?.includes(name))!.parentElement!
  await act(async () => card.querySelector<HTMLButtonElement>('button[title="策略设置"]')!.click())
  await tick()
}

function settingsRemoveButton(name: string) {
  return host.querySelector<HTMLButtonElement>(`[role="dialog"] header button[aria-label="将「${name}」移出已选策略"]`)
}

it('warns when a HS300 preset runs on the full market and respects the scope toggle', async () => {
  const strategies = await api.screenerStrategies(undefined, 'all')
  const library = { group: 'hs300_core', group_name: '沪深300', archived: false, archived_at: null, added_at: null }
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    ...strategies, presets: strategies.presets.map(s => s.id === 'daily' ? { ...s, library } : s),
  })
  await render()
  await clickCard('日线策略')
  expect(host.textContent).toContain('沪深300策略当前按全市场筛选')
  await selectHs300()
  await clickCard('日线策略')
  expect(host.textContent).not.toContain('沪深300策略当前按全市场筛选')
  const checkbox = host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!
  await act(async () => checkbox.click())
  await tick()
  await clickCard('日线策略')
  expect(checkbox.checked).toBe(false)
  expect(host.textContent).toContain('沪深300策略当前按全市场筛选')
})

it('clears the saved card rows and both counts while its recomputation is pending', async () => {
  const summary = await api.screenerCachedSummary()
  vi.mocked(api.screenerCachedSummary).mockResolvedValue({ ...summary, today_ever_counts: { daily: 8 } })
  vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(() => {}))
  await render()
  await clickCard('日线策略')
  const card = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('日线策略'))!
  expect(card.textContent).toContain('1')
  expect(card.textContent).toContain('7')
  expect(host.querySelector('output')?.textContent).toContain('000001.SZ')
  await openStrategySettings('日线策略')
  await clickCard('保存设置')
  expect(host.querySelector('output')?.textContent ?? '').not.toContain('000001.SZ')
  expect(card.textContent).not.toMatch(/[17]/)
})

it.each(['complete', 'pending'])('discards %s single-card rows and badges after a settings change in another window', async state => {
  const result = { strategy: 'minute', as_of: day, total: 23, rows: [{ symbol: '600519.SH' }], elapsed_ms: 0 }
  let finish!: () => void
  vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(resolve => { finish = () => resolve(result) }))
  await render()
  await selectHs300()
  await clickCard('分钟策略')
  const card = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('分钟策略'))!
  if (state === 'complete') {
    await act(async () => finish())
    await tick()
    expect(host.querySelector('output')?.textContent).toContain('600519.SH')
    expect(card.textContent).toContain('23')
  }
  await act(async () => { window.dispatchEvent(new StorageEvent('storage', { key: 'tsp-strategy-library-changed', newValue: 'next' })) })
  if (state === 'pending') await act(async () => finish())
  await tick()
  expect(host.querySelector('output')?.textContent ?? '').not.toContain('600519.SH')
  expect(card.textContent).not.toContain('23')
})

it.each([['daily', '日线策略', '1d'], ['minute', '分钟策略', '1m']] as const)(
  'ignores a pending %s batch after settings change in another window and recalculates its count',
  async (id, label, timeframe) => {
    state.pool = [id]
    state.prefs.screener_auto_run = true
    let resultPublished = false
    vi.mocked(api.screenerCachedSummary).mockImplementation(async (_task, date) => ({
      as_of: date ?? day,
      results: resultPublished ? { [id]: { as_of: date ?? day, total: 17 } } : {},
      today_ever_counts: {}, updated_at: null,
    }))
    type Batch = Awaited<ReturnType<typeof api.screenerRunAll>>
    let finishOld!: (result: Batch) => void
    let finishNew!: (result: Batch) => void
    vi.mocked(api.screenerRunAll).mockReset()
      .mockImplementationOnce(() => new Promise(resolve => { finishOld = resolve }))
      .mockImplementationOnce(() => new Promise(resolve => { finishNew = resolve }))
    await render()
    await tick()
    const card = [...host.querySelectorAll('button')].find(el => el.textContent?.includes(label))!
    expect(api.screenerRunAll).toHaveBeenCalledExactlyOnceWith(day, [id], 'stock', timeframe, true)

    await act(async () => {
      window.dispatchEvent(new StorageEvent('storage', { key: 'tsp-strategy-library-changed', newValue: 'next' }))
      finishOld({ as_of: day, results: { [id]: { as_of: day, total: 23 } } })
    })
    await tick()
    expect(card.textContent).not.toContain('23')
    await act(async () => {
      await vi.waitFor(() => expect(api.screenerRunAll).toHaveBeenCalledTimes(2))
    })
    expect(api.screenerRunAll).toHaveBeenCalledTimes(2)
    resultPublished = true
    await act(async () => finishNew({ as_of: day, results: { [id]: { as_of: day, total: 17 } } }))
    await tick()
    expect(card.textContent).toContain('17')
  },
)

it('ignores a pending batch when a strategy is saved in the current window', async () => {
  state.pool = ['daily']
  state.prefs.screener_auto_run = true
  vi.mocked(api.screenerCachedSummary).mockResolvedValue({
    as_of: null, results: {}, today_ever_counts: {}, updated_at: null,
  })
  type Batch = Awaited<ReturnType<typeof api.screenerRunAll>>
  let finishOld!: (result: Batch) => void
  vi.mocked(api.screenerRunAll).mockReset()
    .mockImplementationOnce(() => new Promise(resolve => { finishOld = resolve }))
    .mockResolvedValueOnce({ as_of: day, results: { daily: { as_of: day, total: 17 } } })
  await render()
  await tick()
  const card = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('日线策略'))!
  expect(api.screenerRunAll).toHaveBeenCalledOnce()

  await openStrategySettings('日线策略')
  await clickCard('保存设置')
  await tick()
  expect(api.strategyPatchConfig).toHaveBeenCalledOnce()
  expect(api.screenerRunPreset).toHaveBeenCalledOnce()
  await act(async () => finishOld({ as_of: day, results: { daily: { as_of: day, total: 23 } } }))
  await tick()
  expect(card.textContent).not.toContain('23')
})

it.each(['保存设置', '重置默认'])('reloads the daily strategy and its result once after %s', async action => {
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    strategy: 'daily', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: '000001.SZ', score: 1 }],
  })
  await render()
  await clickCard('日线策略')
  await openStrategySettings('日线策略')
  vi.clearAllMocks()
  await clickCard(action)
  expect(api.screenerStrategies).toHaveBeenCalledOnce()
  expect(api.screenerRunPreset).toHaveBeenCalledOnce()
  expect(api.screenerCachedSummary).toHaveBeenCalledOnce()
  expect(api.screenerCachedResult).toHaveBeenCalledOnce()
})

it.each(['保存设置', '一键应用', '重载'])('replaces an unfinished first HS300 batch after %s', async action => {
  let finish!: (value: ReturnType<typeof batchFor>) => void
  vi.mocked(api.screenerBatchResults).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    .mockImplementation(async (date, ids) => ({
      as_of: date, results: Object.fromEntries(ids.map(id => [id, { as_of: date, total: 0, rows: [] }])),
    }))
  await render()
  await selectHs300()
  await toggleAll()
  expect(api.screenerBatchResults).toHaveBeenCalledExactlyOnceWith(day, ['daily'], 'stock', '1d', true, undefined)
  if (action === '保存设置') await openStrategySettings('日线策略')
  if (action === '一键应用') {
    await act(async () => host.querySelector<HTMLButtonElement>('[title^="默认基础参数"]')!.click())
    await tick()
  }
  await clickCard(action)
  if (action === '一键应用') await clickCard('确认覆盖')
  await tick()
  await act(async () => finish(batchFor(day, ['daily'])))
  await tick()
  expect(host.querySelector('output')).toBeNull()
  expect(host.textContent).toContain('无命中')
  expect(vi.mocked(api.screenerBatchResults).mock.calls.map(call => call[1])).toEqual([['daily'], ['daily'], ['minute']])
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
})

it.each(['保存设置', '重载'])('keeps an unfinished daily detail from overwriting the new result after %s', async action => {
  state.pool = ['daily']
  let finish!: (value: Awaited<ReturnType<typeof api.screenerCachedResult>>) => void
  const result = { strategy: 'daily', as_of: day, total: 0, elapsed_ms: 0, rows: [] }
  const fresh = { result, strategy_ids_by_symbol: {}, today_ever_rows: null, updated_at: null }
  vi.mocked(api.screenerCachedResult).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    .mockResolvedValue(fresh)
  if (action === '保存设置') vi.mocked(api.screenerRunPreset).mockResolvedValueOnce(result)
  else vi.mocked(api.screenerRunAll).mockResolvedValueOnce({ as_of: day, results: { daily: { as_of: day, total: 0 } } })
  await render()
  await clickCard('日线策略')
  expect(api.screenerCachedResult).toHaveBeenCalledOnce()
  if (action === '保存设置') await openStrategySettings('日线策略')
  await clickCard(action)
  await tick()
  await act(async () => finish({ ...fresh, result: { ...result, rows: [{ symbol: '000001.SZ' }], total: 1 } }))
  await tick()
  expect(host.querySelector('output')).toBeNull()
  expect(host.textContent).toContain('无命中')
  expect(api.screenerCachedResult).toHaveBeenCalledTimes(2)
})

it.each(['late result', 'failed settings rerun'])('preserves the open daily detail during a minute strategy %s', async action => {
  let finish!: (value: Awaited<ReturnType<typeof api.screenerCachedResult>>) => void
  vi.mocked(api.screenerCachedResult).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await render()
  if (action === 'late result') {
    let complete!: (value: Awaited<ReturnType<typeof api.screenerRunPreset>>) => void
    vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(resolve => { complete = resolve }))
    await clickCard('分钟策略')
    await clickCard('日线策略')
    await act(async () => complete({ strategy: 'minute', as_of: day, total: 0, rows: [], elapsed_ms: 0 }))
  } else {
    await clickCard('日线策略')
    await openStrategySettings('分钟策略')
    await clickCard('保存设置')
  }
  await tick()
  await act(async () => finish({
    result: { strategy: 'daily', as_of: day, total: 1, rows: [{ symbol: '000002.SZ' }], elapsed_ms: 0 },
    strategy_ids_by_symbol: {}, today_ever_rows: null, updated_at: null,
  }))
  await tick()
  expect(api.screenerRunPreset).toHaveBeenCalledOnce()
  expect(api.screenerCachedResult).toHaveBeenCalledOnce()
  expect(host.querySelector('output')?.textContent).toContain('000002.SZ')
})

it.each(['success', 'error'])('preserves a pending HS300 single result when saving another card ends in %s', async outcome => {
  let finish!: (value: Awaited<ReturnType<typeof api.screenerRunPreset>>) => void
  const preset = vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  if (outcome === 'success') preset.mockResolvedValueOnce({ strategy: 'daily', as_of: day, total: 0, rows: [], elapsed_ms: 0 })
  else preset.mockRejectedValueOnce(new Error('日线策略重算失败'))
  await render()
  await selectHs300()
  await clickCard('分钟策略')
  await openStrategySettings('日线策略')
  await clickCard('保存设置')
  expect(preset.mock.calls.map(call => call[0])).toEqual(['minute', 'daily'])
  await act(async () => finish({ strategy: 'minute', as_of: day, total: 1, rows: [{ symbol: '600519.SH' }], elapsed_ms: 0 }))
  await tick()
  expect(host.querySelector('output')?.textContent ?? '').toContain('600519.SH')
  if (outcome === 'success') {
    const dailyCard = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('日线策略'))
    expect(dailyCard?.textContent).toContain('0')
  } else {
    expect(host.querySelector('[aria-label="重试日线策略"]')).not.toBeNull()
  }
})

it('uses only the visible HS300 batch after editing a strategy in the all-strategies view', async () => {
  state.pool = ['daily']
  vi.mocked(api.screenerBatchResults).mockResolvedValue({
    as_of: day, results: { daily: { as_of: day, total: 1, rows: [{ symbol: '600519.SH', score: 1 }] } },
  })
  await render()
  await selectHs300()
  await act(async () => host.querySelector<HTMLButtonElement>('[title="显示全部策略个股"]')!.click())
  await tick()
  await openStrategySettings('日线策略')
  vi.clearAllMocks()
  await clickCard('保存设置')
  expect(api.screenerBatchResults).toHaveBeenCalledOnce()
  expect(api.screenerBatchResults).toHaveBeenCalledWith(day, ['daily'], 'stock', '1d', true, undefined)
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  expect(api.screenerCachedSummary).not.toHaveBeenCalled()
})

it('reruns an open HS300 card once after applying defaults to all stock strategies', async () => {
  const result = { strategy: 'daily', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: '600519.SH', score: 1 }] }
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce(result).mockResolvedValueOnce({ ...result, total: 0, rows: [] })
  await render()
  await selectHs300()
  await clickCard('日线策略')
  expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  await act(async () => host.querySelector<HTMLButtonElement>('[title^="默认基础参数"]')!.click())
  await tick()
  vi.clearAllMocks()
  await clickCard('一键应用')
  await clickCard('确认覆盖')
  expect(api.strategyPatchConfig).toHaveBeenCalledTimes(2)
  expect(api.screenerRunPreset).toHaveBeenCalledOnce()
  expect(api.screenerRunPreset).toHaveBeenCalledWith('daily', undefined, day, undefined, 'stock', '1d', false, true)
  expect(host.querySelector('output')?.textContent ?? '').not.toContain('600519.SH')
  expect(api.screenerBatchResults).not.toHaveBeenCalled()
})

it('keeps a new settings dialog open when the previous save finishes late', async () => {
  let finish!: () => void
  vi.mocked(api.strategyPatchConfig).mockImplementationOnce(() => new Promise(resolve => { finish = () => resolve({ ok: true }) }))
  await render()
  await openStrategySettings('日线策略')
  await clickCard('保存设置')
  await act(async () => host.querySelector<HTMLButtonElement>('[role="dialog"] header button[aria-label="关闭"]')!.click())
  await openStrategySettings('分钟策略')
  await act(async () => finish())
  await tick()
  expect(host.querySelector('[role="dialog"] header')?.textContent).toContain('分钟策略')
})

it('honors the saved display limit on first open and after a change from another window', async () => {
  const presets = (await api.screenerStrategies(undefined, 'all')).presets
  vi.mocked(api.screenerStrategies).mockResolvedValueOnce({ presets: presets.map(s => ({ ...s, display_limit: 1 })) } as any)
  vi.mocked(api.screenerCachedResult).mockResolvedValueOnce({ result: {
    as_of: day, strategy: 'daily', total: 2, rows: [{ symbol: 'FIRST', score: 2 }, { symbol: 'SECOND', score: 1 }], elapsed_ms: 0,
  }, strategy_ids_by_symbol: {}, today_ever_rows: null } as any)
  await render()
  await clickCard('日线策略')
  expect(host.querySelector('output')?.textContent).toContain('FIRST')
  expect(host.querySelector('output')?.textContent).not.toContain('SECOND')
  client.setQueryData([...QK.screenerStrategies('all'), 'all'], { presets })
  await tick()
  expect(host.querySelector('output')?.textContent).toContain('SECOND')
})

it('offers removal in the settings header and clears the results only after the saved pool changes', async () => {
  await render()
  await clickCard('日线策略')
  expect(host.textContent).not.toContain('移出已选')
  await openStrategySettings('日线策略')
  const remove = settingsRemoveButton('日线策略')!

  // 写入失败时池快照不变，当前结果保留，按钮可重试。
  await act(async () => remove.click())
  expect(state.removeFromPool).not.toHaveBeenCalled()
  await clickCard('确认移出')
  expect(remove.disabled).toBe(false)
  expect(host.querySelector('output')?.textContent).toContain('000001.SZ')

  let finish!: () => void
  state.removeFromPool.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await act(async () => remove.click())
  expect(state.removeFromPool).toHaveBeenCalledTimes(1)
  await clickCard('确认移出')
  expect(remove.disabled).toBe(true)
  await act(async () => remove.click())
  expect(state.removeFromPool.mock.calls.map(([id]) => id)).toEqual(['daily', 'daily'])
  state.pool = ['minute']
  await act(async () => finish())
  await render()
  expect(settingsRemoveButton('日线策略')).toBeNull()
  expect(host.querySelector('[role="dialog"] header')?.textContent).toContain('日线策略')
  expect(host.querySelector('output')).toBeNull()
  expect(host.textContent).toContain('分钟策略')
  expect(host.textContent).toContain('点击策略卡片查看策略结果')
  await clickCard('保存设置')
  expect(api.strategyPatchConfig).toHaveBeenCalledWith('daily', expect.objectContaining({ name: '日线策略' }))
  expect(api.strategySaveConfig).not.toHaveBeenCalled()
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  expect(host.querySelector('[role="dialog"]')).toBeNull()
})

it('removes the configured strategy while another result is open and preserves settings opened during the request', async () => {
  let finishScan!: (value: Awaited<ReturnType<typeof api.screenerRunPreset>>) => void
  vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(resolve => { finishScan = resolve }))
  let finishRemoval!: () => void
  state.removeFromPool.mockImplementationOnce(() => new Promise(resolve => { finishRemoval = resolve }))
  await render()
  await clickCard('分钟策略')
  await clickCard('日线策略')
  await openStrategySettings('分钟策略')
  await act(async () => settingsRemoveButton('分钟策略')!.click())
  await clickCard('确认移出')
  expect(state.removeFromPool.mock.calls.map(([id]) => id)).toEqual(['minute'])
  await act(async () => host.querySelector<HTMLButtonElement>('[role="dialog"] header button[aria-label="关闭"]')!.click())
  await openStrategySettings('日线策略')
  expect(settingsRemoveButton('日线策略')?.disabled).toBe(false)
  state.pool = ['daily']
  await act(async () => finishRemoval())
  await render()
  await act(async () => finishScan({ strategy: 'minute', as_of: day, total: 1, elapsed_ms: 1, rows: [{ symbol: 'OLD' }] }))
  await tick()
  expect(settingsRemoveButton('日线策略')?.disabled).toBe(false)
  expect(host.querySelector('output')?.textContent).toContain('000001.SZ')
  expect(host.textContent).not.toContain('OLD')
})

it('dismisses an unsubmitted confirmation when selection changes from elsewhere', async () => {
  await render()
  await openStrategySettings('日线策略')
  await act(async () => settingsRemoveButton('日线策略')!.click())
  expect(host.textContent).toContain('确认移出')
  state.pool = ['minute']
  await render()
  expect(host.textContent).not.toContain('确认移出')
  state.pool = ['minute', 'daily']
  await render()
  expect(host.textContent).not.toContain('确认移出')
  expect(settingsRemoveButton('日线策略')).toBeTruthy()
  expect(state.removeFromPool).not.toHaveBeenCalled()
})

const candleSymbol = '000001.SZ'
const sealed: KlineRow = { date: day, open: 10, high: 11, low: 9.9, close: 11, volume: 10, signal_limit_up: true }
function displayedCandles(): KlineRow[] {
  return JSON.parse(host.querySelector('output')?.dataset.candles ?? '{}')[candleSymbol] ?? []
}

async function selectHistoricalDay() {
  await clickCard(day)
  const button = [...document.body.querySelectorAll('button')].find(el => el.textContent === '4' && !el.disabled)!
  await act(async () => button.click())
  await tick()
}

function dateArrow(label: '上一个交易日' | '下一个交易日') {
  return host.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!
}

function latestTradingDayButton() {
  return host.querySelector<HTMLButtonElement>('button[aria-label="回到最新交易日"]')!
}

async function groupedPool() {
  state.groups = [{ id: 'a', name: '甲组' }, { id: 'b', name: '乙组' }]
  state.groupById = { minute: 'a', daily: 'a', second: 'b', other: 'b' }
  state.pool = ['minute', 'daily', 'second', 'other', 'loose']
  storage.screenerPoolGroupTab.set('a')
  const library = await api.screenerStrategies()
  const [minute, daily] = library.presets
  vi.mocked(api.screenerStrategies).mockResolvedValue({ ...library, presets: [
    minute, daily, { ...daily, id: 'second', name: '另一日线' },
    { ...minute, id: 'other', name: '另一分钟' }, { ...daily, id: 'loose', name: '独立策略' },
  ] })
  vi.mocked(api.screenerCachedSummary).mockImplementation(async (_, date) => ({
    as_of: date!, results: {}, today_ever_counts: {}, updated_at: null,
  }))
  vi.mocked(api.screenerRunAll).mockImplementation(async (date = day, ids = []) => ({
    as_of: date, results: Object.fromEntries(ids.map(id => [id, { as_of: date, total: 1 }])),
  }))
}

async function chooseGroup(name: string) {
  const tab = [...host.querySelectorAll<HTMLButtonElement>('[role="tab"]')].find(t => t.textContent?.startsWith(name))
  await act(async () => tab!.click())
  await tick()
  await tick()
}

it('scans only the selected group on entry and date changes, including minute and ungrouped strategies', async () => {
  await groupedPool()
  state.prefs.screener_auto_run = true
  const batch = vi.mocked(api.screenerRunAll)
  const submitted = () => batch.mock.calls.flatMap(([, ids]) => ids!).sort()
  await render()
  await tick()
  expect(submitted()).toEqual(['daily', 'minute'])
  batch.mockClear()
  await chooseGroup('乙组')
  expect(submitted()).toEqual(['other', 'second'])
  batch.mockClear()
  await selectHistoricalDay()
  await tick()
  expect(submitted()).toEqual(['other', 'second'])
  expect(batch).toHaveBeenCalledWith('2026-11-04', ['other'], 'stock', '1m', true)
  expect(batch).toHaveBeenCalledWith('2026-11-04', ['second'], 'stock', '1d', true)
  expect(api.screenerCachedSummary).toHaveBeenLastCalledWith(undefined, '2026-11-04', 'second,other')
  batch.mockClear()
  await chooseGroup('未分组')
  expect(submitted()).toEqual(['loose'])
  batch.mockClear()
  await chooseGroup('乙组')
  expect(submitted()).not.toContain('other')
  await chooseGroup('全部')
  batch.mockClear()
  await act(async () => dateArrow('下一个交易日').click())
  await tick()
  await tick()
  expect(submitted()).toEqual([...state.pool].sort())
})

it('shows an empty group at zero only when checked in the library and hides it on uncheck', async () => {
  state.groups = [{ id: 'zero', name: '观察组' }, { id: 'other', name: '备用组' }]
  state.pool = []
  vi.mocked(api.strategyList).mockResolvedValue({ strategies: [] })
  await render()
  const tabs = () => host.querySelector('[aria-label="策略分组"]')?.textContent
  expect(tabs()).not.toContain('观察组')
  const library = [...host.querySelectorAll('button')].find(b => b.textContent?.startsWith('策略库'))!
  await act(async () => library.click())
  const checkbox = document.querySelector<HTMLInputElement>('[aria-label="在策略页显示空分组：观察组"]')!
  expect(checkbox.disabled).toBe(false)
  await act(async () => checkbox.click())
  expect(tabs()).toContain('观察组0')
  expect(tabs()).not.toContain('备用组')
  expect(storage.screenerVisibleEmptyGroups.get([])).toEqual(['zero'])
  await act(async () => checkbox.click())
  expect(tabs()).not.toContain('观察组')
  expect(storage.screenerVisibleEmptyGroups.get([])).toEqual([])
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

it('keeps a saved zero-count group active through date changes without querying or scanning other groups', async () => {
  await groupedPool()
  state.groups.push({ id: 'zero', name: '观察组' })
  state.prefs.screener_auto_run = true
  storage.screenerVisibleEmptyGroups.set(['zero'])
  storage.screenerPoolGroupTab.set('zero')
  await render()
  await selectHistoricalDay()
  await tick()
  expect(host.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toBe('观察组0')
  expect(host.textContent).toContain('本组暂无已选策略')
  expect(api.screenerRunAll).not.toHaveBeenCalled()
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  expect(api.screenerCachedSummary).not.toHaveBeenCalled()
  expect(api.screenerCached).not.toHaveBeenCalled()
  await chooseGroup('甲组')
  expect(api.screenerRunAll).toHaveBeenCalledWith('2026-11-04', ['daily'], 'stock', '1d', true)
})

it('keeps an empty timeframe in the selected group instead of running the whole pool', async () => {
  await groupedPool()
  storage.screenerPoolGroupTab.set('none')
  state.prefs.screener_auto_run = true
  await render()
  await tick()
  vi.mocked(api.screenerRunAll).mockClear()
  await clickCard('分钟')
  await selectHistoricalDay()
  await tick()
  expect(host.textContent).toContain('当前周期下没有策略')
  expect(api.screenerRunAll).not.toHaveBeenCalled()
  expect(api.screenerCachedSummary).not.toHaveBeenCalledWith(undefined, '2026-11-04', undefined)
  await clickCard('日线')
  expect(api.screenerRunAll).toHaveBeenCalledWith('2026-11-04', ['loose'], 'stock', '1d', true)
})

it('uses a cached group member without computing missing strategies from other groups', async () => {
  await groupedPool()
  state.prefs.screener_auto_run = true
  vi.mocked(api.screenerCachedSummary).mockResolvedValue({
    as_of: day, results: { daily: { as_of: day, total: 1 } }, today_ever_counts: {}, updated_at: null,
  })
  await render()
  await tick()
  await clickCard('日线策略')
  expect(api.screenerRunAll).toHaveBeenCalledTimes(1)
  expect(api.screenerRunAll).toHaveBeenCalledWith(day, ['minute'], 'stock', '1m', true)
  expect(api.screenerCachedResult).toHaveBeenCalledWith('daily', undefined, false, day, 'minute,daily')
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
})

it('does not carry a pending batch into another group on a new date', async () => {
  await groupedPool()
  state.prefs.screener_auto_run = true
  const batch = vi.mocked(api.screenerRunAll)
  batch.mockImplementationOnce(async (date, ids) => ({
    as_of: date!, results: {}, pending: ids, task_id: 'previous-task',
  }))
  await render()
  await tick()
  await chooseGroup('乙组')
  batch.mockClear()
  await selectHistoricalDay()
  await tick()
  expect(batch.mock.calls.flatMap(([, ids]) => ids!).sort()).toEqual(['other', 'second'])
  expect(api.screenerCachedSummary).not.toHaveBeenCalledWith('previous-task', '2026-11-04', expect.anything())
})

it.each(['minute', 'daily'])('does not reopen a hidden %s card when stepping to another date', async id => {
  await groupedPool()
  vi.mocked(api.screenerRunPreset).mockResolvedValue({
    strategy: id, as_of: day, total: 1, rows: [{ symbol: 'OLD' }], elapsed_ms: 1,
  })
  await render()
  await clickCard(id === 'daily' ? '日线策略' : '分钟策略')
  expect(host.querySelector('output')?.textContent).toContain('OLD')
  await chooseGroup('乙组')
  expect(host.querySelector('output')).toBeNull()
  await selectHistoricalDay()
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

it('limits cached results, totals and failures to the current group', async () => {
  await groupedPool()
  state.prefs.screener_auto_run = true
  vi.mocked(api.screenerRunAll).mockImplementation(async (date, ids) => ({
    as_of: date!, results: {}, errors: ids?.includes('daily') ? { daily: '甲组出错' } : undefined,
  }))
  vi.mocked(api.screenerCached).mockResolvedValue({
    as_of: day, updated_at: null, today_ever_rows: null, today_ever_matched: null,
    results: { daily: { total: 1, as_of: day, rows: [{ symbol: 'AAA' }] },
      second: { total: 1, as_of: day, rows: [{ symbol: 'BBB' }] } },
  })
  await render()
  await tick()
  expect(host.textContent).toContain('甲组出错')
  await act(async () => host.querySelector<HTMLButtonElement>('button[title*="策略个股"]')!.click())
  await tick()
  expect(host.querySelector('output')?.textContent).toContain('AAA')
  expect(host.querySelector('output')?.textContent).not.toContain('BBB')
  await chooseGroup('乙组')
  expect(api.screenerCached).toHaveBeenLastCalledWith(undefined, false, day, 'second,other')
  expect(host.querySelector('output')?.textContent).toContain('BBB')
  expect(host.querySelector('output')?.textContent).not.toContain('AAA')
  expect(host.textContent).not.toContain('甲组出错')
  expect(host.textContent).toContain('2 策略')
})

it('steps through available trading days and updates the open strategy without opening the calendar', async () => {
  const first = '2026-09-30'
  const middle = '2026-10-08'
  const last = '2026-10-12'
  vi.mocked(api.screenerTradingDates).mockResolvedValue({
    available_dates: [first, middle, last],
    holiday_dates: ['2026-10-01', '2026-10-02', '2026-10-05', '2026-10-06', '2026-10-07'],
  })
  vi.mocked(api.screenerRunPreset).mockImplementation(async (id, _pool, date) => ({
    strategy: id, as_of: date!, total: 1, elapsed_ms: 0, rows: [{ symbol: date!, score: 1 }],
  }))
  await render()
  await clickCard('分钟策略')
  const previous = dateArrow('上一个交易日')
  const next = dateArrow('下一个交易日')
  const picker = host.querySelector<HTMLButtonElement>('[aria-label="策略日期"] button[aria-expanded]')!
  expect(picker.textContent).toBe(last)
  expect(next.disabled).toBe(true)
  // 10 月 9 日本地缺行情，10、11 日是周末。再往前跨过国庆休市。
  for (const [button, target] of [[previous, middle], [previous, first], [previous, first], [next, middle], [next, last]] as const) {
    await act(async () => button.click())
    await tick()
    expect(picker.textContent).toBe(target)
    expect(picker.getAttribute('aria-expanded')).toBe('false')
    expect(host.querySelector('output')?.textContent).toContain(target)
    expect(previous.disabled).toBe(target === first)
    expect(next.disabled).toBe(target === last)
  }
  expect(vi.mocked(api.screenerRunPreset).mock.calls.map(call => call[2])).toEqual([last, middle, first, middle, last])
  expect(api.screenerTradingDates).toHaveBeenCalledTimes(1)
})

it('returns the open strategy directly to the newest available session after its calendar updates', async () => {
  const first = '2026-11-02'
  const previousLatest = '2026-11-04'
  vi.setSystemTime(new Date('2026-11-08T10:00:00+08:00')) // 周日
  vi.mocked(api.screenerTradingDates).mockResolvedValue({ available_dates: [first, previousLatest], holiday_dates: [] })
  vi.mocked(api.screenerRunPreset).mockImplementation(async (id, _pool, date) => ({
    strategy: id, as_of: date!, total: 1, elapsed_ms: 0, rows: [{ symbol: date!, score: 1 }],
  }))
  await render()
  expect(latestTradingDayButton().disabled).toBe(true)
  await clickCard('分钟策略')
  await act(async () => dateArrow('上一个交易日').click())
  await tick()

  await act(async () => {
    client.setQueryData(QK.screenerTradingDates('stock'), { available_dates: [first, previousLatest, day], holiday_dates: [] })
  })
  await tick()
  expect(host.querySelector('output')?.textContent).toContain(first)
  const latest = latestTradingDayButton()
  expect(latest.disabled).toBe(false)
  expect(latest.textContent).toBe('')
  expect(latest.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
  expect(latest.title).toBe(`回到最新交易日（${day}）`)
  await act(async () => latest.click())
  await tick()
  expect(host.querySelector('time')?.textContent).toBe(day)
  expect(host.querySelector('output')?.textContent).toContain(day)
  expect(latestTradingDayButton().disabled).toBe(true)
  expect(vi.mocked(api.screenerRunPreset).mock.calls.map(call => call[2])).toEqual([previousLatest, first, day])
})

it('disables weekends, weekday holidays and data gaps across month boundaries without changing the strategy date', async () => {
  await render()
  await clickCard(day)
  const button = (date: string) => document.body.querySelector<HTMLButtonElement>(`button[aria-label^="${date}"]`)!
  expect(button('2026-10-31').disabled).toBe(true)
  expect(button('2026-11-01').title).toBe('休市')
  expect(button('2026-11-05').title).toBe('无本地股票行情')
  expect(button('2026-11-05').disabled).toBe(true)
  expect(button('2026-11-09').title).toBe('未来日期')
  expect(button('2026-11-04').disabled).toBe(false)
  await act(async () => document.body.querySelector<HTMLButtonElement>('[aria-label="上个月"]')!.click())
  expect(button('2026-10-01').title).toBe('休市')
  expect(button('2026-10-01').disabled).toBe(true)
  await act(async () => button('2026-10-01').click())
  expect(host.textContent).toContain(day)
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  expect(api.screenerCachedSummary).toHaveBeenCalledTimes(1)
})

it('uses the available sessions for each asset and retries a failed calendar without running a strategy', async () => {
  vi.mocked(api.screenerTradingDates).mockResolvedValueOnce({ available_dates: ['2026-11-04', day], holiday_dates: [] })
    .mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce({ available_dates: ['2026-11-03'], holiday_dates: [] })
  await render()
  await clickCard('ETF')
  expect(host.textContent).toContain('交易日读取失败')
  await clickCard('交易日读取失败，重试')
  expect(host.textContent).toContain('2026-11-03')
  expect(api.screenerTradingDates).toHaveBeenLastCalledWith('etf')
  expect(latestTradingDayButton().disabled).toBe(true)
  expect(dateArrow('上一个交易日').disabled).toBe(true)
  expect(dateArrow('下一个交易日').disabled).toBe(true)
  await clickCard('2026-11-03')
  expect(document.body.querySelector<HTMLButtonElement>(`[aria-label="${day}，无本地 ETF 行情"]`)?.disabled).toBe(true)
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

it('shows an empty calendar and sends no calculation when there are no available sessions', async () => {
  state.prefs.screener_auto_run = true
  vi.mocked(api.screenerTradingDates).mockResolvedValue({ available_dates: [], holiday_dates: [] })
  await render()
  expect(latestTradingDayButton().disabled).toBe(true)
  expect(dateArrow('上一个交易日').disabled).toBe(true)
  expect(dateArrow('下一个交易日').disabled).toBe(true)
  await clickCard('暂无可选交易日')
  const days = document.body.querySelectorAll<HTMLButtonElement>('button[aria-label^="2026-"]')
  expect(days).toHaveLength(42)
  expect([...days].every(button => button.disabled)).toBe(true)
  expect(api.screenerCachedSummary).not.toHaveBeenCalled()
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

it('keeps a late stock result out of an ETF card on the same trading day', async () => {
  const library = await api.screenerStrategies()
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    ...library, presets: library.presets.map(s => ({ ...s, asset_types: ['stock', 'etf'] })),
  })
  vi.mocked(api.screenerCachedSummary).mockResolvedValue({
    as_of: day, results: {}, today_ever_counts: {}, updated_at: null,
  })
  let finish!: (value: Awaited<ReturnType<typeof api.screenerRunPreset>>) => void
  vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await render()
  await clickCard('日线策略')
  await clickCard('ETF')
  await act(async () => finish({ strategy: 'daily', as_of: day, total: 876, elapsed_ms: 0, rows: [] }))
  await tick()
  expect(host.textContent).toContain(day)
  expect(host.textContent).toContain('日线策略')
  expect(host.textContent).not.toContain('876')
})

it.each(['ETF', 'HS300', 'date', 'timeframe'])('does not recompute an evicted detail after switching %s', async change => {
  let finish!: (value: Awaited<ReturnType<typeof api.screenerCachedResult>>) => void
  vi.mocked(api.screenerCachedResult).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  vi.mocked(api.screenerRunPreset).mockImplementation(async (id, _pool, date) => ({
    strategy: id, as_of: date!, total: 1, rows: [{ symbol: '600519.SH' }], elapsed_ms: 0,
  }))
  await render()
  await clickCard('日线策略')
  if (change === 'ETF') await clickCard('ETF')
  if (change === 'HS300') await selectHs300()
  if (change === 'date') await act(async () => dateArrow('上一个交易日').click())
  if (change === 'timeframe') await clickCard('分钟')
  await tick()
  await act(async () => finish({ result: null, strategy_ids_by_symbol: {}, today_ever_rows: null, updated_at: null }))
  await tick()
  expect(vi.mocked(api.screenerRunPreset).mock.calls.map(call => call[2])).toEqual(change === 'date' ? ['2026-11-04'] : [])
  if (change === 'date') expect(host.querySelector('time')?.textContent).toBe('2026-11-04')
  else expect(host.querySelector('output')).toBeNull()
})

it('keeps a previous trading day out of the historical view while and after its candles load', async () => {
  state.showCandle = true
  const earlier = '2026-11-04'
  const historical = { ...sealed, date: earlier, close: 10.1, signal_limit_up: false }
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  vi.mocked(api.klineDailyBatch).mockImplementation(async (_symbols, _days, _events, window) => {
    if (window?.asOf === earlier) await pending
    // 旧服务忽略 as_of 时，也不能把随后交易日的颜色带进当前结果。
    return { data: { [candleSymbol]: window?.asOf === earlier ? [historical, sealed] : [sealed] } }
  })
  vi.mocked(api.screenerRunPreset).mockResolvedValue({
    as_of: earlier, strategy: 'daily', total: 1, elapsed_ms: 0,
    rows: [{ symbol: candleSymbol, score: 1, ...sealed, candle_events: sealed }],
  })
  await render()
  await clickCard('日线策略')
  await tick()
  expect(displayedCandles()).toEqual([sealed])

  await selectHistoricalDay()
  await clickCard('日线策略')
  await tick()
  expect(host.querySelector('output')?.textContent).toContain(candleSymbol)
  expect(displayedCandles()).toEqual([])
  expect(api.klineDailyBatch).toHaveBeenLastCalledWith([candleSymbol], 2, true, { asOf: earlier })
  await act(async () => release())
  await tick()
  expect(displayedCandles()).toEqual([historical])
})

it('keeps the selected historical date when an earlier batch run returns late', async () => {
  state.pool = ['daily']
  state.prefs.screener_auto_run = true
  vi.mocked(api.screenerCachedSummary).mockResolvedValue({
    as_of: null, results: {}, today_ever_counts: {}, updated_at: null,
  })
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  vi.mocked(api.screenerRunAll).mockImplementation(async date => {
    if (date === day) await pending
    return { as_of: date!, results: { daily: { as_of: date!, total: 1 } } }
  })
  await render()
  await tick()
  expect(api.screenerRunAll).toHaveBeenCalledWith(day, ['daily'], 'stock', '1d', true)
  await selectHistoricalDay()
  await act(async () => release())
  await tick()
  expect(host.textContent).toContain('2026-11-04')
  expect(api.screenerRunAll).toHaveBeenLastCalledWith('2026-11-04', ['daily'], 'stock', '1d', true)
})

it.each([false, true])('shows each failed strategy and reason once across progress updates (initial failure: %s)', async (earlyFailure) => {
  state.pool = ['daily', 'slow', 'slower']
  state.prefs.screener_auto_run = true
  const library = await api.screenerStrategies()
  const [, daily] = library.presets
  vi.mocked(api.screenerStrategies).mockResolvedValue({ ...library, presets: [
    daily, { ...daily, id: 'slow', name: '慢策略' }, { ...daily, id: 'slower', name: '较慢策略' },
  ] })
  const taskId = 'batch-task'
  const errors = { daily: '成交量字段类型不一致' }
  const initialTask = {
    id: taskId, pending: earlyFailure ? ['slow', 'slower'] : state.pool,
    errors: earlyFailure ? errors : {}, error: null, complete: false,
  }
  const summary = { as_of: day, results: {}, today_ever_counts: {}, updated_at: null }
  vi.mocked(api.screenerCachedSummary).mockImplementation(async (id, date) => ({
    ...summary, as_of: date ?? day, task: id === taskId ? initialTask : undefined,
  }))
  vi.mocked(api.screenerRunAll).mockImplementation(async date => date === day
    ? { as_of: day, results: {}, task_id: taskId, pending: initialTask.pending, errors: initialTask.errors }
    : { as_of: date ?? null, results: {}, task_id: 'new-task', errors: {}, complete: true })

  await render()
  await tick()
  expect(api.screenerCachedSummary).toHaveBeenCalledWith(taskId, day, undefined)
  expect(host.querySelectorAll('[role="alert"]')).toHaveLength(earlyFailure ? 1 : 0)

  for (const pending of [['slower'], []]) {
    await act(async () => {
      client.setQueryData(QK.screenerSummaryForDate(day, taskId), {
        ...summary, task: { ...initialTask, pending, errors, complete: pending.length === 0 },
      })
    })
    await tick()
    const alert = host.querySelector('[role="alert"]')
    expect(alert?.textContent).toContain(day)
    expect(alert?.textContent).toContain('日线策略')
    expect(alert?.textContent?.match(/成交量字段类型不一致/g)).toHaveLength(1)
    expect(toast).not.toHaveBeenCalled()
  }

  await selectHistoricalDay()
  await tick()
  expect(host.textContent).not.toContain(errors.daily)
})

it.each(['1d', '1m'] as const)('preserves progress and retries across batches with %s first', async first => {
  state.prefs.screener_auto_run = true
  const summary = { as_of: day, results: {}, today_ever_counts: {}, updated_at: null }
  // Daily runs start first when the summary is already available.
  if (first === '1d') client.setQueryData(QK.screenerSummaryForDate(day), summary)
  const id = first === '1d' ? 'daily' : 'minute'
  const other = first === '1d' ? 'minute' : 'daily'
  const errors = { daily: '历史不足', minute: '缺少开盘价' }
  vi.mocked(api.screenerCachedSummary).mockImplementation(async task => ({
    ...summary, task: task ? { id: task, pending: [id], errors: {}, error: null, complete: false } : undefined,
  }))
  vi.mocked(api.screenerRunAll).mockImplementation(async (_date, _ids, _asset, tf) => tf === first
    ? { as_of: day, results: {}, pending: [id], task_id: 'first-task' }
    : { as_of: day, results: {}, errors: { [other]: errors[other] }, complete: true })
  await render()
  await tick()
  expect(vi.mocked(api.screenerRunAll).mock.calls.map(args => args[3])).toEqual([first])
  await act(async () => {
    client.setQueryData(QK.screenerSummaryForDate(day, 'first-task'), {
      ...summary, task: { id: 'first-task', pending: [], errors: { [id]: errors[id] }, error: null, complete: true },
    })
  })
  await tick()
  await tick()
  expect(api.screenerRunAll).toHaveBeenCalledTimes(2)
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('历史不足')
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('缺少开盘价')
  expect(toast).not.toHaveBeenCalled()
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    as_of: day, strategy: 'minute', total: 0, elapsed_ms: 1, rows: [],
  })
  await act(async () => host.querySelector<HTMLButtonElement>('[aria-label="重试分钟策略"]')!.click())
  await tick()
  expect(host.textContent).not.toContain('缺少开盘价')
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('历史不足')
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    as_of: day, strategy: 'daily', total: 0, elapsed_ms: 1, rows: [],
  })
  await clickCard('日线策略')
  expect(host.querySelector('[role="alert"]')).toBeNull()
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(2)
})

it('keeps a picked date across data updates and recalculates a daily detail evicted after its summary was read', async () => {
  const earlier = '2026-11-04'
  vi.mocked(api.screenerCachedSummary).mockImplementation(async (_task, date) => ({
    as_of: date!, results: { daily: { as_of: date!, total: 1 } }, today_ever_counts: {}, updated_at: null,
  }))
  vi.mocked(api.screenerCachedResult).mockResolvedValue({
    result: null, today_ever_rows: null, strategy_ids_by_symbol: {}, updated_at: null,
  })
  vi.mocked(api.screenerRunPreset).mockResolvedValue({
    as_of: earlier, strategy: 'daily', total: 1, elapsed_ms: 1, rows: [{ symbol: candleSymbol, close: 8.8 }],
  })
  await render()
  await selectHistoricalDay()
  await clickCard('日线策略')
  expect(host.querySelector('output')?.textContent).toContain(candleSymbol + ' 8.8')
  vi.setSystemTime(new Date('2026-11-09T10:00:00+08:00'))
  vi.mocked(api.screenerTradingDates).mockResolvedValue({ available_dates: [earlier, day, '2026-11-09'], holiday_dates: [] })
  await act(async () => { await client.invalidateQueries({ queryKey: QK.screenerTradingDates('stock') }) })
  await tick()
  expect(host.querySelector('time')?.textContent).toBe(earlier)
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
})

it('uses the selected historical session for minute candidates and rejects a different result day', async () => {
  const earlier = '2026-11-04'
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    as_of: day, strategy: 'minute', total: 1, elapsed_ms: 0, rows: [{ symbol: 'WRONG' }],
  }).mockResolvedValueOnce({
    as_of: earlier, strategy: 'minute', total: 1, elapsed_ms: 0, rows: [{ symbol: candleSymbol, close: 9.1 }],
  })
  await render()
  await selectHistoricalDay()
  await clickCard('分钟策略')
  expect(api.screenerRunPreset).toHaveBeenLastCalledWith('minute', undefined, earlier, undefined, 'stock', '1m', true, false)
  expect(host.textContent).not.toContain('WRONG')
  expect(host.textContent).toContain(`所选日期为 ${earlier}`)
  await clickCard('分钟策略')
  expect(host.querySelector('output')?.textContent).toContain(candleSymbol + ' 9.1')
})

it('updates a minute strategy from sealed to broken with daily OHLCV, without reloading history or rerunning the strategy', async () => {
  state.showCandle = true
  vi.stubGlobal('EventSource', MockQuoteSource)
  const minuteDate = day
  const initial = { ...sealed, date: minuteDate }
  let latest = initial
  vi.mocked(api.klineDailyBatch).mockImplementation(async (_symbols, _days, _events, window) =>
    ({ data: { [candleSymbol]: [window?.latestOnly ? latest : initial] } }))
  vi.mocked(api.screenerRunPreset).mockResolvedValue({
    as_of: minuteDate, strategy: 'minute', total: 1, elapsed_ms: 0,
    rows: [{ symbol: candleSymbol, score: 1, open: 10.98, high: 11, low: 10.97, close: 11, volume: 2 }],
  })
  await render(true)
  await clickCard('分钟策略')
  await tick()
  expect(displayedCandles().at(-1)).toMatchObject(initial)
  latest = { ...initial, close: 10.7, high: 11, signal_limit_up: false, signal_broken_limit_up: true, volume: 45 }
  await act(async () => MockQuoteSource.current.emit('quotes_updated', 'opened'))
  await tick()
  expect(displayedCandles().at(-1)).toMatchObject(latest)
  expect(api.klineDailyBatch).toHaveBeenLastCalledWith([candleSymbol], 1, true, { asOf: minuteDate, latestOnly: true })
  expect(vi.mocked(api.klineDailyBatch).mock.calls.filter(call => !call[3]?.latestOnly)).toEqual([[[candleSymbol], 2, true, { asOf: minuteDate }]])
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
})

it('clears a failed minute run when opening a counted daily card, without recalculating the cached strategy', async () => {
  await render()
  await clickCard('分钟策略')
  expect(host.textContent).toContain(errorMessage)

  await clickCard('日线策略')

  expect(api.screenerCachedResult).toHaveBeenCalledWith('daily', undefined, false, day, undefined)
  expect(host.textContent).toContain('000001.SZ')
  expect(host.textContent).not.toContain(errorMessage)
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
  expect(api.screenerRunAll).not.toHaveBeenCalled()
  expect(fetch).not.toHaveBeenCalled()
})

it('still displays a genuine error from the currently selected strategy', async () => {
  await render()
  await clickCard('分钟策略')
  expect(host.textContent).toContain(errorMessage)
  expect(api.screenerRunPreset).toHaveBeenCalledWith('minute', undefined, day, undefined, 'stock', '1m', true, false)
})

it('does not attach a late failure from the previous card to the cached strategy now being viewed', async () => {
  let rejectRun!: (error: Error) => void
  vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectRun = reject }))
  await render()
  await clickCard('分钟策略')
  await clickCard('日线策略')

  await act(async () => rejectRun(new Error(errorMessage)))
  await tick()

  expect(host.textContent).toContain('000001.SZ')
  expect(host.textContent).not.toContain(errorMessage)
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
})

it.each(['single', 'all'] as const)('refreshes %s strategy prices on ordinary quote events', async (view) => {
  vi.stubGlobal('EventSource', MockQuoteSource)
  const row = { symbol: '000001.SZ', close: 10, change_pct: 0.01, score: 1 }
  const daily = { as_of: day, strategy: 'daily', total: 1, elapsed_ms: 0 }
  const result = () => ({ ...daily, rows: [{ ...row }] })
  vi.mocked(api.screenerCachedResult).mockImplementation(async () => ({
    result: result(), strategy_ids_by_symbol: {}, today_ever_rows: null, updated_at: null,
  }))
  vi.mocked(api.screenerCached).mockImplementation(async () => ({
    as_of: day, results: { daily: result() }, today_ever_matched: null, today_ever_rows: null, updated_at: null,
  }))

  await render(false)
  if (view === 'single') {
    await clickCard('日线策略')
  } else {
    const allButton = host.querySelector<HTMLButtonElement>('button[title="显示全部策略个股"]')!
    await act(async () => allButton.click())
    await tick()
  }
  expect(host.querySelector('output')?.textContent).toBe('000001.SZ 10 0.01')
  vi.mocked(api.screenerCachedSummary).mockClear()

  row.close = 11
  row.change_pct = 0.02
  await act(async () => MockQuoteSource.current.emit('quotes_updated', 'disabled'))
  await tick()
  expect(host.querySelector('output')?.textContent).toBe('000001.SZ 10 0.01')

  await render(true)
  await act(async () => MockQuoteSource.current.emit('quotes_updated', 'next'))
  await tick()
  expect(host.querySelector('output')?.textContent).toBe('000001.SZ 11 0.02')
  expect(api.screenerCachedSummary).not.toHaveBeenCalled()
  expect(api.screenerRunPreset).not.toHaveBeenCalled()
  expect(api.screenerRunAll).not.toHaveBeenCalled()

  row.close = 12
  await act(async () => {
    MockQuoteSource.current.emit('quotes_updated', 'second')
    MockQuoteSource.current.emit('strategy_results_updated', 'monitor')
  })
  await tick()
  expect(host.querySelector('output')?.textContent).toBe('000001.SZ 11 0.02')
  await act(async () => { await vi.advanceTimersByTimeAsync(6_000) })
  expect(host.querySelector('output')?.textContent).toBe('000001.SZ 12 0.02')
  expect(api.screenerCachedSummary).toHaveBeenCalledTimes(1)
})

it('loads referenced ext_columns automatically and filters strategy rows via condition filter', async () => {
  vi.mocked(api.extDataSchemaAll).mockResolvedValue({
    items: [{
      id: 'ext_tdxrq', label: '通达信人气', mode: 'timeseries', market_level: false, granularity: 'daily',
      columns: [
        { name: 'symbol', type: 'VARCHAR', label: '代码' },
        { name: 'rank', type: 'BIGINT', label: '人气排名' },
      ],
    }],
  })
  vi.mocked(api.screenerCachedSummary).mockResolvedValue({
    as_of: day, results: { daily: { as_of: day, total: 3 } }, today_ever_counts: {}, minute_pending: [],
  } as any)
  vi.mocked(api.screenerCachedResult).mockImplementation(async (_sid, extCols) => {
    const withExt = extCols?.includes('ext_tdxrq.rank')
    return {
      result: {
        as_of: day, strategy: 'daily', total: 3, elapsed_ms: 1,
        rows: [
          { symbol: '300750.SZ', score: 3, ...(withExt ? { ext_tdxrq__rank: 28 } : {}) },
          { symbol: '000001.SZ', score: 2, ...(withExt ? { ext_tdxrq__rank: 260 } : {}) },
          { symbol: '600000.SH', score: 1, ...(withExt ? { ext_tdxrq__rank: null } : {}) },
        ],
      },
      strategy_ids_by_symbol: {}, today_ever_rows: null, updated_at: null,
    } as any
  })

  await render()
  await clickCard('日线策略')
  expect(host.querySelector('output')?.textContent).toContain('300750.SZ')
  expect(host.querySelector('output')?.textContent).toContain('000001.SZ')
  expect(host.querySelector('output')?.textContent).toContain('600000.SH')

  // 打开条件过滤面板 → 添加条件 (默认选通达信人气 · 人气排名 < ) → 输入 100
  const filterBtn = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('条件过滤'))!
  await act(async () => filterBtn.click())
  await tick()

  const addBtn = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('添加条件'))!
  await act(async () => addBtn.click())
  await tick()

  expect(api.screenerCachedResult).toHaveBeenLastCalledWith('daily', 'ext_tdxrq.rank', false, day, undefined)

  const input = host.querySelector<HTMLInputElement>('input[aria-label="条件 1 比较值"]')!
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
    setter.call(input, '100')
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
  await tick()

  // 仅保留人气排名 < 100 的 300750.SZ (260 与 null 均被排除)
  expect(host.querySelector('output')?.textContent).toBe('300750.SZ  ')
})

async function selectHs300() {
  const checkbox = host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!
  await act(async () => checkbox.click())
  await tick()
  expect(checkbox.checked).toBe(true)
}

function batchFor(date: string, ids: string[], symbol = '600519.SH') {
  return { as_of: date, results: Object.fromEntries(ids.map(id => [id, {
    as_of: date, total: 1, rows: [{ symbol, score: 1 }],
  }])) }
}

function allButton() {
  return host.querySelector<HTMLButtonElement>('button[title*="策略个股"]')!
}

async function toggleAll() {
  await act(async () => allButton().click())
  await tick()
}

it('waits for strategy metadata and never sends an empty or blank batch id', async () => {
  const library = await api.screenerStrategies()
  state.pool = ['', '  ', 'daily']
  let finish!: (value: typeof library) => void
  vi.mocked(api.screenerStrategies).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await render()
  await selectHs300()
  expect(allButton().disabled).toBe(true)
  await toggleAll()
  expect(api.screenerBatchResults).not.toHaveBeenCalled()
  await act(async () => finish({ ...library, presets: state.pool.map(id => ({ ...library.presets[1], id })) }))
  await tick()
  expect(allButton().disabled).toBe(false)
  await toggleAll()
  expect(api.screenerBatchResults).toHaveBeenCalledExactlyOnceWith(day, ['daily'], 'stock', '1d', true, undefined)
  await clickCard('分钟')
  expect(allButton().disabled).toBe(true)
  expect(api.screenerBatchResults).toHaveBeenCalledTimes(1)
})

it('stops a failed HS300 refresh from reusing rows, counts or the global pool until recovery', async () => {
  vi.mocked(api.screenerRunPreset).mockResolvedValue({
    strategy: 'daily', as_of: day, total: 876, elapsed_ms: 0, rows: [{ symbol: '600519.SH' }],
  })
  await render()
  await selectHs300()
  await clickCard('日线策略')
  expect(host.textContent).toContain('876')
  vi.mocked(api.hs300Current).mockRejectedValueOnce(new Error('名单获取失败'))
  await clickCard('刷新名单')
  expect(host.textContent).toContain('名单获取失败')
  expect(host.querySelector('output')).toBeNull()
  expect(host.textContent).not.toContain('876')
  const daily = [...host.querySelectorAll('button')].find(button => button.textContent?.includes('日线策略'))!
  expect(daily.disabled).toBe(true)
  expect(allButton().disabled).toBe(true)
  await clickCard('日线策略')
  await toggleAll()
  await act(async () => dateArrow('上一个交易日').click())
  await tick()
  expect(api.screenerBatchResults).not.toHaveBeenCalled()
  expect(api.screenerCached).not.toHaveBeenCalled()
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
  await clickCard('刷新名单')
  expect(daily.disabled).toBe(false)
  expect(allButton().disabled).toBe(false)
})

it('replaces an open batch when a refreshed membership has the same timestamp but different symbols', async () => {
  await render()
  await selectHs300()
  await toggleAll()
  expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  vi.mocked(api.hs300Current).mockResolvedValueOnce({ as_of: day, source: 'csindex', count: 1,
    fetched_at: '2026-11-06T09:00:00+08:00', members: [{ symbol: '300750.SZ', name: 'N' }] })
  vi.mocked(api.screenerBatchResults).mockImplementation(async (date, ids) => batchFor(date, ids, '300750.SZ'))
  await clickCard('刷新名单')
  await tick()
  expect(api.screenerBatchResults).toHaveBeenCalledTimes(4)
  expect(host.querySelector('output')?.textContent).toContain('300750.SZ')
  expect(host.querySelector('output')?.textContent).not.toContain('600519.SH')
})

it('does not fetch the corresponding global detail when leaving a scoped card', async () => {
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    strategy: 'daily', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: '600519.SH' }],
  })
  await render()
  await selectHs300()
  await clickCard('日线策略')
  await act(async () => host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!.click())
  await tick()
  expect(host.querySelector('output')).toBeNull()
  expect(api.screenerCachedResult).not.toHaveBeenCalled()
  expect(api.screenerRunPreset).toHaveBeenCalledTimes(1)
})

it.each(['group', 'date', 'close', 'ETF'])('does not start the previous minute batch after a %s change', async change => {
  await groupedPool()
  let finish!: (value: ReturnType<typeof batchFor>) => void
  vi.mocked(api.screenerBatchResults).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await render()
  await selectHs300()
  await toggleAll()
  expect(api.screenerBatchResults).toHaveBeenCalledExactlyOnceWith(day, ['daily'], 'stock', '1d', true, undefined)
  if (change === 'group') await chooseGroup('乙组')
  if (change === 'date') await act(async () => dateArrow('上一个交易日').click())
  if (change === 'close') await toggleAll()
  if (change === 'ETF') await clickCard('ETF')
  await tick()
  await act(async () => finish(batchFor(day, ['daily'])))
  await tick()
  expect(api.screenerBatchResults).not.toHaveBeenCalledWith(day, ['minute'], 'stock', '1m', true, undefined)
  if (change === 'group' || change === 'date') {
    expect(api.screenerBatchResults).toHaveBeenLastCalledWith(change === 'group' ? day : '2026-11-04',
      [change === 'group' ? 'other' : 'minute'], 'stock', '1m', true, undefined)
    expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  } else {
    expect(host.querySelector('output')).toBeNull()
  }
})

it('isolates a direct batch failure from previous rows and single errors, and retries only on demand', async () => {
  await render()
  await selectHs300()
  await clickCard('日线策略')
  expect(host.textContent).toContain(errorMessage)
  await toggleAll()
  expect(host.textContent).not.toContain(errorMessage)
  expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  await toggleAll()
  vi.mocked(api.screenerBatchResults).mockRejectedValueOnce(new Error('批算失败'))
  await toggleAll()
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('批算失败')
  expect(host.querySelector('output')).toBeNull()
  await act(async () => { await vi.advanceTimersByTimeAsync(65_000) })
  expect(api.screenerBatchResults).toHaveBeenCalledTimes(3)
  await clickCard('重试')
  expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  expect(api.screenerBatchResults).toHaveBeenCalledTimes(5)
})

it('does not combine cached stock strategies outside the active pool or timeframe', async () => {
  vi.mocked(api.screenerCached).mockResolvedValue({
    as_of: day, updated_at: null, today_ever_rows: null, today_ever_matched: null,
    results: { ...batchFor(day, ['other', 'minute'], '000001.SZ').results, ...batchFor(day, ['daily']).results },
  })
  await render()
  await clickCard('日线')
  await toggleAll()
  expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  expect(host.querySelector('output')?.textContent).not.toContain('000001.SZ')
  expect(api.screenerBatchResults).not.toHaveBeenCalled()
  expect(api.screenerRunAll).not.toHaveBeenCalled()
  await selectHs300()
  expect(api.screenerBatchResults).not.toHaveBeenCalled()
})

it.each(['missing', 'wrong date', 'non-member'])('rejects a %s batch result instead of presenting a partial total', async issue => {
  const result = batchFor(day, ['daily'], issue === 'non-member' ? '000001.SZ' : '600519.SH')
  if (issue === 'missing') delete result.results.daily
  if (issue === 'wrong date') result.results.daily.as_of = '2026-11-04'
  vi.mocked(api.screenerBatchResults).mockResolvedValueOnce(result)
  await render()
  await selectHs300()
  await toggleAll()
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('读取失败')
  expect(host.querySelector('output')).toBeNull()
  expect(api.screenerBatchResults).toHaveBeenCalledTimes(1)
})

it('rejects an out-of-scope single result if server membership changed before the page refreshed', async () => {
  vi.mocked(api.screenerRunPreset).mockResolvedValueOnce({
    strategy: 'daily', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: '000001.SZ' }],
  })
  await render()
  await selectHs300()
  await clickCard('日线策略')
  expect(host.querySelector('output')).toBeNull()
  expect(host.textContent).toContain('请刷新名单')
})

it.each(['non-member', 'wrong date', 'wrong strategy', 'offline'])(
  'discards rows and counts from a scoped card after a failed rerun (%s) and accepts a later retry', async issue => {
    const good = { strategy: 'daily', as_of: day, total: 876, elapsed_ms: 0, rows: [{ symbol: '600519.SH' }] }
    const preset = vi.mocked(api.screenerRunPreset).mockReset().mockResolvedValueOnce(good)
    if (issue === 'offline') preset.mockRejectedValueOnce(new Error('服务暂不可用'))
    else preset.mockResolvedValueOnce({
      ...good, strategy: issue === 'wrong strategy' ? 'minute' : 'daily',
      as_of: issue === 'wrong date' ? '2026-11-04' : day,
      rows: [{ symbol: issue === 'non-member' ? '000001.SZ' : '600519.SH' }],
    })
    preset.mockResolvedValueOnce(good)
    await render()
    await selectHs300()
    await clickCard('日线策略')
    expect(host.querySelector('output')?.textContent).toContain('600519.SH')
    expect(host.textContent).toContain('876')
    await clickCard('日线策略')
    expect(host.querySelector('output')).toBeNull()
    expect(host.textContent).not.toContain('876')
    if (issue === 'non-member') expect(host.textContent).toContain('请刷新名单')
    if (issue === 'wrong strategy') expect(host.textContent).toContain('策略不一致')
    await clickCard('日线策略')
    expect(host.querySelector('output')?.textContent).toContain('600519.SH')
    expect(host.textContent).toContain('876')
    expect(api.screenerRunPreset).toHaveBeenCalledTimes(3)
  },
)

it('ignores a late success from before a second scoped scan of the same card failed', async () => {
  let finish!: (value: Awaited<ReturnType<typeof api.screenerRunPreset>>) => void
  vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    .mockRejectedValueOnce(new Error('分钟策略失败')).mockRejectedValueOnce(new Error('日线策略失败'))
  await render()
  await selectHs300()
  await clickCard('日线策略')
  await clickCard('分钟策略')
  await clickCard('日线策略')
  expect(host.textContent).toContain('日线策略失败')
  await act(async () => finish({ strategy: 'daily', as_of: day, total: 876, elapsed_ms: 0, rows: [{ symbol: '600519.SH' }] }))
  await tick()
  expect(host.querySelector('output')).toBeNull()
  expect(host.textContent).not.toContain('876')
})

it('does not restore stale HS300 card totals when closing a failed batch reload', async () => {
  state.pool = ['daily']
  const batch = batchFor(day, ['daily'])
  batch.results.daily.total = 876
  vi.mocked(api.screenerBatchResults).mockResolvedValueOnce(batch).mockRejectedValueOnce(new Error('列表已过期'))
  await render()
  await selectHs300()
  await toggleAll()
  expect(host.textContent).toContain('876')
  await clickCard('重载')
  await tick()
  expect(host.textContent).toContain('列表已过期')
  await toggleAll()
  expect(host.textContent).not.toContain('876')
})

it('uses scoped ETF details on reload and only runs minute details in the minute view', async () => {
  const library = await api.screenerStrategies()
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    ...library, presets: library.presets.map(s => ({ ...s, asset_types: ['stock', 'etf'] })),
  })
  await render()
  await selectHs300()
  await clickCard('ETF')
  await toggleAll()
  expect(api.screenerBatchResults).toHaveBeenCalledWith(day, ['daily'], 'etf', '1d', false, undefined)
  expect(api.screenerBatchResults).toHaveBeenCalledWith(day, ['minute'], 'etf', '1m', false, undefined)
  await clickCard('重载')
  await tick()
  expect(api.screenerRunAll).not.toHaveBeenCalled()
  expect(api.screenerBatchResults).toHaveBeenCalledTimes(4)
  await clickCard('分钟')
  await toggleAll()
  expect(api.screenerBatchResults).toHaveBeenCalledTimes(5)
  expect(api.screenerBatchResults).toHaveBeenLastCalledWith(day, ['minute'], 'etf', '1m', false, undefined)
})

it('avoids a duplicate minute summary when viewing all minute details across dates', async () => {
  await groupedPool()
  state.prefs.screener_auto_run = true
  await render()
  await tick()
  await clickCard('分钟')
  await toggleAll()
  vi.mocked(api.screenerRunAll).mockClear()
  await act(async () => dateArrow('上一个交易日').click())
  await tick()
  await tick()
  expect(api.screenerBatchResults).toHaveBeenLastCalledWith('2026-11-04', ['minute'], 'stock', '1m', false, undefined)
  await toggleAll()
  expect(api.screenerRunAll).not.toHaveBeenCalled()
})

it('drops stock membership when switching to an ETF strategy', async () => {
  const library = await api.screenerStrategies()
  vi.mocked(api.screenerStrategies).mockResolvedValue({
    ...library, presets: library.presets.map(s => ({ ...s, asset_types: ['stock', 'etf'] })),
  })
  await render()
  await selectHs300()
  await clickCard('ETF')
  await clickCard('日线策略')
  expect(vi.mocked(api.screenerRunPreset).mock.calls.at(-1)?.slice(4)).toEqual(['etf', '1d', true, false])
})

it('clears previously displayed non-member results when switching pools', async () => {
  await render()
  await clickCard('日线策略')
  expect(host.querySelector('output')?.textContent).toContain('000001.SZ')
  await selectHs300()
  expect(host.querySelector('output')?.textContent ?? '').not.toContain('000001.SZ')
})

it('uses a scoped batch for the HS300 all-strategies view and never the global cache', async () => {
  vi.mocked(api.screenerCached).mockResolvedValue({
    as_of: day, results: { daily: { as_of: day, total: 1, rows: [{ symbol: '000001.SZ', score: 1 }] } },
    updated_at: null, today_ever_rows: null, today_ever_matched: null,
  })
  vi.mocked(api.screenerBatchResults).mockResolvedValueOnce({
    as_of: day, results: { daily: { as_of: day, total: 1, rows: [{ symbol: '600519.SH', score: 1 }] } },
  }).mockResolvedValueOnce({ as_of: day, results: { minute: { as_of: day, total: 0, rows: [] } } })
  await render()
  await selectHs300()
  await act(async () => host.querySelector<HTMLButtonElement>('[title="显示全部策略个股"]')!.click())
  await tick()
  expect(api.screenerCached).not.toHaveBeenCalled()
  expect(api.screenerBatchResults).toHaveBeenCalledWith(day, ['daily'], 'stock', '1d', true, undefined)
  expect(api.screenerBatchResults).toHaveBeenCalledWith(day, ['minute'], 'stock', '1m', true, undefined)
  expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  expect(host.querySelector('output')?.textContent).not.toContain('000001.SZ')
})

it('never appends global expired rows to a scoped result', async () => {
  vi.mocked(api.screenerCachedResult).mockResolvedValue({
    result: { strategy: 'daily', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: '000001.SZ', score: 1 }] },
    strategy_ids_by_symbol: {}, today_ever_rows: { '000001.SZ': { symbol: '000001.SZ', score: 1 } }, updated_at: null,
  })
  vi.mocked(api.screenerRunPreset).mockResolvedValue({
    strategy: 'daily', as_of: day, total: 1, elapsed_ms: 0, rows: [{ symbol: '600519.SH', score: 1 }],
  })
  await render()
  await clickCard('日线策略')
  await selectHs300()
  await clickCard('日线策略')
  await tick()
  expect(host.querySelector('output')?.textContent).toContain('600519.SH')
  expect(host.querySelector('output')?.textContent).not.toContain('000001.SZ')
})

it('ignores a delayed unscoped result after enabling the HS300 filter', async () => {
  let finish!: (value: Awaited<ReturnType<typeof api.screenerRunPreset>>) => void
  vi.mocked(api.screenerRunPreset).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await render()
  await clickCard('分钟策略')
  await selectHs300()
  await act(async () => finish({ strategy: 'minute', as_of: day, total: 876, elapsed_ms: 0, rows: [{ symbol: '000001.SZ', score: 1 }] }))
  await tick()
  expect(host.textContent).not.toContain('876')
  expect(host.querySelector('output')?.textContent ?? '').not.toContain('000001.SZ')
})
