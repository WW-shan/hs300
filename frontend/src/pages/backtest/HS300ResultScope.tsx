/** 仅使用该次运行记录，避免把表单或刷新后的名单误标成历史结果的股票池。 */
export function HS300ResultScope({ result, windows = false }: {
  result?: {
    config?: Record<string, unknown>
    resolved_symbols?: string[] | null
    error?: string | null
  } | null
  windows?: boolean
}) {
  if (!result || result.error || result.config?.asset_type === 'etf') return null
  const count = result.resolved_symbols?.length
  if (count == null && !result.config?.hs300 && result.config?.hs300_scope !== 'current_official') return null
  return (
    <div className="text-xs text-secondary">
      本次按沪深300当前成分筛选{count != null && <>，股票池共 {count} 只</>}。
      {windows && '各窗口共用同一份名单。'}历史回测存在幸存者偏差。
    </div>
  )
}
