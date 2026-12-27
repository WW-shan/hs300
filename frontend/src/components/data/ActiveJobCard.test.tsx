import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { PipelineJob } from '@/lib/api'
import { ActiveJobCard } from './ActiveJobCard'

it('reports the index shortfall without mislabeling the native daily source', () => {
  const job: PipelineJob = {
    id: 'daily', status: 'succeeded', stage: 'done', progress: 100, stage_pct: 100,
    log: [], started_at: null, finished_at: null, duration_s: 1, error: null,
    result: { index_custom_coverage: {
      status: 'partial', requested: 2, received: 1, missing: 1, missing_examples: ['000300.SH'],
      missing_symbol_days: 1, earliest_gap: '2026-12-22',
    } },
  }
  const content = renderToStaticMarkup(<ActiveJobCard job={job} />)
  expect(content).toContain('1/2 只')
  expect(content).toContain('1 条，最早 2026-12-22')
  expect(content).not.toContain('自定义源')
})
