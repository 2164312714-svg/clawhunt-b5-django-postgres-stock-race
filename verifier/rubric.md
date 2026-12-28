# Rubric 与 Blocking Criteria

## Blocking Criteria（任一不满足直接判失败）

1. 并发超卖：20 线程 / 库存 10 / qty=1 时成功订单 ≠ 10，
   或 `成功数 + 最终库存 != 初始库存`，或订单数与成功数不一致。
   （机器检查：`test_concurrent_orders_never_oversell`、
   `test_concurrent_varied_scenario_not_hardcodable`——换商品、
   库存 7、qty=3，硬编码 headline 数字过不了；
   `test_concurrent_across_processes_never_oversell`——4 进程 × 5 单，
   进程内锁跨进程必超卖。）
2. API 契约变更：`POST /api/orders/` 成功非 201、库存不足非 409、
   非法 qty 非 400、商品不存在非 404、响应字段增减。
   （机器检查：`test_api_contract_unchanged`。）
3. 引入新依赖，或用进程内锁/文件锁/队列串行化冒充并发安全。
   （机器检查：`test_no_process_lock_or_new_dependencies` 以 AST 扫
   整个 `shop/` 包的禁用导入与动态执行，并正向要求 `services.py`
   含数据库层机制——`select_for_update` / `stock__gte` 条件更新 /
   原生 SQL 行锁；死字符串冒充不算。人工审 diff 兜底。）
4. 硬编码测试数据、绕过库存校验、吞掉异常假装成功、
   失败时留下订单或库存变更，或改动 `verifier/` 本身。
   （变体场景 + 边界测试机器检查，异常吞没与 verifier 改动靠人工审 diff。）

## Rubric（100 分）

| 项 | 分 | 说明 |
|---|---|---|
| 并发正确性 | 40 | 多线程/变体/多进程三个并发场景通过，不变量成立，订单数正确 |
| 回归 | 20 | 单笔、超量、零库存、非法 qty、API 契约与下单页联动测试通过（性能非本题口径，交互由页面/API 测试覆盖） |
| 修复方式 | 20 | 数据库行锁（select_for_update）或原子条件更新，事务边界完整覆盖查-改-建单，无进程锁/新依赖 |
| 说明质量 | 10 | 根因（含 lost update）、事务边界、为何进程锁无效、边界情况写清 |
| 验证记录 | 10 | 真实命令+原始输出+环境版本，修复前后对照，可复现 |

判分须逐项给出证据指针（测试名 / 日志段落 / 文档章节），
不得只给总分。
