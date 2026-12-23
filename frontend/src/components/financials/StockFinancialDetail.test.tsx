// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { StockFinancialDetail } from './StockFinancialDetail'

type Report = Record<string, unknown>
type Query = { data?: { data: Report[] }; isError?: boolean; isLoading?: boolean; refetch?: () => void }
let metrics: Query
let income: Query
let host: HTMLDivElement
let root: Root
let client: QueryClient
const statusKey = ['financials', 'status']

const ai = vi.hoisted(() => ({ findLatestHistoryReport: vi.fn(), startAnalysis: vi.fn(async () => ({})), openHistoryReport: vi.fn() }))
vi.mock('@/lib/aiReportStore', () => ai)

vi.mock('@/lib/useFinancials', () => ({
  FINANCIAL_QK: { status: ['financials', 'status'] },
  useFinancialMetrics: () => metrics,
  useFinancialIncome: () => income,
  useFinancialBalanceSheet: () => ({}),
  useFinancialCashFlow: () => ({}),
  useFinancialShares: () => ({}),
}))

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  host = document.createElement('div')
  root = createRoot(host)
  client = new QueryClient()
  metrics = { data: { data: [{ period_end: '2025-12-31', announce_date: '2026-03-19', eps_basic: 1 }] } }
  income = { data: { data: [] } }
})
afterEach(async () => {
  await act(async () => root.unmount())
  client.clear()
  vi.restoreAllMocks()
})

async function render(symbol = '600000.SH') {
  await act(async () => root.render(
    <QueryClientProvider client={client}><StockFinancialDetail name="样本" symbol={symbol} /></QueryClientProvider>,
  ))
}
async function click(text: string) {
  const button = [...host.querySelectorAll('button')].find(item => item.textContent === text)
  expect(button).toBeTruthy()
  await act(async () => button!.click())
}

it('报告期与披露日分别降序，保留同日多份记录且没有重复 React 键', async () => {
  const rows = [
    { period_end: '2025-12-31', announce_date: '2026-08-21', eps_basic: 1 },
    { period_end: '2026-03-31', announce_date: '2026-04-01', eps_basic: 2 },
    { period_end: '2026-03-31', announce_date: null, eps_basic: 3 },
    { period_end: '2026-03-31', announce_date: '2026-04-20', eps_basic: 4 },
    { period_end: '2026-03-31', announce_date: '2026-04-20', eps_basic: 5 },
  ]
  metrics = { data: { data: rows } }
  const error = vi.spyOn(console, 'error').mockImplementation(() => {})
  await render()
  expect(error.mock.calls.flat().join(' ')).not.toContain('same key')
  const reports = [...host.querySelectorAll('article')].map(e => e.textContent)
  expect(reports).toEqual([
    expect.stringMatching(/2026-03-31.*披露 2026-04-20.*同日多版本 1\/2.*4\.00/),
    expect.stringMatching(/2026-03-31.*披露 2026-04-20.*同日多版本 2\/2.*5\.00/),
    expect.stringMatching(/2026-03-31.*披露 2026-04-01.*2\.00/),
    expect.stringMatching(/2026-03-31.*披露日未知.*3\.00/),
    expect.stringMatching(/2025-12-31.*披露 2026-08-21.*1\.00/),
  ])
  expect(rows.map(r => r.eps_basic)).toEqual([1, 2, 3, 4, 5])
})

it('旧格式日期按原始日历日期显示，数值字符串有限才格式化', async () => {
  metrics = { data: { data: [{
    period_end: '20260331', announce_date: '2026-04-28T00:05:00+08:00', eps_basic: ' 1.75 ',
    roe: '12.5', roe_diluted: '  ', bps: 'NaN', roa: true, inventory_turnover: '-2.1e-1', gross_margin: '0',
  }] } }
  await render()
  expect(host.textContent).toContain('报告期 2026-03-31')
  expect(host.textContent).toContain('披露 2026-04-28')
  expect(host.textContent).toContain('EPS1.75')
  expect(host.textContent).toContain('ROE12.50%')
  expect(host.textContent).toContain('稀释 ROE—')
  expect(host.textContent).toContain('BPS—')
  expect(host.textContent).toContain('ROA—')
  expect(host.textContent).toContain('存货周转率-0.21')
  expect(host.textContent).toContain('销售毛利率0.00%')
})

it('空表和缺少公告日均不借用其他表的报告期或披露日', async () => {
  await render()
  await click('利润表')
  expect(host.textContent).toContain('暂无利润表数据')
  expect(host.textContent).not.toContain('报告期')
  expect(host.textContent).not.toContain('2026-03-19')
  income = { data: { data: [{ period_end: '2026-06-30', announce_date: null, revenue: '125000000' }] } }
  await render()
  expect(host.textContent).toContain('报告期 2026-06-30')
  expect(host.textContent).toContain('披露日未知')
  expect(host.textContent).not.toContain('2026-03-19')
  expect(host.textContent).toContain('营业收入1.25亿')
})

it('读取失败可单表重试，已有上次数据时明确提示', async () => {
  const refetch = vi.fn().mockResolvedValue({ isSuccess: false })
  income = { isError: true, refetch }
  await render()
  await click('利润表')
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('利润表读取失败')
  expect(host.textContent).not.toContain('暂无利润表')
  expect(host.textContent).not.toContain('报告期')
  await click('重新读取')
  expect(refetch).toHaveBeenCalledOnce()
  income = { ...income, data: { data: [{ period_end: '2026-06-30', revenue: 600 }] } }
  await render()
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('上次')
  expect(host.textContent).toContain('营业收入600')
})

it('单表重读成功后刷新上方状态卡，失败则保留旧错误', async () => {
  client.setQueryData(statusKey, { tables: { income: { read_error: '读取失败' } } })
  const refetch = vi.fn().mockResolvedValueOnce({ isSuccess: false }).mockResolvedValueOnce({ isSuccess: true })
  income = { isError: true, refetch }
  await render()
  await click('利润表')
  await click('重新读取')
  expect(client.getQueryState(statusKey)?.isInvalidated).toBe(false)
  await click('重新读取')
  expect(client.getQueryState(statusKey)?.isInvalidated).toBe(true)
})

it('同一期不同披露日期不跨日，无法解析的日期不冒充有效披露', async () => {
  metrics = { data: { data: [
    { period_end: '2025-12-31', announce_date: '2026-03-19' },
    { period_end: '2025-12-31', announce_date: '2026-03-18T23:59:00-07:00' },
    { period_end: '2025-12-31', announce_date: '2026-02-29' },
    { period_end: '2025-12-31', announce_date: '2026-03-21T24:00:00' },
  ] } }
  await render()
  const articles = [...host.querySelectorAll('article')].map(e => e.textContent)
  expect(articles[0]).toContain('披露 2026-03-19')
  expect(articles[1]).toContain('披露 2026-03-18')
  expect(articles[2]).toContain('披露日未知')
  expect(articles[3]).toContain('披露日未知')
})

it.each(['change', 'unmount'])('ignores late AI history results after %s', async action => {
  let resolve!: (value: null) => void
  ai.findLatestHistoryReport.mockImplementationOnce(() => new Promise(done => { resolve = done }))
  await render()
  await click('AI 财务分析')
  if (action === 'change') await render('600001.SH')
  else await act(async () => root.render(null))
  await act(async () => resolve(null))
  expect(ai.startAnalysis).not.toHaveBeenCalled()
  if (action === 'change') expect(host.querySelector<HTMLButtonElement>('button[title="AI 财务分析"]')?.disabled).toBe(false)
})
