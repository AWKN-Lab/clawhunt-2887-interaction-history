"""互动纪要修改差异存储与互动历史查询测试（S2-CRM-044）。

测试数据全部虚构：纪要正文用“测试纪要 + 编号段落”拼成，手机号用
13800000000 号段的测试号码，不对应任何真实个人或企业信息。
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from change_log import crm_change_log
from interaction_history import InteractionStore, mask_text
from patch import apply_patch_to_old, make_patch_to_old


@pytest.fixture(autouse=True)
def _clean_change_log():
    crm_change_log.clear()
    yield
    crm_change_log.clear()


def _store_with_summary(summary: str) -> tuple[InteractionStore, str]:
    store = InteractionStore()
    iid = store.create(
        {"type": "visit", "occurred_at": "2026-11-20T10:00:00",
         "contact_id": "contact-test-001", "duration_minutes": 30,
         "summary": summary, "next_action": "电话回访",
         "next_action_due": "2026-11-27", "lead_id": "lead-test-001",
         "opportunity_id": "opp-test-001"},
        actor="user-test-001",
    )
    return store, iid


# ---------------- 验收标准（逐条对应平台 AC 原文） ----------------

def test_ac1_five_edits_rebuild_all_versions():
    """AC1：对同一纪要连续修改 5 次后，rebuild_summary 还原出的每个历史版本与当时正文完全一致。"""
    store, iid = _store_with_summary("测试纪要初稿：拜访客户，介绍会员空间服务。")
    versions = [store.current_summary(iid)]
    for i in range(1, 6):
        new = "测试纪要第%d稿：拜访客户，介绍会员空间服务，新增第%d段跟进内容。" % (i, i)
        store.apply_update(iid, {"summary": new}, actor="user-test-001")
        versions.append(store.current_summary(iid))
    assert store.current_version(iid) == 6
    for version, expected in enumerate(versions, start=1):
        assert store.rebuild_summary(iid, version) == expected


def test_ac2_only_next_action_no_summary_key():
    """AC2：只改 next_action 时 changes 不含 summary 键。"""
    store, iid = _store_with_summary("测试纪要初稿：拜访客户。")
    entry = store.apply_update(iid, {"next_action": "发送方案资料"}, actor="user-test-001")
    assert entry is not None
    assert "summary" not in entry["changes"]
    assert entry["changes"]["next_action"] == {"old": "电话回访", "new": "发送方案资料"}
    assert store.current_version(iid) == 1


def test_ac3_5000_chars_one_char_patch_under_1000():
    """AC3：5000 字纪要只改 1 个字时，该条历史 changes 的 JSON 长度小于 1000 字符。"""
    base = "测" * 5000
    store, iid = _store_with_summary(base)
    changed = base[:2500] + "改" + base[2501:]
    entry = store.apply_update(iid, {"summary": changed}, actor="user-test-001")
    assert entry is not None
    changes_json = json.dumps(entry["changes"], ensure_ascii=False)
    assert len(changes_json) < 1000
    assert entry["changes"]["summary"]["old_len"] == 5000
    assert entry["changes"]["summary"]["new_len"] == 5000
    assert store.rebuild_summary(iid, 1) == base
    assert store.rebuild_summary(iid, 2) == changed


# ---------------- 补丁本身 ----------------

@pytest.mark.parametrize("old,new", [
    ("", ""),
    ("", "新增正文"),
    ("旧正文", ""),
    ("abc", "axc"),
    ("第一行\n第二行\n第三行", "第一行\n第二行改\n第三行"),
    ("测试纪要：拜访客户，介绍服务。", "测试纪要：拜访客户，介绍服务，并约下周复访。"),
    ("甲" * 100 + "乙" * 100, "甲" * 100 + "丙" + "乙" * 99),
])
def test_patch_roundtrip(old, new):
    patch = make_patch_to_old(old, new)
    assert apply_patch_to_old(new, patch) == old


def test_patch_empty_diff_is_empty_ops():
    assert make_patch_to_old("相同正文", "相同正文") == "[]"
    assert apply_patch_to_old("相同正文", "[]") == "相同正文"


def test_patch_overlapping_raises():
    bad = json.dumps([{"t": "replace", "a": [0, 1], "b": [0, 1], "s": "甲"},
                      {"t": "replace", "a": [1, 2], "b": [0, 1], "s": "乙"}],
                     ensure_ascii=False)
    with pytest.raises(ValueError):
        apply_patch_to_old("丙丁", bad)


# ---------------- 版本与历史 ----------------

def test_summary_version_only_increments_on_summary_change():
    store, iid = _store_with_summary("初稿")
    store.apply_update(iid, {"next_action": "发资料"}, actor="user-test-001")
    assert store.current_version(iid) == 1
    store.apply_update(iid, {"summary": "二稿"}, actor="user-test-001")
    assert store.current_version(iid) == 2
    store.apply_update(iid, {"duration_minutes": 45}, actor="user-test-001")
    assert store.current_version(iid) == 2


def test_noop_update_creates_no_entry():
    store, iid = _store_with_summary("初稿")
    assert store.apply_update(iid, {"summary": "初稿"}, actor="user-test-001") is None
    assert store.apply_update(iid, {"next_action": "电话回访"}, actor="user-test-001") is None
    assert len(store.get_history(iid)["items"]) == 1


def test_rebuild_invalid_version_raises():
    store, iid = _store_with_summary("初稿")
    with pytest.raises(ValueError):
        store.rebuild_summary(iid, 0)
    with pytest.raises(ValueError):
        store.rebuild_summary(iid, 2)
    with pytest.raises(KeyError):
        store.rebuild_summary("no-such-id", 1)


def test_unknown_field_raises():
    store, iid = _store_with_summary("初稿")
    with pytest.raises(ValueError):
        store.apply_update(iid, {"not_a_field": 1}, actor="user-test-001")
    with pytest.raises(ValueError):
        store.create({"summary": "x", "bogus": 1}, actor="user-test-001")


def test_history_entries_carry_summary_version():
    store, iid = _store_with_summary("初稿")
    store.apply_update(iid, {"summary": "二稿"}, actor="user-test-001")
    store.apply_update(iid, {"next_action": "发资料"}, actor="user-test-001")
    items = store.get_history(iid)["items"]
    assert [e["summary_version"] for e in items] == [2, 2, 1]
    assert [e["action"] for e in items] == ["update", "update", "create"]


def test_other_field_changes_record_old_new():
    store, iid = _store_with_summary("初稿")
    entry = store.apply_update(
        iid, {"duration_minutes": 45, "next_action_due": "2026-11-28"},
        actor="user-test-001")
    assert entry["changes"]["duration_minutes"] == {"old": 30, "new": 45}
    assert entry["changes"]["next_action_due"] == {"old": "2026-11-27", "new": "2026-11-28"}


# ---------------- 分页 ----------------

def test_history_pagination_default_20_and_cursor():
    store, iid = _store_with_summary("初稿")
    for i in range(24):
        store.apply_update(iid, {"next_action": "动作%d" % i}, actor="user-test-001")
    page1 = store.get_history(iid)
    assert len(page1["items"]) == 20
    assert page1["next_cursor"] is not None
    page2 = store.get_history(iid, cursor=page1["next_cursor"])
    assert len(page2["items"]) == 5
    assert page2["next_cursor"] is None
    seqs = [e["seq"] for e in page1["items"] + page2["items"]]
    assert seqs == sorted(seqs, reverse=True)
    assert len(set(seqs)) == 25


def test_history_limit_clamped_to_100():
    store, iid = _store_with_summary("初稿")
    page = store.get_history(iid, limit=200)
    assert len(page["items"]) == 1
    assert page["next_cursor"] is None
    with pytest.raises(ValueError):
        store.get_history(iid, cursor="not-a-number")
    with pytest.raises(ValueError):
        store.get_history(iid, cursor="999999")


def test_history_limit_one_returns_newest_first():
    store, iid = _store_with_summary("初稿")
    store.apply_update(iid, {"summary": "二稿"}, actor="user-test-001")
    page = store.get_history(iid, limit=1)
    assert len(page["items"]) == 1
    assert page["items"][0]["summary_version"] == 2
    assert page["next_cursor"] is not None


# ---------------- 权限与批量 ----------------

def test_history_requires_read_permission_when_given():
    store, iid = _store_with_summary("初稿")
    with pytest.raises(PermissionError):
        store.get_history(iid, permissions=set())
    with pytest.raises(PermissionError):
        store.get_history(iid, permissions={"crm.interaction.write"})
    page = store.get_history(iid, permissions={"crm.interaction.read"})
    assert len(page["items"]) == 1


def test_batch_create_action_and_actor_type():
    store = InteractionStore()
    ids = store.batch_create([
        {"type": "call", "summary": "批量纪要一"},
        {"type": "visit", "summary": "批量纪要二"},
        {"type": "call", "summary": "批量纪要三"},
    ])
    assert len(ids) == 3
    for iid in ids:
        items = store.get_history(iid)["items"]
        assert len(items) == 1
        assert items[0]["action"] == "create"
        assert items[0]["actor_type"] == "service"
    assert len(store.change_log_entries()) == 3


def test_record_change_stub_called_on_update():
    store, iid = _store_with_summary("初稿")
    assert len(store.change_log_entries()) == 1
    store.apply_update(iid, {"summary": "二稿"}, actor="user-test-001",
                       reason="补充跟进", operation_id="op-test-001")
    entries = store.change_log_entries()
    assert len(entries) == 2
    assert entries[-1]["object_type"] == "interaction"
    assert entries[-1]["action"] == "update"
    assert entries[-1]["reason"] == "补充跟进"
    assert entries[-1]["operation_id"] == "op-test-001"


# ---------------- 脱敏 ----------------

def test_masked_content_stays_masked_in_history():
    store, iid = _store_with_summary("联系客户 13812345678 确认到访时间。")
    stored = store.current_summary(iid)
    assert stored == "联系客户 138****5678 确认到访时间。"
    assert "13812345678" not in stored
    store.apply_update(iid, {"summary": "联系客户 13812345678 确认到访时间，改约周五。"},
                       actor="user-test-001")
    assert store.rebuild_summary(iid, 1) == "联系客户 138****5678 确认到访时间。"
    assert store.rebuild_summary(iid, 2) == "联系客户 138****5678 确认到访时间，改约周五。"
    assert "13812345678" not in json.dumps(store.get_history(iid)["items"], ensure_ascii=False)


def test_mask_text_keeps_non_phone_digits():
    assert mask_text("订单号 20261127001 共 11 位数字不是手机号") == "订单号 20261127001 共 11 位数字不是手机号"
