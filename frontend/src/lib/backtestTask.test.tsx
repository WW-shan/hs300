// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { clearBacktest, startBacktest, stopBacktest, tryReconnect, useBacktestTask } from './backtestTask'
import { fetchRunningTask, reportTaskFinished, type RegistryTask } from './taskRegistry'

vi.mock('./taskRegistry', () => ({
  fetchRunningTask: vi.fn(async () => null),
  reportTaskRunning: vi.fn(),
  reportTaskFinished: vi.fn(),
}))

class FakeEventSource {
  static CLOSED = 2
  readyState = 1
  static instances: FakeEventSource[] = []
  url: string
  closed = false
  onopen: (() => void) | null = null
  private handlers = new Map<string, ((event: MessageEvent) => void)[]>()

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  addEventListener(type: string, cb: (event: MessageEvent) => void) {
    const list = this.handlers.get(type) ?? []
    list.push(cb)
    this.handlers.set(type, list)
  }

  emitEvent(type: string, data?: unknown) {
    for (const cb of this.handlers.get(type) ?? []) {
      cb({ data: data === undefined ? undefined : JSON.stringify(data) } as MessageEvent)
    }
  }

  close() {
    this.closed = true
  }
}

let host: HTMLDivElement
let root: Root

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  vi.clearAllMocks()
  localStorage.clear()
  FakeEventSource.instances = []
  vi.stubGlobal('EventSource', FakeEventSource)
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
})

afterEach(async () => {
  await act(async () => { clearBacktest(); root.unmount() })
  host.remove()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function mountObserver() {
  let latest: ReturnType<typeof useBacktestTask> = null
  function Probe() {
    latest = useBacktestTask()
    return null
  }
  act(() => root.render(<Probe />))
  return () => latest
}

it('aborts pending preflight probe on stopBacktest without spawning a zombie EventSource', async () => {
  let resolveProbe = null as ((res: Response) => void) | null
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.startsWith('/api/backtest/strategy/stream')) {
      return new Promise<Response>((resolve, reject) => {
        resolveProbe = resolve
        init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
      })
    }
    return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }))
  })
  vi.stubGlobal('fetch', fetchMock)

  const readTask = mountObserver()
  await act(async () => {
    startBacktest({ strategy_id: 'hs300_r813a_half_neutral_p15_c2', hs300: true })
  })
  expect(readTask()?.isPending).toBe(true)

  // 用户在慢预检响应返回前点击停止
  await act(async () => {
    await stopBacktest()
  })
  // 即使迟到的响应随后返回, 也不得再创建 EventSource
  await act(async () => {
    resolveProbe?.(new Response('', { status: 200 }))
    await new Promise(r => setTimeout(r, 10))
  })

  expect(FakeEventSource.instances).toHaveLength(0)
  expect(readTask()?.isPending).toBe(false)
  expect(readTask()?.error).toBe('已取消')
})

it('tolerates more than 5 transient SSE disconnects on slow low-memory runs and completes cleanly', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  const readTask = mountObserver()

  await act(async () => {
    startBacktest({ strategy_id: 'hs300_r813a_half_neutral_p15_c2', hs300: true })
    await new Promise(r => setTimeout(r, 10))
  })
  expect(FakeEventSource.instances).toHaveLength(1)
  const es = FakeEventSource.instances[0]!

  // 连续 8 次瞬时无 data 断连 (< MAX_RECONNECT_ATTEMPTS=20), 任务保持重连而非提前失败
  await act(async () => {
    for (let i = 0; i < 8; i += 1) es.emitEvent('error')
  })
  expect(readTask()?.isPending).toBe(true)
  expect(readTask()?.reconnecting).toBe(true)
  expect(es.closed).toBe(false)

  await act(async () => {
    es.onopen?.()
    es.emitEvent('done', {
      run_id: 'ok-slow',
      config: { hs300: true },
      stats: {},
      equity_curve: [],
      drawdown_curve: [],
      trades: [],
      per_symbol_stats: [],
      elapsed_ms: 180000,
      error: null,
    })
  })
  expect(readTask()?.isPending).toBe(false)
  expect(readTask()?.reconnecting).toBe(false)
  expect(readTask()?.result?.run_id).toBe('ok-slow')
})

it('sends the daily cap and position policy unchanged in the SSE query', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  await act(async () => {
    startBacktest({ strategy_id: 'daily', hs300: true, max_new_positions_per_day: 0,
      position_sizing: 'policy', position_policy: 'up_size', position_policy_params: { scale: 0.4 } })
  })
  const query = new URL(FakeEventSource.instances[0]!.url, 'http://localhost').searchParams
  expect(query.get('hs300')).toBe('true')
  expect(query.get('max_new_positions_per_day')).toBe('0')
  expect(query.get('position_policy')).toBe('up_size')
  expect(JSON.parse(query.get('position_policy_params')!)).toEqual({ scale: 0.4 })
})


