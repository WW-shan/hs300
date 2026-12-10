# R664 候选与 v7 主代理整合审查

- 本文是独立补充，不改写 `2026-12-11-r664-candidate-binding.md` 的 DeepSeek 原始审计字节；该审计 SHA-256 为 `9dbaa4cebf27b9750e0414b35552de7f9ee5d14767538854f9de7d163fecb1eb`。
- 主代理独立读取 R661A 冻结结果与 `uf_core_earnings_quality.json`，确认 `formula=core_earnings_ratio`，因此不得把 core-earnings 包装成第三独立新轴。
- 本轮不删除该弱因子：R664 将其作为 `same_axis_retest` 的小预算组合复核，而非新颖性证据。price-delay 与 payables 是两个未占用轴；price-delay 的 low 只是 R209 high 失败的反向研究，不是新 alpha 声明。
- 原 runner 曾以 `ReferenceResolver.from_current(data/factor_research)` 解析扩展因子；该参数位置必须是 data root。该错误参数在干净进程中导致 price-delay `dangling_reference`。主代理复现后，要求 v7 生成器在 `ensure_synced(data)` 后显式把 `ext_factor_specs(data)` 注册入隔离上下文，再用 `ReferenceResolver.from_current(data)`，并与直接构造的 resolver 交叉核对。
- 三枚 resolver 指纹均由同一绑定输入得到：price-delay `sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1`；core-earnings `sha256:7f33109b6b10a05c0e6bf12f921add5c200e80b43b00a9623df291ef43350df5`；payables `sha256:2fac641ba2bab922b479ccf74c7ab236d9de6417352bb94654b8e125929c0757`。manifest/catalog 指纹与 resolver 指纹分层保存，不能任选一个放行。
- v7 固定 parent v4，新增三成员均 `watch/research_only`，单轴名义预算 0.05、available-candidate raw blend 总预算 0.10；不移动 `head.json` 的 watch v4，不激活任何版本，不写 ledger。
- 复核已执行：12 个 v7 聚焦测试通过，Ruff 与格式检查通过；v4–v6 文件 SHA-256 分别为 `99c9039b…bdd7`、`896cd710…76de`、`c782fb6e…76de`，均未改变。v7 文件 SHA-256 为 `e9a219988878aadfc5bc3428cb2d10d2f76b64e861a1ac2e1ee1bf9c036045c1`，content hash 为 `sha256:b03b37c6b688c203c1bcf0e362e50a44f51b7c1e2d192b08e673d0f7cdcd6108`。
- R664 的预注册、preflight、正式网格、结果与标准图在本文写入时均未发布；不得将 v7 或只读 design-check 解释为收益有效性证据。
