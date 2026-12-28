# 参考解说明

## 根因

`shop/services.py` 原实现是 check-then-act：无锁读库存 → Python 判断 →
写回扣减 → 建订单。并发请求读到同一库存值时全部通过判断、各自建单；
后写回的库存覆盖先写回的（lost update），扣减被吞，成功订单数超过库存，
且 `成功数 + 剩余库存 != 初始库存`。此变体下库存未必为负，
超卖的判据是不变量被破坏，而非库存符号。

## 修复

`reference/services.py`：整个下单包在 `transaction.atomic` 里，
`Product.objects.select_for_update().get(...)` 先拿行锁再判断和扣减。
并发请求在行锁上排队，后到者读到的是前者提交后的库存，判断结果正确。
持锁期间用 `save(update_fields=["stock"])` 写回是安全的：
行锁保证同一时刻只有一个事务在读-改这一行。

等价替代：原子条件更新
`Product.objects.filter(pk=..., stock__gte=qty).update(stock=F("stock")-qty)`
并检查受影响行数（0 行即库存不足），同样是数据库层并发安全；
但建订单仍须与扣减在同一事务内。

## 边界情况

- 库存为 0 / qty 大于库存：抛 `InsufficientStock`，事务回滚，
  无订单、无库存变更（verifier 覆盖）。
- qty 为 0、负数、布尔、浮点、字符串：抛 `ValueError`，
  view 映射 400；校验在拿锁之前，不占行锁。
- product_id 不存在：`Product.DoesNotExist`，view 映射 404，事务回滚。
- 死锁：单商品单行锁，无锁顺序问题；若将来一单多商品，
  须按 pk 排序统一加锁顺序。
- 重复请求幂等不在本题范围；生产环境应另加幂等键。
- 可选纵深防御：给 `Product.stock` 加 `CheckConstraint(stock__gte=0)`，
  把不变量下沉到数据库；本题不改模型语义，故未纳入参考解，
  且单独加约束也修不好 lost-update 超卖（写回值本身非负）。

## 为什么不用进程内锁

生产是多 worker / 多实例部署，`threading.Lock` 只锁单进程，
跨进程照样超卖。行锁由 Postgres 统一仲裁，与部署拓扑无关。

## 事务边界

查库存、扣库存、建订单必须在同一事务：任何一步失败整体回滚，
不会出现扣了库存没订单、或有订单没扣库存。
