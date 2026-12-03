"""Logika pembatalan otomatis pesanan yang tidak diantar tepat waktu.

Pesanan berstatus "Diterima" (ACCEPTED) tapi penyedia belum menekan
"Mulai antar" lewat batas waktu akan dibatalkan otomatis, dan dana yang
ditahan dikembalikan ke pemesan lewat refund_funds (aman dipanggil ulang).
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from payments.services import refund_funds

from .models import Listing, Order

DEFAULT_TIMEOUT_MINUTES = 30


def accept_timeout_minutes():
    """Batas waktu (menit) sejak pesanan dibuat sampai harus mulai diantar."""
    return getattr(settings, "ORDER_ACCEPT_TIMEOUT_MINUTES", DEFAULT_TIMEOUT_MINUTES)


def expire_stale_orders(now=None):
    """Batalkan pesanan ACCEPTED yang lewat batas waktu. Return list pesanan yang dibatalkan."""
    now = now or timezone.now()
    batas = now - timedelta(minutes=accept_timeout_minutes())
    ids = list(
        Order.objects.filter(
            status=Order.Status.ACCEPTED, created_at__lt=batas
        ).values_list("pk", flat=True)
    )

    dibatalkan = []
    for pk in ids:
        with transaction.atomic():
            order = Order.objects.select_for_update().select_related("listing").get(pk=pk)
            if order.status != Order.Status.ACCEPTED:
                continue  # sudah diubah proses lain
            order.status = Order.Status.CANCELLED
            order.save(update_fields=["status", "updated_at"])
            refund_funds(order)  # dana kembali ke pemesan
            listing = order.listing
            if (
                listing.type == Listing.Type.REQUEST
                and listing.status == Listing.Status.CLOSED
            ):
                # Request yang batal dibuka lagi supaya bisa diambil orang lain.
                listing.status = Listing.Status.OPEN
                listing.save(update_fields=["status"])
            dibatalkan.append(order)
    return dibatalkan