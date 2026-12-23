import { useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw, Download, Lock, Loader2, X, Search, FileText, Database, Clock, Hourglass, Lightbulb, ExternalLink, ChartPie } from 'lucide-react'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/EmptyState'
import { useCapabilities, useCapabilityMatrix } from '@/lib/useSharedQueries'
import { routeCapUsable } from '@/lib/capability-labels'
import { financialSyncView, useFinancialStatus, useFinancialSync } from '@/lib/useFinancials'
import { FinancialStatusError } from '@/components/data/FinancialSyncPanel'
import { StockFinancialSearch } from '@/components/financials/StockFinancialSearch'
import { StockFinancialDetail } from '@/components/financials/StockFinancialDetail'
import { ReportHistoryPanel } from '@/components/financials/ReportHistoryPanel'
import { LastStockChip } from '@/components/LastStockChip'
import { useLastStock } from '@/lib/useLastStock'
import { fmtBigNum } from '@/lib/format'

const HEADER = {
  title: '财务概况',
  subtitle: '利润表 / 资负表 / 现金流 / 关键指标 / 股本 / AI分析',
  className: 'gap-2 pl-16 md:pl-5',
}

const TABLE_ICON: Record<string, typeof FileText> = {
  metrics: Database,
  income: FileText,
  balance_sheet: FileText,
  cash_flow: FileText,
  shares: ChartPie,
}

