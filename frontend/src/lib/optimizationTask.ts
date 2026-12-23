import { useSyncExternalStore } from 'react'
import { fetchRunningTask, reportTaskFinished, reportTaskRunning } from './taskRegistry'
import { createProgressTracker } from './taskProgress'

const MAX_RECONNECT = 20
const CANCEL_WAIT_MS = 5000

interface Connection {
  id: number
  source: EventSource
  qs: string
  jobKey?: string
  previousKey?: string
  cancelTimer?: ReturnType<typeof setTimeout>
}

type Query = { strategy_id: string } & Record<string, string | number | boolean | undefined | null>

/** 稳健优化和滚动检验共用的 SSE 生命周期。每个任务种类有独立的连接、状态和订阅者。 */
export function createOptimizationTask<Progress extends { type?: string; done: number }, Result>(
  kind: 'robust_optimizer' | 'walkforward', endpoint: string, defaultError: string,
) {
  const queryKey = kind + '_reconnect'
  const jobKey = kind + '_job_key'
  const listeners = new Set<() => void>()
  let generation = 0
  let active: Connection | null = null
  // Keep cancellation keys until a replacement reveals its job key. The replacement
  // can time out or be superseded before then, while its predecessor still runs.
  const pendingReplacementKeys = new Set<string>()
  const cancellingReplacementKeys = new Set<string>()
  let lastFinished: { qs: string; at: number } | null = null
  let current: {
    id: number
    strategyId: string
    isPending: boolean
    result: Result | null
    progress: Progress | null
    error: string | null
    reconnecting: boolean
  } | null = null

  function emit() { listeners.forEach(fn => fn()) }
  function subscribe(fn: () => void) {
    listeners.add(fn)
    return () => listeners.delete(fn)
  }
  function useTask() {
    return useSyncExternalStore(subscribe, () => current, () => null)
  }

  function readQuery() {
    try { return localStorage.getItem(queryKey) } catch { return null }
  }

  let probe: AbortController | null = null
  // EventSource 不提供 HTTP 状态和响应体。仅在首次连接被拒绝后查询错误详情。
  async function explainFailure(id: number, url: string) {
    const controller = new AbortController()
    probe = controller
    const timer = setTimeout(() => controller.abort(), 5000)
    try {
      const response = await fetch(url, { signal: controller.signal })
      if (response.ok) {
        await response.body?.cancel()
        return
      }
      const detail = (await response.json()).detail
      const error = Array.isArray(detail) ? detail.map(item => item?.msg).filter(Boolean).join('，') : detail
      if (current?.id === id && !controller.signal.aborted && typeof error === 'string' && error) {
        current = { ...current, error }
        emit()
      }
    } catch { /* 保留原始连接错误 */ } finally {
      clearTimeout(timer)
      if (probe === controller) probe = null
    }
  }

  function disconnect() {
    probe?.abort()
    if (!active) return
    clearTimeout(active.cancelTimer)
    active.source.close()
    active = null
  }

  function finishRegistry(qs: string) {
    lastFinished = { qs, at: Date.now() / 1000 }
    reportTaskFinished(kind, { qs })
    // 同源标签页共享 localStorage，不能清除其他任务的重连信息。
    if (readQuery() !== qs) return
    try {
      localStorage.removeItem(queryKey)
      localStorage.removeItem(jobKey)
    } catch { /* 存储不可用时仍完成任务 */ }
  }

  async function postCancel(key: string): Promise<boolean> {
    try {
      const response = await fetch(endpoint + '/cancel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_key: key }),
      })
      return response.ok && (await response.json()).ok === true
    } catch { return false }
  }

  async function cancelReplacementKey(key: string) {
    if (!pendingReplacementKeys.has(key) || cancellingReplacementKeys.has(key)) return
    cancellingReplacementKeys.add(key)
    try {
      if (await postCancel(key)) pendingReplacementKeys.delete(key)
    } finally {
      cancellingReplacementKeys.delete(key)
    }
  }

  async function cancel(connection: Connection, key: string) {
    disconnect()
    const confirmed = await postCancel(key)
    if (current?.id !== connection.id) return
    current = { ...current, error: confirmed ? '已取消' : '未确认后台任务已停止，请稍后检查' }
    emit()
  }

  function connect(qs: string, label?: string) {
    const previousKey = active?.jobKey ?? active?.previousKey
    if (previousKey) pendingReplacementKeys.add(previousKey)
    if (label !== undefined && current?.isPending && active && active.qs !== qs) {
      finishRegistry(active.qs)
    }
    disconnect()
    const id = ++generation
    const url = endpoint + '/stream?' + qs
    const source = new EventSource(url)
    const connection: Connection = { id, source, qs, previousKey }
    active = connection
    // 完成事件不带策略标识，跨页或跨设备接回后仍要使用发起任务时的策略。
    const strategyId = new URLSearchParams(qs).get('strategy_id') ?? ''
    current = { id, strategyId, isPending: true, result: null, progress: null, error: null, reconnecting: false }
    try {
      localStorage.setItem(queryKey, qs)
      localStorage.removeItem(jobKey)
    } catch { /* 本页任务不依赖持久化 */ }
    if (label !== undefined) reportTaskRunning(kind, { qs }, label)
    const advances = createProgressTracker()
    let retries = 0
    let opened = false

    function connected() {
      if (active !== connection || !current?.isPending) return
      opened = true
      if (current.reconnecting) {
        current = { ...current, reconnecting: false }
        emit()
      }
    }

    function finish(error: string | null, result: Result | null = null) {
      if (active !== connection || !current?.isPending) return
      if (connection.previousKey) void cancelReplacementKey(connection.previousKey)
      disconnect()
      finishRegistry(qs)
      current = { ...current, isPending: false, error, result, reconnecting: false }
      emit()
    }

    source.onopen = connected
    source.addEventListener('job', (event: MessageEvent) => {
      if (active !== connection) return
      let key: unknown
      try { key = JSON.parse(event.data)?.key } catch { return }
      if (typeof key !== 'string' || !key.trim()) return
      // 查询不同也可能复用同一个后台任务，拿到新标识后才能安全取消被替换的任务。
      for (const previous of pendingReplacementKeys) {
        if (previous !== key) void cancelReplacementKey(previous)
        else pendingReplacementKeys.delete(previous)
      }
      connection.previousKey = undefined
      if (connection.cancelTimer !== undefined) {
        void cancel(connection, key)
        return
      }
      connection.jobKey = key
      try {
        if (readQuery() === qs) localStorage.setItem(jobKey, key)
      } catch { /* 仍可用内存中的标识取消 */ }
      connected()
    })

    source.addEventListener('progress', (event: MessageEvent) => {
      if (active !== connection || !current?.isPending) return
      let progress: Progress
      try { progress = JSON.parse(event.data) } catch { return }
      if (!progress || !advances(progress.type ?? '', progress.done)) return
      retries = 0
      opened = true
      current = { ...current, progress, reconnecting: false }
      emit()
    })

    source.addEventListener('done', (event: MessageEvent) => {
      if (active !== connection || !current?.isPending) return
      let result: Result
      try { result = JSON.parse(event.data) } catch { finish('结果解析失败'); return }
      finish(null, result)
    })

    source.addEventListener('error', (event: MessageEvent) => {
      if (active !== connection || !current?.isPending) return
      if (event.data) {
        let message: unknown
        try { message = JSON.parse(event.data)?.message } catch { /* 使用默认提示 */ }
        finish(typeof message === 'string' && message ? message : defaultError)
      } else if ((source.readyState != null && source.readyState === EventSource.CLOSED) || ++retries > MAX_RECONNECT) {
        const rejected = !opened && source.readyState === EventSource.CLOSED
        finish('连接中断，请重试')
        if (rejected) void explainFailure(id, url)
      } else {
        current = { ...current, reconnecting: true }
        emit()
      }
    })
    emit()
  }

  function start(params: Query) {
    // 省略 symbols 表示默认池，显式空的交集不能退化为全部当前成分。
    if (params.hs300 && typeof params.symbols === 'string' && !params.symbols.split(',').some(s => s.trim())) {
      if (current?.isPending) return
      current = {
        id: ++generation, strategyId: params.strategy_id, isPending: false, result: null, progress: null,
        error: '指定股票池为空', reconnecting: false,
      }
      emit()
      return
    }
    const query = new URLSearchParams()
    for (const [name, value] of Object.entries(params)) {
      if (value != null && value !== '') query.set(name, String(value))
    }
    connect(query.toString(), params.strategy_id)
  }

  function stop() {
    probe?.abort()
    ++generation
    if (!active || !current?.isPending) return
    const connection = active
    finishRegistry(connection.qs)
    current = { ...current, isPending: false, error: '正在取消', reconnecting: false }
    // 只使用本次连接回吐的 job_key。缓存中的旧键可能属于别的标签页或上一次运行。
    if (connection.jobKey) {
      void cancel(connection, connection.jobKey)
    } else {
      connection.cancelTimer = setTimeout(() => {
        if (active !== connection) return
        if (connection.previousKey) {
          pendingReplacementKeys.add(connection.previousKey)
          void cancelReplacementKey(connection.previousKey)
        }
        disconnect()
        if (current?.id !== connection.id) return
        current = { ...current, error: '未收到任务标识，未确认后台任务已停止' }
        emit()
      }, CANCEL_WAIT_MS)
    }
    emit()
  }

  function clear() {
    ++generation
    // 隐藏提示时保留已请求的取消，直到拿到标识、超时或新连接替代它。
    if (active?.cancelTimer === undefined) {
      if (active?.previousKey) {
        pendingReplacementKeys.add(active.previousKey)
        void cancelReplacementKey(active.previousKey)
      }
      disconnect()
    }
    current = null
    emit()
  }

  async function adoptFromServer() {
    const request = ++generation
    const task = await fetchRunningTask(kind)
    if (request !== generation || readQuery()) return
    const qs = task?.payload?.qs
    if (!task || typeof qs !== 'string' || !qs.trim() || active?.qs === qs) return
    // 注册表终态上报可能仍在途中。同参数任务重新启动后 updated_at 会更新（秒）。
    if (lastFinished?.qs === qs && task.updated_at <= lastFinished.at) return
    connect(qs)
  }

  function reconnect() {
    if (current?.isPending) return true
    const qs = readQuery()
    if (!qs) {
      void adoptFromServer()
      return false
    }
    if (active?.qs === qs) return false
    connect(qs)
    return true
  }

  return { start, stop, clear, reconnect, useTask }
}
