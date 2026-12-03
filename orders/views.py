from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from payments.services import InsufficientBalance, hold_funds, refund_funds, release_funds

from .forms import ListingForm
from .models import Listing, Order, Review
from .services import accept_timeout_minutes, expire_stale_orders

# Status yang dianggap "masih berjalan"; sisanya masuk riwayat.
ONGOING = [
    Order.Status.PENDING,
    Order.Status.ACCEPTED,
    Order.Status.ON_DELIVERY,
    Order.Status.DISPUTED,
]

# Pilihan estimasi tiba (menit) saat penyedia menekan "Mulai antar".
ETA_CHOICES = [5, 10, 15, 30, 45, 60]
DEFAULT_ETA = 15


def listing_list(request):
    """Papan utama: dua mode (Request / Jastip) dengan pencarian lokasi."""
    expire_stale_orders()  # bersihkan pesanan yang lewat batas waktu
    mode = request.GET.get("mode", Listing.Type.REQUEST)
    if mode not in Listing.Type.values:
        mode = Listing.Type.REQUEST
    q = request.GET.get("q", "").strip()

    listings = (
        Listing.objects.filter(type=mode, status=Listing.Status.OPEN)
        .select_related("creator")
        .annotate(
            avg_rating=Avg("creator__reviews_received__rating"),
            n_reviews=Count("creator__reviews_received"),
        )
    )
    if q:
        listings = listings.filter(
            Q(origin__icontains=q) | Q(destination__icontains=q)
        )
    listings = listings.order_by("-created_at")

    context = {
        "listings": listings,
        "mode": mode,
        "q": q,
        "modes": Listing.Type.choices,
    }
    return render(request, "orders/listing_list.html", context)


@login_required
def listing_create(request):
    if request.method == "POST":
        form = ListingForm(request.POST)
        if form.is_valid():
            listing = form.save(commit=False)
            listing.creator = request.user
            listing.save()
            messages.success(request, "Postingan berhasil dibuat.")
            return redirect("orders:listing_list")
    else:
        form = ListingForm(initial={"type": request.GET.get("mode")})
    return render(request, "orders/listing_form.html", {"form": form})


@login_required
@require_POST
def listing_take(request, pk):
    """Ambil postingan Request, atau titip pada slot Jastip -> buat Order + tahan dana."""
    listing = get_object_or_404(Listing, pk=pk, status=Listing.Status.OPEN)
    if listing.creator == request.user:
        messages.error(request, "Kamu tidak bisa mengambil postinganmu sendiri.")
        return redirect("orders:listing_list")

    if listing.type == Listing.Type.REQUEST:
        # Pembuat postingan = pemesan; yang mengambil = penyedia jasa.
        requester, provider = listing.creator, request.user
    else:
        # Pembuat postingan = penyedia (jastip); yang menitip = pemesan.
        requester, provider = request.user, listing.creator

    try:
        with transaction.atomic():
            order = Order.objects.create(
                listing=listing,
                requester=requester,
                provider=provider,
                amount=listing.fee,
                status=Order.Status.ACCEPTED,
            )
            hold_funds(order)  # escrow: saldo pemesan ditahan
    except InsufficientBalance:
        if requester == request.user:
            text = "Saldo kamu tidak cukup untuk menahan upah. Top-up dulu di menu Top-up saldo."
        else:
            text = "Pemesan belum punya saldo yang cukup untuk postingan ini."
        messages.error(request, text)
        return redirect("orders:listing_list")

    # Request cuma bisa diambil satu orang; slot Jastip tetap terbuka.
    if listing.type == Listing.Type.REQUEST:
        listing.status = Listing.Status.CLOSED
        listing.save(update_fields=["status"])

    messages.success(request, "Pesanan dibuat dan dana ditahan. Pantau di My Order.")
    return redirect("orders:my_orders")


