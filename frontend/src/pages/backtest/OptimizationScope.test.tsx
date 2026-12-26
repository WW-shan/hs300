// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { DAILY_DATA_QUERY_PREFIXES, QK } from '@/lib/queryKeys'
import { api } from '@/lib/api'
import { applyStrategyParams } from '@/lib/strategyOverrides'
import { clearRobust, startRobust, stopRobust } from '@/lib/robustTask'
import { clearWalkForward, startWalkForward, stopWalkForward } from '@/lib/walkforwardTask'
import { StrategyOptimizer } from './StrategyOptimizer'
import { StrategyWalkForward } from './StrategyWalkForward'

const offline = vi.hoisted(() => ({ value: false }))
const patchConfig = vi.hoisted(() => vi.fn())
vi.mock('@/lib/taskRegistry', () => ({
  fetchRunningTask: async () => null, reportTaskRunning: vi.fn(), reportTaskFinished: vi.fn(),
}))
vi.mock('@/lib/api', () => ({ api: {
  strategyList: vi.fn(async () => ({ strategies: ['hs300_rank', 'ma_cross'].map(id => ({
    id, name: id, limit: 15, execution_backend: 'matrix_native', asset_types: ['stock'],
    params: [
      { id: 'k', label: '前几名', type: 'int', min: 1, max: 20, default: 1 },
      { id: 'h', label: '阈值', type: 'float', min: 0, max: 1, default: 0.1 },
    ],
    params_defaults: { k: 1, h: 4 }, entry_signals: [], exit_signals: [],
  })) })),
  // 任务运行期间用户在策略页改了未扫描参数 h，应用前应读取最新配置。
  strategyGet: async (id: string) => ({
    id, name: '我的策略', display_limit: 7, params_defaults: { k: 1, h: 6 },
    params: [{ id: 'k', default: 1 }, { id: 'h', default: 3 }], entry_signals: [], exit_signals: [],
  }),
  strategyPatchConfig: patchConfig,
  strategySaveConfig: async () => ({ ok: true }),
  hs300Current: async () => {
    if (offline.value) throw new Error('无法获取名单')
    return { count: 1, members: [{ symbol: '600001.SH' }], source: 'csindex', fetched_at: new Date().toISOString() }
  },
  robustOptimizePreview: vi.fn(async () => ({
    k_segments: 4, windows: [{ start: '2024-01-02', end: '2024-01-05', days: 4 }], warnings: [],
  })), walkforwardPreview: vi.fn(async () => ({ folds: [], n_folds: 1 })),
} }))
vi.mock('@/components/StrategyPicker', () => ({ StrategyPicker: ({ onChange }: { onChange: (id: string) => void }) => (
  <><button onClick={() => onChange('hs300_rank')}>专属策略</button><button onClick={() => onChange('ma_cross')}>普通策略</button></>
) }))
vi.mock('@/components/data/DailyDataHealthNotice', () => ({ DailyResultStaleNotice: () => null }))

class Stream extends EventTarget {
  constructor(readonly url: string) { super(); streams.push(this) }
  close() {}
  job(key: string) { this.dispatchEvent(new MessageEvent('job', { data: JSON.stringify({ key }) })) }
}
const streams: Stream[] = []
async function editNumber(input: HTMLInputElement, value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
    input.dispatchEvent(new Event('input', { bubbles: true }))
  })
}
let host: HTMLDivElement
let client: QueryClient
let root: Root
beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  vi.stubGlobal('EventSource', Stream)
  vi.stubGlobal('confirm', vi.fn(() => true))
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}')))
  patchConfig.mockReset().mockResolvedValue({ ok: true })
  offline.value = false
  host = document.createElement('div')
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
})
afterEach(async () => {
  vi.useRealTimers()
  await act(async () => { root.unmount(); clearRobust(); clearWalkForward() })
  client.clear()
  localStorage.clear()
  streams.length = 0
  vi.unstubAllGlobals()
})

it('原策略已删除扫描参数时拒绝将旧结果写入配置', async () => {
  const strategy = await api.strategyGet('hs300_rank')
  await expect(applyStrategyParams(strategy, { removed: 1 })).rejects.toThrow('参数')
  expect(patchConfig).not.toHaveBeenCalled()
})

