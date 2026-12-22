import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import { QK } from './queryKeys'

/** 官方当前成分 6 小时内不重复拉取; 手动刷新可强制打官方接口。 */
const HS300_STALE_MS = 6 * 60 * 60 * 1000

const HS300_STRATEGY_ID_RE = /^(?:hs300_|paper_ready_hs300_|ai_hs300_)/i
const HS300_NEGATIVE_TAG_RE = /(?:非|排除|不含|剔除|以外)\s*(?:沪深\s*300|hs\s*300)|(?:沪深\s*300|hs\s*300)\s*以外|no[_-\s]*hs300/i

/**
 * 判断策略是否为沪深300专属策略 (ID 前缀、hs300_core 分组或显式 HS300/沪深300 标签)。
 * 标签匹配显式排除 "no_hs300"、"非沪深300"、"排除沪深300" 等反向字样。
 */
export function isHs300Strategy(detail: {
  id?: string | null
  tags?: readonly string[] | null
  library?: { group?: string | null } | null
} | null | undefined): boolean {
  if (!detail) return false
  if (detail.id && HS300_STRATEGY_ID_RE.test(detail.id)) return true
  if (detail.library?.group === 'hs300_core') return true
  return (detail.tags ?? []).some(tag => {
    const normalized = String(tag).trim()
    if (!normalized || HS300_NEGATIVE_TAG_RE.test(normalized)) return false
    return normalized.toUpperCase() === 'HS300' || normalized.includes('沪深300')
  })
}

/**
 * 判断因子是否为沪深300专属研究/扩展因子 (alt_hs300 扩展列或 HS300核心研究 分组)。
 */
export function isHs300Factor(
  factorId: string | null | undefined,
  col?: { id?: string; group?: string | null } | null,
): boolean {
  if (!factorId) return false
  if (factorId.startsWith('ext_alt_hs300_')) return true
  return col?.group === 'HS300核心研究'
}

/**
 * HS300 动态筛选器 — 只读官方当前成分, 不读任何月度快照归档。
 *
 * 返回的 count/symbols 是当前官方名单; 页面只负责开关与展示, 具体过滤由后端
 * 按同一份名单完成 (回测/因子用 symbols 作为数据加载边界, 选股用 pool 过滤)。
 * 行情数据同步不在本 hook 内: 日K由系统管线统一同步全市场, 名单与数据解耦。
 */
export function useHS300Current() {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: QK.hs300Current,
    queryFn: () => api.hs300Current(),
    staleTime: HS300_STALE_MS,
    retry: false,
  })

  const refresh = useMutation({
    mutationFn: () => api.hs300Current(true),
    onSuccess: data => {
      queryClient.setQueryData(QK.hs300Current, data)
    },
  })

  const members = query.data?.members ?? []

  return {
    members,
    symbols: members.map(member => member.symbol),
    count: query.data?.count ?? members.length,
    asOf: query.data?.as_of ?? null,
    source: query.data?.source ?? null,
    fetchedAt: query.data?.fetched_at ?? null,
    isLoading: query.isLoading,
    error: (query.error ?? refresh.error ?? null) as Error | null,
    refresh: () => refresh.mutate(),
    isRefreshing: refresh.isPending,
  }
}
