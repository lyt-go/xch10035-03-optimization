"""业务路由汇总：专用业务路由必须优先注册，避免被动态/{module}路由抢先匹配。"""
from __future__ import annotations

from app.routers import cross_module, fertilizer_basis, resource

ROUTERS = [fertilizer_basis, cross_module, resource]
