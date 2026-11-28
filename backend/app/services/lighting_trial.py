"""试灯交接领域服务：把灯位、色温和控制通道登记为与用电回路关联的试灯交接单。

核心规则：
- 通道按「展位编号 + 控制通道」占用，同号通道在不同展位互不影响；
- 同一展位、同一通道同一时刻只能发给一场试灯，后到申请挂为「冲突挂起」；
- 每张已交回的回执保留当次开试设定色温和实测色温；
- 通道释放后可领用时刻 = 占用试灯的预计（或实际）交回时刻。
"""
from __future__ import annotations

import copy
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

TRIAL_FIELDS = [
    "展位编号", "灯位坐标", "控制通道", "设定色温", "开试色温", "实测色温",
    "方案版本", "方案来源", "关联回路", "试灯班组", "班次",
    "领用时刻", "预计交回时刻", "开试时刻", "交回时刻", "回执编号",
    "状态", "冲突原因", "可领用时刻", "备注说明",
]

TRIAL_STATUSES = ["待领用", "试灯中", "已交回", "冲突挂起", "已撤回"]

ACTIONS_BY_STATUS = {
    "待领用": ["领用通道", "撤回申请"],
    "试灯中": ["开试", "交回实测", "撤回申请"],
    "已交回": [],
    "冲突挂起": ["领用通道", "撤回申请"],
    "已撤回": [],
}


