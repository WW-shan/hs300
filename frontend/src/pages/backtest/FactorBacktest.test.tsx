// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { QK } from '@/lib/queryKeys'
import { FactorBacktest } from './FactorBacktest'
import { FactorDiscovery } from './FactorDiscovery'

const fixtures = vi.hoisted(() => ({
  factorRuns: [] as Record<string, unknown>[],
  factorBatches: [] as Record<string, unknown>[],
  failBatch: false,
  failSingle: false,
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
      if (fixtures.failSingle) throw new Error('单因子计算失败')
      return {
        run_id: 'single', config: payload, ic_mean: 0.1, ic_series: [], group_nav: [], group_stats: [],
        n_symbols: 1, n_dates: 10, resolved_symbols: payload.hs300 ? ['000002.SZ'] : null,
      }
    },
    factorBatch: async (payload: Record<string, unknown>) => {
      fixtures.factorBatches.push(payload)
      if (fixtures.failBatch) throw new Error('批量计算失败')
      return {
        run_id: 'batch', config: payload, n_symbols: 1, n_dates: 10, elapsed_ms: 5,
        resolved_symbols: payload.hs300 ? ['000002.SZ'] : null,
        results: (payload.factor_names as string[]).map(name => ({ factor_name: name, label: name })),
      }
    },
    researchCandidateCreate: async () => ({ ok: true }),
    hs300Current: async () => ({
      as_of: '2026-09-30',
      source: 'csindex',
      fetched_at: new Date().toISOString(),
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
  fixtures.failBatch = false
  fixtures.failSingle = false
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
})

afterEach(async () => {
  vi.useRealTimers()
  await act(async () => root.unmount())
  client.clear()
  host.remove()
})

async function waitFor(assertion: () => void) {
  const deadline = Date.now() + 1000
  while (Date.now() < deadline) {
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

async function setValue(input: HTMLInputElement | HTMLSelectElement, value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), 'value')!.set!.call(input, value)
    input.dispatchEvent(new Event(input instanceof HTMLInputElement ? 'input' : 'change', { bubbles: true }))
  })
}

async function renderDiscovery(focusFactor?: string) {
  await act(async () => root.render(
    <MemoryRouter>
      <QueryClientProvider client={client}><FactorDiscovery focusFactor={focusFactor} /></QueryClientProvider>
    </MemoryRouter>,
  ))
  const check = await waitForElement<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')
  await waitFor(() => expect(check.disabled).toBe(false))
  return check
}

it('uses Beijing calendar dates and clamps the month end for a batch and its detail', async () => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-05-30T16:30:00Z'))
  await renderDiscovery()
  const batch = [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('个因子'))!
  await act(async () => batch.click())
  const row = await waitForElement<HTMLTableRowElement>('tbody tr')
  expect(fixtures.factorBatches[0]).toMatchObject({ start: '2026-02-28', end: '2026-05-31' })
  await act(async () => row.click())
  await waitForElement('aside')
  expect(fixtures.factorRuns[0]).toMatchObject({ start: '2026-02-28', end: '2026-05-31' })
})

it('keeps the executed batch configuration through drill-down, keyboard navigation and fullscreen', async () => {
  const check = await renderDiscovery()
  const symbols = host.querySelector<HTMLInputElement>('input[placeholder*="留空"]')!
  await setValue(symbols, '000002.SZ，600009.SH；000002.SZ')
  await act(async () => check.click())
  expect(host.textContent).not.toContain('留空使用全市场')
  await setValue(host.querySelector<HTMLSelectElement>('details select')!, 'weekly')
  await setValue(host.querySelectorAll<HTMLSelectElement>('details select')[1], '3')
  await setValue(host.querySelector<HTMLInputElement>('details input')!, '2.5')
  const batch = [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('个因子'))!
  await act(async () => batch.click())
  const row = await waitForElement<HTMLTableRowElement>('tbody tr')
  expect(host.textContent).toContain('股票池共 1 只')
  await act(async () => check.click())
  await setValue(symbols, '600001.SH')
  await setValue(host.querySelector<HTMLSelectElement>('details select')!, 'monthly')
  expect(host.textContent).toContain('配置已更改')
  await act(async () => row.click())
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(1))
  const expected = {
    hs300: true, symbols: ['000002.SZ', '600009.SH'], n_groups: 3, rebalance: 'weekly', fees_pct: 0.00025,
    start: fixtures.factorBatches[0].start, end: fixtures.factorBatches[0].end,
  }
  expect(fixtures.factorRuns[0]).toMatchObject(expected)
  await act(async () => { window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown' })) })
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(2))
  await waitFor(() => expect(host.querySelector('aside')?.textContent).toContain('周度调仓'))
  expect(fixtures.factorRuns[1]).toMatchObject(expected)
  expect(fixtures.factorRuns[1].factor_name).not.toEqual(fixtures.factorRuns[0].factor_name)
  const aside = await waitForElement<HTMLElement>('aside[aria-label^="单因子详情"]')
  await setValue(aside.querySelectorAll<HTMLSelectElement>('select')[3], 'monthly')
  expect(aside.textContent).toContain('周度调仓')
  expect(aside.textContent).toContain('配置已更改')
  await act(async () => aside.querySelector<HTMLButtonElement>('[aria-label="全屏单因子检验"]')!.click())
  await waitFor(() => expect(host.textContent).toContain('返回批量'))
  expect(fixtures.factorRuns).toHaveLength(2)
  expect(host.textContent).toContain('周度调仓')
  const analyze = [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('开始因子分析'))!
  await act(async () => analyze.click())
  await waitFor(() => expect(fixtures.factorRuns.at(-1)).toMatchObject({ ...expected, rebalance: 'monthly' }))
})

