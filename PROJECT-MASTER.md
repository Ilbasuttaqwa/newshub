# PROJECT MASTER — Flask-News-App

> **Untuk Copilot:** baca seluruh file ini di awal setiap sesi. File ini adalah sumber kebenaran untuk aturan, arsitektur, roadmap, dan status progres proyek.
> **Untuk pemilik proyek:** simpan sebagai `.github/copilot-instructions.md` (ganti nama) agar terbaca otomatis. Jika tetap di root, sebutkan `#file:PROJECT-MASTER.md` di chat.

---

## 0. Cara Memakai File Ini

1. Matikan **Allow all / Autopilot** di Copilot Chat agar setiap perintah terminal dan perubahan file bisa ditinjau.
2. Buat branch kerja: `git checkout -b feat/finalize`.
3. Di Copilot Chat (mode Agent) ketik:
   > Baca `PROJECT-MASTER.md`. Mulai dari Fase 0 dan Fase 1. Berhenti di akhir tiap fase dan tunggu persetujuan saya. Perbarui bagian **Tracker Progres** (bagian 16) setelah tiap fase.
4. Setelah tiap fase selesai dan Anda setuju, lanjut: "Lanjut ke Fase N".

---

## 1. Gambaran Proyek

Website portal berita berbahasa Indonesia berbasis **Python Flask**, dengan halaman publik (pembaca) dan, bila dipilih, panel admin/redaksi. Prioritas berurutan: **stabil → aman → legal → cepat → SEO-friendly → mudah dirawat**.

**Target deploy:** Vercel (serverless) **dan** Railway (server persisten). Kode harus portabel untuk keduanya; rancang untuk batasan paling ketat (Vercel).

**Kondisi awal yang diketahui (verifikasi sendiri dengan membaca kode):**
- Struktur datar: `app/__init__.py`, `config.py`, `models.py`, `request.py`, `views.py`, `detik_scraper.py`, folder `templates/`, `static/assets/`, `tests/`.
- Template: home, headlines, business, entertainment, health, science, sport, tech, sources, articles, `_articles`, `error.html`, `health.html`.
- `detik_scraper.py` mengambil halaman detik.com (requests + BeautifulSoup) dengan cache memori global.
- Kategori lain memakai NewsAPI (butuh `NEWS_API_KEY`).
- Python lokal 3.10; sekitar 15 tes dilaporkan lulus; belum tentu semua fitur berjalan.

---

## 2. Tech Stack (jangan diganti tanpa persetujuan)

- Python: target **3.11+** (pin versi di `pyproject.toml`/`.python-version`; samakan dengan versi yang didukung Vercel & Railway; beri tahu pemilik bila perlu naik dari 3.10)
- Flask 3.x, pola **Application Factory + Blueprint**
- Flask-SQLAlchemy 2.x style (`Mapped[]`, `mapped_column`, `select()`) + Flask-Migrate (hanya bila memakai database)
- Flask-Login, Flask-WTF (CSRF) bila ada admin/form
- Jinja2 + CSS yang sudah dipakai proyek (jangan ganti framework CSS tanpa izin)
- SQLite hanya dev/test → **PostgreSQL** di produksi (bila memakai database)
- Penyimpanan media produksi: Cloudinary / S3 / Cloudflare R2 / Vercel Blob (lewat abstraksi `StorageService`)
- Cache & rate limit produksi: Redis (opsional tapi disarankan)
- Agregator: `httpx` atau `requests`, `feedparser`, `beautifulsoup4`, `bleach`, `urllib.robotparser`
- Server: Gunicorn (Railway) / Vercel Python Runtime (Vercel)
- Kualitas: pytest + pytest-cov, Ruff (lint + format), pre-commit, GitHub Actions
- Konfigurasi: python-dotenv

---

## 3. Struktur Folder Target

Migrasi **bertahap**; jangan memutus fitur yang sudah berjalan dan jangan mengubah URL publik.

