#!/usr/bin/env python3
"""Concurrency reproduction / verification script.

20 threads place qty=1 orders against stock=10 simultaneously.
Correct behavior: exactly 10 succeed, 10 get InsufficientStock,
final stock == 0, order count == 10 (invariant: succeeded + final
stock == initial stock).
Buggy behavior: more than 10 succeed (lost-update oversell) and the
invariant breaks; final stock is left inconsistent with order count.

WARNING: resets product pk=1 and deletes all orders. Dev database only.
Exit code 0 = PASS (no oversell), 1 = FAIL (oversell reproduced).
"""

import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "workspace"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.db import connection
from shop.models import Order, Product
from shop.services import InsufficientStock, place_order

THREADS = 20
STOCK = 10


def main():
    Order.objects.all().delete()
    Product.objects.update_or_create(
        pk=1, defaults={"name": "Flash Sale Widget", "stock": STOCK}
    )

    barrier = threading.Barrier(THREADS)
    results = {"ok": 0, "insufficient": 0, "error": []}
    lock = threading.Lock()

    def worker():
        try:
            barrier.wait(timeout=30)
            place_order(1, 1)
            with lock:
                results["ok"] += 1
        except InsufficientStock:
            with lock:
                results["insufficient"] += 1
        except Exception as exc:  # noqa: BLE001
            with lock:
                results["error"].append(repr(exc))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(THREADS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    final_stock = Product.objects.get(pk=1).stock
    order_count = Order.objects.count()
    print(f"threads={THREADS} initial_stock={STOCK}")
    print(
        f"succeeded={results['ok']} insufficient={results['insufficient']} "
        f"errors={results['error']}"
    )
    print(f"final_stock={final_stock} order_count={order_count}")
    print(
        f"invariant succeeded+final_stock={results['ok'] + final_stock} "
        f"(initial_stock={STOCK})"
    )

    ok = (
        results["ok"] == STOCK
        and results["insufficient"] == THREADS - STOCK
        and final_stock == 0
        and order_count == STOCK
        and not results["error"]
        and not any(t.is_alive() for t in threads)
    )
    print("RESULT:", "PASS - no oversell" if ok else "FAIL - oversell reproduced")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
