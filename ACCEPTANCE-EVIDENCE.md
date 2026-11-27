# 验收证据（S2-CRM-044，ClawHunt #2887）

环境：Python 3.12.3，pytest 9.2.0，纯标准库，未连真实库。
原始日志：`evidence/pytest-20261127.log`、`evidence/mutation-check-20261127.log`、
`evidence/selftest-setup-sh-20261127.log`。

## pytest 全量

```text
..........................                                               [100%]
26 passed in 6.49s
```

26 项：3 条 AC 断言测试 + 9 条补丁测试 + 6 条版本与历史测试 +
3 条分页测试 + 3 条权限与批量测试 + 2 条脱敏测试
（按 tests/test_interaction_history.py 内分组计）。

## AC1：连续修改 5 次后每个历史版本还原一致

`test_ac1_five_edits_rebuild_all_versions` 通过：初稿 + 5 次修改共 6 个版本，
`rebuild_summary(iid, version)` 与当时正文逐一比对全部一致，
当前 `summary_version` 为 6。

## AC2：只改 next_action 时 changes 不含 summary 键

`test_ac2_only_next_action_no_summary_key` 通过：
`changes` 为 `{"next_action": {"old": "电话回访", "new": "发送方案资料"}}`，
`"summary" not in changes`，版本号仍为 1。

## AC3：5000 字纪要只改 1 个字，changes JSON 小于 1000 字符

`test_ac3_5000_chars_one_char_patch_under_1000` 通过：
changes JSON 长度 201 字符，`old_len` 5000、`new_len` 5000；
`rebuild_summary(iid, 1)` 还原出修改前 5000 字原文，
`rebuild_summary(iid, 2)` 还原出修改后正文。

## 变异自证

```text
original SHA256: b869c8d26df25e096ad00addfc218e76c9e63da7dc9b78af6c58b491f3339e98
=== A 相：原实现 ===
26 passed in 8.21s
=== B 相：变异（补丁不再贴回旧片段）===
9 failed, 17 passed in 6.80s
B 相变红用例含 AC1，符合预期
=== C 相：恢复后复跑 ===
26 passed in 7.55s
源文件 SHA256 变异前后一致：b869c8d26df25e096ad00addfc218e76c9e63da7dc9b78af6c58b491f3339e98
MUTATION CHECK: PASS
```

B 相变异：`apply_patch_to_old` 不再贴回旧片段、改贴新片段（补丁等于白贴），
9 项测试变红（含 AC1 与全部补丁往返测试），证明测试能抓住实现错误。

## 一键复跑

`bash setup.sh` 输出 `SELFTEST: PASS`
（pytest 全过 + 变异自证通过 + MANIFEST 16 文件 SHA256 全 OK）。
