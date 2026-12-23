/**
 * 财务数据 · 手动拉取面板 (数据页「财务数据」画像卡的弹窗内容)。
 *
 * 财务有独立的 FinancialScheduler, 不在盘后管道里 —— 数据页顶部的「立即同步」
 * 不含财务, 此前想拉财务只能去财务分析页。本面板把那张页面的 5 张表状态与
 * 单表拉取按钮搬进画像卡, 让「数据从哪来 / 拉没拉」与其它数据集一致。
 *
 * 5 张表是 financial 这一个能力下的子表 (同一个 Key 提供、同一个门禁), 故此处
 * 按子项罗列而非拆成独立能力 —— 与设置页能力路由矩阵的粒度保持一致。
 */
import { Loader2, Download, Table2 } from 'lucide-react'
import { financialSyncView, useFinancialStatus, useFinancialSync } from '@/lib/useFinancials'
import { fmtBigNum } from '@/lib/format'

export function FinancialStatusError({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-warning">
      无法确认财务同步状态
      <button onClick={onRetry} className="text-accent underline underline-offset-2">重新读取</button>
    </div>
  )
}

export function FinancialSyncPanel() {
  const { data: status, isLoading, isError, refetch } = useFinancialStatus()
  const syncMut = useFinancialSync()
  const { tables, progress } = financialSyncView(status, isError)
  const busy = !!status?.syncing || syncMut.isPending || isError
  const notice = isError && <FinancialStatusError onRetry={() => void refetch()} />

  if (isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 py-10 text-xs text-muted">
        <Loader2 className="h-4 w-4 animate-spin" /> 读取财务数据状态…
      </div>
    )
  }

  if (!status?.available) {
    if (notice) return notice
    return (
      <div className="rounded-card border border-dashed border-border bg-base/30 px-4 py-6 text-center">
        <Table2 className="mx-auto h-6 w-6 text-muted" />
        <div className="mt-2 text-xs text-secondary">当前数据源不提供财务数据</div>
        <div className="mt-1 text-[11px] text-muted">在 设置 → 数据源 配置提供财务数据的数据源后可用</div>
      </div>
    )
  }

  return (
    <div className="space-y-3">
      <div className="text-[11px] leading-relaxed text-muted">
        财务数据需单独同步，可更新全部 5 张表，也可点击表格右侧按钮更新单表。
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {notice}
        {progress && <span role="status" className="text-xs text-accent">{progress}</span>}
        <button
          onClick={() => syncMut.mutate('all')}
          disabled={busy}
          className="ml-auto inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-btn border border-accent/30 bg-gradient-to-r from-accent/25 to-accent/10 px-3 text-xs font-medium text-accent transition-colors hover:from-accent/35 hover:to-accent/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Download className="h-3.5 w-3.5" />
          全部同步
        </button>
      </div>

      <div className="divide-y divide-border/50 rounded-card border border-border bg-base/20">
        {tables.map(({ key, label, info, running, message, error, updated, attempted }) => (
          <div key={key} className="flex items-center gap-2 px-3 py-2">
            <div className="min-w-0 flex-1 space-y-0.5">
              <div className="flex flex-wrap items-baseline gap-x-3">
                <span className="text-xs font-medium text-foreground">{label}</span>
                <span className="text-[11px] tabular-nums text-secondary">
                  {info?.read_error ? '行数未知' : info?.rows ? `${fmtBigNum(info.rows)} 行 · ${fmtBigNum(info.symbols)} 只标的` : '尚无数据'}
                </span>
              </div>
              {message && (
                <div role={error ? 'alert' : undefined} className={`break-words text-xs ${error ? 'text-red-500' : 'text-secondary'}`}>
                  {message}
                </div>
              )}
              <div className="flex flex-wrap gap-x-3 text-[10px] tabular-nums text-muted">
                <span>{updated ? `最近更新 ${updated}` : '尚未更新'}</span>
                {attempted && <span>最近尝试 {attempted}</span>}
              </div>
            </div>
            <button
              onClick={() => syncMut.mutate(key)}
              disabled={busy}
              title={`仅更新${label}`}
              aria-label={`仅更新${label}`}
              className="shrink-0 rounded-btn p-2 text-muted transition-colors hover:bg-elevated hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {running
                ? <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
                : <Download className="h-3.5 w-3.5" />}
            </button>
          </div>
        ))}
      </div>
    </div>
  )
}
