// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearRobust, startRobust, stopRobust, tryReconnectRobust, useRobustTask } from './robustTask'
import { clearWalkForward, startWalkForward, stopWalkForward, tryReconnectWalkForward, useWalkForwardTask } from './walkforwardTask'
import { fetchRunningTask, reportTaskFinished, reportTaskRunning, type RegistryTask } from './taskRegistry'

vi.mock('./taskRegistry', () => ({
  fetchRunningTask: vi.fn(), reportTaskRunning: vi.fn(), reportTaskFinished: vi.fn(),
}))

class Stream extends EventTarget {
  static CLOSED = 2
  readyState = 1
  onopen: (() => void) | null = null
  close = vi.fn(() => { this.readyState = Stream.CLOSED })
  constructor(readonly url: string) { super(); streams.push(this) }
  send(type: string, value?: unknown) {
    this.dispatchEvent(new MessageEvent(type, { data: JSON.stringify(value) }))
  }
}

const streams: Stream[] = []
const params = { strategy_id: 's', objective: 'sortino', param_grid: { k: [1] }, train_days: 90, test_days: 30, step_days: 30 }
const cancelledKeys = () => vi.mocked(fetch).mock.calls.filter(([, init]) => init?.method === 'POST').map(([, init]) => JSON.parse(String(init?.body)).job_key)

