# R675 / R675A vwap_bias low raw 0.05 审计

R675 在固定 K7/R659A equal p10/c3 基线上新增 `vwap_bias` low raw 0.05，完成
12 条正式历史 run；发布前标准分析路径因共享 helper 名称引用错误失败，attempt 与
候选 manifest 保留。R675A 从 12 条候选 manifest 和 12 条 R673 equal control
manifest 做确定性非证据 replay，不新增正式 run/manifest、不重选参数。

- R675 attempt SHA-256：`b0614b601c311ca6d446eacd582e115ab783a1137a6be46751e562ed1b1fa16f`
- R675A result SHA-256：`827a075efeab8a7646e82d1be8f2250dd9c23084806c11577b0324dfcbc789c7`
- ledger：`lr_0db07ace0780466ea974a354`
- conclusion：`diagnostic_only`；active=null；selected_variant=null；validation not_run
- R675A 的 replay run 条目按恢复结果保留 `score_binding=null`；固定 score/matrix 绑定以 R675/R675A 冻结预注册为准，不用 replay 结果重写。

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | excess Sharpe | MDD |
| --- | ---: | ---: | ---: | ---: | ---: |
| equal control | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% |
| vwap_bias low raw 0.05 | 21.0278% | 20.7334% | 1.3546 | 1.2760 | -13.7525% |

train F1/F2/F3 平均增量年化超额 `-4.0207pp`，三折复合增量 `-14.8074%`；没有
train winner，validation 不进入确认。因子 coverage=1.0、definition fingerprint
`sha256:996e83aa...19dc`，完整源码与配置绑定均通过；失败只发生在恢复前的发布分析
路径，不能把 replay 结果误报为新样本。

这是负知识：vwap_bias low raw 0.05 不能加入 active 因子集；同轴
`cf_price_position` 的统计线索没有转化为成本后组合收益。不扩 high、0.10、残差、
blend 或状态后缀。固定 283 当前成分池的幸存者/选择偏差继续披露。
