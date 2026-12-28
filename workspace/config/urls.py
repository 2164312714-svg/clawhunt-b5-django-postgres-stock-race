from django.urls import path
from shop.views import create_order, index

urlpatterns = [
    path("", index, name="index"),
    path("api/orders/", create_order, name="create-order"),
]
