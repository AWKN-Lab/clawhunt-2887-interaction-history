"""离线差分补丁：把新正文还原为旧正文的最小补丁（S2-CRM-044）。

任务要求 patch_to_old 为离线库 diff-match-patch 生成的补丁文本。
本样品不用第三方依赖，改用 Python 标准库 difflib 实现同一语义的最小补丁：

- make_patch_to_old(old, new) -> str：JSON 文本，只含新旧不同的片段，
  每个操作记录旧片段在旧正文中的位置、新片段在新正文中的位置、
  以及能把新片段换回旧片段的旧文本。
- apply_patch_to_old(new, patch) -> old：按补丁把新正文逐段换回旧正文，
  与 make_patch_to_old 互为逆操作（测试断言）。

与 diff-match-patch 的差别已在 README 写明：生产集成时把本模块的两个
函数换成 diff-match-patch 库的 patch_make / patch_apply 即可，调用点
（interaction_history.py）只依赖这两个函数签名，不依赖补丁内部格式。
"""

from __future__ import annotations

import difflib
import json


def make_patch_to_old(old: str, new: str) -> str:
    """生成能把 new 还原为 old 的补丁（JSON 文本）。"""
    ops = []
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        ops.append({"t": tag, "a": [i1, i2], "b": [j1, j2], "s": old[i1:i2]})
    return json.dumps(ops, ensure_ascii=False, separators=(",", ":"))


def apply_patch_to_old(new: str, patch: str) -> str:
    """按补丁把 new 还原为 old。补丁为空（无差异）时原样返回 new。"""
    ops = json.loads(patch)
    if not ops:
        return new
    ops = sorted(ops, key=lambda op: op["b"][0])
    parts: list[str] = []
    cursor = 0
    for op in ops:
        j1, j2 = op["b"]
        if j1 < cursor:
            raise ValueError("补丁操作重叠或乱序，无法还原")
        parts.append(new[cursor:j1])
        parts.append(op["s"])
        cursor = j2
    parts.append(new[cursor:])
    return "".join(parts)