it('requires a valid commission for batch analysis and quick checks, including explicit zero', async () => {
  await renderDiscovery()
  const fees = host.querySelector<HTMLInputElement>('details input')!
  const batch = [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('个因子'))!
  for (const value of ['-1', '10000', '']) {
    await setValue(fees, value)
    expect(batch.disabled).toBe(true)
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('佣金')
  }
  await setValue(fees, '0')
  expect(batch.disabled).toBe(false)
  await act(async () => batch.click())
  await waitFor(() => expect(fixtures.factorBatches[0]).toMatchObject({ fees_pct: 0 }))
})

it('blocks invalid slippage in single analysis and permits fractional basis points', async () => {
  await act(async () => root.render(
    <QueryClientProvider client={client}><FactorBacktest initialFactorName="turnover_rate" /></QueryClientProvider>,
  ))
  const slippage = await waitForElement<HTMLInputElement>('input[aria-label="滑点(bp)"]')
  const button = [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('开始因子分析'))!
  await setValue(slippage, '-0.5')
  expect(button.disabled).toBe(true)
  await setValue(slippage, '3.5')
  await act(async () => button.click())
  await waitFor(() => expect(fixtures.factorRuns[0]).toMatchObject({ slippage_bps: 3.5 }))
})

it('blocks separators and empty HS300 intersections without broadening the pool', async () => {
  const check = await renderDiscovery()
  const symbols = host.querySelector<HTMLInputElement>('input[placeholder*="留空"]')!
  const batch = [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('个因子'))!
  await setValue(symbols, '，； 、 ')
  expect(batch.disabled).toBe(true)
  await act(async () => check.click())
  await setValue(symbols, '600009.SH')
  expect(batch.disabled).toBe(true)
  expect(host.textContent).toContain('无交集')
  expect(fixtures.factorBatches).toHaveLength(0)
})

it('reopens an executed report with its original fee split and an explicitly disabled HS300 filter', async () => {
  const config = {
    factor_names: ['uf_r811a_static13_cq'], asset_type: 'stock', hs300: false, symbols: ['600001.SH'],
    start: '2026-03-02', end: '2026-08-31', n_groups: 3, weight: 'factor_weight', rebalance: 'monthly',
    fees_pct: 0.0002, commission_pct: 0.00025, stamp_tax_pct: 0.00075, slippage_bps: 3.5,
  }
  const { factor_names: [factor_name], ...options } = config
  sessionStorage.setItem('factor-batch-results.v1', JSON.stringify({ ts: Date.now(), payload: {
    run_id: 'prior', config, n_symbols: 1, n_dates: 2, elapsed_ms: 10, results: [{ factor_name, label: '质量' }],
  } }))
  await renderDiscovery()
  const open = await waitForElement<HTMLButtonElement>('[aria-label="全屏检验 质量"]')
  await act(async () => open.click())
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(1))
  expect(fixtures.factorRuns[0]).toMatchObject({ ...options, factor_name })
  const symbols = [...host.querySelectorAll<HTMLInputElement>('input[placeholder*="留空"]')].at(-1)!
  await setValue(symbols, '，； ')
  expect([...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('开始因子分析'))?.disabled).toBe(true)
  await act(async () => [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('返回批量'))!.click())
  fixtures.failBatch = true
  await act(async () => [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('个因子'))!.click())
  await waitFor(() => expect(host.textContent).toContain('批量计算失败'))
  expect(host.querySelector('tbody tr')).toBeNull()
})