export function Financials() {
  const { data: caps } = useCapabilities()
  const { data: matrix } = useCapabilityMatrix()
  const { data: status, isLoading, isError, refetch } = useFinancialStatus()
  // 路由感知门控: 生效源当前能否提供财务数据 (含插件/自定义源);
  // 矩阵未加载时回退 TickFlow 套餐视角 + 后端可用状态
  const hasFinancial = routeCapUsable(matrix, 'financial')
    ?? (caps?.capabilities?.['financial'] != null || status?.available === true)
  const syncMut = useFinancialSync()
  const { tables, progress } = financialSyncView(status, isError)
  const busy = !!status?.syncing || syncMut.isPending || isError
  const notice = isError && <FinancialStatusError onRetry={() => void refetch()} />
  // 选中的个股(模糊搜索结果);null 时显示搜索引导
  const [selected, setSelected] = useState<{ symbol: string; name: string } | null>(null)
  const { last: lastStock, remember: rememberStock } = useLastStock('financials')
  const pick = (symbol: string, name: string) => {
    setSelected({ symbol, name })
    rememberStock(symbol, name)
  }

  if (!status?.available && notice) {
    return <><PageHeader {...HEADER} /><div className="p-5">{notice}</div></>
  }

  if (!hasFinancial && !isLoading) {
    return (
      <>
        <PageHeader {...HEADER} />
        <div className="px-8 py-10">
          <div className="mx-auto max-w-md rounded-card border border-warning/30 bg-warning/[0.04] p-8 text-center">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-warning/10">
              <Lock className="h-6 w-6 text-warning" />
            </div>
            <h3 className="mt-4 text-[16px] leading-6 font-semibold text-foreground">财务数据不可用</h3>
            <p className="mt-2 text-xs leading-relaxed text-secondary">
              当前数据源未提供财务数据。配置提供财务数据的数据源后,此页自动显示财务数据面板。
            </p>
            <Link
              to="/settings?tab=data-sources"
              className="mt-4 inline-flex items-center gap-1.5 rounded-btn bg-accent/90 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent transition-colors"
            >
              前往数据源配置
            </Link>
            {/* 当前财务数据源(TickFlow)需付费,后续将接入免费数据源;期间欢迎在 issues 推荐免费源 */}
            <div className="mt-5 rounded-btn border border-accent/25 bg-accent/[0.05] px-3.5 py-3 text-left">
              <div className="flex items-center gap-1.5 text-xs font-medium text-accent">
                <Lightbulb className="h-3.5 w-3.5 shrink-0" />
                关于数据源
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-secondary">
                当前财务数据源需付费,后续会接入免费数据源。如你常用某个免费财务数据源,欢迎在 Issues 中多多推荐哈 ~
              </p>
              <a
                href="https://github.com/shy3130/tickflow-stock-panel/issues"
                target="_blank"
                rel="noreferrer"
                className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-accent hover:underline"
              >
                前往 Issues 推荐
                <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          </div>
        </div>
      </>
    )
  }

  const available = status?.available ?? false

  return (
    <>
      <PageHeader
        {...HEADER}
        right={
          <div className="flex shrink-0 items-center gap-2">
            {lastStock && (
              <div className="hidden sm:flex"><LastStockChip stock={lastStock} onSelect={pick} /></div>
            )}
            <button
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap px-3 py-1.5 rounded-btn bg-gradient-to-r from-accent/25 to-accent/10 border border-accent/30 text-accent text-xs font-medium hover:from-accent/35 hover:to-accent/20 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
              onClick={() => syncMut.mutate('all')}
              disabled={busy || isLoading}
              title="同步全部财务表"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              全部同步
            </button>
          </div>
        }
      />

      <div className="px-3 sm:px-8 py-6 space-y-6 max-w-7xl">
        {notice}
        {progress && (
          <div role="status" className="rounded-card border border-accent/30 bg-accent/[0.06] px-3 py-2 text-xs text-accent">
            {progress}
          </div>
        )}

        {!isLoading && available && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-3">
            {tables.map(({ key, label, info, running, waiting, error, message, updated, attempted }) => {
              const TIcon = TABLE_ICON[key]
              const hasData = (info?.rows ?? 0) > 0
              return (
                <div
                  key={key}
                  className={`min-w-0 rounded-card border p-3.5 transition-colors flex flex-col ${
                    running
                      ? 'border-accent/40 bg-accent/[0.04]'
                      : waiting
                        ? 'border-border/50 bg-elevated/15'
                        : hasData
                          ? 'border-border bg-surface'
                          : 'border-dashed border-border/60 bg-elevated/20'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-1.5">
                      {waiting ? (
                        <Hourglass className="h-3.5 w-3.5 text-muted" />
                      ) : (
                        <TIcon className={`h-3.5 w-3.5 ${hasData ? 'text-accent' : 'text-muted'}`} />
                      )}
                      <span className="text-xs font-medium text-foreground">{label}</span>
                    </div>
                    <button
                      className="-m-2 p-2 text-muted hover:text-accent transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                      onClick={() => syncMut.mutate(key)}
                      disabled={busy}
                      title={`仅更新${label}`}
                      aria-label={`仅更新${label}`}
                    >
                      {running
                        ? <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" />
                        : <Download className="h-3.5 w-3.5" />}
                    </button>
                  </div>
                  {info?.read_error ? <div className="my-2 text-xs text-muted">行数未知</div> : (
                    <div className="my-2 flex flex-wrap items-baseline gap-x-3 sm:block">
                      <div className="text-xl font-semibold tabular-nums text-foreground">
                        {fmtBigNum(info?.rows ?? 0)}
                        <span className="text-[10px] text-muted ml-1 font-normal">行</span>
                      </div>
                      <div className="text-[11px] text-muted">{fmtBigNum(info?.symbols ?? 0)} 只标的</div>
                    </div>
                  )}
                  {message && (
                    <div role={error ? 'alert' : undefined} className={`mb-2 break-words text-xs ${error ? 'text-red-500' : 'text-secondary'}`}>
                      {message}
                    </div>
                  )}
                  <div className="mt-auto flex items-start gap-1 border-t border-border/40 pt-2 text-[10px] tabular-nums text-muted">
                    <Clock className="mt-0.5 h-2.5 w-2.5 shrink-0" />
                    <div className="flex flex-wrap gap-x-3">
                      <span>{updated ? `最近更新 ${updated}` : '尚未更新'}</span>
                      {attempted && <span>最近尝试 {attempted}</span>}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {isLoading ? (
          <div className="flex items-center justify-center py-16">
            <Loader2 className="h-5 w-5 animate-spin text-muted" />
          </div>
        ) : !available ? (
          <div className="rounded-card border border-dashed border-border bg-surface px-6 py-14 text-center">
            <Database className="mx-auto h-8 w-8 text-muted" />
            <div className="mt-3 text-sm text-secondary">暂无财务数据</div>
            <div className="mt-1 text-xs text-muted">点击右上角"全部同步"从当前数据源拉取</div>
          </div>
        ) : (
          <>
            {/* 个股搜索区 */}
            <div>
              {lastStock && (
                <div className="mb-3 flex justify-end sm:hidden"><LastStockChip stock={lastStock} onSelect={pick} /></div>
              )}
              {selected ? (
                // 已选个股:紧凑搜索条 + 清除按钮(便于换股)
                <div className="flex items-center gap-3">
                  <div className="flex-1 max-w-xl">
                    <StockFinancialSearch onSelect={pick} />
                  </div>
                  <button
                    onClick={() => setSelected(null)}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs text-secondary hover:text-foreground rounded-btn border border-border hover:bg-elevated transition-colors shrink-0"
                    title="清除选择"
                  >
                    <X className="h-3.5 w-3.5" />
                    清除
                  </button>
                </div>
              ) : (
                // 未选个股:醒目居中引导
                <div className="flex flex-col items-center gap-3 py-8">
                  <div className="flex items-center gap-2 text-sm text-secondary">
                    <Search className="h-4 w-4 text-accent" />
                    <span>搜索个股查看详细财务数据</span>
                  </div>
                  <div className="w-full max-w-xl">
                    <StockFinancialSearch onSelect={pick} />
                  </div>
                  <div className="text-[11px] text-muted">支持股票代码或名称模糊匹配，如 600000 / 浦发</div>
                </div>
              )}
            </div>

            {/* 个股详情 / 空引导 */}
            <div className="pb-4">
              {selected ? (
                <StockFinancialDetail key={selected.symbol} symbol={selected.symbol} name={selected.name} />
              ) : (
                <EmptyState
                  icon={Search}
                  title="未选择股票"
                  hint="在上方搜索框输入股票代码或名称，选择后即可查看该股的核心指标、财务报表与股本历史。"
                />
              )}
            </div>

            {/* AI 历史分析报告 */}
            {available && <ReportHistoryPanel />}
          </>
        )}
      </div>
    </>
  )
}
