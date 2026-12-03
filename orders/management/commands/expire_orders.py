from django.core.management.base import BaseCommand

from orders.services import accept_timeout_minutes, expire_stale_orders


class Command(BaseCommand):
    help = "Batalkan otomatis pesanan yang belum diantar lewat batas waktu dan kembalikan dananya."

    def handle(self, *args, **options):
        dibatalkan = expire_stale_orders()
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(dibatalkan)} pesanan dibatalkan "
                f"(batas {accept_timeout_minutes()} menit)."
            )
        )