"""互动纪要修改差异存储与互动历史查询（S2-CRM-044，最小可验证样品）。

只用 Python 标准库，不连数据库、不调真实 IAM：数据放内存，
权限只在调用方传入权限集合时校验（生产由 API 层按 S2-IAM 校验）。

注册跟踪字段（任务原文）：
    type, occurred_at, contact_id, duration_minutes, summary,
    next_action, next_action_due, lead_id, opportunity_id

核心规则（任务原文）：
- summary 修改时不存两份全文，而是在 changes.summary 中存
  {patch_to_old, old_len, new_len}，patch_to_old 为能把新正文还原为
  旧正文的补丁文本；rebuild_summary(interaction_id, version) 从当前
  正文和历次补丁反推出任一历史版本。
- 纪要中被脱敏替换的内容在历史里同样是脱敏后的文本：写入前先脱敏，
  补丁与历史都基于脱敏后的文本算。
- 批量写入接口产生的记录统一记 action=create、actor_type=service。
- 查询接口 GET /api/crm/interactions/{id}/history（本样品为
  get_history 方法）：游标分页，limit 默认 20、最大 100，
  每条带 summary_version 序号。权限码 crm.interaction.read。

版本编号：summary_version 从 1 开始，只在 summary 变化时 +1；
只改其他字段时版本号不变。
"""

from __future__ import annotations

import json
import re
import uuid

from change_log import crm_change_log, record_change
from patch import apply_patch_to_old, make_patch_to_old

TRACKED_FIELDS = (
    "type",
    "occurred_at",
    "contact_id",
    "duration_minutes",
    "summary",
    "next_action",
    "next_action_due",
    "lead_id",
    "opportunity_id",
)

READ_PERMISSION = "crm.interaction.read"
DEFAULT_LIMIT = 20
MAX_LIMIT = 100

_MOBILE_RE = re.compile(r"1\d{10}")


def mask_text(text: str) -> str:
    """脱敏：把 11 位手机号换成前 3 位 + **** + 后 4 位。只处理虚构测试数据。"""
    return _MOBILE_RE.sub(lambda m: m.group(0)[:3] + "****" + m.group(0)[-4:], text)


