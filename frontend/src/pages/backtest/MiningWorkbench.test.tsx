// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { toast } from '@/components/Toast'
import { api } from '@/lib/api'
import { clearMiningTask } from '@/lib/miningTask'
import { MiningWorkbench } from './MiningWorkbench'

vi.mock('@/components/Toast', () => ({ toast: vi.fn() }))
vi.mock('@/lib/useSharedQueries', () => ({ usePreferences: () => ({ data: {} }) }))
vi.mock('@/lib/useSharedMutations', () => ({ useToggleRealtimeQuotes: () => ({ isPending: false }) }))
vi.mock('./components/MiningLockControl', () => ({ MiningLockControl: () => null }))
vi.mock('@/lib/api', () => ({ api: {
  factorColumns: async () => ({ columns: [{ id: 'momentum', group: '动量', label: '动量因子' }] }),
  strategyList: async () => ({ strategies: [] }), miningRuns: async () => ({ items: [] }),
  miningAvailability: async () => ({ eligible: true, trading_bars: 500 }),
  regimeLatest: async () => ({ row: {} }), miningConfig: async () => null,
  miningStart: vi.fn(async () => { throw new Error('测试终止') }),
} }))

let host: HTMLDivElement
let root: Root
let client: QueryClient
beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('fetch', async () => Response.json({ items: [] }))
  host = document.createElement('div')
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
})
afterEach(() => {
  act(() => root.unmount())
  client.clear()
  clearMiningTask()
  vi.restoreAllMocks()
  vi.clearAllMocks()
  localStorage.clear()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})
async function render() {
  await act(async () => root.render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
    <QueryClientProvider client={client}><MiningWorkbench /></QueryClientProvider>
  </MemoryRouter>))
  await act(async () => { await vi.advanceTimersByTimeAsync(1) })
}

it('浏览器无法写入草稿时，仍然可以切换资产并查看工作台', async () => {
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('quota') })
  await render()
  const asset = host.querySelector('select')!
  act(() => { asset.value = 'etf'; asset.dispatchEvent(new Event('change', { bubbles: true })) })
  expect(asset.value).toBe('etf')
  expect(host.textContent).toContain('动量因子')
})

it('清空佣金不能自动按零成本挖掘，明确输入零才提交', async () => {
  await render()
  const fees = host.querySelector<HTMLInputElement>('input[inputmode=decimal]')!
  const start = [...host.querySelectorAll('button')].find(b => b.textContent === '开始挖掘')!
  const setFees = (value: string) => act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(fees, value)
    fees.dispatchEvent(new Event('input', { bubbles: true }))
  })
  setFees(' ')
  await act(async () => start.click())
  expect(api.miningStart).not.toHaveBeenCalled()
  expect(toast).toHaveBeenCalledWith(expect.stringContaining('佣金'), 'error')
  setFees('0')
  await act(async () => start.click())
  expect(api.miningStart).toHaveBeenCalledWith(expect.objectContaining({ commission_pct: 0, stamp_tax_pct: 0.0005 }))
})
