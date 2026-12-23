/** 强制校验从候选或草稿中恢复的日期，Date.parse 会自动将部分非法日期顺延。 */
export function isCalendarDate(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000')) return false
  const day = new Date(value + 'T00:00:00Z')
  return Number.isFinite(day.getTime()) && day.toISOString().slice(0, 10) === value
}

/** 用十进制移位转换百分比、千分比和万分比，避免回填时取整或露出浮点尾数。 */
export function scaleRate(value: number | string, digits: number) {
  const [mantissa, exponent = '0'] = String(Number(value)).split('e')
  return Number(mantissa + 'e' + (Number(exponent) + digits))
}

export function invalidRate(value: string, limit: number) {
  return !String(value).trim() || !(Number(value) >= 0 && Number(value) < limit)
}

/** 对齐回测 API 费率区间 [0, 1) 和滑点区间 [0, 10000)，输入框的空值不能按免费处理。 */
export function tradingCostProblem(fees: string, slippage?: string, tax?: string) {
  if (invalidRate(fees, 10000)) return '佣金需在 0 到 10000‱ 之间，不含上限'
  if (slippage !== undefined && invalidRate(slippage, 10000)) return '滑点需在 0 到 10000 个基点之间，不含上限'
  if (tax !== undefined && invalidRate(tax, 1000)) return '印花税需在 0 到 1000‰ 之间，不含上限'
  return null
}
