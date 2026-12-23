// @vitest-environment jsdom
import { act, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { expect, it, vi } from 'vitest'
import { Factors } from '../Factors'
import { startAutoMining } from '@/lib/miningTask'

vi.mock('@/lib/miningTask', () => ({ startAutoMining: vi.fn() }))
vi.mock('@/components/Modal', () => ({ Modal: ({ children }: { children: ReactNode }) => children }))
vi.mock('@/components/Toast', () => ({ toast: vi.fn() }))
vi.mock('@/components/PageHeader', () => ({ PageHeader: () => null }))
vi.mock('@/components/ResourceTransferDialog', () => ({ ResourceTransferButton: () => null }))
vi.mock('./ResearchCandidatesDialog', () => ({ ResearchCandidatesDialog: () => null }))
vi.mock('../factors/FactorLibrary', () => ({ FactorLibrary: () => null }))
vi.mock('../factors/FactorComposite', () => ({ FactorComposite: () => null }))
vi.mock('../factors/FactorEditor', () => ({ FactorEditor: () => null }))
vi.mock('./MiningWorkbench', () => ({ MiningWorkbench: () => <div>最近运行</div> }))
vi.mock('./FactorBacktest', async importOriginal => ({
  ...await importOriginal<typeof import('./FactorBacktest')>(),
  FactorBacktest: ({ initialFactorName }: { initialFactorName: string }) => <div>查看 {initialFactorName}</div>,
}))
vi.mock('@/lib/api', () => ({ api: {
  factorColumns: async () => ({ columns: [{ id: 'turnover_rate', label: '换手率', group: '成交', desc: '' }] }),
  watchlistGroups: async () => ({ groups: [] }),
  watchlistList: async () => ({ symbols: [] }),
  hs300Current: async () => ({ members: [], fetched_at: new Date().toISOString() }),
  miningAvailability: async () => ({ eligible: true, trading_bars: 480 }),
} }))

function History() {
  const navigate = useNavigate()
  return <><output>{useLocation().search}</output>
    <button onClick={() => navigate(-1)}>后退</button><button onClick={() => navigate(1)}>前进</button>
    <button onClick={() => navigate('?tab=discover&view=single&focus=turnover_rate')}>单因子</button></>
}

it('keeps batch controls mounted through auto-mining, tab clicks and browser history', async () => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  const host = document.createElement('div')
  const root = createRoot(host)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const click = (name: string) => act(async () => [...host.querySelectorAll('button')].find(btn => btn.textContent?.trim() === name)!.click())
  const url = () => host.querySelector('output')!.textContent
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/factors']}>
      <QueryClientProvider client={client}><Factors /><History /></QueryClientProvider>
    </MemoryRouter>))
    await act(async () => new Promise(resolve => setTimeout(resolve, 10)))
    const search = host.querySelector<HTMLInputElement>('input[placeholder*="搜索因子"]')!
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(search, '换手')
      search.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await click('自动挖掘')
    await click('开始自动挖掘')
    expect(startAutoMining).toHaveBeenCalledOnce()
    expect(url()).toBe('?tab=discover&view=mining')
    expect(host.textContent).toContain('最近运行')
    await click('批量筛选')
    expect(url()).toBe('?tab=discover&view=batch')
    expect(host.textContent).not.toContain('最近运行')
    await click('后退')
    expect(host.textContent).toContain('最近运行')
    await click('前进')
    expect(host.textContent).not.toContain('最近运行')
    await click('单因子')
    expect(host.textContent).toContain('查看 turnover_rate')
    await click('← 返回批量')
    expect(url()).toBe('?tab=discover&view=batch')
    expect(host.querySelector('input[placeholder*="搜索因子"]')).toBe(search)
    expect(search.value).toBe('换手')
  } finally {
    await act(async () => root.unmount())
    client.clear()
    vi.unstubAllGlobals()
  }
})