```
project/
├── app/
│   ├── __init__.py          # create_app()
│   ├── config.py            # DevConfig, TestConfig, ProdConfig
│   ├── extensions.py        # cache, limiter, (db, migrate, login, csrf bila dipakai)
│   ├── models/              # Source, ExternalItem, (User, Article, Category, Tag bila mode B)
│   ├── blueprints/
│   │   ├── main/            # beranda, kategori, cari, sumber, agregat
│   │   ├── auth/            # (mode B) login/logout
│   │   ├── admin/           # kelola sumber, (mode B) CRUD artikel/kategori/tag/user/media
│   │   └── api/             # /health, /api/cron/*
│   ├── services/
│   │   └── aggregator/      # registry, robots, fetcher, parser, normalizer, ingest
│   ├── forms/
│   ├── utils/               # slug, sanitasi, url, pagination, http
│   ├── templates/
│   │   ├── base.html
│   │   ├── partials/        # navbar, footer, card_artikel, pagination
│   │   └── main/ admin/ auth/ errors/
│   └── static/
├── migrations/
├── tests/
├── .github/
│   ├── copilot-instructions.md
│   └── workflows/ci.yml
├── .editorconfig  .gitattributes  .gitignore
├── .env.example
├── requirements.txt
├── pyproject.toml
├── wsgi.py                  # app = create_app()  (entrypoint Vercel & Gunicorn)
├── vercel.json
├── railway.toml
└── README.md
```

**Aturan:** file baru ditaruh di folder yang sesuai. Jangan beri nama file root `app.py` karena bentrok dengan package `app/`.

---

## 4. Konvensi Kode (bersih, mudah dipahami, modern)

- PEP 8, type hints, docstring singkat untuk fungsi publik.
- Nama: `snake_case` (fungsi/variabel), `PascalCase` (kelas), `UPPER_CASE` (konstanta). Nama deskriptif (`get_published_items`, bukan `get_data`).
- **Route tipis**: validasi → panggil service → render/redirect. Logika bisnis di `services/`.
- Tidak ada angka/string ajaib → jadikan konstanta/config.
- Komentar menjelaskan **kenapa**, bukan **apa**.
- Tidak ada kode mati, `print()` debug, import/variabel tak terpakai, atau `TODO` tanpa isu jelas.
- Maks ±40 baris per fungsi dan ±300 baris per file; pecah bila lebih.
- Hindari `global` state; pakai extension/cache yang proper.
- Error: tangkap yang spesifik, catat via `logging` (stdout). Dilarang `except: pass`.
- Query via model/service, bukan di template. Gunakan eager loading bila ada relasi (hindari N+1).
- Gaya SQLAlchemy 2.0 (`db.session.execute(select(...))`), bukan `Model.query` lama.
- Teks antarmuka dalam **Bahasa Indonesia**.
- Lolos `ruff check .` dan `ruff format --check .`.
- Setiap bug yang diperbaiki wajib punya **test regresi**.

---

## 5. Aturan Keamanan (WAJIB)

- Jangan hardcode `SECRET_KEY`, API key, password, token. Pakai `.env`; sediakan `.env.example`. `.env` wajib ada di `.gitignore`.
- Periksa riwayat git untuk secret yang pernah bocor; bila ada, minta pemilik merotasi kunci.
- Validasi variabel env wajib saat aplikasi start; gagal dengan pesan jelas.
- CSRF aktif di semua form POST. Password di-hash (`werkzeug.security`).
- Sanitasi semua teks eksternal/HTML dengan `bleach`; escape saat render; **jangan** `|safe` untuk konten eksternal.
- Upload: validasi ekstensi + MIME + ukuran, ganti nama (`uuid`), simpan ke storage cloud.
- ORM/parameterized query; tidak ada SQL string-concat.
- Route admin: `@login_required` + cek role.
- `DEBUG=False` di produksi; jangan tampilkan traceback atau detail internal ke pengguna.
- Security headers (mis. Flask-Talisman), cookie aman, rate limit (Flask-Limiter; Redis di produksi), `ProxyFix`.
- **Anti-SSRF** untuk semua fetch: hanya URL dari registry/config, hanya `http/https`, tolak host/IP privat/loopback/link-local, maks 3 redirect (validasi tiap hop), batas ukuran respons (≈2 MB), timeout ≤10 detik.

---

## 6. Standar Fitur Web Berita

**Publik:** beranda (headline, terbaru, per kategori), halaman kategori dengan pagination, pencarian, halaman sumber, halaman agregat, 404/500 kustom, `/health`, responsif (mobile & desktop).
**Mode B (portal konten sendiri):** detail artikel (breadcrumb, penulis, tanggal, waktu baca, terkait, share), tag, halaman penulis.
**Admin:** kelola sumber agregator (tambah/ubah/aktifkan, tes fetch, log, takedown). Mode B menambah: login, dashboard, CRUD artikel (draft/terbit/terjadwal), kategori, tag, user + role, upload media.
**SEO:** `<title>` & meta description per halaman, Open Graph/Twitter Card, canonical, `sitemap.xml`, `robots.txt`, RSS feed sendiri, JSON-LD `NewsArticle` (khusus konten sendiri).
**Performa:** cache untuk halaman padat, eager loading, index kolom yang di-query, lazy-load gambar.

