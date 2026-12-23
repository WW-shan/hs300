"""fuyao 财务适配测试 (不依赖真实网络)。

覆盖: 三大报表字段映射 (canonical 列名 + 扩展列透传 + ISO 日期口径)、
latest_only 分档 (limit 1 vs 8)、metrics 组装 (eps_basic 顺带 / 不使用实时估值 /
指标 index_id 映射与未知 id 透传 / 未披露期兼容与请求失败上报)、shares 恒空、
报告期合并保留原公告，不跨版本拼接字段。
"""

from __future__ import annotations

import polars as pl
import pytest

from app.plugins.fuyao import client as fc
from app.plugins.fuyao import provider as fp
from app.plugins.fuyao.provider import FuyaoProvider
from app.services.financial_sync import _merge_report_history


class _FakeFinClient:
    """财务端点假客户端: 记录调用入参, 按表返回预置行。"""

    def __init__(
        self,
        statements: dict[str, list[dict]] | None = None,
        indicators: dict[str, list[dict]] | None = None,
        indicator_error: Exception | None = None,
        valuations: list[dict] | None = None,
        prices: list[dict] | None = None,
    ):
        self.statements = statements or {}
        self.indicators = indicators or {}
        self.indicator_error = indicator_error
        self.valuations = valuations or []
        self.prices = prices or []
        self.stmt_calls: list[tuple] = []
        self.ind_calls: list[str] = []
        self.snapshot_calls: list[str] = []

    def financial_statements(self, stmt, thscode, limit=1):
        self.stmt_calls.append((stmt, thscode, limit))
        return [dict(r, thscode=thscode) for r in self.statements.get(stmt, [])]

    def financial_indicators(self, thscode, report):
        self.ind_calls.append(f"{thscode}@{report}")
        if self.indicator_error:
            raise self.indicator_error
        return self.indicators.get(report, [])

    def valuations_snapshot(self, thscodes):
        self.snapshot_calls.append("valuation")
        return [r for r in self.valuations if r.get("thscode") in thscodes]

    def price_snapshot_batch(self, thscodes):
        self.snapshot_calls.append("price")
        return [r for r in self.prices if r.get("thscode") in thscodes]


def _provider_with(monkeypatch, fake):
    monkeypatch.setattr(
        fp, "fuyao_client", type("M", (), {"FuyaoClient": lambda **kw: fake})
    )
    monkeypatch.setattr(fp, "get_api_key", lambda: "test-key")
    monkeypatch.setattr(fp, "_HIST_INTERVAL_S", 0)
    return FuyaoProvider()


# period_end_ms: 2026-06-30 上海零点; report_date_ms: 2026-08-15 上海零点
_INCOME_ROW = {
    "period": "quarterly",
    "fiscal_year": 2026,
    "fiscal_period": "Q2",
    "report_date_ms": 1786723200000,
    "period_end_ms": 1782748800000,
    "currency": "CNY",
    "operating_income": 90703260964.48,
    "net_profit": 46033330566.78,
    "parent_holder_net_profit": 44516880421.86,
    "basic_eps": 35.57,
    "operating_expenses": 50000000000.0,  # 扶摇独有 → 扩展列
}


def test_income_mapping_canonical_columns(monkeypatch):
    fake = _FakeFinClient(statements={"income": [_INCOME_ROW]})
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("income", ["600519.SH"], latest_only=True)
    row = df.to_dicts()[0]
    assert row["symbol"] == "600519.SH"
    assert row["period_end"] == "2026-06-30"
    assert row["announce_date"] == "2026-08-15"
    assert row["revenue"] == pytest.approx(_INCOME_ROW["operating_income"])
    assert row["net_income"] == pytest.approx(_INCOME_ROW["net_profit"])
    assert row["net_income_attributable"] == pytest.approx(
        _INCOME_ROW["parent_holder_net_profit"]
    )
    assert row["basic_eps"] == 35.57
    # 扩展列: 扶摇独有数字字段原名透传; 字符串元数据不透传
    assert row["operating_expenses"] == 50000000000.0
    assert "thscode" not in df.columns and "ticker" not in df.columns
    # 原始名不残留 (已映射字段)
    assert "operating_income" not in df.columns and "net_profit" not in df.columns


