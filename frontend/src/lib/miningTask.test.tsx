// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api, type MiningAutoStartResponse, type MiningRun } from './api'
import { fetchRunningTask, reportTaskFinished, type RegistryTask } from './taskRegistry'
import {
  attachMiningRun, cancelMining, clearMiningTask, startAutoMining, startMining, tryReconnectMining, useMiningTask,
} from './miningTask'

vi.mock('./api', () => ({ api: {
  miningStart: vi.fn(), miningAutoStart: vi.fn(), miningRun: vi.fn(), miningCancel: vi.fn(),
} }))
vi.mock('./taskRegistry', () => ({
  fetchRunningTask: vi.fn(), reportTaskRunning: vi.fn(), reportTaskFinished: vi.fn(),
}))

const activeKey = 'mining_active_run_id'
const request = { factor_names: ['momentum_20d'] }
const run = (id: string, status: MiningRun['status'] = 'running'): MiningRun => ({
  run_id: id, status, request, signature: id, created_at: '2026-12-21', updated_at: '2026-12-21',
})
const remote: RegistryTask = {
  id: 'mining:other', kind: 'mining', status: 'running', label: '', started_at: 1, updated_at: 1, payload: { run_id: 'other' },
}
const streams: Stream[] = []
class Stream extends EventTarget {
  close = vi.fn()
  constructor(readonly url: string) { super(); streams.push(this) }
}
let root: Root
let task: ReturnType<typeof useMiningTask>
function Observer() { task = useMiningTask(); return null }

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('EventSource', Stream)
  vi.mocked(api.miningStart).mockResolvedValue(run('new'))
  vi.mocked(api.miningRun).mockImplementation(async id => run(id))
  vi.mocked(fetchRunningTask).mockResolvedValue(null)
  root = createRoot(document.createElement('div'))
  act(() => root.render(<Observer />))
})
afterEach(() => {
  vi.restoreAllMocks()
  act(() => root.unmount())
  clearMiningTask()
  localStorage.clear()
  streams.length = 0
  vi.resetAllMocks()
  vi.unstubAllGlobals()
})

it('自动筛选期间打开工作台不会接回别的任务，收到新编号后连接新任务', async () => {
  let finish!: (value: MiningAutoStartResponse) => void
  vi.mocked(api.miningAutoStart).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
  vi.mocked(fetchRunningTask).mockResolvedValueOnce(remote)
  await act(async () => { void startAutoMining({}); tryReconnectMining() })
  expect(task).toMatchObject({ isPending: true, runId: null, progress: { phase: 'screening' } })
  await act(async () => finish({ started: true, run: run('new') }))
  expect(task.runId).toBe('new')
  expect(streams.map(s => s.url)).toEqual(['/api/backtest/mining/runs/new/events'])
})

it('接回请求返回前已清空任务，过时的注册表响应不再打开连接', async () => {
  let finish!: (value: RegistryTask) => void
  vi.mocked(fetchRunningTask).mockReturnValueOnce(new Promise(resolve => { finish = resolve }))
  await act(async () => { tryReconnectMining(); clearMiningTask(); finish(remote) })
  expect(task.runId).toBeNull()
  expect(localStorage.getItem(activeKey)).toBeNull()
  expect(streams).toHaveLength(0)
})

it('终态上报使用当前运行编号，保留其他标签页的重连键', async () => {
  await act(async () => startMining(request))
  localStorage.setItem(activeKey, 'other')
  vi.mocked(api.miningRun).mockResolvedValueOnce(run('new', 'failed'))
  await act(async () => { streams[0].dispatchEvent(new MessageEvent('failed', { data: '{"message":"本次运行失败"}' })) })
  expect(task).toMatchObject({ runId: 'new', isPending: false, error: '本次运行失败' })
  expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith('mining', { run_id: 'new' })
  expect(localStorage.getItem(activeKey)).toBe('other')
})

