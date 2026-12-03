from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from orders.models import Listing, Order
from orders.services import expire_stale_orders

User = get_user_model()


def saldo_of(user):
    user.refresh_from_db()
    return user.saldo


@override_settings(ORDER_ACCEPT_TIMEOUT_MINUTES=30)
class PembatalanOtomatisTests(TestCase):
    def setUp(self):
        self.pemesan = User.objects.create_user(
            "pemesan", email="p@example.com", password="x", saldo=10000
        )
        self.penyedia = User.objects.create_user(
            "penyedia", email="q@example.com", password="x"
        )
        self.listing = Listing.objects.create(
            creator=self.penyedia,
            type=Listing.Type.JASTIP,
            origin="A",
            destination="B",
            description="Slot",
            fee=3000,
        )
        self.client.force_login(self.pemesan)
        self.client.post(reverse("orders:listing_take", args=[self.listing.pk]))
        self.order = Order.objects.get(listing=self.listing)

    def buat_basi(self, menit=31):
        Order.objects.filter(pk=self.order.pk).update(
            created_at=timezone.now() - timedelta(minutes=menit)
        )

    def test_pesanan_baru_tidak_dibatalkan(self):
        self.assertEqual(expire_stale_orders(), [])
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.ACCEPTED)
        self.assertEqual(saldo_of(self.pemesan), 7000)

    def test_pesanan_lewat_batas_dibatalkan_dan_dana_kembali(self):
        self.buat_basi()
        hasil = expire_stale_orders()
        self.assertEqual(len(hasil), 1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)
        self.assertEqual(saldo_of(self.pemesan), 10000)

    def test_dipanggil_dua_kali_tidak_refund_dobel(self):
        self.buat_basi()
        expire_stale_orders()
        self.assertEqual(expire_stale_orders(), [])
        self.assertEqual(saldo_of(self.pemesan), 10000)

    def test_pesanan_sudah_diantar_tidak_dibatalkan(self):
        self.buat_basi()
        Order.objects.filter(pk=self.order.pk).update(status=Order.Status.ON_DELIVERY)
        self.assertEqual(expire_stale_orders(), [])
        self.assertEqual(saldo_of(self.pemesan), 7000)

    def test_request_dibuka_lagi_setelah_batal_otomatis(self):
        req = Listing.objects.create(
            creator=self.pemesan,
            type=Listing.Type.REQUEST,
            origin="C",
            destination="D",
            description="Titip",
            fee=2000,
        )
        self.client.force_login(self.penyedia)
        self.client.post(reverse("orders:listing_take", args=[req.pk]))
        order = Order.objects.get(listing=req)
        Order.objects.filter(pk=order.pk).update(
            created_at=timezone.now() - timedelta(minutes=45)
        )
        expire_stale_orders()
        req.refresh_from_db()
        self.assertEqual(req.status, Listing.Status.OPEN)

    def test_halaman_my_orders_memicu_pembatalan(self):
        self.buat_basi()
        self.client.force_login(self.pemesan)
        resp = self.client.get(reverse("orders:my_orders"))
        self.assertContains(resp, "dibatalkan otomatis")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)

    def test_management_command(self):
        self.buat_basi()
        call_command("expire_orders")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)