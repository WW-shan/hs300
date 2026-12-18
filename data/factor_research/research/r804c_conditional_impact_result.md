# R804C 固定池撮合与宏观校准影响

固定 R630 当前283池与2026-11-05截止；该历史样本有幸存者偏差，不构成独立前向样本外证据。
T轴只比较旧/修复撮合，固定R714/R775评分、成员池、窗口和配置；M轴只比较原全训练阈值与R707严格过去252个有限观测阈值，固定修复撮合及其他输入。
R577A宏观配对曾使用validation；严格过去阈值不能恢复独立OOS。
结果不要求收益改善或验证转正；不激活版本、不建账户、不生成目标/订单、不采集前向数据、不创建任务。
宏观为 reconstruction_proxy。旧端使用固定 Git 对象，manifest 记录宿主运行时，每条结果另记实际模拟器摘要。

旧端强制期末平仓。修复后未平仓只估值，盈亏比与利润因子仅含闭合交易。详细现金、估值来源、待退出意图见结果 JSON，曲线与交易按 run_id 收录。

|版本|组合|窗口|成本|年化|价格超额|全收益超额|最大回撤|闭合交易|
|---|---|---|---|---:|---:|---:|---:|---:|
|legacy|static13_cq|f1|2x|21.453%|27.328%|23.782%|-5.835%|32|
|legacy|static13_cq|f2|2x|8.876%|21.275%|18.921%|-10.183%|42|
|legacy|static13_cq|f3|2x|46.245%|29.298%|25.490%|-9.882%|48|
|legacy|static13_cq|full|2x|19.107%|18.794%|16.952%|-15.587%|195|
|legacy|static13_cq|full|3x|18.347%|18.025%|16.142%|-16.058%|195|
|legacy|static13_cq|full|5x|16.916%|16.578%|14.613%|-16.920%|195|
|legacy|static13_cq|train|2x|30.075%|30.609%|28.566%|-11.115%|117|
|legacy|static13_cq|train|3x|29.271%|29.808%|27.745%|-11.236%|117|
|legacy|static13_cq|validation|2x|12.114%|-15.256%|-18.950%|-6.518%|40|
|legacy|static13_cq|validation|3x|11.268%|-16.045%|-19.730%|-6.521%|40|
|legacy|static13_cq|recent|2x|-1.995%|7.188%|4.898%|-16.586%|51|
|legacy|static13_cq|recent|3x|-2.635%|6.547%|4.257%|-16.862%|51|
|legacy|static13_cq_r769_r768_equal_blend|f1|2x|24.622%|30.572%|26.995%|-6.675%|33|
|legacy|static13_cq_r769_r768_equal_blend|f2|2x|15.383%|27.842%|25.482%|-13.186%|49|
|legacy|static13_cq_r769_r768_equal_blend|f3|2x|43.237%|26.290%|22.486%|-8.522%|49|
|legacy|static13_cq_r769_r768_equal_blend|full|2x|23.011%|22.736%|21.090%|-14.342%|208|
|legacy|static13_cq_r769_r768_equal_blend|full|3x|22.238%|21.955%|20.273%|-14.557%|208|
|legacy|static13_cq_r769_r768_equal_blend|full|5x|20.601%|20.302%|18.539%|-15.126%|208|
|legacy|static13_cq_r769_r768_equal_blend|train|2x|32.049%|32.576%|30.582%|-10.804%|124|
|legacy|static13_cq_r769_r768_equal_blend|train|3x|31.175%|31.705%|29.690%|-11.182%|124|
|legacy|static13_cq_r769_r768_equal_blend|validation|2x|18.782%|-9.018%|-12.784%|-6.897%|40|
|legacy|static13_cq_r769_r768_equal_blend|validation|3x|17.850%|-9.891%|-13.647%|-6.974%|40|
|legacy|static13_cq_r769_r768_equal_blend|recent|2x|-0.670%|8.515%|6.226%|-16.860%|51|
|legacy|static13_cq_r769_r768_equal_blend|recent|3x|-1.352%|7.832%|5.542%|-17.155%|51|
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
|current|static13_cq_r769_r768_equal_blend|f1|2x|24.622%|30.572%|26.995%|-6.675%|33|
|current|static13_cq_r769_r768_equal_blend|f2|2x|15.383%|27.842%|25.482%|-13.186%|49|
|current|static13_cq_r769_r768_equal_blend|f3|2x|43.237%|26.290%|22.486%|-8.522%|49|
|current|static13_cq_r769_r768_equal_blend|full|2x|23.011%|22.736%|21.090%|-14.342%|208|
|current|static13_cq_r769_r768_equal_blend|full|3x|22.238%|21.955%|20.273%|-14.557%|208|
|current|static13_cq_r769_r768_equal_blend|full|5x|20.601%|20.302%|18.539%|-15.126%|208|
|current|static13_cq_r769_r768_equal_blend|train|2x|32.049%|32.576%|30.582%|-10.804%|124|
|current|static13_cq_r769_r768_equal_blend|train|3x|31.175%|31.705%|29.690%|-11.182%|124|
|current|static13_cq_r769_r768_equal_blend|validation|2x|18.782%|-9.018%|-12.784%|-6.897%|40|
|current|static13_cq_r769_r768_equal_blend|validation|3x|17.850%|-9.891%|-13.647%|-6.974%|40|
|current|static13_cq_r769_r768_equal_blend|recent|2x|-0.670%|8.515%|6.226%|-16.860%|51|
|current|static13_cq_r769_r768_equal_blend|recent|3x|-1.352%|7.832%|5.542%|-17.155%|51|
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