---

## 7. Agregator Berita Indonesia (Scraping yang Diperbolehkan)

Tujuan: menampilkan **judul + ringkasan singkat + link ke sumber asli**, seperti layanan agregator. **Bukan** menyalin artikel.

> Panduan teknis & etika, bukan nasihat hukum. Adanya RSS **tidak otomatis** berarti boleh dipublikasikan ulang penuh. Hak cipta dilindungi (UU No. 28 Tahun 2014). Untuk menampilkan lebih dari kutipan singkat, minta **izin tertulis/kerja sama konten** dari redaksi. Untuk situs komersial, konsultasikan ke ahli hukum.

### 7.1 Urutan prioritas metode
1. **RSS/Atom resmi** media (cara utama).
2. **API resmi/open data** (mis. data publik pemerintah seperti BMKG; verifikasi syarat pemakaian).
3. **Sitemap berita** yang dipublikasikan untuk crawler.
4. **Scraping HTML**: opsi terakhir, hanya bila `robots.txt` **dan** S&K mengizinkan, dan hanya metadata (judul, tanggal, URL).

### 7.2 Aturan WAJIB
- **Patuhi `robots.txt`**: cek sebelum fetch (cache ≤24 jam), hormati `Disallow` dan `Crawl-delay`. Jika tidak jelas → jangan ambil.
- **User-Agent jujur** dengan kontak: `NewsHubBot/1.0 (+https://domain-anda/bot; kontak@domain-anda)`. Dilarang menyamar sebagai browser.
- Maks 1 request/detik per domain; interval per sumber ≥15–30 menit; **conditional GET** (`ETag`/`If-Modified-Since`); retry dengan exponential backoff; hormati `429`/`503` + `Retry-After`.
- **Disimpan:** judul, ringkasan ≤ ±300 karakter (HTML dibersihkan), tanggal, nama sumber, URL asli, penulis bila ada di feed. **Dilarang** menyimpan/menampilkan isi penuh.
- **Gambar:** default tanpa gambar. Tampilkan thumbnail hanya bila feed menyediakan dan lisensi mengizinkan.
- **Atribusi:** nama/logo sumber, tanggal, tombol "Baca selengkapnya di [Sumber]" (`target="_blank" rel="noopener noreferrer"`), label "Dari media lain".
- **SEO:** halaman agregat `noindex`; jangan buat halaman detail salinan konten orang lain.
- **DILARANG:** bypass paywall/login/CAPTCHA, rotasi IP/proxy untuk menghindari blokir, memalsukan header, scraping area berlangganan, mengambil data pribadi, menjual ulang konten.
- **Takedown:** halaman Kontak/Permintaan Penghapusan + fitur admin untuk menonaktifkan sumber dan menghapus seluruh itemnya seketika.

### 7.3 Registry sumber (tabel `sources`)
Kolom minimal: `id, name, homepage_url, feed_url, method (rss|api|sitemap|html), robots_checked_at, tos_url, license_notes, permission_verified, enabled, fetch_interval_minutes, etag, last_modified, last_fetched_at, last_status, fail_count`.
- Sumber baru **default `enabled=False` dan `permission_verified=False`**; admin memeriksa `robots.txt` + S&K lalu mencentang manual.
- Kandidat (biasanya punya RSS publik; **URL feed dan ketentuan wajib diverifikasi sendiri, jangan diasumsikan boleh**): Antara News, CNN Indonesia, CNBC Indonesia, detikcom, Tempo, Liputan6, Tribunnews, Kompas, Republika, JPNN.
- Auto-nonaktifkan bila `fail_count` beruntun melewati ambang, atau `robots.txt` berubah menjadi melarang.

