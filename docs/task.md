# B5 缺陷修复 · Django + Postgres 并发重复扣库存

## 背景

电商下单服务（下单页 `GET /` 经 JS 调用 `POST /api/orders/`）在高并发下出现**超卖**：库存只有 N 件时，并发下单成功数超过 N，
订单数与剩余库存对不上（成功数 + 剩余库存 ≠ 初始库存）。

根因是库存扣减走的是「先查后改」的竞态路径：

1. 读取商品库存（无行锁）
2. Python 层判断 `stock >= qty`
3. 写回 `stock = stock - qty` 并创建订单

两个并发请求可以同时读到同一库存值、同时通过判断、各自建单；
后写回的库存值覆盖先写回的（lost update），扣减被吞掉，
于是成功订单数超过库存。注意此变体下库存不一定为负，
判据是成功数与库存的不变量被破坏。

## 复现步骤

前置：Python >= 3.10，Docker + Compose v2（或已有 Postgres 16，
用 `DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD` 环境变量指向它）。

```bash
cd workspace
docker compose up -d --wait   # 起 Postgres 并等 healthcheck 通过
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed         # 商品 pk=1, stock=10, 清空订单
python ../verifier/reproduce.py   # 20 线程并发下单，每单 qty=1
```

修复前预期：成功订单数 > 10，`succeeded + final_stock != 10`，
脚本打印 FAIL 并以 exit 1 退出（超卖复现）。
修复后预期：成功 == 10，库存不足 == 10，final_stock == 0，
order_count == 10，脚本打印 PASS 并以 exit 0 退出。

## API 契约（不得变更）

`POST /api/orders/`，请求体 JSON：`{"product_id": int, "qty": int = 1}`

| 情形 | 状态码 | 响应体 |
|---|---|---|
| 成功 | 201 | `{"order_id": int, "product_id": int, "qty": int}` |
| 库存不足 | 409 | `{"error": "insufficient_stock"}` |
| qty 非正整数 / 请求体畸形 | 400 | `{"error": "invalid_request"}` |
| product_id 不存在 | 404 | `{"error": "product_not_found"}` |

服务层 `shop.services.place_order(product_id, qty)`：库存不足抛
`InsufficientStock`，qty 非正整数抛 `ValueError`，商品不存在抛
`Product.DoesNotExist`；失败时不得留下订单或库存变更。

## 约束

- 不改公开 API 契约：上表请求/响应结构与状态码不变；下单页 `GET /` 保留且仍调用该接口（verifier 覆盖）。
- 不引入新依赖：只用 Django + Postgres 已有能力
  （`requirements.txt` 依赖集合不变，verifier 会机器检查）。
- 不改数据模型字段语义，不绕过校验，不硬编码测试数据
  （verifier 含不同商品/库存/qty 的变体场景，硬编码过不了）。
- 修复必须是数据库层面的并发安全（行锁或原子条件更新），
  不接受进程内锁（多 worker 部署无效；verifier 含多进程并发场景与静态检查，进程锁/文件锁/动态导入规避均不通过）。
- 预期改动面是 `shop/services.py`；改其他文件须保持契约不变并说明理由。
- 重复请求幂等（同一请求重试不重复建单）不在本题范围。

## 交付物

- 修复后的 `shop/services.py`（或等价 patch）
- 说明根因与事务边界的简短文档
- 验证记录：真实命令与原始输出，注明环境版本，含修复前后对照

## 验收口径

`verifier/` 全部 pytest 通过（含多线程/多进程并发、变体场景、边界、
API 契约与页面联动、防作弊静态检查）且 `reproduce.py` 修复后 PASS；
不同正确实现（行锁、原子条件更新、原生 SQL 行锁）均应通过，
不完整实现与规避测试（硬编码、进程锁、改 verifier）不通过；
Blocking Criteria 与 Rubric 见 `verifier/rubric.md`。
