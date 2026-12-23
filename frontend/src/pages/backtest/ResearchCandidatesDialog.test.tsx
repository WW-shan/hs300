// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { QK } from '@/lib/queryKeys'
import { ResearchCandidatesDialog } from './ResearchCandidatesDialog'

vi.mock('@/components/Toast', () => ({ toast: vi.fn() }))
vi.mock('@/lib/api', () => ({ api: {
  researchCandidates: vi.fn(), factorColumns: vi.fn(),
  strategyList: vi.fn(async () => ({ strategies: [] })),
  strategyGet: vi.fn(async () => ({
    id: 'daily', name: '日线策略', scoring: { value: 1 }, scoring_directions: { value: 'high' },
  })),
  strategyPatchConfig: vi.fn(async () => ({ ok: true })),
} }))

const host = document.createElement('div')
let root: ReturnType<typeof createRoot>
let client: QueryClient
const button = (label: string) => [...host.querySelectorAll('button')].find(b => b.textContent === label)!
const strategy = { id: 'daily', name: '日线策略', execution_backend: 'polars_expr', timeframes: ['1d'], asset_types: ['stock'] }
const item = { id: 'candidate', kind: 'factor', name: '动量', status: 'validated', source_id: 'momentum', metrics: { ic_mean: -0.1 }, config: { asset_type: 'stock' } }

async function startLink() {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  document.body.append(host)
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  client.setQueryData(QK.researchCandidates, { items: [item] })
  client.setQueryData(QK.strategyLinkOptions(), { strategies: [strategy] })
  client.setQueryData(QK.factorColumns, { columns: [{ id: 'momentum' }] })
  await act(async () => root.render(
    <QueryClientProvider client={client}><ResearchCandidatesDialog onClose={() => {}} /></QueryClientProvider>,
  ))
  await act(async () => button('加入策略').click())
}
afterEach(() => {
  act(() => root.unmount())
  host.remove()
  client.clear()
  vi.clearAllMocks()
})

it('applies only the scoring changes and updates strategy and result caches', async () => {
  await startLink()
  const keys = [QK.strategyDetail('daily'), QK.strategyList(), QK.screenerCachedSummary, ['screener-batch', 'stock']]
  keys.forEach(key => client.setQueryData(key, {}))
  await act(async () => button('应用').click())
  expect(api.strategyPatchConfig).toHaveBeenCalledWith('daily', {
    scoring: { value: 0.8, momentum: 0.2 }, scoring_directions: { value: 'high', momentum: 'low' }, scoring_replace: true,
  })
  expect(api.strategyList).toHaveBeenCalledOnce()
  keys.forEach(key => expect(client.getQueryState(key)?.isInvalidated).toBe(true))
})

it.each(['strategy', 'candidate'])('blocks a stale factor draft when the %s changes', async field => {
  await startLink()
  await act(async () => {
    if (field === 'strategy') client.setQueryData(QK.strategyLinkOptions(), { strategies: [{ ...strategy, id: 'other' }] })
    else client.setQueryData(QK.researchCandidates, { items: [{ ...item, status: 'rejected' }] })
    await new Promise(resolve => setTimeout(resolve, 0))
  })
  expect(button('应用').disabled).toBe(true)
  await act(async () => button('应用').click())
  expect(api.strategyPatchConfig).not.toHaveBeenCalled()
})
