# CampusGo

Aplikasi web **jastip dan titip-beli di lingkungan kampus**, dibuat untuk tugas kelompok mata kuliah Dasar-Dasar Pemrograman (DDP1) Fasilkom UI, **Kelompok 17**. Mahasiswa bisa memasang permintaan ("tolong belikan / ambilkan") atau membuka slot jastip ("aku lewat sini, boleh titip"), lalu pesanan dipantau sampai selesai. Upah pesanan ditahan lewat sistem escrow, dan jika ada masalah, admin bisa menengahi.

Dibangun dengan **Django 5.2**, database SQLite untuk pengembangan, dan Tailwind CSS (via CDN) untuk tampilan.

## Link

- Repositori: https://github.com/sena-akunUI/CampusGo

## Fitur

| Fitur | Keterangan | Status |
|---|---|---|
| Akun | Daftar, login, logout, profil (fakultas, nomor HP, saldo) | Selesai |
| Papan (beranda) | Dua mode: **Request** (cari yang mau membelikan) dan **Jastip** (buka slot titipan), dengan pencarian lokasi asal/tujuan | Selesai |
| Buat postingan | Pengguna membuat request atau slot jastip beserta upah (minimal Rp1) | Selesai |
| Ambil / Titip | Mengambil request atau menitip pada slot jastip, otomatis membuat pesanan | Selesai |
| My Order | Daftar pesanan berjalan dan riwayat, dengan aksi **Mulai antar**, **Selesai**, dan **Batalkan** | Selesai |
| Estimasi tiba | Saat **Mulai antar**, penyedia memilih estimasi (5 sampai 60 menit) dan boleh mengisi posisi saat ini. Pemesan melihat jam estimasi, dan label **Terlambat** muncul jika lewat | Selesai |
| Top-up saldo | Pengguna mengunggah bukti transfer, admin memverifikasi manual lalu menyetujui | Selesai |
| Escrow (dana ditahan) | Saldo pemesan ditahan saat pesanan dibuat, diteruskan ke penyedia saat selesai, dikembalikan saat dibatalkan | Selesai |
| Lapor masalah | Pengguna melaporkan masalah pada pesanan, pesanan ditandai "Bermasalah" | Selesai |
| Mediasi admin | Admin menyelesaikan laporan dengan **refund** ke pemesan, **meneruskan dana** ke penyedia, atau **menolak laporan** | Selesai |
| Panel admin | Mengelola pengguna, postingan, pesanan, top-up, transaksi, dan laporan | Selesai |

## Alur dana (escrow)

1. **Top-up**: pengguna mengajukan top-up dengan bukti transfer. Admin menyetujuinya di panel admin, lalu saldo bertambah dan tercatat sebagai transaksi `TOPUP`.
2. **Tahan**: saat pesanan dibuat (Ambil / Titip), saldo pemesan dikurangi sebesar upah dan tercatat `HOLD`. Jika saldo kurang, pesanan tidak dibuat.
3. **Teruskan**: saat pemesan menekan **Selesai**, dana masuk ke saldo penyedia (`RELEASE`).
4. **Kembalikan**: jika pesanan dibatalkan, dana kembali ke pemesan (`REFUND`).
5. **Mediasi**: pada pesanan bermasalah, admin memilih refund ke pemesan, meneruskan dana ke penyedia, atau menolak laporan. Jika laporan ditolak, dana tetap ditahan dan pesanan dibuka lagi (kembali **Dalam perjalanan**) supaya pemesan masih bisa menekan **Selesai**.

Setiap pesanan hanya bisa ditahan, diteruskan, atau dikembalikan satu kali, jadi dana tidak bisa terhitung ganda. Logikanya ada di `payments/services.py` dan `support/services.py`.

## Teknologi

- Python 3 dan Django 5.2
- SQLite (pengembangan), PostgreSQL siap dipakai lewat `psycopg2-binary`
- Pillow (unggah gambar bukti transfer)
- Tailwind CSS v4 via CDN dan font Plus Jakarta Sans
- Gunicorn dan WhiteNoise

## Struktur proyek

```
CampusGo/          pengaturan proyek (settings, urls utama)
templates/         base.html dan komponen bersama (navbar, field form)
users/             akun: model User kustom, login, daftar, profil, data demo
orders/            papan, postingan (Listing), pesanan (Order), My Order
payments/          top-up saldo, transaksi, dan logika escrow (services.py)
support/           laporan masalah (Dispute) dan mediasi admin (services.py)
manage.py
requirements.txt
```

## Cara menjalankan di komputer sendiri (Windows)

1. Clone repositori dan masuk ke foldernya:
   ```
   git clone https://github.com/sena-akunUI/CampusGo.git
   cd CampusGo
   ```
2. Buat dan aktifkan virtual environment:
   ```
   python -m venv venv
   venv\Scripts\activate
   ```
3. Pasang dependensi:
   ```
   python -m pip install -r requirements.txt
   ```
4. Siapkan database:
   ```
   python manage.py migrate
   ```
5. (Opsional) Isi data demo:
   ```
   python manage.py seed_demo
   ```
6. Jalankan server:
   ```
   python manage.py runserver
   ```
7. Buka http://127.0.0.1:8000/ di browser.

### Akun demo

Setelah `seed_demo`, semua akun memakai password `campusgo123`:

| Username | Peran |
|---|---|
| `andi`, `budi`, `citra` | Pengguna biasa |
| `admin` | Admin (akses ke `/admin/`) |

Untuk membuat admin sendiri: `python manage.py createsuperuser`.

## Halaman utama

| Alamat | Fungsi |
|---|---|
| `/orders/` | Papan: lihat dan ambil postingan |
| `/orders/baru/` | Buat postingan |
| `/orders/saya/` | My Order |
| `/payments/topup/` | Ajukan top-up saldo |
| `/payments/topup/riwayat/` | Riwayat top-up |
| `/support/` | Daftar laporan saya |
| `/support/baru/` | Lapor masalah |
| `/akun/masuk/` | Login |
| `/admin/` | Panel admin (setujui top-up, mediasi laporan) |

## Alur pesanan

1. Pembuat memasang postingan (Request atau Jastip).
2. Orang lain menekan **Ambil** (Request) atau **Titip** (Jastip), maka pesanan dibuat berstatus **Diterima** dan dana pemesan ditahan.
3. Penyedia memilih estimasi tiba, lalu menekan **Mulai antar**, status menjadi **Dalam perjalanan**.
4. Pemesan menekan **Selesai**, status menjadi **Selesai** dan dana diteruskan ke penyedia.
5. Pesanan yang belum berjalan bisa **Dibatalkan** dan dananya dikembalikan. Jika ada masalah, pengguna menekan **Laporkan masalah** dan admin memprosesnya.

## Menjalankan tes

```
python manage.py test
```

Tes mencakup akun, escrow dan top-up, alur pesanan, estimasi tiba, serta mediasi admin.

## Pembagian tugas (Kelompok 17)

| Anggota | Bagian |
|---|---|
| Sena | App `users`, template dasar, login |
| Tito | App `payments`: model top-up dan transaksi, halaman top-up |
| Zaki | App `orders` (rancangan awal) |
| Kezia | App `support` dan Django Admin, escrow dan mediasi, app `orders`, estimasi tiba, tampilan dan QA, README |

## Catatan pengembangan

- Satu fitur satu branch, lalu Pull Request ke `main`. Jangan push langsung ke `main`.
- Jalankan `git pull origin main` dan `python manage.py migrate` sebelum mulai bekerja.
- `db.sqlite3` dan folder `media/` tidak ikut di Git.