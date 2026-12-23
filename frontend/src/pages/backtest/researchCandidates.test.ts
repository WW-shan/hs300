import { describe, expect, it } from 'vitest'
import { factorResultCandidate, factorBatchCandidate, strategyResultCandidate } from './researchCandidates'

describe('strategyResultCandidate', () => {
  it('preserves the position policy needed to reproduce a strategy backtest', () => {
    const candidate = strategyResultCandidate({
      config: {
        strategy_id: 'ai_hs300_cash_safety_v14',
        hs300: true, hs300_scope: 'current_official', symbols: null, max_new_positions_per_day: 0,
        position_sizing: 'policy', audit_future_leak: false,
        position_policy: 'up_vol_target_14',
        position_policy_params: { target: 0.14, lookback: 60, floor: 0.5 },
      },
      resolved_symbols: ['600001.SH'],
      stats: {},
      strategy_info: { name: 'Cash Safety' },
      elapsed_ms: 1,
    } as never)

    expect(candidate.config).toMatchObject({ hs300: true, hs300_scope: 'current_official', symbols: null, max_new_positions_per_day: 0 })
    expect(candidate.config).not.toHaveProperty('resolved_symbols')
    expect(candidate.config.audit_future_leak).toBe(false)
    expect(candidate.config.position_policy).toBe('up_vol_target_14')
    expect(candidate.config.position_policy_params).toEqual({
      target: 0.14,
      lookback: 60,
      floor: 0.5,
    })
  })
})

it('保留单次和批量因子回测的佣金与印花税，零佣金不能退回默认费率', () => {
  const config = { factor_name: 'rsi_14', fees_pct: 0.0002, commission_pct: 0, stamp_tax_pct: 0.0005 }
  const result = { config } as never
  expect(factorResultCandidate(result, 'RSI').config).toMatchObject(config)
  expect(factorBatchCandidate(result, { factor_name: config.factor_name } as never).config).toMatchObject(config)
})
