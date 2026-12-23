import { act } from 'react'

// 使用真实计时器时，让查询通知、懒加载和动画在 act 内完成，再读提交后的 DOM。
export async function waitForReact<T>(check: () => T, { timeout = 1000 } = {}): Promise<T> {
  const deadline = performance.now() + timeout
  for (;;) {
    await act(async () => { await new Promise<void>(resolve => setTimeout(resolve, 5)) })
    try {
      return check()
    } catch (error) {
      if (performance.now() >= deadline) throw error
    }
  }
}
