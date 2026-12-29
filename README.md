# Sistem Rekomendasi Screening CV (Hybrid NLP & MARCOS)

Prototipe aplikasi web lokal (Flask) dan CLI untuk penyaringan administrasi *Curriculum Vitae* (CV) menggunakan pendekatan **Hybrid Natural Language Processing** (*Rule-Based Extraction* + *Pretrained Multilingual Sentence-BERT*) dan **Adaptasi *Reference-Bounded* MARCOS** pada lima posisi rekrutmen PT Kinarya Alihdaya Mandiri (penempatan Jawa Tengah).

## Fitur Utama

1. **Tahap 1: Layout-Aware PDF Parsing**
   - Membaca berkas CV PDF digital satu kolom maupun dua kolom menggunakan `PyMuPDF` berbasis blok koordinat.
   - Menolak otomatis berkas hasil pindai gambar (*scanned PDF*) dengan panjang teks bersih `< 20` karakter.
2. **Tahap 2: Hybrid NLP (Lokal, Tanpa Fine-Tuning)**
   - **Cabang A (*Rule-Based Extraction*):** Mengekstrak nama, nomor WhatsApp, domisili (Jawa Tengah `1,0`, luar Jawa Tengah `0,7`, tidak tercantum masuk verifikasi HRD), jenjang pendidikan (fleksibel semua jurusan), durasi pengalaman (*interval merging* + batas atas 3 atau 5 tahun), sertifikasi, gender, serta pengecekan kata kunci bidang pengalaman (*Sales Marketing*).
   - **Cabang B (*Chunk-Aware Multilingual Sentence-BERT*):** Menggunakan model lokal `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensi), pemecahan teks `<= 70` kata yang diverifikasi *tokenizer* agar setiap *chunk* `<= 128` token, *chunking* dan renormalisasi deskripsi pekerjaan jika melampaui 128 token, agregasi *top-2 mean* (untuk CV 1 *chunk* langsung mengambil nilai *chunk* tunggal tanpa dibagi dua), serta *clipping* `[0, 1]` dengan batas atas `AI = 0,85`.
3. **Tahap 3: Validasi Atribut HRD (*Human-in-the-Loop*) & Mode Operasi**
   - Atribut wajib yang kosong/tidak terbaca (misalnya domisili, pendidikan, atau kata kunci bidang pengalaman) ditandai **`Perlu Verifikasi HRD`** agar tidak langsung gugur keliru.
   - Pemisahan **Mode Evaluasi** (bobot dan ambang dibekukan sesuai konfigurasi kalibrasi) dan **Mode Operasional** (simulasi *what-if* bobot dan ambang oleh HRD).
4. **Tahap 4: Filter *Hard Requirements* & 7 Langkah *Reference-Bounded* MARCOS**
   - Kandidat yang terverifikasi gagal syarat wajib dikeluarkan dari matriks pemeringkatan (`Tidak Direkomendasikan (Gagal Syarat Wajib)`).
   - Matriks MARCOS selalu memakai batas acuan tetap $AAI$–$AI$ spesifik per posisi (konsisten untuk unggahan 1 CV maupun *batch*, mencegah *rank reversal*, dan bebas pembagian nol).
   - Pada posisi *Security Pria* dan *Security Wanita*, pendidikan diberlakukan sebagai syarat wajib murni (tidak masuk bobot MARCOS).
5. **Tahap 5: Kategori, Kesenjangan ($v_{ai} - v_{ij}$), & Tindak Lanjut**
   - Pemetaan ke 4 kategori rekomendasi dengan ambang awal `0,72 / 0,60 / 0,48`.
   - Transparansi 5 tab matriks (`Matriks X`, `Normalisasi (N)`, `Terbobot (V)`, `Kesenjangan (v_ai - v_ij)`, `Utilitas f(Ki)`).
   - Saran tindak lanjut (wawancara, *talent pool*, pelatihan khusus), ekspor Excel (`.xlsx`), dan tautan WhatsApp tanpa pengiriman otomatis.

## Struktur Folder

```text
cv-screening-hybrid-nlp-marcos/
├── app.py                  # Server web Flask dan REST API lokal
├── hybrid_nlp_marcos.py    # Mesin Hybrid NLP (Rule-Based + SBERT) & 7 langkah MARCOS
├── posisi_config.json      # Konfigurasi 5 posisi, syarat wajib, bobot, dan batas AAI-AI
├── requirements.txt        # Daftar dependensi Python
├── .gitignore              # Proteksi privasi (mengecualikan CV pelamar asli)
├── templates/
│   └── index.html          # Antarmuka web lokal
├── static/
│   ├── app.js              # Logika antarmuka, modal verifikasi HRD, mode operasi, matriks
│   └── style.css           # Gaya antarmuka responsif
└── contoh_cv_simulasi/     # Berkas CV PDF simulasi (sintetis) untuk 5 posisi
```

*(Catatan privasi: berkas CV pelamar asli tidak disertakan dalam repositori ini dan dikecualikan melalui `.gitignore` sesuai prinsip UU No. 27 Tahun 2022 tentang Pelindungan Data Pribadi.)*

## Prasyarat

Python 3.10+ dengan pustaka pada `requirements.txt`:

```bash
git clone https://github.com/Alfaturachman/cv-screening-hybrid-nlp-marcos.git
cd cv-screening-hybrid-nlp-marcos
pip install -r requirements.txt
```

Model `paraphrase-multilingual-MiniLM-L12-v2` akan diunduh otomatis sekali saat pertama kali dijalankan dan disimpan di *cache* lokal Hugging Face.

## Cara Menjalankan

### 1. Mode Aplikasi Web (Disarankan)

```bash
python app.py
```

Buka browser dan akses: `http://127.0.0.1:5000`

- Pilih salah satu dari 5 posisi pada panel kiri.
- Unggah satu atau beberapa berkas CV PDF (misalnya dari folder `contoh_cv_simulasi/`), atau klik **Coba Contoh Simulasi** untuk menguji alur lengkap termasuk status `Perlu Verifikasi HRD`.

### 2. Mode CLI (Terminal)

```bash
# Menampilkan daftar 5 posisi
python hybrid_nlp_marcos.py --list-posisi

# Menjalankan simulasi bawaan untuk satu posisi
python hybrid_nlp_marcos.py --posisi technical_support

# Menguji langsung berkas PDF simulasi
python hybrid_nlp_marcos.py --posisi administrasi_support --pdf-dir "./contoh_cv_simulasi/Administrasi Support"
```

## Endpoint API Lokal

| Metode | Endpoint | Fungsi |
| :--- | :--- | :--- |
| `GET` | `/` | Halaman utama aplikasi web |
| `GET` | `/api/positions` | Daftar 5 posisi, syarat wajib, kriteria, bobot, dan batas $AAI$–$AI$ |
| `POST` | `/api/screen` | Unggah 1 atau beberapa berkas CV PDF dan jalankan *pipeline* screening |
| `POST` | `/api/sample` | Jalankan simulasi 4 profil (kuat, menengah, perlu verifikasi, gagal) |
| `POST` | `/api/recalculate` | Hitung ulang setelah verifikasi/koreksi HRD atau simulasi *what-if* Mode Operasional |
| `POST` | `/api/export-excel` | Unduh hasil rekomendasi dalam format Excel (`.xlsx`) |
