/** 后端重连从头回放进度。每个任务按阶段记录已收到的最大计数，只有新进度才恢复重试次数。 */
export function createProgressTracker() {
  const completed = new Map<string, number>()
  return (stage: string, count: number) => {
    if (typeof stage !== 'string' || !Number.isSafeInteger(count) || count <= (completed.get(stage) ?? -1)) return false
    completed.set(stage, count)
    return true
  }
}
