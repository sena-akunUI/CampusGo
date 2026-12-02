from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from orders.models import Listing, Order
from payments.services import hold_funds
from support.models import Dispute
from support.services import REFUND, RELEASE, reject_dispute, resolve_dispute

User = get_user_model()


def saldo_of(user):
    user.refresh_from_db()
    return user.saldo


class MediasiTests(TestCase):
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
        hold_funds(self.order)
        self.order.status = Order.Status.DISPUTED
        self.order.save()
        self.dispute = Dispute.objects.create(
            reporter=self.pemesan,
            order=self.order,
            category=Dispute.Category.WRONG_ITEM,
            reason="Barang tidak sesuai",
        )

    def test_refund_mengembalikan_dana_dan_membatalkan_pesanan(self):
        self.assertEqual(resolve_dispute(self.dispute, REFUND), "ok")
        self.assertEqual(saldo_of(self.pemesan), 10000)
        self.assertEqual(saldo_of(self.penyedia), 0)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.status, Dispute.Status.RESOLVED)
        self.assertIsNotNone(self.dispute.resolved_at)
        self.assertTrue(self.dispute.admin_decision)

    def test_release_meneruskan_dana_dan_menyelesaikan_pesanan(self):
        self.assertEqual(resolve_dispute(self.dispute, RELEASE), "ok")
        self.assertEqual(saldo_of(self.penyedia), 3000)
        self.assertEqual(saldo_of(self.pemesan), 7000)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.COMPLETED)

    def test_laporan_yang_sudah_selesai_tidak_diproses_lagi(self):
        resolve_dispute(self.dispute, REFUND)
        self.assertEqual(resolve_dispute(self.dispute, RELEASE), "diproses")
        self.assertEqual(saldo_of(self.penyedia), 0)
        self.assertEqual(saldo_of(self.pemesan), 10000)

    def test_laporan_tanpa_pesanan(self):
        tanpa = Dispute.objects.create(
            reporter=self.pemesan,
            category=Dispute.Category.OTHER,
            reason="Umum",
        )
        self.assertEqual(resolve_dispute(tanpa, REFUND), "tanpa_pesanan")

    def test_pesanan_yang_sudah_selesai_ditolak(self):
        self.order.status = Order.Status.COMPLETED
        self.order.save()
        self.assertEqual(resolve_dispute(self.dispute, REFUND), "pesanan_selesai")
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.status, Dispute.Status.OPEN)

    def test_aksi_admin_refund(self):
        admin_user = User.objects.create_superuser(
            "admin", email="admin@example.com", password="x"
        )
        self.client.force_login(admin_user)
        self.client.post(
            reverse("admin:support_dispute_changelist"),
            {"action": "refund_ke_pemesan", "_selected_action": [self.dispute.pk]},
            follow=True,
        )
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.status, Dispute.Status.RESOLVED)
        self.assertEqual(saldo_of(self.pemesan), 10000)

    def test_tolak_laporan_membuka_lagi_pesanan_dan_dana_tetap_ditahan(self):
        self.assertEqual(reject_dispute(self.dispute), "ok")
        self.dispute.refresh_from_db()
        self.assertEqual(self.dispute.status, Dispute.Status.REJECTED)
        self.assertIsNotNone(self.dispute.resolved_at)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.ON_DELIVERY)
        # dana tidak disentuh: 10000 - 3000 yang ditahan
        self.assertEqual(saldo_of(self.pemesan), 7000)
        self.assertEqual(saldo_of(self.penyedia), 0)

    def test_tolak_laporan_yang_sudah_diproses_dilewati(self):
        reject_dispute(self.dispute)
        self.assertEqual(reject_dispute(self.dispute), "diproses")

    def test_tolak_satu_laporan_tidak_membuka_pesanan_jika_masih_ada_laporan_lain(self):
        Dispute.objects.create(
            reporter=self.penyedia,
            order=self.order,
            category=Dispute.Category.OTHER,
            reason="Laporan kedua",
        )
        reject_dispute(self.dispute)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DISPUTED)