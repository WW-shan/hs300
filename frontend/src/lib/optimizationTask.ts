import { useSyncExternalStore } from 'react'
import { requestBacktestCancel } from './backtestTask'
import { fetchRunningTask, reportTaskFinished, reportTaskRunning } from './taskRegistry'
import { createProgressTracker } from './taskProgress'

const MAX_RECONNECT = 20
const CANCEL_WAIT_MS = 5000

interface Connection {
  id: number
  source: EventSource
  qs: string
  jobKey?: string
  cancelTimer?: ReturnType<typeof setTimeout>
  cancelRequested: boolean
  replacementRequested: boolean
  retired: boolean
  closed: boolean
  registryFinished: boolean
  retries: number
}

type Query = { strategy_id: string } & Record<string, string | number | boolean | undefined | null>

/** 稳健优化和滚动检验共用的 SSE 生命周期。每个任务种类有独立的连接、状态和订阅者。 */
export function createOptimizationTask<Progress extends { type?: string; done: number }, Result>(
  kind: 'robust_optimizer' | 'walkforward', endpoint: string, defaultError: string,
) {
  const queryKey = kind + '_reconnect'
  const jobKey = kind + '_job_key'
  const freshRunKey = kind + '_fresh_runs'
  const listeners = new Set<() => void>()
  let generation = 0
  let active: Connection | null = null
  const retired = new Set<Connection>()
  // The key is known, but cancellation waits until the replacement tells us whether
  // it reused this backend task. A set handles the rare same-key collision safely.
  const pendingReplacements = new Map<string, Set<Connection>>()
  const cancellingQueries = new Map<string, { qs: string; token: symbol }>()
  const queriesNeedingFreshRun = new Set<string>()
  // Multiple cancellation responses and terminal events may interleave. Keep the
  // same bounded history as the server registry so a late adoption cannot resurrect it.
  const finishedQueries: { qs: string; at: number }[] = []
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
  async function explainFailure(id: number, qs: string) {
    const controller = new AbortController()
    probe = controller
    const timer = setTimeout(() => controller.abort(), 5000)
    try {
      // 首次拒绝可能是暂时的。诊断时只校验输入，不能重新提交已经放弃的计算。
      const params = new URLSearchParams(qs)
      params.set('validate_only', 'true')
      const response = await fetch(endpoint + '/stream?' + params, { signal: controller.signal })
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

  function removePending(connection: Connection) {
    if (!connection.jobKey) return
    const entries = pendingReplacements.get(connection.jobKey)
    entries?.delete(connection)
    if (entries?.size === 0) pendingReplacements.delete(connection.jobKey)
  }

  function addPending(connection: Connection, key = connection.jobKey) {
    if (!key) return
    connection.jobKey = key
    let entries = pendingReplacements.get(key)
    if (!entries) {
      entries = new Set()
      pendingReplacements.set(key, entries)
    }
    entries.add(connection)
  }

  function closeConnection(connection: Connection) {
    if (connection.closed) return
    connection.closed = true
    clearTimeout(connection.cancelTimer)
    connection.cancelTimer = undefined
    connection.source.close()
    retired.delete(connection)
    if (active === connection) active = null
  }

  function cancellationId(qs: string, key: string) {
    return qs + '\0' + key
  }

  function baseQuery(qs: string) {
    const params = new URLSearchParams(qs)
    params.delete('run_id')
    params.sort()
    return params.toString()
  }

  function isQueryCancelling(qs: string) {
    const base = baseQuery(qs)
    const runId = new URLSearchParams(qs).get('run_id')
    return [...cancellingQueries.values()].some(entry =>
      baseQuery(entry.qs) === base && new URLSearchParams(entry.qs).get('run_id') === runId,
    )
  }

  function hasQueryCancellation(qs: string) {
    const base = baseQuery(qs)
    return [...cancellingQueries.values()].some(entry => baseQuery(entry.qs) === base)
      || [...pendingConnections()].some(connection =>
        baseQuery(connection.qs) === base
        && (connection.cancelRequested || connection.replacementRequested || connection.cancelTimer !== undefined),
      )
  }

  function pendingConnections() {
    const connections = new Set<Connection>(retired)
    if (active) connections.add(active)
    for (const entries of pendingReplacements.values()) {
      for (const connection of entries) connections.add(connection)
    }
    return connections
  }

  function createRunId() {
    return globalThis.crypto?.randomUUID?.()
      ?? (Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 14))
  }

  function storedFreshRuns() {
    try {
      const stored = JSON.parse(localStorage.getItem(freshRunKey) ?? '[]')
      return Array.isArray(stored) ? stored.filter((item): item is string => typeof item === 'string') : []
    } catch { return [] }
  }

  function persistFreshRuns(values: string[]) {
    try {
      if (values.length) localStorage.setItem(freshRunKey, JSON.stringify(values.slice(-64)))
      else localStorage.removeItem(freshRunKey)
    } catch { /* Storage failure must not interrupt cancellation. */ }
  }

  function rememberFreshRun(qs: string) {
    const base = baseQuery(qs)
    queriesNeedingFreshRun.add(base)
    persistFreshRuns([...new Set([...storedFreshRuns(), base])].slice(-64))
  }

  function forgetFreshRun(qs: string) {
    const base = baseQuery(qs)
    queriesNeedingFreshRun.delete(base)
    persistFreshRuns(storedFreshRuns().filter(item => item !== base))
  }

  function hasFreshRun(qs: string) {
    const base = baseQuery(qs)
    const stored = storedFreshRuns()
    const needed = queriesNeedingFreshRun.has(base) || stored.includes(base)
    if (needed) queriesNeedingFreshRun.add(base)
    return needed
  }

  function finishRegistry(connection: Connection) {
    if (connection.registryFinished) return
    connection.registryFinished = true
    // A cancellation for an older job can finish after a new job with the same
    // parameters has registered. The new connection owns that registry entry.
    if (active && active !== connection && active.qs === connection.qs) return
    finishedQueries.unshift({ qs: connection.qs, at: Date.now() / 1000 })
    if (finishedQueries.length > 20) finishedQueries.pop()
    reportTaskFinished(kind, { qs: connection.qs })
    // Do not clear a replacement's local reconnect key while a new connection with
    // the same query is still live.
    if (readQuery() !== connection.qs || (active && active !== connection && active.qs === connection.qs)) return
    try {
      localStorage.removeItem(queryKey)
      localStorage.removeItem(jobKey)
    } catch { /* 存储不可用时仍完成任务 */ }
  }

  async function postCancel(connection: Connection, key: string) {
    const request = Symbol()
    const id = cancellationId(connection.qs, key)
    cancellingQueries.set(id, { qs: connection.qs, token: request })
    // If the response is lost after the server sets cancel_event, a reloaded page
    // must not start another run under this still-cancelled backend key.
    rememberFreshRun(connection.qs)
    const result = await requestBacktestCancel(endpoint, { job_key: key })
    // A new run with the same query may have replaced this cancellation request.
    if (cancellingQueries.get(id)?.token !== request) return 'unknown'
    cancellingQueries.delete(id)
    if (result !== 'unknown') removePending(connection)
    if (result === 'inactive' && !hasQueryCancellation(connection.qs)) {
      forgetFreshRun(connection.qs)
    }
    if (result !== 'unknown') {
      finishRegistry(connection)
    }
    return result
  }

  function cancelPending(connection: Connection) {
    if (!connection.jobKey || cancellingQueries.has(cancellationId(connection.qs, connection.jobKey))) return
    void postCancel(connection, connection.jobKey)
  }

  function resolvePending(activeKey: string, activeConnection: Connection) {
    for (const [key, entries] of [...pendingReplacements]) {
      if (key === activeKey) {
        for (const connection of [...entries]) {
          removePending(connection)
          // Same backend task continues under the replacement. The old query's
          // registry entry can close, but a same-query reconnect must stay running.
          if (connection.qs !== activeConnection.qs) finishRegistry(connection)
          closeConnection(connection)
        }
      } else {
        for (const connection of entries) cancelPending(connection)
      }
    }
  }

  function resolvePendingWithoutActive() {
    for (const entries of pendingReplacements.values()) {
      for (const connection of entries) cancelPending(connection)
    }
  }

  function retireForReplacement(connection: Connection) {
    rememberFreshRun(connection.qs)
    connection.replacementRequested = true
    if (connection.jobKey) {
      addPending(connection)
      closeConnection(connection)
      return
    }
    connection.retired = true
    retired.add(connection)
    if (active === connection) active = null
    if (connection.cancelTimer === undefined) {
      connection.cancelTimer = setTimeout(() => {
        connection.cancelTimer = undefined
        closeConnection(connection)
        if (current?.id === connection.id && !current.isPending) {
          current = { ...current, error: '未收到任务标识，未确认后台任务已停止' }
          emit()
        }
      }, CANCEL_WAIT_MS)
    }
  }

  function cancelCurrent(connection: Connection, key: string) {
    addPending(connection, key)
    closeConnection(connection)
    void postCancel(connection, key).then(result => {
      if (current?.id !== connection.id) return
      current = {
        ...current,
        error: result === 'accepted' ? '已取消' : '未确认后台任务已停止，请稍后检查',
      }
      emit()
    })
  }

  function handleRetiredJob(connection: Connection, key: string) {
    connection.jobKey = key
    clearTimeout(connection.cancelTimer)
    connection.cancelTimer = undefined
    closeConnection(connection)
    if (active?.jobKey) {
      if (active.jobKey === key) {
        if (connection.qs !== active.qs) finishRegistry(connection)
        return
      }
      addPending(connection, key)
      cancelPending(connection)
      return
    }
    if (active) {
      // Wait for the replacement's key before deciding whether this is the same
      // deduplicated backend task. This closes the P1 same-key cancellation race.
      addPending(connection, key)
      return
    }
    if (connection.cancelRequested || connection.replacementRequested) {
      addPending(connection, key)
      cancelPending(connection)
    }
  }

  function finishActive(connection: Connection, error: string | null, result: Result | null = null) {
    if (active !== connection || !current?.isPending) return
    if (connection.jobKey) resolvePending(connection.jobKey, connection)
    else resolvePendingWithoutActive()
    closeConnection(connection)
    finishRegistry(connection)
    current = { ...current, isPending: false, error, result, reconnecting: false }
    emit()
  }

  function connect(qs: string, label?: string) {
    // A reconnect to the exact run being cancelled must wait. Explicit starts
    // receive a fresh run_id so the old cancellation cannot target them.
    if (isQueryCancelling(qs)) return
    const previous = active
    if (previous && previous.qs !== qs) retireForReplacement(previous)
    else if (previous && (previous.cancelRequested || previous.cancelTimer !== undefined)) {
      // A same-query reconnect may still reuse the task that was being cancelled.
      // Keep its late key until the new connection identifies whether it is shared.
      previous.retired = true
      retired.add(previous)
      active = null
    } else if (previous) closeConnection(previous)
    probe?.abort()
    const id = ++generation
    const url = endpoint + '/stream?' + qs
    const source = new EventSource(url)
    const connection: Connection = {
      id, source, qs, cancelRequested: false, replacementRequested: false,
      retired: false, closed: false, registryFinished: false, retries: 0,
    }
    active = connection
    const strategyId = new URLSearchParams(qs).get('strategy_id') ?? ''
    current = { id, strategyId, isPending: true, result: null, progress: null, error: null, reconnecting: false }
    try {
      localStorage.setItem(queryKey, qs)
      localStorage.removeItem(jobKey)
    } catch { /* 本页任务不依赖持久化 */ }
    if (label !== undefined) reportTaskRunning(kind, { qs }, label)
    const advances = createProgressTracker()
    let opened = false

    function connected() {
      if (active !== connection || !current?.isPending) return
      opened = true
      if (current.reconnecting) {
        current = { ...current, reconnecting: false }
        emit()
      }
    }

    source.onopen = connected
    source.addEventListener('job', (event: MessageEvent) => {
      if (active !== connection && !retired.has(connection)) return
      let key: unknown
      try { key = JSON.parse(event.data)?.key } catch { return }
      if (typeof key !== 'string' || !key.trim()) return
      if (retired.has(connection)) {
        handleRetiredJob(connection, key)
        return
      }
      connection.jobKey = key
      try {
        if (readQuery() === qs) localStorage.setItem(jobKey, key)
      } catch { /* 仍可用内存中的标识取消 */ }
      if (connection.cancelRequested) {
        resolvePending(key, connection)
        cancelCurrent(connection, key)
        return
      }
      resolvePending(key, connection)
      connected()
    })

    source.addEventListener('progress', (event: MessageEvent) => {
      if (active !== connection || !current?.isPending) return
      let progress: Progress
      try { progress = JSON.parse(event.data) } catch { return }
      if (!progress || !advances(progress.type ?? '', progress.done)) return
      connection.retries = 0
      opened = true
      current = { ...current, progress, reconnecting: false }
      emit()
    })

    source.addEventListener('done', (event: MessageEvent) => {
      if (retired.has(connection)) {
        closeConnection(connection)
        if (connection.jobKey) removePending(connection)
        finishRegistry(connection)
        return
      }
      if (active !== connection || !current?.isPending) return
      let result: Result
      try { result = JSON.parse(event.data) } catch { finishActive(connection, '结果解析失败'); return }
      finishActive(connection, null, result)
    })

    source.addEventListener('error', (event: MessageEvent) => {
      const isRetired = retired.has(connection)
      if (isRetired) {
        if (event.data || source.readyState === EventSource.CLOSED || ++connection.retries > MAX_RECONNECT) {
          closeConnection(connection)
          if (connection.jobKey) removePending(connection)
          finishRegistry(connection)
        }
        return
      }
      if (active !== connection || !current?.isPending) return
      if (event.data) {
        let message: unknown
        try { message = JSON.parse(event.data)?.message } catch { /* 使用默认提示 */ }
        finishActive(connection, typeof message === 'string' && message ? message : defaultError)
      } else if (source.readyState === EventSource.CLOSED || ++connection.retries > MAX_RECONNECT) {
        const rejected = !opened && source.readyState === EventSource.CLOSED
        finishActive(connection, '连接中断，请重试')
        if (rejected) void explainFailure(id, qs)
      } else {
        current = { ...current, reconnecting: true }
        emit()
      }
    })
    emit()
  }

  function start(params: Query) {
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
    const qs = query.toString()
    if (hasQueryCancellation(qs) || hasFreshRun(qs)) query.set('run_id', createRunId())
    connect(query.toString(), params.strategy_id)
  }

  function stop() {
    probe?.abort()
    ++generation
    if (!active || !current?.isPending) return
    const connection = active
    connection.cancelRequested = true
    rememberFreshRun(connection.qs)
    current = { ...current, isPending: false, error: '正在取消', reconnecting: false }
    if (connection.jobKey) cancelCurrent(connection, connection.jobKey)
    else if (connection.cancelTimer === undefined) {
      connection.cancelTimer = setTimeout(() => {
        connection.cancelTimer = undefined
        closeConnection(connection)
        // 新连接可能复用待取消的任务，等它确认标识后再处理旧任务。
        if (!active) resolvePendingWithoutActive()
        if (current?.id !== connection.id) return
        current = { ...current, error: '未收到任务标识，未确认后台任务已停止' }
        emit()
      }, CANCEL_WAIT_MS)
    }
    emit()
  }

  function clear() {
    probe?.abort()
    ++generation
    const connection = active
    const activeQuery = connection?.qs
    for (const entries of pendingReplacements.values()) {
      for (const previous of entries) {
        if (!connection) {
          // A cancellation already had its bounded attempt. Do not retry it during
          // an unrelated store reset after there is no replacement to protect.
          continue
        }
        if (previous.qs === activeQuery && !connection.cancelRequested) {
          // Clearing the page intentionally forgets its still-running same-query
          // connection. Do not carry its key into a later run and cancel it there.
          removePending(previous)
        } else {
          cancelPending(previous)
        }
      }
    }
    const hasPendingCancellation = Boolean(
      connection?.cancelRequested || connection?.cancelTimer !== undefined
      || cancellingQueries.size,
    )
    if (active) {
      const connection = active
      if (connection.cancelRequested || connection.cancelTimer !== undefined) {
        connection.retired = true
        retired.add(connection)
        active = null
      } else {
        closeConnection(connection)
      }
    }
    current = null
    // Keep unresolved cancellation candidates until their timeout or response has
    // a chance to cancel them. Clearing this state can orphan the original job.
    if (!hasPendingCancellation) {
      pendingReplacements.clear()
      cancellingQueries.clear()
    }
    emit()
  }

  async function adoptFromServer() {
    const request = ++generation
    const task = await fetchRunningTask(kind)
    if (request !== generation || readQuery()) return
    const qs = task?.payload?.qs
    if (!task || typeof qs !== 'string' || !qs.trim() || active?.qs === qs || isQueryCancelling(qs)) return
    if (finishedQueries.some(item => item.qs === qs && task.updated_at <= item.at)) return
    connect(qs)
  }

  function reconnect() {
    if (current?.isPending) return true
    if (active?.cancelTimer !== undefined || (active && active.cancelRequested)) return false
    const qs = readQuery()
    if (!qs) {
      void adoptFromServer()
      return false
    }
    if (active?.qs === qs || isQueryCancelling(qs)) return false
    connect(qs)
    return true
  }

  return { start, stop, clear, reconnect, useTask }
}