it('停止只取消本页任务，迟到消息不能改写取消状态或清除其他页面的重连记录', async () => {
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify({ ok: true }), { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'here' }))
  const own = localStorage.getItem('backtest_reconnect')
  const other = 'strategy_id=elsewhere&request_id=another-tab'
  localStorage.setItem('backtest_reconnect', other)
  await act(async () => stopBacktest())
  const source = FakeEventSource.instances[0]
  await act(async () => {
    source.emitEvent('done', { run_id: 'late' })
    source.emitEvent('error', { message: 'late' })
    source.emitEvent('progress', { day: 9 })
  })
  expect(JSON.parse(String(fetchMock.mock.calls.at(-1)?.[1]?.body))).toEqual({ qs: own })
  expect(reportTaskFinished).toHaveBeenLastCalledWith('backtest', { qs: own })
  expect(localStorage.getItem('backtest_reconnect')).toBe(other)
  expect(readTask()).toMatchObject({ isPending: false, result: null, error: '已取消', progress: null })
})

it('重复挂载不替换正在进行的本地回测，也不取消其他页面的任务', async () => {
  const fetchMock = vi.fn(async () => new Response('', { status: 200 }))
  vi.stubGlobal('fetch', fetchMock)
  localStorage.setItem('backtest_reconnect', 'strategy_id=another-tab')
  await act(async () => startBacktest({ strategy_id: 'here' }))
  await act(async () => { tryReconnect() })
  expect(fetchMock).toHaveBeenCalledTimes(1)
  expect(FakeEventSource.instances).toHaveLength(1)
  expect(FakeEventSource.instances[0].closed).toBe(false)
})

it('清除后忽略迟到的跨设备接回响应', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  let resolve!: (value: RegistryTask) => void
  vi.mocked(fetchRunningTask).mockReturnValueOnce(new Promise(done => { resolve = done }))
  const readTask = mountObserver()
  await act(async () => {
    tryReconnect()
    clearBacktest()
    resolve({ id: 'old', kind: 'backtest', label: '', status: 'running', started_at: 1, updated_at: 1, payload: { qs: 'strategy_id=old' } })
  })
  expect(readTask()).toBeNull()
  expect(FakeEventSource.instances).toHaveLength(0)
  expect(localStorage.getItem('backtest_reconnect')).toBeNull()
})

it('显式的空沪深300交集不会在构建查询时变成全部当前成分', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'daily', hs300: true, symbols: [] }))
  expect(readTask()?.error).toContain('股票池')
  expect(FakeEventSource.instances).toHaveLength(0)
})


it('预检字段错误显示为文本', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: [{ msg: '自定义仓位参数无效' }] }), { status: 422 })))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'daily' }))
  expect(readTask()?.error).toContain('自定义仓位参数无效')
  expect(readTask()?.isPending).toBe(false)
})

it('浏览器已彻底关闭 SSE 时结束等待', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'daily' }))
  const source = FakeEventSource.instances[0]
  source.readyState = FakeEventSource.CLOSED
  await act(async () => source.emitEvent('error'))
  expect(readTask()).toMatchObject({ isPending: false, reconnecting: false, error: '连接中断，请重试' })
})

it('服务端没有确认取消时不显示已取消', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ ok: false }), { status: 200 })))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'daily' }))
  const reconnect = localStorage.getItem('backtest_reconnect')
  await act(async () => stopBacktest())
  expect(readTask()?.error).toContain('未确认')
  expect(reportTaskFinished).toHaveBeenCalledWith('backtest', { qs: reconnect })
  expect(localStorage.getItem('backtest_reconnect')).toBeNull()
})

it('取消请求挂起后在 30 秒终止等待并保留任务登记', async () => {
  vi.useFakeTimers()
  let cancelSignal: AbortSignal | undefined
  vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).startsWith('/api/backtest/strategy/cancel')) {
      cancelSignal = init?.signal ?? undefined
      return new Promise<Response>((_resolve, reject) => {
        cancelSignal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true })
      })
    }
    return Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 }))
  }))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'daily' }))
  const reconnect = localStorage.getItem('backtest_reconnect')
  await act(async () => {
    const stopping = stopBacktest()
    await vi.advanceTimersByTimeAsync(30_001)
    await stopping
  })

  expect(cancelSignal?.aborted).toBe(true)
  expect(readTask()?.error).toContain('未确认')
  expect(reportTaskFinished).not.toHaveBeenCalled()
  expect(localStorage.getItem('backtest_reconnect')).toBe(reconnect)
})

it('取消等待中不能重新打开原回测，收到不完整的回执仍保留登记供接回', async () => {
  let reply!: (response: Response) => void
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url.endsWith('/cancel')
    ? new Promise<Response>(resolve => { reply = resolve }) : new Response('')))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'daily' }))
  const qs = localStorage.getItem('backtest_reconnect')
  await act(async () => { void stopBacktest(); tryReconnect() })
  expect(FakeEventSource.instances).toHaveLength(1)
  expect(reportTaskFinished).not.toHaveBeenCalled()
  await act(async () => { reply(Response.json({})) })
  expect(readTask()?.error).toContain('未确认')
  expect(reportTaskFinished).not.toHaveBeenCalled()
  expect(localStorage.getItem('backtest_reconnect')).toBe(qs)
  await act(async () => { tryReconnect() })
  expect(FakeEventSource.instances[1].url).toBe(FakeEventSource.instances[0].url)
})

