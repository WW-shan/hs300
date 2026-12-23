// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useHS300Current, isHs300Factor, isHs300Strategy } from './useHS300Universe'
import { api } from './api'
import { QK } from './queryKeys'

vi.mock('@/lib/api', () => ({ api: { hs300Current: vi.fn() } }))
const sample = {
  as_of: '2026-09-30',
  source: 'csindex',
  fetched_at: '2026-10-08T12:00:00+08:00',
  count: 2,
  members: [
    { symbol: '600519.SH', name: '贵州茅台' },
    { symbol: '300750.SZ', name: '宁德时代' },
  ],
}

type Current = ReturnType<typeof useHS300Current>

let current: Current
let host: HTMLDivElement
let root: Root
let queryClient: QueryClient

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  vi.useFakeTimers()
  vi.setSystemTime(new Date(sample.fetched_at))
  vi.mocked(api.hs300Current).mockReset().mockResolvedValue(sample)
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
})

afterEach(async () => {
  await act(async () => root.unmount())
  queryClient.clear()
  host.remove()
  vi.useRealTimers()
})

async function tick(ms = 20) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms) })
}

function Harness() {
  current = useHS300Current()
  return null
}

async function render() {
  await act(async () => {
    root.render(<QueryClientProvider client={queryClient}><Harness /></QueryClientProvider>)
  })
  await tick()
}

it('只拉取官方当前成分, 不再请求快照接口', async () => {
  await render()
  expect(current.symbols).toEqual(['600519.SH', '300750.SZ'])
  expect(current.count).toBe(2)
  expect(current.asOf).toBe('2026-09-30')
  expect(current.source).toBe('csindex')
  expect(api.hs300Current).toHaveBeenCalledTimes(1)
  expect(api.hs300Current).toHaveBeenCalledWith()
})

it('刷新时强制走后端 refresh=true', async () => {
  await render()
  await act(async () => current.refresh())
  await tick()
  expect(api.hs300Current).toHaveBeenCalledTimes(2)
  expect(api.hs300Current).toHaveBeenLastCalledWith(true)
  expect(current.isRefreshing).toBe(false)
})

it('从服务端抓取时刻起算六小时，到期刷新期间停用旧名单，失败后可手动恢复', async () => {
  vi.setSystemTime(new Date('2026-10-08T17:59:58+08:00'))
  let fail!: (error: Error) => void
  vi.mocked(api.hs300Current).mockResolvedValueOnce(sample)
    .mockImplementationOnce(() => new Promise((_, reject) => { fail = reject }))
  await render()
  await tick(1979)
  expect(current.count).toBe(2)
  expect(api.hs300Current).toHaveBeenCalledTimes(1)
  await tick()
  expect(api.hs300Current).toHaveBeenCalledTimes(2)
  expect(api.hs300Current).toHaveBeenLastCalledWith()
  expect(current).toMatchObject({ isLoading: true, count: 0, members: [], symbols: [], asOf: null, fetchedAt: null, source: null })
  await act(async () => fail(new Error('官方名单不可用')))
  await tick(60_000)
  expect(current.error?.message).toContain('官方名单不可用')
  expect(current.symbols).toEqual([])
  expect(api.hs300Current).toHaveBeenCalledTimes(2)
  vi.mocked(api.hs300Current).mockResolvedValueOnce({ ...sample, fetched_at: new Date().toISOString() })
  await act(async () => current.refresh())
  await tick()
  expect(current.error).toBeNull()
  expect(current.count).toBe(2)
})

it.each([30_000, 300_000])('允许客户端落后 %i ms，但不延长六小时有效期', async skew => {
  vi.mocked(api.hs300Current).mockResolvedValueOnce({ ...sample, fetched_at: new Date(Date.now() + skew).toISOString() })
  await render()
  expect(current.count).toBe(2)
  await tick(6 * 60 * 60 * 1000)
  expect(api.hs300Current).toHaveBeenCalledTimes(2)
})

it.each(['2026-10-08T06:00:00+08:00', '2026-10-08T12:10:00+08:00', 'invalid', '2026-10-08T11:00:00'])(
  '拒绝过期或无效的抓取时间 %s，避免立即重复请求', async fetched_at => {
    vi.mocked(api.hs300Current).mockResolvedValue({ ...sample, fetched_at })
    await render()
    await tick(60_000)
    expect(current.error?.message).toContain('成分')
    expect(current.count).toBe(0)
    expect(api.hs300Current).toHaveBeenCalledTimes(1)
  },
)

