"""施肥方案-土壤检测依据与肥料库存专用接口。

固定路径必须在通用 /api/{module} 资源路由之前注册（见 routers/__init__.py）。
动作型接口统一返回 {ok, message, data}，查询型接口直接返回领域视图。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.fertilizer_basis import fertilizer_basis_service

router = APIRouter(prefix="/api/fertilizer-basis", tags=["施肥检测依据与库存"])


class AdjustPayload(BaseModel):
    soil_test_id: int = Field(..., description="调整时采用的土壤检测记录 id")
    adjust_note: str = Field(default="", description="调整说明")


class ApplyPayload(BaseModel):
    plan_id: int = Field(..., description="施肥记录 id")
    request_quantity: float = Field(..., gt=0, description="施肥员填写的申领用量（千克）")
    batch_no: str | None = Field(default=None, description="肥料批次编号，缺省取首批")


class IssuePayload(BaseModel):
    quantity: float | None = Field(default=None, gt=0, description="本次领用数量，缺省领足剩余预留")
    soil_test_id: int | None = Field(default=None, description="领用核验的检测记录 id")


def _result(payload: tuple[dict[str, Any] | None, str]) -> dict[str, Any]:
    data, message = payload
    if data is None:
        return {"ok": False, "message": message, "data": None}
    return {"ok": True, "message": message, "data": data}


@router.get("/soil-tests")
def available_soil_tests(
    tree_code: str = Query(..., description="古树编号"),
    sample_date: str | None = Query(default=None, description="采样日期，精确匹配"),
) -> dict[str, Any]:
    """调整方案前筛选可用检测记录：同树、已公布、养分不足，其余逐条注明排除原因。"""
    return fertilizer_basis_service.available_soil_tests(tree_code, sample_date=sample_date)


@router.post("/plans/{plan_id}/adjust")
def adjust_plan(plan_id: int, payload: AdjustPayload) -> dict[str, Any]:
    """生效施肥调整并固化当时检测结论快照。"""
    return _result(
        fertilizer_basis_service.adjust_plan(
            plan_id, soil_test_id=payload.soil_test_id, adjust_note=payload.adjust_note
        )
    )


@router.get("/plans/{plan_id}/audit")
def plan_basis_audit(plan_id: int) -> dict[str, Any]:
    """回查施肥方案历次调整采用的检测结论，即使样本已退出候选列表。"""
    return fertilizer_basis_service.plan_basis_audit(plan_id)


@router.post("/applications")
def apply_fertilizer(payload: ApplyPayload) -> dict[str, Any]:
    """施肥员填写领用量发起申领，库存不足时按剩余可留量部分留料。"""
    return _result(
        fertilizer_basis_service.apply_fertilizer(
            plan_id=payload.plan_id,
            request_quantity=payload.request_quantity,
            batch_no=payload.batch_no,
        )
    )


@router.post("/applications/{application_id}/confirm")
def confirm_reservation(application_id: int) -> dict[str, Any]:
    """库管确认原次用量留料（现场尚未领取）。"""
    return _result(fertilizer_basis_service.confirm_reservation(application_id))


@router.post("/applications/{application_id}/withdraw")
def withdraw_application(application_id: int) -> dict[str, Any]:
    """申请退出候选：挂起资格但不释放已留料。"""
    return _result(fertilizer_basis_service.withdraw_application(application_id))


@router.post("/applications/{application_id}/restore")
def restore_application(application_id: int) -> dict[str, Any]:
    """复查改回养分不足后恢复资格，并重新核验适用检测依据。"""
    return _result(fertilizer_basis_service.restore_application(application_id))


@router.post("/applications/{application_id}/issue")
def issue_fertilizer(application_id: int, payload: IssuePayload) -> dict[str, Any]:
    """实际领用前核验检测依据，通过后核销预留库存。"""
    return _result(
        fertilizer_basis_service.issue_fertilizer(
            application_id,
            quantity=payload.quantity,
            soil_test_id=payload.soil_test_id,
        )
    )


@router.get("/applications/{application_id}")
def application_detail(application_id: int) -> dict[str, Any]:
    """申领详情附当前可用检测依据，供领用前核验。"""
    view = fertilizer_basis_service.application_view(application_id)
    if view is None:
        raise HTTPException(status_code=404, detail=f"申领记录 {application_id} 不存在")
    return view


@router.get("/inventory")
def inventory_view() -> list[dict[str, Any]]:
    """库管视图：批次总量、为各申请保留量、已核销与当前可用。"""
    return fertilizer_basis_service.batch_inventory_view()


@router.get("/soil-tests/{soil_test_id}/usage")
def soil_test_usage(soil_test_id: int) -> dict[str, Any]:
    """土壤检测侧回查样本被引用的预留与核销用量。"""
    return fertilizer_basis_service.soil_test_usage_view(soil_test_id)
