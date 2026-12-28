from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=200)
    stock = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.name} (stock={self.stock})"


class Order(models.Model):
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="orders"
    )
    qty = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
