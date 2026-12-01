"""整改授权回执业务测试：会议端签领派发、确认、改签冲突、断网幂等与整改督办门控。

故事线：会议端发送签领请求 → 原承办人签领未确认时会议负责人改签 →
两边在同一笔整改上的承办冲突 → 失去资格者回查材料但不能继续提交 →
接班方确认签领后从验收入口继续。断网重发同一签领只产生一份授权。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.store import store
from app.services.meeting import MeetingService
from app.services.offline_sync import OfflineSyncService
from app.services.rectify import RectifyService
from app.services.rectify_auth import RectifyAuthService


def _confirmed_meeting(topic: str, resolution: str) -> dict:
    svc = MeetingService()
    entry, missing = svc.create_entry({
        "会议主题": topic, "参会单位": "市河长办、市水利局、市住建局",
        "决议事项": resolution, "落实期限": "2026-12-31",
        "登记编号": "", "负责人": "王河长", "生效版本": "v1.0", "备注说明": "测试会议",
    })
    assert not missing
    entry, _ = svc.run_action(entry["id"], "记录决议")
    return entry


class TestRectifyAuthFlow(unittest.TestCase):
    """签领→确认→改签→验收的完整链路。"""

    @classmethod
    def setUpClass(cls):
        cls._db_path = tempfile.mktemp(suffix="_rectify_auth.sqlite3")
        Path(cls._db_path).unlink(missing_ok=True)
        os.environ["WORKBENCH_DB"] = cls._db_path
        import app.store as sm
        sm.store.path = Path(cls._db_path)
        sm.store.__init__()
        cls.auth = RectifyAuthService()
        cls.rectify = RectifyService()

    @classmethod
    def tearDownClass(cls):
        Path(cls._db_path).unlink(missing_ok=True)

    def test_01_seed_receipts_ready(self):
        """种子回执：4 条，AUTH-0003 已改签且确认人保留。"""
        rows = store.rows("rectify_auth")
        self.assertEqual(len(rows), 4)
        old = next(r for r in rows if r["登记编号"] == "AUTH-0003")
        self.assertEqual(old["status"], "已改签")
        self.assertEqual(old["确认人"], "王河长")
        self.assertIn("养殖废水抽样检测记录", old["协办记录"])

    def test_02_seed_gating_loser_blocked_holder_allowed(self):
        """种子冲突：区农业农村局已被改签，市生态环境局持有当前授权。"""
        entry, msg = self.rectify.run_action(3, "提交确认")
        self.assertIsNone(entry)
        self.assertIn("已改签至 市生态环境局", msg)
        entry, msg = self.rectify.run_action(3, "验收整改")
        self.assertIsNone(entry)
        # 失去资格者仍能回看自己已经提交的材料
        self.assertIsNotNone(self.rectify.get_entry(3))
        # 持有当前授权但回执未确认：可提交材料，不能发起验收
        entry, msg = self.rectify.run_action(5, "提交确认")
        self.assertIsNotNone(entry)
        entry, msg = self.rectify.run_action(5, "验收整改")
        self.assertIsNone(entry)
        self.assertIn("尚未确认", msg)

    def test_03_claim_requires_confirmed_meeting(self):
        """会议决议未确认不能派发签领。"""
        receipt, msg = self.auth.send_claim(3, "市水利局", "张巡护", "k-x")
        self.assertIsNone(receipt)
        self.assertIn("尚未确认", msg)

    def test_04_send_claim_creates_receipt_and_rectify(self):
        """会议端发送签领请求：生成待确认回执与验收申请整改单。"""
        meeting = _confirmed_meeting("入河排污口整治协调会", "入河排污口封堵与复测")
        self.__class__.meeting_a = meeting
        receipt, msg = self.auth.send_claim(
            meeting["id"], "市水利局", "张巡护", "claim-key-001")
        self.assertIsNotNone(receipt, msg)
        self.assertEqual(receipt["status"], "待确认")
        self.assertEqual(receipt["承办单位"], "市水利局")
        self.assertEqual(receipt["签领标识"], "claim-key-001")
        self.__class__.receipt_a = receipt
        refs = store.get_refs_from("rectify_auth", receipt["id"], "auth_rectify")
        self.assertEqual(len(refs), 1)
        rectify = store.find("rectify", refs[0]["target_id"])
        self.assertEqual(rectify["责任单位"], "市水利局")
        self.assertEqual(rectify["验收结果"], "待验收")
        self.__class__.rectify_a = rectify

    def test_05_same_claim_retry_single_receipt(self):
        """断网重发：同一签领标识只产生一份授权。"""
        before = len(store.rows("rectify_auth"))
        receipt, msg = self.auth.send_claim(
            self.meeting_a["id"], "市水利局", "张巡护", "claim-key-001")
        self.assertEqual(receipt["id"], self.receipt_a["id"])
        self.assertIn("未重复登记", msg)
        self.assertEqual(len(store.rows("rectify_auth")), before)

    def test_06_same_resolution_same_unit_no_duplicate(self):
        """同一决议事项同一单位不重复登记。"""
        before = len(store.rows("rectify_auth"))
        receipt, msg = self.auth.send_claim(
            self.meeting_a["id"], "市水利局", "别人", "claim-key-002")
        self.assertEqual(receipt["id"], self.receipt_a["id"])
        self.assertEqual(len(store.rows("rectify_auth")), before)

    def test_07_same_resolution_other_unit_rejected(self):
        """同一决议事项改派其他单位须走改签，不能直接派发。"""
        receipt, msg = self.auth.send_claim(
            self.meeting_a["id"], "市住建局", "李监测", "claim-key-003")
        self.assertIsNone(receipt)
        self.assertIn("改签", msg)

    def test_08_different_resolution_same_unit_recorded_separately(self):
        """不同决议事项即使同一单位承办也要分别记录。"""
        meeting_b = _confirmed_meeting("岸线垃圾清运协调会", "岸线垃圾集中清运")
        self.__class__.meeting_b = meeting_b
        receipt, msg = self.auth.send_claim(
            meeting_b["id"], "市水利局", "张巡护", "claim-key-004")
        self.assertIsNotNone(receipt, msg)
        self.assertNotEqual(receipt["id"], self.receipt_a["id"])
        mine = [
            r for r in store.rows("rectify_auth")
            if r["承办单位"] == "市水利局" and r["status"] in ("待确认", "已确认")
        ]
        self.assertEqual(len(mine), 2)
        self.__class__.receipt_b = receipt
        refs = store.get_refs_from("rectify_auth", receipt["id"], "auth_rectify")
        self.__class__.rectify_b = store.find("rectify", refs[0]["target_id"])

    def test_09_submit_allowed_before_confirm_acceptance_blocked(self):
        """回执未确认：承办单位可提交材料，不能发起验收。"""
        entry, msg = self.rectify.run_action(self.rectify_b["id"], "提交确认")
        self.assertIsNotNone(entry, msg)
        entry, msg = self.rectify.run_action(self.rectify_b["id"], "验收整改")
        self.assertIsNone(entry)
        self.assertIn("尚未确认", msg)

    def test_10_confirm_receipt_then_acceptance(self):
        """确认签领后取得授权，可发起验收。"""
        receipt, msg = self.auth.confirm(self.receipt_b["id"], "王河长")
        self.assertIsNotNone(receipt, msg)
        self.assertEqual(receipt["status"], "已确认")
        self.assertEqual(receipt["确认人"], "王河长")
        entry, msg = self.rectify.run_action(self.rectify_b["id"], "验收整改")
        self.assertIsNotNone(entry, msg)
        self.assertEqual(entry["验收结果"], "已验收合格")

    def test_11_confirm_is_idempotent(self):
        """重复确认同一回执不产生副作用。"""
        receipt, msg = self.auth.confirm(self.receipt_b["id"], "王河长")
        self.assertIsNotNone(receipt)
        self.assertIn("无需重复", msg)

    def test_12_reassign_while_unconfirmed(self):
        """原承办人签领未确认时，会议负责人改签给另一单位。"""
        receipt, msg = self.auth.reassign_for_meeting(
            self.meeting_a["id"], "市住建局", "王河长")
        self.assertIsNotNone(receipt, msg)
        self.__class__.receipt_a2 = receipt
        old = store.find("rectify_auth", self.receipt_a["id"])
        self.assertEqual(old["status"], "已改签")
        self.assertIn("改签至市住建局", old["协办记录"])
        self.assertEqual(receipt["status"], "待确认")
        self.assertEqual(receipt["承办单位"], "市住建局")
        self.assertIn("承接自市水利局", receipt["协办记录"])
        # 接班方获得新的验收入口，原承办单保留供回看
        refs = store.get_refs_from("rectify_auth", receipt["id"], "auth_rectify")
        rectify_new = store.find("rectify", refs[0]["target_id"])
        self.assertEqual(rectify_new["责任单位"], "市住建局")
        self.__class__.rectify_a2 = rectify_new
        old_rectify = store.find("rectify", self.rectify_a["id"])
        self.assertIn("仅供回看", old_rectify["备注说明"])

    def test_13_reassign_is_idempotent(self):
        """重复改签同一单位不重复登记。"""
        before = len(store.rows("rectify_auth"))
        receipt, msg = self.auth.reassign(self.receipt_a["id"], "市住建局", "王河长")
        self.assertEqual(receipt["id"], self.receipt_a2["id"])
        self.assertIn("未重复登记", msg)
        self.assertEqual(len(store.rows("rectify_auth")), before)

    def test_14_loser_blocked_but_materials_readable(self):
        """失去资格者不能提交/验收，但仍能回查原材料。"""
        entry, msg = self.rectify.run_action(self.rectify_a["id"], "提交确认")
        self.assertIsNone(entry)
        self.assertIn("已改签至 市住建局", msg)
        entry, msg = self.rectify.run_action(self.rectify_a["id"], "验收整改")
        self.assertIsNone(entry)
        self.assertIn("可回看", msg)
        kept = self.rectify.get_entry(self.rectify_a["id"])
        self.assertIsNotNone(kept)
        self.assertEqual(kept["责任单位"], "市水利局")

    def test_15_loser_cannot_confirm_old_receipt(self):
        """已改签的旧回执不能再确认。"""
        receipt, msg = self.auth.confirm(self.receipt_a["id"], "王河长")
        self.assertIsNone(receipt)
        self.assertIn("被改签", msg)

    def test_16_single_active_authorization_per_resolution(self):
        """同一决议事项同时仅有一个有效授权。"""
        active = [
            r for r in store.rows("rectify_auth")
            if r["决议事项"] == "入河排污口封堵与复测"
            and r["status"] in ("待确认", "已确认")
        ]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["承办单位"], "市住建局")

    def test_17_successor_continues_from_acceptance_entrance(self):
        """接班方确认签领后从验收入口继续。"""
        receipt, msg = self.auth.confirm(self.receipt_a2["id"], "王河长")
        self.assertEqual(receipt["status"], "已确认")
        entry, msg = self.rectify.run_action(self.rectify_a2["id"], "提交确认")
        self.assertIsNotNone(entry, msg)
        entry, msg = self.rectify.run_action(self.rectify_a2["id"], "验收整改")
        self.assertIsNotNone(entry, msg)
        self.assertEqual(entry["验收结果"], "已验收合格")

    def test_18_reassign_after_confirm_keeps_history(self):
        """已确认的协办过程和确认人不被改签抹掉，接手方可识别材料归属。"""
        receipt, msg = self.auth.reassign(self.receipt_b["id"], "市交通局", "王河长")
        self.assertIsNotNone(receipt, msg)
        old = store.find("rectify_auth", self.receipt_b["id"])
        self.assertEqual(old["status"], "已改签")
        self.assertEqual(old["确认人"], "王河长")
        self.assertIn("确认签领", old["协办记录"])
        self.assertIn("确认人：王河长", receipt["协办记录"])
        self.assertIn("承接自市水利局", receipt["协办记录"])

    def test_19_offline_claim_sync_single_receipt(self):
        """断网后的同一签领回传多次也只产生一份授权。"""
        meeting_c = _confirmed_meeting("闸口清淤协调会", "闸口淤积清理")
        batch = [{
            "_module": "rectify_auth_claim",
            "_meeting_id": str(meeting_c["id"]),
            "_idem_key": "offline-claim-1",
            "承办单位": "市港航局",
            "签领人": "赵巡护",
            "整改事项": "闸口淤积清理",
        }]
        sync = OfflineSyncService()
        first = sync.receive_offline_batch(list(batch))
        self.assertEqual(first["synced"], 1)
        second = sync.receive_offline_batch(list(batch))
        self.assertEqual(second["synced"], 1)
        matched = [
            r for r in store.rows("rectify_auth")
            if r.get("签领标识") == "offline-claim-1"
        ]
        self.assertEqual(len(matched), 1)

    def test_20_offline_claim_conflict_reported(self):
        """离线回传的签领若决议事项已派给其他单位则记为失败。"""
        batch = [{
            "_module": "rectify_auth_claim",
            "_meeting_id": str(self.meeting_a["id"]),
            "_idem_key": "offline-claim-2",
            "承办单位": "市农业农村局",
            "签领人": "陈监测",
        }]
        result = OfflineSyncService().receive_offline_batch(batch)
        self.assertEqual(result["synced"], 0)
        self.assertEqual(result["failed"], 1)
        self.assertIn("改签", result["errors"][0])

    def test_21_authorization_view_for_field_page(self):
        """整改督办授权视图：现场切回页面能判断材料能否继续提交。"""
        views = {v["rectify_id"]: v for v in self.auth.authorization_view("市水利局")}
        loser = views[self.rectify_a["id"]]
        self.assertFalse(loser["本单位可继续提交"])
        self.assertIn("已改签至 市住建局", loser["提示"])
        owners = {m["责任单位"] for m in loser["材料归属"]}
        self.assertEqual(owners, {"市水利局", "市住建局"})
        successor_views = {
            v["rectify_id"]: v for v in self.auth.authorization_view("市住建局")
        }
        holder = successor_views[self.rectify_a2["id"]]
        self.assertTrue(holder["本单位可继续提交"])
        self.assertEqual(holder["当前授权单位"], "市住建局")

    def test_22_meeting_side_receipts_listing(self):
        """会议端查看决议事项承办归属。"""
        receipts = self.auth.receipts_for_meeting(self.meeting_a["id"])
        self.assertEqual(len(receipts), 2)
        statuses = {r["承办单位"]: r["status"] for r in receipts}
        self.assertEqual(statuses["市水利局"], "已改签")
        self.assertEqual(statuses["市住建局"], "已确认")


if __name__ == "__main__":
    unittest.main()
