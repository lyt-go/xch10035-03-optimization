"""土壤检测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

结论每次流转都写入独立的状态历史（app.fertilizer_store），
供施肥方案在调整与回查时核对「当时采用的检测结论」，避免结论更正后错引样本。
"""
from __future__ import annotations

from datetime import datetime

from app.fertilizer_store import fertilizer_store
from app.services.base import BaseModuleService


class SoilTestService(BaseModuleService):
    MODULE = "soil_test"
    ENTITY = "检测记录"
    OPERATION_TERM = "确认达标"
    ACTION_HOLD = None
    LIST_FIELDS = ["检测编号", "古树编号", "有机质含量", "pH值", "速效氮", "速效磷", "检测人", "检测日期"]
    REQUIRED_FIELDS = ["检测编号", "古树编号", "有机质含量"]
    STATUS_ORDER = ["已检测", "养分达标", "养分不足", "已改良"]
    ACTION_RULES = {"确认达标": "养分达标", "标记不足": "养分不足", "改良完成": "已改良"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict | None, str]:
        before = self.get_entry(entry_id)
        result = super().run_action(entry_id, action)
        entry, message = result
        # 仅在状态确实变更时留痕；动作失败不产生历史。
        if entry is not None and before is not None and entry.get("status") != before.get("status"):
            with fertilizer_store.edit() as state:
                state["status_history"].append({
                    "soil_test_id": entry["id"],
                    "检测编号": entry.get("检测编号"),
                    "古树编号": entry.get("古树编号"),
                    "采样日期": entry.get("检测日期"),
                    "动作": action,
                    "变更前结论": before.get("status"),
                    "变更后结论": entry.get("status"),
                    "变更时间": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
        return result