### 7.4 Alur
```
cron → /api/cron/fetch-feeds (CRON_SECRET)
  → pilih sumber enabled + due (paling lama belum diambil)
  → robots.py → fetcher.py (conditional GET)
  → parser.py (feedparser/bs4 → DTO) → normalizer.py (bersihkan, potong, normalisasi URL)
  → ingest.py (dedup + simpan) → catat sources.last_status
```
- Model `Source`, `ExternalItem` (`source_id, title, summary, url, url_hash unik, published_at, fetched_at`).
- Dedup: normalisasi URL (hapus `utm_*`, fragment, trailing slash) → hash unik.
- Batas waktu per eksekusi cron (≤ ±25 detik; beberapa sumber per run).
- CLI lokal/Railway: `flask aggregator fetch [--source <id>]`.
- Retensi: hapus item lebih tua dari N hari via `/api/cron/cleanup`.
- Cron endpoint wajib verifikasi `CRON_SECRET` dengan `hmac.compare_digest`; salah → `401`.

---

## 8. Kompatibilitas Deployment: Vercel & Railway

### Aturan umum
- Semua konfigurasi dari **environment variable**: `SECRET_KEY, DATABASE_URL (bila ada DB), APP_ENV, SITE_URL, CRON_SECRET, NEWS_API_KEY (bila masih dipakai), AGGREGATOR_USER_AGENT, AGGREGATOR_CONTACT_EMAIL, REDIS_URL (opsional)`, kredensial storage.
- Normalisasi `DATABASE_URL`: ubah awalan `postgres://` → `postgresql://`.
- **Dilarang SQLite di produksi.** PostgreSQL (mis. Neon/Supabase untuk Vercel, Railway Postgres untuk Railway).
- `ProxyFix`; cookie sesi aman (`SECURE`, `HTTPONLY`, `SAMESITE="Lax"`).
- Log hanya ke **stdout/stderr**.
- Endpoint **`/health`** (app + cek DB ringan bila ada).
- Pin semua versi di `requirements.txt`; jaga dependensi ringan (ada batas ukuran bundle di serverless).
- **Tidak boleh bergantung pada state memori/filesystem lokal antar request di produksi.**

### Khusus Vercel
- Entrypoint `wsgi.py` di root yang mengekspor `app = create_app()`; Vercel mendeteksi Flask otomatis dari variabel `app` di file entrypoint standar. Ikuti dokumentasi Vercel terbaru dan sebutkan asumsi.
- Filesystem tidak permanen → upload ke storage cloud lewat `StorageService`.
- Tanpa background thread/scheduler dalam proses; tugas terjadwal lewat endpoint cron (`crons` di `vercel.json`).
- Bila ada DB: `pool_pre_ping=True`, pool kecil, pakai connection string **pooler** provider.
- Kecualikan file tak perlu (mis. `tests/**`) lewat `excludeFiles` untuk memperkecil bundle.
- Verifikasi aset statis tersaji benar setelah deploy; bila tidak, ikuti dokumentasi Vercel terbaru (mis. `public/`) atau pakai CDN.
- Migrasi dijalankan dari CI/lokal ke DB produksi **sebelum** promosi deploy.

### Khusus Railway
- Start: `gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60`; wajib baca `PORT`.
- Migrasi sebagai langkah pra-deploy (`flask db upgrade` bila ada DB).
- Healthcheck `/health` di `railway.toml`.
- Tugas terjadwal memakai endpoint cron yang sama (cron service eksternal/Railway cron).

---

## 9. Sumber Data Saat Ini: Aturan Khusus

- **Detik scraper:** sebelum dipakai di produksi, ambil dan baca `robots.txt` detik.com, tentukan apakah path yang di-scrape diizinkan untuk User-Agent kita, dan cari **RSS resmi**. Bila ada RSS → ganti scraping HTML dengan RSS. Bila `robots.txt`/S&K melarang → nonaktifkan dan laporkan ke pemilik.
- **NewsAPI:** periksa syarat paket yang dipakai. Banyak paket gratis hanya untuk pengembangan, bukan produksi. Bila tidak boleh untuk produksi, usulkan alternatif (agregator RSS sesuai bagian 7, atau paket berbayar) beserta untung-ruginya.
- **Kode dari repo open source** (mis. `harishartanto/detikcom-scraper`): periksa **lisensinya**; bila kode diadaptasi, tambahkan atribusi/LICENSE yang sesuai.
- Cache `global` di memori **tidak cocok** untuk serverless → ganti Flask-Caching (SimpleCache untuk dev, Redis untuk produksi).

---

## 10. Aturan Kerja Copilot

