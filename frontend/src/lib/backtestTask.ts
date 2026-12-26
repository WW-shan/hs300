import { useSyncExternalStore } from 'react'
import type { BacktestPriceBasis, StrategyBacktestResult } from './api'
import type { DailySnapshotRef } from './engineJobTypes'
import type { EntryFilters } from './entryFilterTypes'
import { fetchRunningTask, reportTaskFinished, reportTaskRunning } from './taskRegistry'
import { createProgressTracker } from './taskProgress'

/**
 * 全局回测任务管理 (SSE 模式 + 任务缓存 + 重连支持)。
 *
 * 特性:
 * - 实时进度: EventSource 监听后端 SSE, 推送 day/total/equity
 * - 可取消: POST /strategy/cancel，按发起请求的查询串定位任务
 * - 切页/刷新保持: 后端按参数 hash 缓存任务, 重连不重启
 *   - 切页: 模块级 store 保持, EventSource 随组件卸载断开, 回来后重连
 *   - 刷新: localStorage 存 job 参数, 刷新后重新连接到同一任务
 */

export interface BacktestProgress {
  phase?: 'dynamic_prepare' | 'dynamic_signals' | string
  label?: string
  day: number
  total: number
  date: string
  equity: number
}

export interface BacktestTask {
  id: number
  snapshotId?: string
  /** In-memory producer context used by the page to isolate submitted runs. */
  context?: unknown
  isPending: boolean
  result: StrategyBacktestResult | null
  progress: BacktestProgress | null
  error: string | null
  /** 连接中断、正在有界重连中 (UI 显示"连接中断，重试中") */
  reconnecting: boolean
}

// 连接断开后最多自动重连次数 (~3s/次 → 约 60s+ 连续断网容忍), 超过则放弃并进入可重试的错误态
const MAX_RECONNECT_ATTEMPTS = 20

let current: BacktestTask | null = null
const listeners = new Set<() => void>()
let taskSeq = 0
let eventSource: EventSource | null = null
let probeAbort: AbortController | null = null
// 本标签页持有的查询串。localStorage 只用于恢复，其他页面随时可能覆盖它。
let activeQuery: string | null = null
// 旧取消回执可能晚于新任务终态，保留与服务端注册表容量一致的最近记录。
const finishedQueries: string[] = []

const RECONNECT_KEY = 'backtest_reconnect'

// 跨设备接回: 启动时上报注册表, 终态关闭; 其他设备 tryReconnect 无本地键时
// 从注册表回填。重连/SSE 逻辑本身零改动。
const TASK_KIND = 'backtest' as const

function readReconnectQuery() {
  try { return localStorage.getItem(RECONNECT_KEY) } catch { return null }
}

function saveReconnectQuery(qs: string) {
  try { localStorage.setItem(RECONNECT_KEY, qs) } catch { /* 本页任务不依赖持久化 */ }
}

/** 终态: 关闭注册表项 (其他设备不再视为进行中) 并清本地重连键。 */
function finishTaskRegistry(qs = activeQuery) {
  if (!qs) return
  if (activeQuery === qs) activeQuery = null
  finishedQueries.unshift(qs)
  if (finishedQueries.length > 20) finishedQueries.pop()
  reportTaskFinished(TASK_KIND, { qs })
  try {
    if (readReconnectQuery() === qs) localStorage.removeItem(RECONNECT_KEY)
  } catch { /* 存储不可用时仍完成任务 */ }
}

type CancelResult = 'accepted' | 'inactive' | 'unknown'

/** 普通回测与两种优化共用后端取消契约。只有明确的 false 表示任务不存在或已完成。 */
export async function requestBacktestCancel(endpoint: string, target: { qs: string } | { job_key: string }): Promise<CancelResult> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), 30_000)
  try {
    const response = await fetch(endpoint + '/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(target),
      signal: controller.signal,
    })
    if (!response.ok) return 'unknown'
    const ok = (await response.json())?.ok
    return ok === true ? 'accepted' : ok === false ? 'inactive' : 'unknown'
  } catch { return 'unknown' } finally { window.clearTimeout(timer) }
}

const cancellingQueries = new Set<string>()