def test_statements_limit_latest_vs_history(monkeypatch):
    fake = _FakeFinClient(statements={"income": [_INCOME_ROW]})
    provider = _provider_with(monkeypatch, fake)
    provider.get_financials("income", ["600519.SH"], latest_only=True)
    assert fake.stmt_calls == [("income", "600519.SH", 1)]
    provider.get_financials("income", ["600519.SH"], latest_only=False)
    assert fake.stmt_calls[-1] == ("income", "600519.SH", fp._FINANCIAL_HISTORY_PERIODS)


def test_balance_and_cashflow_mapping(monkeypatch):
    balance = {
        "period_end_ms": 1782748800000,
        "report_date_ms": 1786723200000,
        "assets_total": 309050784569.31,
        "total_debt": 46954432394.95,
        "holder_equity_total": 262096352174.36,
    }
    cashflow = {
        "period_end_ms": 1782748800000,
        "report_date_ms": 1786723200000,
        "act_cash_flow_net": 92000000000.0,
        "invest_cash_flow_net": -3000000000.0,
        "pay_dividends_profits_interest_cash": 64000000000.0,  # 扶摇独有 → 扩展列
    }
    fake = _FakeFinClient(
        statements={"balance_sheet": [balance], "cash_flow": [cashflow]}
    )
    provider = _provider_with(monkeypatch, fake)
    bal = provider.get_financials("balance_sheet", ["600519.SH"]).to_dicts()[0]
    assert bal["total_assets"] == pytest.approx(balance["assets_total"])
    assert bal["total_liabilities"] == pytest.approx(balance["total_debt"])
    assert bal["total_equity"] == pytest.approx(balance["holder_equity_total"])
    cf = provider.get_financials("cash_flow", ["600519.SH"]).to_dicts()[0]
    assert cf["net_operating_cash_flow"] == pytest.approx(92000000000.0)
    assert cf["net_investing_cash_flow"] == pytest.approx(-3000000000.0)
    assert cf["pay_dividends_profits_interest_cash"] == pytest.approx(64000000000.0)


class _PerSymbolIncomeClient(_FakeFinClient):
    """按标的返回不同利润表行, 模拟全市场同步的逐股请求。"""

    def __init__(self, rows_by_symbol: dict[str, dict]):
        super().__init__()
        self.rows_by_symbol = rows_by_symbol

    def financial_statements(self, stmt, thscode, limit=1):
        self.stmt_calls.append((stmt, thscode, limit))
        return [dict(self.rows_by_symbol[thscode], thscode=thscode)]


def test_income_sparse_column_after_100_null_rows(monkeypatch):
    """前 100 只标的某映射列全空、之后才出现数值时, 整表仍须构建成功。

    真实场景: interest_expenses→financial_expense 仅银行等少数标的有值,
    全市场按代码顺序同步时前 100 行全为 None, Polars 默认按前 100 行推断出
    Null 列, 遇到中信银行的 6.1199e10 即 append 失败, income 整表从未写入。
    """
    rows_by_symbol = {
        f"{600000 + i:06d}.SH": dict(_INCOME_ROW, interest_expenses=None)
        for i in range(100)
    }
    rows_by_symbol["601998.SH"] = dict(_INCOME_ROW, interest_expenses=6.1199e10)
    provider = _provider_with(monkeypatch, _PerSymbolIncomeClient(rows_by_symbol))

    df = provider.get_financials("income", list(rows_by_symbol), latest_only=True)

    assert df.height == 101
    assert df.schema["financial_expense"] == pl.Float64
    bank = df.filter(pl.col("symbol") == "601998.SH").row(0, named=True)
    assert bank["financial_expense"] == pytest.approx(6.1199e10)
    assert df.filter(pl.col("symbol") != "601998.SH")["financial_expense"].null_count() == 100


_METRICS_ABILITIES = [
    {
        "ability": "profitability",
        "indicators": [
            {"index_id": "index_weighted_avg_roe", "value": "16.7500"},
            {"index_id": "sale_gross_margin", "value": "89.5552"},
        ],
    },
    {
        "ability": "growth",
        # 实测 index_id 与文档有出入; 未映射 id 原名透传
        "indicators": [{"index_id": "fixed_asset_invest_expansion_ratio", "value": "2.12587300"}],
    },
    {
        "ability": "solvency",
        "indicators": [{"index_id": "earned_interest_multiple", "value": None}],  # null → 不写列
    },
]


