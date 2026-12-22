// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { api } from './api'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('requests the official current membership and supports force refresh', async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ as_of: '2026-09-30', source: 'csindex', count: 300, members: [] }),
  })
  vi.stubGlobal('fetch', fetchMock)

  await api.hs300Current()
  expect(fetchMock.mock.calls[0][0]).toBe('/api/hs300/current')

  await api.hs300Current(true)
  expect(fetchMock.mock.calls[1][0]).toBe('/api/hs300/current?refresh=true')
})

it('allows slow low-memory factorBatch with caller signal and miningAutoStart past 5 minutes without premature abort', async () => {
  vi.useFakeTimers()
  const fetchMock = vi.fn((_input: RequestInfo | URL, init?: RequestInit) => new Promise<Response>((resolve, reject) => {
    init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
    setTimeout(() => {
      resolve({
        ok: true,
        json: async () => ({ started: false, screening: { n_total: 1, reason_counts: {} }, results: [], n_symbols: 300, n_dates: 2000, elapsed_ms: 420000 }),
      } as unknown as Response)
    }, 420_000)
  }))
  vi.stubGlobal('fetch', fetchMock)

  const ctl = new AbortController()
  const batchPromise = api.factorBatch({ factor_names: ['uf_r811a_static13_cq'], hs300: true }, ctl.signal)
  const autoMiningPromise = api.miningAutoStart({ asset_type: 'stock', budget_profile: 'balanced', start: '2018-01-02', end: '2026-12-21' })

  await vi.advanceTimersByTimeAsync(420_000)
  await expect(batchPromise).resolves.toEqual(expect.objectContaining({ n_symbols: 300 }))
  await expect(autoMiningPromise).resolves.toEqual(expect.objectContaining({ started: false }))
})