async function cancelQuery(qs: string) {
  cancellingQueries.add(qs)
  const result = await requestBacktestCancel('/api/backtest/strategy', { qs })
  cancellingQueries.delete(qs)
  if (result !== 'unknown') finishTaskRegistry(qs)
  return result
}

function emit() {
  listeners.forEach(fn => fn())
}

function subscribe(fn: () => void) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

function getSnapshot() {
  return current
}

function getServerSnapshot() {
  return null
}

/** 查询字符串构建 */
function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v != null && v !== '') sp.set(k, String(v))
  }
  return sp.toString()
}

/** 连接 SSE (新建或重连都用这个) */
async function connectSSE(url: string): Promise<void> {
  const id = current?.id ?? ++taskSeq

  // 关闭旧连接与未完成的预检请求
  if (probeAbort) {
    probeAbort.abort()
    probeAbort = null
  }
  if (eventSource) {
    eventSource.close()
    eventSource = null
  }

  // 预检: 4xx 拒绝 (如分钟策略回测的分钟K覆盖守卫 400) 时 EventSource 只会无 data 地
  // onerror, 会被当成"连接中断"有界重试 — 先 fetch 一次把后端 detail 直接展示给用户。
  const probeCtl = new AbortController()
  probeAbort = probeCtl
  try {
    const probe = await fetch(url, {
      headers: { Accept: 'text/event-stream' },
      signal: probeCtl.signal,
    })
    if (!probe.ok) {
      let message = `回测请求失败 (${probe.status})`
      try {
        const detail = (await probe.json())?.detail
        if (typeof detail === 'string') message = detail
        if (Array.isArray(detail)) message = detail.map(item => item?.msg).filter(Boolean).join('，') || message
      } catch { /* ignore */ }
      await probe.body?.cancel().catch(() => {})
      if (probeAbort === probeCtl) probeAbort = null
      if (current?.id === id && current.isPending) {
        current = { ...current, isPending: false, error: message, reconnecting: false }
        emit()
        finishTaskRegistry()
      }
      return
    }
    await probe.body?.cancel().catch(() => {})
  } catch {
    /* 网络层异常或主动取消: 取消时下方守卫直接退出, 网络异常交给下方 EventSource 重连 */
  } finally {
    if (probeAbort === probeCtl) probeAbort = null
  }

  // 预检等待期间若用户已点「停止回测」或切换到新任务, 不得再打开幽灵 EventSource 重启任务
  if (probeCtl.signal.aborted || current?.id !== id || !current.isPending) return

  const es = new EventSource(url)
  eventSource = es

  // 本次连接的重连计数 (EventSource 断开会自动重连并再次触发 onerror)
  const advances = createProgressTracker()
  let reconnectAttempts = 0

  const clearReconnecting = () => {
    if (current?.id === id && current.isPending && current.reconnecting && eventSource === es) {
      current = { ...current, reconnecting: false }
      emit()
    }
  }

  es.onopen = () => {
    clearReconnecting()
  }

  es.addEventListener('progress', (e: MessageEvent) => {
    if (current?.id !== id || !current.isPending || eventSource !== es) return
    try {
      const prog = JSON.parse(e.data) as BacktestProgress
      // 分钟信号回放只发日期，随后撮合进度从头计数并携带 equity（可为零）。
      const stage = prog.phase ?? ('equity' in prog ? 'simulate' : 'replay')
      if (!advances(stage, prog.day)) return
      reconnectAttempts = 0
      current = { ...current, progress: prog, reconnecting: false }
      emit()
    } catch { /* ignore */ }
  })

  es.addEventListener('done', (e: MessageEvent) => {
    if (current?.id !== id || !current.isPending || eventSource !== es) return
    try {
      const result = JSON.parse(e.data) as StrategyBacktestResult
      current = { ...current, isPending: false, result, error: null, reconnecting: false }
      emit()
    } catch {
      current = { ...current, isPending: false, error: '结果解析失败', reconnecting: false }
      emit()
    }
    es.close()
    eventSource = null
    finishTaskRegistry()
  })

  es.addEventListener('error', (e: MessageEvent) => {
    if (current?.id !== id || !current.isPending || eventSource !== es) return
    // SSE error 事件: 有 data 说明是后端主动推送的错误/取消; 无 data 说明是连接断开
    if (e.data) {
      try {
        const msg = JSON.parse(e.data)?.message ?? '回测出错'
        current = { ...current, isPending: false, error: msg, reconnecting: false }
        emit()
      } catch {
        current = { ...current, isPending: false, error: '回测出错', reconnecting: false }
        emit()
      }
      es.close()
      eventSource = null
      finishTaskRegistry()
      return
    }
    // 无 data: 连接异常断开。EventSource 会自动重连, 但需给出可见状态并有界放弃,
    // 避免进度条永久冻结、isPending 永远 true。
    reconnectAttempts += 1
    if (es.readyState === EventSource.CLOSED || reconnectAttempts > MAX_RECONNECT_ATTEMPTS) {
      // 放弃: 停止自动重连, 清理本地重连键并进入可重试的错误态 (用户可重新发起回测)
      es.close()
      eventSource = null
      finishTaskRegistry()
      current = {
        ...current,
        isPending: false,
        reconnecting: false,
        error: '连接中断，请重试',
      }
      emit()
      return
    }
    // 仍在重试窗口内: 标记 reconnecting, 让 UI 显示"连接中断，重试中"
    current = { ...current, reconnecting: true }
    emit()
  })
}

