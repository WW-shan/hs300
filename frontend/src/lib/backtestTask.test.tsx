// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { clearBacktest, startBacktest, stopBacktest, useBacktestTask } from './backtestTask'

vi.mock('./taskRegistry', () => ({
  fetchRunningTask: vi.fn(async () => null),
  reportTaskRunning: vi.fn(),
  reportTaskFinished: vi.fn(),
}))

class FakeEventSource {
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
  localStorage.clear()
  FakeEventSource.instances = []
  vi.stubGlobal('EventSource', FakeEventSource)
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
})

afterEach(async () => {
  clearBacktest()
  await act(async () => root.unmount())
  host.remove()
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
