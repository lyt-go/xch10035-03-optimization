"""施肥方案关联的检测依据筛选、库存留料与调整快照领域服务。

设计目标（对应业务约束）：
1. 调整方案前先筛选「可用检测记录」：同古树编号 + 已公布结论 + 结论为养分不足，
   其他树的不足记录、未公布结论（已检测）的样本一律不进入可用范围，并注明排除原因；
2. 检测结论更正全过程留痕，施肥调整生效时固化当时结论快照，
   之后样本结论再更正、甚至退出候选列表，已生效调整仍可按原采样结论回查；
3. 有限肥料批次按申领留料（reserved）→ 库管确认（confirmed）→ 现场领用核销（issued）
   流转；退出资格只挂起不释放留料，恢复资格后原申请仍可按原用量领用；
4. 实际领用前再次核验适用于该古树的检测依据，依据失效则拒绝核销。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.fertilizer_store import fertilizer_store
from app.services.base import BaseModuleService
from app.store import store

# 已公布结论：样本从「已检测」流转后才算公布；「已检测」表示结论尚未公布。
PUBLISHED_STATUSES = ("养分达标", "养分不足", "已改良")
# 可作为施肥依据的唯一结论。
BASIS_STATUS = "养分不足"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class FertilizerBasisService:
    """检测依据筛选、调整快照与肥料库存留料核销的领域逻辑。"""

    # ------------------------------------------------------------------
    # 一、可用检测依据筛选
    # ------------------------------------------------------------------
    def available_soil_tests(
        self,
        tree_code: str,
        *,
        sample_date: str | None = None,
    ) -> dict[str, Any]:
        """按古树编号（可叠加采样日期）筛选可作为施肥依据的土壤检测记录。

        可用条件必须同时满足：
        - 古树编号完全一致（其他树的不足记录排除）；
        - 结论已公布，即状态不在「已检测」（未公布结论的样本排除）；
        - 结论为「养分不足」（达标/已改良不能作为施肥依据）。
        返回可用列表与逐条排除原因，供前端展示与库管核验。
        """
        tree_code = (tree_code or "").strip()
        sample_date = (sample_date or "").strip() or None
        available: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []

        for row in store.rows("soil_test"):
            row_tree = str(row.get("古树编号") or "")
            row_date = str(row.get("检测日期") or "")
            # 采样日期只在传入时参与过滤，且对可用/排除判定一视同仁。
            if sample_date and row_date != sample_date:
                continue
            if row_tree != tree_code:
                # 其他树的记录（含其他树的养分不足）一律不进入可用范围。
                excluded.append({
                    "检测编号": row.get("检测编号"),
                    "古树编号": row_tree,
                    "检测日期": row_date,
                    "当前结论": row.get("status"),
                    "排除原因": "其他古树的检测记录，不得作为本树施肥依据",
                })
                continue
            status = str(row.get("status") or "")
            if status == "已检测" or status not in PUBLISHED_STATUSES:
                excluded.append({
                    "检测编号": row.get("检测编号"),
                    "古树编号": row_tree,
                    "检测日期": row_date,
                    "当前结论": status,
                    "排除原因": "检测结论尚未公布，不能作为施肥依据",
                })
                continue
            if status != BASIS_STATUS:
                excluded.append({
                    "检测编号": row.get("检测编号"),
                    "古树编号": row_tree,
                    "检测日期": row_date,
                    "当前结论": status,
                    "排除原因": f"当前结论为「{status}」，非养分不足，不构成施肥依据",
                })
                continue
            available.append(self._basis_view(row))

        # 同树多条可用时，采样日期新的在前，便于施肥员选用最新依据。
        available.sort(key=lambda item: item["检测日期"], reverse=True)
        return {
            "古树编号": tree_code,
            "采样日期": sample_date,
            "可用记录": available,
            "排除记录": excluded,
            "可用数量": len(available),
        }

    @staticmethod
    def _basis_view(row: dict[str, Any]) -> dict[str, Any]:
        """从检测记录抽取施肥依据视图，附带完整结论更正轨迹。"""
        history = [
            item for item in fertilizer_store.status_history()
            if item.get("soil_test_id") == row["id"]
        ]
        return {
            "soil_test_id": row["id"],
            "检测编号": row.get("检测编号"),
            "古树编号": row.get("古树编号"),
            "检测日期": row.get("检测日期"),
            "检测人": row.get("检测人"),
            "当前结论": row.get("status"),
            "结论轨迹": history,
        }

    def _find_usable_test(
        self, tree_code: str, soil_test_id: int | None
    ) -> tuple[dict[str, Any] | None, str]:
        """核验指定（或该树当前唯一可用）检测依据是否仍可用于施肥。"""
        scope = self.available_soil_tests(tree_code)
        usable = scope["可用记录"]
        if soil_test_id is None:
            if not usable:
                return None, "该古树当前没有可用的养分不足检测依据，禁止按施肥方案继续领用"
            if len(usable) > 1:
                ids = "、".join(str(item["soil_test_id"]) for item in usable)
                return None, f"该古树存在多条可用依据（{ids}），须明确检测依据后再操作"
            return next(row for row in store.rows("soil_test") if row["id"] == usable[0]["soil_test_id"]), ""
        selected = next(
            (row for row in store.rows("soil_test") if row["id"] == soil_test_id),
            None,
        )
        if selected is None:
            return None, f"检测记录 {soil_test_id} 不存在，无法核验"
        if str(selected.get("古树编号") or "") != tree_code:
            return None, "检测依据属于其他古树，不得用于本次施肥"
        if str(selected.get("status") or "") != BASIS_STATUS:
            return None, (
                f"检测记录 {selected.get('检测编号')} 当前结论为"
                f"「{selected.get('status')}」，已不是养分不足，禁止作为领用依据"
            )
        return selected, ""

    # ------------------------------------------------------------------
    # 二、施肥调整：固化当时检测结论快照
    # ------------------------------------------------------------------
    def adjust_plan(
        self,
        plan_id: int,
        *,
        soil_test_id: int,
        adjust_note: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """调整方案前筛选依据，并把当时采用的检测结论快照固化到施肥记录。

        快照写入 fertilizer_plan 行的 basis_snapshots，检测记录之后如何更正
        都不会回写快照；已生效的历史调整永远能回查当时采用的结论与采样日期。
        """
        with store.edit("fertilizer_plan"):
            plan = store.find("fertilizer_plan", plan_id)
            if plan is None:
                return None, f"施肥记录 {plan_id} 不存在或已归档"
            tree_code = str(plan.get("古树编号") or "")
            selected, error = self._find_usable_test(tree_code, soil_test_id)
            if selected is None:
                return None, error

            snapshot = {
                "快照编号": f"SNAP-{plan_id}-{len(plan.get('basis_snapshots', [])) + 1}",
                "soil_test_id": selected["id"],
                "检测编号": selected.get("检测编号"),
                "古树编号": selected.get("古树编号"),
                "采样日期": selected.get("检测日期"),
                "采用时结论": selected.get("status"),
                "调整说明": adjust_note or "施肥调整",
                "生效时间": _now(),
            }
            plan.setdefault("basis_snapshots", []).append(snapshot)
            plan["status"] = "已调整"
            plan["pending"] = False
            plan["关联检测编号"] = selected.get("检测编号")
            return {
                "施肥记录": dict(plan),
                "检测依据快照": snapshot,
                "提示": "已按当时「养分不足」结论固化依据，后续检测更正不影响本次调整",
            }, "施肥调整已生效并固化检测依据快照"

    def plan_basis_audit(self, plan_id: int) -> dict[str, Any]:
        """回查某条施肥方案历次生效调整采用的检测结论（含样本已退出候选的情形）。"""
        plan = store.find("fertilizer_plan", plan_id)
        if plan is None:
            return {"施肥记录id": plan_id, "存在": False, "依据快照": [], "当前可用依据": []}
        scope = self.available_soil_tests(str(plan.get("古树编号") or ""))
        snapshots = list(plan.get("basis_snapshots", []))
        # 标注每个快照引用的样本当前是否仍在候选列表，结论是否已被更正。
        current_ids = {item["soil_test_id"] for item in scope["可用记录"]}
        for snapshot in snapshots:
            current = next(
                (row for row in store.rows("soil_test") if row["id"] == snapshot["soil_test_id"]),
                None,
            )
            snapshot["样本当前结论"] = current.get("status") if current else "样本已不存在"
            snapshot["是否仍在候选列表"] = snapshot["soil_test_id"] in current_ids
            snapshot["结论是否已更正"] = (
                current is not None
                and current.get("status") != snapshot["采用时结论"]
            )
        return {
            "施肥记录id": plan_id,
            "施肥编号": plan.get("施肥编号"),
            "古树编号": plan.get("古树编号"),
            "存在": True,
            "依据快照": snapshots,
            "当前可用依据": scope["可用记录"],
        }

    # ------------------------------------------------------------------
    # 三、有限肥料：申领留料 → 库管确认 → 退出/恢复 → 领用核销
    # ------------------------------------------------------------------
    def apply_fertilizer(
        self,
        *,
        plan_id: int,
        request_quantity: float,
        batch_no: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """施肥员填写领用量发起申领；库存不足时按剩余可留量部分留料。

        留料只与同批次其他有效（未取消、未核销完）申领竞争；
        申请者失去资格（退出）只挂起申请，不释放已留料。
        """
        plan = store.find("fertilizer_plan", plan_id)
        if plan is None:
            return None, f"施肥记录 {plan_id} 不存在或已归档"
        tree_code = str(plan.get("古树编号") or "")
        if request_quantity <= 0:
            return None, "申领用量必须大于 0"

        with fertilizer_store.edit() as state:
            batches = state["batches"]
            if batch_no is None:
                batch = batches[0]
            else:
                batch = next((row for row in batches if row["批次编号"] == batch_no), None)
                if batch is None:
                    return None, f"肥料批次 {batch_no} 不存在"
            free_quantity = self._free_quantity(state, batch)
            if free_quantity <= 0:
                return None, f"批次 {batch['批次编号']} 已无可用库存，无法留料"

            granted = min(float(request_quantity), free_quantity)
            application = {
                "id": max((int(row["id"]) for row in state["applications"]), default=0) + 1,
                "施肥记录id": plan_id,
                "施肥编号": plan.get("施肥编号"),
                "古树编号": tree_code,
                "批次编号": batch["批次编号"],
                "申请用量": float(request_quantity),
                "预留用量": round(granted, 3),
                "已核销量": 0.0,
                "留料确认": False,
                "资格状态": "在候选",
                "soil_test_id": None,
                "创建时间": _now(),
                "更新时间": _now(),
            }
            state["applications"].append(application)
            satisfied = granted >= float(request_quantity)
            message = (
                "留料成功，等待库管确认"
                if satisfied
                else f"库存仅余 {round(free_quantity, 3)} 千克，已按剩余量部分留料"
            )
            return dict(application), message

    def confirm_reservation(self, application_id: int) -> tuple[dict[str, Any] | None, str]:
        """库管确认原次用量的留料（现场尚未领取）。"""
        with fertilizer_store.edit() as state:
            application = next(
                (row for row in state["applications"] if row["id"] == application_id),
                None,
            )
            if application is None:
                return None, f"申领记录 {application_id} 不存在"
            if application["资格状态"] == "已退出":
                return None, "该申请已退出候选，不能确认留料；待恢复资格后再处理"
            application["留料确认"] = True
            application["更新时间"] = _now()
            return dict(application), "库管已确认留料，肥料为原申请保留"

    def withdraw_application(self, application_id: int) -> tuple[dict[str, Any] | None, str]:
        """让申请退出候选：挂起申请但保留已留料，不释放给其他申请。"""
        with fertilizer_store.edit() as state:
            application = next(
                (row for row in state["applications"] if row["id"] == application_id),
                None,
            )
            if application is None:
                return None, f"申领记录 {application_id} 不存在"
            if application["资格状态"] == "已核销":
                return None, "已完成领用核销的申请不能退出"
            application["资格状态"] = "已退出"
            application["更新时间"] = _now()
            return dict(application), (
                "申请已退出候选；已留料继续为原申请保留，不释放给其他申请"
            )

    def restore_application(self, application_id: int) -> tuple[dict[str, Any] | None, str]:
        """检测复查改回养分不足后恢复申请资格；恢复时重新核验检测依据。"""
        with fertilizer_store.edit() as state:
            application = next(
                (row for row in state["applications"] if row["id"] == application_id),
                None,
            )
            if application is None:
                return None, f"申领记录 {application_id} 不存在"
            if application["资格状态"] != "已退出":
                return None, "仅已退出候选的申请可以恢复资格"
            selected, error = self._find_usable_test(application["古树编号"], None)
            if selected is None:
                return None, f"恢复失败：{error}"
            application["资格状态"] = "在候选"
            application["soil_test_id"] = selected["id"]
            application["更新时间"] = _now()
            return dict(application), (
                f"资格已恢复，适用检测依据 {selected.get('检测编号')}；"
                "原留料仍为该申请保留，可按原预留用量领用"
            )

    def issue_fertilizer(
        self,
        application_id: int,
        *,
        quantity: float | None = None,
        soil_test_id: int | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """现场实际领用：先核验当前仍适用于该古树的检测依据，再核销库存。

        - 退出候选的申请拒绝领用；
        - 检测依据已更正为非不足的拒绝领用，避免错引另一份样本；
        - 领用量不得超过该申请预留用量（部分核销允许多次领用）。
        """
        with fertilizer_store.edit() as state:
            application = next(
                (row for row in state["applications"] if row["id"] == application_id),
                None,
            )
            if application is None:
                return None, f"申领记录 {application_id} 不存在"
            if application["资格状态"] == "已退出":
                return None, "申请已退出候选，须先恢复资格并核验检测依据后再领用"
            if application["资格状态"] == "已核销":
                return None, "该申请预留用量已全部核销"

            selected, error = self._find_usable_test(application["古树编号"], soil_test_id)
            if selected is None:
                return None, f"领用核验失败：{error}"

            remaining_reserved = application["预留用量"] - application["已核销量"]
            issue_quantity = remaining_reserved if quantity is None else float(quantity)
            if issue_quantity <= 0:
                return None, "领用数量必须大于 0"
            if issue_quantity > remaining_reserved + 1e-9:
                return None, (
                    f"领用量 {issue_quantity} 超过该申请剩余预留 "
                    f"{round(remaining_reserved, 3)} 千克"
                )
            application["已核销量"] = round(application["已核销量"] + issue_quantity, 3)
            application["soil_test_id"] = selected["id"]
            application["更新时间"] = _now()
            if application["已核销量"] >= application["预留用量"] - 1e-9:
                application["资格状态"] = "已核销"
            return dict(application), (
                f"已按检测依据 {selected.get('检测编号')}（结论：养分不足）"
                f"核销领用 {round(issue_quantity, 3)} 千克"
            )

    # ------------------------------------------------------------------
    # 四、查询：库存留料视图与检测用量核销回查
    # ------------------------------------------------------------------
    @staticmethod
    def _reserved_quantity(state: dict[str, list[dict[str, Any]]], batch_no: str) -> float:
        """统计批次仍被占用的留料：未取消且未核销完的预留余量之和。

        已退出候选的申请其留料仍计入占用（不释放），已核销部分转为实际出库。
        """
        total = 0.0
        for row in state["applications"]:
            if row["批次编号"] != batch_no:
                continue
            if row["资格状态"] == "已取消":
                continue
            total += max(row["预留用量"] - row["已核销量"], 0.0)
        return round(total, 3)

    @staticmethod
    def _issued_quantity(state: dict[str, list[dict[str, Any]]], batch_no: str) -> float:
        """统计批次已经现场领用核销的出库量。"""
        return round(
            sum(
                row["已核销量"]
                for row in state["applications"]
                if row["批次编号"] == batch_no
            ),
            3,
        )

    def _free_quantity(
        self, state: dict[str, list[dict[str, Any]]], batch: dict[str, Any]
    ) -> float:
        """当前还能用于新申领的量：总量扣除已出库与全部在途留料（含退出未释放的）。"""
        reserved = self._reserved_quantity(state, batch["批次编号"])
        issued = self._issued_quantity(state, batch["批次编号"])
        return round(float(batch["库存总量"]) - reserved - issued, 3)

    def batch_inventory_view(self) -> list[dict[str, Any]]:
        """库管视图：每个批次的总量、为各申请保留多少、剩余可用与已核销出库。"""
        state = fertilizer_store.state()
        view: list[dict[str, Any]] = []
        for batch in state["batches"]:
            related = [row for row in state["applications"] if row["批次编号"] == batch["批次编号"]]
            reserved = self._reserved_quantity(state, batch["批次编号"])
            issued = self._issued_quantity(state, batch["批次编号"])
            view.append({
                "批次编号": batch["批次编号"],
                "肥料类型": batch["肥料类型"],
                "计量单位": batch["计量单位"],
                "库存总量": batch["库存总量"],
                "已留料总量": reserved,
                "已核销出库": issued,
                "当前可用": round(float(batch["库存总量"]) - reserved - issued, 3),
                "留料明细": [
                    {
                        "申领id": row["id"],
                        "施肥编号": row["施肥编号"],
                        "古树编号": row["古树编号"],
                        "申请用量": row["申请用量"],
                        "预留用量": row["预留用量"],
                        "已核销量": row["已核销量"],
                        "留料确认": row["留料确认"],
                        "资格状态": row["资格状态"],
                    }
                    for row in related
                ],
            })
        return view

    def soil_test_usage_view(self, soil_test_id: int) -> dict[str, Any]:
        """土壤检测侧回查：某份样本被哪些申领/核销引用，用量是否已核销。"""
        test = next(
            (row for row in store.rows("soil_test") if row["id"] == soil_test_id),
            None,
        )
        if test is None:
            return {"soil_test_id": soil_test_id, "存在": False, "引用记录": []}
        references = [
            {
                "申领id": row["id"],
                "施肥编号": row["施肥编号"],
                "古树编号": row["古树编号"],
                "预留用量": row["预留用量"],
                "已核销量": row["已核销量"],
                "是否已核销": row["资格状态"] == "已核销",
                "资格状态": row["资格状态"],
            }
            for row in fertilizer_store.applications()
            if row.get("soil_test_id") == soil_test_id
        ]
        return {
            "soil_test_id": soil_test_id,
            "存在": True,
            "检测编号": test.get("检测编号"),
            "古树编号": test.get("古树编号"),
            "当前结论": test.get("status"),
            "引用记录": references,
            "累计核销量": round(sum(item["已核销量"] for item in references), 3),
        }

    def application_view(self, application_id: int) -> dict[str, Any] | None:
        application = fertilizer_store.find_application(application_id)
        if application is None:
            return None
        view = dict(application)
        # 附带当前检测依据核验结果，便于实际领用前人工复核。
        scope = self.available_soil_tests(application["古树编号"])
        view["当前可用依据"] = scope["可用记录"]
        return view


fertilizer_basis_service = FertilizerBasisService()
