// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { FactorBacktest } from './FactorBacktest'
import { FactorDiscovery } from './FactorDiscovery'

const fixtures = vi.hoisted(() => ({
  factorRuns: [] as Record<string, unknown>[],
  factorBatches: [] as Record<string, unknown>[],
}))

vi.mock('@/lib/api', () => ({
  api: {
    dataIntegrity: async () => ({ report: null, blocking_assets: [], data_revisions: {} }),
    watchlistList: async () => ({ symbols: [] }),
    watchlistGroups: async () => ({ groups: [] }),
    miningLockStatus: async () => ({ locked: false }),
    miningRuns: async () => ({ items: [] }),
    miningConfig: async () => ({ enabled: false }),
    factorColumns: async () => ({ columns: [
      { id: 'turnover_rate', label: '换手率', group: '成交', desc: '' },
      { id: 'ext_alt_hs300_dividend_yield', label: 'HS300另类因子·股息率', group: '扩展数据', desc: '' },
      { id: 'uf_r811a_static13_cq', label: 'HS300 13核心+现金质量残差', group: 'HS300核心研究', desc: '' },
    ] }),
    factorRun: async (payload: Record<string, unknown>) => {
      fixtures.factorRuns.push(payload)
      return { error: 'fixture result', config: payload }
    },
    factorBatch: async (payload: Record<string, unknown>) => {
      fixtures.factorBatches.push(payload)
      return { error: 'fixture batch', config: payload, results: [], n_symbols: 2, n_dates: 10, elapsed_ms: 5 }
    },
    researchCandidateCreate: async () => ({ ok: true }),
    hs300Current: async () => ({
      as_of: '2026-09-30',
      source: 'csindex',
      fetched_at: '2026-10-08T12:00:00+08:00',
      count: 2,
      members: [
        { symbol: '600001.SH', name: 'A' },
        { symbol: '000002.SZ', name: 'B' },
      ],
    }),
  },
}))

let host: HTMLDivElement
let root: Root
let client: QueryClient

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  localStorage.clear()
  sessionStorage.clear()
  fixtures.factorRuns = []
  fixtures.factorBatches = []
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
})

afterEach(async () => {
  await act(async () => root.unmount())
  client.clear()
  host.remove()
})

async function waitFor(assertion: () => void) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    await act(async () => new Promise(resolve => setTimeout(resolve, 0)))
    try {
      assertion()
      return
    } catch {
      // Keep waiting for the query/mutation state to settle.
    }
  }
  assertion()
}

async function waitForElement<T extends Element>(selector: string): Promise<T> {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    const element = host.querySelector<T>(selector)
    if (element) return element
    await act(async () => new Promise(resolve => setTimeout(resolve, 0)))
  }
  throw new Error('element not found: ' + selector)
}

it('uses the official current HS300 filter without injecting a fixed symbols pool', async () => {
  await act(async () => root.render(
    <QueryClientProvider client={client}>
      <FactorBacktest initialFactorName="turnover_rate" />
    </QueryClientProvider>,
  ))

  const checkbox = await waitForElement<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')
  await waitFor(() => expect(checkbox.disabled).toBe(false))
  await act(async () => checkbox.click())

  const runButton = Array.from(host.querySelectorAll('button'))
    .find(button => button.textContent?.includes('开始因子分析')) as HTMLButtonElement
  expect(runButton).toBeDefined()
  await waitFor(() => expect(runButton.disabled).toBe(false))
  await act(async () => runButton.click())
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(1))

  expect(fixtures.factorRuns[0]).toEqual(expect.objectContaining({
    hs300: true,
    symbols: null,
  }))
})