1. **Baca dulu** file terkait sebelum mengubah. Jangan menebak struktur.
2. Perubahan **kecil dan terarah**; satu perubahan = satu commit kecil. Jangan refactor besar tanpa diminta.
3. **Jangan menghapus atau menimpa** fitur yang sudah berjalan; pertahankan URL publik.
4. Perubahan model (bila ada DB) → buat **migrasi**; jangan edit DB manual.
5. Setiap fitur baru → **test** (happy path + minimal 1 kasus gagal).
6. Tambah dependensi hanya bila perlu; catat alasan dan versi di `requirements.txt`.
7. Bila ada beberapa pendekatan, jelaskan singkat lalu pilih yang paling sederhana.
8. Bila instruksi ambigu atau menyangkut legalitas sumber → **tanya**, jangan menebak.
9. **Dilarang** menjalankan perintah destruktif (`rm -rf`, `git reset --hard`, `git push --force`, hapus massal) tanpa izin eksplisit.
10. Jangan membuat kunci/secret palsu yang tampak asli; gunakan placeholder di `.env.example`.
11. Jangan menyatakan "selesai" atau "tanpa bug" tanpa **bukti** (output tes, hasil uji route). Laporkan jujur bila ada yang belum bisa diverifikasi.
12. Di akhir tiap fase: ringkas file yang diubah, cara mengujinya, dan perbarui **Tracker Progres**.

---

## 11. Roadmap Fase (kerjakan berurutan, berhenti tiap akhir fase)

### Fase 0 — Pengaman
1. `git status` bersih → branch `feat/finalize` → commit checkpoint.
2. Pastikan `.env` di `.gitignore`; periksa riwayat git untuk secret.
3. Tambahkan `.editorconfig` dan `.gitattributes` (`* text=auto`) agar CRLF/LF konsisten.
4. Samakan versi Python (`pyproject.toml`/`.python-version`) dengan target deploy.

### Fase 1 — Audit & Matriks Fitur (JANGAN ubah kode)
Jalankan aplikasi dan uji **setiap route** di `views.py` (flask test client dan/atau `curl`). Buat tabel:

| Route | Template | Sumber data | Status HTTP | Berfungsi? | Masalah |
|---|---|---|---|---|---|

Laporkan juga: template/route tak terpakai atau rusak, bug, `global` state, kode mati, import tak terpakai, pesan error yang membocorkan detail, celah keamanan (SSRF, XSS, header, `DEBUG`, secret), masalah performa/serverless, dan fitur yang belum ada dibanding bagian 6.

### Fase 2 — Tinjauan Legal & Sumber Data
Terapkan bagian 7 dan 9: cek `robots.txt`/S&K/RSS detik, syarat NewsAPI, lisensi repo open source, halaman Kontak/Takedown. Laporkan hasil dan **minta keputusan** sebelum lanjut.

### Fase 3 — Rapikan Arsitektur (tanpa mengubah URL publik)
App Factory + Blueprint, pindah logika ke `services/`, ganti cache `global` dengan Flask-Caching, config `Dev/Test/Prod` dari env dengan validasi, satukan helper HTTP (timeout, retry+backoff, batas ukuran, User-Agent, anti-SSRF).

### Fase 4 — Lengkapi Fitur
**Tanyakan pemilik dulu** untuk memilih mode:
- **Mode A — Agregator murni:** tanpa konten sendiri; berita dari sumber lain dengan link keluar. Lebih cepat dan risiko hukum lebih kecil.
- **Mode B — Portal dengan konten sendiri:** database + admin (login, CRUD artikel/kategori/tag, upload cloud) + agregator sebagai blok tambahan.

Pastikan ada dan berjalan: semua item bagian 6 untuk mode terpilih, agregator sesuai bagian 7 (registry, cron, `/agregat`, admin sumber), halaman Kontak/Takedown, 404/500, `/health`, SEO dasar.

### Fase 5 — Tes & Kualitas
- Mock semua HTTP (`responses`/`respx`/`pytest-httpx`); **jangan menembak situs asli** saat tes.
- Tes setiap route di matriks Fase 1; kasus gagal (timeout, 429, 500, HTML berubah, feed kosong); robots melarang; `304 Not Modified`; dedup; sanitasi; **isi penuh tidak tersimpan**; tolak URL SSRF; cron tanpa secret → 401; sumber nonaktif dilewati; halaman error.
- Coverage ≥ 80%; `ruff check` & `ruff format --check` bersih.
- Pre-commit + GitHub Actions (ruff, pytest --cov, cek migrasi bila ada DB).