def _baca_eta(request):
    """Ambil estimasi (menit) dari form; nilai di luar pilihan jadi default."""
    try:
        menit = int(request.POST.get("eta_minutes", DEFAULT_ETA))
    except (TypeError, ValueError):
        menit = DEFAULT_ETA
    if menit not in ETA_CHOICES:
        menit = DEFAULT_ETA
    return menit


@login_required
@require_POST
def order_action(request, pk, action):
    """Ubah status pesanan: mulai antar / selesai / batal."""
    order = get_object_or_404(Order, pk=pk)
    user = request.user
    if user not in (order.requester, order.provider):
        raise PermissionDenied

    with transaction.atomic():
        if (
            action == "mulai"
            and user == order.provider
            and order.status == Order.Status.ACCEPTED
        ):
            menit = _baca_eta(request)
            order.status = Order.Status.ON_DELIVERY
            order.estimated_arrival = timezone.now() + timedelta(minutes=menit)
            order.location_note = request.POST.get("location_note", "").strip()[:100]
            text = f"Pesanan dalam perjalanan. Estimasi tiba {menit} menit lagi."
        elif (
            action == "selesai"
            and user == order.requester
            and order.status == Order.Status.ON_DELIVERY
        ):
            order.status = Order.Status.COMPLETED
            release_funds(order)  # escrow: dana diteruskan ke penyedia
            text = "Pesanan selesai. Dana diteruskan ke penyedia."
        elif action == "batal" and order.status in (
            Order.Status.PENDING,
            Order.Status.ACCEPTED,
        ):
            order.status = Order.Status.CANCELLED
            refund_funds(order)  # escrow: dana kembali ke pemesan
            text = "Pesanan dibatalkan. Dana dikembalikan ke pemesan."
        else:
            messages.error(request, "Aksi tidak bisa dilakukan untuk pesanan ini.")
            return redirect("orders:my_orders")

        order.save()

    messages.success(request, text)
    return redirect("orders:my_orders")


@login_required
@require_POST
def order_review(request, pk):
    """Pemesan memberi ulasan (1-5 bintang) untuk penyedia setelah pesanan selesai."""
    order = get_object_or_404(Order, pk=pk)
    if request.user != order.requester:
        raise PermissionDenied

    if order.status != Order.Status.COMPLETED:
        messages.error(request, "Ulasan hanya bisa diberikan setelah pesanan selesai.")
        return redirect("orders:my_orders")

    try:
        rating = int(request.POST.get("rating", ""))
    except (TypeError, ValueError):
        rating = 0
    if not 1 <= rating <= 5:
        messages.error(request, "Pilih rating 1 sampai 5 bintang.")
        return redirect("orders:my_orders")

    comment = request.POST.get("comment", "").strip()[:200]
    try:
        with transaction.atomic():
            Review.objects.create(
                order=order,
                reviewer=request.user,
                reviewee=order.provider,
                rating=rating,
                comment=comment,
            )
    except IntegrityError:
        messages.error(request, "Kamu sudah memberi ulasan untuk pesanan ini.")
        return redirect("orders:my_orders")

    messages.success(request, "Terima kasih, ulasanmu tersimpan.")
    return redirect("orders:my_orders")


@login_required
def my_orders(request):
    for order in expire_stale_orders():
        if request.user in (order.requester, order.provider):
            messages.warning(
                request,
                f"Pesanan #{order.pk} dibatalkan otomatis karena belum diantar "
                f"dalam {accept_timeout_minutes()} menit. Dana dikembalikan ke pemesan.",
            )
    orders = (
        Order.objects.filter(
            Q(requester=request.user) | Q(provider=request.user)
        )
        .select_related("listing", "requester", "provider", "review")
        .order_by("-created_at")
    )
    sections = [
        ("Pesanan berjalan", orders.filter(status__in=ONGOING)),
        ("Riwayat", orders.exclude(status__in=ONGOING)),
    ]
    return render(
        request,
        "orders/my_orders.html",
        {
            "sections": sections,
            "eta_choices": ETA_CHOICES,
            "default_eta": DEFAULT_ETA,
            "rating_choices": [5, 4, 3, 2, 1],
        },
    )