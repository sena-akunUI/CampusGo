from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from orders.models import Listing, Order, Review

User = get_user_model()


def saldo_of(user):
    user.refresh_from_db()
    return user.saldo


class EscrowFlowTests(TestCase):
    """Alur pesanan beserta dana: Titip -> Mulai antar -> Selesai / Batalkan."""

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
            description="Slot jastip",
            fee=3000,
        )

    def titip(self):
        self.client.force_login(self.pemesan)
        self.client.post(reverse("orders:listing_take", args=[self.listing.pk]))
        return Order.objects.filter(listing=self.listing).first()

    def aksi(self, user, order, action, data=None):
        self.client.force_login(user)
        self.client.post(
            reverse("orders:order_action", args=[order.pk, action]), data or {}
        )
        order.refresh_from_db()

    def test_titip_menahan_dana_pemesan(self):
        order = self.titip()
        self.assertIsNotNone(order)
        self.assertEqual(order.status, Order.Status.ACCEPTED)
        self.assertEqual(saldo_of(self.pemesan), 7000)

    def test_saldo_kurang_pesanan_tidak_dibuat(self):
        self.pemesan.saldo = 1000
        self.pemesan.save()
        order = self.titip()
        self.assertIsNone(order)
        self.assertEqual(saldo_of(self.pemesan), 1000)

    def test_selesai_meneruskan_dana_ke_penyedia(self):
        order = self.titip()
        self.aksi(self.penyedia, order, "mulai")
        self.assertEqual(order.status, Order.Status.ON_DELIVERY)
        self.aksi(self.pemesan, order, "selesai")
        self.assertEqual(order.status, Order.Status.COMPLETED)
        self.assertEqual(saldo_of(self.penyedia), 3000)
        self.assertEqual(saldo_of(self.pemesan), 7000)

    def test_batal_mengembalikan_dana(self):
        order = self.titip()
        self.aksi(self.pemesan, order, "batal")
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(saldo_of(self.pemesan), 10000)
        self.assertEqual(saldo_of(self.penyedia), 0)


class EstimasiTibaTests(TestCase):
    """Penyedia mengisi estimasi tiba saat menekan Mulai antar."""

    def setUp(self):
        self.pemesan = User.objects.create_user(
            "pemesan", email="p@example.com", password="x", saldo=10000
        )
        self.penyedia = User.objects.create_user(
            "penyedia", email="q@example.com", password="x"
        )
        listing = Listing.objects.create(
            creator=self.penyedia,
            type=Listing.Type.JASTIP,
            origin="A",
            destination="B",
            description="Slot jastip",
            fee=3000,
        )
        self.order = Order.objects.create(
            listing=listing,
            requester=self.pemesan,
            provider=self.penyedia,
            amount=3000,
            status=Order.Status.ACCEPTED,
        )

    def mulai(self, data):
        self.client.force_login(self.penyedia)
        self.client.post(
            reverse("orders:order_action", args=[self.order.pk, "mulai"]), data
        )
        self.order.refresh_from_db()

    def test_mulai_antar_menyimpan_estimasi_dan_catatan(self):
        sebelum = timezone.now()
        self.mulai({"eta_minutes": "30", "location_note": "Kantin Teknik"})
        self.assertEqual(self.order.status, Order.Status.ON_DELIVERY)
        self.assertEqual(self.order.location_note, "Kantin Teknik")
        selisih = self.order.estimated_arrival - sebelum
        self.assertGreater(selisih, timedelta(minutes=29))
        self.assertLess(selisih, timedelta(minutes=31))

    def test_estimasi_tidak_valid_memakai_default_15_menit(self):
        sebelum = timezone.now()
        self.mulai({"eta_minutes": "9999"})
        selisih = self.order.estimated_arrival - sebelum
        self.assertGreater(selisih, timedelta(minutes=14))
        self.assertLess(selisih, timedelta(minutes=16))

    def test_terlambat_jika_lewat_estimasi(self):
        self.mulai({"eta_minutes": "10"})
        self.assertFalse(self.order.is_late)
        self.order.estimated_arrival = timezone.now() - timedelta(minutes=1)
        self.order.save()
        self.assertTrue(self.order.is_late)

    def test_pemesan_melihat_estimasi_di_my_order(self):
        self.mulai({"eta_minutes": "15", "location_note": "Depan Perpus"})
        self.client.force_login(self.pemesan)
        response = self.client.get(reverse("orders:my_orders"))
        self.assertContains(response, "Estimasi tiba")
        self.assertContains(response, "Depan Perpus")


class ReviewTests(TestCase):
    """Pemesan memberi ulasan untuk penyedia setelah pesanan selesai."""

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
            description="Slot jastip",
            fee=3000,
        )
        self.order = self.buat_order(Order.Status.COMPLETED)

    def buat_order(self, status):
        return Order.objects.create(
            listing=self.listing,
            requester=self.pemesan,
            provider=self.penyedia,
            amount=3000,
            status=status,
        )

    def ulas(self, user, order, data):
        self.client.force_login(user)
        return self.client.post(
            reverse("orders:order_review", args=[order.pk]), data
        )

    def test_pemesan_bisa_memberi_ulasan(self):
        self.ulas(self.pemesan, self.order, {"rating": "5", "comment": "Cepat!"})
        review = Review.objects.get(order=self.order)
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.comment, "Cepat!")
        self.assertEqual(review.reviewer, self.pemesan)
        self.assertEqual(review.reviewee, self.penyedia)

    def test_penyedia_tidak_boleh_mengulas(self):
        response = self.ulas(self.penyedia, self.order, {"rating": "5"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Review.objects.exists())

    def test_pesanan_belum_selesai_tidak_bisa_diulas(self):
        order = self.buat_order(Order.Status.ON_DELIVERY)
        self.ulas(self.pemesan, order, {"rating": "5"})
        self.assertFalse(Review.objects.filter(order=order).exists())

    def test_ulasan_ganda_ditolak(self):
        self.ulas(self.pemesan, self.order, {"rating": "5"})
        self.ulas(self.pemesan, self.order, {"rating": "1"})
        self.assertEqual(Review.objects.filter(order=self.order).count(), 1)
        self.assertEqual(Review.objects.get(order=self.order).rating, 5)

    def test_rating_tidak_valid_ditolak(self):
        for nilai in ("0", "6", "abc", ""):
            self.ulas(self.pemesan, self.order, {"rating": nilai})
        self.assertFalse(Review.objects.exists())

    def test_rata_rata_rating_dihitung_di_papan_jastip(self):
        kedua = self.buat_order(Order.Status.COMPLETED)
        self.ulas(self.pemesan, self.order, {"rating": "5"})
        self.ulas(self.pemesan, kedua, {"rating": "4"})
        response = self.client.get(reverse("orders:listing_list") + "?mode=JASTIP")
        listing = response.context["listings"][0]
        self.assertEqual(listing.n_reviews, 2)
        self.assertEqual(listing.avg_rating, 4.5)