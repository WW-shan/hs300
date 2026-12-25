# 沪深 300 历史日线补齐（2005–2017）

本文的离线流程为 [#12](https://github.com/WW-shan/hs300/issues/12) 生成独立的本地数据快照，供核验 2018 年前的成员与原始日线。它们不写线上数据库、不覆盖 R797、不改变当前成分服务，也不执行回测。按[研究标准 §1.7](research-standard.md)取得数据使用授权后再联网，使用有 Polars 1.44 和 AkShare 的后端 Python 环境。所有输入和输出均存放在仓库外。

## 1. 重建历史名单

在空目录中准备[固定版本的两份 CSV](https://github.com/dongzhaohe321418-lab/csi300-spmo-index/tree/c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830/data/processed)，保留原始字节。脚本校验文件摘要，只取首日名单和区间内已生效的 606 次调入和 606 次调出。校正后共 1,212 行，分布在 50 个生效日。经核验的快照、复现命令和剩余限制见 [v6 审计](hs300-history-2005-v6-audit.md)。下列命令从仓库根目录运行。

```bash
D="$(mktemp -d)"
BASE="https://raw.githubusercontent.com/dongzhaohe321418-lab/csi300-spmo-index/c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830/data/processed"
for name in csi300_membership_intervals.csv csi300_adjustment_events.csv; do
  curl -fsSL "$BASE/$name" -o "$D/$name" || exit 1
done
python scripts/prepare_hs300_history_2005.py --source "$D" --seed
```

生成 `initial.csv`、`events.csv` 和 `symbols.txt`。构建时再次核对前两份文件的字节摘要，须保留脚本生成的换行和顺序。按生效日批量应用调整。以下事件需要结合退市日和替补加入日复核。

- [公告 92](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=92) 要求按摘牌顺序调入。深市三只于 [2006-04-21](https://finance.sina.cn/sa/2006-04-20/detail-ikkntiam0137695.d.html) 退出，600002 于 [04-24](https://finance.sina.cn/sa/2006-04-21/detail-ikknscsi3299872.d.html) 退出，最后调入 600627。
- [公告 38](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=38) 以[东方锅炉摘牌](https://static.cninfo.com.cn/finalpage/2008-03-14/37984997.PDF)为准。600786 和 000301 于 2008-03-18 换股。
- [公告 1335](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=1335) 单列提前剔除条款。[邯郸钢铁](https://static.cninfo.com.cn/finalpage/2009-12-26/57440115.PDF)和[承德钒钛](https://static.cninfo.com.cn/finalpage/2009-12-26/57440163.PDF)于 2009-12-29 退市，600246、600312 于 2010-01-04 定期调整时补入。
- [公告 792](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=792) 的百联股份于 [2011-08-23](https://www.sse.com.cn/aboutus/publication/factbook/documents/c/10170570/files/9a7b8e0d00e84d358d02fbba056f7bda.pdf#page=117) 终止上市。
- [公告 6802](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=6802) 的[中国北车](https://static.cninfo.com.cn/finalpage/2015-05-18/1201027135.PDF)及[东方明珠](https://static.cninfo.com.cn/finalpage/2015-05-18/1201027136.PDF)于 2015-05-20 退市。根据 ETF 申购赎回清单和成交量，重建时将 300003、000738 的加入日推定为 05-21。
- [公告 4794](https://www.csindex.com.cn/csindex-home/announcement/queryAnnouncementById?id=4794) 和[调整名单](https://oss-ch.csindex.com.cn/static/html/csindex/public/sseportal/upload/files/upload/20170209600005cons.xlsx)明确武钢股份 600005 于 2017-02-14 退市，由 600549 替补。

历史名单标记为 `reconstruction_proxy`。每天保留 300 个核对位置，包含退市后等待替补的空位和换股过渡位置。2006-10-20 上港集箱终止上市，10-26 上港集团上市，两者均使用 600018。构建器分别标记旧股、过渡期和新股，禁止跨身份拼接收益。其他重组需另审。

## 2. 取得日线

如已有不复权日线，可直接提供 `bars.parquet`，列为 date（日期或 ISO 文本）、code（六位文本）、open、high、low、close（元）、volume（股）。缺行情留空行位由名单左连接生成，不要填充零价格或停牌前收盘。

可逐只从新浪历史接口获取。采集器依次尝试 AkShare 新浪、AkShare 东方财富和新浪原始历史接口。首次可用短名单试查。采集只写各证券 CSV 与 sidecar，记录实际来源、来源参数、统一请求参数、逐源尝试结果、时间和摘要；东方财富接口的成交量按手转换为股。全部来源失败时返回非零。并发运行时，同一代码的缓存恢复、读取、拉取和写入会串行处理；每个代码的锁文件会保留，进程退出后由操作系统释放锁，锁文件本身不表示仍有任务占用。重试跳过已校验的缓存；如果新版本脚本运行期间中断，脚本会依据同目录的 CSV pending 事务标记清理本次写入的残留并重新采集，标记或目标文件为符号链接、摘要不一致时会保留文件并失败，供人工检查。旧版本遗留且没有 pending 标记的孤立文件不会自动删除，需人工核实后移走再重试。源端缺失的退市股不能当作停牌。离线导出要求请求清单内每份缓存均通过校验。若部分证券在来源端无数据，应保留失败清单，核实后另用可得证券列表导出，最终仍按完整名单对齐。

```bash
python scripts/fetch_hs300_history_2005.py --symbols "$D/symbols.txt" --cache "$D/cache"
python scripts/fetch_hs300_history_2005.py --symbols "$D/symbols.txt" --cache "$D/cache" --export "$D/raw-bars.parquet"
```

## 3. 对齐与验收

构建前必须填写 `sources.json`。使用已归档证据复现 v6 时，由[离线合并脚本](../scripts/reconcile_hs300_history_2005.py)校验原件并生成此文件。顶层 schema_version 必须为 1，sources 必须准确包含 membership、calendar、bars 和 halts 四项。每项都要有来源标识 origin、实际获取或核验时间 retrieved_at_utc（带 UTC 时区）、请求参数对象 request_params、完整覆盖范围 coverage、缺失原因列表 missing_reasons，以及 input_sha256 对象。成员项绑定 initial.csv 与 events.csv，其余三项分别绑定日历、行情和停牌文件。哈希应针对输入原始字节计算，不能用样例值或后续重写过的副本。来源不明或获取时间未知时应先补齐来源记录，构建器会拒绝发布。原文件和逐代码采集 sidecar 都应保留。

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
print("Calendar and empty halt file prepared.")
PY
```

采集器导出的 `raw-bars.parquet` 包含成分期外的报价。准备好日历后，按交易日和代码筛选，保留原始导出文件供核查。已有按成分期筛选的 `bars.parquet` 时跳过这一步。换股过渡期或待补位期间出现的冲突报价仍由构建器拒绝。

```bash
python - "$D" <<'PY'
import sys
from pathlib import Path
import polars as pl
sys.path.insert(0, "scripts")
from prepare_hs300_history_2005 import membership

d = Path(sys.argv[1])
keys = membership(d).select("date", pl.col("symbol").str.slice(0, 6).alias("code"))
raw = pl.read_parquet(d / "raw-bars.parquet")
bars = raw.join(keys, on=["date", "code"], how="semi").sort("date", "code")
with (d / "bars.parquet").open("xb") as f:
    bars.write_parquet(f)
print(f"Kept {bars.height} of {raw.height} quotes")
PY
```

仅使用采集器导出的报价和空停牌表时，未覆盖的位置会保留为 `unknown`。复现 v6 的补价和停牌分类请使用[归档证据流程](hs300-history-2005-v6-audit.md#在隔离目录复现)。自行构建时先按本节要求填写并复核 `sources.json`，绑定最终输入文件摘要，再执行以下命令。

```bash
python scripts/prepare_hs300_history_2005.py --source "$D" --output "$D-snapshot"
```

输出包括 `daily.parquet`（929,400 个位置，原价和成交量手数，每手 100 股）、`coverage.csv`（每日计数）、`gaps.csv`（逐项缺口）和 `manifest.json`（文件摘要、来源与汇总）。每行状态为 observed（有量报价）、halted（确认停牌）、merger_transition（换股过渡）、pending_replacement（退市后等待补位）或 unknown（待核）。待补位行的 symbol 只标识原位置。仅 observed 有价格和成交量。输出目录必须全新。仅凭有价不能认定可成交，复权、企业行为、财报可用时间和策略预热均需另行核验。
