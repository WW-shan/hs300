// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { QK } from '@/lib/queryKeys'
import { StrategyExecutionPanel } from './StrategyExecutionPanel'
import { executionApi, sourceFromReport, type ExecutionPreview } from './executionClient'
import { api, type StrategyDetail } from '@/lib/api'

vi.mock('@/lib/api', () => ({ api: {
  screenerStrategies: vi.fn(async () => ({ presets: [{ id: 'demo', name: '示例策略' }] })),
  backtestCandidates: vi.fn(async () => ({ items: [{ id: 'candidate', name: '回测候选', kind: 'strategy' }] })),
} }))
vi.mock('@/lib/backtestTask', () => ({ useBacktestTask: () => null }))
vi.mock('./executionClient', async importOriginal => ({ ...await importOriginal<typeof import('./executionClient')>(), executionApi: {
  state: vi.fn(), preview: vi.fn(), bind: vi.fn(), enabled: vi.fn(),
} }))

const preview: ExecutionPreview = { revision: 'a'.repeat(64), differences: ['佣金最低 5 元，与回测存在差异'], snapshot: {
  strategy_id: 'demo', name: '示例策略', source: '回测候选', params: { threshold: 9 },
  overrides: { entry_signals: ['entry'], exit_signals: ['exit'] }, symbols: null, max_positions: 10,
  max_exposure_pct: .8, position_sizing: 'equal', initial_capital: 100000,
  fees: { commission_pct: .00025, stamp_tax_pct: .001, slippage_bps: 5 },
} }
let host: HTMLDivElement
let root: Root
let qc: QueryClient
beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  vi.mocked(executionApi.state).mockResolvedValue({ binding: null })
  vi.mocked(executionApi.preview).mockResolvedValue(preview)
  vi.mocked(executionApi.bind).mockResolvedValue({ binding: { ...preview, enabled: true, status: 'waiting', message: '等待当日收盘数据确认', last_bar: null, events: [] } })
  host = document.createElement('div'); document.body.append(host)
  root = createRoot(host)
  qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
})
afterEach(async () => { await act(async () => root.unmount()); qc.clear(); host.remove(); vi.clearAllMocks() })
async function flush() { await act(async () => { await new Promise(r => setTimeout(r, 20)) }) }
async function render(account = 'account-a') {
  await act(async () => root.render(<QueryClientProvider client={qc}><StrategyExecutionPanel key={account} account={account} /></QueryClientProvider>))
  await flush()
}
it('候选增删改后刷新已挂载的模拟盘候选列表', async () => {
  await render()
  await click('绑定参数快照')
  expect(api.backtestCandidates).toHaveBeenCalledTimes(1)
  await act(async () => { await qc.invalidateQueries({ queryKey: QK.researchCandidates }) })
  expect(api.backtestCandidates).toHaveBeenCalledTimes(2)
  expect(qc.getQueryData(QK.researchCandidates)).toBeUndefined()
})

function button(text: string) { return [...document.querySelectorAll('button')].find(b => b.textContent === text)! }
async function click(text: string) { await act(async () => button(text).click()); await flush() }
async function select(label: string, value: string) {
  const el = document.querySelector(`select[aria-label="${label}"]`) as HTMLSelectElement
  await act(async () => { el.value = value; el.dispatchEvent(new Event('change', { bubbles: true })) }); await flush()
}

it('shows the bound minute strategy timing and fixed budget', async () => {
  vi.mocked(executionApi.state).mockResolvedValue({ binding: {
    ...preview, enabled: true, status: 'waiting', message: '等待分钟信号', last_bar: null, events: [],
    snapshot: { ...preview.snapshot, timing_label: '盘中确认，隔日收盘卖出', fixed_budget: 50000,
      entry_label: '分钟确认', exit_label: '收盘卖出' },
  } })
  await render()
  expect(host.textContent).toContain('盘中确认，隔日收盘卖出')
  expect(host.textContent).toContain('每笔预算 50,000 元')
  expect(host.textContent).toContain('分钟确认 / 收盘卖出')
  expect(host.textContent).not.toContain('收盘确认 → 次日开盘')
})

