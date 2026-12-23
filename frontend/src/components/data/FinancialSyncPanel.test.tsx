// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { FinancialStatus } from '@/lib/api'
import { Financials } from '@/custom/financials/Page'
import { FinancialSyncPanel } from './FinancialSyncPanel'

let status: FinancialStatus
let statusError: boolean
let host: HTMLDivElement
let root: Root
const mutate = vi.fn()
const refetch = vi.fn()
vi.mock('@/lib/useFinancials', async importOriginal => ({
  ...await importOriginal<typeof import('@/lib/useFinancials')>(),
  useFinancialStatus: () => ({ data: status, isLoading: false, isError: statusError, refetch }),
  useFinancialSync: () => ({ isPending: false, mutate }),
}))
vi.mock('@/lib/useSharedQueries', () => ({
  useCapabilities: () => ({ data: { capabilities: { financial: {} } } }),
  useCapabilityMatrix: () => ({}),
}))
vi.mock('@/components/financials/StockFinancialSearch', () => ({ StockFinancialSearch: () => null }))
vi.mock('@/components/financials/StockFinancialDetail', () => ({ StockFinancialDetail: () => null }))
vi.mock('@/components/financials/ReportHistoryPanel', () => ({ ReportHistoryPanel: () => null }))

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  host = document.createElement('div')
  root = createRoot(host)
  statusError = false
  status = {
    available: true,
    tables: { metrics: { rows: 50, symbols: 4 } },
    last_sync: { metrics: '2026-04-01T12:01:00Z' },
    sync_errors: { metrics: '同步失败，请检查数据源和服务日志' },
  }
  mutate.mockClear()
  refetch.mockClear()
})
afterEach(async () => { await act(async () => root.unmount()) })

it('keeps existing financial data visible and identifies the table whose update failed', async () => {
  await act(async () => root.render(<FinancialSyncPanel />))
  const row = host.querySelector('[aria-label="仅更新核心指标"]')?.parentElement
  expect(row?.textContent).toContain('50')
  expect(row?.textContent).toContain('同步失败')
  expect(host.textContent?.match(/同步失败/g)).toHaveLength(1)
})

describe.each([['财务概况', Financials], ['数据页弹窗', FinancialSyncPanel]] as const)('%s', (_, Component) => {
  async function render() {
    await act(async () => root.render(
      <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><Component /></MemoryRouter>,
    ))
  }

  it('状态失联时保留存量，提示重读并阻止重复提交', async () => {
    statusError = true
    await render()
    expect(host.textContent).toContain('50')
    expect(host.textContent).toContain('无法确认财务同步状态')
    const buttons = [...host.querySelectorAll('button')]
    expect(buttons.find(btn => btn.textContent === '全部同步')?.disabled).toBe(true)
    await act(async () => buttons.find(btn => btn.textContent === '重新读取')!.click())
    expect(refetch).toHaveBeenCalledOnce()
    expect(mutate).not.toHaveBeenCalled()
  })

  it('本地表读取失败时不把旧的成功记录和零行数当作当前结果', async () => {
    status = { ...status, sync_errors: {}, sync_results: { metrics: 'success' },
      tables: { metrics: { rows: 0, symbols: 0, read_error: '本地财务表读取失败，请检查数据文件' } } }
    await render()
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('本地财务表读取失败')
    expect(host.textContent).not.toContain('同步成功')
    expect(host.textContent).toContain('行数未知')
  })

  it('中途进入全量任务时，按服务端终态计数，分别展示失败、重复、修订与等待', async () => {
    status = { ...status, syncing: true,
      sync_targets: ['metrics', 'income', 'balance_sheet', 'cash_flow', 'shares'],
      sync_results: { metrics: 'failed', income: 'unchanged', balance_sheet: 'success', cash_flow: 'running', shares: 'pending' },
      sync_counts: { balance_sheet: { added: 12, revised: 3 } },
      last_attempt: { metrics: '2026-04-02T12:01:00Z' },
    }
    await render()
    expect(host.querySelector('[role="status"]')?.textContent).toContain('已处理 3/5 张表')
    expect(host.textContent).toContain('正在同步现金流量表')
    expect(host.textContent).toContain('等待')
    expect(host.textContent).toContain('无变化')
    expect(host.textContent).toContain('新增 12 行')
    expect(host.textContent).toContain('修订 3 行')
    expect(host.textContent).toContain('最近更新')
    expect(host.textContent).toContain('最近尝试')
    expect(host.querySelector('[role="alert"]')?.textContent).toContain('请检查数据源和服务日志')
    expect(host.textContent).not.toContain('同步中…')
    expect([...host.querySelectorAll('button')].find(btn => btn.textContent === '全部同步')?.disabled).toBe(true)
  })

  it('单表任务排除其他表的历史结果，完成后区分空响应并恢复按钮', async () => {
    status = { ...status, syncing: true, sync_targets: ['income'],
      sync_results: { metrics: 'failed', income: 'running', balance_sheet: 'success', cash_flow: 'unchanged', shares: 'empty' } }
    await render()
    const progress = host.querySelector('[role="status"]')?.textContent
    expect(progress).toContain('正在同步利润表')
    expect(progress).not.toContain('/5')
    expect(host.textContent).not.toContain('等待')
    status = { ...status, syncing: false, sync_targets: [], sync_results: { ...status.sync_results, income: 'empty' } }
    await render()
    expect(host.querySelector('[role="status"]')).toBeNull()
    expect(host.textContent).toContain('数据源未返回记录')
    const button = host.querySelector<HTMLButtonElement>('[aria-label="仅更新利润表"]')!
    expect(button.disabled).toBe(false)
    await act(async () => button.click())
    expect(mutate.mock.calls[0][0]).toBe('income')
  })
})
