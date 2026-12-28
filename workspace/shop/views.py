import json

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from shop.models import Product
from shop.services import InsufficientStock, place_order


@csrf_exempt
@require_POST
def create_order(request):
    """POST /api/orders/ {"product_id": int, "qty": int = 1}

    201 {"order_id", "product_id", "qty"} on success,
    409 {"error": "insufficient_stock"} when stock is too low,
    400 {"error": "invalid_request"} for malformed JSON / bad qty,
    404 {"error": "product_not_found"} for an unknown product_id.
    """
    try:
        data = json.loads(request.body or "{}")
        product_id = data["product_id"]
        qty = data.get("qty", 1)
        if isinstance(product_id, bool) or not isinstance(product_id, int):
            raise TypeError("product_id must be an integer")
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({"error": "invalid_request"}, status=400)
    try:
        order = place_order(product_id, qty)
    except InsufficientStock:
        return JsonResponse({"error": "insufficient_stock"}, status=409)
    except Product.DoesNotExist:
        return JsonResponse({"error": "product_not_found"}, status=404)
    except ValueError:
        return JsonResponse({"error": "invalid_request"}, status=400)
    return JsonResponse(
        {"order_id": order.id, "product_id": product_id, "qty": qty}, status=201
    )


_ORDER_PAGE = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>Flash Sale Widget 下单</title></head>
<body>
<h1>Flash Sale Widget</h1>
<form id="order-form">
  <label>商品 ID <input id="product-id" type="number" value="1" min="1"></label>
  <label>数量 <input id="qty" type="number" value="1" min="1"></label>
  <button type="submit">下单</button>
</form>
<pre id="result"></pre>
<script>
document.getElementById("order-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const resp = await fetch("/api/orders/", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({
      product_id: Number(document.getElementById("product-id").value),
      qty: Number(document.getElementById("qty").value),
    }),
  });
  document.getElementById("result").textContent =
    resp.status + " " + (await resp.text());
});
</script>
</body>
</html>
"""


def index(request):
    """GET / — minimal order page wired to POST /api/orders/."""
    return HttpResponse(_ORDER_PAGE, content_type="text/html; charset=utf-8")