for (const [name, Page, start, stop] of [
  ['稳健优化', StrategyOptimizer, startRobust, stopRobust],
  ['滚动样本外检验', StrategyWalkForward, startWalkForward, stopWalkForward],
] as const) {
  const button = (text: string) => Array.from(host.querySelectorAll('button')).find(b => b.textContent?.includes(text))!
  async function renderPage() {
    await act(async () => root.render(<QueryClientProvider client={client}><Page /></QueryClientProvider>))
    await act(async () => new Promise(resolve => setTimeout(resolve, 10)))
  }

  async function mount() {
    await renderPage()
    await act(async () => button('专属策略').click())
    const scan = Array.from(host.querySelectorAll('label')).find(l => l.textContent?.includes('前几名'))!.querySelector('input')!
    await act(async () => scan.click())
    await act(async () => new Promise(resolve => setTimeout(resolve, 5)))
    const toggle = host.querySelector<HTMLInputElement>('[data-testid="hs300-filter-checkbox"]')!
    expect(toggle?.checked).toBe(true)
    return { button, toggle, run: button('开始' + name) }
  }

  it(name + ' 预览失败时展示错误并拒绝提交', async () => {
    const preview = Page === StrategyOptimizer ? api.robustOptimizePreview : api.walkforwardPreview
    vi.mocked(preview).mockRejectedValueOnce(new Error('窗口不合法'))
    const { run } = await mount()
    expect(run.disabled).toBe(true)
    expect(host.textContent).toContain('窗口不合法')
  })

  if (Page === StrategyOptimizer) {
    it('稳健优化预览未完成时禁止提交，获得窗口后开放提交', async () => {
      const response = {
        k_segments: 4, windows: [{ start: '2024-01-02', end: '2024-01-05', days: 4 }], warnings: [],
      }
      let resolvePreview!: (value: typeof response) => void
      vi.mocked(api.robustOptimizePreview).mockImplementationOnce(
        () => new Promise(resolve => { resolvePreview = resolve }),
      )
      const { run } = await mount()

      expect(run.disabled).toBe(true)
      // React Query schedules its subscriber notification after the preview promise resolves.
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
      await act(async () => {
        resolvePreview(response)
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(run.disabled).toBe(false)
    })

    it('稳健优化预览没有验证窗时禁止提交', async () => {
      vi.mocked(api.robustOptimizePreview).mockResolvedValueOnce({ k_segments: 4, windows: [], warnings: [] })

      expect((await mount()).run.disabled).toBe(true)
    })

    it('稳健优化重新校验时禁止提交，拒绝后隐藏缓存的验证窗，恢复后可重试', async () => {
      const { run } = await mount()
      expect(run.disabled).toBe(false)
      expect(host.textContent).toContain('2024-01-02 ~ 2024-01-05')
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
      let rejectPreview!: (reason: Error) => void
      vi.mocked(api.robustOptimizePreview).mockImplementationOnce(
        () => new Promise((_, reject) => { rejectPreview = reject }),
      )
      const queryKey = QK.robustOptimizePreview(...vi.mocked(api.robustOptimizePreview).mock.lastCall!)
      const refresh = () => client.invalidateQueries({ queryKey })
      let pending!: Promise<void>
      await act(async () => {
        pending = refresh()
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(run.disabled).toBe(true)
      await act(async () => {
        rejectPreview(new Error('回测区间超限'))
        await pending
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(run.disabled).toBe(true)
      expect(host.textContent).toContain('回测区间超限')
      expect(host.textContent).not.toContain('2024-01-02 ~ 2024-01-05')
      await act(async () => {
        await refresh()
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(run.disabled).toBe(false)
      expect(host.textContent).toContain('2024-01-02 ~ 2024-01-05')
      expect(host.textContent).not.toContain('回测区间超限')
    })
  }

  if (Page === StrategyWalkForward) it('无可用折时禁止提交', async () => {
    vi.mocked(api.walkforwardPreview).mockResolvedValueOnce({ folds: [], n_folds: 0, warnings: [] })
    expect((await mount()).run.disabled).toBe(true)
  })

  async function finishWithParams() {
    const best_params = { k: 2 }
    const data = JSON.stringify(Page === StrategyOptimizer ? {
      objective: 'sortino', best_params, results: [{ rank: 1, params: best_params, segments: [] }],
      stage2: { evaluated: 1 }, k_segments: 2, n_completed: 1, n_combinations: 1, elapsed_ms: 100,
    } : {
      folds: [{ index: 0, best_params, test_start: '2026-01-01', test_end: '2026-02-02', oos_stats: { total_return: 0.08 } }],
      summary: { consistency: 1, oos_equity_curve: [] }, n_folds: 1, n_skipped: 0, elapsed_ms: 100,
    })
    await act(async () => { streams.at(-1)!.dispatchEvent(new MessageEvent('done', { data })) })
  }

  it(name + ' 重新进入页面后只更新任务策略参数，保留最新设置并刷新相关查询', async () => {
    start({ strategy_id: 'hs300_rank', objective: 'sortino', param_grid: { k: [2] }, train_days: 90, test_days: 30, step_days: 30 })
    await finishWithParams()
    await renderPage()
    const staleKeys = [
      QK.strategyList('etf'), QK.strategyDetail('hs300_rank'), QK.screenerStrategies('stock'),
      QK.screenerCachedSummary, ['screener-batch', 'stock'],
    ]
    for (const key of staleKeys) client.setQueryData(key, { previous: true })
    await act(async () => button('应用').click())
    expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('hs300_rank'))
    expect(patchConfig).toHaveBeenCalledExactlyOnceWith('hs300_rank', { params: { k: 2, h: 6 } })
    for (const key of staleKeys) expect(client.getQueryState(key)?.isInvalidated).toBe(true)
    expect(client.getQueryData(QK.strategyList('stock', '1d'))).toHaveProperty('strategies')
    await act(async () => button('专属策略').click())
    expect(button('应用')?.disabled).toBe(false)
  })

  it(name + ' 任务标识与表单不同时使用任务来源，忽略当前选中的策略', async () => {
    await mount()
    await act(async () => start({ strategy_id: 'ma_cross', objective: 'sortino', param_grid: { k: [2] }, train_days: 90, test_days: 30, step_days: 30 }))
    await finishWithParams()
    await act(async () => button('应用').click())
    expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('ma_cross'))
    expect(patchConfig).toHaveBeenCalledExactlyOnceWith('ma_cross', { params: { k: 2, h: 6 } })
  })

  it(name + ' 重连后原策略已移除时禁止写入并给出原因', async () => {
    const kind = Page === StrategyOptimizer ? 'robust_optimizer' : 'walkforward'
    localStorage.setItem(kind + '_reconnect', 'strategy_id=deleted')
    await renderPage()
    await finishWithParams()
    expect(button('应用').disabled).toBe(true)
    expect(host.textContent).toContain('原策略不可用')
    expect(host.textContent).toContain('deleted')
    expect(patchConfig).not.toHaveBeenCalled()
  })

  it(name + ' 扫描仅统计不超过上限的候选值，密集整数网格按舍入后去重计数', async () => {
    const { run } = await mount()
    const step = host.querySelector<HTMLInputElement>('input[placeholder=step]')!
    await editNumber(step, '7')
    expect(host.textContent).toContain('共 3 组参数组合') // 1, 8, 15
    expect(run.disabled).toBe(false)
    await editNumber(step, '0.0001')
    expect(host.textContent).toContain('共 20 组参数组合')
    expect(run.disabled).toBe(false)
    await editNumber(host.querySelector<HTMLInputElement>('input[placeholder=min]')!, '1.5')
    await editNumber(step, '1')
    expect(host.textContent).toContain('共 10 组参数组合') // .5 就近舍入到偶数
    expect(run.disabled).toBe(false)
  })

  it(name + ' 清空范围不可提交，浮点区间保留可达端点', async () => {
    const { run } = await mount()
    const toggle = (text: string) => Array.from(host.querySelectorAll('label')).find(l => l.textContent?.includes(text))!.querySelector('input')!
    await act(async () => { toggle('前几名').click(); toggle('阈值').click() })
    const min = host.querySelector<HTMLInputElement>('input[placeholder=min]')!
    await editNumber(min, '')
    expect(run.disabled).toBe(true)
    await editNumber(min, '0.1')
    await editNumber(host.querySelector<HTMLInputElement>('input[placeholder=max]')!, '0.3')
    await editNumber(host.querySelector<HTMLInputElement>('input[placeholder=step]')!, '0.1')
    expect(host.textContent).toContain('共 3 组参数组合')
    expect(run.disabled).toBe(false)
    await editNumber(host.querySelector<HTMLInputElement>('input[placeholder=step]')!, '0.12')
    expect(host.textContent).toContain('共 2 组参数组合')
    expect(run.disabled).toBe(false)
  })

  it(name + ' 交易数或窗口天数只接受有效整数', async () => {
    const { run } = await mount()
    const fields = host.querySelectorAll<HTMLInputElement>('input[type=number]:not([placeholder])')
    expect(fields).toHaveLength(Page === StrategyOptimizer ? 1 : 3)
    for (const input of fields) {
      for (const value of ['1.5', '', '-1']) {
        await editNumber(input, value)
        expect(run.disabled).toBe(true)
      }
      await editNumber(input, '0')
      expect(run.disabled).toBe(Page === StrategyWalkForward)
      await editNumber(input, '30')
      await act(async () => new Promise(resolve => setTimeout(resolve, 5)))
      expect(run.disabled).toBe(false)
    }
  })

  it(name + ' 在服务端按当前成分运行，切到普通策略重置范围', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2024-02-28T16:30:00Z'))
    const { button, toggle, run } = await mount()
    await act(async () => run.click())
    const qs = new URL(streams[0].url, 'http://localhost').searchParams
    expect(api.strategyList).toHaveBeenCalledWith('stock', '1d')
    expect(qs.get('stamp_tax_pct')).toBe('0.001')
    expect(qs.get('max_positions')).toBe('15')
    expect(qs.get('end')).toBe('2024-02-29')
    expect(qs.get('start')).toBe(name === '稳健优化' ? '2023-02-28' : '2021-02-28')
    expect(qs.get('hs300')).toBe('true')
    expect(qs.has('symbols')).toBe(false)
    expect(toggle.disabled).toBe(true)
    await act(async () => { streams[0].job('previous'); button('普通策略').click() })
    expect(toggle.checked).toBe(false)
  })

  it(name + ' 名单获取失败不能静默扩大到全市场，允许主动取消筛选', async () => {
    offline.value = true
    const { toggle, run } = await mount()
    expect(run.disabled).toBe(true)
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await act(async () => toggle.click())
    await act(async () => { await vi.advanceTimersByTimeAsync(0) })
    if (Page === StrategyWalkForward) {
      expect(vi.mocked(api.walkforwardPreview).mock.lastCall?.[5]).toBe(false)
    }
    expect(run.disabled).toBe(false)
    await act(async () => run.click())
    expect(new URL(streams[0].url, 'http://localhost').searchParams.get('hs300')).not.toBe('true')
    await act(async () => { streams[0].job('key'); stop() })
  })

  it(name + ' 的晚到任务标识不能替换下一次请求的取消目标', () => {
    const params = { strategy_id: 's', objective: 'sortino', param_grid: { k: [1] }, train_days: 90, test_days: 30, step_days: 30 }
    start(params)
    streams[0].job('first')
    stop()
    start(params)
    streams[1].job('second')
    streams[0].job('late')
    stop()
    const bodies = vi.mocked(fetch).mock.calls.map(([, init]) => JSON.parse(String(init?.body)))
    expect(bodies).toEqual([{ job_key: 'first' }, { job_key: 'second' }])
  })

  if (Page === StrategyWalkForward) {
    it('训练、测试和步进按交易日提交，日K修订后重新校验窗口', async () => {
      const { run } = await mount()
      expect(run.disabled).toBe(false)
      const labels = Array.from(host.querySelectorAll('label')).map(label => label.textContent)
      expect(labels).toEqual(expect.arrayContaining(['训练(交易日)', '测试(交易日)', '步进(交易日)']))
      expect(vi.mocked(api.walkforwardPreview).mock.lastCall?.[5]).toBe(true)
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
      vi.mocked(api.walkforwardPreview).mockRejectedValueOnce(new Error('本地日K缺少交易日'))
      await act(async () => {
        await client.invalidateQueries({ predicate: q => DAILY_DATA_QUERY_PREFIXES.has(String(q.queryKey[0])) })
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(run.disabled).toBe(true)
      expect(host.textContent).toContain('本地日K缺少交易日')
    })

    it('收益区间重叠时显示原因及各折收益，正常复跑恢复复利和曲线', async () => {
      const { run } = await mount()
      const warning = '第 1 折与第 2 折的实际收益区间重叠，无法拼接复利。'
      const finish = async (overlap: boolean) => {
        await act(async () => run.click())
        const folds = [0, 1].map(index => ({
          index, test_start: index ? '2026-03-16' : '2026-03-02', test_end: index ? '2026-03-30' : '2026-03-16',
          oos_end: !index && overlap ? '2026-03-20' : undefined, best_params: { k: 1 },
          is_score: 2, oos_objective: 1, oos_stats: { total_return: 0.08, mode: overlap ? 'full' : 'position' },
        }))
        const summary = {
          compounded_oos_return: overlap ? null : 0.1664, consistency: 1, degradation: 1,
          compounding_warning: overlap ? warning : null,
          oos_equity_curve: overlap ? [] : [{ value: 1.08 }, { value: 1.1664 }],
        }
        const data = JSON.stringify({ summary, folds, n_folds: 2, n_skipped: 0, elapsed_ms: 20 })
        await act(async () => { streams.at(-1)!.dispatchEvent(new MessageEvent('done', { data })) })
      }
      await finish(true)
      expect(host.textContent).toContain(warning)
      expect(host.textContent).toContain('收益计算至 2026-03-20')
      expect(host.textContent).toContain('全量独立')
      expect(host.textContent).toContain('退出日')
      expect(host.textContent).not.toContain('OOS 拼接净值')
      expect(host.textContent).toContain('OOS 复利收益—')
      expect(host.querySelectorAll('tbody tr')).toHaveLength(2)
      expect(host.querySelector('tbody')?.textContent).toContain('+8.00%')
      await finish(false)
      expect(host.textContent).not.toContain(warning)
      expect(host.textContent).not.toContain('收益计算至 2026-03-20')
      expect(host.textContent).not.toContain('退出日')
      expect(host.textContent).toContain('OOS 复利收益+16.64%')
      expect(host.textContent).toContain('OOS 拼接净值')
    })
  }
}
