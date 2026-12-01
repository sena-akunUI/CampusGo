from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from orders.models import Listing, Order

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

    def aksi(self, user, order, action):
        self.client.force_login(user)
        self.client.post(reverse("orders:order_action", args=[order.pk, action]))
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