### Fase 6 — Siap Production (Vercel & Railway)
`wsgi.py`, `vercel.json`, `railway.toml`, `.env.example` lengkap, `requirements.txt` ter-pin, `ProxyFix`, security headers, rate limiting, logging stdout, `DEBUG=False`, cron ber-`CRON_SECRET`, Gunicorn + healthcheck. Tulis **README** berisi langkah deploy Vercel & Railway, daftar variabel env, dan checklist pasca-deploy.

### Fase 7 — Laporan Verifikasi Akhir
Tampilkan **bukti**: output `pytest --cov`, `ruff`, tabel uji route versi akhir, hasil `/health`, serta daftar keterbatasan/hal yang belum bisa diuji (mis. deploy sungguhan). Jangan menyatakan "selesai tanpa bug" tanpa bukti ini.

---

## 12. Definition of Done (per fitur/PR)

- [ ] Aplikasi berjalan tanpa error (`flask run`)
- [ ] `pytest` lulus dan coverage tidak turun
- [ ] `ruff check` & `ruff format --check` bersih
- [ ] Tidak ada import/variabel/kode mati
- [ ] Validasi input & penanganan error ada; tidak ada detail internal bocor
- [ ] Tidak ada secret di kode/riwayat
- [ ] Responsif (mobile & desktop)
- [ ] Agregator: patuh `robots.txt`, hanya judul + ringkasan + link, atribusi tampil
- [ ] Tidak melanggar aturan deployment Vercel & Railway (bagian 8)
- [ ] `/health` mengembalikan 200
- [ ] README/dokumentasi diperbarui bila perlu

---

## 13. Perintah Umum

```bash
python -m venv venv && venv\Scripts\activate        # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
flask run --debug
flask aggregator fetch                               # setelah sumber diverifikasi & diaktifkan
pytest --cov=app
ruff check . && ruff format --check .
# bila memakai database:
flask db upgrade
```

---

## 14. Prompt Siap Tempel

**Mulai proyek (sekali di awal):**
> Baca `PROJECT-MASTER.md` sepenuhnya. Kerjakan Fase 0 lalu Fase 1 saja. Jangan ubah kode di Fase 1. Berhenti setelah laporan Fase 1 dan tunggu persetujuan saya.

**Lanjut fase:**
> Fase [N] disetujui. Kerjakan Fase [N+1] sesuai `PROJECT-MASTER.md`. Berhenti di akhir fase, ringkas perubahan, tunjukkan bukti pengujian, dan perbarui Tracker Progres.

**Perbaiki satu bug:**
> Bug: [deskripsi + langkah reproduksi]. Cari akar masalah, buat test regresi yang gagal dulu, perbaiki, lalu tunjukkan test lulus. Jangan ubah hal lain.

**Review sebelum merge:**
> Tinjau semua perubahan di branch ini terhadap bagian 4, 5, 7, 8, dan 12 di `PROJECT-MASTER.md`. Daftarkan pelanggaran berdasarkan tingkat keparahan; jangan perbaiki sebelum saya setuju.

---

## 15. Catatan Penting untuk Pemilik

- Tidak ada AI yang bisa menjamin **nol bug**. Jaminan nyata datang dari tes, CI, dan uji di staging sebelum production.
- Deploy ke **staging** (Preview di Vercel / environment terpisah di Railway) dan uji manual semua halaman sebelum production.
- Pantau setelah rilis: log error, kegagalan fetch sumber, dan permintaan takedown.
- Sumber berita adalah milik pihak lain. Hormati hak cipta dan permintaan penghapusan.

---

## 16. Tracker Progres (Copilot: perbarui setelah tiap fase)

