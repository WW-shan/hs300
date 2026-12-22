// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { SettingsState } from '@/lib/api'
import { SettingsAIPanel } from './AI'

const mocks = vi.hoisted(() => ({ settings: { data: {} as Partial<SettingsState> } }))
vi.mock('@/lib/useSharedQueries', () => ({ useSettings: () => mocks.settings }))

let root: Root
let client: QueryClient
let host: HTMLDivElement

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  mocks.settings.data = {
    ai_provider: 'codex_cli', ai_configured: true, ai_codex_command: 'codex',
    ai_codex_model: '', ai_codex_reasoning_effort: '',
  }
})

afterEach(() => {
  act(() => root?.unmount())
  client?.clear()
  host?.remove()
  vi.unstubAllGlobals()
})

async function setup() {
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  await act(async () => root.render(
    <QueryClientProvider client={client}><MemoryRouter><SettingsAIPanel /></MemoryRouter></QueryClientProvider>,
  ))
}

async function click(label: string) {
  const button = [...host.querySelectorAll('button')].find(el => el.textContent?.trim() === label)
  expect(button).toBeTruthy()
  await act(async () => button!.click())
}

it('keeps Custom first and renders only official provider presets without sponsor badges or affiliate links', async () => {
  await setup()
  const [custom, ...providers] = host.querySelectorAll<HTMLButtonElement>('button[aria-pressed]')
  expect(custom.textContent).toBe('自定义')
  expect(custom.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
  expect(providers.map(button => button.textContent?.trim())).toEqual([
    'DeepSeek',
    '通义千问',
    '智谱 GLM',
    'Codex CLI',
  ])
  const logos = providers.map(button => {
    const logo = button.querySelector('img')
    expect(logo?.getAttribute('alt'), button.textContent ?? '').toBe('')
    expect(logo?.getAttribute('src')).toMatch(/^(?:\/(?!\/)|data:image\/)/)
    return logo?.src
  })
  expect(new Set(logos).size).toBe(providers.length)
  expect(host.querySelector('button[aria-pressed="true"]')?.textContent).toBe('Codex CLI')

  for (const button of providers) {
    await act(async () => button.click())
    expect(host.querySelector('a[rel~="sponsored"]')).toBeNull()
    for (const anchor of host.querySelectorAll<HTMLAnchorElement>('a[href]')) {
      expect(anchor.href).not.toMatch(/utm_|partner=|inviteCode=|ref=|code=/)
    }
    expect(host.textContent).not.toMatch(/赞助|优惠|推广|合作伙伴/)
  }
})

it('both test buttons show the complete routing error and clear it after a successful retry', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Method Not Allowed' }), { status: 405 }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true, model: 'codex_cli', response: 'OK' })))
  vi.stubGlobal('fetch', fetcher)
  await setup()
  await click('测试连接')
  expect(host.querySelector('[role=alert]')?.textContent).toContain('前后端版本一致')
  expect(host.querySelector('[role=alert]')?.textContent).toContain('POST /api/settings/ai/test')
  expect(host.querySelector('[role=status]')?.textContent).toContain('测试失败')
  await click('测试')
  expect(host.querySelector('[role=alert]')).toBeNull()
  expect(host.querySelector('[role=status]')?.textContent).toContain('连通成功')
  expect(fetcher).toHaveBeenCalledTimes(2)
  for (const [url, init] of fetcher.mock.calls) {
    expect(url).toBe('/api/settings/ai/test')
    expect(JSON.parse(init.body)).toEqual({ provider: 'codex_cli', model: '' })
  }
})

it('shows the full CLI login guidance without replacing it with a deployment error', async () => {
  const error = 'Codex CLI 调用失败: 401 Unauthorized\n请执行 codex login'
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: false, error }))))
  await setup()
  await click('测试')
  expect(host.querySelector('[role=alert]')?.textContent).toBe(error)
})

it('edits a saved OpenAI configuration under Custom without an OpenAI preset card', async () => {
  mocks.settings.data = {
    ai_provider: 'openai',
    ai_protocol: 'responses',
    ai_base_url: 'https://api.openai.com/v1',
    ai_model: 'saved-openai-model',
    ai_reasoning_effort: 'xhigh',
    has_ai_key: true,
    ai_configured: true,
  }
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true })))
  vi.stubGlobal('fetch', fetcher)
  await setup()

  const cards = [...host.querySelectorAll<HTMLButtonElement>('button[aria-pressed]')]
  expect(cards.some(card => card.textContent?.startsWith('OpenAI'))).toBe(false)
  const [custom, deepseek] = cards
  expect(custom.textContent).toBe('自定义')
  expect(custom.getAttribute('aria-pressed')).toBe('true')
  await act(async () => deepseek.click())
  await click('测试连接')
  await click('保存配置')
  expect(fetcher).not.toHaveBeenCalled()
  await act(async () => custom.click())

  await click('保存配置')
  expect(fetcher).toHaveBeenCalledTimes(1)
  const [url, init] = fetcher.mock.calls[0]
  expect(url).toBe('/api/settings/ai')
  expect(JSON.parse(init.body)).toMatchObject({
    provider: 'openai', protocol: 'responses', base_url: 'https://api.openai.com/v1',
    model: 'saved-openai-model', reasoning_effort: 'xhigh',
  })
  expect(JSON.parse(init.body)).not.toHaveProperty('api_key')
})

