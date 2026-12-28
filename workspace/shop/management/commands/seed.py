from django.core.management.base import BaseCommand

from shop.models import Order, Product


class Command(BaseCommand):
    help = "Seed one product with stock=10, clear orders."

    def handle(self, *args, **options):
        Order.objects.all().delete()
        product, _ = Product.objects.update_or_create(
            pk=1, defaults={"name": "Flash Sale Widget", "stock": 10}
        )
        self.stdout.write(f"seeded product id={product.id} stock={product.stock}")
