// @vitest-environment jsdom
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { CompositeStrategyDialog } from './CompositeStrategyDialog'
import { QK } from '@/lib/queryKeys'

const mocks = vi.hoisted(() => ({ list: vi.fn(), get: vi.fn(), save: vi.fn() }))
vi.mock('@/lib/api', () => ({ api: {
  screenerStrategies: mocks.list, strategyGet: mocks.get, strategySaveComposite: mocks.save,
} }))
vi.mock('./StrategySettingsDialog', () => ({ StrategySettingsDialog: () => null }))

const presets = ['甲', '乙'].map(id => ({
  id, name: id, source: 'custom', execution_backend: 'polars_expr', asset_types: ['stock'], timeframes: ['1d'],
}))
function detail(id: string) {
  return {
    id, name: id, description: '', execution_backend: 'composite',
    params_defaults: { merge_mode: 'union', min_confirm: 1 },
    composite_children: [{ id: '甲', weight: 0.333333 }, { id: '乙', weight: 0.666667 }],
  }
}

let root: Root
let qc: QueryClient
const host = document.createElement('div')
const onClose = vi.fn()
const onSavedId = vi.fn()
const nameInput = () => host.querySelector<HTMLInputElement>('[placeholder="我的叠加策略"]')!
const button = (text: string) => [...host.querySelectorAll('button')].find(b => b.textContent?.includes(text))!
const change = (input: HTMLInputElement, value: string) => act(() => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
})

async function render(editStrategyId?: string) {
  await act(async () => root.render(
    <QueryClientProvider client={qc}>
      <CompositeStrategyDialog open editStrategyId={editStrategyId} onClose={onClose} onSavedId={onSavedId} />
    </QueryClientProvider>,
  ))
  await act(async () => { await vi.advanceTimersByTimeAsync(10) })
}

beforeEach(() => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  vi.useFakeTimers()
  vi.clearAllMocks()
  localStorage.clear()
  mocks.get.mockImplementation(async id => detail(id))
  mocks.save.mockImplementation(async payload => ({ strategy_id: payload.strategy_id }))
  mocks.list.mockResolvedValue({ presets })
  qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  root = createRoot(host)
})

afterEach(() => {
  act(() => root.unmount())
  qc.clear()
  vi.useRealTimers()
})

it('keeps the original fractional weights when only metadata changes or a slider is put back', async () => {
  await render('composite_a')
  const slider = host.querySelector<HTMLInputElement>('[aria-label="甲权重"]')!
  change(slider, '50')
  change(slider, '33')
  change(nameInput(), '新名称')
  await act(async () => button('保存修改').click())
  expect(mocks.save).toHaveBeenCalledWith({
    strategy_id: 'composite_a', name: '新名称', description: '', mode: 'update', merge_mode: 'union', min_confirm: 1,
    children: [{ strategy_id: '甲', weight: 0.333333 }, { strategy_id: '乙', weight: 0.666667 }],
  })
})

it('normalizes changed weights and refreshes strategy details and screening results after an edit', async () => {
  const keys = [QK.strategyDetail('composite_a'), QK.strategyList(), QK.screenerCachedSummary, ['screener-batch']]
  keys.forEach(key => qc.setQueryData(key, {}))
  await render('composite_a')
  change(host.querySelector<HTMLInputElement>('[aria-label="甲权重"]')!, '67')
  await act(async () => button('保存修改').click())
  expect(mocks.save.mock.calls[0][0].children).toEqual([{ strategy_id: '甲', weight: 0.5 }, { strategy_id: '乙', weight: 0.5 }])
  keys.forEach(key => expect(qc.getQueryState(key)?.isInvalidated).toBe(true))
  expect(localStorage.getItem('tsp-strategy-library-changed')).toBeTruthy()
  expect(onSavedId).toHaveBeenCalledWith('composite_a')
})

it('ignores a late detail response after switching strategies', async () => {
  let finish!: (value: ReturnType<typeof detail>) => void
  mocks.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await render('composite_a')
  await render('composite_b')
  change(nameInput(), '修改中的乙')
  await act(async () => finish(detail('composite_a')))
  expect(nameInput().value).toBe('修改中的乙')
})

it('blocks writes until the requested detail loads and shows load failures', async () => {
  let fail!: (reason: Error) => void
  mocks.get.mockImplementationOnce(() => new Promise((_, reject) => { fail = reject }))
  await render('composite_a')
  expect(button('保存修改').disabled).toBe(true)
  expect(nameInput().matches(':disabled')).toBe(true)
  await act(async () => fail(new Error('策略已移除')))
  expect(host.textContent).toContain('策略已移除')
  expect(button('保存修改').disabled).toBe(true)
})

it('does not close another draft when an older save finishes', async () => {
  let finish!: (value: { strategy_id: string }) => void
  mocks.save.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
  await render('composite_a')
  await act(async () => button('保存修改').click())
  await render('composite_b')
  expect(button('保存修改').disabled).toBe(false)
  await act(async () => finish({ strategy_id: 'composite_a' }))
  await act(async () => { await vi.advanceTimersByTimeAsync(1000) })
  expect(onClose).not.toHaveBeenCalled()
  expect(onSavedId).not.toHaveBeenCalled()
  expect(localStorage.getItem('tsp-strategy-library-changed')).toBeTruthy()
})

it('retries a failed library refresh without sending the create request again', async () => {
  onSavedId.mockRejectedValueOnce(new Error('策略库暂不可用'))
  await render()
  await act(async () => button('甲').click())
  await act(async () => button('创建').click())
  expect(host.textContent).toContain('策略库暂不可用')
  expect(nameInput().matches(':disabled')).toBe(true)
  await act(async () => button('重试刷新').click())
  expect(mocks.save).toHaveBeenCalledOnce()
  expect(onSavedId).toHaveBeenCalledTimes(2)
  expect(onClose).toHaveBeenCalledOnce()
})

it('keeps new strategies auto-named, intersected, and normalized, using supported daily stock children', async () => {
  mocks.list.mockResolvedValue({ presets: [...presets,
    { ...presets[0], id: 'etf', name: '仅基金', asset_types: ['etf'] },
    { ...presets[0], id: 'nested', name: '嵌套', execution_backend: 'composite' },
  ] })
  await render()
  expect(host.textContent).not.toContain('仅基金')
  expect(host.textContent).not.toContain('嵌套')
  await act(async () => button('甲').click())
  await act(async () => button('乙').click())
  await act(async () => button('创建').click())
  expect(mocks.save).toHaveBeenCalledWith({
    strategy_id: expect.stringMatching(/^composite_/), name: '甲+乙', description: '', mode: 'create', merge_mode: 'intersect', min_confirm: 0,
    children: [{ strategy_id: '甲', weight: 0.909091 }, { strategy_id: '乙', weight: 0.090909 }],
  })
  expect(onSavedId).toHaveBeenCalledOnce()
})