def test_metrics_assembly(monkeypatch):
    fake = _FakeFinClient(
        statements={"income": [_INCOME_ROW]},
        indicators={"2026-2": _METRICS_ABILITIES},
        valuations=[{"thscode": "600519.SH", "pb_mrq": 6.455055}],
        prices=[{"thscode": "600519.SH", "last_price": 1297.4}],
    )
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("metrics", ["600519.SH"], latest_only=True)
    row = df.to_dicts()[0]
    assert row["period_end"] == "2026-06-30"
    assert row["announce_date"] == "2026-08-15"
    assert row["eps_basic"] == 35.57  # 顺带取自利润表
    assert row["bps"] is None and df.schema["bps"] == pl.Float64
    assert row["roe"] == pytest.approx(16.75)  # 字符串 → float
    assert row["gross_margin"] == pytest.approx(89.5552)
    assert row["fixed_asset_invest_expansion_ratio"] == pytest.approx(2.125873)
    assert "earned_interest_multiple" not in df.columns  # 全空指标不成列
    assert fake.ind_calls == ["600519.SH@2026-2"]  # report 由利润表最新期反推
    assert not fake.snapshot_calls


@pytest.mark.parametrize("error", [
    fc.FuyaoError("code=5003"),
    fc.FuyaoError("未披露", code=5003),
    fc.FuyaoError("未披露", code="5003"),
])
def test_metrics_indicator_failure_keeps_row(monkeypatch, error):
    """指标尚未披露，保留同一期利润表已有的 EPS。"""
    fake = _FakeFinClient(
        statements={"income": [_INCOME_ROW]},
        indicator_error=error,
    )
    provider = _provider_with(monkeypatch, fake)
    df = provider.get_financials("metrics", ["600519.SH"], latest_only=True)
    row = df.to_dicts()[0]
    assert row["symbol"] == "600519.SH"
    assert row["eps_basic"] == 35.57
    assert row["bps"] is None
    assert "roe" not in df.columns


@pytest.mark.parametrize("error", [
    fc.FuyaoError("code=4001 timeout"),
    fc.FuyaoError("code=50030"),
    fc.FuyaoError("code=5003", code=4001),
    fc.FuyaoError("timeout", transport=True),
    fc.FuyaoError("HTTP 429", status=429),
])
def test_metrics_indicator_errors_propagate(monkeypatch, error):
    fake = _FakeFinClient(statements={"income": [_INCOME_ROW]}, indicator_error=error)
    with pytest.raises(fc.FuyaoError) as failure:
        _provider_with(monkeypatch, fake).get_financials("metrics", ["600519.SH"])
    assert failure.value is error


def test_metrics_uses_only_report_indicators_for_bps(monkeypatch):
    fake = _FakeFinClient(
        statements={"income": [_INCOME_ROW]},
        indicators={"2026-2": [{"indicators": [{"index_id": "bps", "value": "5.25"}]}]},
    )
    df = _provider_with(monkeypatch, fake).get_financials("metrics", ["600519.SH"])
    assert df["bps"].item() == pytest.approx(5.25)
    assert not fake.snapshot_calls


def test_metrics_legacy_estimate_is_not_carried_into_the_new_report(tmp_path, monkeypatch):
    from app.backtest.fundamentals import load_fundamental_snapshot
    from app.services.financial_versions import ReportConflictError

    fake = _FakeFinClient(
        statements={"income": [_INCOME_ROW]},
        indicators={"2026-2": [{"indicators": [
            {"index_id": key, "value": 1.0} for key in FuyaoProvider._METRICS_FIELD_MAP
        ]}]},
        valuations=[{"thscode": "600519.SH", "pb_mrq": 2.0}],
        prices=[{"thscode": "600519.SH", "last_price": 10.0}],
    )
    current = _provider_with(monkeypatch, fake).get_financials("metrics", ["600519.SH"])
    path = tmp_path / "financials/metrics/part.parquet"
    path.parent.mkdir(parents=True)
    current.write_parquet(path)
    snapshot = load_fundamental_snapshot(tmp_path)
    assert snapshot["roe"].item() == 1.0 and snapshot["bps"].item() is None

    # 旧记录没有 bps 来源标记。保留同日差异，不能把旧值补入新行或丢弃原行。
    legacy = current.with_columns(pl.lit(5.0).alias("bps"))
    merged = _merge_report_history(legacy, current)
    assert merged["bps"].to_list() == [5.0, None]
    merged.write_parquet(path)
    with pytest.raises(ReportConflictError):
        load_fundamental_snapshot(tmp_path)