it('resets replayed cost fields when editing fees, switching factor or loading another candidate', async () => {
  const renderConfig = async (commission: number) => {
    await act(async () => root.render(
      <QueryClientProvider client={client}>
        <FactorBacktest initialFactorName="turnover_rate" initialConfig={{
          fees_pct: 0.0002, commission_pct: commission, stamp_tax_pct: 0.00075, slippage_bps: 3,
        }} />
      </QueryClientProvider>,
    ))
  }
  await renderConfig(0.00025)
  const fees = await waitForElement<HTMLInputElement>('[aria-label="佣金(万分之)"]')
  const run = () => act(async () => [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('开始因子分析'))!.click())
  expect(fees.value).toBe('2.5')
  await setValue(fees, '4')
  await run()
  await waitFor(() => expect(fixtures.factorRuns[0]).toMatchObject({ fees_pct: 0.0004, commission_pct: null, stamp_tax_pct: null, slippage_bps: 3 }))
  await renderConfig(0.0007)
  expect(host.querySelector<HTMLInputElement>('[aria-label="佣金(万分之)"]')!.value).toBe('7')
  await waitForElement('option[value="uf_r811a_static13_cq"]')
  await setValue(host.querySelector('select')!, 'uf_r811a_static13_cq')
  await waitFor(() => expect(host.querySelector<HTMLInputElement>('[aria-label="佣金(万分之)"]')!.value).toBe('2'))
  await run()
  await waitFor(() => expect(fixtures.factorRuns[1]).toMatchObject({ fees_pct: 0.0002, commission_pct: null, stamp_tax_pct: null, slippage_bps: 5 }))
})

it('blocks an explicitly empty pool when opening an old report', async () => {
  await act(async () => root.render(
    <QueryClientProvider client={client}>
      <FactorBacktest initialFactorName="turnover_rate" initialConfig={{ symbols: [], hs300: false }} autoRun />
    </QueryClientProvider>,
  ))
  await waitFor(() => expect(host.querySelector('select')?.options.length).toBe(3))
  const analyze = [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('开始因子分析'))!
  expect(analyze.disabled).toBe(true)
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('标的')
  expect(fixtures.factorRuns).toHaveLength(0)
  await setValue(host.querySelector<HTMLInputElement>('input[placeholder*="留空"]')!, '600001.SH')
  await act(async () => analyze.click())
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(1))
  expect(fixtures.factorRuns[0].symbols).toEqual(['600001.SH'])
})

it('keeps the ETF pool and clears the previous single result if a rerun fails', async () => {
  await renderDiscovery()
  await act(async () => [...host.querySelectorAll('button')].find(btn => btn.textContent === 'ETF')!.click())
  await setValue(host.querySelector<HTMLInputElement>('input[placeholder*="留空"]')!, '510300.SH')
  await act(async () => [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('个因子'))!.click())
  const row = await waitForElement<HTMLTableRowElement>('tbody tr')
  await act(async () => row.querySelector<HTMLButtonElement>('[title="保存候选"]')!.click())
  expect(host.querySelector('aside')).toBeNull()
  await act(async () => row.click())
  await waitFor(() => expect(host.textContent).toContain('run_id: single'))
  expect(fixtures.factorRuns[0]).toMatchObject({ asset_type: 'etf', symbols: ['510300.SH'], hs300: false, stamp_tax_pct: 0 })
  fixtures.failSingle = true
  await act(async () => [...host.querySelectorAll('button')].find(btn => btn.textContent?.includes('开始因子分析'))!.click())
  await waitFor(() => expect(host.textContent).toContain('单因子计算失败'))
  expect(host.textContent).not.toContain('run_id: single')
})

