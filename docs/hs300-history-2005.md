# 沪深 300 历史日线补齐（2005–2017）

这两个命令为 [#12](https://github.com/WW-shan/hs300/issues/12) 生成独立的本地数据快照，供核验 2018 年前的成员与原始日线。它们不写线上数据库、不覆盖 R797、不改变当前成分服务，也不执行回测。按[研究标准 §1.7](research-standard.md)取得数据使用授权后再联网，使用有 Polars 1.44 和 AkShare 的后端 Python 环境。所有输入和输出均存放在仓库外。

## 1. 重建历史名单

在空目录中准备[固定版本的两份 CSV](https://github.com/dongzhaohe321418-lab/csi300-spmo-index/tree/c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830/data/processed)，保留原始字节。脚本校验文件摘要，只取首日名单和区间内已生效的 606 组调入调出。下列命令从仓库根目录运行。

```bash
D="$(mktemp -d)"
BASE="https://raw.githubusercontent.com/dongzhaohe321418-lab/csi300-spmo-index/c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830/data/processed"
for name in csi300_membership_intervals.csv csi300_adjustment_events.csv; do
  curl -fsSL "$BASE/$name" -o "$D/$name" || exit 1
done
python scripts/prepare_hs300_history_2005.py --source "$D" --seed
```

生成 `initial.csv`、`events.csv` 和 `symbols.txt`。构建时再次核对前两份文件的字节摘要，须保留脚本生成的换行和顺序。同一生效日批量换股，不能在公告后的下一交易日提前换股。以下三份公告需按摘牌日调整。

- [公告 92](https://www.szse.cn/disclosure/notice/t20060414_499565.html) 要求依摘牌顺序调入。深市三只于 [2006-04-21](https://finance.sina.cn/sa/2006-04-20/detail-ikkntiam0137695.d.html) 退出，600002 于 [04-24](https://finance.sina.cn/sa/2006-04-21/detail-ikknscsi3299872.d.html) 退出，最后调入 600627。
- [公告 792](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=792) 的百联股份于 [2011-08-23](https://www.sse.com.cn/aboutus/publication/factbook/documents/c/10170570/files/9a7b8e0d00e84d358d02fbba056f7bda.pdf#page=117) 终止上市。
- [公告 6802](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=6802) 的[中国北车](https://www.sse.com.cn/disclosure/announcement/general/c/c_20150910_3979290.shtml)及[东方明珠](https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=1791695&stockid=600832) 均于 2015-05-20 摘牌。

历史名单标记为 `reconstruction_proxy`。每天保留 300 个核对位置不代表当日确有 300 只可交易。尤其[公告 1335](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=1335) 有提前退出条款，2009 年末两只股票的退出与补入间隔仍需核查。600018 在 2006-10-26 [换股上市](https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=178143&stockid=600018)前后分别标识，不能将两段价格直接相除计算收益。其他重组需另审。

## 2. 取得日线

如已有不复权日线，可直接提供 `bars.parquet`，列为 date（日期或 ISO 文本）、code（六位文本）、open、high、low、close（元）、volume（股）。缺行情留空行位由名单左连接生成，不要填充零价格或停牌前收盘。

可逐只从新浪历史接口获取。新浪失败时，新版本脚本会尝试 AkShare 东方财富历史接口。首次可用短名单试查。采集只写各证券 CSV 与 sidecar，记录实际来源、来源参数、统一请求参数、逐源尝试结果、时间和摘要；东方财富接口的成交量按手转换为股。全部来源失败时返回非零。并发运行时，同一代码的缓存恢复、读取、拉取和写入会串行处理；每个代码的锁文件会保留，进程退出后由操作系统释放锁，锁文件本身不表示仍有任务占用。重试跳过已校验的缓存；如果新版本脚本运行期间中断，脚本会依据同目录的 CSV pending 事务标记清理本次写入的残留并重新采集，标记或目标文件为符号链接、摘要不一致时会保留文件并失败，供人工检查。旧版本遗留且没有 pending 标记的孤立文件不会自动删除，需人工核实后移走再重试。源端缺失的退市股不能当作停牌。离线导出要求请求清单内每份缓存均通过校验。若部分证券在来源端无数据，应保留失败清单，核实后另用可得证券列表导出，最终仍按完整名单对齐。

```bash
python scripts/fetch_hs300_history_2005.py --symbols "$D/symbols.txt" --cache "$D/cache"
python scripts/fetch_hs300_history_2005.py --symbols "$D/symbols.txt" --cache "$D/cache" --export "$D/bars.parquet"
```

## 3. 对齐与验收

构建前必须填写 sources.json。顶层 schema_version 必须为 1，sources 必须准确包含 membership、calendar、bars 和 halts 四项。每项都要有来源标识 origin、实际获取或核验时间 retrieved_at_utc（带 UTC 时区）、请求参数对象 request_params、完整覆盖范围 coverage、缺失原因列表 missing_reasons，以及 input_sha256 对象。成员项绑定 initial.csv 与 events.csv，其余三项分别绑定日历、行情和停牌文件。哈希应针对输入原始字节计算，不能用样例值或后续重写过的副本。来源不明或获取时间未知时应先补齐来源记录，构建器会拒绝发布。原文件和逐代码采集 sidecar 都应保留。

这些字段和摘要只证明输入字节与填写的来源声明相互绑定，不会认证声明中的来源真实、请求参数完整，也不会把 unknown 缺口自动对应到 missing_reasons。请保留原始下载记录并人工核对来源、参数、覆盖和缺失原因。构建器会拒绝不属于当日成分名单或日历的额外行情/停牌行，避免它们被关联时静默丢弃。

输出 manifest 包含 source_metadata_sha256、每个输入文件的摘要和 security_identity 状态计数。身份只对 600018 在 2006-10-26 前后的换股作了明确拆分，其他证券标记为 unverified。此快照不生成收益序列，manifest 中 return_chaining_allowed 始终为 false。证券身份未核实时不得跨日期串接收益。

从已有的 000300 指数日线导出单列 `calendar.csv`（表头 date，按北京时间升序）。校验范围是 2005-04-08 至 2017-12-29 的 3,098 个交易日。下面演示用新浪指数日期生成日历。没有独立停牌证据时只写 `halts.csv` 表头。如有 BaoStock 的日线交易状态等证据，仅写明确停牌且无成交的 date,code，冲突须先核查或隔离。用 `sources.json` 记录实际来源、请求参数、获取时间、缺失原因、原件摘要及补充口径，保留原始文件和各代码 sidecar。

```bash
python - "$D" <<'PY'
import sys
from pathlib import Path
import akshare as ak
d = Path(sys.argv[1])
df = ak.stock_zh_index_daily(symbol="sh000300")
days = sorted(str(x)[:10] for x in df.date if "2005-04-08" <= str(x)[:10] <= "2017-12-29")
with (d/"calendar.csv").open("x") as f:
    f.write("date\n" + "\n".join(days) + "\n")
with (d/"halts.csv").open("x") as f:
    f.write("date,code\n")
print("Calendar and empty halt file prepared. Write schema_version=1 sources metadata only after recording each input's actual source, UTC acquisition time, parameters, coverage, missing reasons and SHA-256.")
PY
# Write and review sources.json using the schema described above. Include the
# SHA-256 of each input file under its source record. Do not invent timestamps.
python scripts/prepare_hs300_history_2005.py --source "$D" --output "$D-snapshot"
```

输出包括 `daily.parquet`（929,400 个位置，原价和成交量手数，每手 100 股）、`coverage.csv`（每日计数）、`gaps.csv`（逐项缺口）和 `manifest.json`（文件摘要、来源与汇总）。每行状态为 observed、halted 或 unknown，后两类价格为空。输出目录必须全新。仅凭有价不能认定可成交，复权、企业行为、财报可用时间和策略预热均需另行核验。