class _PerSymbolMetricsClient(_FakeFinClient):
    """按标的返回不同利润表行与指标, 模拟全市场同步的逐股稀疏出现。"""

    def __init__(
        self,
        rows_by_symbol: dict[str, dict],
        indicators_by_symbol: dict[str, list[dict]],
    ):
        super().__init__()
        self.rows_by_symbol = rows_by_symbol
        self.indicators_by_symbol = indicators_by_symbol

    def financial_statements(self, stmt, thscode, limit=1):
        self.stmt_calls.append((stmt, thscode, limit))
        return [dict(self.rows_by_symbol[thscode], thscode=thscode)]

    def financial_indicators(self, thscode, report):
        self.ind_calls.append(f"{thscode}@{report}")
        return self.indicators_by_symbol.get(thscode, [])


def test_metrics_sparse_column_after_100_rows(monkeypatch):
    """前 100 只只有公共指标、之后才出现行业特有指标时, 列不得丢失或崩溃。

    真实场景 (#458): custom 数据源全市场同步一次传入数千只, 不分批;
    行业特有指标 (如仅银行披露的 financial_expense) 前 100 行的 row 里完全
    没有该键 (值非 None 才写列), 裸 pl.DataFrame 默认按前 100 行采样推断,
    该列被静默丢弃 —— 指标值消失且无任何异常; 公共列 (eps_basic) 前 100 行
    为 None、之后才有值时则直接 ComputeError 整表构建失败。本用例同时覆盖
    两种形态。
    """
    common = {
        "ability": "profitability",
        "indicators": [{"index_id": "index_weighted_avg_roe", "value": "10.5"}],
    }
    # 前 100 只: 无 basic_eps (eps_basic=None), 仅公共指标 roe
    rows_by_symbol = {
        f"{600000 + i:06d}.SH": dict(_INCOME_ROW, basic_eps=None)
        for i in range(100)
    }
    indicators_by_symbol = {
        f"{600000 + i:06d}.SH": [common] for i in range(100)
    }
    # 第 101 只 (银行): basic_eps 有值 + 行业特有指标首次出现
    rows_by_symbol["601998.SH"] = dict(_INCOME_ROW, basic_eps=2.31)
    indicators_by_symbol["601998.SH"] = [
        {
            "ability": "profitability",
            "indicators": [
                {"index_id": "index_weighted_avg_roe", "value": "11.2"},
                {"index_id": "financial_expense", "value": "61199000000.0"},
            ],
        },
    ]
    provider = _provider_with(
        monkeypatch, _PerSymbolMetricsClient(rows_by_symbol, indicators_by_symbol)
    )

    df = provider.get_financials("metrics", list(rows_by_symbol), latest_only=True)

    assert df.height == 101
    # 稀疏列不再被静默丢弃 (修复前: 该列直接从结果中消失, 无异常)
    assert "financial_expense" in df.columns
    assert df.schema["financial_expense"] == pl.Float64
    bank = df.filter(pl.col("symbol") == "601998.SH").row(0, named=True)
    assert bank["financial_expense"] == pytest.approx(6.1199e10)
    assert (
        df.filter(pl.col("symbol") != "601998.SH")["financial_expense"].null_count()
        == 100
    )
    # 公共列 None→值 不再触发 ComputeError (修复前: "could not append value")
    assert df.schema["eps_basic"] == pl.Float64
    assert bank["eps_basic"] == 2.31


def test_metrics_skips_symbol_without_income(monkeypatch):
    fake = _FakeFinClient(statements={"income": []})
    provider = _provider_with(monkeypatch, fake)
    assert provider.get_financials("metrics", ["600519.SH"]).is_empty()


def _start_financial_sync(tmp_path, monkeypatch, table, provider):
    from types import SimpleNamespace

    from app.data_providers import custom
    from app.services import financial_sync, preferences

    monkeypatch.setattr(custom, "get_provider", lambda name: provider)
    monkeypatch.setattr(custom, "provider_has_dataset", lambda *args: True)
    monkeypatch.setattr(preferences, "get_financial_provider", lambda: "fuyao")
    monkeypatch.setattr(preferences, "get_financial_sync_times", lambda: {table: "previous"})
    saved = {}
    monkeypatch.setattr(preferences, "set_financial_sync_time", lambda key, ts: saved.update({key: ts}))
    (tmp_path / "instruments").mkdir()
    pl.DataFrame({"symbol": ["600519.SH", "600000.SH"]}).write_parquet(tmp_path / "instruments/instruments.parquet")
    service = financial_sync.FinancialScheduler()
    service.start(tmp_path, SimpleNamespace(has=lambda cap: True))
    return service, saved


