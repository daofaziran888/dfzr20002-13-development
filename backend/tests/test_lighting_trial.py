"""灯光试灯交接：通道按展位区分、同展位同通道互斥、回执保留设定与实测色温。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services import service_for
from app.store import store


class TrialTestBase(unittest.TestCase):
    """每个用例重置试灯交接表，避免动作改动互相影响。"""

    def setUp(self):
        self.service = service_for("lighting_trial")
        self._backup = [dict(row) for row in store.rows("lighting_trial")]
        self._event_count = len(store.event_log.entries)

    def tearDown(self):
        store.rows("lighting_trial")[:] = [dict(row) for row in self._backup]
        del store.event_log.entries[self._event_count:]
        store.rebuild_indices()

    def find(self, entry_id: int) -> dict:
        return store.find("lighting_trial", entry_id)


class TestChannelOccupancy(TrialTestBase):
    def test_same_booth_same_channel_is_blocked(self):
        """第一班占用 BOOT-A01/CH05-CH08 时，第二班领同一通道被拒。"""
        entry, message = self.service.acquire(2, at="2026-09-15 10:40")
        self.assertIsNone(entry)
        self.assertIn("不能同时发给两场试灯", message)
        self.assertEqual(self.find(2)["状态"], "冲突挂起")

    def test_cross_booth_circuit_rejected_while_channel_scope_by_booth(self):
        """通道按展位区分；把别的展位回路挂过来会被拒绝。"""
        new, errors = self.service.create_entry({
            "展位编号": "BOOT-A02", "灯位坐标": "B区(9,9,9)", "控制通道": "CH05-CH08",
            "设定色温": "3200K", "试灯班组": "灯光一班", "班次": "第一班",
            "预计交回时刻": "2026-09-15 16:00",
        })
        self.assertEqual(errors, [], errors)
        # BOOT-A02 同一通道当前由 id=4 占用，所以应挂起而不是被错误地按 BOOT-A01 判断。
        self.assertEqual(new["状态"], "冲突挂起")
        self.assertEqual(new["可领用时刻"], "2026-09-15 13:00")

        other, errors = self.service.create_entry({
            "展位编号": "BOOT-B01", "灯位坐标": "B区(1,1,1)", "控制通道": "CH05-CH08",
            "设定色温": "3200K", "试灯班组": "灯光一班", "班次": "第一班",
            "关联回路": "ELEC-A01-1",
            "备注说明": "跨展位回路仅验证通道判断",
        })
        self.assertTrue(any("属于展位" in error for error in errors), errors)

    def test_different_channel_same_booth_is_allowed(self):
        """同展位不同通道可同时试灯。"""
        entry, errors = self.service.create_entry({
            "展位编号": "BOOT-A01", "灯位坐标": "A区(1,1,1)", "控制通道": "CH09-CH12",
            "设定色温": "4000K", "试灯班组": "灯光二班", "班次": "第二班",
        })
        self.assertEqual(errors, [])
        self.assertEqual(entry["状态"], "待领用")
        acquired, message = self.service.acquire(entry["id"], at="2026-09-15 10:30")
        self.assertIsNotNone(acquired, message)
        self.assertEqual(acquired["状态"], "试灯中")

    def test_return_releases_channel_for_waiter(self):
        """第一班交回后，第二班转为待领用并记录可领用时刻。"""
        entry, message = self.service.return_trial(1, "3300K", at="2026-09-15 11:30")
        self.assertIsNotNone(entry, message)
        waiter = self.find(2)
        self.assertEqual(waiter["状态"], "待领用")
        self.assertEqual(waiter["可领用时刻"], "2026-09-15 11:30")
        acquired, message = self.service.acquire(2, at="2026-09-15 11:40")
        self.assertIsNotNone(acquired, message)


class TestReceipts(TrialTestBase):
    def test_receipt_keeps_set_and_measured_kelvin(self):
        """回执保留当次开试设定色温和实测值，之后方案改版不改写旧回执。"""
        entry, message = self.service.return_trial(1, "3280K", at="2026-09-15 11:20")
        self.assertIsNotNone(entry, message)
        self.assertEqual(entry["回执编号"], "TRIAL-0001")
        self.assertEqual(entry["开试色温"], "3200K")
        self.assertEqual(entry["实测色温"], "3280K")
        self.assertEqual(entry["状态"], "已交回")

    def test_return_requires_start(self):
        """未开试不能交回实测。"""
        entry, _ = self.service.create_entry({
            "展位编号": "BOOT-A01", "灯位坐标": "A区(9,9,9)", "控制通道": "CH13-CH16",
            "设定色温": "4000K", "试灯班组": "灯光二班", "班次": "第二班",
        })
        self.service.acquire(entry["id"], at="2026-09-15 09:00")
        result, message = self.service.return_trial(entry["id"], "4100K")
        self.assertIsNone(result)
        self.assertIn("尚未开试", message)

    def test_measured_kelvin_validated(self):
        """实测色温必须落在 2700-6500K。"""
        result, message = self.service.return_trial(1, "9000K")
        self.assertIsNone(result)
        self.assertIn("2700-6500K", message)

    def test_board_groups_receipts_by_shift(self):
        """交接视图按班次列出回执，第一班已有回执，第二班冲突挂起。"""
        board = self.service.handover_board("BOOT-A01")
        shifts = {shift["班次"]: shift for shift in board["shifts"]}
        self.assertIn("第一班", shifts)
        self.assertEqual(shifts["第一班"]["回执"][0]["实测色温"], "4150K")
        self.assertEqual(shifts["第一班"]["回执"][0]["开试色温"], "4000K")
        waiting = [item for item in shifts["第二班"]["待试"] if item["id"] == 2][0]
        self.assertEqual(waiting["状态"], "冲突挂起")
        self.assertEqual(waiting["可领用时刻"], "2026-09-15 12:00")
        self.assertIn("等通道释放", waiting["还能做的试灯"])


class TestEntryValidation(TrialTestBase):
    def test_circuit_must_belong_to_booth(self):
        """关联回路必须属于同一展位。"""
        _, errors = self.service.create_entry({
            "展位编号": "BOOT-A02", "灯位坐标": "B区(3,3,3)", "控制通道": "CH01-CH04",
            "设定色温": "3000K", "试灯班组": "灯光一班", "班次": "第一班",
            "关联回路": "ELEC-A01-1",
        })
        self.assertTrue(any("属于展位" in error for error in errors), errors)

    def test_defaults_to_confirmed_circuit(self):
        """未指定回路时自动取展位已确认回路。"""
        entry, errors = self.service.create_entry({
            "展位编号": "BOOT-A02", "灯位坐标": "B区(4,4,4)", "控制通道": "CH21-CH24",
            "设定色温": "4000K", "试灯班组": "灯光二班", "班次": "第二班",
        })
        self.assertEqual(errors, [])
        self.assertEqual(entry["关联回路"], "ELEC-A02-2")

    def test_board_channels_separate_by_booth(self):
        """同号通道在通道视图里按展位分成两行。"""
        board = self.service.handover_board()
        channel_keys = {(c["展位编号"], c["控制通道"]) for c in board["channels"]}
        self.assertIn(("BOOT-A01", "CH05-CH08"), channel_keys)
        self.assertIn(("BOOT-A02", "CH05-CH08"), channel_keys)


if __name__ == "__main__":
    unittest.main()
