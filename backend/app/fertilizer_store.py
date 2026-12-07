"""肥料库存与检测依据留痕仓储。

与业务模块库（app.store）物理隔离：库存留料、领用核销和检测状态历史不属于
20 个业务模块，单独建表存放，避免干扰模块清单与运营概览统计。
写入沿用 BEGIN IMMEDIATE + 事务内快照的语义，保证并发申领下库存扣减一致。
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Iterator

from app.seed import SEED_ROWS

# 初始有限肥料批次：题目场景中库里只有 12 千克可用。
DEFAULT_BATCH = {
    "id": 1,
    "批次编号": "BATCH-0001",
    "肥料类型": "腐熟有机肥+复合肥(NPK15-15-15)",
    "库存总量": 12.0,
    "计量单位": "千克",
}


def _initial_status_history() -> list[dict[str, Any]]:
    """种子样本的初始结论轨迹，保证后续更正能与初始公布结论衔接。"""
    history: list[dict[str, Any]] = []
    for row in SEED_ROWS.get("soil_test", []):
        history.append({
            "soil_test_id": row["id"],
            "检测编号": row.get("检测编号"),
            "古树编号": row.get("古树编号"),
            "采样日期": row.get("检测日期"),
            "动作": "初始登记",
            "变更前结论": None,
            "变更后结论": row.get("status"),
            "变更时间": None,
        })
    return history


class FertilizerStore:
    """肥料批次、申领留料、领用核销与检测状态历史的持久化。"""

    def __init__(self) -> None:
        # 与主库同目录、不同文件，互不建表影响。
        db_path = os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3")
        self.path = Path(db_path).with_name("fertilizer.sqlite3")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active: ContextVar[tuple[sqlite3.Connection, dict[str, list[dict[str, Any]]]] | None] = (
            ContextVar("fertilizer_transaction", default=None)
        )
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS fertilizer_kv "
                "(name TEXT PRIMARY KEY, payload TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO fertilizer_kv(name, payload) VALUES (?, ?)",
                [
                    ("batches", json.dumps([dict(DEFAULT_BATCH)], ensure_ascii=False)),
                    ("applications", json.dumps([], ensure_ascii=False)),
                    ("status_history", json.dumps(_initial_status_history(), ensure_ascii=False)),
                ],
            )

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def _load(db: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
        state: dict[str, list[dict[str, Any]]] = {}
        for name, payload in db.execute("SELECT name, payload FROM fertilizer_kv"):
            state[name] = json.loads(payload)
        return state

    @contextmanager
    def edit(self) -> Iterator[dict[str, list[dict[str, Any]]]]:
        """开启写事务，事务内拿到完整状态快照，提交时整体写回。"""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            snapshot = self._load(db)
            token = self.active.set((db, snapshot))
            try:
                yield snapshot
                db.executemany(
                    "UPDATE fertilizer_kv SET payload=? WHERE name=?",
                    [
                        (json.dumps(rows, ensure_ascii=False), name)
                        for name, rows in snapshot.items()
                    ],
                )
            finally:
                self.active.reset(token)

    def state(self) -> dict[str, list[dict[str, Any]]]:
        active = self.active.get()
        if active is not None:
            return active[1]
        with closing(self.connect()) as db:
            return self._load(db)

    def batches(self) -> list[dict[str, Any]]:
        return self.state()["batches"]

    def applications(self) -> list[dict[str, Any]]:
        return self.state()["applications"]

    def status_history(self) -> list[dict[str, Any]]:
        return self.state()["status_history"]

    def find_application(self, application_id: int) -> dict[str, Any] | None:
        return next(
            (row for row in self.applications() if row["id"] == application_id),
            None,
        )

    def find_batch(self, batch_no: str) -> dict[str, Any] | None:
        return next(
            (row for row in self.batches() if row["批次编号"] == batch_no),
            None,
        )


fertilizer_store = FertilizerStore()