@pytest.mark.parametrize("table", ["income", "metrics"])
def test_partial_statement_failure_does_not_publish_a_partial_table(tmp_path, monkeypatch, table):
    class Interrupted(_FakeFinClient):
        def financial_statements(self, stmt, thscode, limit=1):
            if thscode == "600000.SH":
                raise fc.FuyaoError("timeout")
            return super().financial_statements(stmt, thscode, limit)

    provider = _provider_with(monkeypatch, Interrupted(statements={"income": [_INCOME_ROW]}))
    service, saved = _start_financial_sync(tmp_path, monkeypatch, table, provider)
    with pytest.raises(RuntimeError, match=table):
        service.run_now(table)
    assert service.sync_results[table] == "failed" and service.last_sync[table] == "previous"
    assert not saved and not (tmp_path / "financials" / table / "part.parquet").exists()


def test_metrics_refresh_preserves_report_on_quote_changes_and_indicator_timeout(tmp_path, monkeypatch):
    class Interrupted(_FakeFinClient):
        def financial_indicators(self, thscode, report):
            if thscode == "600000.SH" and self.indicator_error:
                raise self.indicator_error
            return self.indicators[report]

    fake = Interrupted(
        statements={"income": [_INCOME_ROW]},
        indicators={"2026-2": _METRICS_ABILITIES},
        valuations=[{"thscode": "600000.SH", "pb_mrq": 2.0}],
        prices=[{"thscode": "600000.SH", "last_price": 10.0}],
    )
    provider = _provider_with(monkeypatch, fake)
    service, saved = _start_financial_sync(tmp_path, monkeypatch, "metrics", provider)
    assert service.run_now("metrics") == {"metrics": 2}
    path = tmp_path / "financials/metrics/part.parquet"
    original = path.read_bytes()
    previous = service.last_sync
    saved.clear()

    fake.prices[0]["last_price"] = 10.01
    assert service.run_now("metrics") == {"metrics": 2}
    assert service.sync_results["metrics"] == "unchanged"
    assert not fake.snapshot_calls

    fake.indicator_error = fc.FuyaoError("timeout", code=4001)
    with pytest.raises(RuntimeError, match="metrics") as error:
        service.run_now("metrics")
    assert error.value.__cause__ is fake.indicator_error
    assert service.sync_results["metrics"] == "failed"
    assert service.last_sync == previous and not saved
    assert path.read_bytes() == original


def test_shares_returns_empty(monkeypatch):
    provider = _provider_with(monkeypatch, _FakeFinClient())
    assert provider.get_financials("shares", ["600519.SH"]).is_empty()


def test_merge_preserves_whole_restatements():
    old = pl.DataFrame({
        "symbol": ["600519.SH", "600519.SH"],
        "period_end": ["2026-03-31", "2026-06-30"],
        "announce_date": ["2026-04-20", "2026-08-10"],
        "diluted_eps": [68.1, 70.2],       # tickflow 提供, fuyao 没有
        "net_income": [280.0, 460.0],
    })
    new = pl.DataFrame({
        "symbol": ["600519.SH"],
        "period_end": ["2026-06-30"],
        "announce_date": ["2026-08-15"],   # 更晚公告 → 该期以新行为基准
        "net_income": [461.5],             # 修正值覆盖
        # diluted_eps 缺失，不允许从另一份公告补齐
        "bps": [200.99],                   # fuyao 扩展列, 旧行没有
    })
    merged = _merge_report_history(old, new).to_dicts()
    assert len(merged) == 3
    assert merged[1]["diluted_eps"] == pytest.approx(70.2)
    q2 = merged[2]
    assert q2["net_income"] == pytest.approx(461.5)   # 新值覆盖
    assert q2["diluted_eps"] is None
    assert q2["bps"] == pytest.approx(200.99)         # 扩展列并入
    q1 = next(r for r in merged if r["period_end"] == "2026-03-31")
    assert q1["diluted_eps"] == pytest.approx(68.1)   # 未触碰期原样保留
    # 旧公告覆盖新公告的倒序场景: announce 早的行不覆盖晚的
    reversed_new = pl.DataFrame({
        "symbol": ["600519.SH"],
        "period_end": ["2026-06-30"],
        "announce_date": ["2026-08-01"],
        "net_income": [999.0],
    })
    q2b = _merge_report_history(old, reversed_new).to_dicts()[-1]
    # 公告更晚的 old 行 (08-10) 胜出, 早公告的新行不覆盖 → 业绩修正以最新公告为准
    assert q2b["net_income"] == pytest.approx(460.0)