class InteractionStore:
    """内存互动库：创建、修改、批量写入、rebuild_summary、游标分页查询。"""

    def __init__(self) -> None:
        self._current: dict[str, dict] = {}
        self._history: dict[str, list[dict]] = {}
        self._seq = 0

    def _next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def create(self, fields: dict, actor: str, reason: str | None = None,
               operation_id: str | None = None) -> str:
        """新建一次互动，返回 interaction_id。初始 summary_version 为 1。"""
        unknown = sorted(set(fields) - set(TRACKED_FIELDS))
        if unknown:
            raise ValueError("未知跟踪字段：%s" % ",".join(unknown))
        interaction_id = str(uuid.uuid4())
        current = {f: fields.get(f) for f in TRACKED_FIELDS}
        if current.get("summary") is not None:
            current["summary"] = mask_text(current["summary"])
        self._current[interaction_id] = current
        self._history[interaction_id] = []
        entry = {
            "seq": self._next_seq(),
            "summary_version": 1,
            "action": "create",
            "actor": actor,
            "actor_type": "user",
            "reason": reason,
            "operation_id": operation_id,
            "changes": {"summary": {"old": None, "new": current.get("summary")}},
        }
        self._history[interaction_id].append(entry)
        record_change(None, "interaction", interaction_id, "create",
                      None, dict(current), actor, reason, operation_id)
        return interaction_id

    def apply_update(self, interaction_id: str, fields: dict, actor: str,
                     reason: str | None = None,
                     operation_id: str | None = None) -> dict | None:
        """修改一次互动，返回记入的历史条目；无任何字段变化时返回 None。"""
        if interaction_id not in self._current:
            raise KeyError("未知 interaction_id：%s" % interaction_id)
        unknown = sorted(set(fields) - set(TRACKED_FIELDS))
        if unknown:
            raise ValueError("未知跟踪字段：%s" % ",".join(unknown))
        current = self._current[interaction_id]
        changes: dict = {}
        summary_changed = False
        for field, new_value in fields.items():
            if field == "summary" and new_value is not None:
                new_value = mask_text(new_value)
            old_value = current.get(field)
            if new_value == old_value:
                continue
            if field == "summary":
                summary_changed = True
                changes["summary"] = {
                    "patch_to_old": make_patch_to_old(old_value or "", new_value or ""),
                    "old_len": len(old_value or ""),
                    "new_len": len(new_value or ""),
                }
            else:
                changes[field] = {"old": old_value, "new": new_value}
        if not changes:
            return None
        before = dict(current)
        for field, new_value in fields.items():
            if field in changes:
                current[field] = mask_text(new_value) if field == "summary" and new_value is not None else new_value
        version = self._history[interaction_id][-1]["summary_version"]
        if summary_changed:
            version += 1
        entry = {
            "seq": self._next_seq(),
            "summary_version": version,
            "action": "update",
            "actor": actor,
            "actor_type": "user",
            "reason": reason,
            "operation_id": operation_id,
            "changes": changes,
        }
        self._history[interaction_id].append(entry)
        record_change(None, "interaction", interaction_id, "update",
                      before, dict(current), actor, reason, operation_id)
        return entry

    def batch_create(self, records: list[dict], actor: str = "service",
                     reason: str | None = None) -> list[str]:
        """批量写入：每条统一记 action=create、actor_type=service。"""
        ids = []
        for fields in records:
            interaction_id = self.create(fields, actor=actor, reason=reason)
            self._history[interaction_id][-1]["actor_type"] = "service"
            ids.append(interaction_id)
        return ids

    def current_summary(self, interaction_id: str) -> str | None:
        return self._current[interaction_id].get("summary")

    def current_version(self, interaction_id: str) -> int:
        return self._history[interaction_id][-1]["summary_version"]

    def rebuild_summary(self, interaction_id: str, version: int) -> str:
        """从当前正文和历次补丁反推出指定历史版本（version 从 1 开始）。"""
        if interaction_id not in self._current:
            raise KeyError("未知 interaction_id：%s" % interaction_id)
        history = self._history[interaction_id]
        latest = history[-1]["summary_version"]
        if version < 1 or version > latest:
            raise ValueError("version %d 超出范围 1..%d" % (version, latest))
        text = self._current[interaction_id].get("summary") or ""
        # 从最新版本一路往回贴补丁，直到目标版本。
        for entry in reversed(history):
            if entry["summary_version"] <= version:
                break
            patch = entry["changes"].get("summary", {}).get("patch_to_old")
            if patch is None:
                continue
            text = apply_patch_to_old(text, patch)
        return text

    def get_history(self, interaction_id: str, permissions=None,
                    limit: int = DEFAULT_LIMIT, cursor: str | None = None) -> dict:
        """历史查询：游标分页（limit 默认 20、最大 100），每条带 summary_version。

        返回 {"items": [...最新在前...], "next_cursor": str | None}。
        传入 permissions 集合时须含 crm.interaction.read，否则拒绝；
        不传时视为调用方已在 API 层验过权限（见 README 对接点）。
        """
        if permissions is not None and READ_PERMISSION not in permissions:
            raise PermissionError("缺少权限码 %s" % READ_PERMISSION)
        if interaction_id not in self._current:
            raise KeyError("未知 interaction_id：%s" % interaction_id)
        if limit is None or limit < 1:
            limit = DEFAULT_LIMIT
        limit = min(limit, MAX_LIMIT)
        entries = list(reversed(self._history[interaction_id]))
        start = 0
        if cursor is not None:
            try:
                last_seq = int(cursor)
            except ValueError:
                raise ValueError("非法游标：%s" % cursor)
            for i, entry in enumerate(entries):
                if entry["seq"] == last_seq:
                    start = i + 1
                    break
            else:
                raise ValueError("非法游标：%s" % cursor)
        page = entries[start:start + limit]
        next_cursor = str(page[-1]["seq"]) if start + limit < len(entries) else None
        return {"items": page, "next_cursor": next_cursor}

    def change_log_entries(self) -> list[dict]:
        """返回通用变更历史桩 crm_change_log 的当前内容（只读视图）。"""
        return list(crm_change_log)
