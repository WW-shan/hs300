// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { expect, test, vi } from 'vitest'
import type { CustomSourceConfig } from '@/lib/api'
import { DataSourceEditor } from './DataSourceEditor'

const api = vi.hoisted(() => ({ saveDataSource: vi.fn(), dataSource: vi.fn() }))
vi.mock('@/lib/api', () => ({ api }))
vi.mock('@/components/Toast', () => ({ toast: vi.fn() }))

test('dataset selection and enablement are separate focusable controls that do not submit the form', async () => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  const form = document.createElement('form')
  const submit = vi.fn((event: Event) => event.preventDefault())
  form.addEventListener('submit', submit)
  document.body.append(form)
  const root = createRoot(form)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  try {
    await act(async () => root.render(<QueryClientProvider client={client}>
      <DataSourceEditor activeName="" onActivate={vi.fn()} onCancel={vi.fn()} onSaved={vi.fn()} />
    </QueryClientProvider>))
    expect(form.querySelector('button button')).toBeNull()
    const select = [...form.querySelectorAll('button')].find(b => b.textContent?.startsWith('除权因子'))!
    const toggle = form.querySelector<HTMLButtonElement>('button[aria-label="启用除权因子数据集"]')!
    expect(select.nextElementSibling).toBe(toggle)
    for (const control of [select, toggle]) {
      expect(control.type).toBe('button')
      expect(control.tabIndex).toBe(0)
      control.focus()
      expect(document.activeElement).toBe(control)
    }
    const heading = () => form.querySelector('h3')!.textContent
    expect(heading()).toBe('日K')
    expect(toggle.getAttribute('aria-pressed')).toBe('false')
    await act(async () => toggle.click())
    expect(heading()).toBe('日K')
    expect(toggle.getAttribute('aria-pressed')).toBe('true')
    await act(async () => select.click())
    expect(heading()).toBe('除权因子')
    expect(select.getAttribute('aria-current')).toBe('true')
    expect(toggle.getAttribute('aria-pressed')).toBe('true')
    const detailToggle = form.querySelector<HTMLButtonElement>('button[aria-label="启用当前数据集（除权因子）"]')!
    expect(detailToggle.getAttribute('aria-pressed')).toBe('true')
    await act(async () => detailToggle.click())
    expect(toggle.getAttribute('aria-pressed')).toBe('false')
    expect(heading()).toBe('除权因子')
    expect(submit).not.toHaveBeenCalled()
  } finally {
    await act(async () => root.unmount())
    client.clear()
    form.remove()
  }
})

test('creating a data source saves without fetching an existing source detail', async () => {
  const source: CustomSourceConfig = {
    name: 'new_source', display_name: '新数据源', auth: { type: 'none' },
    datasets: { daily: { url: 'https://example.com/bars', method: 'GET', response_path: 'data', field_map: {} } },
  }
  api.saveDataSource.mockReset().mockResolvedValue({})
  api.dataSource.mockReset().mockResolvedValue(source)
  const node = document.createElement('div')
  const root = createRoot(node)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const onSaved = vi.fn()
  try {
    await act(async () => root.render(<QueryClientProvider client={client}>
      <DataSourceEditor initial={source} activeName="" onActivate={vi.fn()} onCancel={vi.fn()} onSaved={onSaved} />
    </QueryClientProvider>))
    await act(async () => [...node.querySelectorAll('button')].find(button => button.textContent === '保存')!.click())
    await vi.waitFor(() => expect(onSaved).toHaveBeenCalledOnce())
    expect(api.saveDataSource).toHaveBeenCalledExactlyOnceWith(source)
    expect(api.dataSource).not.toHaveBeenCalled()
  } finally {
    await act(async () => root.unmount())
    client.clear()
  }
})

test('selects and saves the factor profile independently from daily bars', async () => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  const factorProfile = 'cn.equity.ex-factor.events.v1'
  const initial: CustomSourceConfig = {
    name: 'dividends', display_name: '事件源', auth: { type: 'none' },
    datasets: {
      daily: { url: '/bars', method: 'GET', response_path: 'rows', field_map: {}, asset_type_param: 'kind',
        research_profile: 'cn.equity.regular.raw.lot100.v1' },
      adj_factor: { url: '/events', method: 'GET', response_path: 'rows', asset_type_param: 'asset',
        field_map: { code: 'symbol', date: 'trade_date', ratio: 'ex_factor', status: 'event_status' } },
    },
  }
  api.saveDataSource.mockResolvedValue({})
  api.dataSource.mockImplementation(async () => api.saveDataSource.mock.lastCall?.[0] ?? initial)
  const node = document.createElement('div')
  const root = createRoot(node)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const onSaved = vi.fn()
  try {
    await act(async () => root.render(<QueryClientProvider client={client}>
      <DataSourceEditor existingName={initial.name} initial={initial} activeName=""
        onActivate={vi.fn()} onCancel={vi.fn()} onSaved={onSaved} />
    </QueryClientProvider>))
    const buttons = () => [...node.querySelectorAll('button')]
    await act(async () => buttons().find(b => b.textContent?.startsWith('除权因子'))!.click())
    const select = await vi.waitFor(() => {
      const field = node.querySelector<HTMLSelectElement>('select[aria-label="除权因子研究口径"]')
      expect(field).toBeTruthy()
      return field!
    })
    expect(select.value).toBe('')
    await act(async () => {
      select.value = factorProfile
      select.dispatchEvent(new Event('change', { bubbles: true }))
    })
    await act(async () => buttons().find(b => b.textContent === '保存')!.click())
    await vi.waitFor(() => expect(onSaved).toHaveBeenCalledOnce())
    const saved: CustomSourceConfig = api.saveDataSource.mock.lastCall![0]
    expect(saved.datasets.daily).toEqual(initial.datasets.daily)
    expect(saved.datasets.adj_factor).toEqual({ ...initial.datasets.adj_factor, research_profile: factorProfile })
  } finally {
    await act(async () => root.unmount())
    client.clear()
  }
})
