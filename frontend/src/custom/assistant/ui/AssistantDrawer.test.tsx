// @vitest-environment jsdom
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { expect, it, vi } from 'vitest'
import { AssistantDrawer } from './AssistantDrawer'

vi.mock('../store', () => ({
  useAssistantStore: () => ({ open: true, sending: false, sessions: [], activeId: '' }),
  closeAssistant: vi.fn(),
  newSession: vi.fn(),
}))
vi.mock('../client', () => ({
  fetchAssistantStatus: async () => ({ configured: true, supports_tools: true, model: 'demo' }),
  fetchAssistantSuggests: async () => [],
}))
vi.mock('@/lib/useSharedQueries', () => ({ usePreferences: () => ({ data: {} }) }))
vi.mock('./messages', () => ({ AssistantMessageView: () => null }))

it('渲染干净的助手标题栏与操作按钮，不包含任何广告或赞助推广横幅', async () => {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true })
  const root = createRoot(document.createElement('div'))
  try {
    await act(async () => root.render(<MemoryRouter><AssistantDrawer /></MemoryRouter>))
    const drawer = document.querySelector<HTMLElement>('aside[aria-label="AI 助手"]')
    expect(drawer).not.toBeNull()
    expect(drawer!.textContent).toContain('AI 助手')
    expect(drawer!.textContent).toContain('demo')
    expect(drawer!.querySelector('button[aria-label="助手设置"]')).not.toBeNull()
    expect(drawer!.querySelector('button[aria-label="历史会话"]')).not.toBeNull()
    expect(drawer!.querySelector('button[aria-label="新对话"]')).not.toBeNull()
    expect(drawer!.querySelector('button[aria-label="关闭 (Esc)"]')).not.toBeNull()

    expect(drawer!.querySelector('a[rel~="sponsored"]')).toBeNull()
    expect(drawer!.querySelector('[class*="promo"]')).toBeNull()
    expect(drawer!.querySelector('[aria-label*="推广"]')).toBeNull()
    expect(drawer!.textContent).not.toContain('广告')
    expect(drawer!.textContent).not.toContain('赞助')
    expect(drawer!.textContent).not.toContain('推广')
  } finally {
    act(() => root.unmount())
  }
})