it('等待取消时启动新回测不会重复取消，旧回执只关闭原登记', async () => {
  let reply!: (response: Response) => void
  const cancel = new Promise<Response>(resolve => { reply = resolve })
  const fetchMock = vi.fn(async (url: string) => url.endsWith('/cancel') ? cancel : new Response(''))
  vi.stubGlobal('fetch', fetchMock)
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'old' }))
  const qs = localStorage.getItem('backtest_reconnect')
  await act(async () => { void stopBacktest(); startBacktest({ strategy_id: 'new' }) })
  expect(fetchMock.mock.calls.filter(([url]) => url.endsWith('/cancel'))).toHaveLength(1)
  expect(reportTaskFinished).not.toHaveBeenCalled()
  await act(async () => { reply(Response.json({ ok: true })) })
  expect(reportTaskFinished).toHaveBeenCalledExactlyOnceWith('backtest', { qs })
  expect(localStorage.getItem('backtest_reconnect')).toBe(FakeEventSource.instances[1].url.split('?')[1])
  expect(readTask()).toMatchObject({ isPending: true, error: null })
})

it('旧取消回复晚于新回测完成时禁止接回仍在上报终态的任务', async () => {
  let reply!: (response: Response) => void
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url.endsWith('/cancel')
    ? new Promise<Response>(resolve => { reply = resolve }) : new Response('')))
  await act(async () => startBacktest({ strategy_id: 'old' }))
  await act(async () => startBacktest({ strategy_id: 'new' }))
  await act(async () => { FakeEventSource.instances[1].emitEvent('done', { run_id: 'new' }); reply(Response.json({ ok: true })) })
  for (const stream of FakeEventSource.instances.slice(0, 2)) {
    vi.mocked(fetchRunningTask).mockResolvedValueOnce({
      id: 'stale', kind: 'backtest', label: '', status: 'running', started_at: 1, updated_at: 1,
      payload: { qs: stream.url.split('?')[1] },
    })
    await act(async () => { tryReconnect() })
  }
  expect(FakeEventSource.instances).toHaveLength(2)
})

it('disabled storage does not block SSE and repeated opens do not reset the retry limit', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  const readTask = mountObserver()
  const methods = ['setItem', 'getItem', 'removeItem'] as const
  const spies = methods.map(key => vi.spyOn(Storage.prototype, key).mockImplementation(() => { throw new Error('blocked') }))
  try {
    await act(async () => { startBacktest({ strategy_id: 's' }) })
    const stream = FakeEventSource.instances[0]
    act(() => {
      for (let i = 0; i < 21; i++) {
        stream.onopen?.()
        stream.emitEvent('error')
      }
    })
    expect(readTask()?.isPending).toBe(false)
    expect(stream.closed).toBe(true)
  } finally { spies.forEach(spy => spy.mockRestore()) }
})

it('重连回放旧阶段和旧交易日不回退进度，也不重置重试上限', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 's' }))
  const stream = FakeEventSource.instances[0]
  const prepare = { phase: 'dynamic_prepare', day: 0, total: 0 }
  const signals = { phase: 'dynamic_signals', day: 0, total: 0 }
  const first = { day: 1, total: 3 }
  const latest = { day: 2, total: 3 }
  const drop = () => { stream.emitEvent('error'); stream.onopen?.() }
  act(() => {
    stream.emitEvent('progress', prepare)
    for (let i = 0; i < 20; i++) drop()
    stream.emitEvent('progress', signals)
    for (let i = 0; i < 20; i++) drop()
    stream.emitEvent('progress', first)
    for (let i = 0; i < 20; i++) drop()
    stream.emitEvent('progress', latest)
    drop()
    stream.emitEvent('progress', prepare)
    stream.emitEvent('progress', signals)
    stream.emitEvent('progress', first)
  })
  expect(readTask()).toMatchObject({ isPending: true, progress: latest })
  act(() => {
    for (let i = 0; i < 20; i++) {
      stream.emitEvent('progress', latest)
      drop()
    }
  })
  expect(readTask()).toMatchObject({ isPending: false, error: '连接中断，请重试' })
  expect(stream.closed).toBe(true)
})

it('分钟信号回放后从第一天开始撮合，零权益也属于撮合阶段', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
  const readTask = mountObserver()
  await act(async () => startBacktest({ strategy_id: 'minute' }))
  const stream = FakeEventSource.instances[0]
  const replay = { day: 3, total: 3 }
  const simulation = { day: 1, total: 3, equity: 0 }
  act(() => {
    stream.emitEvent('progress', replay)
    stream.emitEvent('progress', simulation)
    stream.emitEvent('error')
    stream.onopen?.()
    stream.emitEvent('progress', replay)
  })
  expect(readTask()?.progress).toEqual(simulation)
})
