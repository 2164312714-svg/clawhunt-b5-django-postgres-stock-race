"""Order placement service.

BUG (intentional, for reproduction): stock deduction is a check-then-act
sequence without any row lock or atomic update. Under concurrency two
requests can both read the same stock value, both pass the check, and
both create orders; the later save overwrites the earlier deduction
(lost update), so more orders succeed than there is stock for and the
final stock no longer matches the number of orders placed.
"""

from shop.models import Order, Product


class InsufficientStock(Exception):
    pass


def _validate_qty(qty: int) -> None:
    # bool is a subclass of int; True/False are not valid quantities.
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        raise ValueError(f"qty must be a positive integer, got {qty!r}")


def place_order(product_id: int, qty: int) -> Order:
    _validate_qty(qty)
    product = Product.objects.get(pk=product_id)  # no lock: the bug
    if product.stock < qty:
        raise InsufficientStock(f"stock={product.stock} qty={qty}")
    product.stock -= qty
    product.save(update_fields=["stock"])
    return Order.objects.create(product=product, qty=qty)
