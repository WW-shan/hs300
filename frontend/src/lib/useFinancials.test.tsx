// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api, type FinancialStatus } from './api'
import { QK } from './queryKeys'
import { FINANCIAL_QK, useFinancialMetrics, useFinancialStatus, useFinancialSync } from './useFinancials'

vi.mock('@/lib/api', () => ({ api: {
  financialStatus: vi.fn(), financialSync: vi.fn(), financialMetrics: vi.fn(),
} }))

let client: QueryClient
let root: Root
let status: FinancialStatus
let sync: ReturnType<typeof useFinancialSync>
const symbol = '600000.SH'
const oldTime = '2026-03-10T00:00:00Z'
const newTime = '2026-03-11T00:00:00Z'

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  vi.useFakeTimers()
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  root = createRoot(document.createElement('div'))
  status = { available: true, tables: {}, last_sync: { metrics: oldTime }, syncing: false }
  vi.mocked(api.financialStatus).mockImplementation(async () => status)
  vi.mocked(api.financialSync).mockResolvedValue({ status: 'ok', synced: { started: true } })
  vi.mocked(api.financialMetrics).mockResolvedValue({ data: [] })
})

afterEach(async () => {
  await act(async () => root.unmount())
  client.clear()
  vi.resetAllMocks()
  vi.useRealTimers()
})

function Harness() {
  useFinancialStatus()
  useFinancialMetrics(symbol)
  sync = useFinancialSync()
  return null
}
async function tick(ms = 20) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms) })
}
async function render() {
  await act(async () => root.render(<QueryClientProvider client={client}><Harness /></QueryClientProvider>))
  await tick()
}

it('刷新只跟随各表的实际写入，提交任务时不抢跑，结束后停止轮询', async () => {
  await render()
  client.setQueryData(QK.dataStatus, {})
  client.setQueryData(FINANCIAL_QK.balanceSheet(symbol), { data: [] })
  client.setQueryData(FINANCIAL_QK.cashFlow(symbol), { data: [] })
  status = { ...status, syncing: true, sync_targets: ['metrics', 'balance_sheet', 'cash_flow'],
    sync_results: { metrics: 'running', balance_sheet: 'pending', cash_flow: 'pending' } }
  await act(async () => { await sync.mutateAsync('all') })
  await tick()
  expect(api.financialStatus).toHaveBeenCalledTimes(2)
  expect(api.financialMetrics).toHaveBeenCalledTimes(1)
  status = { ...status, syncing: false, sync_targets: [], last_sync: { metrics: newTime, balance_sheet: newTime },
    sync_results: { metrics: 'success', balance_sheet: 'success', cash_flow: 'unchanged' } }
  await tick(3100)
  expect(api.financialMetrics).toHaveBeenCalledTimes(2)
  expect(client.getQueryState(QK.dataStatus)?.isInvalidated).toBe(true)
  expect(client.getQueryState(FINANCIAL_QK.balanceSheet(symbol))?.isInvalidated).toBe(true)
  expect(client.getQueryState(FINANCIAL_QK.cashFlow(symbol))?.isInvalidated).toBe(false)
  await tick(9000)
  expect(api.financialStatus).toHaveBeenCalledTimes(3)
})

it('股本已发布但重算失败时也刷新行数和详情，无变化的后续轮询不重复刷新', async () => {
  status = { ...status, tables: { shares: { rows: 1, symbols: 1 } } }
  await render()
  client.setQueryData(QK.dataStatus, {})
  client.setQueryData(FINANCIAL_QK.shares(symbol), {})
  status = { ...status, tables: { shares: { rows: 2, symbols: 1 } }, sync_results: { shares: 'failed' } }
  await act(async () => client.invalidateQueries({ queryKey: FINANCIAL_QK.status }))
  expect(client.getQueryState(QK.dataStatus)?.isInvalidated).toBe(true)
  expect(client.getQueryState(FINANCIAL_QK.shares(symbol))?.isInvalidated).toBe(true)
  client.setQueryData(QK.dataStatus, {})
  await act(async () => client.invalidateQueries({ queryKey: FINANCIAL_QK.status }))
  expect(client.getQueryState(QK.dataStatus)?.isInvalidated).toBe(false)
})