it('previews the selected candidate and binds exactly the reviewed revision', async () => {
  await render()
  expect(host.textContent).toContain('绑定参数快照')
  await click('绑定参数快照')
  await select('回测候选', 'candidate')
  await click('预览并核对参数')
  expect(executionApi.preview).toHaveBeenCalledWith('account-a', { candidate_id: 'candidate' })
  expect(document.body.textContent).toContain('threshold')
  expect(document.body.textContent).toContain('佣金最低 5 元')
  await click('确认参数并启用跟单')
  expect(executionApi.bind).toHaveBeenCalledWith('account-a', { candidate_id: 'candidate' }, preview.revision, false)
  expect(document.querySelector('[role="dialog"]')).toBeNull()
  expect(host.textContent).toContain('示例策略 · 已启用')
})

it.each([
  [null, '当前沪深300成分'],
  [['000001.SZ', '600000.SH'], '当前沪深300成分与指定的 2 只股票取交集'],
] as const)('shows the dynamic entry scope before binding %j', async (symbols, label) => {
  vi.mocked(executionApi.preview).mockResolvedValueOnce({ ...preview, snapshot: {
    ...preview.snapshot, symbols: symbols ? [...symbols] : null,
    hs300: true, hs300_scope: 'current_official', max_new_positions_per_day: 2,
  } })
  await render(); await click('绑定参数快照'); await select('回测候选', 'candidate'); await click('预览并核对参数')
  const dialog = document.querySelector('[role="dialog"]')!
  expect(dialog.textContent).toContain(label)
  expect(dialog.textContent).not.toContain('全市场 A 股')
  expect(dialog.textContent).toContain('每个信号日最多提交 2 笔买单')
})

it.each(['回测候选', '当前策略配置'])('warns about missing entry scope even for a legacy label of %s', async source => {
  vi.mocked(executionApi.state).mockResolvedValue({ binding: {
    ...preview, enabled: true, status: 'waiting', message: '等待交易日收盘', last_bar: null, events: [],
    snapshot: { ...preview.snapshot, timeframe: '1d', source },
  } })
  await render()
  expect(host.textContent).toContain('旧快照未记录沪深300设置')
  expect(host.textContent).not.toContain('全市场 A 股')
})

it('shows the statutory sale-date stamp tax in place of the fixed account rate', async () => {
  vi.mocked(executionApi.preview).mockResolvedValueOnce({ ...preview, snapshot: {
    ...preview.snapshot, stamp_tax_schedule: 'ashare_statutory',
  } })
  await render(); await click('绑定参数快照'); await select('回测候选', 'candidate'); await click('预览并核对参数')
  const dialog = document.querySelector('[role="dialog"]')!
  expect(dialog.textContent).toContain('卖出印花税按成交日法定税率计算')
  expect(dialog.textContent).not.toContain('印花税千')
})

it('shows the mandatory member scope of dedicated strategies independently of the optional filter', async () => {
  vi.mocked(executionApi.preview).mockResolvedValueOnce({ ...preview, snapshot: {
    ...preview.snapshot, hs300: false, requires_current_members: true,
  } })
  await render(); await click('绑定参数快照'); await select('回测候选', 'candidate'); await click('预览并核对参数')
  expect(document.querySelector('[role="dialog"]')!.textContent).toContain('策略要求完整的当前沪深300成分')
})

it('clears a reviewed snapshot when source changes and resets the dialog when reopened', async () => {
  await render(); await click('绑定参数快照'); await select('回测候选', 'candidate'); await click('预览并核对参数')
  await select('参数来源', 'strategy')
  expect(button('确认参数并启用跟单')).toBeUndefined()
  await act(async () => (document.querySelector('button[aria-label="关闭"]') as HTMLButtonElement).click())
  await click('绑定参数快照')
  expect((document.querySelector('select[aria-label="回测候选"]') as HTMLSelectElement).value).toBe('')
  expect(button('预览并核对参数').disabled).toBe(true)
})