class TrialLightingService(BaseModuleService):
    MODULE = "lighting_trial"
    ENTITY = "试灯交接单"
    OPERATION_TERM = "交回实测"
    LIST_FIELDS = TRIAL_FIELDS
    REQUIRED_FIELDS = ["展位编号", "灯位坐标", "控制通道", "设定色温", "试灯班组", "班次"]
    STATUS_ORDER = TRIAL_STATUSES
    # 动作不在基类里直接改状态，全部由本服务的 acquire/start/return_trial 处理。
    ACTION_RULES = {action: "" for actions in ACTIONS_BY_STATUS.values() for action in actions}
    NEGATIVE_ACTIONS = ["冲突挂起"]
    RELATED_MODULES = ["electrical", "lighting", "booth"]

    # ---------- 校验 ----------

    def validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        booth_no = str(values.get("展位编号", "")).strip()
        if booth_no and store.find_booth(booth_no) is None:
            errors.append(f"展位 {booth_no} 不存在，请先登记展位")

        channel = str(values.get("控制通道", "")).strip()
        if not channel:
            errors.append("控制通道不能为空")

        kelvin_error = _kelvin_error(values.get("设定色温", ""), "设定色温")
        if kelvin_error:
            errors.append(kelvin_error)

        source = str(values.get("方案来源", "")).strip()
        if source:
            lighting = _find_lighting(source)
            if lighting is None:
                errors.append(f"灯光方案 {source} 不存在，请先登记灯光方案")

        circuit_no = str(values.get("关联回路", "")).strip()
        if circuit_no:
            circuit = _find_circuit(circuit_no)
            if circuit is None:
                errors.append(f"用电回路 {circuit_no} 不存在")
            elif booth_no and str(circuit.get("所属展位", "")) != booth_no:
                errors.append(
                    f"用电回路 {circuit_no} 属于展位 {circuit.get('所属展位', '')}，不能登记到展位 {booth_no}")
        elif booth_no:
            if _default_circuit(booth_no) is None:
                errors.append(f"展位 {booth_no} 没有已确认的用电回路，无法分配试灯资源")
        return errors

    # ---------- 登记 ----------

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        errors = self.validate_entry(values)
        if errors:
            return None, errors

        booth_no = str(values["展位编号"]).strip()
        circuit_no = str(values.get("关联回路", "")).strip()
        circuit = _find_circuit(circuit_no) if circuit_no else _default_circuit(booth_no)

        entry: dict[str, Any] = {
            "id": store.next_id(self.MODULE),
            "展位编号": booth_no,
            "灯位坐标": str(values.get("灯位坐标", "")).strip(),
            "控制通道": _normalize_channel(values.get("控制通道", "")),
            "设定色温": _normalize_kelvin(values.get("设定色温", "")),
            "开试色温": "",
            "实测色温": "",
            "方案版本": str(values.get("方案版本", "")).strip(),
            "方案来源": str(values.get("方案来源", "")).strip(),
            "关联回路": str(circuit.get("回路编号", "")) if circuit else "",
            "试灯班组": str(values.get("试灯班组", "")).strip(),
            "班次": str(values.get("班次", "")).strip(),
            "领用时刻": str(values.get("领用时刻", "")).strip(),
            "预计交回时刻": str(values.get("预计交回时刻", "")).strip(),
            "开试时刻": "",
            "交回时刻": "",
            "回执编号": "",
            "状态": "待领用",
            "冲突原因": "",
            "可领用时刻": "",
            "备注说明": str(values.get("备注说明", "")).strip(),
            "pending": True,
            "abnormal": False,
        }
        # 登记时就做一次通道占用检查：后到的同展位同通道申请直接挂起。
        occupying, release = _find_occupier(
            entry["展位编号"], entry["控制通道"], entry["领用时刻"], exclude_id=entry["id"])
        if occupying is not None:
            entry["状态"] = "冲突挂起"
            entry["abnormal"] = True
            entry["冲突原因"] = _conflict_reason(entry, occupying, release)
            entry["可领用时刻"] = release

        store.rows(self.MODULE).append(entry)
        store.event_log.record(
            module=self.MODULE, entry_id=entry["id"], action="登记",
            after=copy.deepcopy(entry), extra={"booth_no": booth_no},
        )
        store.rebuild_indices()
        return entry, []

    # ---------- 动作 ----------

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "领用通道":
            return self.acquire(entry_id)
        if action == "开试":
            return self.start(entry_id)
        if action == "交回实测":
            return None, "交回实测需要填写实测色温"
        if action == "撤回申请":
            return self.withdraw(entry_id)
        return None, f"动作「{action}」不属于灯光试灯交接可执行范围"

    def acquire(self, entry_id: int, at: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """领用通道：先按展位+通道检查占用，再登记领用时刻。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"试灯交接单 {entry_id} 不存在"
        if entry.get("状态") not in ("待领用", "冲突挂起"):
            return None, f"试灯交接单当前状态为「{entry.get('状态')}」，不能领用通道"

        acquire_at = at or str(entry.get("领用时刻") or "").strip() or _now()
        occupying, release = _find_occupier(
            str(entry.get("展位编号", "")), str(entry.get("控制通道", "")),
            acquire_at, exclude_id=entry_id)
        if occupying is not None:
            before = copy.deepcopy(entry)
            entry["状态"] = "冲突挂起"
            entry["abnormal"] = True
            entry["冲突原因"] = _conflict_reason(entry, occupying, release)
            entry["可领用时刻"] = release
            store.event_log.record(
                module=self.MODULE, entry_id=entry_id, action="领用被拒-通道占用",
                before=before, after=copy.deepcopy(entry), extra={"booth_no": entry.get("展位编号")},
            )
            return None, entry["冲突原因"]

        before = copy.deepcopy(entry)
        entry["领用时刻"] = acquire_at
        entry["状态"] = "试灯中"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["冲突原因"] = ""
        entry["可领用时刻"] = ""
        store.event_log.record(
            module=self.MODULE, entry_id=entry_id, action="领用通道",
            before=before, after=copy.deepcopy(entry), extra={"booth_no": entry.get("展位编号")},
        )
        store.rebuild_indices()
        return entry, f"通道 {entry['控制通道']} 已发给{entry['班次']}试灯"

    def start(self, entry_id: int, at: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """开试：记录开试时刻，并冻结当次开试设定色温。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"试灯交接单 {entry_id} 不存在"
        if entry.get("状态") == "待领用":
            acquired, message = self.acquire(entry_id, at)
            if acquired is None:
                return None, message
            entry = acquired
        if entry.get("状态") != "试灯中":
            return None, f"试灯交接单当前状态为「{entry.get('状态')}」，不能开试"
        if str(entry.get("开试时刻") or "").strip():
            return entry, "该交接单已开试"

        before = copy.deepcopy(entry)
        entry["开试时刻"] = at or _now()
        entry["开试色温"] = entry.get("设定色温", "")
        store.event_log.record(
            module=self.MODULE, entry_id=entry_id, action="开试",
            before=before, after=copy.deepcopy(entry), extra={"booth_no": entry.get("展位编号")},
        )
        store.rebuild_indices()
        return entry, f"{entry['班次']}已开试，开试色温 {entry['开试色温']}"

    def return_trial(
        self, entry_id: int, measured: str, at: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """交回实测：保留当次设定色温与实测色温，生成回执并释放通道。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"试灯交接单 {entry_id} 不存在"
        if entry.get("状态") != "试灯中":
            return None, f"试灯交接单当前状态为「{entry.get('状态')}」，不能交回实测"
        if not str(entry.get("开试时刻") or "").strip():
            return None, "该交接单尚未开试，不能交回实测"
        measured = _normalize_kelvin(measured)
        kelvin_error = _kelvin_error(measured, "实测色温")
        if kelvin_error:
            return None, kelvin_error

        before = copy.deepcopy(entry)
        entry["实测色温"] = measured
        entry["交回时刻"] = at or _now()
        entry["回执编号"] = f"TRIAL-{int(entry['id']):04d}"
        entry["状态"] = "已交回"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["可领用时刻"] = entry["交回时刻"]
        store.event_log.record(
            module=self.MODULE, entry_id=entry_id, action="交回实测",
            before=before, after=copy.deepcopy(entry),
            extra={"booth_no": entry.get("展位编号"), "receipt": entry["回执编号"]},
        )
        # 通道释放：同展位同通道的挂起申请恢复为待领用，并登记可领用时刻。
        self._release_waiters(str(entry.get("展位编号", "")), str(entry.get("控制通道", "")),
                              entry["交回时刻"])
        store.rebuild_indices()
        return entry, f"回执 {entry['回执编号']} 已生成，通道 {entry['控制通道']} 已释放"

    def withdraw(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"试灯交接单 {entry_id} 不存在"
        if entry.get("状态") in ("已交回", "已撤回"):
            return None, f"试灯交接单当前状态为「{entry.get('状态')}」，不能撤回"
        before = copy.deepcopy(entry)
        entry["状态"] = "已撤回"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["可领用时刻"] = ""
        store.event_log.record(
            module=self.MODULE, entry_id=entry_id, action="撤回申请",
            before=before, after=copy.deepcopy(entry), extra={"booth_no": entry.get("展位编号")},
        )
        store.rebuild_indices()
        return entry, "试灯申请已撤回"

    # ---------- 交接视图 ----------

    def handover_board(self, booth_no: str | None = None) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        if booth_no:
            rows = [row for row in rows if str(row.get("展位编号", "")) == booth_no]

        items = [self._decorate(row) for row in rows]
        items.sort(key=lambda item: (
            str(item.get("展位编号", "")), str(item.get("控制通道", "")),
            str(item.get("班次", "")), int(item.get("id", 0)),
        ))

        channels: dict[int, dict[str, Any]] = {}
        for item in items:
            key = (str(item.get("展位编号", "")), str(item.get("控制通道", "")))
            group = channels.setdefault(key, {
                "展位编号": item.get("展位编号", ""),
                "控制通道": item.get("控制通道", ""),
                "关联回路": item.get("关联回路", ""),
                "占用": None,
                "等待申请": [],
            })
            if item.get("状态") == "试灯中" and group["占用"] is None:
                group["占用"] = {
                    "试灯交接单": item.get("id"),
                    "班次": item.get("班次", ""),
                    "试灯班组": item.get("试灯班组", ""),
                    "开试色温": item.get("开试色温", ""),
                    "设定色温": item.get("设定色温", ""),
                    "占用至": item.get("可领用时刻", ""),
                }
            elif item.get("状态") in ("待领用", "冲突挂起"):
                group["等待申请"].append({
                    "试灯交接单": item.get("id"),
                    "班次": item.get("班次", ""),
                    "试灯班组": item.get("试灯班组", ""),
                    "设定色温": item.get("设定色温", ""),
                    "状态": item.get("状态", ""),
                    "可领用时刻": item.get("可领用时刻", ""),
                })

        channel_rows = sorted(channels.values(), key=lambda c: (c["展位编号"], c["控制通道"]))
        for channel in channel_rows:
            channel["状态"] = "占用中" if channel["占用"] else "可领用"

        receipts = [item for item in items if item.get("状态") == "已交回"]
        shifts = _shift_breakdown(items)
        return {
            "booth_no": booth_no or "",
            "items": items,
            "channels": channel_rows,
            "receipts": receipts,
            "shifts": shifts,
            "summary": {
                "试灯交接单总数": len(items),
                "待领用": sum(1 for i in items if i.get("状态") == "待领用"),
                "试灯中": sum(1 for i in items if i.get("状态") == "试灯中"),
                "冲突挂起": sum(1 for i in items if i.get("状态") == "冲突挂起"),
                "已完成回执": len(receipts),
            },
        }

    def _decorate(self, row: dict[str, Any]) -> dict[str, Any]:
        item = {field: row.get(field, "") for field in TRIAL_FIELDS}
        item["id"] = row.get("id")
        item["状态"] = row.get("状态", "")
        item["可执行动作"] = list(ACTIONS_BY_STATUS.get(str(item["状态"]), []))
        occupying, release = _find_occupier(
            str(item.get("展位编号", "")), str(item.get("控制通道", "")),
            str(item.get("领用时刻", "")), exclude_id=int(item.get("id") or 0))
        if item["状态"] == "冲突挂起":
            item["可领用时刻"] = release or item.get("可领用时刻", "")
            item["通道可用"] = False
        elif item["状态"] == "试灯中":
            # 占用中的通道，交回（实际或预计）时才能再发。
            item["可领用时刻"] = _release_time(row) or item.get("可领用时刻", "")
            item["通道可用"] = True
        elif item["状态"] == "待领用":
            item["通道可用"] = occupying is None
            item["可领用时刻"] = "" if occupying is None else release
        else:
            item["通道可用"] = True
        item["关联回路信息"] = _circuit_info(str(item.get("关联回路", "")))
        # 回执必须能对上当次开试设定色温和实测色温。
        item["回执完整"] = bool(
            item["状态"] == "已交回" and item.get("回执编号")
            and item.get("开试色温") and item.get("实测色温")
        )
        item["还能做的试灯"] = _remaining_trial_text(item)
        return item

    def _release_waiters(self, booth_no: str, channel: str, release_at: str) -> None:
        for row in store.rows(self.MODULE):
            if row.get("展位编号") != booth_no or row.get("控制通道") != channel:
                continue
            if row.get("状态") not in ("冲突挂起", "待领用"):
                continue
            before = copy.deepcopy(row)
            row["状态"] = "待领用"
            row["abnormal"] = False
            row["冲突原因"] = ""
            row["可领用时刻"] = release_at
            store.event_log.record(
                module=self.MODULE, entry_id=row.get("id"), action="通道释放-可领用",
                before=before, after=copy.deepcopy(row),
                extra={"booth_no": booth_no, "channel": channel},
            )

    def domain_snapshot(self) -> dict[str, Any]:
        base = super().domain_snapshot()
        rows = store.rows(self.MODULE)
        base["open_trials"] = sum(1 for r in rows if r.get("状态") == "试灯中")
        base["pending_trials"] = sum(1 for r in rows if r.get("状态") in ("待领用", "冲突挂起"))
        base["receipts"] = sum(1 for r in rows if r.get("状态") == "已交回")
        return base


# ---------- 通道占用与资源辅助 ----------

def _remaining_trial_text(item: dict[str, Any]) -> str:
    status = item.get("状态", "")
    if status == "待领用":
        if item.get("通道可用"):
            return "可领用通道后开试"
        return f"通道占用中，{item.get('可领用时刻') or '待定'}后可领用"
    if status == "冲突挂起":
        return f"等通道释放，{item.get('可领用时刻') or '待定'}后可领用"
    if status == "试灯中":
        if item.get("开试时刻"):
            return "可交回实测"
        return "可开试，开试后交回实测"
    if status == "已交回":
        return "已完成，回执存档"
    return "不可再试灯"


def _shift_breakdown(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按班次聚合：每班列出的试灯回执、占用与可领用时刻。"""
    shifts: dict[str, dict[str, Any]] = {}
    for item in items:
        shift = str(item.get("班次", "") or "未标注班次")
        group = shifts.setdefault(shift, {
            "班次": shift,
            "试灯班组": item.get("试灯班组", ""),
            "回执": [],
            "待试": [],
        })
        if item.get("状态") == "已交回":
            group["回执"].append({
                "id": item.get("id"),
                "回执编号": item.get("回执编号", ""),
                "展位编号": item.get("展位编号", ""),
                "控制通道": item.get("控制通道", ""),
                "开试色温": item.get("开试色温", ""),
                "实测色温": item.get("实测色温", ""),
                "交回时刻": item.get("交回时刻", ""),
            })
        else:
            group["待试"].append({
                "id": item.get("id"),
                "展位编号": item.get("展位编号", ""),
                "控制通道": item.get("控制通道", ""),
                "设定色温": item.get("设定色温", ""),
                "方案版本": item.get("方案版本", ""),
                "状态": item.get("状态", ""),
                "开试色温": item.get("开试色温", ""),
                "可领用时刻": item.get("可领用时刻", ""),
                "还能做的试灯": item.get("还能做的试灯", ""),
            })
    return sorted(shifts.values(), key=lambda group: group["班次"])



    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _normalize_channel(raw: Any) -> str:
    return str(raw or "").strip().upper().replace(" ", "")


def _normalize_kelvin(raw: Any) -> str:
    text = str(raw or "").strip().upper()
    if text and not text.endswith("K"):
        text = f"{text}K"
    return text


def _kelvin_error(raw: Any, field: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return f"{field}不能为空"
    try:
        kelvin = int(text.upper().replace("K", "").strip())
    except ValueError:
        return f"{field} {text} 格式不正确"
    if kelvin < 2700 or kelvin > 6500:
        return f"{field} {kelvin}K 不在 2700-6500K 范围"
    return ""


def _release_time(slip: dict[str, Any]) -> str:
    return str(slip.get("交回时刻") or slip.get("预计交回时刻") or "").strip()


def _find_occupier(
    booth_no: str, channel: str, at_time: str, *, exclude_id: int,
) -> tuple[dict[str, Any] | None, str]:
    """查找同一展位同一通道在目标时刻仍在试灯的占用记录。

    通道号相同但展位不同的记录不会互相占用；at_time 为空表示立即领用。
    """
    for row in store.rows("lighting_trial"):
        if int(row.get("id") or 0) == exclude_id:
            continue
        if str(row.get("展位编号", "")) != booth_no:
            continue
        if _normalize_channel(row.get("控制通道", "")) != channel:
            continue
        if row.get("状态") != "试灯中":
            continue
        release = _release_time(row)
        requested = str(at_time or "").strip()
        if not requested or not release or requested < release:
            return row, release
    return None, ""


def _conflict_reason(
    request: dict[str, Any], occupying: dict[str, Any], release: str,
) -> str:
    return (
        f"展位 {request.get('展位编号', '')} 的通道 {request.get('控制通道', '')} "
        f"正由{occupying.get('班次', '')}（{occupying.get('试灯班组', '')}）试灯，"
        f"开试色温 {occupying.get('开试色温') or occupying.get('设定色温', '')}，"
        f"预计 {release or '待定'} 交回；同一展位同一通道不能同时发给两场试灯"
    )


def _find_circuit(circuit_no: str) -> dict[str, Any] | None:
    for row in store.rows("electrical"):
        if str(row.get("回路编号", "")) == circuit_no:
            return row
    return None


def _default_circuit(booth_no: str) -> dict[str, Any] | None:
    circuits = store.booth_electrical(booth_no)
    for circuit in circuits:
        if circuit.get("status") == "已确认":
            return circuit
    return circuits[0] if circuits else None


def _circuit_info(circuit_no: str) -> dict[str, Any]:
    circuit = _find_circuit(circuit_no)
    if circuit is None:
        return {}
    return {
        "回路编号": circuit.get("回路编号", ""),
        "额定功率": circuit.get("额定功率", ""),
        "断路器型号": circuit.get("断路器型号", ""),
        "所属展位": circuit.get("所属展位", ""),
        "状态": circuit.get("status", ""),
    }


def _find_lighting(source: str) -> dict[str, Any] | None:
    for row in store.rows("lighting"):
        if str(row.get("id")) == source or str(row.get("登记编号", "")) == source:
            return row
    return None
