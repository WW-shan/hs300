# R673A recovery plan

1. 读取 R673 attempt，确认 24 条 manifest、唯一 run_id/hash、尝试 hash。
2. 对每条 manifest config 做确定性非证据 replay，核对配置、summary、交易数。
3. 复用 R673 共享评分/选择/风险/标准验证/发布模块；不新增正式 run 或 manifest。
4. 预注册 bounding：original attempt/pre-registration/runner、manifest set、
   fixed 283、score exact、backend runtime、Tivelo simulator。
5. 冻结并推预注册；preflight 通过后执行 24 条 replay，失败保留 attempt。
6. 发布 JSON/Markdown/3 PNG/sidecars、ledger、审计和研究史；最后全量测试、
   Ruff、diff check 并 signed commit/push。
