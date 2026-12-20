# R809 严格过去 R775 + 资产周转率正式回测

- 研究类型：`project_formal`
- 控制：`strict_past_r775`；候选：`strict_past_r775_plus_asset_turnover_ttm_high_w0p05`
- 正式运行：24（7 窗口，2x/3x/5x 成本阶梯）
- 训练选择：`False`；验证：`not_confirmed`
- GBM：100 paths × 4 scenarios

## 风险收益

| variant | window | cost | annualized return | price excess | official excess | MDD | trades |
|---|---|---:|---:|---:|---:|---:|---:|
|strict_past_r775|f1|2x|10.8951%|16.5188%|13.0821%|-9.2156%|38|
|strict_past_r775|f2|2x|8.2661%|20.6595%|18.3058%|-15.3684%|51|
|strict_past_r775|f3|2x|50.1993%|33.2546%|29.4417%|-7.9966%|51|
|strict_past_r775|train|2x|26.3747%|26.9240%|24.7855%|-9.9486%|126|
|strict_past_r775|train|3x|25.5955%|26.1482%|23.9885%|-10.2165%|126|
|strict_past_r775|validation|2x|20.9153%|-7.0168%|-10.8050%|-7.2298%|41|
|strict_past_r775|validation|3x|20.0066%|-7.8693%|-11.6480%|-7.2610%|41|
|strict_past_r775|recent|2x|-2.4805%|6.7013%|4.4114%|-17.5170%|52|
|strict_past_r775|recent|3x|-3.1848%|5.9956%|3.7053%|-17.7887%|52|
|strict_past_r775|full|2x|16.7422%|16.4026%|14.4273%|-14.9882%|206|
|strict_past_r775|full|3x|16.0269%|15.6791%|13.6607%|-15.3133%|206|
|strict_past_r775|full|5x|14.4555%|14.0890%|11.9714%|-15.9197%|206|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|f1|2x|12.1321%|17.7855%|14.3356%|-9.5863%|36|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|f2|2x|10.5837%|22.9985%|20.6428%|-12.3421%|47|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|f3|2x|43.6321%|26.6852%|22.8808%|-9.0185%|52|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|train|2x|29.8273%|30.3624%|28.3137%|-10.0425%|121|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|train|3x|28.9923%|29.5306%|27.4608%|-10.0866%|121|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|validation|2x|17.0095%|-10.6779%|-14.4252%|-8.4216%|41|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|validation|3x|16.1548%|-11.4780%|-15.2162%|-8.4392%|41|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|recent|2x|-0.3487%|8.8375%|6.5485%|-15.5429%|52|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|recent|3x|-1.0149%|8.1700%|5.8806%|-15.8221%|52|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|full|2x|19.4885%|19.1786%|17.3577%|-15.0177%|202|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|full|3x|18.7371%|18.4194%|16.5579%|-15.3811%|202|
|strict_past_r775_plus_asset_turnover_ttm_high_w0p05|full|5x|17.2085%|16.8741%|14.9262%|-16.2098%|202|

## 标准验证

```json
{
  "schema_version": 1,
  "suite_version": "v1",
  "gbm": {
    "status": "complete",
    "path_count": 100,
    "scenarios": 4,
    "cost_multipliers": [
      2,
      3,
      5
    ],
    "same_path_benchmark": true,
    "deterministic_replay": true,
    "no_leverage": true,
    "max_exposure": 0.385,
    "summary": {
      "bear": {
        "excess_p05": -0.061085,
        "excess_p50": 0.0221,
        "excess_p95": 0.107655,
        "positive_excess_ratio": 0.69,
        "mdd_p50": -0.042,
        "mdd_p95": -0.018895,
        "sharpe_p50": -0.685
      },
      "bull": {
        "excess_p05": -0.0775,
        "excess_p50": -0.03005,
        "excess_p95": 0.03542,
        "positive_excess_ratio": 0.256667,
        "mdd_p50": -0.0231,
        "mdd_p95": -0.0122,
        "sharpe_p50": 0.14
      },
      "high_volatility": {
        "excess_p05": -0.143275,
        "excess_p50": 0.0018,
        "excess_p95": 0.116165,
        "positive_excess_ratio": 0.51,
        "mdd_p50": -0.0521,
        "mdd_p95": -0.023695,
        "sharpe_p50": -0.265
      },
      "neutral": {
        "excess_p05": -0.07423,
        "excess_p50": 0.0,
        "excess_p95": 0.069745,
        "positive_excess_ratio": 0.5,
        "mdd_p50": -0.0316,
        "mdd_p95": -0.0155,
        "sharpe_p50": -0.27
      }
    },
    "cost_summary": {
      "2": {
        "annual_return_p50": -0.01205,
        "mdd_p50": -0.03545,
        "excess_p50": -0.0021
      },
      "3": {
        "annual_return_p50": -0.01455,
        "mdd_p50": -0.0359,
        "excess_p50": -0.00195
      },
      "5": {
        "annual_return_p50": -0.0195,
        "mdd_p50": -0.0367,
        "excess_p50": -0.0017
      }
    },
    "constraints": {
      "complete": true,
      "errors": []
    },
    "observation_count": 2400
  },
  "parameter_mc": {
    "status": "fixed_frozen",
    "reason": "Single fixed 0.05 blend weight inherited from R794; no parameter search."
  },
  "artifacts": [
    {
      "kind": "gbm_distribution",
      "path": "r809_strict_past_asset_turnover_gbm_distribution.png",
      "sha256": "fddfd5d5bd40833b1ca3e952f080abd38334a76f9c32a3390b5b40facfc9f87e"
    },
    {
      "kind": "gbm_constraints",
      "path": "r809_strict_past_asset_turnover_gbm_constraints.png",
      "sha256": "91438aae010f8fb35f3293b5f403b6f4aa6a2081f7c252cc1b7acce8cfdc4cf1"
    }
  ]
}
```
