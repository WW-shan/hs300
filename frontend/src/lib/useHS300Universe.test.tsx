// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useHS300Current, isHs300Factor, isHs300Strategy } from './useHS300Universe'

const fixtures = vi.hoisted(() => ({
  currentCalls: [] as boolean[],
}))

vi.mock('@/lib/api', () => ({
  api: {
    hs300Current: async (refresh = false) => {
      fixtures.currentCalls.push(refresh)
      return {
        as_of: '2026-09-30',
        source: 'csindex',
        fetched_at: '2026-10-08T12:00:00+08:00',
        count: 2,
        members: [
          { symbol: '600519.SH', name: '贵州茅台' },
          { symbol: '300750.SZ', name: '宁德时代' },
        ],
      }
    },
  },
}))

type Current = ReturnType<typeof useHS300Current>

let host: HTMLDivElement
let root: Root
let queryClient: QueryClient

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  fixtures.currentCalls = []
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
})

afterEach(async () => {
  await act(async () => root.unmount())
  queryClient.clear()
  host.remove()
})

async function waitFor(assert: () => void) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    await act(async () => new Promise(resolve => setTimeout(resolve, 0)))
    try {
      assert()
      return
    } catch {
      // keep waiting
    }
  }
  assert()
}

it('只拉取官方当前成分, 不再请求快照接口', async () => {
  let current: Current | null = null
  function Harness() {
    current = useHS300Current()
    return null
  }
  await act(async () => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <Harness />
      </QueryClientProvider>,
    )
  })

  await waitFor(() => expect(current?.symbols).toEqual(['600519.SH', '300750.SZ']))
  expect(current!.count).toBe(2)
  expect(current!.asOf).toBe('2026-09-30')
  expect(current!.source).toBe('csindex')
  expect(fixtures.currentCalls).toEqual([false])
})

it('刷新时强制走后端 refresh=true', async () => {
  let current: Current | null = null
  function Harness() {
    current = useHS300Current()
    return null
  }
  await act(async () => {
    root.render(
      <QueryClientProvider client={queryClient}>
        <Harness />
      </QueryClientProvider>,
    )
  })
  await waitFor(() => expect(current?.count).toBe(2))

  await act(async () => current!.refresh())
  await waitFor(() => expect(fixtures.currentCalls).toEqual([false, true]))
  await waitFor(() => expect(current!.isRefreshing).toBe(false))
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
