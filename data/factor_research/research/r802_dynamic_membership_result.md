# R802 历史成员与固定池敏感性

已知 R775、R800、R801/A 和 R804C 结果。宏观配对用过验证期，财务修订、成员、行业、证券名称和宏观均非严格 PIT，不作独立验证。
R797 补价实际为腾讯 hfq 按末端原价重锚，原清单 qfq 标签不准确。缺价不回填。证券状态和涨跌停依赖本地快照。
缺完整历史股本。动态池总股本全空，市值下限按共享引擎跳过，原283基础过滤逐格等价。换手缺失不倒填。两只缺行业的股票沿用原策略默认处理。
组合差异包含覆盖和交易路径影响，不能识别单独的幸存者偏差。不选参、不激活、不生成账户目标。

current 为固定 R714，past252 为固定修正 R775，dynamic 为对应的历史成员重算。固定曲线及成交见 R804C。未平仓只估值，盈亏比与利润因子仅含闭合交易。详细现金、估值来源、待退出意图见结果 JSON，曲线与交易按 run_id 收录。

|版本|组合|窗口|成本|年化|价格超额|全收益超额|最大回撤|闭合交易|
|---|---|---|---|---:|---:|---:|---:|---:|
|current|static13_cq|f1|2x|21.453%|27.328%|23.782%|-5.835%|32|
|current|static13_cq|f2|2x|8.876%|21.275%|18.921%|-10.183%|42|
|current|static13_cq|f3|2x|46.245%|29.298%|25.490%|-9.882%|48|
|current|static13_cq|full|2x|19.107%|18.794%|16.952%|-15.587%|195|
|current|static13_cq|full|3x|18.347%|18.025%|16.142%|-16.058%|195|
|current|static13_cq|full|5x|16.916%|16.578%|14.613%|-16.920%|195|
|current|static13_cq|train|2x|30.075%|30.609%|28.566%|-11.115%|117|
|current|static13_cq|train|3x|29.271%|29.808%|27.745%|-11.236%|117|
|current|static13_cq|validation|2x|12.114%|-15.256%|-18.950%|-6.518%|40|
|current|static13_cq|validation|3x|11.268%|-16.045%|-19.730%|-6.521%|40|
|current|static13_cq|recent|2x|-1.995%|7.188%|4.898%|-16.586%|51|
|current|static13_cq|recent|3x|-2.635%|6.547%|4.257%|-16.862%|51|
|past252|static13_cq_r769_r768_equal_blend|f1|2x|10.895%|16.519%|13.082%|-9.216%|38|
|past252|static13_cq_r769_r768_equal_blend|f2|2x|8.266%|20.659%|18.306%|-15.368%|51|
|past252|static13_cq_r769_r768_equal_blend|f3|2x|50.199%|33.255%|29.442%|-7.997%|51|
|past252|static13_cq_r769_r768_equal_blend|full|2x|16.742%|16.403%|14.427%|-14.988%|206|
|past252|static13_cq_r769_r768_equal_blend|full|3x|16.027%|15.679%|13.661%|-15.313%|206|
|past252|static13_cq_r769_r768_equal_blend|full|5x|14.455%|14.089%|11.971%|-15.920%|206|
|past252|static13_cq_r769_r768_equal_blend|train|2x|26.375%|26.924%|24.785%|-9.949%|126|
|past252|static13_cq_r769_r768_equal_blend|train|3x|25.596%|26.148%|23.989%|-10.217%|126|
|past252|static13_cq_r769_r768_equal_blend|validation|2x|20.915%|-7.017%|-10.805%|-7.230%|41|
|past252|static13_cq_r769_r768_equal_blend|validation|3x|20.007%|-7.869%|-11.648%|-7.261%|41|
|past252|static13_cq_r769_r768_equal_blend|recent|2x|-2.480%|6.701%|4.411%|-17.517%|52|
|past252|static13_cq_r769_r768_equal_blend|recent|3x|-3.185%|5.996%|3.705%|-17.789%|52|
|dynamic|static13_cq|f1|2x|17.459%|23.239%|19.734%|-6.085%|33|
|dynamic|static13_cq|f2|2x|8.295%|20.688%|18.335%|-11.601%|46|
|dynamic|static13_cq|f3|2x|36.894%|19.948%|16.153%|-10.079%|48|
|dynamic|static13_cq|full|2x|12.652%|12.263%|10.023%|-18.208%|197|
|dynamic|static13_cq|full|3x|11.968%|11.570%|9.281%|-18.631%|197|
|dynamic|static13_cq|full|5x|10.525%|10.107%|7.710%|-19.458%|197|
|dynamic|static13_cq|train|2x|20.687%|21.264%|18.962%|-10.103%|119|
|dynamic|static13_cq|train|3x|19.956%|20.536%|18.212%|-10.195%|119|
|dynamic|static13_cq|validation|2x|12.262%|-15.117%|-18.813%|-3.804%|40|
|dynamic|static13_cq|validation|3x|11.354%|-15.965%|-19.651%|-3.804%|40|
|dynamic|static13_cq|recent|2x|-6.532%|2.642%|0.350%|-18.611%|53|
|dynamic|static13_cq|recent|3x|-7.208%|1.965%|-0.327%|-18.927%|53|
|dynamic|static13_cq_r769_r768_equal_blend|f1|2x|4.936%|10.416%|7.044%|-13.111%|38|
|dynamic|static13_cq_r769_r768_equal_blend|f2|2x|14.196%|26.644%|24.286%|-10.246%|51|
|dynamic|static13_cq_r769_r768_equal_blend|f3|2x|35.999%|19.054%|15.260%|-8.110%|50|
|dynamic|static13_cq_r769_r768_equal_blend|full|2x|13.704%|13.328%|11.161%|-14.450%|208|
|dynamic|static13_cq_r769_r768_equal_blend|full|3x|12.951%|12.566%|10.347%|-14.738%|208|
|dynamic|static13_cq_r769_r768_equal_blend|full|5x|11.452%|11.047%|8.720%|-15.425%|208|
|dynamic|static13_cq_r769_r768_equal_blend|train|2x|20.146%|20.725%|18.407%|-13.111%|127|
|dynamic|static13_cq_r769_r768_equal_blend|train|3x|19.317%|19.901%|17.557%|-13.323%|127|
|dynamic|static13_cq_r769_r768_equal_blend|validation|2x|16.730%|-10.940%|-14.684%|-6.451%|43|
|dynamic|static13_cq_r769_r768_equal_blend|validation|3x|15.835%|-11.777%|-15.512%|-6.451%|43|
|dynamic|static13_cq_r769_r768_equal_blend|recent|2x|-6.488%|2.687%|0.395%|-19.247%|53|
|dynamic|static13_cq_r769_r768_equal_blend|recent|3x|-7.147%|2.026%|-0.266%|-19.541%|53|
