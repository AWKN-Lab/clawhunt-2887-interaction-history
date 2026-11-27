# 会员空间平台 · 互动纪要修改差异存储与互动历史查询

任务编码：**S2-CRM-044**（ClawHunt #2887）。最小可验证样品：互动字段注册、
纪要补丁存储与 `rebuild_summary` 函数、历史查询接口、pytest 用例。
只用 Python 标准库，不连数据库、不调真实 IAM；测试数据全部虚构。

## 一键复跑

```bash
bash setup.sh
```

依次跑：pytest 全量测试 → 变异自证 → MANIFEST 核验，全过打印
`SELFTEST: PASS`。需要 Python >= 3.11；没有 pytest 时自动建本地
`.venv` 并安装 `requirements.txt`（只需 pytest）。

```python
from src.interaction_history import InteractionStore

store = InteractionStore()
iid = store.create({"type": "visit", "summary": "测试纪要初稿"}, actor="user-001")
store.apply_update(iid, {"summary": "测试纪要二稿"}, actor="user-001")
store.rebuild_summary(iid, 1)  # '测试纪要初稿'
store.get_history(iid)         # {"items": [...], "next_cursor": None}
```

## 文件

| 文件 | 说明 |
| --- | --- |
| `src/interaction_history.py` | 互动库：创建、修改、批量写入、rebuild_summary、游标分页查询、脱敏 |
| `src/patch.py` | 离线差分补丁：make_patch_to_old / apply_patch_to_old（标准库 difflib 实现） |
| `src/change_log.py` | 通用变更历史接口桩：crm_change_log 与 record_change（任务给定签名） |
| `tests/test_interaction_history.py` | 26 项 pytest 测试（含 3 条 AC 断言测试） |
| `scripts/mutation_check.py` | 变异自证：改坏补丁还原，测试必须变红 |
| `scripts/run_all.sh` | 只跑 pytest 全量测试 |
| `ACCEPTANCE-EVIDENCE.md` | 每条验收标准的逐字实测输出 |

## 跟踪字段

`type`、`occurred_at`、`contact_id`、`duration_minutes`、`summary`、
`next_action`、`next_action_due`、`lead_id`、`opportunity_id`。
未知字段直接报 `ValueError`，不静默丢弃。

## 核心规则

- summary 修改时不存两份全文：`changes.summary` 只存
  `{patch_to_old, old_len, new_len}`；`patch_to_old` 是能把新正文
  还原为旧正文的补丁文本。只改 `next_action` 等其他字段时，
  `changes` 里没有 `summary` 键。
- `summary_version` 从 1 开始，只在 summary 变化时 +1。
- `rebuild_summary(interaction_id, version)` 从当前正文出发，
  按版本号从新到旧依次贴补丁，反推出任一历史版本。
- 脱敏：写入前先把 11 位手机号换成前 3 位 + `****` + 后 4 位，
  补丁与历史都基于脱敏后的文本算，历史里永远是脱敏后的文本。
- 批量写入：每条统一记 `action=create`、`actor_type=service`。
- 历史查询 `get_history`：游标分页，limit 默认 20、最大 100，
  每条带 `summary_version` 序号；传入权限集合时须含
  `crm.interaction.read`，否则报 `PermissionError`。

## 验收标准对照（实测，见 ACCEPTANCE-EVIDENCE.md）

| 验收标准 | 样品证据 |
| --- | --- |
| 对同一纪要连续修改 5 次后，rebuild_summary 还原出的每个历史版本与当时正文完全一致 | `test_ac1_five_edits_rebuild_all_versions` 通过，6 个版本逐一比对一致 |
| 只改 next_action 时 changes 不含 summary 键 | `test_ac2_only_next_action_no_summary_key` 通过，`summary` 不在 `changes` 中，版本号仍为 1 |
| 5000 字纪要只改 1 个字时，该条历史 changes 的 JSON 长度小于 1000 字符 | `test_ac3_5000_chars_one_char_patch_under_1000` 通过，changes JSON 长度 201 字符，`old_len`/`new_len` 均为 5000 |

## 对接点（中标后接入真实系统时改这里，不改调用方）

1. **补丁库**：任务要求 `patch_to_old` 由离线库 diff-match-patch 生成。
   本样品为零第三方依赖，改用标准库 difflib 实现同一语义的最小补丁
   （`src/patch.py` 两个函数）。生产集成时把这两个函数换成
   diff-match-patch 的 `patch_make` / `patch_apply` 即可，
   `interaction_history.py` 只依赖这两个函数签名，不依赖补丁内部格式；
   换库后重跑本仓测试，AC1/AC3 必须仍通过。
2. **通用变更历史**：`src/change_log.py` 是按任务给定签名写的桩
   （`record_change(session, object_type, object_id, action, before, after,
   actor, reason=None, operation_id=None)`）。企业变更历史工单合入后，
   把本模块替换为真实实现，调用点不用改。
3. **权限**：`get_history` 传入权限集合时校验 `crm.interaction.read`；
   不传时视为调用方已在 API 层验过权限。真实 S2-IAM 接入后由 FastAPI
   依赖项传入当前用户的权限集合。
4. **持久化**：本样品是内存实现。接入 PostgreSQL 16 时，互动表与历史表
   按任务统一约定加 `id`（UUID）、`org_id`、`site_id`、`created_at`、
   `created_by`、`updated_at`、`deleted_at`（软删除）；历史行存
   `changes` JSONB 与 `summary_version`；查询接口为
   `GET /api/crm/interactions/{id}/history`。
5. **脱敏口径**：样品只脱敏 11 位手机号。生产脱敏规则（身份证、邮箱等）
   以客户脱敏工单的规则表为准，写入前脱敏、历史存脱敏后文本的原则不变。

## 范围限制

样品只覆盖本单范围（字段注册、补丁存储与 rebuild、历史查询接口、
pytest 用例），不含 FastAPI 路由、PostgreSQL 落库、Alembic 迁移、
S2-IAM 真实接入与前端；验证在本地 Python 3.12 + pytest 上跑。