/** 启动一次 SSE 回测任务 */
export function startBacktest(params: {
  strategy_id: string
  symbols?: string[] | null
  start?: string | null
  end?: string | null
  matching?: string
  entry_fill?: string
  exit_fill?: string
  fees_pct?: number
  commission_pct?: number
  stamp_tax_pct?: number
  stamp_tax_schedule?: 'ashare_statutory' | null
  slippage_bps?: number
  max_positions?: number
  max_new_positions_per_day?: number
  max_exposure_pct?: number
  initial_capital?: number
  position_sizing?: string
  position_policy?: string
  position_policy_params?: Record<string, number | boolean | string>
  params?: Record<string, any> | null
  overrides?: Record<string, any> | null
  mode?: 'position' | 'full'
  holding_days?: number
  asset_type?: 'stock' | 'etf'
  minute_fill?: boolean
  price_basis?: BacktestPriceBasis
  snapshot?: DailySnapshotRef
  regime_filter?: { states?: string[]; min_score?: number } | null
  /** HS300 动态筛选: 由后端按官方当前成分过滤整段回测 */
  hs300?: boolean
  entry_filters?: EntryFilters
  filter_data_version?: string
  audit_future_leak?: boolean
  /** 重跑标记。每次主动提交生成请求编号，预检、重连和取消共用同一编号。 */
  force?: boolean
  /** Page-owned immutable context. It is intentionally not persisted for reconnects. */
  context?: unknown
}): void {
  if (params.hs300 && params.symbols && !params.symbols.some(value => value.trim())) {
    if (current?.isPending) return
    current = {
      id: ++taskSeq, snapshotId: params.snapshot?.snapshot_id, context: params.context, isPending: false,
      result: null, progress: null, error: '指定股票池为空', reconnecting: false,
    }
    emit()
    return
  }
  // 主动替换时仅取消本页的上一任务。
  if (probeAbort) {
    probeAbort.abort()
    probeAbort = null
  }
  if (eventSource) {
    eventSource.close()
    eventSource = null
  }
  const id = ++taskSeq
  current = {
    id, snapshotId: params.snapshot?.snapshot_id, context: params.context, isPending: true,
    result: null, progress: null, error: null, reconnecting: false,
  }
  emit()

  const qs = buildQuery({
    strategy_id: params.strategy_id,
    symbols: params.symbols?.join(','),
    start: params.start ?? undefined,
    end: params.end ?? undefined,
    matching: params.matching,
    entry_fill: params.entry_fill,
    exit_fill: params.exit_fill,
    fees_pct: params.fees_pct,
    commission_pct: params.commission_pct,
    stamp_tax_pct: params.stamp_tax_pct,
    stamp_tax_schedule: params.stamp_tax_schedule ?? undefined,
    slippage_bps: params.slippage_bps,
    max_positions: params.max_positions,
    max_new_positions_per_day: params.max_new_positions_per_day,
    max_exposure_pct: params.max_exposure_pct,
    initial_capital: params.initial_capital,
    position_sizing: params.position_sizing,
    position_policy: params.position_policy,
    position_policy_params: params.position_policy_params ? JSON.stringify(params.position_policy_params) : undefined,
    params: params.params ? JSON.stringify(params.params) : undefined,
    overrides: params.overrides ? JSON.stringify(params.overrides) : undefined,
    mode: params.mode,
    holding_days: params.holding_days,
    asset_type: params.asset_type,
    minute_fill: params.minute_fill,
    price_basis: params.price_basis,
    snapshot: params.snapshot ? JSON.stringify(params.snapshot) : undefined,
    regime_filter: params.regime_filter ? JSON.stringify(params.regime_filter) : undefined,
    hs300: params.hs300 || undefined,
    entry_filters: params.entry_filters ? JSON.stringify(params.entry_filters) : undefined,
    filter_data_version: params.filter_data_version,
    audit_future_leak: params.audit_future_leak === false ? false : undefined,
    request_id: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${id}-${Math.random().toString(36).slice(2)}`,
    force: params.force ? 1 : undefined,
  })

  if (activeQuery && activeQuery !== qs && !cancellingQueries.has(activeQuery)) void cancelQuery(activeQuery)
  activeQuery = qs

  // 存 reconnect 信息 (刷新后用) + 上报注册表 (其他设备可接回)
  saveReconnectQuery(qs)
  reportTaskRunning(TASK_KIND, { qs }, params.strategy_id)

  connectSSE(`/api/backtest/strategy/stream?${qs}`)
}

/** 停止当前回测任务 (调后端 cancel, 后端 cancel_event → 停止计算) */
export async function stopBacktest(): Promise<void> {
  if (probeAbort) {
    probeAbort.abort()
    probeAbort = null
  }
  ++taskSeq
  const qs = activeQuery
  const id = current?.id
  eventSource?.close()
  eventSource = null
  if (!qs || !current?.isPending) return
  current = { ...current, isPending: false, error: '正在取消', reconnecting: false }
  emit()
  const result = await cancelQuery(qs)
  if (!current || current.id !== id) return
  current = {
    ...current,
    error: result === 'accepted' ? '已取消' : '未确认后台任务已停止，请稍后检查',
  }
  emit()
}

/** 清除任务状态 (隐藏提示) */
export function clearBacktest(): void {
  ++taskSeq
  eventSource?.close()
  eventSource = null
  activeQuery = null
  if (probeAbort) {
    probeAbort.abort()
    probeAbort = null
  }
  current = null
  emit()
}

/** 换设备接回: 本地无键时从服务端注册表找 running 任务, 回填本地键并走原有重连。 */
async function adoptFromServer() {
  const seq = taskSeq
  const task = await fetchRunningTask(TASK_KIND)
  const qs = typeof task?.payload?.qs === 'string' ? task.payload.qs : ''
  if (!qs || seq !== taskSeq || finishedQueries.includes(qs) || cancellingQueries.has(qs) || readReconnectQuery()) return
  saveReconnectQuery(qs)
  resumeQuery(qs)
}

/** 恢复: 从 localStorage 读取 reconnect 信息, 重新连接 (刷新后调用);
 *  本地无键时异步尝试从服务端注册表接回 (换设备场景)。 */
export function tryReconnect(): boolean {
  if (current?.isPending) return true
  const qs = readReconnectQuery()
  if (!qs) {
    void adoptFromServer()
    return false
  }
  return !cancellingQueries.has(qs) && resumeQuery(qs)
}

function resumeQuery(qs: string) {
  activeQuery = qs
  const id = ++taskSeq
  let snapshotId: string | undefined
  const snapshot = new URLSearchParams(qs).get('snapshot')
  if (snapshot) {
    try {
      snapshotId = (JSON.parse(snapshot) as DailySnapshotRef | null)?.snapshot_id
    } catch { /* 服务端会返回快照标识无效 */ }
  }
  current = { id, snapshotId, isPending: true, result: null, progress: null, error: null, reconnecting: false }
  emit()
  connectSSE(`/api/backtest/strategy/stream?${qs}`)
  return true
}

/** React hook: 读取当前全局回测任务状态 */
export function useBacktestTask(): BacktestTask | null {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot)
}
