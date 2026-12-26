// @vitest-environment jsdom
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createOptimizationTask } from './optimizationTask'
import { reportTaskFinished } from './taskRegistry'

vi.mock('./taskRegistry', () => ({ fetchRunningTask: vi.fn(), reportTaskRunning: vi.fn(), reportTaskFinished: vi.fn() }))
class Stream extends EventTarget {
  static CLOSED = 2
  readyState = 2
  onopen?: () => void
  close = vi.fn()
  constructor() { super(); stream = this }
}
let stream: Stream
let task: ReturnType<typeof createOptimizationTask>
let state: ReturnType<typeof task.useTask>
let root: ReturnType<typeof createRoot>
beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  vi.stubGlobal('EventSource', Stream)
  vi.stubGlobal('fetch', vi.fn())
  task = createOptimizationTask('walkforward', '/api/backtest/walkforward', '失败')
  root = createRoot(document.createElement('div'))
  function Observer() { state = task.useTask(); return null }
  act(() => { root.render(createElement(Observer)); task.start({ strategy_id: 'a' }) })
})
afterEach(() => {
  act(() => root.unmount())
  task.clear()
  localStorage.clear()
  vi.useRealTimers()
  vi.clearAllMocks()
  vi.unstubAllGlobals()
})
it.each([400, 401, 409, 422, 429, 503])('shows FastAPI detail on HTTP %i', async status => {
  const detail = status === 422 ? [{ msg: '参数无效' }] : '参数无效'
  vi.mocked(fetch).mockResolvedValue(Response.json({ detail }, { status }))
  await act(async () => { stream.dispatchEvent(new Event('error')) })
  expect(state?.error).toContain('参数无效')
  expect(state?.isPending).toBe(false)
})
it('never duplicates a stream that opened successfully', () => {
  act(() => { stream.onopen?.(); stream.dispatchEvent(new Event('error')) })
  expect(fetch).not.toHaveBeenCalled()
})
it('aborts the diagnostic request on replacement', () => {
  vi.mocked(fetch).mockImplementation(() => new Promise(() => {}))
  act(() => { stream.dispatchEvent(new Event('error')); task.start({ strategy_id: 'b' }) })
  expect(vi.mocked(fetch).mock.calls[0][1]?.signal?.aborted).toBe(true)
  expect(state?.strategyId).toBe('b')
})
it.each([503, 200])('retries a replaced job only when cancellation is unknown (HTTP %i)', async status => {
  vi.useFakeTimers()
  const cancelKeys: string[] = []
  vi.mocked(fetch).mockImplementation(async (_input, init) => {
    const body = JSON.parse(String(init?.body)) as { job_key: string }
    cancelKeys.push(body.job_key)
    return Response.json({ ok: false, message: '任务不存在或已完成' }, { status })
  })
  act(() => { stream.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-a' }) })) })
  act(() => task.start({ strategy_id: 'b' }))
  const replacement = stream
  act(() => task.stop())
  await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
  expect(cancelKeys).toEqual(['job-a'])
  if (status === 503) expect(reportTaskFinished).not.toHaveBeenCalled()
  else expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith('walkforward', { qs: 'strategy_id=a' })

  act(() => task.start({ strategy_id: 'c' }))
  act(() => { stream.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-c' }) })) })
  await act(async () => { await Promise.resolve() })
  expect(cancelKeys).toEqual(status === 503 ? ['job-a', 'job-a'] : ['job-a'])
  expect(replacement.close).toHaveBeenCalled()
})
