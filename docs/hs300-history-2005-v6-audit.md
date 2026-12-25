# 沪深 300 历史成分日线核验 v6

[Issue #12](https://github.com/WW-shan/hs300/issues/12) 的离线快照覆盖 2005-04-08 至 2017-12-29。重建表共 48 个公告编号，606 次调入、606 次调出，按 50 个生效日重放。3,098 个交易日每天均有 300 个不重复的核对位置，共涉及 744 个股票代码。仓库只存放脚本、[来源清单](hs300-history-2005-v6-sources.json)和核验说明。原始材料与快照保存在仓库外，未导入线上行情库、当前成分服务或冻结研究。

| 状态 | 位置数 | 判定依据 |
| --- | ---: | --- |
| `observed` | 889,697 | 新浪不复权日线 889,375 条，旧上港集箱有量报价 322 条 |
| `halted` | 39,691 | BaoStock 明确停牌且成交量为零 39,635 + 7 条，另有旧上港集箱全日停牌证据 49 条 |
| `merger_transition` | 4 | 旧股终止上市至新股上市前的交易日 |
| `pending_replacement` | 8 | 退市股移除后至替补加入前的空位 |
| `unknown` | 0 | 按这份重建表逐日对齐后，无待分类位置 |
| 合计 | 929,400 | 仅 `observed` 填写原价和成交量，其他位置的 OHLCV 全为空 |

**使用限制**  名单是 `reconstruction_proxy`。核对位置包含空位，不能据此假定每天有 300 只可交易证券。600018 有 2,625 个位置已区分新旧身份，另有 4 个过渡位置。排除 8 个待补位位置后，其他 743 个代码共 926,763 个位置仍为 `unverified`。全部行均为 `return_chaining_allowed=false`。证券身份和换股比例需要另行核验，禁止直接跨身份串接收益。官方逐日名单、历史备选排名及全部企业行为仍缺少独立验证。

## 相比 v4 的变动

与[上次核验](hs300-history-2005-v3-audit.md)的 11 列逐行比较，929,010 行完全一致。余下 390 个位置包括旧上港集箱 375 个、2009 年两只钢企退市后 6 个和另行更正生效日的 9 个。原 59 个 `unknown` 分别落实为 49 个全日停牌、4 个换股过渡和 6 个待补位。两条成交量为 NULL 的退市日记录仍被拒绝。

### 上港集箱 600018

| 全日停牌区间（含首尾） | 交易日 | 来源清单中的原件编号 |
| --- | ---: | --- |
| 2005-04-18 | 1 | 20050418 |
| 2005-06-20 至 07-04 | 11 | 15532976、15585155 |
| 2005-07-28 至 08-19 | 17 | 15585170、15788977 |
| 2006-03-24 | 1 | 20060324 |
| 2006-05-30 至 06-05 | 5 | 17199032、20060530、17248593、20060606 |
| 2006-08-07 | 1 | 17669697、20060807 |
| 2006-09-26 至 10-19 | 13 | 18374067、18470807 |

[公司公告 2006-007](https://static.cninfo.com.cn/finalpage/2006-05-30/17199032.PDF) 明确自 5 月 30 日停牌。[当日《上海证券报》](https://paper.cnstock.com/html/2006-05/30/content_38569.htm)列出当日停牌一天和 5 月 31 日起连续停牌。[6 月 6 日停牌表](https://paper.cnstock.com/html/2006-06/06/content_93756.htm)明确连续停牌至 6 月 5 日，6 月 6 日仅停一小时。Yahoo 5 月 30 日的四价与前日相同，成交量 39,227 股与公告冲突，予以排除。保留 6 月 6 日的有量报价。

旧股 322 条有量报价直接取自 Yahoo chart 的 `quote` 字段，价格按人民币分取整，成交量使用原始股数，取消 v4 按新股重叠期比例缩放的做法。与腾讯[2005 年](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600018,day,2005-01-01,2005-12-31,320,)和[2006 年](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600018,day,2006-01-01,2006-12-31,320,)不复权日线逐行核对，日期、四价和按每手 100 股换算的成交量全部吻合。

[换股实施公告](https://static.cninfo.com.cn/finalpage/2006-09-22/18374067.PDF)列明 9 月 25 日为最后交易日。旧股[自 10 月 20 日终止上市](https://static.cninfo.com.cn/finalpage/2006-10-19/18470807.PDF)，新股[于 10 月 26 日上市](https://static.cninfo.com.cn/finalpage/2006-10-24/18530159.PDF)。10 月 20、23、24、25 日使用 `600018.SH:transition`，前后分别使用 `600018.SH:legacy` 和 `600018.SH`。[中证公告 84](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=84) 将合并后新公司与备选公司的排名列为判断依据。未取得当时排名，重建采用保留位置、单列过渡期的处理。

### 退市与替补

[调样表说明](hs300-history-2005.md)列出调整公告和摘牌证据。重放先移除退市证券，再按替补加入日增加新证券。在等待补位的日期，`replay()` 返回 298 个代码，快照另外保留两个空位，用原代码和 `:pending_replacement` 后缀标明。构建器拒绝给空位或换股过渡位置写入报价和停牌记录。

| 生效日 | 调整及核对 |
| --- | --- |
| 2008-03-18 | [公告 38](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=38) 按东方锅炉退市日调出 600786、调入 000301。03-11 至 03-17 的 5 个交易日保留旧股停牌，剔除 5 条提前计入的 000301 报价。 |
| 2009-12-29、2010-01-04 | [公告 1335](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=1335) 规定提前退市时先剔除两只旧股。600001、600357 从 12-29 起退出，12-29 至 12-31 留下 6 个空位，600246、600312 在定期调整日加入。 |
| 2015-05-20、05-21 | [公告 6802](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=6802) 确定替补关系，未单列次日调入。601299 和 600832 于 05-20 退市。深交所归档的南方 300 ETF（159925）[05-20 清单](https://reportdocs.static.szse.cn/files/text/etf/ETF15992520150520.txt)仍列旧股，[05-21 清单](https://reportdocs.static.szse.cn/files/text/etf/ETF15992520150521.txt)已换成 300003 和 000738。05-20 提前计入这两只会多出 49,358,385 股，排除后与 BaoStock 指数值相差 19 股。基于两项旁证，将加入日推定为 05-21，05-20 保留 2 个空位。 |
| 2017-02-14 | [公告 4794](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=4794) 明确武钢股份退市日。[02-13 清单](https://reportdocs.static.szse.cn/files/text/etf/ETF15992520170213.txt)仍列 600005，[02-14 清单](https://reportdocs.static.szse.cn/files/text/etf/ETF15992520170214.txt)改列 600549。02-10、02-13 采用旧股停牌，剔除 2 条提前计入的报价。 |

补入的 7 条停牌均满足 BaoStock `tradestatus=0` 且 `volume=0`。退市日的空成交量不属于这 7 条。

## 交叉核验与仍有差异的日期

- 查验 744 个代码的上市与退市区间，除单独拆分的旧上港集箱外，所有有量报价和停牌日均在相应区间内。这项检查无法识别所有借壳、合并和代码复用。
- BaoStock 历史名单共查询 677 次，39 次无记录。按响应的 `updateDate` 去重得 610 个日期，剔除交易日历外的 41 个，剩下 569 个。其中 450 个代码集合完全一致，另 119 个（2006-01-09 至 2008-06-30）仅有一对差异，接口列 601607，重建表列当时的 600849。保留历史代码，不将后续代码的价格回填。周度名单和 ETF 清单只作旁证。
- 每天对 `observed` 的 `volume_lots` 乘 100，还原到整数股再求和，与新浪 `sh000300` 的成交股数比较。3,050 天绝对差额不超过 2,535 股，另外 48 天差额均超过 20,000 股。汇总差额只用于定位需要核查的日期，未据此增删股票、填平差额或伪造停牌。
- 2005 年有 46 天出现较大差异。将这些日期的差额与前一交易日没有报价、当日恢复报价的股票成交量进行组合比对，45 天能在 100 股内找到匹配。剩余的 10 月 28 日，快照比指数多 33,657,530 股。根据 `baostock_checks.csv`，10 月 27 日复牌的 000630 和 10 月 28 日复牌的 000983 在 28 日分别成交 10,997,454 和 22,660,103 股，合计比差额多 27 股。此处扩大了复牌日期范围，组合匹配不能证明当时的指数处理规则。
- 2006-04-28 的 299 只可比股票成交量合计 4,070,526,942 股，与 BaoStock 一致。加上旧上港集箱 9,708,578 股后为 4,080,235,520 股，比指数的 4,080,185,800 股多 49,720 股。新浪中证 100（000903）和中证 200（000904）的成交股数之和也比沪深 300 多 49,720 股。
- 2010-01-25 的 300 个代码与 BaoStock 同日名单完全一致。快照合计 5,227,092,539 股，新浪指数为 5,684,917,200 股，差 457,824,661 股。BaoStock 逐股合计 5,227,092,536 股，指数为 5,684,917,100 股，差 457,824,564 股。两种来源均有差额，原因未确定。

## 在隔离目录复现

以 Python 3.11 和 Polars 1.44.2 从仓库根目录执行。`D` 指向独立的本地证据包，必须保留原始字节。包内需要 [v4](hs300-history-2005-v3-audit.md) 合并输入目录 `base-v4`、`seed` 下的[两份固定版本 CSV](hs300-history-2005.md)、Yahoo 归档与其来源记录，以及 `notices` 下的 31 份原件和 `checks` 下的 14 份核对资料。文件名对应[来源清单](hs300-history-2005-v6-sources.json)的键。只凭 Git 仓库无法复现归档字节。旧调样表及 v4 构建脚本以提交 `3292f2d7` 为准。

```bash
set -eu
: "${D:?请将 D 设为本地证据包目录}"
OUT="$(mktemp -d)"
mkdir "$OUT/seed"
cp "$D/seed/csi300_membership_intervals.csv" "$D/seed/csi300_adjustment_events.csv" "$OUT/seed/"
backend/.venv/bin/python scripts/prepare_hs300_history_2005.py --source "$OUT/seed" --seed
backend/.venv/bin/python scripts/reconcile_hs300_history_2005.py \
  --base "$D/base-v4" --seed "$OUT/seed" --checks "$D/checks" --notices "$D/notices" \
  --archive "$D/yahoo_unknown.csv.gz" --sidecar "$D/yahoo_unknown_sources.json" \
  --output "$OUT/inputs"
backend/.venv/bin/python scripts/prepare_hs300_history_2005.py \
  --source "$OUT/inputs" --output "$OUT/snapshot"
```

合并脚本校验输入摘要，构建器按日检查名单、证券身份和报价冲突。两个脚本都拒绝覆盖已有输出。`inputs/sources.json` 绑定日历、名单、行情和停牌文件，`snapshot/manifest.json` 记录输入输出摘要、位置计数和身份限制。`gaps.csv` 逐行保留所有非报价位置。独立运行两次后，`seed`、`inputs`、`snapshot` 中的 15 个文件均逐字节一致。

| 文件 | SHA-256 |
| --- | --- |
| inputs/bars.parquet | 682ab588b1ce2e064ccb008f02c554c3c16e4d68a6726611e27a99f559b7cad7 |
| inputs/calendar.csv | 2e987520336e960a97ff438da70c8817ca6f1c06d34ade8f548b9d35f83ef644 |
| inputs/events.csv | d19db106847034721ca9c1db1e573d0a1f9f97a537ae33b4a2b87e262c643130 |
| inputs/halts.csv | b1920b2cc3a71d4480cc87cf55610704fffc97eaeaf33d2ef4dea22be643508e |
| inputs/initial.csv | 77e034c058e04d376b7e47cda7cfc0494fe9e8aec8691540992197f7fd1ce6af |
| inputs/sources.json | dc9763de72d6e9fa9ced70ceb63cdbb80da3608cb9de136f22fb3d5f5d44bca2 |
| snapshot/coverage.csv | 47b192c866d74fb3fea62b56dd320fa88a26c5808a88addc696cb334371d6a71 |
| snapshot/daily.parquet | c648d88b4055f5310b0aff89fbc09bbc38f160e0fb7bf7b4b3742217ba3c99f6 |
| snapshot/gaps.csv | ae90e564f42879264596588b419ec5d280e1685ff6339334b66d3c4bfd6f9d8e |
| snapshot/manifest.json | 2a466eb425347275d19848c28fea5a3dcb9b961f1faec4f1ed5aabb12324895e |
