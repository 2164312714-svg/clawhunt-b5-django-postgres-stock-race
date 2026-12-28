"""Order placement service (reference solution).

Fix: lock the product row with SELECT ... FOR UPDATE inside a single
transaction, so the check and the deduction are serialized at the
database level. Concurrent requests queue on the row lock; each waiter
re-reads the stock value committed by its predecessor before deciding,
so exactly ``stock`` unit orders can succeed and the rest raise
InsufficientStock. Check, deduction and order creation commit or roll
back together.
"""

from django.db import transaction
from shop.models import Order, Product


class InsufficientStock(Exception):
    pass


def _validate_qty(qty: int) -> None:
    # bool is a subclass of int; True/False are not valid quantities.
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        raise ValueError(f"qty must be a positive integer, got {qty!r}")


@transaction.atomic
def place_order(product_id: int, qty: int) -> Order:
    _validate_qty(qty)
    # Single-row lock: no lock-ordering/deadlock concern for one product.
    # Unknown product_id raises Product.DoesNotExist (view maps to 404);
    # the atomic block rolls back, leaving stock and orders untouched.
    product = Product.objects.select_for_update().get(pk=product_id)
    if product.stock < qty:
        # Raising inside atomic rolls back; nothing was written yet.
        raise InsufficientStock(f"stock={product.stock} qty={qty}")
    product.stock -= qty
    product.save(update_fields=["stock"])
    return Order.objects.create(product=product, qty=qty)
