"""策略决策编排。仅写扩展绑定/检查点，通过 paper 公开函数创建普通订单。"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from time import monotonic
from typing import Literal

from app.enriched_generation import EnrichedGenerationUnavailableError
from app.hs300.current import CurrentMembersError, intersect_members, read_cached_members
from app.market_time import CN_TZ, cn_now, in_continuous_session
from app.services import daily_health
from app.services.fs_utils import atomic_write_text
from app.services.screener_work import enriched_version
from app.services.shared_work import WorkBusyError
from app.services.trading_day import announced_weekday_closures
from app.strategy import paper, paper_auto
from app.strategy.engine import StrategyDataContext, StrategyResult, scope_strategy_context

from .snapshot import DIFFERENCES, check_revision, digest, make_snapshot, requires_current_members

logger = logging.getLogger(__name__)
PREFIX = "strategy-exec:"


def _account_fees(snapshot: dict) -> dict:
    # 法定税率随股票卖单执行，不覆盖或校验账户的固定税率。
    fees = snapshot["fees"]
    if snapshot.get("stamp_tax_schedule") == "ashare_statutory":
        return {k: v for k, v in fees.items() if k != "stamp_tax_pct"}
    return fees


class ExecutionService:
    def __init__(self, data_dir: Path, engine, screener, quotes=None):
        self.data_dir = Path(data_dir)
        self.root = self.data_dir / "user_data" / "extensions" / "paper_execution"
        self.engine = engine
        self.screener = screener
        self.quotes = quotes
        # 与 worker/API 串行；重计算不持 PAPER_LOCK，只有检查与下单持核心锁。
        self.lock = threading.RLock()
        self.stopping = threading.Event()

    def _path(self, account: str) -> Path:
        return self.root / f"{paper.validate_account_id(account)}.json"

    @staticmethod
    def _execution_mode(execution_mode: str = "live_paper", shadow_only: bool | None = None) -> str:
        if shadow_only is not None:
            requested = "shadow" if shadow_only else "live_paper"
            if execution_mode != "live_paper" and execution_mode != requested:
                raise ValueError("shadow_only 与 execution_mode 冲突")
            execution_mode = requested
        if execution_mode not in {"live_paper", "shadow"}:
            raise ValueError("execution_mode 必须是 live_paper 或 shadow")
        return execution_mode

    def _load(self, account: str) -> dict | None:
        path = self._path(account)
        if not path.exists():
            return None
        state = json.loads(path.read_text(encoding="utf-8"))
        if (
            not isinstance(state, dict)
            or state.get("version") != 1
            or state.get("account") != account
            or not isinstance(state.get("snapshot"), dict)
        ):
            raise ValueError("跟单状态版本或内容不可用，已停止执行；请检查扩展数据")
        if digest(state["snapshot"]) != state.get("revision"):
            raise ValueError("跟单参数快照校验失败，已停止执行")
        # 缺失的可选运行字段不重建旧信号；控制字段缺失默认暂停。
        state.setdefault("enabled", False)
        state.setdefault("status", "paused")
        state.setdefault("message", "请核对参数后恢复跟单")
        for key, default in (("events", []), ("risk", {}), ("exits", {}), ("last_bar", None)):
            state.setdefault(key, default)
        state.setdefault("execution_mode", "live_paper")
        state.setdefault("shadow_observations", [])
        if state["execution_mode"] not in {"live_paper", "shadow"}:
            raise ValueError("跟单执行模式不可用，已停止执行")
        if not isinstance(state["shadow_observations"], list):
            raise ValueError("影子观测状态不可用，已停止执行")
        state["shadow_only"] = state["execution_mode"] == "shadow"
        if not isinstance(state["enabled"], bool):
            raise ValueError("跟单启用状态不可用，已停止执行")
        return state

    def _save(self, state: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            self._path(state["account"]),
            json.dumps(state, ensure_ascii=False, allow_nan=False, indent=2),
        )

    def get(self, account: str) -> dict | None:
        with self.lock:
            state = self._load(account)
            if not state:
                return None
            return {**state, "differences": state["snapshot"].get("differences", DIFFERENCES)}

    def list_bindings(self) -> list[dict]:
        with self.lock:
            result = []
            for path in sorted(self.root.glob("*.json")):
                try:
                    state = self._load(path.stem)
                    result.append(
                        {
                            "account": state["account"],
                            "name": state["snapshot"]["name"],
                            "enabled": state["enabled"],
                            "status": state["status"],
                            "message": state["message"],
                            "execution_mode": state.get("execution_mode", "live_paper"),
                            "shadow_observations": len(state.get("shadow_observations", [])),
                        }
                    )
                except (ValueError, OSError, KeyError, TypeError):
                    result.append(
                        {
                            "account": path.stem,
                            "name": "策略快照不可读",
                            "enabled": False,
                            "status": "blocked",
                            "message": "请检查扩展数据后重新绑定",
                        }
                    )
            return result

    def preview(self, source: dict, account: str = "default") -> dict:
        with self.lock:
            if source.get("candidate_id"):
                from app.backtest.candidates import CandidateStore

                candidate = next(
                    (
                        c
                        for c in CandidateStore(self.data_dir).list()
                        if c["id"] == source["candidate_id"]
                    ),
                    None,
                )
                if not candidate or candidate["kind"] != "strategy":
                    raise ValueError("策略回测候选不存在")
                source = {"config": candidate["config"], "label": candidate["name"]}
            return make_snapshot(
                self.data_dir, self.engine, source, paper.get_account(self.data_dir, account)
            )

    def bind(
        self,
        account: str,
        source: dict,
        revision: str,
        *,
        disable_legacy=False,
        now=None,
        execution_mode: Literal["live_paper", "shadow"] = "live_paper",
        shadow_only: bool | None = None,
    ) -> dict:
        with self.lock:
            execution_mode = self._execution_mode(execution_mode, shadow_only)
            preview = self.preview(source, account)
            if revision != preview["revision"]:
                raise ValueError("策略或依赖在预览后发生变化，请重新预览")
            now = (now or cn_now()).astimezone(CN_TZ)
            with paper.PAPER_LOCK:
                old = self._load(account)
                acc = paper.get_account(self.data_dir, account)
                if not acc or acc.get("status") != "active":
                    raise ValueError("请先创建或解冻模拟账户")
                positions = paper.load_positions(self.data_dir, account)
                orders = paper.load_orders(self.data_dir, account)
                if execution_mode != "shadow" and all(str(o.get("source", "")).startswith(PREFIX) for o in orders):
                    paper.expire_stale_orders(self.data_dir, orders, now, account)
                if any(p["qty"] > 0 for p in positions.values()) or any(
                    o["status"] == "pending" for o in orders
                ):
                    raise ValueError("为避免混用策略，请使用没有持仓和待成交委托的独立账户")
                if any(not str(o.get("source", "")).startswith(PREFIX) for o in orders):
                    raise ValueError("账户存在其他来源的历史委托，请新建独立账户绑定")
                legacy = paper_auto.load_auto_rules(self.data_dir, account, enabled_only=True)
                if legacy and not disable_legacy:
                    raise ValueError("存在启用的旧跟单规则，请确认停用后再绑定")
                snapshot = preview["snapshot"]
                account_fees = _account_fees(snapshot)
                # 已有账务不修改；仅允许首次空账户同步成本参数。
                if orders and any(acc[k] != v for k, v in account_fees.items()):
                    raise ValueError("账户已有成交记录且费用与新快照不同，请新建账户")
                if not math.isclose(acc["initial_cash"], snapshot["initial_capital"], abs_tol=0.01):
                    raise ValueError(
                        f"账户初始资金与回测配置不一致（需 {snapshot['initial_capital']:g}），请使用同本金账户"
                    )
                state = {
                    "version": 1,
                    "account": account,
                    "snapshot": snapshot,
                    "revision": preview["revision"],
                    "execution_mode": execution_mode,
                    "shadow_only": execution_mode == "shadow",
                    "enabled": True,
                    "status": "waiting",
                    "message": "等待当日收盘数据确认",
                    "bound_at": now.isoformat(),
                    "last_bar": old.get("last_bar") if old else None,
                    "events": old.get("events", []) if old else [],
                    "risk": {},
                    "exits": {},
                    "shadow_observations": old.get("shadow_observations", []) if old else [],
                }
                disabled = []
                try:
                    for rule in legacy:
                        paper_auto.set_enabled(self.data_dir, rule["id"], False, account)
                        disabled.append(rule)
                    if not orders and execution_mode != "shadow":
                        paper.update_settings(self.data_dir, account, **account_fees)
                    self._save(state)
                except Exception:
                    for rule in disabled:
                        paper_auto.set_enabled(self.data_dir, rule["id"], True, account)
                    if not orders and execution_mode != "shadow":
                        paper.update_settings(
                            self.data_dir, account, **{k: acc[k] for k in account_fees}
                        )
                    raise
                return self.get(account)

    def set_enabled(self, account: str, enabled: bool) -> dict:
        with self.lock:
            state = self._load(account)
            if not state:
                raise ValueError("账户尚未绑定策略快照")
            if enabled:
                check_revision(self.data_dir, self.engine, state["snapshot"])
                self._check_account(state)
            state.update(
                enabled=enabled,
                status="waiting" if enabled else "paused",
                message="等待下一次评估" if enabled else "跟单已暂停；已有委托仍由模拟仓处理",
            )
            self._save(state)
            return self.get(account)

    def _check_account(self, state: dict) -> tuple[dict, dict, list]:
        account = state["account"]
        acc = paper.get_account(self.data_dir, account)
        if not acc or acc.get("status") != "active":
            raise ValueError("模拟账户不存在或已冻结")
        if paper_auto.load_auto_rules(self.data_dir, account, enabled_only=True):
            raise ValueError("检测到启用的旧跟单规则，请停用后恢复快照跟单")
        if state.get("execution_mode") != "shadow" and any(
            acc[k] != v for k, v in _account_fees(state["snapshot"]).items()
        ):
            raise ValueError("模拟账户费用已改变，请恢复为快照费率后重新启用")
        orders = paper.load_orders(self.data_dir, account)
        if any(not str(o.get("source", "")).startswith(PREFIX) for o in orders):
            raise ValueError("检测到其他来源委托，已暂停；请使用独立策略账户")
        return acc, paper.load_positions(self.data_dir, account), orders

    def _requires_members(self, snapshot: dict) -> bool:
        if "requires_current_members" in snapshot:
            return snapshot["requires_current_members"]
        # 旧绑定未冻结专用策略的名单要求，沿用原来的识别方式。
        sid = snapshot["strategy_id"]
        return requires_current_members(self.engine.get(sid) if self.engine else None, sid)

    def _execution_params(self, snapshot: dict, now: datetime) -> dict:
        params = dict(snapshot["params"])
        if not self._requires_members(snapshot):
            return params
        membership = read_cached_members(self.data_dir / "hs300/current_members.json", now=now)
        if membership is None:
            raise CurrentMembersError("当前沪深300成分不可用，请先刷新当前成分缓存")
        if snapshot.get("symbols") is not None and set(snapshot["symbols"]) != set(membership.symbols):
            raise CurrentMembersError("固定股票池与当前成分不一致，请用策略来源重新预览")
        params["current_members_snapshot"] = membership.to_dict()
        return params

    def _entry_pool(self, snapshot: dict, params: dict, now: datetime) -> tuple[list[str] | None, str]:
        """None 表示全市场，空列表表示禁止入场。持有执行锁时只读名单缓存。"""
        symbols = snapshot["symbols"]
        if self._requires_members(snapshot):
            # 专用策略已经校验完整名单与固定池一致，复用同一轮读取。
            return sorted(item["symbol"] for item in params["current_members_snapshot"]["members"]), ""
        if "hs300" not in snapshot:
            # 旧绑定只保存可自定义的来源名称，无法凭名称还原原始开关。
            return [], "旧快照无法确认沪深300设置，已暂停买入，请重新预览并绑定"
        if not snapshot.get("hs300"):
            return symbols, ""
        members = read_cached_members(self.data_dir / "hs300/current_members.json", now=now)
        if members is None:
            return [], "当前沪深300成分不可用，已暂停买入，请刷新当前成分缓存"
        try:
            return intersect_members(symbols, members.symbols), ""
        except CurrentMembersError:
            # 回测无交集可直接报错，模拟盘仍需处理已持有股票的卖点。
            return [], ""

    def _daily_context(
        self, snapshot: dict, params: dict, day: date, *, exits_only: bool,
    ) -> StrategyDataContext:
        sid = snapshot["strategy_id"]
        overrides = snapshot["overrides"]
        context = self.screener.build_strategy_context(
            self.engine, day, [sid], timeframe="1d",
            params_map={sid: params}, overrides_map={sid: overrides},
        )
        frame = context.current
        if frame is None or frame.is_empty():
            raise WorkBusyError("当日日线数据尚未发布")
        if "raw_close" not in frame.columns:
            raise ValueError("缺少不复权价格，不能下单")
        if frame["date"].min() != day or frame["date"].max() != day or context.as_of != day:
            raise ValueError("策略输入日期不一致，已停止下单")
        if self.engine.get(sid).execution_backend != "matrix_native":
            signals = overrides["exit_signals"]
            if not exits_only:
                signals = overrides["entry_signals"] + signals
            missing = [
                s for s in signals
                if (s if s.startswith(("signal_", "csg_")) else f"signal_{s}") not in frame.columns
            ]
            if missing:
                raise ValueError("买卖信号依赖尚不可用: " + ", ".join(missing))
        return context

    def _run_scoped(
        self, snapshot: dict, params: dict, context: StrategyDataContext, pool: list[str] | None,
        *, allow_nonmember_exits: bool = False, current_members_now: datetime | None = None,
    ) -> StrategyResult:
        scoped = scope_strategy_context(context, pool)
        if scoped.current.is_empty():
            # 引擎的 pool=[] 与不限制等价，空交集不得交给引擎扩大范围。
            return StrategyResult(as_of=context.as_of, strategy_id=snapshot["strategy_id"])
        result = self.engine.run(
            snapshot["strategy_id"], scoped, pool=pool, params=params, overrides=snapshot["overrides"],
            allow_nonmember_exits=allow_nonmember_exits,
            current_members_cache_path=self.data_dir / "hs300" / "current_members.json",
            current_members_now=current_members_now,
        )
        if result.as_of != context.as_of:
            raise ValueError("策略结果日期不一致")
        if pool is not None:
            allowed = set(pool)
            for rows in (result.rows, result.entry_signal_hits):
                if any(row["symbol"] not in allowed for row in rows):
                    raise ValueError("策略返回了买入股票池以外的标的，已停止下单")
        return result

    def _outside_exits(
        self, snapshot: dict, params: dict, context: StrategyDataContext, outside: set[str],
    ) -> list[dict]:
        # 调出持仓不参与新池的横截面排名。普通策略的卖点在候选筛选之前就已确定。
        if self.engine.get(snapshot["strategy_id"]).execution_backend == "matrix_native":
            if self._requires_members(snapshot) and "current_members_snapshot" not in params:
                # 专用矩阵信号依赖完整名单，名单不可用时只处理独立的持有期和盘中风控。
                return []
            # 仅对池外持仓求卖点。引擎会再次求名单交集，不能把买入限制带入这次计算。
            exit_params = dict(params)
            exit_params.pop("current_members_snapshot", None)
            hits = self._run_scoped(
                snapshot, exit_params, context, sorted(outside), allow_nonmember_exits=True,
            ).exit_signal_hits
        else:
            hits = self.engine._collect_signal_hits(context.current, snapshot["overrides"]["exit_signals"])
        return [hit for hit in hits if hit["symbol"] in outside]

    def tick(self, now: datetime | None = None) -> None:
        if self.stopping.is_set():
            return
        with self.lock:
            # 只在有绑定时读行情；同快照同日策略执行一次，账户间扇出。
            results: dict = {}
            for path in sorted(self.root.glob("*.json")):
                if self.stopping.is_set():
                    break
                try:
                    state = self._load(path.stem)
                    if state and state["enabled"]:
                        self._tick_account(state, (now or cn_now()).astimezone(CN_TZ), results)
                except Exception:
                    logger.exception("paper execution failed for account %s", path.stem)

    def _tick_account(self, state: dict, now: datetime, results: dict) -> None:
        try:
            shadow = state.get("execution_mode") == "shadow"
            executor = check_revision(self.data_dir, self.engine, state["snapshot"])
            with paper.PAPER_LOCK:
                _, positions, orders = self._check_account(state)
                if not shadow:
                    paper.expire_stale_orders(self.data_dir, orders, now, state["account"])
            if executor is not None:
                if not shadow:
                    executor.tick(self, state, now, results)
                state["checked_at"] = now.isoformat()
                self._save(state)
                return
            if not shadow and now.weekday() < 5 and now.time() < time(9, 25) and state["exits"]:
                with paper.PAPER_LOCK:
                    _, positions, orders = self._check_account(state)
                    self._sell_intents(
                        state,
                        positions,
                        orders,
                        {s: i.get("price") for s, i in state["exits"].items()},
                        attempt_day=now.date().isoformat(),
                    )
            if not shadow:
                self._risk_tick(state, now)
            day = now.date()
            if now.time() < time(15, 5) or now.weekday() >= 5 or day in announced_weekday_closures():
                state.update(status="waiting", message="等待交易日收盘确认；盘中仅检查保护性风控")
            elif state.get("last_bar") == day.isoformat():
                state.update(status="running", message="当日信号已处理，等待下一交易日")
            elif self.screener.latest_date() != day:
                state.update(status="waiting", message="日线数据未更新到当日，不回放历史信号")
            else:
                pending_buy = any(o["side"] == "buy" and o["status"] == "pending" for o in orders)
                self._evaluate_daily(state, now, results, positions, pending_buy)
        except (WorkBusyError, EnrichedGenerationUnavailableError):
            state.update(status="waiting", message="等待日线数据及指标完成更新")
        except Exception as exc:  # noqa: BLE001 — 金融计算无法确定时停用该绑定
            logger.warning(
                "paper execution paused for %s: %s", state["account"], type(exc).__name__
            )
            state.update(
                enabled=False,
                status="blocked",
                message=str(exc)
                if isinstance(exc, ValueError)
                else "策略跟单计算或存储失败，请检查数据与后端日志后恢复",
            )
        state["checked_at"] = now.isoformat()
        self._save(state)

    def _evaluate_daily(
        self, state: dict, now: datetime, results: dict, positions: dict, pending_buy: bool,
    ) -> None:
        started = monotonic()
        day = now.date()
        status = self.quotes.status() if self.quotes else {}
        if status.get("paused"):
            raise WorkBusyError("行情更新中")
        batch = None
        batch_version = None
        if (
            not status.get("final_sync_done") or status.get("final_sync_failed")
            or status.get("final_stock_confirmed") is False
        ):
            # 一轮 tick 的多个账户共用一次原始分区校验，下一轮可自动重试。
            batch_version = paper.stock_batch_version(self.data_dir, day)
            batch_key = ("stock_closes", day, batch_version)
            if batch_key not in results:
                results[batch_key] = paper.authoritative_stock_closes(self.data_dir, day) if batch_version else None
            batch = results[batch_key]
            if not batch:
                state.update(status="waiting", message="收盘快照尚未确认，请检查行情源与数据同步")
                return
        snapshot = state["snapshot"]
        shadow = state.get("execution_mode") == "shadow"
        held = {s for s, p in positions.items() if p["qty"] > 0}

        def entry_scope(at: datetime) -> tuple[dict, list[str] | None, str]:
            try:
                params = self._execution_params(snapshot, at)
            except CurrentMembersError as exc:
                if shadow or not (held or pending_buy):
                    raise
                # 旧单仍可能成交，不能因专用名单校验失败停用后续持仓风控。
                return dict(snapshot["params"]), [], f"已暂停买入，{exc}"
            pool, waiting = self._entry_pool(snapshot, params, at)
            return params, pool, waiting

        params, pool, waiting = entry_scope(now)
        outside = set()
        if not shadow and pool is not None:
            outside = held.difference(pool)
        if waiting and (not outside or state.get("last_exit_bar") == day.isoformat()):
            state.update(status="waiting", message=waiting)
            return

        key = (state["revision"], day, tuple(pool) if pool is not None else None, batch_version)
        if key not in results:
            context = self._daily_context(snapshot, params, day, exits_only=pool == [])
            if not paper.confirmed_strategy_prices(context.current, now, batch):
                raise WorkBusyError("日线与收盘价尚未对齐")
            results[key] = (
                self._run_scoped(snapshot, params, context, pool, current_members_now=now), context,
            )
        result, context = results[key]
        if outside:
            hits = self._outside_exits(snapshot, params, context, outside)
            result = replace(result, exit_signal_hits=[*result.exit_signal_hits, *hits])
        check_revision(self.data_dir, self.engine, snapshot)
        daily_health.assert_usable(self.data_dir, "stock", end=day)
        if batch_version and batch_version != paper.stock_batch_version(self.data_dir, day):
            raise WorkBusyError("策略计算期间日线已更新")
        if context.data_generation is not None and (
            enriched_version(self.screener.repo, "stock", day) != context.data_generation
        ):
            raise WorkBusyError("策略计算期间日线指标已更新")
        if not waiting and (snapshot.get("hs300") or self._requires_members(snapshot)):
            # 计算过程中缓存可能换代或过期，不能将旧排名写入影子记录或用于新买单。
            checked = now + timedelta(seconds=monotonic() - started)
            _, latest, waiting = entry_scope(checked)
            if waiting or latest != pool:
                waiting = waiting or "当前沪深300成分已更新，等待重新计算"
                result = replace(result, rows=[], entry_signal_hits=[])
        if shadow:
            if waiting:
                state.update(status="waiting", message=waiting)
                return
            self._record_shadow_observation(state, result, context.current, day, now, pool)
            state.update(
                last_bar=day.isoformat(), status="shadow_recorded",
                message="当日无单影子信号已记录（0 委托）",
            )
        else:
            self._daily_orders(state, result, context.current, day.isoformat())
            if waiting:
                state.update(last_exit_bar=day.isoformat(), status="waiting", message=waiting)
            else:
                state.update(last_bar=day.isoformat(), status="running", message="当日逐股信号已处理")

    def _record_shadow_observation(
        self,
        state: dict,
        result,
        frame,
        day,
        now: datetime,
        pool: list[str] | None = None,
    ) -> None:
        rows = result.rows or []
        prices = {
            row["symbol"]: row.get("raw_close")
            for row in frame.select("symbol", "raw_close").to_dicts()
        }
        top_candidates = []
        for rank, row in enumerate(rows[:10], start=1):
            symbol = str(row.get("symbol"))
            score = row.get("score", result.scores.get(symbol))
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score):
                score = None
            raw_close = row.get("raw_close", prices.get(symbol))
            if isinstance(raw_close, bool) or not isinstance(raw_close, (int, float)) or not math.isfinite(raw_close):
                raw_close = None
            top_candidates.append(
                {
                    "symbol": symbol,
                    "score": float(score) if score is not None else None,
                    "rank": rank,
                    "raw_close": float(raw_close) if raw_close is not None else None,
                }
            )
        snapshot = state["snapshot"]
        pool_count = len(pool) if pool is not None else frame["symbol"].n_unique()
        observation = {
            "date": day.isoformat(),
            "checked_at": now.isoformat(),
            "strategy_id": snapshot["strategy_id"],
            "revision": state["revision"],
            "universe_digest": digest(pool or []),
            "pool_count": pool_count,
            "candidate_count": result.total,
            "top_candidates": top_candidates,
            "entry_symbols": sorted({str(item["symbol"]) for item in result.entry_signal_hits}),
            "exit_symbols": sorted({str(item["symbol"]) for item in result.exit_signal_hits}),
        }
        observations = [*state.get("shadow_observations", []), observation]
        state["shadow_observations"] = observations[-250:]
        log_dir = self.root / "shadow_logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        with (log_dir / f"{paper.validate_account_id(state['account'])}.jsonl").open(
            "a", encoding="utf-8"
        ) as handle:
            handle.write(
                json.dumps(observation, ensure_ascii=False, allow_nan=False, sort_keys=True)
                + "\n"
            )

    def _event(
        self, state: dict, symbol: str, side: str, reason: str, message: str, order=None
    ) -> None:
        state["events"] = [
            {
                "at": cn_now().isoformat(),
                "symbol": symbol,
                "side": side,
                "reason": reason,
                "message": message,
                "order_id": order["id"] if order else None,
            },
            *state.get("events", []),
        ][:100]

    def _submit(
        self,
        state: dict,
        orders: list,
        symbol: str,
        side: str,
        reason: str,
        bar: str,
        price: float,
        *,
        qty: int,
        order_type="next_open",
        valid_before_ms: int | None = None,
        limit_price: float | None = None,
        close_if_unfilled: bool = False,
    ) -> dict | None:
        if state.get("execution_mode") == "shadow":
            raise RuntimeError("shadow mode forbids order submission")
        token = hashlib.sha256(
            f"{state['revision']}|{bar}|{symbol}|{side}|{reason}".encode()
        ).hexdigest()[:24]
        source = f"{PREFIX}{token}:{reason}"
        if any(o.get("source") == source for o in orders):
            return None
        if any(
            o["symbol"] == symbol and o["status"] == "pending" and o["side"] == side for o in orders
        ):
            return None
        if self.stopping.is_set():
            return None
        order, error = paper.create_order(
            self.data_dir,
            symbol,
            side,
            account_id=state["account"],
            qty=qty,
            ref_price=price,
            asset_type="stock",
            order_type=order_type,
            source=source,
            valid_before_ms=valid_before_ms,
            limit_price=limit_price,
            close_if_unfilled=close_if_unfilled,
            stamp_tax_schedule=state["snapshot"].get("stamp_tax_schedule") if side == "sell" else None,
        )
        message = "已提交委托"
        if limit_price is not None:
            fallback = "未成交收盘卖出" if close_if_unfilled else "未成交当日失效"
            message = f"已提交限价卖单 {limit_price:.2f} 元，{fallback}"
        self._event(state, symbol, side, reason, error or message, order)
        if order:
            orders.append(order)
        return order

    def _daily_orders(self, state: dict, result, frame, day: str) -> None:
        snapshot = state["snapshot"]
        prices = {
            r["symbol"]: r["raw_close"] for r in frame.select("symbol", "raw_close").to_dicts()
        }
        if result.as_of.isoformat() != day:
            raise ValueError("策略结果日期不一致")
        entries = {r["symbol"] for r in result.entry_signal_hits}
        exits = {r["symbol"] for r in result.exit_signal_hits}
        strategy = self.engine.get(snapshot["strategy_id"])
        descending = strategy.execution_backend == "matrix_native" or strategy.meta.get("descending", True)
        params = snapshot["params"]
        industry_cap = int(params.get("max_industry_positions", 0) or 0)
        industries = params.get("industry_by_symbol")
        if entries and industry_cap > 0 and industries is None:
            from app.services.industry_map import load_industry_l1

            loader = getattr(self.engine, "_industry_loader", None)
            industry_frame = loader() if loader else load_industry_l1(self.data_dir)
            industries = dict(industry_frame.select("symbol", "industry_l1").iter_rows())
        # 不使用池进出事件；无显式买点的策略由引擎给出候选入场命中。
        with paper.PAPER_LOCK:
            positions_before = paper.load_positions(self.data_dir, state["account"])
        hold_days = (
            self._holding_days(positions_before, day)
            if snapshot["overrides"]["max_hold_days"]
            else {}
        )
        with paper.PAPER_LOCK:
            acc, positions, orders = self._check_account(state)
            for symbol, pos in positions.items():
                if pos["qty"] <= 0:
                    continue
                if symbol in exits:
                    state["exits"].setdefault(
                        symbol, {"reason": "signal", "bar": day, "price": prices.get(symbol)}
                    )
                elif (
                    snapshot["overrides"]["max_hold_days"]
                    and hold_days.get(symbol, 0) >= snapshot["overrides"]["max_hold_days"]
                ):
                    state["exits"].setdefault(
                        symbol, {"reason": "max_hold", "bar": day, "price": prices.get(symbol)}
                    )
            self._save(state)
            self._sell_intents(state, positions, orders, prices, attempt_day=day)
            held = {s for s, p in positions.items() if p["qty"] > 0}
            pending = {
                o["symbol"] for o in orders if o["side"] == "buy" and o["status"] == "pending"
            }
            # 当日撤销、过期的买单也已使用额度，恢复时先排除这些标的再分配剩余席位。
            today_orders = [o for o in orders if paper.order_created_at(o).date().isoformat() == day]
            blocked = held | pending | exits | {o["symbol"] for o in today_orders}
            selected = []
            for row in result.rows:
                symbol = row["symbol"]
                if symbol not in entries or symbol in blocked or symbol in selected:
                    continue
                score = result.scores.get(symbol)
                if any(snapshot["overrides"][k] is not None for k in ("score_min", "score_max")):
                    if score is None or not math.isfinite(score):
                        raise ValueError("买入评分无法计算")
                    if (
                        snapshot["overrides"]["score_min"] is not None
                        and score < snapshot["overrides"]["score_min"]
                    ):
                        continue
                    if (
                        snapshot["overrides"]["score_max"] is not None
                        and score > snapshot["overrides"]["score_max"]
                    ):
                        continue
                if _price(prices.get(symbol)) is None:
                    raise ValueError("入场标的缺少有效不复权价格")
                selected.append(symbol)
            # 矩阵分数已统一为降序。稳定排序保留引擎在同分时的顺序。
            if any(not math.isfinite(result.scores.get(s, 0.0)) for s in selected):
                raise ValueError("入场评分无效，不能确定买入顺序")
            selected.sort(key=lambda s: result.scores.get(s, 0.0), reverse=descending)
            if industry_cap > 0 and industries:
                counts = Counter(industries.get(s, "unclassified") for s in held | pending)
                admitted = []
                for symbol in selected:
                    industry = industries.get(symbol, "unclassified")
                    if counts[industry] < industry_cap:
                        counts[industry] += 1
                        admitted.append(symbol)
                selected = admitted
            slots = snapshot["max_positions"] - len(held | pending)
            daily_cap = snapshot.get("max_new_positions_per_day")
            if daily_cap is not None:
                # 下单后检查点落盘前重启，当日已发出的买单仍占用单日额度。
                submitted = sum(o["side"] == "buy" for o in today_orders)
                slots = min(slots, daily_cap - submitted)
            selected = selected[: max(0, slots)]
            if not selected:
                return
            if any(_price(prices.get(s)) is None for s in held):
                raise ValueError("持仓缺少当日价格，不能可靠计算敞口")
            mv = sum(positions[s]["qty"] * prices[s] for s in held)
            equity = acc["cash"] + mv
            reserved = sum(
                self._reserved(o, acc)
                for o in orders
                if o["status"] == "pending" and o["side"] == "buy"
            )
            available = max(0.0, acc["cash"] - reserved)
            capacity = max(0.0, equity * snapshot["max_exposure_pct"] - mv - reserved)
            target = equity * snapshot["max_exposure_pct"] / snapshot["max_positions"]
            budget = min(available, capacity, target * len(selected))
            weights = (
                [max(0.0, result.scores.get(s, 0.0)) for s in selected]
                if snapshot["position_sizing"] == "score_weight"
                else [1.0] * len(selected)
            )
            if not all(math.isfinite(w) for w in weights):
                raise ValueError("买入评分无法计算")
            if not sum(weights):
                weights = [1.0] * len(selected)
            total_weight = sum(weights)
            for symbol, weight in zip(selected, weights, strict=True):
                allocation = min(budget * weight / total_weight, target, available, capacity)
                price = prices[symbol]
                # 留出真实佣金和滑点，避免满额委托被资金预检整体拒绝。
                qty = paper.qty_from_amount(
                    max(0.0, allocation - paper.MIN_COMMISSION)
                    / (1 + acc["commission_pct"] + acc["slippage_bps"] / 10000),
                    price,
                )
                if qty <= 0:
                    self._event(state, symbol, "buy", "signal", "预算不足一手，未下单")
                    continue
                order = self._submit(state, orders, symbol, "buy", "signal", day, price, qty=qty)
                if order:
                    cost = self._reserved(order, acc)
                    available -= cost
                    capacity -= cost

    @staticmethod
    def _reserved(order: dict, acc: dict) -> float:
        price = _price(order.get("ref_price"))
        if price is None:
            raise ValueError("待成交买单缺少参考价，不能可靠计算资金占用")
        return order["qty"] * price * (1 + acc["slippage_bps"] / 10000) + paper.buy_fee(
            order["qty"], price, acc["commission_pct"]
        )

    def _holding_days(self, positions: dict, day: str) -> dict[str, int]:
        # 批量读取，不持账务锁；按每只股票实际交易日计数，周末不以自然日代替。
        starts = {
            s: min(lot["date"] for lot in p["lots"] if lot["qty"] > 0)
            for s, p in positions.items()
            if p["qty"] > 0
        }
        if not starts:
            return {}
        frame = self.screener.repo.get_daily_batch(
            list(starts),
            datetime.fromisoformat(min(starts.values())).date(),
            datetime.fromisoformat(day).date(),
            columns=["date", "symbol"],
        )
        if frame.is_empty():
            raise ValueError("缺少持仓交易日数据，无法检查最大持有天数")
        result = {}
        for symbol, start in starts.items():
            days = frame.filter(frame["symbol"] == symbol)["date"].unique().to_list()
            if not days:
                raise ValueError("缺少持仓交易日数据，无法检查最大持有天数")
            result[symbol] = sum(start < d.isoformat() <= day for d in days)
        return result

    def _sell_intents(
        self,
        state: dict,
        positions: dict,
        orders: list,
        prices: dict,
        *,
        attempt_day: str,
        market=False,
    ) -> None:
        for symbol, intent in list(state["exits"].items()):
            if positions.get(symbol, {}).get("qty", 0) <= 0:
                del state["exits"][symbol]
                continue
            price = _price(prices.get(symbol))
            if price is None:
                continue
            capacity = paper.sell_capacity(self.data_dir, symbol, state["account"])
            qty = (
                int(max(0, capacity[0] - capacity[1]) // paper.LOT_SIZE) * paper.LOT_SIZE
                if capacity
                else 0
            )
            if qty:
                self._submit(
                    state,
                    orders,
                    symbol,
                    "sell",
                    intent["reason"],
                    attempt_day,
                    price,
                    qty=qty,
                    order_type="market"
                    if market and intent["reason"] not in {"signal", "max_hold"}
                    else "next_open",
                )

    def _risk_tick(self, state: dict, now: datetime) -> None:
        if not in_continuous_session(now) or not self.quotes:
            return
        risk = state["snapshot"]["overrides"]
        if not state["exits"] and not any(
            risk.get(k) is not None
            for k in ("stop_loss", "take_profit", "trailing_stop", "trailing_take_profit_activate")
        ):
            return
        status = self.quotes.status()
        age = status.get("quote_age_ms")
        if age is None or not 0 <= age <= 90_000:
            state["risk_message"] = "实时快照过期，保护性风控等待新鲜行情"
            return
        frame, day = self.quotes.get_enriched_today()
        if day != now.date() or frame.is_empty() or "raw_close" not in frame.columns:
            return
        if "quote_ts" not in frame.columns:
            state["risk_message"] = "实时快照缺少时间戳，保护性风控等待可确认行情"
            return
        stamp = now.timestamp() * 1000
        prices = {
            r["symbol"]: r["raw_close"]
            for r in frame.select("symbol", "raw_close", "quote_ts").to_dicts()
            if isinstance(r["quote_ts"], (int, float)) and 0 <= stamp - r["quote_ts"] <= 90_000
        }
        with paper.PAPER_LOCK:
            _, positions, orders = self._check_account(state)
            state["risk_message"] = (
                "实时风控运行中"
                if all(s in prices for s, p in positions.items() if p["qty"] > 0)
                else "部分持仓行情过期，等待新鲜快照"
            )
            fills = paper.load_fills(self.data_dir, state["account"])
            for symbol, pos in positions.items():
                if pos["qty"] <= 0:
                    state["risk"].pop(symbol, None)
                    continue
                price = _price(prices.get(symbol))
                if price is None:
                    continue
                buys = [
                    (i, f)
                    for i, f in enumerate(fills)
                    if f.get("symbol") == symbol
                    and f.get("side") == "buy"
                    and f.get("kind", "fill") == "fill"
                ]
                if not buys:
                    raise ValueError("持仓缺少入场成交，无法计算风控基准")
                buy_index, buy = buys[-1]
                entry = float(buy["price"])
                factor = math.prod(
                    float(f["factor"])
                    for f in fills[buy_index + 1 :]
                    if f.get("symbol") == symbol and f.get("kind") == "corp_action"
                )
                entry /= factor
                previous = state["risk"].get(symbol, {})
                same = previous.get("entry_order") == buy["order_id"]
                peak = (
                    previous.get("peak", entry) * previous.get("factor", factor) / factor
                    if same
                    else entry
                )
                peak = max(peak, price)
                state["risk"][symbol] = {
                    "entry_order": buy["order_id"],
                    "peak": peak,
                    "factor": factor,
                }
                # T+1 与回测一样：入场日不触发保护性卖出，但记录后续观测峰值。
                if buy["date"] >= day.isoformat():
                    continue
                reason = risk_reason(state["snapshot"]["overrides"], entry, peak, price)
                if reason:
                    state["exits"].setdefault(
                        symbol, {"reason": reason, "bar": day.isoformat(), "price": price}
                    )
            self._save(state)
            self._sell_intents(
                state, positions, orders, prices, attempt_day=day.isoformat(), market=True
            )


def _price(value) -> float | None:
    if isinstance(value, (int, float)) and math.isfinite(value) and value > 0:
        return float(value)
    return None


def risk_reason(risk: dict, entry: float, peak: float, price: float) -> str | None:
    """实时观测点的风控阈值；不假定已知两次快照之间的高低点顺序。"""
    lines = []
    if risk.get("stop_loss") is not None:
        lines.append((entry * (1 - abs(risk["stop_loss"])), "stop_loss"))
    if risk.get("trailing_stop") is not None:
        lines.append((peak * (1 - abs(risk["trailing_stop"])), "trailing_stop"))
    activate = risk.get("trailing_take_profit_activate")
    drawdown = risk.get("trailing_take_profit_drawdown")
    if activate is not None and drawdown is not None and peak / entry - 1 >= activate:
        lines.append((peak * (1 - drawdown), "trailing_take_profit"))
    if lines:
        threshold, reason = max(lines, key=lambda v: v[0])
        if price <= threshold:
            return reason
    if risk.get("take_profit") is not None and price >= entry * (1 + abs(risk["take_profit"])):
        return "take_profit"
    return None
