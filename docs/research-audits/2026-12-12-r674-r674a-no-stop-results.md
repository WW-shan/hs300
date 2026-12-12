# R674 / R674A K7 no-stop 机制消融审计

R674 冻结预注册完成 12 条 no-stop 正式历史 run 后，在发布前标准分析路径中因
`_cost_view` 引用错误失败；原始 attempt 与 12 个 candidate manifest 保留。R674A
从 R674 candidate 12 条和 R673 equal control 12 条 manifest 做确定性非证据 replay，
不新增正式 run/manifest，不重选参数，逐条匹配 config、summary、stats 和交易数。

- R674 attempt SHA-256：`0bc1a1b7ed36d160edc0b22f00866925d9440af05760bb3cb86bf7d2d7ad0948`
- R674A result SHA-256：`9a564a44827f6193e46f0df65cbdfa576dd01e14f362a5b3470e47674c9672c2`
- ledger：`lr_e05d1011c9e444c69223fb51`
- conclusion：`diagnostic_only`；active=null；selected_variant=null；validation not_run
- 12 条 no-stop candidate manifest 的 `stop_loss` 明确为 null，replay 中 stop_loss exit 数为 0。

full 2x：

| variant | 年化收益 | 年化超额 | Sharpe | excess Sharpe | MDD |
| --- | ---: | ---: | ---: | ---: | ---: |
| equal stop -12% | 22.1701% | 21.8867% | 1.4066 | 1.3508 | -13.2072% |
| equal no-stop | 20.8380% | 20.5418% | 1.3109 | 1.2699 | -17.0832% |

train F1/F2/F3 平均增量年化超额 `-0.1903pp`，三折复合增量 `-0.9289%`，两项
收益资格均为负；no-stop 同时把 full MDD 从 -13.21% 扩大到 -17.08%，因此没有
收益补偿，不存在可进入 validation 的 winner。R674A 只关闭 R669 交易归因提出的
止损机制假说；不是 active、订单、纸面目标或独立 OOS。

后续不再扩 no-stop 阈值、止损网格、持有期、仓位或状态后缀；研究应转向新的
经济信息轴或已有冻结曲线的机制归因。固定 283 当前成分池的幸存者/选择偏差继续
披露。