it('uses the official current HS300 filter without injecting a fixed symbols pool', async () => {
  await act(async () => root.render(
    <QueryClientProvider client={client}>
      <FactorBacktest initialFactorName="turnover_rate" />
    </QueryClientProvider>,
  ))

  const checkbox = await waitForElement<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')
  await waitFor(() => expect(checkbox.disabled).toBe(false))
  await act(async () => checkbox.click())
  expect(host.textContent).toContain('留空使用沪深300当前成分')
  expect(host.textContent).not.toContain('留空=全市场')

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

it('keeps grouped HS300 factors off the full market when the catalog fails, then retries once', async () => {
  const catalog = vi.spyOn(api, 'factorColumns').mockRejectedValue(new Error('目录请求失败'))
  try {
    await renderDiscovery('uf_r811a_static13_cq')
    await waitFor(() => expect(client.getQueryState(QK.factorColumns)?.status).toBe('error'))
    expect(fixtures.factorRuns).toHaveLength(0)
    const retry = [...host.querySelectorAll<HTMLButtonElement>('aside button')].find(b => b.textContent === '重试加载因子目录')!
    catalog.mockRestore()
    await act(async () => retry.click())
    await waitFor(() => expect(fixtures.factorRuns.map(r => r.hs300)).toEqual([true]))
  } finally { catalog.mockRestore() }
})

it('blocks manual submission while HS300 group metadata is pending', async () => {
  const data = await api.factorColumns()
  let finish!: (value: typeof data) => void
  const catalog = vi.spyOn(api, 'factorColumns').mockImplementation(() => new Promise(resolve => { finish = resolve }))
  try {
    await renderDiscovery('uf_r811a_static13_cq')
    const analyze = [...host.querySelectorAll('button')].find(b => b.textContent?.includes('开始因子分析'))!
    await act(async () => analyze.click())
    expect(fixtures.factorRuns).toHaveLength(0)
    await act(async () => finish(data))
    await waitFor(() => expect(fixtures.factorRuns.map(r => r.hs300)).toEqual([true]))
  } finally { catalog.mockRestore() }
})

it('restores the selected HS300-only batch scope when returning from ETFs', async () => {
  await renderDiscovery('uf_r811a_static13_cq')
  await waitFor(() => expect(fixtures.factorRuns).toHaveLength(1))
  for (const asset of ['ETF', '股票']) {
    await act(async () => [...host.querySelectorAll('button')].find(b => b.textContent === asset)!.click())
  }
  const batch = [...host.querySelectorAll('button')].find(b => b.textContent?.includes('筛选 1 个因子'))!
  await act(async () => batch.click())
  await waitFor(() => expect(fixtures.factorBatches[0]).toMatchObject({
    factor_names: ['uf_r811a_static13_cq'], asset_type: 'stock', hs300: true,
  }))
})

it.each(['stock', 'etf'])('only imports %s watchlist entries into the batch pool', async asset => {
  const watchlist = vi.spyOn(api, 'watchlistList').mockResolvedValue({ symbols: [
    { symbol: '510300.SH', added_at: '', asset_type: 'etf' },
    { symbol: '600000.SH', added_at: '', asset_type: 'stock' },
    { symbol: '000001.SH', added_at: '', asset_type: 'index' },
    { symbol: '000001.SZ', added_at: '' },
  ] })
  try {
    await renderDiscovery()
    if (asset === 'etf') await act(async () => [...host.querySelectorAll('button')].find(b => b.textContent === 'ETF')!.click())
    const watch = host.querySelector<HTMLButtonElement>('button[aria-label="从自选加入筛选范围"]')!
    await waitFor(() => expect(watch.disabled).toBe(false))
    await act(async () => watch.click())
    const all = () => [...document.querySelectorAll<HTMLButtonElement>('[role=menuitem]')].find(b => b.textContent?.includes('全部自选'))!
    await waitFor(() => expect(all()?.disabled).toBe(false))
    await act(async () => all().click())
    await act(async () => [...host.querySelectorAll('button')].find(b => b.textContent?.includes('个因子'))!.click())
    await waitFor(() => expect(fixtures.factorBatches).toHaveLength(1))
    expect(fixtures.factorBatches[0]).toMatchObject({
      asset_type: asset, symbols: asset === 'etf' ? ['510300.SH'] : ['600000.SH', '000001.SZ'],
    })
  } finally { watchlist.mockRestore() }
})

it('keeps a missing factor visible and requires a deliberate run after choosing its replacement', async () => {
  await act(async () => root.render(
    <QueryClientProvider client={client}><FactorBacktest initialFactorName="missing" autoRun /></QueryClientProvider>,
  ))
  await waitFor(() => expect(host.textContent).toContain('当前因子不可用'))
  const selector = host.querySelector<HTMLSelectElement>('select')!
  const run = [...host.querySelectorAll('button')].find(b => b.textContent?.includes('开始因子分析'))!
  expect(run.disabled).toBe(true)
  expect(selector.value).toBe('missing')
  await setValue(selector, 'turnover_rate')
  expect(fixtures.factorRuns).toHaveLength(0)
  await act(async () => run.click())
  await waitFor(() => expect(fixtures.factorRuns.map(r => r.factor_name)).toEqual(['turnover_rate']))
})