it('ignores backend defaults when unconfigured and populates official presets cleanly', async () => {
  mocks.settings.data = {
    ai_configured: false, has_ai_key: false, ai_provider: 'openai_compat',
    ai_base_url: 'https://api.deepseek.com', ai_model: 'deepseek-v4-pro',
  }
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true, model: 'deepseek-v4-pro' })))
  vi.stubGlobal('fetch', fetcher)
  await setup()

  const [custom, deepseek, qwen] = host.querySelectorAll<HTMLButtonElement>('button[aria-pressed]')
  expect(custom.textContent).toBe('自定义')
  expect(custom.getAttribute('aria-pressed')).toBe('true')
  expect(deepseek.textContent).toBe('DeepSeek')
  expect(deepseek.getAttribute('aria-pressed')).toBe('false')
  const baseUrl = host.querySelector<HTMLInputElement>('input[placeholder^="https://"]')!
  const keyInput = host.querySelector<HTMLInputElement>('input[type="password"]')!
  expect(baseUrl.placeholder).toBe('https://api.openai.com/v1')
  expect(baseUrl.value).toBe('')
  expect(host.querySelector<HTMLInputElement>('input[placeholder="gpt-5.6-sol"]')?.value).toBe('')

  await act(async () => deepseek.click())
  expect(baseUrl.value).toBe('https://api.deepseek.com')
  expect(keyInput.value).toBe('')
  expect(keyInput.placeholder).toBe('sk-...')
  expect(host.querySelector<HTMLAnchorElement>('a')?.href).toBe('https://www.deepseek.com/')
  await click('测试连接')
  expect(fetcher).not.toHaveBeenCalled()

  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(keyInput, 'test-deepseek-key')
    keyInput.dispatchEvent(new Event('input', { bubbles: true }))
  })
  await click('测试连接')
  expect(fetcher).toHaveBeenCalledTimes(1)
  const [url, init] = fetcher.mock.calls[0]
  expect(url).toBe('/api/settings/ai/test')
  expect(JSON.parse(init.body)).toEqual({
    provider: 'openai_compat', protocol: 'chat_completions', base_url: 'https://api.deepseek.com',
    model: 'deepseek-v4-pro', api_key: 'test-deepseek-key',
  })

  await act(async () => qwen.click())
  expect(baseUrl.value).toBe('https://dashscope.aliyuncs.com/compatible-mode/v1')
  expect(keyInput.value).toBe('')
})

it('shows the Custom API form when the backend reports an unconfigured CLI', async () => {
  mocks.settings.data = { ai_provider: 'codex_cli', ai_configured: false, has_ai_key: false }
  await setup()
  expect(host.querySelector('button[aria-pressed="true"]')?.textContent).toBe('自定义')
  expect(host.querySelector<HTMLInputElement>('input[placeholder^="https://"]')?.value).toBe('')
  expect(host.querySelector('input[type="password"]')).not.toBeNull()
})

it('recognizes saved official preset settings and returns to an empty Custom form after clearing', async () => {
  mocks.settings.data = {
    ai_provider: 'openai_compat', ai_base_url: 'https://api.deepseek.com',
    ai_model: 'saved-model', has_ai_key: true, ai_configured: true,
  }
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }))))
  await setup()
  const [custom, deepseek] = host.querySelectorAll<HTMLButtonElement>('button[aria-pressed]')
  expect(custom.textContent).toBe('自定义')
  expect(custom.getAttribute('aria-pressed')).toBe('false')
  expect(deepseek.textContent).toBe('DeepSeek')
  expect(deepseek.getAttribute('aria-pressed')).toBe('true')
  expect(host.querySelector<HTMLInputElement>('input[placeholder="gpt-5.6-sol"]')?.value).toBe('saved-model')
  await click('清空')
  await click('确认')
  expect(host.querySelector('button[aria-pressed="true"]')?.textContent).toBe('自定义')
  expect(host.querySelector<HTMLInputElement>('input[placeholder^="https://"]')?.value).toBe('')
})

it('keeps any saved third-party OpenAI-compatible endpoint editable under Custom', async () => {
  mocks.settings.data = {
    ai_provider: 'openai_compat',
    ai_protocol: 'responses',
    ai_base_url: 'https://api.moonshot.cn/v1',
    ai_model: 'saved-kimi-model',
    has_ai_key: true,
    ai_configured: true,
  }
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true })))
  vi.stubGlobal('fetch', fetcher)
  await setup()

  const cards = [...host.querySelectorAll<HTMLButtonElement>('button[aria-pressed]')]
  const baseUrl = host.querySelector<HTMLInputElement>('input[placeholder^="https://"]')!
  expect(cards.find(card => card.getAttribute('aria-pressed') === 'true')?.textContent).toBe('自定义')
  expect(baseUrl.value).toBe('https://api.moonshot.cn/v1')

  await click('保存配置')
  expect(fetcher).toHaveBeenCalledTimes(1)
  const [url, init] = fetcher.mock.calls[0]
  expect(url).toBe('/api/settings/ai')
  expect(JSON.parse(init.body)).toMatchObject({
    provider: 'openai_compat', protocol: 'responses', base_url: 'https://api.moonshot.cn/v1',
    model: 'saved-kimi-model',
  })
})