it('未过期的名单在后台查询失败后也不可继续使用', async () => {
  await render()
  vi.mocked(api.hs300Current).mockRejectedValueOnce(new Error('后台查询失败'))
  await act(async () => queryClient.invalidateQueries({ queryKey: QK.hs300Current }))
  await tick()
  expect(current.error?.message).toContain('后台查询失败')
  expect(current.symbols).toEqual([])
  expect(current.count).toBe(0)
})

it.each([[], [sample.members[0]], [sample.members[0], sample.members[0]],
  [sample.members[0], { symbol: ' ', name: '' }]].map(members => ({ members })))(
  '拒绝数量不符、重复或空代码的名单 %#', async ({ members }) => {
    vi.mocked(api.hs300Current).mockResolvedValue({ ...sample, members })
    await render()
    expect(current.error?.message).toContain('成分')
    expect(current.symbols).toEqual([])
    expect(api.hs300Current).toHaveBeenCalledTimes(1)
  },
)

it('手动刷新跨过旧名单到期时刻时，立即停用旧名单且不并发重试', async () => {
  vi.setSystemTime(new Date('2026-10-08T17:59:58+08:00'))
  await render()
  let finish!: (data: typeof sample) => void
  vi.mocked(api.hs300Current).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await act(async () => current.refresh())
  await tick()
  await tick(2_000)
  expect(current.count).toBe(0)
  expect(current.isLoading).toBe(true)
  expect(api.hs300Current).toHaveBeenCalledTimes(2)
  await act(async () => finish({ ...sample, fetched_at: new Date().toISOString() }))
  await tick()
  expect(current.count).toBe(2)
  await act(async () => queryClient.invalidateQueries({ queryKey: QK.hs300Current }))
  await tick()
  expect(api.hs300Current).toHaveBeenLastCalledWith()
})

it('多个挂载页面在同一到期时刻只发出一次刷新请求', async () => {
  vi.setSystemTime(new Date('2026-10-08T17:59:58+08:00'))
  vi.mocked(api.hs300Current).mockResolvedValueOnce(sample)
    .mockImplementation(async () => ({ ...sample, fetched_at: new Date().toISOString() }))
  await act(async () => root.render(
    <QueryClientProvider client={queryClient}><Harness /><Harness /></QueryClientProvider>,
  ))
  await tick()
  await tick(2_000)
  await tick()
  expect(api.hs300Current).toHaveBeenCalledTimes(2)
  expect(current.fetchedAt).not.toBe(sample.fetched_at)
  expect(current.count).toBe(2)
})

it('刷新失败会停用共享缓存，恢复后较早的后台响应不能覆盖新名单', async () => {
  await render()
  vi.mocked(api.hs300Current).mockRejectedValueOnce(new Error('刷新失败'))
  await act(async () => current.refresh())
  await tick()
  expect(current.error?.message).toContain('刷新失败')
  expect(current.symbols).toEqual([])
  let finish!: (value: typeof sample) => void
  vi.mocked(api.hs300Current).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    .mockResolvedValueOnce({ ...sample, count: 1, members: [sample.members[1]] })
  await act(async () => { void queryClient.invalidateQueries({ queryKey: QK.hs300Current }) })
  await tick()
  await act(async () => current.refresh())
  await tick()
  await act(async () => finish(sample))
  await tick()
  expect(current.error).toBeNull()
  expect(current.symbols).toEqual(['300750.SZ'])
})

it('准确识别沪深300专属策略与因子，避免误命中普通或反向标签', () => {
  expect(isHs300Strategy({ id: 'hs300_r813a_half_neutral_p15_c2' })).toBe(true)
  expect(isHs300Strategy({ id: 'paper_ready_hs300_sector_balanced_quality_v1' })).toBe(true)
  expect(isHs300Strategy({ id: 'ai_hs300_cash_safety_v14' })).toBe(true)
  expect(isHs300Strategy({ id: 'custom_quality', library: { group: 'hs300_core' } })).toBe(true)
  expect(isHs300Strategy({ id: 'custom_tag_cn', tags: ['质量', '沪深300'] })).toBe(true)
  expect(isHs300Strategy({ id: 'custom_tag_en', tags: ['hs300'] })).toBe(true)

  expect(isHs300Strategy({ id: 'dragon_leader_v1', tags: ['龙头', 'no_hs300'] })).toBe(false)
  expect(isHs300Strategy({ id: 'midcap_v1', tags: ['非沪深300', '排除沪深300', '不含沪深300', '沪深300以外'] })).toBe(false)
  expect(isHs300Strategy(null)).toBe(false)

  expect(isHs300Factor('ext_alt_hs300_dividend_yield')).toBe(true)
  expect(isHs300Factor('uf_r811a_static13_cq', { group: 'HS300核心研究' })).toBe(true)
  expect(isHs300Factor('turnover_rate', { group: '流动性' })).toBe(false)
})