it('does not offer archived strategies when creating an execution binding', async () => {
  vi.mocked(api.screenerStrategies).mockResolvedValueOnce({ presets: [
    { id: 'active', name: '活跃策略', library: { group: 'g', group_name: '观察组', archived: false } },
    { id: 'old', name: '归档策略', library: { group: 'g', group_name: '观察组', archived: true } },
  ] as StrategyDetail[], load_errors: [], legacy_migration: undefined })
  await render()
  await click('绑定参数快照')
  await select('参数来源', 'strategy')
  const choice = document.querySelector('select[aria-label="策略"]')!
  expect(choice.textContent).toContain('活跃策略')
  expect(choice.textContent).not.toContain('归档策略')
  expect(choice.querySelector('optgroup')?.label).toBe('观察组')
})

it('isolates accounts and reports loading failures without showing another account binding', async () => {
  await render('account-a')
  vi.mocked(executionApi.state).mockRejectedValueOnce(new Error('扩展未就绪'))
  await render('account-b')
  expect(executionApi.state).toHaveBeenCalledWith('account-b')
  expect(host.textContent).toContain('扩展未就绪')
  expect(button('绑定参数快照').disabled).toBe(true)
  await click('重试')
  expect(button('绑定参数快照').disabled).toBe(false)
})

it('keeps binding errors visible and allows re-preview after dependencies change', async () => {
  await render(); await click('绑定参数快照'); await select('回测候选', 'candidate'); await click('预览并核对参数')
  vi.mocked(executionApi.bind).mockRejectedValueOnce(new Error('策略在预览后发生变化'))
  await click('确认参数并启用跟单')
  expect(document.querySelector('[role="alert"]')?.textContent).toContain('预览后发生变化')
  expect(document.querySelector('[role="dialog"]')).not.toBeNull()
})

it('reads only config and effective strategy info from a full report', () => {
  const config = { strategy_id: 'demo', params: { n: 8 }, symbols: null, hs300: true, hs300_scope: 'current_official' }
  expect(sourceFromReport({ config, resolved_symbols: ['000001.SZ'], strategy_info: { id: 'demo' }, trades: [{ private: true }] })).toEqual({ config, strategy_info: { id: 'demo' }, label: '导入的回测配置' })
  expect(() => sourceFromReport({ config: { factor_name: 'close' } })).toThrow('策略 ID')
  expect(() => sourceFromReport({ error: 'failed', config: { strategy_id: 'demo' } })).toThrow('失败')
})

it('keeps the latest selected report when the earlier file finishes reading last', async () => {
  await render(); await click('绑定参数快照'); await select('参数来源', 'report')
  const input = document.querySelector('input[type="file"]') as HTMLInputElement
  const choose = async (read: Promise<string>) => {
    Object.defineProperty(input, 'files', { configurable: true, value: [{ size: 80, text: () => read }] })
    await act(async () => { input.dispatchEvent(new Event('change', { bubbles: true })) })
  }
  let finishFirst!: (contents: string) => void
  await choose(new Promise(resolve => { finishFirst = resolve }))
  const config = { strategy_id: 'demo', hs300: true, hs300_scope: 'current_official' }
  await choose(Promise.resolve(JSON.stringify({ config })))
  await act(async () => { finishFirst(JSON.stringify({ strategy_id: 'demo', hs300: false })) })
  await click('预览并核对参数')
  expect(executionApi.preview).toHaveBeenCalledWith('account-a', expect.objectContaining({ config }))
})

it('refreshes original orders after recovery even when the decision journal lacks order ids', async () => {
  const orderKey = ['paper', 'orders', 'account-a'] as const
  qc.setQueryData(orderKey, { orders: [] })
  vi.mocked(executionApi.state).mockResolvedValueOnce({ binding: { ...preview, enabled: true, status: 'running', message: '当日信号已处理', last_bar: '2026-10-26', events: [] } })
  await render()
  expect(qc.getQueryState(orderKey)?.isInvalidated).toBe(true)
})
