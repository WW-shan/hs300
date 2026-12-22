// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MotionGlobalConfig } from 'framer-motion'
import { QK } from '@/lib/queryKeys'
import { SettingsAboutPanel } from './About'
import { TickFlowKeySection } from './Keys'
import { Onboarding } from '../Onboarding'

vi.mock('@/lib/useSharedQueries', () => ({
  useVersion: () => ({ data: { version: '0.5.3' } }),
  useSettings: () => ({ data: { mode: 'none', has_tickflow_key: false, tickflow_api_key_masked: '' } }),
  usePreferences: () => ({ data: {} }),
}))
vi.mock('@/lib/updateCheck', () => ({
  useUpdateCheck: () => ({ status: 'idle', info: null, check: vi.fn() }),
}))

let root: Root
let client: QueryClient
let host: HTMLDivElement

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
  MotionGlobalConfig.skipAnimations = true
  host = document.createElement('div')
  document.body.appendChild(host)
  root = createRoot(host)
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
})

afterEach(() => {
  act(() => root?.unmount())
  client?.clear()
  host?.remove()
  MotionGlobalConfig.skipAnimations = false
  vi.unstubAllGlobals()
})

it('关于页仅展示许可与版本更新，不含打赏或收款二维码', async () => {
  await act(async () => root.render(
    <QueryClientProvider client={client}><MemoryRouter><SettingsAboutPanel /></MemoryRouter></QueryClientProvider>,
  ))

  expect(host.textContent).toContain('TSP 工作台许可')
  expect(host.textContent).toContain('当前版本')
  expect(host.textContent).toContain('0.5.3')
  expect(host.textContent).not.toMatch(/打赏|赞赏|喝杯咖啡/)
  expect(host.querySelector('img[src*="donate"]')).toBeNull()
  expect(host.querySelector('a[rel~="sponsored"]')).toBeNull()

  const licenseBtn = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('查看许可'))
  expect(licenseBtn).toBeTruthy()
  await act(async () => licenseBtn!.click())
  expect(document.body.textContent).toContain('软件许可')
})

it('TickFlow Key 配置区与首次引导页仅使用中性官网链接，不带推广参数或推广文案', async () => {
  client.setQueryData(QK.dataSources, {
    builtin: [{ name: 'tickflow', display_name: 'TickFlow', datasets: ['daily'] }],
    plugins: [{ name: 'fuyao', display_name: 'fuyao', datasets: ['realtime'], api_key_env: 'FUYAO_API_KEY' }],
    custom: [],
    errors: [],
    config_dir: '/tmp/sources',
  })

  await act(async () => root.render(
    <QueryClientProvider client={client}><MemoryRouter><TickFlowKeySection /></MemoryRouter></QueryClientProvider>,
  ))
  const keyLink = host.querySelector<HTMLAnchorElement>('a[href^="https://tickflow.org"]')
  expect(keyLink).not.toBeNull()
  expect(keyLink!.href).toBe('https://tickflow.org/')
  expect(keyLink!.href).not.toContain('ref=')
  expect(host.textContent).not.toContain('推广')

  await act(async () => root.render(
    <QueryClientProvider client={client}><MemoryRouter><Onboarding /></MemoryRouter></QueryClientProvider>,
  ))
  const nextStep0 = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('我已了解，继续'))!
  await act(async () => nextStep0.click())
  const nextStep1 = [...host.querySelectorAll('button')].find(el => el.textContent?.includes('开始配置'))!
  await act(async () => nextStep1.click())

  expect(host.textContent).toContain('配置数据源')
  const onboardingLink = host.querySelector<HTMLAnchorElement>('a[href^="https://tickflow.org"]')
  expect(onboardingLink).not.toBeNull()
  expect(onboardingLink!.href).toBe('https://tickflow.org/')
  expect(onboardingLink!.href).not.toContain('ref=')
  expect(host.textContent).not.toContain('推广')
})
