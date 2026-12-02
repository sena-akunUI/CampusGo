"""Mediasi laporan masalah oleh admin: refund, teruskan ke penyedia, atau tolak laporan."""
from django.db import transaction
from django.utils import timezone

from orders.models import Order
from payments.services import refund_funds, release_funds

from .models import Dispute

REFUND = "refund"      # dana kembali ke pemesan, pesanan dibatalkan
RELEASE = "release"    # dana diteruskan ke penyedia, pesanan selesai

OPEN_STATUSES = (Dispute.Status.OPEN, Dispute.Status.IN_REVIEW)
FINISHED_ORDER = (Order.Status.COMPLETED, Order.Status.CANCELLED)

DEFAULT_DECISION = {
    REFUND: "Dana dikembalikan ke pemesan oleh admin.",
    RELEASE: "Dana diteruskan ke penyedia oleh admin.",
}
REJECT_DECISION = "Laporan ditolak oleh admin. Pesanan dilanjutkan."


@transaction.atomic
def resolve_dispute(dispute, outcome):
    """Selesaikan satu laporan. Return salah satu:
    "ok", "diproses" (laporan sudah selesai/ditolak), "tanpa_pesanan",
    "pesanan_selesai" (pesanan sudah selesai/dibatalkan).
    """
    dispute = Dispute.objects.select_for_update().get(pk=dispute.pk)
    if dispute.status not in OPEN_STATUSES:
        return "diproses"
    order = dispute.order
    if order is None:
        return "tanpa_pesanan"
    if order.status in FINISHED_ORDER:
        return "pesanan_selesai"

    if outcome == REFUND:
        refund_funds(order)
        order.status = Order.Status.CANCELLED
    else:
        release_funds(order)
        order.status = Order.Status.COMPLETED
    order.save(update_fields=["status", "updated_at"])

    dispute.status = Dispute.Status.RESOLVED
    dispute.resolved_at = timezone.now()
    if not dispute.admin_decision:
        dispute.admin_decision = DEFAULT_DECISION[outcome]
    dispute.save(update_fields=["status", "resolved_at", "admin_decision"])
    return "ok"


@transaction.atomic
def reject_dispute(dispute):
    """Tolak satu laporan. Dana tidak disentuh. Kalau pesanan masih "Bermasalah"
    dan tidak ada laporan lain yang terbuka, pesanan dibuka lagi (Dalam perjalanan)
    supaya pemesan masih bisa menekan Selesai atau Batalkan.
    Return "ok" atau "diproses" (laporan sudah selesai/ditolak).
    """
    dispute = Dispute.objects.select_for_update().get(pk=dispute.pk)
    if dispute.status not in OPEN_STATUSES:
        return "diproses"

    dispute.status = Dispute.Status.REJECTED
    dispute.resolved_at = timezone.now()
    if not dispute.admin_decision:
        dispute.admin_decision = REJECT_DECISION
    dispute.save(update_fields=["status", "resolved_at", "admin_decision"])

    order = dispute.order
    if order is not None and order.status == Order.Status.DISPUTED:
        masih_terbuka = (
            Dispute.objects.filter(order=order, status__in=OPEN_STATUSES)
            .exclude(pk=dispute.pk)
            .exists()
        )
        if not masih_terbuka:
            order.status = Order.Status.ON_DELIVERY
            order.save(update_fields=["status", "updated_at"])
    return "ok"