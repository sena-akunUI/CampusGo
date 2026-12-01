"""Logika escrow (dana ditahan) dan persetujuan top-up.

Alur dana untuk satu pesanan:
    hold_funds    -> saldo pemesan dikurangi, dana "ditahan" (tercatat HOLD)
    release_funds -> pesanan selesai, dana masuk ke saldo penyedia (RELEASE)
    refund_funds  -> pesanan batal / dimediasi, dana kembali ke pemesan (REFUND)

Setiap fungsi aman dipanggil dua kali: dana tidak akan tahan/diteruskan/
dikembalikan dobel untuk pesanan yang sama.
"""
from django.contrib.auth import get_user_model
from django.db import transaction

from .models import TopUpRequest, Transaction


class InsufficientBalance(Exception):
    """Saldo pemesan tidak cukup untuk menahan dana pesanan."""


def _amount(order):
    return int(order.amount)


def _types(order):
    """Jenis transaksi escrow yang sudah tercatat untuk pesanan ini."""
    return set(order.transactions.values_list("type", flat=True))


def _lock_user(user_id):
    return get_user_model().objects.select_for_update().get(pk=user_id)


@transaction.atomic
def hold_funds(order):
    """Tahan dana pemesan. Return True kalau berhasil, False kalau sudah pernah."""
    if Transaction.Type.HOLD in _types(order):
        return False
    requester = _lock_user(order.requester_id)
    amount = _amount(order)
    if requester.saldo < amount:
        raise InsufficientBalance
    requester.saldo -= amount
    requester.save(update_fields=["saldo"])
    Transaction.objects.create(
        user=requester, order=order, type=Transaction.Type.HOLD, amount=amount
    )
    return True


def _settle(order, kind, user_id):
    types = _types(order)
    if Transaction.Type.HOLD not in types:
        return False
    if Transaction.Type.RELEASE in types or Transaction.Type.REFUND in types:
        return False
    user = _lock_user(user_id)
    amount = _amount(order)
    user.saldo += amount
    user.save(update_fields=["saldo"])
    Transaction.objects.create(user=user, order=order, type=kind, amount=amount)
    return True


@transaction.atomic
def release_funds(order):
    """Teruskan dana ke penyedia. False kalau tidak ada dana ditahan / sudah diproses."""
    return _settle(order, Transaction.Type.RELEASE, order.provider_id)


@transaction.atomic
def refund_funds(order):
    """Kembalikan dana ke pemesan. False kalau tidak ada dana ditahan / sudah diproses."""
    return _settle(order, Transaction.Type.REFUND, order.requester_id)


@transaction.atomic
def approve_topup(topup):
    """Setujui top-up: saldo bertambah dan transaksi tercatat. False kalau sudah diproses."""
    topup = TopUpRequest.objects.select_for_update().get(pk=topup.pk)
    if topup.status != TopUpRequest.Status.PENDING:
        return False
    user = _lock_user(topup.user_id)
    user.saldo += topup.amount
    user.save(update_fields=["saldo"])
    topup.status = TopUpRequest.Status.APPROVED
    topup.save(update_fields=["status"])
    Transaction.objects.create(
        user=user, type=Transaction.Type.TOPUP, amount=topup.amount
    )
    return True


@transaction.atomic
def reject_topup(topup):
    """Tolak top-up. False kalau sudah diproses."""
    topup = TopUpRequest.objects.select_for_update().get(pk=topup.pk)
    if topup.status != TopUpRequest.Status.PENDING:
        return False
    topup.status = TopUpRequest.Status.REJECTED
    topup.save(update_fields=["status"])
    return True