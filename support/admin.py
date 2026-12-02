from collections import Counter

from django.contrib import admin, messages
from django.utils import timezone

from .models import Dispute
from .services import REFUND, RELEASE, reject_dispute, resolve_dispute

SKIP_LABELS = {
    "diproses": "laporan sudah diproses",
    "tanpa_pesanan": "tanpa pesanan terkait",
    "pesanan_selesai": "pesanannya sudah selesai/dibatalkan",
}


def _lapor_hasil(modeladmin, request, hasil, kata_kerja):
    ok = hasil.pop("ok", 0)
    text = f"{ok} laporan {kata_kerja}."
    if hasil:
        text += " Dilewati: " + ", ".join(
            f"{n} {SKIP_LABELS[kode]}" for kode, n in hasil.items()
        ) + "."
    modeladmin.message_user(
        request, text, messages.SUCCESS if ok else messages.WARNING
    )


def _mediasi(modeladmin, request, queryset, outcome):
    hasil = Counter(resolve_dispute(d, outcome) for d in queryset)
    _lapor_hasil(modeladmin, request, hasil, "diselesaikan")


@admin.action(description="Tandai sedang ditinjau")
def mark_in_review(modeladmin, request, queryset):
    queryset.filter(status=Dispute.Status.OPEN).update(
        status=Dispute.Status.IN_REVIEW
    )


@admin.action(description="Tandai selesai")
def mark_resolved(modeladmin, request, queryset):
    queryset.filter(
        status__in=[Dispute.Status.OPEN, Dispute.Status.IN_REVIEW]
    ).update(status=Dispute.Status.RESOLVED, resolved_at=timezone.now())


@admin.action(description="Tolak laporan (pesanan dilanjutkan)")
def mark_rejected(modeladmin, request, queryset):
    hasil = Counter(reject_dispute(d) for d in queryset)
    _lapor_hasil(modeladmin, request, hasil, "ditolak")


@admin.action(description="Refund: kembalikan dana ke pemesan & batalkan pesanan")
def refund_ke_pemesan(modeladmin, request, queryset):
    _mediasi(modeladmin, request, queryset, REFUND)


@admin.action(description="Teruskan dana ke penyedia & selesaikan pesanan")
def teruskan_ke_penyedia(modeladmin, request, queryset):
    _mediasi(modeladmin, request, queryset, RELEASE)


@admin.register(Dispute)
class DisputeAdmin(admin.ModelAdmin):
    list_display = ("id", "reporter", "order", "category", "status", "created_at")
    list_filter = ("status", "category")
    search_fields = ("reporter__username", "reason")
    actions = [
        mark_in_review,
        refund_ke_pemesan,
        teruskan_ke_penyedia,
        mark_resolved,
        mark_rejected,
    ]

    def get_readonly_fields(self, request, obj=None):
        # Saat membuka laporan yang sudah ada, isi laporan tidak boleh diubah admin.
        if obj:
            return (
                "reporter",
                "order",
                "category",
                "reason",
                "created_at",
                "resolved_at",
            )
        return ("created_at",)

    def save_model(self, request, obj, form, change):
        # Kalau admin mengubah status ke selesai/ditolak lewat form, isi waktunya otomatis.
        final = (Dispute.Status.RESOLVED, Dispute.Status.REJECTED)
        if obj.status in final and obj.resolved_at is None:
            obj.resolved_at = timezone.now()
        super().save_model(request, obj, form, change)