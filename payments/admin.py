from django.contrib import admin, messages

from .models import TopUpRequest, Transaction
from .services import approve_topup, reject_topup


@admin.register(TopUpRequest)
class TopUpRequestAdmin(admin.ModelAdmin):
    list_display = ("user", "amount", "status", "created_at")
    list_filter = ("status",)
    # Status hanya boleh diubah lewat aksi di bawah, supaya saldo tidak lupa ditambah.
    readonly_fields = ("status",)
    actions = ["setujui_topup", "tolak_topup"]

    @admin.action(description="Setujui top-up terpilih (saldo pengguna bertambah)")
    def setujui_topup(self, request, queryset):
        total = queryset.count()
        done = sum(1 for topup in queryset if approve_topup(topup))
        self.message_user(
            request,
            f"{done} top-up disetujui, {total - done} dilewati (sudah diproses).",
            messages.SUCCESS,
        )

    @admin.action(description="Tolak top-up terpilih")
    def tolak_topup(self, request, queryset):
        total = queryset.count()
        done = sum(1 for topup in queryset if reject_topup(topup))
        self.message_user(
            request,
            f"{done} top-up ditolak, {total - done} dilewati (sudah diproses).",
            messages.SUCCESS,
        )


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ("user", "type", "amount", "order", "created_at")
    list_filter = ("type",)