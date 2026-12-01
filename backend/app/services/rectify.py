"""整改督办领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。
会议派发的验收申请按整改授权回执门控：同一决议事项同时仅有一个单位可
据授权提交与验收；失去资格者的整改单保留供回看，但不能继续提交。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.rectify_auth import ACTIVE_STATUSES
from app.store import store


class RectifyService(BaseModuleService):
    MODULE = "rectify"
    ENTITY = "整改单"
    OPERATION_TERM = "验收整改"
    ACTION_HOLD = None
    LIST_FIELDS = ["整改事项", "责任单位", "整改期限", "验收结果", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["整改事项", "责任单位", "整改期限"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"验收整改": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action in ("提交确认", "验收整改"):
            block = self._authorization_block(entry_id, action)
            if block:
                return None, block
        entry, message = super()._run_action(entry_id, action)
        if entry and action == "验收整改":
            entry["验收结果"] = "已验收合格"
        return entry, message

    @staticmethod
    def _authorization_block(entry_id: int, action: str) -> str | None:
        """按整改授权回执核验本单能否继续提交/验收；未关联回执的整改单不拦截。"""
        refs = store.get_refs_to("rectify", entry_id, "auth_rectify")
        if not refs:
            return None
        receipts = [store.find("rectify_auth", ref["source_id"]) for ref in refs]
        receipts = [r for r in receipts if r]
        if not receipts:
            return None
        entry = store.find("rectify", entry_id)
        if entry is None:
            return None
        resolution = str(receipts[0].get("决议事项", "")).strip()
        active = [
            r for r in store.rows("rectify_auth")
            if str(r.get("决议事项", "")).strip() == resolution
            and r.get("status") in ACTIVE_STATUSES
        ]
        unit = entry.get("责任单位", "")
        if not active:
            return f"整改授权回执已失效，{unit} 已提交的材料仅供回看，不能继续{action}"
        current = active[-1]
        holder = current.get("承办单位", "")
        if unit != holder:
            return (
                f"整改授权已改签至 {holder}（回执 {current['登记编号']}），"
                f"{unit} 已提交的材料可回看，但不能继续{action}"
            )
        if action == "验收整改" and current.get("status") != "已确认":
            return (
                f"授权回执 {current['登记编号']} 尚未确认，"
                f"{holder} 确认签领后才能发起验收"
            )
        return None
