"""整改授权回执领域服务：会议决议承办归属的签领、确认、改签与授权查询。

业务规则：
- 会议决议确认后才能从会议端派发签领请求，生成授权回执（待确认）。
- 同一决议事项同时仅有一个有效回执（待确认/已确认），即仅一个单位可据授权发起验收。
- 同一签领标识（断网重发）只产生一份授权；不同决议事项即使同一单位承办也分别记录。
- 改签作废旧回执（确认人与协办记录保留不抹除），为接班单位生成新回执与新整改单，
  原承办单位的整改单保留供回看，但不能再提交或验收。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

ACTIVE_STATUSES = ("待确认", "已确认")


class RectifyAuthService(BaseModuleService):
    MODULE = "rectify_auth"
    ENTITY = "授权回执"
    OPERATION_TERM = "确认签领"
    ACTION_HOLD = None
    LIST_FIELDS = ["决议事项", "整改事项", "承办单位", "签领人", "确认人", "协办记录",
                   "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["决议事项", "整改事项", "承办单位"]
    STATUS_ORDER = ["待确认", "已确认", "已改签", "已作废"]
    ACTION_RULES = {"确认签领": "已确认", "作废回执": "已作废"}
    NEGATIVE_ACTIONS = ["作废回执"]

    # ── 查询辅助 ──

    @staticmethod
    def _receipts_for_resolution(resolution: str, rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        source = rows if rows is not None else store.rows(RectifyAuthService.MODULE)
        return [r for r in source if str(r.get("决议事项", "")).strip() == resolution]

    @staticmethod
    def _active_receipt(resolution: str, rows: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
        """决议事项当前有效（待确认/已确认）的回执，即当前授权。"""
        active = [
            r for r in RectifyAuthService._receipts_for_resolution(resolution, rows)
            if r.get("status") in ACTIVE_STATUSES
        ]
        return active[-1] if active else None

    def receipts_for_meeting(self, meeting_id: int) -> list[dict[str, Any]] | None:
        """会议端查看本会议决议事项的承办归属（哪项整改由谁接手）。"""
        meeting = store.find("meeting", meeting_id)
        if meeting is None:
            return None
        resolution = str(meeting.get("决议事项", "")).strip()
        return self._receipts_for_resolution(resolution)

    # ── 会议端：发送签领请求 ──

    def send_claim(
        self,
        meeting_id: int,
        unit: str,
        claimant: str = "",
        idem_key: str = "",
        item: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """从会议端为决议事项派发签领请求，生成授权回执与验收申请整改单。

        幂等：同一签领标识只产生一份授权；同一决议事项同一单位不重复登记；
        不同决议事项即使同一单位承办也分别记录。
        """
        meeting = store.find("meeting", meeting_id)
        if meeting is None:
            return None, f"会议记录 {meeting_id} 不存在或已归档"
        if meeting.get("status") != "已确认":
            return None, "会议决议尚未确认，不能派发签领请求"
        unit = unit.strip()
        if not unit:
            return None, "缺少承办单位，无法签发授权回执"
        resolution = str(meeting.get("决议事项", "")).strip()
        if not resolution:
            return None, "会议缺少决议事项，无法派发签领"
        claimant = claimant.strip()
        item = (item or "").strip() or resolution
        idem_key = (idem_key or "").strip() or f"claim-{meeting_id}-{unit}"
        meeting_no = str(meeting.get("登记编号", ""))

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            # 断网重发：同一签领标识只产生一份授权
            for row in rows:
                if row.get("签领标识") == idem_key:
                    return row, f"同一签领请求已生成回执 {row['登记编号']}，未重复登记"
            active = self._active_receipt(resolution, rows)
            if active is not None:
                if active.get("承办单位") == unit:
                    return active, (
                        f"{unit} 已持有该决议事项的签领回执 {active['登记编号']}，"
                        "同一事项不重复登记"
                    )
                return None, (
                    f"该决议事项已派发给 {active.get('承办单位')}"
                    f"（回执 {active['登记编号']}），如需更换承办单位请使用改签"
                )
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            receipt = {
                "id": new_id,
                "status": "待确认",
                "pending": True,
                "abnormal": False,
                "决议事项": resolution,
                "整改事项": item,
                "承办单位": unit,
                "签领人": claimant,
                "确认人": "",
                "协办记录": "",
                "签领标识": idem_key,
                "会议编号": meeting_no,
                "登记编号": f"AUTH-{new_id:04d}",
                "负责人": meeting.get("负责人", ""),
                "生效版本": "v1.0",
                "备注说明": f"会议 {meeting_no} 派发的验收申请",
            }
            rows.append(receipt)
            rectify = store.insert_module_row("rectify", {
                "整改事项": item,
                "责任单位": unit,
                "整改期限": meeting.get("落实期限", ""),
                "验收结果": "待验收",
                "负责人": claimant or meeting.get("负责人", ""),
                "生效版本": "v1.0",
                "备注说明": f"由会议 {meeting_no} 派发的验收申请（回执 {receipt['登记编号']}）",
            }, "RECT")
            store.link_ref(self.MODULE, new_id, "meeting", meeting_id, "auth_meeting")
            store.link_ref(self.MODULE, new_id, "rectify", rectify["id"], "auth_rectify")
            return receipt, (
                f"签领请求已送出，回执 {receipt['登记编号']} 待确认；"
                f"已为 {unit} 生成验收申请 {rectify['登记编号']}"
            )

    # ── 责任单位：确认签领 ──

    def confirm(self, receipt_id: int, confirmer: str = "") -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            return self._confirm(receipt_id, confirmer)

    def _confirm(self, receipt_id: int, confirmer: str = "") -> tuple[dict[str, Any] | None, str]:
        rows = store.rows(self.MODULE)
        receipt = next((r for r in rows if r["id"] == receipt_id), None)
        if receipt is None:
            return None, f"{self.ENTITY} {receipt_id} 不存在或已归档"
        status = receipt.get("status")
        if status == "已确认":
            return receipt, f"回执 {receipt['登记编号']} 此前已确认，无需重复操作"
        if status == "已改签":
            active = self._active_receipt(str(receipt.get("决议事项", "")).strip(), rows)
            successor = f"，当前授权单位为 {active['承办单位']}" if active else ""
            return None, f"回执 {receipt['登记编号']} 已被改签{successor}，不能确认"
        if status == "已作废":
            return None, f"回执 {receipt['登记编号']} 已作废，不能确认"
        # 承办冲突：同一决议事项同时仅有一个单位可据授权发起验收
        others = [
            r for r in rows
            if r["id"] != receipt_id
            and str(r.get("决议事项", "")).strip() == str(receipt.get("决议事项", "")).strip()
            and r.get("status") == "已确认"
        ]
        if others:
            holder = others[-1]
            return None, (
                f"该决议事项已由 {holder['承办单位']}（回执 {holder['登记编号']}）确认承办，"
                "同一决议事项同时仅有一个单位可据授权发起验收"
            )
        confirmer = (confirmer or "").strip() or str(receipt.get("负责人") or "") or "会议负责人"
        receipt["status"] = "已确认"
        receipt["pending"] = False
        receipt["确认人"] = confirmer
        self._append_log(receipt, f"{confirmer} 确认签领")
        return receipt, (
            f"回执 {receipt['登记编号']} 已确认，"
            f"{receipt['承办单位']} 取得该决议事项的整改授权"
        )

    # ── 会议负责人：改签承办 ──

    def reassign_for_meeting(
        self, meeting_id: int, new_unit: str, operator: str = ""
    ) -> tuple[dict[str, Any] | None, str]:
        meeting = store.find("meeting", meeting_id)
        if meeting is None:
            return None, f"会议记录 {meeting_id} 不存在或已归档"
        resolution = str(meeting.get("决议事项", "")).strip()
        active = self._active_receipt(resolution)
        if active is None:
            return None, "该会议决议尚未派发签领，无需改签"
        operator = (operator or "").strip() or str(meeting.get("负责人") or "") or "会议负责人"
        return self.reassign(active["id"], new_unit, operator)

    def reassign(
        self, receipt_id: int, new_unit: str, operator: str = ""
    ) -> tuple[dict[str, Any] | None, str]:
        """把当前有效回执改签给另一单位。

        旧回执转为已改签，确认人与协办记录保留不抹除；新回执携带承接说明，
        接班方可识别材料归属；重复改签同一单位幂等返回已生成的接班回执。
        """
        new_unit = (new_unit or "").strip()
        if not new_unit:
            return None, "缺少新承办单位，无法改签"
        operator = (operator or "").strip() or "会议负责人"
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            old = next((r for r in rows if r["id"] == receipt_id), None)
            if old is None:
                return None, f"{self.ENTITY} {receipt_id} 不存在或已归档"
            resolution = str(old.get("决议事项", "")).strip()
            if old.get("status") not in ACTIVE_STATUSES:
                # 幂等：改签已生效时返回既有接班回执，不重复登记
                successor = self._active_receipt(resolution, rows)
                if old.get("status") == "已改签" and successor and successor.get("承办单位") == new_unit:
                    return successor, (
                        f"改签此前已生效，{new_unit} 的回执 {successor['登记编号']} 未重复登记"
                    )
                return None, f"回执 {old['登记编号']} 当前状态为 {old.get('status')}，不能改签"
            old_unit = str(old.get("承办单位", ""))
            if old_unit == new_unit:
                return None, "新承办单位与原承办单位相同，无需改签"

            old_log = str(old.get("协办记录", "")).strip()
            old_confirmer = str(old.get("确认人", "")).strip()
            old_no = str(old.get("登记编号", ""))
            meeting_no = str(old.get("会议编号", ""))

            # 旧回执作废为已改签：确认人、协办记录保留不抹除
            old["status"] = "已改签"
            old["pending"] = False
            self._append_log(old, f"承办权已由{operator}改签至{new_unit}")

            # 新回执：携带承接说明，接班方可识别材料归属
            new_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
            carry = [f"承接自{old_unit}（原回执 {old_no}，确认人：{old_confirmer or '无'}）"]
            if old_log:
                carry.append(f"原承办单位已提交材料：{old_log}")
            receipt = {
                "id": new_id,
                "status": "待确认",
                "pending": True,
                "abnormal": False,
                "决议事项": resolution,
                "整改事项": old.get("整改事项", ""),
                "承办单位": new_unit,
                "签领人": "",
                "确认人": "",
                "协办记录": "；".join(carry),
                "签领标识": f"{old.get('签领标识', '')}:reassign:{new_id}",
                "会议编号": meeting_no,
                "登记编号": f"AUTH-{new_id:04d}",
                "负责人": old.get("负责人", ""),
                "生效版本": "v1.0",
                "备注说明": f"由会议 {meeting_no} 改签派发",
            }
            rows.append(receipt)

            # 原承办单位的整改单保留供回看，标注材料归属
            old_refs = store.get_refs_from(self.MODULE, receipt_id, "auth_rectify")
            old_rectify_nos: list[str] = []
            for ref in old_refs:
                target = store.find("rectify", ref["target_id"])
                if target:
                    old_rectify_nos.append(str(target.get("登记编号", "")))
                    store.append_rectify_note(
                        ref["target_id"],
                        f"承办权已改签至{new_unit}（回执 {receipt['登记编号']}），"
                        "本单位已提交材料仅供回看",
                    )
            note = f"由会议 {meeting_no} 改签派发"
            if old_rectify_nos:
                note += f"，原承办单位{old_unit}材料见 {'、'.join(old_rectify_nos)}"
            rectify = store.insert_module_row("rectify", {
                "整改事项": old.get("整改事项", ""),
                "责任单位": new_unit,
                "整改期限": "",
                "验收结果": "待验收",
                "负责人": old.get("负责人", ""),
                "生效版本": "v1.0",
                "备注说明": note,
            }, "RECT")
            meeting_refs = store.get_refs_from(self.MODULE, receipt_id, "auth_meeting")
            for ref in meeting_refs:
                store.link_ref(self.MODULE, new_id, "meeting", ref["target_id"], "auth_meeting")
            store.link_ref(self.MODULE, new_id, "rectify", rectify["id"], "auth_rectify")
            return receipt, (
                f"已改签至 {new_unit}，新回执 {receipt['登记编号']} 待确认，"
                f"验收申请 {rectify['登记编号']} 已生成；"
                f"原回执 {old_no} 的确认记录与协办过程已保留"
            )

    # ── 整改督办：授权状态视图 ──

    def authorization_view(self, unit: str = "") -> list[dict[str, Any]]:
        """整改督办逐单给出授权状态：当前授权单位、能否继续提交、材料归属。"""
        unit = (unit or "").strip()
        receipts = store.rows(self.MODULE)
        views: list[dict[str, Any]] = []
        for rect in store.rows("rectify"):
            refs = store.get_refs_to("rectify", rect["id"], "auth_rectify")
            linked = [store.find(self.MODULE, ref["source_id"]) for ref in refs]
            linked = [r for r in linked if r]
            if not linked:
                views.append({
                    "rectify_id": rect["id"],
                    "整改事项": rect.get("整改事项", ""),
                    "决议事项": "",
                    "回执编号": "",
                    "回执状态": "未关联",
                    "当前授权单位": rect.get("责任单位", ""),
                    "本单位可继续提交": True,
                    "提示": "未关联授权回执，按原流程办理",
                    "材料归属": [],
                })
                continue
            resolution = str(linked[0].get("决议事项", "")).strip()
            same = self._receipts_for_resolution(resolution, receipts)
            current = self._active_receipt(resolution, receipts)
            holder = str(current.get("承办单位", "")) if current else ""
            is_holder_entry = bool(current and rect.get("责任单位") == holder)
            can_submit = bool(unit and is_holder_entry and unit == holder)
            if current is None:
                tip = "授权回执已全部失效，已提交材料仅供回看"
            elif is_holder_entry:
                tip = (
                    f"当前授权单位（回执 {current['登记编号']} {current['status']}），"
                    "可继续提交材料"
                )
            else:
                tip = f"授权已改签至 {holder}，本单位已提交材料仅供回看"
            materials: list[dict[str, Any]] = []
            seen: set[int] = set()
            for receipt in same:
                for ref in store.get_refs_from(self.MODULE, receipt["id"], "auth_rectify"):
                    target = store.find("rectify", ref["target_id"])
                    if target and target["id"] not in seen:
                        seen.add(target["id"])
                        materials.append({
                            "整改单编号": target.get("登记编号", ""),
                            "责任单位": target.get("责任单位", ""),
                            "状态": target.get("status", ""),
                            "验收结果": target.get("验收结果", ""),
                            "回执编号": receipt.get("登记编号", ""),
                        })
            views.append({
                "rectify_id": rect["id"],
                "整改事项": rect.get("整改事项", ""),
                "决议事项": resolution,
                "回执编号": current["登记编号"] if current else "",
                "回执状态": current["status"] if current else "已失效",
                "当前授权单位": holder,
                "本单位可继续提交": can_submit,
                "提示": tip,
                "材料归属": materials,
            })
        return views

    # ── 通用动作入口（工作台按钮） ──

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "确认签领":
            return self._confirm(entry_id)
        if action == "作废回执":
            receipt = store.find(self.MODULE, entry_id)
            if receipt is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if receipt.get("status") not in ACTIVE_STATUSES:
                return None, f"回执 {receipt['登记编号']} 当前状态为 {receipt.get('status')}，不能作废"
            receipt["status"] = "已作废"
            receipt["pending"] = False
            receipt["abnormal"] = True
            self._append_log(receipt, "回执已作废")
            return receipt, f"{self.ENTITY}已{action}"
        return super()._run_action(entry_id, action)

    @staticmethod
    def _append_log(receipt: dict[str, Any], note: str) -> None:
        existing = str(receipt.get("协办记录") or "").strip()
        receipt["协办记录"] = f"{existing}；{note}" if existing else note