it('本页已有任务时重复接回不会关闭当前 SSE 或跳到其他标签页', async () => {
  await act(async () => startMining(request))
  localStorage.setItem(activeKey, 'other')
  await act(async () => { tryReconnectMining() })
  expect(task.runId).toBe('new')
  expect(streams).toHaveLength(1)
  expect(streams[0].close).not.toHaveBeenCalled()
})

it('临时查询失败后仍可重新接回任务，不上报终态', async () => {
  localStorage.setItem(activeKey, 'new')
  vi.mocked(api.miningRun).mockRejectedValueOnce(new Error('网络中断'))
  await act(async () => { await attachMiningRun('new') })
  expect(task.error).toBe('网络中断')
  expect(reportTaskFinished).not.toHaveBeenCalled()
  await act(async () => { tryReconnectMining() })
  expect(task).toMatchObject({ isPending: true, runId: 'new', error: null })
})

it('禁用本地存储时仍能启动和取消任务', async () => {
  for (const method of ['setItem', 'removeItem', 'getItem'] as const) {
    vi.spyOn(Storage.prototype, method).mockImplementation(() => { throw new Error('disabled') })
  }
  vi.mocked(api.miningCancel).mockResolvedValueOnce(run('new', 'cancelled'))
  await act(async () => startMining(request))
  expect(task.runId).toBe('new')
  await act(async () => cancelMining())
  expect(task).toMatchObject({ isPending: false, run: { status: 'cancelled' } })
  expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith('mining', { run_id: 'new' })
})

it('打开已结束的历史记录时保留当前活动任务，且不创建额外的注册表项', async () => {
  localStorage.setItem(activeKey, 'other')
  vi.mocked(api.miningRun).mockResolvedValueOnce(run('old', 'failed'))
  await act(async () => { await attachMiningRun('old') })
  expect(task.runId).toBe('old')
  expect(localStorage.getItem(activeKey)).toBe('other')
  expect(reportTaskFinished).not.toHaveBeenCalled()
})

it('本页在新建任务失败时不关闭其他标签页的任务', async () => {
  localStorage.setItem(activeKey, 'other')
  vi.mocked(api.miningStart).mockRejectedValueOnce(new Error('创建失败'))
  await act(async () => startMining(request))
  expect(task.error).toEqual('创建失败')
  expect(localStorage.getItem(activeKey)).toBe('other')
  expect(reportTaskFinished).not.toHaveBeenCalled()
})

it('服务端确认任务不存在才清理失效重连键', async () => {
  localStorage.setItem(activeKey, 'missing')
  vi.mocked(api.miningRun).mockRejectedValueOnce(Object.assign(new Error('任务不存在'), { status: 404 }))
  await act(async () => { tryReconnectMining() })
  expect(task.error).toBe('任务不存在')
  expect(localStorage.getItem(activeKey)).toBeNull()
  expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith('mining', { run_id: 'missing' })
})

it('取消请求失败且任务仍在运行时允许重试', async () => {
  vi.mocked(api.miningCancel)
    .mockRejectedValueOnce(new Error('网络中断'))
    .mockResolvedValueOnce(run('new', 'cancelled'))
  await act(async () => startMining(request))
  await act(async () => cancelMining())
  expect(task).toMatchObject({ isPending: true, cancelling: false, error: '网络中断' })
  await act(async () => cancelMining())
  expect(api.miningCancel).toHaveBeenCalledTimes(2)
  expect(task).toMatchObject({ isPending: false, cancelling: false, run: { status: 'cancelled' } })
})

it('取消响应丢失但轮询确认正在取消时不重复提交', async () => {
  vi.mocked(api.miningCancel).mockRejectedValueOnce(new Error('网络中断'))
  vi.mocked(api.miningRun).mockResolvedValue(run('new', 'cancelling'))
  await act(async () => startMining(request))
  await act(async () => cancelMining())
  expect(task).toMatchObject({ isPending: true, cancelling: true })
  await act(async () => cancelMining())
  expect(api.miningCancel).toHaveBeenCalledTimes(1)
})