it('重新打开页面即可识别两次查询之间完成的写入', async () => {
  await render()
  await act(async () => root.render(null))
  status = { ...status, last_sync: { metrics: newTime }, sync_results: { metrics: 'success' } }
  await render()
  expect(api.financialMetrics).toHaveBeenCalledTimes(2)
  await act(async () => client.invalidateQueries({ queryKey: FINANCIAL_QK.status }))
  expect(api.financialMetrics).toHaveBeenCalledTimes(2)
})

it('后台写入完成时，尚未返回的首次个股旧请求不能覆盖新值', async () => {
  let finishOld!: (result: { data: [] }) => void
  vi.mocked(api.financialMetrics).mockImplementationOnce(() => new Promise(resolve => { finishOld = resolve }))
    .mockResolvedValue({ data: [{ period_end: '2025-12-31' }] })
  status = { ...status, syncing: true, sync_targets: ['metrics'], sync_results: { metrics: 'running' } }
  await render()
  status = { ...status, syncing: false, sync_targets: [], last_sync: { metrics: newTime }, sync_results: { metrics: 'success' } }
  await tick(3100)
  finishOld({ data: [] })
  await tick()
  expect(client.getQueryData(FINANCIAL_QK.metrics(symbol))).toEqual({ data: [{ period_end: '2025-12-31' }] })
})

it('状态轮询在取消旧查询后中断，仍为活跃个股重新取数', async () => {
  vi.mocked(api.financialMetrics).mockImplementationOnce(() => new Promise(() => {}))
    .mockResolvedValue({ data: [{ period_end: '2025-12-31' }] })
  await render()
  const cancel = client.cancelQueries.bind(client)
  vi.spyOn(client, 'cancelQueries').mockImplementation(async (filters, options) => {
    await cancel(filters, options)
    if (filters?.queryKey?.[1] === 'metrics') await cancel({ queryKey: FINANCIAL_QK.status })
  })
  status = { ...status, last_sync: { metrics: newTime } }
  await act(async () => client.invalidateQueries({ queryKey: FINANCIAL_QK.status }))
  await tick()
  expect(api.financialMetrics).toHaveBeenCalledTimes(2)
  expect(client.getQueryData(FINANCIAL_QK.metrics(symbol))).toEqual({ data: [{ period_end: '2025-12-31' }] })
})

it('失败、空响应、无变化只更新尝试状态，不重取个股数据', async () => {
  await render()
  status = { ...status, last_attempt: { metrics: newTime }, sync_results: { metrics: 'failed', shares: 'empty', income: 'unchanged' } }
  await act(async () => { await sync.mutateAsync('all') })
  await tick()
  expect(api.financialMetrics).toHaveBeenCalledTimes(1)
})

it('启动后的首次进度请求失败时继续确认任务结果，恢复后只重取变更表', async () => {
  await render()
  vi.mocked(api.financialStatus).mockRejectedValueOnce(new Error('网络中断'))
  await act(async () => { await sync.mutateAsync('metrics') })
  expect(api.financialMetrics).toHaveBeenCalledTimes(1)
  status = { ...status, last_sync: { metrics: newTime }, sync_results: { metrics: 'success' } }
  await tick(12000)
  expect(api.financialMetrics).toHaveBeenCalledTimes(2)
  expect(api.financialStatus).toHaveBeenCalledTimes(3)
})

it('同步请求丢失响应时也向服务端确认是否已在后台启动', async () => {
  await render()
  vi.mocked(api.financialSync).mockRejectedValueOnce(new Error('网络中断'))
  status = { ...status, syncing: true, sync_targets: ['metrics'], sync_results: { metrics: 'running' } }
  await act(async () => { await expect(sync.mutateAsync('metrics')).rejects.toThrow('网络中断') })
  await tick()
  expect(client.getQueryData(FINANCIAL_QK.status)).toMatchObject({ syncing: true })
  status = { ...status, syncing: false, sync_targets: [], last_sync: { metrics: newTime }, sync_results: { metrics: 'success' } }
  await tick(3100)
  expect(api.financialMetrics).toHaveBeenCalledTimes(2)
})
