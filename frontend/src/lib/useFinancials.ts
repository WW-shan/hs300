import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { api, type FinancialStatus } from '@/lib/api'
import { QK } from '@/lib/queryKeys'
import { toast } from '@/components/Toast'

export const FINANCIAL_QK = {
  status: ['financials', 'status'],
  metrics: (symbol?: string) => ['financials', 'metrics', symbol],
  income: (symbol?: string) => ['financials', 'income', symbol],
  balanceSheet: (symbol?: string) => ['financials', 'balance-sheet', symbol],
  cashFlow: (symbol?: string) => ['financials', 'cash-flow', symbol],
  shares: (symbol?: string) => ['financials', 'shares', symbol],
}

// 展示顺序与后端 FINANCIAL_TABLES 一致。查询键按 API 路径命名，表名则使用下划线。
const FINANCIAL_TABLES = [
  { key: 'metrics', label: '核心指标', query: FINANCIAL_QK.metrics },
  { key: 'income', label: '利润表', query: FINANCIAL_QK.income },
  { key: 'balance_sheet', label: '资产负债表', query: FINANCIAL_QK.balanceSheet },
  { key: 'cash_flow', label: '现金流量表', query: FINANCIAL_QK.cashFlow },
  { key: 'shares', label: '股本表', query: FINANCIAL_QK.shares },
] as const

function formatSyncTime(value?: string) {
  if (!value) return null
  return new Date(value).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  })
}

/** 计数只看本轮目标表。失败与无变更也是终态，历史结果仍可在各表下查看。 */
export function financialSyncView(status?: FinancialStatus, statusError = false) {
  const tables = FINANCIAL_TABLES.map(({ key, label }) => {
    const result = status?.sync_results?.[key]
    const active = !statusError && status?.syncing && (status.sync_targets?.includes(key) ?? true)
    const running = active && result === 'running'
    const waiting = active && result === 'pending'
    const counts = status?.sync_counts?.[key]
    const error = status?.tables[key]?.read_error || status?.sync_errors?.[key] || (result === 'failed' ? '同步失败' : null)
    let message = error
    if (!error) {
      if (waiting) message = '等待同步'
      if (result === 'empty') message = '数据源未返回记录'
      if (result === 'unchanged') message = '无变化'
      if (result === 'success') message = counts
        ? `新增 ${counts.added} 行 · 修订 ${counts.revised} 行`
        : '同步成功'
    }
    const updated = formatSyncTime(status?.last_sync?.[key])
    const attempted = formatSyncTime(status?.last_attempt?.[key])
    return {
      key, label, info: status?.tables[key], running, waiting, error, message,
      done: result === 'success' || result === 'unchanged' || result === 'empty' || result === 'failed',
      updated, attempted: result === 'success' && attempted === updated ? null : attempted,
    }
  })
  let progress = ''
  if (!statusError && status?.syncing) {
    const targets = tables.filter(table => status.sync_targets?.includes(table.key))
    const current = tables.find(table => table.running)
    const count = targets.length ? `已处理 ${targets.filter(table => table.done).length}/${targets.length} 张表` : ''
    progress = [count, current && `正在同步${current.label}`].filter(Boolean).join(' · ') || '正在同步财务数据'
  }
  return { tables, progress }
}

export function useFinancialStatus() {
  const client = useQueryClient()
  return useQuery({
    queryKey: FINANCIAL_QK.status,
    queryFn: async ({ signal }) => {
      const status = await api.financialStatus()
      const previous = client.getQueryData<FinancialStatus>(FINANCIAL_QK.status)
      if (previous && !signal.aborted) {
        // 同步提交只代表入队。服务端记录写入后再刷新对应个股，包括两次轮询间完成的任务。
        const changed = FINANCIAL_TABLES.filter(({ key }) => {
          const updated = status.last_sync?.[key]
          // 股本发布后重算可能失败，行数已变化但上次成功时间仍会保留。
          const current = status.tables[key]
          const old = previous.tables[key]
          return (updated && updated !== previous.last_sync?.[key]) || current?.rows !== old?.rows
            || current?.symbols !== old?.symbols || current?.read_error !== old?.read_error
        })
        if (changed.length) {
          const keys = [...changed.map(({ query }) => query().slice(0, 2)), QK.dataStatus]
          await Promise.all(keys.map(async queryKey => {
            // invalidate 会复用尚未返回的首次请求，先取消，避免旧数据晚到覆盖新值。
            await client.cancelQueries({ queryKey })
            // 旧请求已经取消。即使状态轮询中途结束，也要让仍在看的详情重新取数。
            void client.invalidateQueries({ queryKey })
          }))
        }
      }
      return status
    },
    refetchOnMount: 'always',
    refetchInterval: ({ state }) => {
      // 提交后的第一轮查询也可能失败，此时缓存仍是空闲，需继续向服务端确认。
      if (state.status === 'error' && state.data) return 10_000
      return state.data?.syncing ? 3_000 : false
    },
  })
}

export function financialMetricsQueryOptions(symbol?: string) {
  return {
    queryKey: FINANCIAL_QK.metrics(symbol),
    queryFn: ({ meta }: { meta?: Record<string, unknown> } = {}) => api.financialMetrics(symbol, meta?.quiet === true),
    staleTime: 300_000,
  }
}

export function useFinancialMetrics(symbol?: string) {
  return useQuery({ ...financialMetricsQueryOptions(symbol), enabled: !!symbol })
}

export function useFinancialIncome(symbol?: string) {
  return useQuery({
    queryKey: FINANCIAL_QK.income(symbol),
    queryFn: () => api.financialIncome(symbol),
    enabled: !!symbol,
    staleTime: 300_000,
  })
}

export function useFinancialBalanceSheet(symbol?: string) {
  return useQuery({
    queryKey: FINANCIAL_QK.balanceSheet(symbol),
    queryFn: () => api.financialBalanceSheet(symbol),
    enabled: !!symbol,
    staleTime: 300_000,
  })
}

export function useFinancialCashFlow(symbol?: string) {
  return useQuery({
    queryKey: FINANCIAL_QK.cashFlow(symbol),
    queryFn: () => api.financialCashFlow(symbol),
    enabled: !!symbol,
    staleTime: 300_000,
  })
}

export function useFinancialShares(symbol?: string) {
  return useQuery({
    queryKey: FINANCIAL_QK.shares(symbol),
    queryFn: () => api.financialShares(symbol),
    enabled: !!symbol,
    staleTime: 300_000,
  })
}

export function useFinancialSync() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (table: string) => api.financialSync(table),
    onSuccess: ({ synced }) => {
      if (!synced?.started) {
        if (synced?.reason === 'already running') {
          toast('财务数据正在同步，请稍候', 'success')
        } else if (synced?.reason === 'no FINANCIAL capability') {
          toast('财务数据能力未就绪，请检查数据源设置或刷新页面后重试', 'error')
        } else {
          toast(synced?.reason ? `同步未能开始，${synced.reason}` : '同步未能开始', 'error')
        }
      }
    },
    // 请求未收到响应时后台也可能已启动。等待状态确认后再释放提交按钮。
    onSettled: () => client.invalidateQueries({ queryKey: FINANCIAL_QK.status, exact: true }),
  })
}
