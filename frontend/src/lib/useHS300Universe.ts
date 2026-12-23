import { useEffect, useMemo } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import { QK } from './queryKeys'

/** 官方当前成分 6 小时内不重复拉取; 手动刷新可强制打官方接口。 */
const HS300_STALE_MS = 6 * 60 * 60 * 1000

const MAX_CLOCK_SKEW_MS = 5 * 60 * 1000

function expiresAt(fetchedAt?: string, now = Date.now()) {
  if (!fetchedAt || !/(Z|[+-]\d{2}:\d{2})$/.test(fetchedAt)) return 0
  const stamp = Date.parse(fetchedAt)
  if (!Number.isFinite(stamp) || stamp > now + MAX_CLOCK_SKEW_MS) return 0
  return Math.min(stamp, now) + HS300_STALE_MS
}

async function loadMembers(refresh = false) {
  const data = await (refresh ? api.hs300Current(true) : api.hs300Current())
  if (expiresAt(data.fetched_at) <= Date.now()) throw new Error('沪深300 成分抓取时间无效或已过期，请刷新名单')
  const symbols = data.members?.map(member => member.symbol?.trim())
  if (!symbols?.length || symbols.some(symbol => !symbol) || data.count !== symbols.length || new Set(symbols).size !== symbols.length) {
    throw new Error('沪深300 成分名单为空、重复或不完整，请刷新名单')
  }
  return data
}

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
    queryFn: () => loadMembers(),
    // React Query 从 dataUpdatedAt 起计时，服务端缓存可能只剩几秒有效期。
    staleTime: ({ state }) => state.status === 'success'
      ? Math.max(0, expiresAt(state.data?.fetched_at, state.dataUpdatedAt) - state.dataUpdatedAt) : 0,
    retry: false,
  })

  const { refetch, isSuccess, isFetching, isStale } = query
  useEffect(() => {
    // 订阅 React Query 的过期时刻。多个页面复用在途请求，失败后等待用户重试。
    if (isSuccess && isStale && !isFetching) void refetch({ cancelRefetch: false })
  }, [isSuccess, isStale, isFetching, refetch])

  const refresh = useMutation({
    mutationFn: async () => {
      // 与所有调用页面共享成功和失败状态，避免先前的普通请求覆盖强制刷新结果。
      await queryClient.cancelQueries({ queryKey: QK.hs300Current, exact: true })
      return queryClient.fetchQuery({
        queryKey: QK.hs300Current, queryFn: () => loadMembers(true), staleTime: 0, retry: false,
      })
    },
  })

  const data = isSuccess && !isStale ? query.data : undefined
  const symbols = useMemo(() => data?.members.map(member => member.symbol) ?? [], [data])

  return {
    members: data?.members ?? [],
    symbols,
    count: symbols.length,
    asOf: data?.as_of ?? null,
    source: data?.source ?? null,
    fetchedAt: data?.fetched_at ?? null,
    isLoading: !data && (isFetching || isSuccess),
    error: query.error,
    refresh: () => refresh.mutate(),
    isRefreshing: refresh.isPending,
  }
}