| Fase | Status | Tanggal | Catatan / Bukti |
|---|---|---|---|
| 0 — Pengaman | ☑ Selesai | 2026-11-30 | Branch `feat/finalize`; checkpoint `50c6822`; `.env` tidak ada dan diabaikan Git; tidak ditemukan pola kredensial umum di riwayat; `.editorconfig` dan `.python-version` (3.11) ditambahkan; `.gitattributes` sudah memuat `* text=auto`. Interpreter lokal masih Python 3.10.11. |
| 1 — Audit & Matriks Fitur | ☑ Selesai | 2026-11-30 | 15 tes `unittest` lulus; 11 route konten ter-render HTTP 200 dengan upstream dimock. Uji HTTP lokal tanpa `NEWS_API_KEY`: 9 route konten 503, `/sources` 200 dengan data gagal, `/health` 200. Route `/detik` hanya diuji dengan mock; tidak mengakses situs asli (verifikasi legal di Fase 2). Detail dan matriks dilaporkan di chat. |
| 2 — Legal & Sumber Data | ☑ Selesai | 2026-11-30 | Robots Detik mengizinkan `User-agent: *` dan RSS resmi `https://news.detik.com/rss` tersedia; ini bukan izin publikasi ulang. Pemilik memilih RSS-first, mempertahankan `/detik`, dan menonaktifkan fetch sampai izin jelas. NewsAPI Developer tidak digunakan di production secara default. Lisensi MIT repo scraper dicatat di `LICENSES/harishartanto-detikcom-scraper-MIT.txt`. |
| 3 — Rapikan Arsitektur | ☑ Selesai | 2026-11-30 | App Factory + blueprint sistem, `services/`, Flask-Caching (SimpleCache dev/test, Redis production), config Dev/Test/Prod, dan HTTP helper aman. NewsAPI pindah ke service dan dibatasi flag production. `/detik` menggunakan RSS metadata-only, dengan izin/fetch gate tertutup secara default, conditional GET, cache, dan interval minimal. URL publik tetap. Commit: `12577cf`, `c5451f1`, `9df8088`, `ae2cc5d`, `471d4f4`. Bukti: `pytest` 37 passed + 21 subtests; diagnostik Pylance kosong. |
| 4 — Lengkapi Fitur | ☑ Selesai | 2026-11-30 | Mode A: registry RSS, parser RSS/Atom metadata-only, robots.txt/cache 24 jam, deduplikasi, conditional GET, interval/rate limit, fetch log, cleanup, cron Bearer `CRON_SECRET`, CLI `flask aggregator fetch`, halaman agregat/pencarian/kategori, Kontak/Takedown, admin sumber, SEO, dan error/health routes. Feed baru/nonaktif/unverified tetap tidak dipublikasikan; perubahan URL feed memaksa verifikasi ulang. Bukti: `pytest -q` 63 passed + 21 subtests; Pylance 0 diagnostics; migrasi `2fdae1946c2d` sudah diterapkan. Semua route diuji dengan Flask test client; HTTP eksternal dimock/tidak ada fetch live. Commit: `2aee9f2`, `f8836aa`, `b57fbd3`, `64e2dc7`, `14d5f01`, `f8d8d03`. |
| 5 — Tes & Kualitas | ☑ Selesai | 2026-11-30 | Lokal: 69 passed, coverage 89.43% (ambang 80%); Ruff check/format bersih. GitHub Actions [run #3](https://github.com/Ilbasuttaqwa/newshub/actions/runs/46397755012), Python 3.12.16: 69 passed, coverage 89.36%, Ruff dan migrasi/check drift lulus. CI awal menemukan pemilihan driver PostgreSQL yang salah; `DATABASE_URL` kini dinormalisasi ke `postgresql+psycopg2://` sesuai `psycopg2-binary`. Pre-commit dan workflow CI ditambahkan. |
| 6 — Siap Production | ☑ Selesai | 2026-11-30 | `wsgi.py`, `vercel.json`, `railway.toml`, `.env.example`, README deploy, CI migrasi, rate limit Redis, `ProxyFix`, security headers, cron GET dengan Bearer secret, dan aset `public/` dengan URL lama dipertahankan. Asumsi belum diverifikasi: batas durasi/frekuensi Vercel; `railway.toml` hanya untuk layanan Railway legacy karena Config as Code deprecated untuk layanan baru; proxy production dipercaya satu hop. Tidak ada deploy cloud nyata. |
| 7 — Verifikasi Akhir | ☑ Selesai | 2026-11-30 | Bukti akhir: lokal 69 tes lulus/89.43%; GitHub Actions [run #3](https://github.com/Ilbasuttaqwa/newshub/actions/runs/46397755012) pada Python 3.12.16 lulus 69 tes/89.36%, Ruff, dan migrasi. Route smoke + pytest memeriksa seluruh route/metode dengan berita dimock. Route konten/static/system 200; route admin terlindungi dan diuji setelah login; cron tanpa kredensial 401 dan dengan Bearer valid 200. `/health`: HTTP 200 `{"database":"ok","status":"ok"}`. Tidak ada fetch berita live; deploy Vercel/Railway belum diuji. |

**Keputusan yang sudah diambil pemilik:**
- Mode (A/B): A — agregator murni, tanpa portal artikel sendiri.
- Sumber diaktifkan (setelah verifikasi robots/S&K): Belum ada; Detik tetap nonaktif sampai izin tertulis. RSS hanya untuk sumber yang ketentuannya sudah diverifikasi.
- Keputusan NewsAPI (lanjut/ganti): Ganti dengan RSS dari sumber terverifikasi; NewsAPI tetap tersedia untuk development, tetapi pemakaian production ditolak secara default dan hanya dapat diizinkan secara eksplisit setelah paket produksi disetujui. Integrasi RSS Detik tersedia namun tetap nonaktif sampai izin jelas.
- Versi Python target: 3.12 (disesuaikan dengan runtime Vercel yang didokumentasikan; Python lokal tetap 3.10.11).

**Daftar masalah terbuka:**
- `NEWS_API_KEY` belum tersedia pada environment lokal: beranda, headline, jelajah, dan enam kategori mengembalikan 503; `/sources` tetap 200 walau sumber gagal dimuat. NewsAPI production dinonaktifkan kecuali `NEWS_API_PRODUCTION_ALLOWED=true` dan paket production disetujui.
- Robots `www.detik.com` dan `news.detik.com` mengizinkan `User-agent: *`; path RSS `/rss` tidak dilarang dan tidak ada `Crawl-delay`. Feed resmi mengandung deskripsi HTML/gambar dan `content:encoded`; gunakan judul, ringkasan yang dibersihkan/dibatasi 300 karakter, tanggal, sumber, dan tautan asli saja. S&K/izin publikasi ulang Detik belum ditemukan/terverifikasi; jangan aktifkan sumber sebelum ada kejelasan/izin tertulis. Jika diaktifkan kelak, patuhi batas 1 request/detik dan interval sumber 15–30 menit, pakai User-Agent jujur berkontak, conditional GET, serta hormati 429/503.
- NewsAPI Developer melarang penggunaan staging/produksi (termasuk internal). Paket produksi berbayar tersedia; aplikasi menolak NewsAPI di production secara default. Paket berbayar tetap tidak otomatis memberi hak atas konten pihak ketiga.
- Pemilik mengonfirmasi kode scraper diturunkan dari `harishartanto/detikcom-scraper` (MIT); pemberitahuan lisensi MIT telah disertakan. Lisensi kode repo tidak memberikan izin atas konten Detik.
- Feed Detik tetap tidak aktif sampai izin/ketentuan publikasi jelas; untuk mengaktifkan perlu `DETIK_FEED_ENABLED=true`, `DETIK_PERMISSION_VERIFIED=true`, dan User-Agent agregator yang mencantumkan kontak. Default aplikasi tidak melakukan fetch live.
- Belum ada sumber RSS yang diaktifkan. Admin harus memverifikasi izin/S&K dan robots.txt untuk tiap sumber sebelum mengaktifkannya; implementasi tidak melakukan fetch live dalam pengujian.
- Helper HTTP memvalidasi allowlist, skema, DNS publik, redirect, timeout, batas ukuran, retry/`Retry-After`, serta membatasi permintaan agregator per host. Halaman agregat menyimpan judul, ringkasan maksimal 300 karakter, tanggal, atribusi, dan tautan asli; isi penuh/gambar tidak disimpan.
- `/health` memeriksa koneksi database, bukan ketersediaan sumber berita.
- Interpreter lokal tetap Python 3.10.11; target Python 3.12.16 sudah diverifikasi lewat GitHub Actions [run #3](https://github.com/Ilbasuttaqwa/newshub/actions/runs/46397755012).
- Deploy Vercel/Railway, koneksi PostgreSQL/Redis production, scheduler cloud, serta batas plan Vercel belum diverifikasi. `railway.toml` hanya berlaku untuk layanan yang masih mendukung Config as Code; layanan Railway baru perlu konfigurasi setara di dashboard.
- `ProxyFix` mempercayai satu hop `X-Forwarded-For` dan `X-Forwarded-Proto`; jumlah hop aktual tiap provider harus dikonfirmasi sebelum production dan origin harus terlindung dari akses langsung.
