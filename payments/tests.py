from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from orders.models import Listing, Order
from payments.models import TopUpRequest, Transaction
from payments.services import (
    InsufficientBalance,
    approve_topup,
    hold_funds,
    refund_funds,
    reject_topup,
    release_funds,
)

User = get_user_model()


def saldo_of(user):
    user.refresh_from_db()
    return user.saldo


class EscrowTests(TestCase):
    def setUp(self):
        self.pemesan = User.objects.create_user(
            "pemesan", email="p@example.com", password="x", saldo=10000
        )
        self.penyedia = User.objects.create_user(
            "penyedia", email="q@example.com", password="x"
        )
        listing = Listing.objects.create(
            creator=self.pemesan,
            type=Listing.Type.REQUEST,
            origin="A",
            destination="B",
            description="Tes",
            fee=3000,
        )
        self.order = Order.objects.create(
            listing=listing,
            requester=self.pemesan,
            provider=self.penyedia,
            amount=3000,
            status=Order.Status.ACCEPTED,
        )

    def test_hold_mengurangi_saldo_pemesan(self):
        self.assertTrue(hold_funds(self.order))
        self.assertEqual(saldo_of(self.pemesan), 7000)
        self.assertTrue(
            Transaction.objects.filter(
                order=self.order, type=Transaction.Type.HOLD, amount=3000
            ).exists()
        )

    def test_hold_dua_kali_tidak_menahan_ulang(self):
        hold_funds(self.order)
        self.assertFalse(hold_funds(self.order))
        self.assertEqual(saldo_of(self.pemesan), 7000)

    def test_hold_gagal_jika_saldo_kurang(self):
        self.pemesan.saldo = 1000
        self.pemesan.save()
        with self.assertRaises(InsufficientBalance):
            hold_funds(self.order)
        self.assertEqual(saldo_of(self.pemesan), 1000)
        self.assertFalse(Transaction.objects.filter(order=self.order).exists())

    def test_release_menambah_saldo_penyedia(self):
        hold_funds(self.order)
        self.assertTrue(release_funds(self.order))
        self.assertEqual(saldo_of(self.penyedia), 3000)
        self.assertEqual(saldo_of(self.pemesan), 7000)

    def test_release_tanpa_hold_tidak_terjadi_apa_apa(self):
        self.assertFalse(release_funds(self.order))
        self.assertEqual(saldo_of(self.penyedia), 0)

    def test_refund_mengembalikan_saldo_pemesan(self):
        hold_funds(self.order)
        self.assertTrue(refund_funds(self.order))
        self.assertEqual(saldo_of(self.pemesan), 10000)

    def test_release_setelah_refund_tidak_terjadi(self):
        hold_funds(self.order)
        refund_funds(self.order)
        self.assertFalse(release_funds(self.order))
        self.assertFalse(refund_funds(self.order))
        self.assertEqual(saldo_of(self.penyedia), 0)
        self.assertEqual(saldo_of(self.pemesan), 10000)


class TopUpTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "andi", email="a@example.com", password="x", saldo=5000
        )
        self.topup = TopUpRequest.objects.create(
            user=self.user, amount=50000, proof_image="topup_proofs/bukti.png"
        )

    def test_approve_topup_menambah_saldo(self):
        self.assertTrue(approve_topup(self.topup))
        self.assertEqual(saldo_of(self.user), 55000)
        self.topup.refresh_from_db()
        self.assertEqual(self.topup.status, TopUpRequest.Status.APPROVED)
        self.assertTrue(
            Transaction.objects.filter(
                user=self.user, type=Transaction.Type.TOPUP, amount=50000
            ).exists()
        )

    def test_approve_topup_dua_kali_tidak_dobel(self):
        approve_topup(self.topup)
        self.assertFalse(approve_topup(self.topup))
        self.assertEqual(saldo_of(self.user), 55000)

    def test_reject_topup_tidak_mengubah_saldo(self):
        self.assertTrue(reject_topup(self.topup))
        self.assertEqual(saldo_of(self.user), 5000)
        self.topup.refresh_from_db()
        self.assertEqual(self.topup.status, TopUpRequest.Status.REJECTED)


class MutasiSaldoTests(TestCase):
    """Halaman mutasi saldo: hanya menampilkan transaksi milik sendiri."""

    def setUp(self):
        self.andi = User.objects.create_user(
            "andi", email="a@example.com", password="x", saldo=5000
        )
        self.budi = User.objects.create_user(
            "budi", email="b@example.com", password="x", saldo=9000
        )
        Transaction.objects.create(
            user=self.andi, type=Transaction.Type.TOPUP, amount=50000
        )
        Transaction.objects.create(
            user=self.budi, type=Transaction.Type.TOPUP, amount=77000
        )
        self.url = reverse("payments:transaction_history")

    def test_harus_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/akun/masuk/", response["Location"])

    def test_hanya_menampilkan_transaksi_milik_sendiri(self):
        self.client.force_login(self.andi)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "50.000")
        self.assertNotContains(response, "77.000")

    def test_menampilkan_pesanan_terkait_transaksi_hold(self):
        listing = Listing.objects.create(
            creator=self.budi,
            type=Listing.Type.REQUEST,
            origin="A",
            destination="B",
            description="Tes",
            fee=3000,
        )
        order = Order.objects.create(
            listing=listing,
            requester=self.andi,
            provider=self.budi,
            amount=3000,
            status=Order.Status.ACCEPTED,
        )
        hold_funds(order)
        self.client.force_login(self.andi)
        response = self.client.get(self.url)
        self.assertContains(response, f"Pesanan #{order.pk}")
        self.assertContains(response, "Dana ditahan")