for (const [kind, start, stop, clear, reconnect, useTask] of [
  ['robust_optimizer', startRobust, stopRobust, clearRobust, tryReconnectRobust, useRobustTask],
  ['walkforward', startWalkForward, stopWalkForward, clearWalkForward, tryReconnectWalkForward, useWalkForwardTask],
] as const) describe(kind, () => {
  const queryKey = kind + '_reconnect'
  const jobKey = kind + '_job_key'
  const remote = (qs: string): RegistryTask => ({
    kind, id: kind, label: '', payload: { qs }, status: 'running', started_at: 1, updated_at: 1,
  })
  let root: ReturnType<typeof createRoot>
  let task: ReturnType<typeof useTask>
  function Observer() { task = useTask(); return null }

  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
    vi.stubGlobal('EventSource', Stream)
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ ok: true })))
    vi.mocked(fetchRunningTask).mockReset().mockResolvedValue(null)
    root = createRoot(document.createElement('div'))
    act(() => root.render(<Observer />))
  })

  afterEach(() => {
    act(() => root.unmount())
    clear()
    localStorage.clear()
    streams.length = 0
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  })

  it('连续替换后停止，等待新标识超时仍取消最初的任务', async () => {
    await act(async () => {
      start(params)
      streams[0].send('job', { key: 'A' })
      start({ ...params, strategy_id: 'B' })
      start({ ...params, strategy_id: 'C' })
      stop()
      clear()
      await vi.advanceTimersByTimeAsync(5001)
    })
    expect(cancelledKeys()).toEqual(['A'])
  })

  it('清除未启动的新连接时仍取消已被不同查询替代的旧任务', async () => {
    await act(async () => {
      start(params)
      streams[0].send('job', { key: 'A' })
      start({ ...params, strategy_id: 'B' })
      clear()
      await Promise.resolve()
    })
    expect(cancelledKeys()).toEqual(['A'])
  })

  it('重复 open 和 job 不能重置重连上限', () => {
    act(() => {
      start(params)
      for (let i = 0; i < 21; i++) {
        streams[0].onopen?.()
        streams[0].send('job', { key: 'same' })
        streams[0].send('error')
      }
    })
    expect(task?.isPending).toBe(false)
    expect(streams[0].close).toHaveBeenCalled()
  })

  it('重连回放不回退已完成的进度，只有新阶段或完成数增加才重置重试上限', () => {
    const robust = kind === 'robust_optimizer'
    const type = robust ? 'robust_optimizer_progress' : 'walkforward_progress'
    const first = { type, done: 1, total: 3 }
    const second = { type, done: 2, total: 3 }
    const latest = robust ? { type: 'robust_optimizer_stage2', done: 1, total: 2 } : { type, done: 3, total: 3 }
    act(() => start(params))
    const stream = streams[0]
    const drop = () => { stream.send('error'); stream.onopen?.(); stream.send('job', { key: 'A' }) }
    act(() => {
      stream.send('job', { key: 'A' })
      stream.send('progress', first)
      for (let i = 0; i < 20; i++) drop()
      stream.send('progress', second)
      for (let i = 0; i < 20; i++) drop()
      stream.send('progress', latest)
      drop()
      stream.send('progress', first)
      stream.send('progress', second)
    })
    expect(task).toMatchObject({ isPending: true, progress: latest })
    act(() => {
      for (let i = 0; i < 20; i++) {
        stream.send('progress', latest)
        drop()
      }
    })
    expect(task).toMatchObject({ isPending: false, error: '连接中断，请重试' })
    expect(stream.close).toHaveBeenCalledOnce()
  })

  it('禁用存储不阻止启动和结束', () => {
    const storage = ['setItem', 'removeItem', 'getItem'] as const
    const spies = storage.map(key => vi.spyOn(Storage.prototype, key).mockImplementation(() => { throw new Error('blocked') }))
    try {
      act(() => {
        start(params)
        streams[0].send('job', { key: 'A' })
        streams[0].send('done', { done: true })
      })
      expect(task).toMatchObject({ isPending: false, result: { done: true } })
      expect(streams[0].close).toHaveBeenCalled()
    } finally { spies.forEach(spy => spy.mockRestore()) }
  })

  it('显式空沪深300股票池在发起前被拒绝，省略股票池才使用默认范围', () => {
    for (const symbols of [[], [''], [' ', ',']]) {
      act(() => start({ ...params, hs300: true, symbols }))
      expect(task?.error).toContain('指定股票池为空')
      expect(task?.isPending).toBe(false)
    }
    expect(streams).toHaveLength(0)
    expect(reportTaskRunning).not.toHaveBeenCalled()
    expect(localStorage.getItem(queryKey)).toBeNull()
    act(() => start({ ...params, hs300: true, max_new_positions_per_day: 0 }))
    const qs = new URL(streams[0].url, location.origin).searchParams
    expect(qs.get('hs300')).toBe('true')
    expect(qs.has('symbols')).toBe(false)
    expect(qs.get('max_new_positions_per_day')).toBe('0')
  })

  it('新任务只替换本页不同的后台任务，不能取消复用的标识或其他标签页的任务', async () => {
    localStorage.setItem(queryKey, 'strategy_id=elsewhere')
    localStorage.setItem(jobKey, 'elsewhere')
    act(() => { start(params); streams[0].send('job', { key: 'ours' }) })
    act(() => { start({ ...params, hs300: true }); streams[1].send('job', { key: 'ours' }) })
    expect(cancelledKeys()).toEqual([])
    localStorage.setItem(queryKey, 'strategy_id=elsewhere')
    localStorage.setItem(jobKey, 'elsewhere')
    await act(async () => {
      start({ ...params, strategy_id: 'next' })
      streams[2].send('job', { key: 'next' })
      streams[2].send('job', { key: 'next' })
    })
    expect(cancelledKeys()).toEqual(['ours'])
    expect(task).toMatchObject({ isPending: true, error: null })
    expect(localStorage.getItem(jobKey)).toBe('next')
  })

  it.each(['error-before-job', 'closed-before-job', 'reconnect-exhausted-before-job'] as const)(
    '替换任务后新流在 %s 终态前未回吐标识时也取消旧任务', async mode => {
      await act(async () => {
        start(params)
        streams[0].send('job', { key: 'old' })
        start({ ...params, strategy_id: 'next' })
        if (mode === 'error-before-job') {
          streams[1].send('error', { message: 'new task rejected' })
        } else if (mode === 'closed-before-job') {
          streams[1].readyState = Stream.CLOSED
          streams[1].send('error')
        } else {
          for (let i = 0; i < 21; i++) streams[1].send('error')
        }
      })
      expect(cancelledKeys()).toEqual(['old'])
      expect(task?.isPending).toBe(false)
    },
  )

  it('替换任务后马上停止，两次不同的计算各取消一次', async () => {
    await act(async () => {
      start(params)
      streams[0].send('job', { key: 'first' })
      start({ ...params, strategy_id: 'next' })
      stop()
      streams[1].send('job', { key: 'second' })
    })
    expect(cancelledKeys()).toEqual(['first', 'second'])
    expect(task?.error).toBe('已取消')
  })

  it('停止后可接回其他设备的新任务，且重复挂载保留进度和取消目标', async () => {
    await act(async () => { start(params); streams[0].send('job', { key: 'old' }); stop() })
    expect(task?.error).toBe('已取消')
    vi.mocked(fetchRunningTask).mockResolvedValue(remote('strategy_id=other'))
    await act(async () => { reconnect() })
    expect(streams).toHaveLength(2)
    expect(streams[1].url).toContain('?strategy_id=other')
    act(() => { streams[1].send('job', { key: 'new' }); streams[1].send('progress', { done: 2 }); reconnect() })
    expect(streams).toHaveLength(2)
    expect(task?.progress?.done).toBe(2)
    await act(async () => { stop(); stop() })
    expect(cancelledKeys()).toEqual(['old', 'new'])
  })

  it.each([['clear', clear], ['stop', stop]] as const)('%s 期间丢弃正在获取的活动任务，之后仍能接管', async (_, invalidate) => {
    vi.mocked(fetchRunningTask).mockResolvedValue(remote('strategy_id=remote'))
    await act(async () => { reconnect(); invalidate() })
    expect(streams).toHaveLength(0)
    expect(localStorage.getItem(queryKey)).toBeNull()
    await act(async () => { reconnect() })
    expect(streams).toHaveLength(1)
    expect(task?.isPending).toBe(true)
  })

  it('停止等待自己的标识，不能读写另一标签页的标识和注册表项', async () => {
    act(() => start(params))
    const qs = localStorage.getItem(queryKey)
    localStorage.setItem(queryKey, 'strategy_id=elsewhere')
    localStorage.setItem(jobKey, 'elsewhere')
    act(() => { stop(); stop(); reconnect(); vi.advanceTimersByTime(4999) })
    expect(cancelledKeys()).toEqual([])
    expect(streams).toHaveLength(1)
    await act(async () => { streams[0].send('job', { key: 'ours' }); streams[0].send('job', { key: 'late' }); stop() })
    expect(cancelledKeys()).toEqual(['ours'])
    expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith(kind, { qs })
    expect(localStorage.getItem(queryKey)).toBe('strategy_id=elsewhere')
    expect(localStorage.getItem(jobKey)).toBe('elsewhere')
  })

  it('重连后不能使用缓存旧标识，等待取消期间不能重复接回', async () => {
    localStorage.setItem(queryKey, 'strategy_id=local')
    localStorage.setItem(jobKey, 'stale')
    act(() => { reconnect(); streams[0].send('error'); stop(); reconnect() })
    expect(cancelledKeys()).toEqual([])
    expect(streams).toHaveLength(1)
    expect(task).toMatchObject({ isPending: false, reconnecting: false })
    await act(async () => { vi.advanceTimersByTime(4999); streams[0].send('job', { key: 'actual' }) })
    expect(cancelledKeys()).toEqual(['actual'])
    expect(streams[0].close).toHaveBeenCalledOnce()
    expect(localStorage.getItem(queryKey)).toBeNull()
  })

  it('等待标识满五秒仍未确认停止，拒绝迟到事件并保留原任务供接回', async () => {
    act(() => { start(params); stop(); vi.advanceTimersByTime(4999) })
    expect(streams[0].close).not.toHaveBeenCalled()
    const qs = streams[0].url.split('?')[1]
    act(() => { vi.advanceTimersByTime(1) })
    expect(streams[0].close).toHaveBeenCalledOnce()
    expect(task?.error).toContain('未确认')
    expect(localStorage.getItem(queryKey)).toBe(qs)
    expect(reportTaskFinished).not.toHaveBeenCalled()
    await act(async () => { reconnect() })
    expect(streams[1].url).toBe(streams[0].url)
    act(() => { streams[0].send('job', { key: 'late' }); streams[0].send('done', {}); streams[0].send('error', { message: 'late' }) })
    expect(task).toMatchObject({ isPending: true, result: null, error: null })
    expect(cancelledKeys()).toEqual([])
    expect(localStorage.getItem(queryKey)).toBe(qs)
  })

  it('先停止后收到标识，取消请求返回前保留登记且不重复接回', async () => {
    let reply!: (response: Response) => void
    vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { reply = resolve }))
    act(() => start(params))
    const qs = localStorage.getItem(queryKey)
    act(() => { stop(); streams[0].send('job', { key: 'ours' }); reconnect() })
    expect(cancelledKeys()).toEqual(['ours'])
    expect(streams).toHaveLength(1)
    expect(localStorage.getItem(queryKey)).toBe(qs)
    expect(localStorage.getItem(jobKey)).toBe('ours')
    expect(reportTaskFinished).not.toHaveBeenCalled()
    await act(async () => { reply(Response.json({ ok: false, message: '任务不存在或已完成' })) })
    expect(task?.error).toContain('未确认')
    expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith(kind, { qs })
    expect(localStorage.getItem(queryKey)).toBeNull()
    expect(localStorage.getItem(jobKey)).toBeNull()
  })

  it.each(['old-first', 'new-first'])('新旧请求复用同一标识时禁止迟到取消 %s', async order => {
    act(() => { start(params); stop(); start({ ...params, strategy_id: 'shared' }) })
    const [old, replacement] = streams
    await act(async () => {
      if (order === 'old-first') old.send('job', { key: 'shared-key' })
      expect(cancelledKeys()).toEqual([])
      replacement.send('job', { key: 'shared-key' })
      if (order === 'new-first') old.send('job', { key: 'shared-key' })
      await vi.advanceTimersByTimeAsync(5001)
    })
    expect(cancelledKeys()).toEqual([])
    expect(old.close).toHaveBeenCalledOnce()
    expect(replacement.close).not.toHaveBeenCalled()
    expect(task).toMatchObject({ isPending: true, strategyId: 'shared' })
    expect(localStorage.getItem(jobKey)).toBe('shared-key')
  })

  it.each(['A', 'C'])('旧计时器超时应等待最新连接确认是否复用任务 %s', async key => {
    await act(async () => {
      start(params)
      streams[0].send('job', { key: 'A' })
      start({ ...params, strategy_id: 'B' })
      stop()
      await vi.advanceTimersByTimeAsync(4000)
      start(key === 'A' ? params : { ...params, strategy_id: 'C' })
      await vi.advanceTimersByTimeAsync(1001)
    })
    expect(streams[1].close).toHaveBeenCalledOnce()
    expect(cancelledKeys()).toEqual([])
    await act(async () => streams[2].send('job', { key }))
    expect(cancelledKeys()).toEqual(key === 'A' ? [] : ['A'])
    expect(streams[2].close).not.toHaveBeenCalled()
    expect(localStorage.getItem(jobKey)).toBe(key)
  })

  it('替换前已经等待的时间计入五秒上限', async () => {
    act(() => { start(params); stop(); vi.advanceTimersByTime(4000); start({ ...params, strategy_id: 'next' }) })
    await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
    expect(streams[0].close).toHaveBeenCalledOnce()
    act(() => streams[0].send('job', { key: 'late' }))
    expect(cancelledKeys()).toEqual([])
    expect(streams[1].close).not.toHaveBeenCalled()
  })

  it('旧标识先到时等待新标识再取消不同任务', async () => {
    act(() => { start(params); stop(); start({ ...params, strategy_id: 'next' }) })
    await act(async () => { streams[0].send('job', { key: 'old-key' }) })
    expect(cancelledKeys()).toEqual([])
    await act(async () => { streams[1].send('job', { key: 'other-key' }) })
    expect(cancelledKeys()).toEqual(['old-key'])
    expect(localStorage.getItem(jobKey)).toBe('other-key')
  })

  it('停止等待标识期间启动替代任务，迟到的旧标识仍触发取消', async () => {
    act(() => { start(params); stop(); start({ ...params, strategy_id: 'replacement' }) })
    expect(streams).toHaveLength(2)
    await act(async () => { await vi.advanceTimersByTimeAsync(4999) })
    expect(streams[0].close).not.toHaveBeenCalled()
    streams[1].send('job', { key: 'new-job' })
    streams[0].send('job', { key: 'old-job' })
    await act(async () => { await Promise.resolve() })
    expect(cancelledKeys()).toEqual(['old-job'])
    expect(task).toMatchObject({ strategyId: 'replacement', isPending: true, error: null })
    expect(localStorage.getItem(queryKey)).toBe(streams[1].url.split('?')[1])
    expect(localStorage.getItem(jobKey)).toBe('new-job')
  })

  it('替代任务等待旧标识超时后关闭旧连接并保留新连接', async () => {
    act(() => { start(params); stop(); start({ ...params, strategy_id: 'replacement' }) })
    await act(async () => { await vi.advanceTimersByTimeAsync(5000) })
    expect(streams[0].close).toHaveBeenCalledOnce()
    expect(streams[1].close).not.toHaveBeenCalled()
    expect(task).toMatchObject({ strategyId: 'replacement', isPending: true })
  })

  it('取消请求挂起时 30 秒后中止等待，原任务仍可接回', async () => {
    vi.mocked(fetch).mockImplementationOnce((_url, init) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
    }))
    act(() => { start(params); streams[0].send('job', { key: 'hung' }); stop() })
    await act(async () => { await vi.advanceTimersByTimeAsync(30_001) })
    expect(vi.mocked(fetch).mock.calls[0][1]?.signal?.aborted).toBe(true)
    expect(task?.error).toContain('未确认')
    expect(reportTaskFinished).not.toHaveBeenCalled()
    expect(localStorage.getItem(jobKey)).toBe('hung')
    act(() => { reconnect() })
    expect(streams[1].url).toBe(streams[0].url)
  })

  it('替换任务时等旧任务取消回执，收到后仅清理旧登记', async () => {
    let reply!: (response: Response) => void
    vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { reply = resolve }))
    act(() => { start(params); streams[0].send('job', { key: 'old' }) })
    const qs = localStorage.getItem(queryKey)
    act(() => { start({ ...params, strategy_id: 'new' }); streams[1].send('job', { key: 'new' }) })
    expect(reportTaskFinished).not.toHaveBeenCalled()
    expect(cancelledKeys()).toEqual(['old'])
    await act(async () => { reply(Response.json({ ok: true })) })
    expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith(kind, { qs })
    expect(localStorage.getItem(queryKey)).toBe(streams[1].url.split('?')[1])
    expect(localStorage.getItem(jobKey)).toBe('new')
    expect(task).toMatchObject({ strategyId: 'new', isPending: true, error: null })
  })

  it('清除替代任务页面状态时仍取消已知键的旧任务', async () => {
    act(() => {
      start(params)
      streams[0].send('job', { key: 'old-job' })
      start({ ...params, strategy_id: 'replacement' })
    })
    expect(streams[0].close).toHaveBeenCalledOnce()

    await act(async () => { clear(); await Promise.resolve() })

    expect(cancelledKeys()).toEqual(['old-job'])
    expect(reportTaskFinished).toHaveBeenCalledOnce()
    expect(streams[1].close).toHaveBeenCalledOnce()
  })

  it('旧取消回执晚于新任务完成时，注册表的滞后记录不能重启任一任务', async () => {
    let reply!: (response: Response) => void
    vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { reply = resolve }))
    act(() => {
      start(params); streams[0].send('job', { key: 'old' })
      start({ ...params, strategy_id: 'new' }); streams[1].send('job', { key: 'new' }); streams[1].send('done', {})
    })
    await act(async () => { reply(Response.json({ ok: true })) })
    for (const stream of streams.slice(0, 2)) {
      vi.mocked(fetchRunningTask).mockResolvedValueOnce(remote(stream.url.split('?')[1]))
      await act(async () => { reconnect() })
    }
    expect(streams).toHaveLength(2)
  })

  it('停止后马上再运行，迟到旧标识只取消旧任务并保留新任务状态', () => {
    act(() => { start(params); stop(); clear(); start(params) })
    const [old, active] = streams
    act(() => {
      active.send('job', { key: 'current' })
      for (let i = 0; i < 20; i++) active.send('error')
      old.onopen?.()
      old.send('progress', { done: 5 }); old.send('job', { key: 'stale' }); old.send('done', {})
      vi.advanceTimersByTime(5000)
    })
    expect(task).toMatchObject({ isPending: true, reconnecting: true, progress: null, result: null })
    expect(cancelledKeys()).toEqual(['stale'])
    expect(localStorage.getItem(jobKey)).toBe('current')
    act(() => active.send('error'))
    expect(task).toMatchObject({ isPending: false, reconnecting: false })
    expect(active.close).toHaveBeenCalledOnce()
  })

  it('浏览器已停止自动重连时直接退出等待状态', () => {
    act(() => { start(params); streams[0].readyState = Stream.CLOSED; streams[0].send('error') })
    expect(task).toMatchObject({ isPending: false, reconnecting: false })
    expect(task?.error).toBeTruthy()
    expect(localStorage.getItem(queryKey)).toBeNull()
  })

  it.each(['stop', 'done', 'error'])('%s 后禁止接回注册表未关闭的旧任务，允许同参数的新任务', async event => {
    act(() => start({ ...params, strategy_id: 'terminal_' + event }))
    const qs = localStorage.getItem(queryKey)!
    await act(async () => {
      streams[0].send('job', { key: 'previous' })
      if (event === 'stop') stop()
      else streams[0].send(event, { message: 'backend' })
    })
    vi.mocked(fetchRunningTask).mockResolvedValue(remote(qs))
    await act(async () => { reconnect() })
    expect(streams).toHaveLength(1)
    vi.advanceTimersByTime(1000)
    vi.mocked(fetchRunningTask).mockResolvedValue({ ...remote(qs), updated_at: Date.now() / 1000 })
    await act(async () => { reconnect() })
    expect(streams).toHaveLength(2)
    expect(task?.isPending).toBe(true)
  })

  it('取消无回执时不误报成功，前一次请求的迟到回执不能覆盖下一次', async () => {
    vi.mocked(fetch).mockRejectedValueOnce(new Error('offline'))
    await act(async () => { start(params); streams[0].send('job', { key: 'offline' }); stop() })
    expect(task?.error).toContain('未确认')
    expect(localStorage.getItem(queryKey)).toBe(streams[0].url.split('?')[1])
    expect(localStorage.getItem(jobKey)).toBe('offline')
    expect(reportTaskFinished).not.toHaveBeenCalled()
    act(() => clear())
    vi.mocked(reportTaskFinished).mockClear()
    let reply!: (response: Response) => void
    vi.mocked(fetch).mockImplementationOnce(() => new Promise(resolve => { reply = resolve }))
    act(() => { start(params); streams[1].send('job', { key: 'previous' }); stop(); start(params) })
    expect(streams).toHaveLength(3)
    expect(new URL(streams[2].url, 'http://localhost').searchParams.get('run_id')).toMatch(/^[a-zA-Z0-9_-]{1,80}$/)
    await act(async () => { reply(Response.json({ ok: true })) })
    expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith(kind, {
      qs: streams[1].url.split('?')[1],
    })
    act(() => start(params))
    expect(streams).toHaveLength(4)
    expect(task).toMatchObject({ isPending: true, error: null })
    expect(localStorage.getItem(queryKey)).toBe(streams[3].url.split('?')[1])
    expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith(kind, {
      qs: streams[1].url.split('?')[1],
    })
  })

  it('断线恢复后可以接收结果，其他标签页的重连缓存和注册表项不受影响', () => {
    act(() => start(params))
    const qs = localStorage.getItem(queryKey)
    localStorage.setItem(queryKey, 'strategy_id=another')
    localStorage.setItem(jobKey, 'another')
    const source = streams[0]
    act(() => {
      for (let i = 0; i < 20; i++) source.send('error')
      source.onopen?.()
      source.send('progress', { done: 1 })
      source.send('error')
      source.send('job', { key: 'ours' })
    })
    expect(task).toMatchObject({ isPending: true, reconnecting: false })
    act(() => { source.send('done', { objective: 'sortino' }); source.send('error', { message: 'late' }) })
    expect(task).toMatchObject({ isPending: false, result: { objective: 'sortino' }, error: null })
    expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith(kind, { qs })
    expect(localStorage.getItem(queryKey)).toBe('strategy_id=another')
    expect(localStorage.getItem(jobKey)).toBe('another')
  })
})
