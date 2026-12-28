# 强模型试做记录

试做方式：只按 `docs/task.md` 的说明独立完成修复，在官方
`postgres:16` 镜像的 PostgreSQL 16.16 上跑 `verifier/reproduce.py`
与全部 pytest（compose 配置经 `docker compose config` 校验，连接参数
与 healthcheck 与 compose 服务一致，见 README 验证环境说明）。
完整原始输出见
`evidence/verification.log`（2026-12-28 实测，含环境版本）。

## 试做过程与输出

1. 复现：20 线程 / 库存 10 / qty=1，连跑 3 次全部超卖——
   succeeded=20、insufficient=0、order_count=20，
   final_stock 分别为 8/9/9，`succeeded + final_stock` 为 28/29/29，
   不变量（应为 10）被破坏，脚本 FAIL / exit 1。
2. 根因定位：check-then-act 竞态，无行锁，后写覆盖先写（lost update）。
3. 修复：`transaction.atomic` + `select_for_update()`，
   查-扣-建单同一事务；未改 API、未加依赖、未用进程锁。
   产物即 `reference/services.py`，与初始代码的差异见 `reference/fix.patch`。
4. 修复后复现连跑 3 次：succeeded=10、insufficient=10、
   final_stock=0、order_count=10，不变量成立，PASS / exit 0。
5. pytest 15 passed：三个并发场景（多线程库存 10/qty 1、变体库存 7/qty 3、
   多进程 4×5 单）、超量、零库存、非法 qty（0/负数/布尔/浮点/字符串）、
   单笔、API 契约（201/409/400/404 与字段集）、下单页联动、
   防进程锁/新依赖静态检查（含数据库机制正向要求）。
6. 区分度自检：同一套 verifier 对含 bug 的初始代码跑，4 个失败
   （三个并发场景 + 无数据库机制）、其余 11 个通过——判据能区分对错解，
   且回归项不误伤（见日志 discrimination 段）。等价解法原子条件更新
   （`stock__gte` + `F()`）与原生 SQL `SELECT ... FOR UPDATE` 均
   15 passed，判分不绑定参考解的单一写法；进程锁/文件锁/队列串行化/
   硬编码等规避写法均被多进程场景或静态检查拦截。

## 判分（按 verifier/rubric.md，逐项给证据）

| 项 | 得分 | 证据 |
|---|---|---|
| 并发正确性 40 | 40 | 日志 AFTER 3 次 PASS；多线程/变体/多进程三个并发测试通过 |
| 回归 20 | 20 | 超量/零库存/非法 qty/单笔/API 契约测试通过 |
| 修复方式 20 | 20 | `reference/services.py` 行锁+原子事务；`test_no_process_lock_or_new_dependencies` 通过 |
| 说明质量 10 | 10 | `reference/README.md` 根因/事务边界/进程锁/边界情况 |
| 验证记录 10 | 10 | `evidence/verification.log` 真实命令+原始输出+版本+修复前后各 3 次 |
| **总分** | **100** | |

Blocking Criteria：四条全部满足，无一触发（机器检查见 rubric 对应测试）。
