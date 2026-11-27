"""通用变更历史的接口桩（S2-CRM-044）。

任务说明：crm_change_log 与 record_change 由企业变更历史工单提供，
未合入时按此签名写桩。本文件就是该桩：签名与任务描述逐字一致，

    record_change(session, object_type, object_id, action, before, after,
                  actor, reason=None, operation_id=None)

桩只把调用记进内存列表 crm_change_log，不连数据库；合入真实工单时，
把本模块替换为真实实现即可，interaction_history.py 的调用点不用改。
"""

from __future__ import annotations

crm_change_log: list[dict] = []


def record_change(session, object_type, object_id, action, before, after,
                  actor, reason=None, operation_id=None) -> dict:
    """记录一次通用变更，返回记入的条目。session 在桩里不使用（占位）。"""
    entry = {
        "object_type": object_type,
        "object_id": object_id,
        "action": action,
        "before": before,
        "after": after,
        "actor": actor,
        "reason": reason,
        "operation_id": operation_id,
    }
    crm_change_log.append(entry)
    return entry