it('auto-enables HS300 filter when selecting HS300 factors, allows manual uncheck, and resets on non-HS300 factor', async () => {
  await act(async () => root.render(
    <QueryClientProvider client={client}>
      <FactorBacktest initialFactorName="turnover_rate" />
    </QueryClientProvider>,
  ))

  const checkbox = await waitForElement<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')
  await waitFor(() => expect(checkbox.disabled).toBe(false))
  expect(checkbox.checked).toBe(false)

  const factorSelect = host.querySelector('select') as HTMLSelectElement
  await waitFor(() => expect(factorSelect.options.length).toBe(3))

  // 1. 选择 ext_alt_hs300_* 自动开启 hs300Enabled
  await act(async () => {
    factorSelect.value = 'ext_alt_hs300_dividend_yield'
    factorSelect.dispatchEvent(new Event('change', { bubbles: true }))
  })
  expect(checkbox.checked).toBe(true)

  const runButton = Array.from(host.querySelectorAll('button'))
    .find(button => button.textContent?.includes('开始因子分析')) as HTMLButtonElement
  await act(async () => runButton.click())
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(1))
  expect(fixtures.factorRuns[0]).toEqual(expect.objectContaining({
    factor_name: 'ext_alt_hs300_dividend_yield',
    hs300: true,
  }))

  // 2. 切回普通因子时自动复位为 false
  await act(async () => {
    factorSelect.value = 'turnover_rate'
    factorSelect.dispatchEvent(new Event('change', { bubbles: true }))
  })
  expect(checkbox.checked).toBe(false)

  // 3. 选择 HS300核心研究 分组因子同样自动开启，且支持手动取消勾选
  await act(async () => {
    factorSelect.value = 'uf_r811a_static13_cq'
    factorSelect.dispatchEvent(new Event('change', { bubbles: true }))
  })
  expect(checkbox.checked).toBe(true)
  await act(async () => checkbox.click())
  expect(checkbox.checked).toBe(false)
  await act(async () => runButton.click())
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(2))
  expect(fixtures.factorRuns[1]).toEqual(expect.objectContaining({
    factor_name: 'uf_r811a_static13_cq',
    hs300: false,
  }))
})

it('waits for HS300 metadata on autoRun and forwards hs300=true in both detail and batch factor discovery', async () => {
  await act(async () => root.render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <FactorDiscovery focusFactor="uf_r811a_static13_cq" />
      </QueryClientProvider>
    </MemoryRouter>,
  ))

  // focusFactor 直达时: 右侧 FactorDetailPanel autoRun 自动带 hs300=true, 左侧批量筛选复选框同样自动开启
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(1))
  expect(fixtures.factorRuns[0]).toEqual(expect.objectContaining({
    factor_name: 'uf_r811a_static13_cq',
    hs300: true,
  }))

  const checkboxes = host.querySelectorAll<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')
  expect(checkboxes[0]?.checked).toBe(true)

  const batchButton = Array.from(host.querySelectorAll('button'))
    .find(button => button.textContent?.includes('筛选 1 个因子')) as HTMLButtonElement
  await waitFor(() => expect(batchButton.disabled).toBe(false))
  await act(async () => batchButton.click())
  await waitFor(() => expect(fixtures.factorBatches).toHaveLength(1))
  expect(fixtures.factorBatches[0]).toEqual(expect.objectContaining({
    factor_names: ['uf_r811a_static13_cq'],
    hs300: true,
  }))

  // 1. 批量页手动取消勾选 HS300 后再继续勾选另一个 HS300 因子, 尊重用户的手动取消 (不强制弹回 true)
  const batchCheckbox = host.querySelectorAll<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')[0]!
  await act(async () => batchCheckbox.click())
  expect(batchCheckbox.checked).toBe(false)

  const extFactorLabel = Array.from(host.querySelectorAll('label'))
    .find(label => label.textContent?.includes('HS300另类因子·股息率'))!
  await act(async () => extFactorLabel.querySelector('input')!.click())
  expect(batchCheckbox.checked).toBe(false)

  // 2. 重新通过预设切到 HS300 集合并跨会话重挂无 focusFactor 的 FactorDiscovery:
  //    默认「快速体检」包含普通因子时应自动复位 hs300=false, 不把上次自动开启粘滞在 localStorage
  localStorage.setItem('factor-batch-config.v1', JSON.stringify({
    symbols: '',
    assetType: 'stock',
    hs300Enabled: true,
    hs300AutoEnabled: true,
    start: '2026-09-01',
    end: '2026-12-21',
    nGroups: 5,
    rebalance: 'daily',
    fees: '2',
  }))
  await act(async () => root.unmount())
  root = createRoot(host)
  await act(async () => root.render(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <FactorDiscovery />
      </QueryClientProvider>
    </MemoryRouter>,
  ))
  await waitFor(() => {
    const remountedCheckbox = host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')
    expect(remountedCheckbox?.checked).toBe(false)
  })
  expect(JSON.parse(localStorage.getItem('factor-batch-config.v1') ?? '{}').hs300Enabled).toBe(false)
})
