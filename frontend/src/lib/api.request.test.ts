// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { toast } from '@/components/Toast'
import { api } from './api'

vi.mock('@/components/Toast', () => ({ toast: vi.fn() }))

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

// 响应头立即到达，正文稍后返回。浏览器在收到 abort 时也会中断正在读的正文。
function delayedBody(ms: number, status = 200) {
  vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => new Response(new ReadableStream({
    start(controller) {
      const timer = setTimeout(() => {
        controller.enqueue(new TextEncoder().encode('{"detail":"late"}'))
        controller.close()
      }, ms)
      init.signal?.addEventListener('abort', () => {
        clearTimeout(timer)
        controller.error(init.signal?.reason)
      }, { once: true })
    },
  }), { status }))
}

it.each([200, 422])('切股时应取消正在读的 HTTP %i 正文，不显示过时的错误', async status => {
  delayedBody(500, status)
  const ctl = new AbortController()
  const outcome = api.klineDaily('600519.SH', 10, undefined, undefined, ctl.signal).catch(error => error)
  await vi.advanceTimersByTimeAsync(1)
  ctl.abort()
  await vi.advanceTimersByTimeAsync(500)
  expect(await outcome).toMatchObject({ name: 'AbortError' })
  expect(toast).not.toHaveBeenCalled()
  expect(vi.getTimerCount()).toBe(0)
})

it.each([
  { kind: 'JSON', invoke: () => api.hs300Current(), timeout: 30_000, quiet: false },
  { kind: 'blob', invoke: () => api.extDataConfigExport('example'), timeout: 30_000, quiet: true },
  { kind: '下载', invoke: () => api.configBackupExport(['preferences']), timeout: 120_000, quiet: true },
])('读取 $kind 正文超时后结束等待，遵守静默请求设置', async ({ invoke, timeout, quiet }) => {
  delayedBody(timeout + 1)
  const outcome = invoke().catch(error => error)
  await vi.advanceTimersByTimeAsync(timeout + 2)
  expect(await outcome).toMatchObject({ name: 'ApiError', status: 0, message: expect.stringContaining('请求超时') })
  expect(toast).toHaveBeenCalledTimes(quiet ? 0 : 1)
})

it('插件安装按 6 分钟超时等待响应正文', async () => {
  delayedBody(30_001)
  let settled = false
  const outcome = api.installPlugin('example').then(
    value => { settled = true; return value },
    error => { settled = true; return error },
  )

  await vi.advanceTimersByTimeAsync(30_000)
  expect(settled).toBe(false)
  await vi.advanceTimersByTimeAsync(1)
  expect(await outcome).toMatchObject({ detail: 'late' })
  expect(settled).toBe(true)
  expect(vi.getTimerCount()).toBe(0)
})

it('沪深300步进回测预览把当前成分范围发给后端', async () => {
  let requestedUrl = ''
  vi.stubGlobal('fetch', async (url: string | URL | Request) => {
    requestedUrl = String(url)
    return new Response(JSON.stringify({ n_folds: 1, folds: [], warnings: [] }))
  })

  await api.walkforwardPreview('2026-12-01', '2026-12-08', 1, 1, 1, true)

  expect(new URL(requestedUrl, window.location.origin).searchParams.get('hs300')).toBe('true')
})

it('下载完成后保留服务端文件名并释放超时计时器', async () => {
  vi.stubGlobal('fetch', async () => new Response('archive', { headers: { 'Content-Disposition': 'attachment; filename="backup.zip"' } }))
  const result = await api.configBackupExport(['preferences'])
  expect(result.filename).toBe('backup.zip')
  expect(result.blob.size).toBe(7)
  expect(vi.getTimerCount()).toBe(0)
})
