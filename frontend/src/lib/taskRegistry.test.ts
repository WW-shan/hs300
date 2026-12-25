import { afterEach, expect, it, vi } from 'vitest'
import { fetchRunningTask, reportTaskFinished, reportTaskRunning, type RegistryTask } from './taskRegistry'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('同一任务的迟到启动报告不能覆盖终态，其他任务独立上报', async () => {
  vi.useFakeTimers()
  const records = new Map<string, RegistryTask>()
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (init?.method !== 'PUT') return Response.json({ items: [...records.values()] })
    const record = JSON.parse(String(init.body))
    if (record.status === 'running' && record.kind === 'backtest') {
      await new Promise(resolve => setTimeout(resolve, 50))
    }
    records.set(url, record)
    return Response.json({ ok: true })
  })
  const payload = { qs: 'strategy_id=a&request_id=1' }
  reportTaskRunning('backtest', payload)
  reportTaskFinished('backtest', payload)
  reportTaskRunning('mining', { run_id: 'independent' })
  await vi.advanceTimersByTimeAsync(1)
  expect((await fetchRunningTask('mining'))?.payload).toEqual({ run_id: 'independent' })
  await vi.advanceTimersByTimeAsync(50)
  expect(await fetchRunningTask('backtest')).toBeNull()
  expect([...records.values()].find(row => row.kind === 'backtest')?.status).toBe('done')
})

it('启动上报遇到网络故障后仍会提交终态', async () => {
  vi.useFakeTimers()
  const saved: string[] = []
  vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
    const { status } = JSON.parse(String(init.body))
    if (status === 'running') throw new Error('网络中断')
    saved.push(status)
    return Response.json({ ok: true })
  })
  reportTaskRunning('walkforward', { qs: 'strategy_id=b' })
  reportTaskFinished('walkforward', { qs: 'strategy_id=b' })
  await vi.advanceTimersByTimeAsync(1)
  expect(saved).toEqual(['done'])
  expect(vi.getTimerCount()).toBe(0)
})

it('无法序列化的任务参数也不会打断调用方', () => {
  const fetcher = vi.fn()
  vi.stubGlobal('fetch', fetcher)
  expect(() => reportTaskRunning('mining', { run_id: 1n })).not.toThrow()
  expect(fetcher).not.toHaveBeenCalled()
})

it('无响应的注册请求会释放请求和队列，不阻塞终态', async () => {
  vi.useFakeTimers()
  const saved: string[] = []
  let aborted = false
  vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
    const { status } = JSON.parse(String(init.body))
    if (status === 'running') {
      await new Promise((_, reject) => init.signal?.addEventListener('abort', () => {
        aborted = true
        reject(init.signal?.reason)
      }))
    }
    saved.push(status)
    return Response.json({ ok: true })
  })
  reportTaskRunning('backtest', { qs: 'strategy_id=c' })
  reportTaskFinished('backtest', { qs: 'strategy_id=c' })
  await vi.advanceTimersByTimeAsync(30_001)
  expect(aborted).toBe(true)
  expect(saved).toEqual(['done'])
  expect(vi.getTimerCount()).toBe(0)
})
