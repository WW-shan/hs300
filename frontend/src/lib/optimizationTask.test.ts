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
  constructor(readonly url: string) { super(); stream = this }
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
it('only validates after a refused stream and never stores the diagnostic flag for reconnects', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 204 }))
  const original = new URL(stream.url, location.origin)
  await act(async () => { stream.dispatchEvent(new Event('error')) })
  const diagnostic = new URL(String(vi.mocked(fetch).mock.calls[0][0]), location.origin)
  expect(diagnostic.searchParams.get('validate_only')).toBe('true')
  diagnostic.searchParams.delete('validate_only')
  expect(diagnostic.href).toBe(original.href)
  expect(state).toMatchObject({ isPending: false, result: null, error: '连接中断，请重试' })
  act(() => task.start({ strategy_id: 'a' }))
  expect(stream.url).not.toContain('validate_only')
  expect(localStorage.getItem('walkforward_reconnect')).toBe('strategy_id=a')
})
it('aborts the diagnostic request on clear without bringing back the old error', async () => {
  let reply!: (response: Response) => void
  vi.mocked(fetch).mockImplementation(() => new Promise(resolve => { reply = resolve }))
  act(() => { stream.dispatchEvent(new Event('error')); task.clear() })
  const signal = vi.mocked(fetch).mock.calls[0][1]?.signal
  await act(async () => { reply(Response.json({ detail: '旧任务' }, { status: 400 })) })
  expect(signal?.aborted).toBe(true)
  expect(state).toBeNull()
})
it('aborts the diagnostic request on replacement', () => {
  vi.mocked(fetch).mockImplementation(() => new Promise(() => {}))
  act(() => { stream.dispatchEvent(new Event('error')); task.start({ strategy_id: 'b' }) })
  expect(vi.mocked(fetch).mock.calls[0][1]?.signal?.aborted).toBe(true)
  expect(state?.strategyId).toBe('b')
})
it('restarts the same query with a fresh backend key while cancellation is in flight', async () => {
  let resolveCancel!: (response: Response) => void
  vi.mocked(fetch).mockImplementation(() => new Promise(resolve => { resolveCancel = resolve }))
  act(() => { stream.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-a' }) })) })
  const oldStream = stream

  act(() => task.stop())
  act(() => task.start({ strategy_id: 'a' }))
  expect(stream).not.toBe(oldStream)
  expect(new URL(stream.url, 'http://localhost').searchParams.get('run_id')).toMatch(/^[a-zA-Z0-9_-]{1,80}$/)
  expect(oldStream.close).toHaveBeenCalledOnce()

  await act(async () => {
    resolveCancel(Response.json({ ok: true }))
    await Promise.resolve()
  })
  expect(stream).not.toBe(oldStream)
})
it('isolates a rerun when cancellation begins before the old task key arrives', async () => {
  const cancelledKeys: string[] = []
  vi.mocked(fetch).mockImplementation(async (_input, init) => {
    cancelledKeys.push(JSON.parse(String(init?.body)).job_key)
    return Response.json({ ok: true })
  })
  const oldStream = stream

  act(() => task.stop())
  expect(localStorage.getItem('walkforward_fresh_runs')).toBeTruthy()
  act(() => task.start({ strategy_id: 'a' }))
  const rerun = stream
  expect(rerun).not.toBe(oldStream)
  const runId = new URL(rerun.url, 'http://localhost').searchParams.get('run_id')
  expect(runId).not.toBeNull()
  expect(runId).toMatch(/^[a-zA-Z0-9_-]{1,80}$/)

  act(() => { rerun.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'fresh-job' }) })) })
  act(() => { oldStream.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'old-job' }) })) })
  await act(async () => { await Promise.resolve(); await Promise.resolve() })
  expect(cancelledKeys).toEqual(['old-job'])
})
it('isolates a same-query rerun from a replacement cancellation still in flight', async () => {
  let resolveCancel!: (response: Response) => void
  const cancelKeys: string[] = []
  vi.mocked(fetch).mockImplementation(async (_input, init) => {
    cancelKeys.push(JSON.parse(String(init?.body)).job_key)
    return new Promise(resolve => { resolveCancel = resolve })
  })
  act(() => { stream.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-a' }) })) })
  act(() => task.start({ strategy_id: 'b' }))
  const replacement = stream
  act(() => { replacement.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-b' }) })) })
  expect(cancelKeys).toEqual(['job-a'])

  act(() => task.start({ strategy_id: 'a' }))
  const rerunWhileCancelling = stream
  expect(rerunWhileCancelling).not.toBe(replacement)
  const runIdWhileCancelling = new URL(rerunWhileCancelling.url, 'http://localhost').searchParams.get('run_id')
  expect(runIdWhileCancelling).toMatch(/^[a-zA-Z0-9_-]{1,80}$/)

  await act(async () => {
    resolveCancel(Response.json({ ok: true }))
    await Promise.resolve()
  })
  act(() => task.start({ strategy_id: 'a' }))
  const rerun = stream
  expect(rerun).not.toBe(rerunWhileCancelling)
  expect(new URL(rerun.url, 'http://localhost').searchParams.get('run_id')).not.toBe(runIdWhileCancelling)
  act(() => { rerun.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-a-rerun' }) })) })
  expect(new URL(rerun.url, 'http://localhost').searchParams.get('run_id')).toMatch(/^[a-zA-Z0-9_-]{1,80}$/)
  expect(cancelKeys).toEqual(['job-a', 'job-b'])
})
it('uses a fresh backend run key after a cancellation response is unknown', async () => {
  vi.mocked(fetch).mockRejectedValueOnce(new Error('response lost'))
  act(() => { stream.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-a' }) })) })
  const oldStream = stream
  const originalUrl = stream.url

  act(() => task.stop())
  await act(async () => { for (let i = 0; i < 5; i++) await Promise.resolve() })
  act(() => task.clear())
  task = createOptimizationTask('walkforward', '/api/backtest/walkforward', '失败')
  act(() => task.start({ strategy_id: 'a' }))

  expect(stream).not.toBe(oldStream)
  expect(new URL(stream.url, 'http://localhost').searchParams.get('run_id')).toMatch(/^[a-zA-Z0-9_-]{1,80}$/)
  expect(new URL(originalUrl, 'http://localhost').searchParams.get('run_id')).toBeNull()
})
it('persists a fresh-run marker before a cancellation response arrives', async () => {
  let resolveCancel!: (response: Response) => void
  vi.mocked(fetch).mockImplementation(() => new Promise(resolve => { resolveCancel = resolve }))
  act(() => { stream.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key: 'job-a' }) })) })
  const oldStream = stream

  act(() => task.stop())
  expect(localStorage.getItem('walkforward_fresh_runs')).toBeTruthy()

  act(() => task.clear())
  task = createOptimizationTask('walkforward', '/api/backtest/walkforward', '失败')
  act(() => task.start({ strategy_id: 'a' }))
  expect(stream).not.toBe(oldStream)
  expect(new URL(stream.url, 'http://localhost').searchParams.get('run_id')).toMatch(/^[a-zA-Z0-9_-]{1,80}$/)

  await act(async () => { resolveCancel(Response.json({ ok: true })); await Promise.resolve() })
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
