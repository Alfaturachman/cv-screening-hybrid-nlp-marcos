"""
Prototipe Sistem Rekomendasi Screening CV
Hybrid NLP (Rule-Based + Pretrained Multilingual Sentence-BERT) + Reference-Bounded MARCOS
Kerangka Multi-Criteria Decision Analysis (MCDA) untuk 5 Posisi PT Kinarya Alihdaya Mandiri

Selaras dengan BAB III Proposal Skripsi TA 1:
- Tahap 1: Layout-Aware PDF Parsing (PyMuPDF berbasis blok koordinat, deteksi scanned PDF < 20 karakter)
- Tahap 2: Hybrid NLP:
    - Cabang A: Rule-Based Extraction (membedakan nilai 0 vs Kosong / Perlu Verifikasi HRD,
      domisili Jawa Tengah 1.0 / Luar Jawa Tengah 0.7, aturan deterministik bidang pengalaman)
    - Cabang B: Chunk-Aware Pretrained Multilingual Sentence-BERT (paraphrase-multilingual-MiniLM-L12-v2,
      verifikasi tokenizer <= 128 token, JD chunking & renormalisasi, top-2 mean dengan kasus 1 chunk,
      clipping [0, 1] via max(0, s) dan batas atas AI = 0.85)
- Tahap 3: Validasi Atribut & Verifikasi HRD (Human-in-the-Loop) + Mode Evaluasi (Dibekukan) vs Mode Operasional (What-If)
- Tahap 4: Filter Hard Requirements (gagal dikeluarkan dari matriks MARCOS) + 7 Langkah Reference-Bounded MARCOS
- Tahap 5: Pemeringkatan, 4 Kategori (0.72 / 0.60 / 0.48), Analisis Kesenjangan (v_ai - v_ij), & Saran Tindak Lanjut

Cara menjalankan (CLI):
  python hybrid_nlp_marcos.py --list-posisi
  python hybrid_nlp_marcos.py --posisi technical_support
  python hybrid_nlp_marcos.py --posisi administrasi_support --pdf-dir "./contoh_cv_uji"
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:
    import fitz  # PyMuPDF untuk layout-aware PDF parsing
except ImportError:
    fitz = None

try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    SentenceTransformer = None


# ---------------------------------------------------------------------------
# Kamus Domain untuk Cabang A (Rule-Based NLP)
# ---------------------------------------------------------------------------
SKALA_PENDIDIKAN: dict[str, float] = {
    "Tidak Terdeteksi": 0.0,
    "SMA/SMK": 1.0,
    "D3": 2.0,
    "D4/S1": 3.0,
    "S2": 4.0,
}

KOTA_SEMARANG_UTAMA: list[str] = [
    "kota semarang",
    "kabupaten semarang",
    "kab. semarang",
    "semarang",
]

KOTA_JATENG_LAIN: list[str] = [
    "surakarta", "solo", "salatiga", "magelang", "pekalongan",
    "tegal", "kudus", "pati", "jepara", "demak", "kendal", "ungaran",
    "klaten", "boyolali", "sragen", "karanganyar", "sukoharjo", "wonogiri",
    "purwokerto", "banyumas", "cilacap", "kebumen", "purworejo", "wonosobo",
    "temanggung", "banjarnegara", "purbalingga", "brebes", "pemalang",
    "batang", "blora", "rembang", "grobogan", "purwodadi",
    "jawa tengah", "jateng",
]

KOTA_LUAR_JATENG: list[str] = [
    "dki jakarta", "jakarta", "surabaya", "bandung", "bekasi", "tangerang",
    "depok", "bogor", "yogyakarta", "jogja", "sleman", "bantul", "malang",
    "sidoarjo", "gresik", "kediri", "jember", "madiun", "mojokerto",
    "cirebon", "tasikmalaya", "sukabumi", "karawang", "cikarang", "serang",
    "cilegon", "medan", "palembang", "pekanbaru", "padang", "lampung",
    "batam", "makassar", "manado", "banjarmasin", "balikpapan", "samarinda",
    "pontianak", "denpasar", "bali", "lombok", "mataram", "jayapura",
    "jawa timur", "jatim", "jawa barat", "jabar", "banten",
    "sumatera", "kalimantan", "sulawesi", "papua",
]

KAMUS_SERTIFIKASI: list[str] = [
    "gada pratama", "gada madya", "k3", "ahli k3",
    "mikrotik", "mtcna", "ccna", "comptia", "bnsp", "sim a", "sim c", "sim b",
]

MIN_CHARS_SCANNED_PDF = 20


# ---------------------------------------------------------------------------
# Tahap 1: Layout-Aware PDF Parsing (PyMuPDF berbasis blok koordinat)
# ---------------------------------------------------------------------------
def _sort_blocks_reading_order(blocks: list[tuple]) -> list[tuple]:
    """Mengurutkan blok PDF per baris visual (toleransi vertikal ~14 pt) dari kiri ke kanan."""
    if not blocks:
        return []
    by_y = sorted(blocks, key=lambda b: (b[1], b[0]))
    rows: list[list[tuple]] = [[by_y[0]]]
    row_anchor_y = by_y[0][1]
    for b in by_y[1:]:
        if abs(b[1] - row_anchor_y) <= 14.0:
            rows[-1].append(b)
        else:
            rows.append([b])
            row_anchor_y = b[1]
    ordered: list[tuple] = []
    for r in rows:
        ordered.extend(sorted(r, key=lambda b: (b[0], b[1])))
    return ordered


def _find_two_column_split(text_blocks: list[tuple], page_width: float) -> float | None:
    """Mencari garis pemisah vertikal terbaik untuk CV 2 kolom (mendukung rasio 50:50 maupun 65:35 / 35:65)."""
    best_x = None
    best_score = -1
    for pct in range(28, 73, 2):
        sx = page_width * (pct / 100.0)
        kiri = [b for b in text_blocks if b[2] <= sx + 12.0]
        kanan = [b for b in text_blocks if b[0] >= sx - 12.0 and b not in kiri]
        if len(kiri) >= 3 and len(kanan) >= 3:
            cross = len(text_blocks) - len(kiri) - len(kanan)
            # Penalti jika banyak blok menyilang garis pemisah (ciri tata letak 1 kolom)
            score = min(len(kiri), len(kanan)) * 10 - cross * 25
            if cross <= 2 and score > best_score:
                best_score = score
                best_x = sx
    return best_x


def parse_pdf_layout_aware(pdf_path: Path) -> str:
    """Membaca teks PDF per blok dengan memisahkan tata letak 2 kolom agar urutan baca tetap utuh."""
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) belum terpasang. Jalankan: pip install pymupdf")

    doc = fitz.open(str(pdf_path))
    halaman_teks: list[str] = []

    for page in doc:
        blocks = page.get_text("blocks")  # (x0, y0, x1, y1, text, block_no, block_type)
        text_blocks = [b for b in blocks if b[6] == 0 and b[4].strip()]

        split_x = _find_two_column_split(text_blocks, page.rect.width)
        if split_x is not None:
            kolom_kiri = [b for b in text_blocks if b[2] <= split_x + 12.0]
            kolom_kanan = [b for b in text_blocks if b[0] >= split_x - 12.0 and b not in kolom_kiri]
            blok_penuh = [b for b in text_blocks if b not in kolom_kiri and b not in kolom_kanan]

            min_col_y = min((b[1] for b in (kolom_kiri + kolom_kanan)), default=0.0)
            max_col_y = max((b[3] for b in (kolom_kiri + kolom_kanan)), default=page.rect.height)
            header_penuh = [b for b in blok_penuh if b[1] <= min_col_y + 18.0]
            tengah_penuh = [b for b in blok_penuh if b not in header_penuh and b[1] < max_col_y - 20.0]
            footer_penuh = [b for b in blok_penuh if b not in header_penuh and b not in tengah_penuh]

            kiri_sorted = sorted(kolom_kiri, key=lambda b: (b[1], b[0]))
            kanan_sorted = sorted(kolom_kanan, key=lambda b: (b[1], b[0]))

            # Jika kolom kiri diawali sidebar kontak/biodata sedangkan header nama ada di puncak kolom kanan,
            # utamakan kolom utama (kanan) lebih dulu agar nama kandidat di baris atas tidak tertukar sidebar.
            sidebar_awal = {"kontak", "contact", "data pribadi", "pribadi", "biodata", "keahlian", "skills", "info pribadi"}
            kiri_first = kiri_sorted[0][4].strip().splitlines()[0].strip().lower() if kiri_sorted else ""
            kanan_first = kanan_sorted[0][4].strip().splitlines()[0].strip().lower() if kanan_sorted else ""
            if not header_penuh and kiri_first in sidebar_awal and kanan_first not in sidebar_awal:
                kolom_pertama, kolom_kedua = kanan_sorted, kiri_sorted
            else:
                kolom_pertama, kolom_kedua = kiri_sorted, kanan_sorted

            terurut = (
                _sort_blocks_reading_order(header_penuh)
                + kolom_pertama
                + _sort_blocks_reading_order(tengah_penuh)
                + kolom_kedua
                + _sort_blocks_reading_order(footer_penuh)
            )
        else:
            terurut = _sort_blocks_reading_order(text_blocks)

        halaman_teks.append("\n".join(b[4].strip() for b in terurut))

    doc.close()
    return "\n\n".join(halaman_teks)


def is_scanned_pdf(teks: str, min_chars: int = MIN_CHARS_SCANNED_PDF) -> bool:
    """Menandai PDF hasil pindai gambar jika panjang teks bersih < 20 karakter."""
    return len(re.sub(r"\s+", "", teks or "")) < min_chars


# ---------------------------------------------------------------------------
# Tahap 2A: Cabang A - Rule-Based NLP Extraction
# ---------------------------------------------------------------------------
def _extract_gender(teks_lower: str) -> str | None:
    """
    Mendeteksi jenis kelamin dari teks CV secara berurutan prioritas agar tidak keliru
    terpicu frasa koordinasi (misal 'berkoordinasi dengan tim pengamanan pria' pada CV Security Wanita).
    """
    # 1. Label eksplisit (Jenis Kelamin / Gender / Sex) -> paling akurat
    m_label = re.search(
        r"(?:jenis\s+kelamin|kelamin|gender|sex)\s*[:\-]\s*(laki[\-\s]?laki|pria|male|perempuan|wanita|female)\b",
        teks_lower,
    )
    if m_label:
        val = m_label.group(1)
        return "wanita" if val in ("perempuan", "wanita", "female") else "pria"

    # Hapus frasa koordinasi/objek pihak lain agar tidak salah dikira gender pelamar
    teks_bersih = re.sub(
        r"\b(?:tim\s+pengamanan|rekan(?:\s+kerja)?|tamu|pengunjung|karyawan|peserta|nasabah|pelanggan)\s+"
        r"(?:pria|laki[\-\s]?laki|wanita|perempuan)\b",
        " ",
        teks_lower,
    )

    # 2. Frasa peran/jabatan pelamar (misal "Security Wanita", "Security Officer Pria")
    peran_wanita = len(
        re.findall(
            r"\b(?:(?:security(?:\s+officer|\s+guard)?|satpam|satuan\s+pengamanan|pengamanan|"
            r"body\s+checking\s+khusus|khusus)\s+(?:wanita|perempuan)|karyawati)\b",
            teks_bersih,
        )
    )
    peran_pria = len(
        re.findall(
            r"\b(?:(?:security(?:\s+officer|\s+guard)?|satpam|satuan\s+pengamanan|"
            r"body\s+checking(?:\s+khusus)?|khusus)\s+(?:pria|laki[\-\s]?laki))\b",
            teks_bersih,
        )
    )
    if peran_wanita > peran_pria:
        return "wanita"
    if peran_pria > peran_wanita:
        return "pria"

    # 3. Fallback jumlah kemunculan kata gender pada teks yang sudah dibersihkan
    n_wanita = len(re.findall(r"\b(?:perempuan|wanita|female)\b", teks_bersih))
    n_pria = len(re.findall(r"\b(?:laki[\-\s]?laki|pria|male)\b", teks_bersih))
    if n_wanita > n_pria:
        return "wanita"
    if n_pria > n_wanita:
        return "pria"
    return None


def _extract_education_section(teks_lower: str) -> str:
    """Mengekstrak bagian pendidikan (baik blok heading PENDIDIKAN maupun baris berlabel Pendidikan:)."""
    potongan: list[str] = []

    # 1. Baris berlabel eksplisit (misal: "Pendidikan: S1 Teknik Informatika")
    for m in re.finditer(
        r"(?im)^\s*(?:pendidikan(?:\s+terakhir)?|education)\s*[:\-]\s*(.+)$",
        teks_lower,
    ):
        potongan.append(m.group(0).strip())

    # 2. Blok seksi ber-heading (PENDIDIKAN / EDUCATION / RIWAYAT PENDIDIKAN)
    for m in re.finditer(
        r"(?im)(?:^|\n)\s*(?:riwayat\s+pendidikan|latar\s+belakang\s+pendidikan|educational\s+background|"
        r"academic\s+background|pendidikan|education)\s*(?:\n|\Z)"
        r"([\s\S]*?)"
        r"(?=\n\s*(?:work\s+experience|pengalaman\s+kerja|riwayat\s+pekerjaan|pengalaman\s+profesional|"
        r"pengalaman\s+organisasi|organisasi|keahlian|keterampilan|kemampuan|skills|professional\s+skills|"
        r"sertifikasi|sertifikat|certifications?|kontak|contact|data\s+pribadi|biodata|"
        r"ringkasan|profil|summary|tentang\s+saya|penghargaan|penelitian|proyek|bahasa|referensi|minat|hobi)\b|\Z)",
        teks_lower,
    ):
        isi = m.group(1).strip()
        if isi:
            potongan.append(isi)

    return "\n".join(potongan).strip()


def _extract_domisili_zones(cv_text: str) -> list[str]:
    """
    Mengembalikan daftar zona teks berurutan prioritas untuk ekstraksi domisili,
    agar alamat/kota di header & kontak tidak tertimpa kota perusahaan di pengalaman kerja.
    """
    baris = [ln.strip() for ln in cv_text.splitlines() if ln.strip()]
    zones: list[str] = []

    # Zona 1: Baris berlabel eksplisit (Domisili / Alamat / Lokasi / Address) + baris lanjutan bila terpotong
    label_lines: list[str] = []
    header_stop_re = re.compile(
        r"^(?:nama|whatsapp|no\.?\s*hp|no\.?\s*telepon|telepon|email|jenis\s+kelamin|gender|"
        r"status|pendidikan|education|pengalaman|work\s+experience|ringkasan|profil|keahlian|skills|"
        r"sertifikasi|sertifikat|organisasi|kontak|contact)\b",
        re.IGNORECASE,
    )
    for idx, ln in enumerate(baris):
        if re.match(
            r"^(?:domisili|alamat(?:\s+lengkap)?|tempat\s+tinggal|address|residence|lokasi)\s*[:\-]",
            ln,
            flags=re.IGNORECASE,
        ):
            segmen = ln
            # Gabungkan 1 baris lanjutan jika baris alamat terpotong (misal "... Kab.\nKendal")
            if idx + 1 < len(baris):
                nxt = baris[idx + 1]
                if (
                    ":" not in nxt
                    and "@" not in nxt
                    and not header_stop_re.match(nxt)
                    and len(nxt) <= 50
                    and (re.search(r"(?:kab\.?|kota|,)$", ln, flags=re.IGNORECASE) or len(ln) <= 65)
                ):
                    segmen = f"{ln} {nxt}"
            label_lines.append(segmen)
    if label_lines:
        zones.append("\n".join(label_lines).lower())

    # Zona 2: Header atas CV (sebelum seksi isi) + blok KONTAK / DATA PRIBADI + baris kontak (email/HP)
    section_re = re.compile(
        r"^(?:ringkasan(?:\s+profesional|\s+singkat)?|professional\s+summary|summary|"
        r"profil(?:\s+singkat|\s+profesional)?|profile|executive\s+profile|personal\s+profile|"
        r"tentang\s+saya|about\s+me|pengalaman(?:\s+kerja|\s+profesional|\s+organisasi)?|work\s+experience|"
        r"riwayat\s+pekerjaan|pendidikan|riwayat\s+pendidikan|education|keahlian(?:\s*&\s*kompetensi)?|"
        r"keahlian\s+teknis|keterampilan|kemampuan|skills|sertifikasi(?:\s*&\s*pelatihan)?|sertifikat|"
        r"certifications?|organisasi|penghargaan|penelitian|proyek|minat|hobi|referensi)$",
        re.IGNORECASE,
    )
    kontak_re = re.compile(
        r"^(?:kontak|contact|contact\s+information|informasi\s+kontak|data\s+pribadi(?:\s*&\s*kontak)?|"
        r"biodata|informasi\s+pribadi)$",
        re.IGNORECASE,
    )
    hp_re = re.compile(r"(?:\+?62[\s\-]?|0)8[\d\-\s]{7,15}")

    header_dan_kontak: list[str] = []
    # Ambil baris header atas sebelum seksi pertama (maks 8 baris)
    for ln in baris[:8]:
        if section_re.match(ln):
            break
        if not kontak_re.match(ln):
            header_dan_kontak.append(ln)

    # Ambil isi blok KONTAK / DATA PRIBADI di mana pun posisinya (misal sidebar kanan/kiri)
    i = 0
    while i < len(baris):
        if kontak_re.match(baris[i]):
            j = i + 1
            while j < len(baris) and j <= i + 8 and not section_re.match(baris[j]) and not kontak_re.match(baris[j]):
                header_dan_kontak.append(baris[j])
                j += 1
            i = j
        else:
            i += 1

    # Ambil baris kontak yang memuat email (@) atau nomor HP (menangani header kolom ke-2 pada CV 2 kolom)
    for ln in baris:
        if ("@" in ln or hp_re.search(ln)) and ln not in header_dan_kontak:
            header_dan_kontak.append(ln)

    if header_dan_kontak:
        zones.append("\n".join(header_dan_kontak).lower())

    # Zona 3: Frasa domisili eksplisit dalam kalimat (misal "berdomisili di Kudus") tanpa mengambil kota kantor/kampus
    self_dom = [
        m.group(0)
        for m in re.finditer(
            r"(?:berdomisili|domisili|tinggal|bertempat\s+tinggal)\s+(?:di\s+)?[^\n.;]{2,55}",
            cv_text.lower(),
        )
    ]
    if self_dom:
        zones.append("\n".join(self_dom))

    return zones


def _detect_education_level(teks: str) -> tuple[str, bool]:
    """Mendeteksi jenjang pendidikan tertinggi dari potongan teks (menghindari false positive 'data master')."""
    if not teks:
        return "Tidak Terdeteksi", False

    # S2: hanya istilah/gelar pascasarjana, bukan kata 'master' berdiri sendiri seperti 'data master'
    if re.search(
        r"\b(s[\-\s]?2|strata\s*2|magister|pascasarjana|postgraduate|"
        r"master(?:'s)?\s+(?:of|in|degree)|"
        r"m\.kom|m\.m|m\.sc|m\.a|mba|m\.ba|m\.t|m\.si|m\.pd|m\.eng|m\.ak|m\.h)\b",
        teks,
    ):
        return "S2", True

    if re.search(
        r"\b(s[\-\s]?1|d[\-\s]?4|strata\s*1|sarjana|bachelor(?:'s)?|undergraduate|b\.sc|b\.a|b\.eng|"
        r"s\.kom|s\.t|s\.e|s\.m|s\.pd|s\.h|s\.ak|s\.psi|s\.si|s\.sos|s\.tr\.?|universitas|institut|politeknik)\b",
        teks,
    ):
        if re.search(r"\b(d[\-\s]?3|diploma\s*(?:3|iii)|associate(?:'s)?|a\.md)\b", teks) and not re.search(
            r"\b(s[\-\s]?1|d[\-\s]?4|strata\s*1|sarjana|bachelor(?:'s)?|"
            r"s\.kom|s\.t|s\.e|s\.m|s\.pd|s\.h|s\.ak|s\.psi|s\.si|s\.sos|s\.tr\.?)\b",
            teks,
        ):
            return "D3", True
        return "D4/S1", True

    if re.search(r"\b(d[\-\s]?3|diploma\s*(?:3|iii)|associate(?:'s)?|a\.md)\b", teks):
        return "D3", True

    if re.search(
        r"\b(sma|smk|sman|smkn|stm|smea|slta|madrasah\s+aliyah|ma\s+negeri|high\s+school|vocational|sekolah\s+menengah)\b",
        teks,
    ):
        return "SMA/SMK", True

    return "Tidak Terdeteksi", False


def _extract_experience_section(teks_lower: str) -> tuple[str, bool]:
    """Mengekstrak potongan bagian pengalaman kerja dan menandai apakah header pengalaman ada."""
    exp_section_match = re.search(
        r"(?:work\s+experience|pengalaman\s+kerja|riwayat\s+pekerjaan|pengalaman\s+profesional|experience)"
        r"([\s\S]*?)"
        r"(?:\n\s*(?:education|pendidikan|academic|skills|professional\s+skills|keterampilan|keahlian|"
        r"certifications?|sertifikasi|sertifikat|organisasi|penghargaan|link\s+portfolio|referensi)\b|$)",
        teks_lower,
    )
    if exp_section_match:
        return exp_section_match.group(1), True

    # Fallback: seluruh teks CV kecuali blok Education
    tanpa_edu = re.sub(
        r"(?:education|pendidikan)[\s\S]*?(?:\n\s*(?:skills|keterampilan|work\s+experience|pengalaman)|$)",
        " ",
        teks_lower,
    )
    return tanpa_edu, False


_NON_NAME_HEADERS = {
    "curriculum vitae",
    "resume",
    "cv",
    "nama",
    "nama lengkap",
    "alamat",
    "nomor telepon",
    "no telepon",
    "no hp",
    "email",
    "kontak",
    "contact",
    "contact information",
    "profil",
    "profile",
    "executive profile",
    "personal profile",
    "ringkasan",
    "ringkasan profesional",
    "professional summary",
    "summary",
    "tentang saya",
    "about me",
    "data pribadi",
    "biodata",
    "informasi pribadi",
    "keahlian",
    "skills",
    "soft skills",
    "hard skills",
    "bahasa",
    "pengalaman kerja",
    "work experience",
    "pendidikan",
    "education",
    "sertifikasi",
    "sertifikat",
    "organisasi",
    "minat",
    "informasi kontak",
    "administrasi dan data",
}

_NON_NAME_WORDS = {
    "administrasi", "support", "staff", "admin", "sales", "marketing", "engineer",
    "operator", "mekanik", "security", "satpam", "teknisi", "supervisor", "leader",
    "data", "entry", "pelaporan", "dokumen", "kearsipan", "skill", "skills",
    "soft", "hard", "bahasa", "indonesia", "inggris", "microsoft", "excel",
    "word", "powerpoint", "google", "workspace", "toefl", "bnsp", "sertifikat",
    "sertifikasi", "organisasi", "kemahasiswaan", "sekretaris", "anggota",
    "ketelitian", "manajemen", "komunikasi", "teamwork", "lulusan", "ipk",
    "berpengalaman", "sarjana", "diploma", "universitas", "institut", "politeknik",
    "smk", "sma", "pt", "cv", "tbk", "jawa", "tengah", "semarang", "kudus",
    "surakarta", "solo", "boyolali", "magelang", "kendal", "banyumas",
}


def _ekstrak_nama_kandidat(cv_text: str, nama_fallback: str) -> str:
    """Mengambil nama kandidat secara bersih (mengabaikan simbol, header seksi, kontak, & kalimat panjang)."""
    m_nama = re.search(r"(?:nama(?:\s+lengkap)?)\s*[:\-]\s*([^\n]+)", cv_text, flags=re.IGNORECASE)
    if m_nama:
        kandidat = re.sub(r"^[\s/\\|•·\-_*#:\[\]]+|[\s\[\]]+$", "", m_nama.group(1)).strip()
        if kandidat:
            return kandidat[:60]

    baris = [ln.strip() for ln in cv_text.splitlines() if ln.strip()]
    for ln in baris[:35]:
        bersih = re.sub(r"^[\s/\\|•·\-_*#\[\]]+|[\s\[\]]+$", "", ln).strip()
        if not bersih:
            continue
        low = bersih.lower()
        # Lewati header bagian standar CV
        if low in _NON_NAME_HEADERS or re.sub(r"[^a-z\s]", "", low).strip() in _NON_NAME_HEADERS:
            continue
        # Lewati kontak (email, link, telepon >= 5 digit)
        if "@" in bersih or "http" in low or "www." in low:
            continue
        if len(re.findall(r"\d", bersih)) >= 5:
            continue
        # Lewati baris lokasi/alamat/kategori dengan pemisah '&', '|', ',', '/', '('
        if any(ch in bersih for ch in ("|", "&", "/", "(", ")", ":")):
            continue
        if "jawa tengah" in low or re.match(r"^(?:kab\.?|kota|jl\.?)\b", low):
            continue
        # Lewati kalimat deskriptif panjang (> 5 kata atau > 45 karakter atau kalimat berujung titik)
        words = bersih.split()
        if len(bersih) > 45 or len(words) > 5 or (bersih.endswith(".") and len(words) > 3):
            continue
        # Lewati kata non-nama (skill, jabatan, kategori)
        word_tokens = {re.sub(r"[^a-z]", "", w.lower()) for w in words}
        if word_tokens & _NON_NAME_WORDS:
            continue
        if len(re.findall(r"[a-zA-Z]", bersih)) < 2:
            continue
        return bersih[:60]

    return (baris[0][:60] if baris else nama_fallback)


def extract_rule_based(cv_text: str, nama_fallback: str = "Kandidat") -> dict[str, Any]:
    """
    Mengekstrak atribut terstruktur dari teks CV menggunakan regex dan kamus terkontrol.
    Membedakan secara tegas antara nilai 0 (atribut opsional tidak dimiliki) dan
    kosong/tidak terbaca (memicu status Perlu Verifikasi HRD pada atribut wajib).
    """
    teks_lower = cv_text.lower()

    # 1. Nama kandidat
    nama = _ekstrak_nama_kandidat(cv_text, nama_fallback)

    # 2. Nomor WhatsApp (format Indonesia: 08xx / +62 8xx / 628xx)
    m_wa = re.search(r"(?:\+?62[\s\-]?|0)8[\d\-\s]{7,15}", cv_text)
    whatsapp = re.sub(r"[\s\-]", "", m_wa.group(0)) if m_wa else "-"
    if whatsapp.startswith("0"):
        whatsapp_link = "https://wa.me/62" + whatsapp[1:]
    elif whatsapp.startswith("+62"):
        whatsapp_link = "https://wa.me/" + whatsapp[1:]
    elif whatsapp.startswith("62"):
        whatsapp_link = "https://wa.me/" + whatsapp
    else:
        whatsapp_link = "-"

    # 3. Gender (prioritas label eksplisit & peran pelamar; bebas false positive 'tim pengamanan pria')
    gender = _extract_gender(teks_lower)

    # 4. Domisili (prioritas: label Domisili/Alamat -> header & kontak -> frasa domisili eksplisit)
    #    Tabel 4: Jawa Tengah (termasuk Semarang, Jepara, Sukoharjo, dll.) = 1.0;
    #             Luar Jawa Tengah = 0.7 (tetap masuk pemeringkatan MARCOS); Kosong = Perlu Verifikasi HRD
    domisili_status = "kosong"
    domisili_skor = 0.0
    domisili_jateng = False
    domisili_label = "Tidak Tercantum"

    for zona in _extract_domisili_zones(cv_text):
        semarang_hit = [k for k in KOTA_SEMARANG_UTAMA if re.search(rf"\b{re.escape(k)}\b", zona)]
        jateng_hit = [k for k in KOTA_JATENG_LAIN if re.search(rf"\b{re.escape(k)}\b", zona)]
        luar_hit = [k for k in KOTA_LUAR_JATENG if re.search(rf"\b{re.escape(k)}\b", zona)]

        if semarang_hit:
            domisili_status = "jateng"
            domisili_skor = 1.0
            domisili_jateng = True
            domisili_label = "Semarang"
            break
        if jateng_hit:
            domisili_status = "jateng"
            domisili_skor = 1.0
            domisili_jateng = True
            domisili_label = jateng_hit[0].title()
            break
        if luar_hit:
            domisili_status = "luar_jateng"
            domisili_skor = 0.7
            domisili_jateng = False
            domisili_label = f"{luar_hit[0].title()} (Luar Jateng)"
            break

    # 5. Pendidikan tertinggi (prioritas di bagian PENDIDIKAN agar tidak tertimpa kata di pengalaman kerja)
    teks_pendidikan = _extract_education_section(teks_lower)
    pendidikan, pendidikan_terdeteksi = _detect_education_level(teks_pendidikan)
    pendidikan_dari_seksi = pendidikan_terdeteksi
    if not pendidikan_terdeteksi:
        pendidikan, pendidikan_terdeteksi = _detect_education_level(teks_lower)

    # 6. Durasi pengalaman kerja (tahun) dengan interval merging
    teks_pengalaman, ada_bagian_pengalaman = _extract_experience_section(teks_lower)

    bulan_map = {
        "jan": 1, "januari": 1, "january": 1,
        "feb": 2, "februari": 2, "february": 2,
        "mar": 3, "maret": 3, "march": 3,
        "apr": 4, "april": 4,
        "mei": 5, "may": 5,
        "jun": 6, "juni": 6, "june": 6,
        "jul": 7, "juli": 7, "july": 7,
        "agu": 8, "agst": 8, "agustus": 8, "aug": 8, "august": 8,
        "sep": 9, "sept": 9, "september": 9,
        "okt": 10, "oktober": 10, "oct": 10, "october": 10,
        "nov": 11, "november": 11,
        "des": 12, "desember": 12, "dec": 12, "december": 12,
    }
    bulan_pat = "|".join(sorted(bulan_map.keys(), key=len, reverse=True))
    token_tgl = rf"(?:(?P<b1>{bulan_pat})\s*(?:\d{{1,2}},?\s*)?)?(?P<y1>19\d{{2}}|20\d{{2}})"
    token_akhir = (
        rf"(?:(?P<present>sekarang|present|now|saat\s*ini|hingga\s*sekarang)|"
        rf"(?:(?:\d{{1,2}}\s+)?(?:(?P<b2>{bulan_pat})\s+)?(?P<y2>19\d{{2}}|20\d{{2}})))"
    )
    pola_rentang = rf"{token_tgl}\s*(?:[\-–—/]|s/?d|to|hingga|sampai)\s*{token_akhir}"

    now_dt = datetime.now()
    now_ym = now_dt.year * 12 + now_dt.month

    interval_bulan: list[tuple[int, int]] = []
    for m in re.finditer(pola_rentang, teks_pengalaman):
        y1 = int(m.group("y1"))
        b1 = bulan_map.get(m.group("b1") or "", 1)
        start_ym = y1 * 12 + b1

        if m.group("present"):
            end_ym = now_ym
        else:
            y2 = int(m.group("y2"))
            b2 = bulan_map.get(m.group("b2") or "", 12 if not m.group("b1") else b1)
            end_ym = y2 * 12 + b2

        dur_bulan = end_ym - start_ym
        if 0 < dur_bulan <= 20 * 12:
            interval_bulan.append((start_ym, end_ym))

    pengalaman_tahun = 0.0
    if interval_bulan:
        interval_bulan.sort()
        merged: list[list[int]] = [[interval_bulan[0][0], interval_bulan[0][1]]]
        for s, e in interval_bulan[1:]:
            if s <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        total_bulan = sum(e - s for s, e in merged)
        pengalaman_tahun = min(round(total_bulan / 12.0, 1), 15.0)

    # Klaim eksplisit "X tahun pengalaman"
    m_exp = re.findall(r"(\d+(?:[.,]\d+)?)\s*\+?\s*(?:tahun|years?|yrs?)\b", teks_lower)
    if m_exp:
        klaim_tahun = min(max(float(x.replace(",", ".")) for x in m_exp), 15.0)
        if pengalaman_tahun == 0.0 or (klaim_tahun > pengalaman_tahun and not interval_bulan):
            pengalaman_tahun = klaim_tahun
        elif ("tentang saya" in teks_lower or "summary" in teks_lower) and pengalaman_tahun <= 1.5 and klaim_tahun >= 2.0:
            pengalaman_tahun = klaim_tahun

    # Jika ada bagian pengalaman kerja berisi teks tetapi tanggal tidak terbaca (0 tahun)
    teks_exp_bersih = re.sub(r"\s+", " ", teks_pengalaman).strip()
    is_fresh_grad_explicit = bool(
        re.search(r"\b(fresh\s+graduate|lulusan\s+baru|belum\s+memiliki\s+pengalaman|0\s+tahun)\b", teks_lower)
    )
    pengalaman_perlu_verifikasi = (
        ada_bagian_pengalaman
        and len(teks_exp_bersih) > 40
        and pengalaman_tahun == 0.0
        and not is_fresh_grad_explicit
    )

    # 7. Sertifikasi yang terdeteksi
    sertifikasi = [s for s in KAMUS_SERTIFIKASI if re.search(rf"\b{re.escape(s)}\b", teks_lower)]

    return {
        "nama": nama,
        "whatsapp": whatsapp,
        "whatsapp_link": whatsapp_link,
        "gender": gender,
        "domisili": domisili_label,
        "domisili_status": domisili_status,
        "domisili_skor": domisili_skor,
        "domisili_jateng": domisili_jateng,
        "pendidikan": pendidikan,
        "pendidikan_terdeteksi": pendidikan_terdeteksi,
        "skor_pendidikan": SKALA_PENDIDIKAN[pendidikan],
        "pengalaman_tahun": round(pengalaman_tahun, 2),
        "pengalaman_perlu_verifikasi": pengalaman_perlu_verifikasi,
        "teks_pengalaman": teks_exp_bersih[:2000],
        "bidang_pengalaman_sesuai": None,  # None = otomatis via kamus; True/False = konfirmasi eksplisit HRD
        "hrd_terverifikasi": False,
        "sertifikasi": sertifikasi,
        "jumlah_sertifikasi": len(sertifikasi),
    }


# ---------------------------------------------------------------------------
# Tahap 2B: Cabang B - Chunk-Aware Pretrained Multilingual Sentence-BERT
# (Murni Multilingual Sentence-BERT, verifikasi tokenizer <= 128 token)
# ---------------------------------------------------------------------------
class SemanticMatcher:
    MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
    MAX_TOKENS = 128
    MAX_WORDS_INITIAL = 70

    def __init__(self) -> None:
        if SentenceTransformer is None:
            raise RuntimeError(
                "Paket 'sentence-transformers' belum terpasang. "
                "Prototipe ini membutuhkan Multilingual Sentence-BERT untuk pencocokan semantik. "
                "Jalankan: pip install sentence-transformers"
            )
        print(f"[INFO] Memuat model pretrained lokal: {self.MODEL_NAME} (tanpa fine-tuning)...")
        self.model = SentenceTransformer(self.MODEL_NAME)
        self.tokenizer = self.model.tokenizer
        self.mode = "sbert"

    def _count_tokens(self, text: str) -> int:
        return len(self.tokenizer(text, add_special_tokens=True, truncation=False, verbose=False)["input_ids"])

    def _split_chunk_by_token_limit(self, text: str, max_tokens: int = MAX_TOKENS) -> list[str]:
        """Memastikan setiap potongan teks benar-benar <= 128 token setelah subword tokenization."""
        if not text.strip():
            return []
        if self._count_tokens(text) <= max_tokens:
            return [text]

        words = text.split()
        if len(words) <= 1:
            # Kata tunggal sangat panjang: biarkan tokenizer memotong aman saat encode
            return [text]

        hasil: list[str] = []
        buf: list[str] = []
        for w in words:
            kandidat = " ".join(buf + [w])
            if buf and self._count_tokens(kandidat) > max_tokens:
                hasil.append(" ".join(buf))
                buf = [w]
            else:
                buf.append(w)
        if buf:
            hasil.append(" ".join(buf))
        return hasil

    def chunk_text_verified(
        self,
        text: str,
        max_words: int = MAX_WORDS_INITIAL,
        max_tokens: int = MAX_TOKENS,
    ) -> list[str]:
        """
        Memecah teks menjadi potongan <= 70 kata, lalu memverifikasi panjang tiap chunk
        dengan tokenizer bawaan model agar tidak melebihi batas 128 token.
        """
        baris = [ln.strip(" \t•-") for ln in text.splitlines() if ln.strip()]
        coarse_chunks: list[str] = []
        buf: list[str] = []
        word_count = 0

        for ln in baris:
            w = len(ln.split())
            if buf and word_count + w > max_words:
                coarse_chunks.append(" ".join(buf))
                buf = [ln]
                word_count = w
            else:
                buf.append(ln)
                word_count += w
        if buf:
            coarse_chunks.append(" ".join(buf))

        if not coarse_chunks:
            coarse_chunks = [text.strip()] if text.strip() else []

        verified_chunks: list[str] = []
        for ch in coarse_chunks:
            verified_chunks.extend(self._split_chunk_by_token_limit(ch, max_tokens=max_tokens))

        return verified_chunks or [text]

    def _encode_job_description(self, job_desc: str) -> np.ndarray:
        """
        Mengenkode deskripsi pekerjaan. Jika panjang JD > 128 token, JD dipecah,
        embedding tiap potongan dirata-ratakan, lalu dinormalisasi ulang (L2) menjadi satu vektor acuan.
        """
        jd_chunks = self.chunk_text_verified(job_desc)
        emb_jd = self.model.encode(jd_chunks, normalize_embeddings=True)
        if len(jd_chunks) == 1:
            return emb_jd[0]
        mean_vec = np.mean(emb_jd, axis=0)
        norm = float(np.linalg.norm(mean_vec))
        return mean_vec / norm if norm > 0 else mean_vec

    def similarity_sbert_detail(self, cv_text: str, job_desc: str) -> dict[str, Any]:
        """
        Menghitung Cosine Similarity chunk-aware Sentence-BERT:
        - CV dipecah menjadi chunk <= 70 kata & diverifikasi <= 128 token
        - Jika hanya 1 chunk: skor mengambil nilai chunk tunggal tersebut tanpa dibagi 2
        - Jika >= 2 chunk: skor = top-2 mean Cosine Similarity
        - Clipping [0, 1] melalui max(0.0, skor) sebelum masuk MARCOS
        """
        chunks = self.chunk_text_verified(cv_text)
        emb_chunks = self.model.encode(chunks, normalize_embeddings=True)
        emb_job = self._encode_job_description(job_desc)

        sims = [float(np.dot(vec, emb_job)) for vec in emb_chunks]
        if len(sims) == 1:
            raw_agg = sims[0]
        else:
            top2 = sorted(sims, reverse=True)[:2]
            raw_agg = float(np.mean(top2))

        skor_clipped = max(0.0, round(raw_agg, 4))
        return {
            "skor": skor_clipped,
            "jumlah_chunk": len(chunks),
            "skor_max_chunk": max(0.0, round(max(sims), 4)) if sims else 0.0,
        }

    def similarity_sbert(self, cv_text: str, job_desc: str) -> float:
        return float(self.similarity_sbert_detail(cv_text, job_desc)["skor"])


# ---------------------------------------------------------------------------
# Tahap 3 & 4A: Filter Hard Requirements & Deteksi Status Perlu Verifikasi HRD
# ---------------------------------------------------------------------------
def _cek_kata_kunci_bidang(teks_pengalaman: str, kata_kunci_bidang: list[str]) -> list[str]:
    teks_l = (teks_pengalaman or "").lower()
    return [kw for kw in kata_kunci_bidang if re.search(rf"\b{re.escape(kw.lower())}\b", teks_l)]


def check_hard_requirements(extracted: dict[str, Any], pos_cfg: dict[str, Any]) -> dict[str, Any]:
    """
    Mengevaluasi Hard Requirements dan aturan deteksi atribut kosong / pengalaman bidang spesifik.
    Mengembalikan status:
    - "lolos"            : Memenuhi seluruh syarat wajib -> masuk matriks MARCOS
    - "perlu_verifikasi" : Ada atribut wajib kosong/tidak terbaca atau bidang pengalaman perlu konfirmasi HRD
    - "gagal"            : Terverifikasi tidak memenuhi syarat wajib -> dikeluarkan dari matriks MARCOS
    """
    hard_rules = pos_cfg.get("hard_requirements", {})
    alasan_gagal: list[str] = []
    alasan_verifikasi: list[str] = []
    bidang_hits: list[str] = []

    hrd_done = bool(extracted.get("hrd_terverifikasi", False))

    # 1. Pendidikan (min / max)
    pend_label = extracted.get("pendidikan", "Tidak Terdeteksi")
    pend_skor = SKALA_PENDIDIKAN.get(pend_label, 0.0)
    pend_terdeteksi = pend_label != "Tidak Terdeteksi" and pend_skor > 0.0

    min_pend = hard_rules.get("min_pendidikan")
    max_pend = hard_rules.get("max_pendidikan")
    if not pend_terdeteksi:
        alasan_verifikasi.append("Pendidikan terakhir tidak terdeteksi di teks CV (konfirmasi oleh HRD)")
    else:
        if min_pend:
            min_skor = SKALA_PENDIDIKAN.get(min_pend, 1.0)
            if pend_skor < min_skor:
                alasan_gagal.append(f"Pendidikan ({pend_label}) di bawah syarat minimal ({min_pend})")
        if max_pend:
            max_skor = SKALA_PENDIDIKAN.get(max_pend, 4.0)
            if pend_skor > max_skor:
                alasan_gagal.append(f"Pendidikan ({pend_label}) melebihi kualifikasi posisi (maks. {max_pend})")

    # 2. Domisili (Jawa Tengah = 1.0, Luar Jawa Tengah = 0.7 -> tetap masuk MARCOS;
    #    jika domisili tidak tercantum di CV -> Perlu Verifikasi HRD)
    dom_status = extracted.get("domisili_status")
    if dom_status is None:
        dom_status = "jateng" if extracted.get("domisili_jateng") else "kosong"

    if dom_status == "kosong":
        alasan_verifikasi.append("Domisili tidak tercantum di teks CV (konfirmasi Jawa Tengah atau luar Jawa Tengah oleh HRD)")
    elif hard_rules.get("wajib_domisili_jateng") and dom_status == "luar_jateng":
        alasan_gagal.append(f"Domisili terdeteksi di luar Jawa Tengah ({extracted.get('domisili', '-')})")

    # 4. Gender (Security Pria / Wanita: jika tidak tertulis di CV, ditetapkan otomatis sesuai posisi
    #    dan tidak memicu Perlu Verifikasi HRD; hanya gugur bila eksplisit berlawanan jenis)
    wajib_gender = hard_rules.get("wajib_gender")
    if wajib_gender:
        gender = extracted.get("gender")
        if gender is None or gender == "":
            extracted["gender"] = wajib_gender.lower()
        elif gender.lower() != wajib_gender.lower():
            alasan_gagal.append(f"Jenis kelamin ({gender}) tidak sesuai syarat posisi ({wajib_gender})")

    # 5. Pengalaman kerja & aturan deterministik bidang pengalaman spesifik
    exp_thn = float(extracted.get("pengalaman_tahun", 0.0) or 0.0)
    exp_perlu_verif = bool(extracted.get("pengalaman_perlu_verifikasi", False)) and not hrd_done

    if exp_perlu_verif:
        alasan_verifikasi.append("Bagian pengalaman kerja ditemukan tetapi rentang tanggal tidak terbaca (konfirmasi durasi)")

    if hard_rules.get("wajib_pengalaman"):
        if exp_thn <= 0.0 and not exp_perlu_verif:
            alasan_gagal.append("Belum memiliki pengalaman kerja (posisi mewajibkan berpengalaman)")
        elif exp_thn > 0.0 and hard_rules.get("wajib_bidang_pengalaman"):
            kata_kunci = pos_cfg.get("kata_kunci_bidang", [])
            label_bidang = hard_rules.get("label_bidang_pengalaman") or "bidang terkait"
            bidang_hits = _cek_kata_kunci_bidang(extracted.get("teks_pengalaman", ""), kata_kunci)

            konfirmasi_hrd = extracted.get("bidang_pengalaman_sesuai")
            if konfirmasi_hrd is False:
                alasan_gagal.append(f"Pengalaman kerja terkonfirmasi HRD tidak sesuai bidang {label_bidang}")
            elif konfirmasi_hrd is True:
                pass
            elif len(bidang_hits) == 0:
                alasan_verifikasi.append(
                    f"Pengalaman {exp_thn} thn terdeteksi, namun peran bidang {label_bidang} belum terbaca otomatis di riwayat kerja"
                )

    # 6. Sertifikasi wajib (jika ada di konfigurasi)
    wajib_sert = hard_rules.get("wajib_sertifikasi") or []
    sert_kandidat = [s.lower() for s in (extracted.get("sertifikasi") or [])]
    for s in wajib_sert:
        if s.lower() not in sert_kandidat:
            alasan_gagal.append(f"Tidak memiliki sertifikasi wajib: {s.upper()}")

    # Penentuan status akhir: kegagalan terverifikasi selalu diprioritaskan; lalu perlu verifikasi; lalu lolos
    if alasan_gagal:
        status = "gagal"
    elif alasan_verifikasi:
        status = "perlu_verifikasi"
    else:
        status = "lolos"

    return {
        "status": status,
        "lolos_hard_req": status == "lolos",
        "perlu_verifikasi": status == "perlu_verifikasi",
        "alasan_gagal": alasan_gagal,
        "alasan_verifikasi": alasan_verifikasi,
        "bidang_keyword_hits": bidang_hits,
    }


# ---------------------------------------------------------------------------
# Konversi Atribut Hybrid NLP ke Nilai Numerik Matriks MARCOS (Tabel 4)
# ---------------------------------------------------------------------------
def hitung_skor_sertifikasi(sertifikasi_kandidat: list[str], pos_cfg: dict[str, Any]) -> float:
    """
    Skala Tabel 4:
    - 0.0: Tidak ada sertifikasi relevan
    - 0.5: 1 sertifikasi pendukung relevan
    - 1.0: >= 2 sertifikasi relevan ATAU memiliki sertifikasi utama posisi (mis. sertifikasi IT utama/K3/Gada Pratama)
    """
    sert_lower = {s.strip().lower() for s in (sertifikasi_kandidat or []) if s.strip()}
    if not sert_lower:
        return 0.0

    relevan_cfg = [s.lower() for s in (pos_cfg.get("sertifikasi_relevan") or [])]
    utama_cfg = [s.lower() for s in (pos_cfg.get("sertifikasi_utama") or [])]

    if relevan_cfg:
        cocok = [s for s in sert_lower if s in relevan_cfg]
    else:
        cocok = list(sert_lower)

    if not cocok:
        return 0.0
    if any(s in utama_cfg for s in cocok) or len(cocok) >= 2:
        return 1.0
    return 0.5


def ambil_nilai_kriteria(
    kriteria_item: dict[str, Any],
    extracted: dict[str, Any],
    skor_semantik: float,
    pos_cfg: dict[str, Any],
) -> float:
    """Mengonversi hasil Hybrid NLP menjadi nilai numerik x_ij sesuai skala Tabel 4."""
    sumber = kriteria_item["sumber"]
    ai_bound = float(kriteria_item.get("ai", 1.0))

    if sumber == "rule_based_pendidikan":
        pend_skor = float(SKALA_PENDIDIKAN.get(extracted.get("pendidikan", "Tidak Terdeteksi"), 0.0))
        return round(min(pend_skor, ai_bound), 4)

    if sumber == "rule_based_pengalaman":
        cap_exp = float(pos_cfg.get("cap_pengalaman_tahun", ai_bound))
        exp_val = max(0.0, float(extracted.get("pengalaman_tahun", 0.0) or 0.0))
        return round(min(exp_val, cap_exp), 4)

    if sumber == "rule_based_domisili":
        dom_status = extracted.get("domisili_status")
        if dom_status in ("jateng", "semarang", "jateng_lain"):
            return 1.0
        if dom_status == "luar_jateng":
            return 0.7
        if extracted.get("domisili_jateng"):
            return 1.0
        return 0.0

    if sumber == "rule_based_sertifikasi":
        return hitung_skor_sertifikasi(extracted.get("sertifikasi") or [], pos_cfg)

    if sumber == "semantic_similarity":
        # Clipping [0, 1] dan batas atas AI = 0.85 sesuai Tabel 4
        return round(min(ai_bound, max(0.0, float(skor_semantik))), 4)

    raise ValueError(f"Sumber kriteria tidak dikenal: {sumber}")


# ---------------------------------------------------------------------------
# Tahap 4B: Adaptasi Reference-Bounded MARCOS (7 Langkah, Stević et al., 2020)
# ---------------------------------------------------------------------------
@dataclass
class MarcosResult:
    matriks_awal: pd.DataFrame
    matriks_normalisasi: pd.DataFrame
    matriks_terbobot: pd.DataFrame
    matriks_kesenjangan: pd.DataFrame
    hasil_akhir: pd.DataFrame


def calculate_marcos(
    nama_kandidat: list[str],
    matriks_x: np.ndarray,
    kriteria_cfg: list[dict[str, Any]],
) -> MarcosResult:
    """
    Implementasi penuh 7 langkah Reference-Bounded MARCOS (Adaptasi Stević et al., 2020):
    1. Matriks keputusan awal (m kandidat lolos x n kriteria)
    2. Matriks keputusan diperluas (X) dengan baris AAI dan AI tetap spesifik per posisi (Tabel 4)
    3. Normalisasi matriks (N): benefit n_ij = x_ij / x_ai, cost n_ij = x_ai / x_ij
    4. Matriks terbobot (V): v_ij = n_ij * w_j serta jumlah terbobot S_i, S_aai, S_ai
    5. Derajat utilitas K_i^- = S_i / S_aai dan K_i^+ = S_i / S_ai
    6. Fungsi utilitas f(K_i^-), f(K_i^+), dan fungsi utilitas kompromi f(K_i)
    7. Pemeringkatan alternatif + transparansi kesenjangan terbobot (v_ai - v_ij)

    Berlaku konsisten untuk 1 CV maupun batch (mencegah rank reversal & bebas pembagian nol).
    """
    kode_kolom = [c["kode"] for c in kriteria_cfg]
    n = len(kriteria_cfg)

    if len(nama_kandidat) == 0:
        empty_df = pd.DataFrame(columns=kode_kolom)
        empty_hasil = pd.DataFrame(columns=["Kandidat", "S_i", "K_minus", "K_plus", "f_K_minus", "f_K_plus", "f_K_i"])
        return MarcosResult(
            matriks_awal=empty_df,
            matriks_normalisasi=empty_df,
            matriks_terbobot=empty_df,
            matriks_kesenjangan=empty_df,
            hasil_akhir=empty_hasil,
        )

    bobot = np.array([float(c["bobot"]) for c in kriteria_cfg], dtype=float)
    bobot = bobot / bobot.sum()
    tipe = [c["tipe"].lower() for c in kriteria_cfg]

    # Langkah 1 & 2: Bentuk matriks X diperluas dengan AAI dan AI tetap (Tabel 4)
    X = np.array(matriks_x, dtype=float).reshape(len(nama_kandidat), n)
    aai = np.array([float(c["aai"]) for c in kriteria_cfg], dtype=float)
    ai = np.array([float(c["ai"]) for c in kriteria_cfg], dtype=float)

    X_ext = np.vstack([aai, X, ai])
    index_ext = ["AAI"] + nama_kandidat + ["AI"]
    m = len(nama_kandidat)

    # Langkah 3: Normalisasi matriks diperluas (N)
    N_ext = np.zeros_like(X_ext, dtype=float)
    for j in range(n):
        if tipe[j] == "benefit":
            # x_ai > 0 di seluruh kriteria benefit -> bebas pembagian nol meski x_ij = 0
            N_ext[:, j] = X_ext[:, j] / ai[j]
        else:
            N_ext[:, j] = ai[j] / np.maximum(X_ext[:, j], 1e-9)

    # Langkah 4: Matriks terbobot (V) dan jumlah terbobot S_i
    V_ext = N_ext * bobot
    S_ext = V_ext.sum(axis=1)
    S_aai = max(float(S_ext[0]), 1e-9)
    S_cand = np.maximum(S_ext[1 : m + 1], 1e-9)
    S_ai = max(float(S_ext[-1]), 1e-9)

    # Langkah 5: Derajat utilitas K_i^- dan K_i^+
    K_minus = S_cand / S_aai
    K_plus = S_cand / S_ai

    # Langkah 6: Fungsi utilitas f(K_i^-), f(K_i^+), dan f(K_i)
    f_K_minus = K_plus / (K_plus + K_minus)
    f_K_plus = K_minus / (K_plus + K_minus)
    denom = 1.0 + (1.0 - f_K_plus) / f_K_plus + (1.0 - f_K_minus) / f_K_minus
    f_K = (K_plus + K_minus) / denom

    # Kesenjangan terbobot terhadap Solusi Ideal: delta_v_ij = v_ai - v_ij
    V_ai = V_ext[-1, :]
    V_cand = V_ext[1 : m + 1, :]
    Gap_cand = np.maximum(V_ai - V_cand, 0.0)

    hasil_df = pd.DataFrame({
        "Kandidat": nama_kandidat,
        "S_i": np.round(S_cand, 4),
        "K_minus": np.round(K_minus, 4),
        "K_plus": np.round(K_plus, 4),
        "f_K_minus": np.round(f_K_minus, 4),
        "f_K_plus": np.round(f_K_plus, 4),
        "f_K_i": np.round(f_K, 4),
    })

    return MarcosResult(
        matriks_awal=pd.DataFrame(np.round(X_ext, 4), index=index_ext, columns=kode_kolom),
        matriks_normalisasi=pd.DataFrame(np.round(N_ext, 4), index=index_ext, columns=kode_kolom),
        matriks_terbobot=pd.DataFrame(np.round(V_ext, 4), index=index_ext, columns=kode_kolom),
        matriks_kesenjangan=pd.DataFrame(np.round(Gap_cand, 4), index=nama_kandidat, columns=kode_kolom),
        hasil_akhir=hasil_df,
    )


# ---------------------------------------------------------------------------
# Tahap 5: Lapisan Aturan Bisnis - 4 Kategori, Analisis Kesenjangan, & Saran
# ---------------------------------------------------------------------------
def klasifikasi_kategori(
    skor_fki: float | None,
    status_syarat: str,
    ambang: dict[str, float],
) -> str:
    if status_syarat == "perlu_verifikasi":
        return "Perlu Verifikasi HRD"
    if status_syarat == "gagal" or skor_fki is None:
        return "Tidak Direkomendasikan (Gagal Syarat Wajib)"
    if skor_fki >= ambang["sangat_direkomendasikan"]:
        return "Sangat Direkomendasikan"
    if skor_fki >= ambang["direkomendasikan"]:
        return "Direkomendasikan"
    if skor_fki >= ambang["dapat_dipertimbangkan"]:
        return "Dapat Dipertimbangkan"
    return "Tidak Direkomendasikan"


PELATIHAN_KHUSUS_MAP: dict[str, str] = {
    "administrasi_support": "Pembekalan pengarsipan digital dan pengolahan data Microsoft Office.",
    "technical_support": "Pelatihan penguatan troubleshooting perangkat, database SQL dasar, sistem operasi, jaringan dasar, dan alur helpdesk/ticketing.",
    "sales_marketing": "Pelatihan teknik komunikasi penjualan ritel, negosiasi pelanggan, dan pengelolaan pencapaian target.",
    "security_pria": "Pelatihan dasar pengamanan serta sertifikasi Gada Pratama.",
    "security_wanita": "Pelatihan dasar pengamanan serta sertifikasi Gada Pratama.",
}


def analisis_rekomendasi_mcda(
    posisi_key: str,
    kriteria_cfg: list[dict[str, Any]],
    norm_values: list[float] | None,
    gap_values: list[float] | None,
    extracted: dict[str, Any],
    status_syarat: str,
    alasan_gagal: list[str],
    alasan_verifikasi: list[str],
    kategori: str,
    pos_cfg: dict[str, Any],
) -> dict[str, Any]:
    """
    Lapisan aturan bisnis sistem di atas keluaran MARCOS:
    - Dekomposisi keunggulan dan kesenjangan terbobot (v_ai - v_ij) secara kontekstual
    - Penyusunan saran tindak lanjut (wawancara, talent pool, pelatihan khusus, atau verifikasi HRD)
    """
    base_training = PELATIHAN_KHUSUS_MAP.get(posisi_key, "Pembekalan kompetensi dasar sesuai kebutuhan posisi.")

    if status_syarat == "perlu_verifikasi":
        return {
            "keunggulan": [],
            "kesenjangan": [],
            "celah_utama": "Menunggu konfirmasi atribut wajib oleh HRD",
            "tindak_lanjut": (
                "Klik Verifikasi & Koreksi untuk memastikan data dari isi asli CV sebelum kandidat masuk pemeringkatan."
            ),
            "saran_pelatihan": "",
        }

    if status_syarat == "gagal":
        return {
            "keunggulan": [],
            "kesenjangan": [],
            "celah_utama": "Tidak memenuhi syarat wajib posisi",
            "tindak_lanjut": (
                "Kandidat tidak masuk pemeringkatan karena belum memenuhi syarat wajib. "
                "Gunakan Koreksi Data bila terjadi kesalahan baca pada CV."
            ),
            "saran_pelatihan": f"Pembinaan prasyarat sebelum melamar kembali: {base_training}",
        }

    keunggulan: list[str] = []
    kesenjangan: list[dict[str, Any]] = []
    hard_req = pos_cfg.get("hard_requirements", {})
    wajib_pengalaman = bool(hard_req.get("wajib_pengalaman", False))
    exp_thn = float(extracted.get("pengalaman_tahun", 0.0) or 0.0)
    pend_txt = str(extracted.get("pendidikan", "") or "").strip()
    sertifikasi_list = extracted.get("sertifikasi") or []
    norm_list = norm_values or []
    gap_list = gap_values or []

    for j, k in enumerate(kriteria_cfg):
        rasio = float(norm_list[j]) if j < len(norm_list) else 0.0
        gap_v = float(gap_list[j]) if j < len(gap_list) else 0.0
        persen = round(min(max(rasio, 0.0), 1.0) * 100)
        sumber = k.get("sumber", "")

        if rasio >= 0.85:
            keunggulan.append(k["nama"])
            continue

        is_gap = False
        gap_note = f"{k['nama']} masih perlu ditingkatkan"

        if sumber == "rule_based_pengalaman":
            if not wajib_pengalaman:
                if exp_thn < 1.0 and rasio < 0.55:
                    is_gap = True
                    gap_note = f"Pengalaman kerja masih awal ({exp_thn} thn)"
            else:
                min_exp_target = 1.0
                if exp_thn < min_exp_target and rasio < 0.60:
                    is_gap = True
                    gap_note = f"Durasi pengalaman masih singkat ({exp_thn} thn)"
        elif sumber == "rule_based_pendidikan":
            if rasio < 0.55:
                is_gap = True
                gap_note = (
                    f"Pendidikan ({pend_txt}) masih di bawah jenjang ideal posisi"
                    if pend_txt and pend_txt != "Tidak Terdeteksi"
                    else "Pendidikan masih di bawah jenjang ideal posisi"
                )
        elif sumber == "semantic_similarity":
            if rasio < 0.55:
                is_gap = True
                gap_note = "Kecocokan pengalaman & skill dengan deskripsi posisi masih rendah"
        elif sumber == "rule_based_sertifikasi":
            if len(sertifikasi_list) == 0 and kategori != "Sangat Direkomendasikan" and rasio < 0.55:
                is_gap = True
                gap_note = f"{k['nama']} belum tercantum"
        elif sumber == "rule_based_domisili":
            # Domisili 0.7 (Luar Jawa Tengah) tetap masuk pemeringkatan namun dicatat sebagai pertimbangan penempatan
            if rasio < 0.75:
                is_gap = True
                gap_note = "Domisili di luar Jawa Tengah (konfirmasi kesiapan penempatan)"
        else:
            if rasio < 0.55:
                is_gap = True

        if is_gap:
            kesenjangan.append({
                "kode": k["kode"],
                "nama": k["nama"],
                "persen": persen,
                "gap_v": round(gap_v, 4),
                "label": gap_note,
            })

    # Urutkan dari selisih terbobot (v_ai - v_ij) terbesar
    kesenjangan.sort(key=lambda item: item["gap_v"], reverse=True)
    celah_teks = (
        "; ".join(c["label"] for c in kesenjangan[:2])
        if kesenjangan
        else "Tidak ada kesenjangan berarti"
    )

    saran_pelatihan = ""
    if kategori == "Sangat Direkomendasikan":
        tindak_lanjut = (
            "Prioritaskan penjadwalan wawancara teknis dan HRD melalui tautan WhatsApp serta verifikasi berkas pendukung."
        )
        if kesenjangan:
            saran_pelatihan = "Catatan wawancara: lakukan pendalaman ringan atau rencana onboarding pada aspek celah di atas."
    elif kategori == "Direkomendasikan":
        tindak_lanjut = (
            "Undang ke tahap wawancara awal untuk konfirmasi kecocokan tugas dan kesiapan penempatan."
        )
        if kesenjangan:
            saran_pelatihan = f"Fokus pembekalan awal: {base_training}"
    elif kategori == "Dapat Dipertimbangkan":
        tindak_lanjut = (
            "Simpan sebagai kandidat cadangan atau arahkan ke program pelatihan khusus sebelum penempatan."
        )
        saran_pelatihan = f"Rekomendasi pelatihan khusus: {base_training}"
    else:
        tindak_lanjut = (
            "Belum memenuhi ambang rekomendasi posisi saat ini. Arahkan ke pembinaan dasar sebelum penempatan, "
            "atau tinjau bobot kriteria pada Mode Operasional apabila prioritas rekrutmen berubah."
        )
        saran_pelatihan = f"Rekomendasi pelatihan penguatan: {base_training}"

    return {
        "keunggulan": keunggulan,
        "kesenjangan": kesenjangan,
        "celah_utama": celah_teks,
        "tindak_lanjut": tindak_lanjut,
        "saran_pelatihan": saran_pelatihan,
    }


# ---------------------------------------------------------------------------
# Generator Contoh Simulasi Cepat (4 Profil: Kuat, Menengah, Perlu Verifikasi, Gagal)
# ---------------------------------------------------------------------------
def buat_sample_umum(posisi_key: str, nama_posisi: str) -> list[dict[str, str]]:
    """Menyediakan 4 profil CV simulasi untuk memperlihatkan seluruh alur Tahap 1-5 termasuk Perlu Verifikasi HRD."""
    contoh_khusus: dict[str, list[dict[str, str]]] = {
        "technical_support": [
            {
                "file": "Simulasi_A_Technical_Support_Semarang.pdf",
                "teks": (
                    "Nama: Andi Pratama\nJenis Kelamin: Pria\nDomisili: Semarang, Jawa Tengah\n"
                    "WhatsApp: 0812-3456-7890\nPendidikan: S1 Teknik Informatika\n"
                    "Work Experience:\n"
                    "IT Technical Support - PT Nusantara Tech (Jan 2022 - Sekarang)\n"
                    "Menangani troubleshooting hardware dan software komputer, instalasi sistem operasi Windows dan Linux, "
                    "jaringan LAN TCP/IP Mikrotik, database SQL, dan tiket helpdesk pengguna.\n"
                    "Sertifikasi: MTCNA, Mikrotik, BNSP"
                ),
            },
            {
                "file": "Simulasi_B_Technical_Support_Solo.pdf",
                "teks": (
                    "Nama: Budi Santoso\nJenis Kelamin: Pria\nDomisili: Surakarta, Jawa Tengah\n"
                    "WhatsApp: 0857-2222-3333\nPendidikan: S1 Sistem Informasi\n"
                    "Work Experience:\n"
                    "Junior IT Support - CV Maju Jaya (Jan 2024 - Jun 2025)\n"
                    "Instalasi komputer kantor, perawatan printer, dan bantuan pengguna dasar.\n"
                    "Sertifikasi: -"
                ),
            },
            {
                "file": "Simulasi_C_Technical_Support_Domisili_Kosong.pdf",
                "teks": (
                    "Nama: Citra Lestari\nJenis Kelamin: Wanita\n"
                    "WhatsApp: 0813-4455-6677\nPendidikan: S1 Teknik Komputer\n"
                    "Work Experience:\n"
                    "Helpdesk Support - PT Digital Solusi (Feb 2023 - Sekarang)\n"
                    "Penanganan tiket kendala aplikasi, troubleshooting laptop, dan pemeliharaan jaringan kantor.\n"
                    "Sertifikasi: CCNA"
                ),
            },
            {
                "file": "Simulasi_D_Technical_Support_Gagal_Syarat.pdf",
                "teks": (
                    "Nama: Doni Wijaya\nJenis Kelamin: Pria\nDomisili: Bandung, Jawa Barat\n"
                    "WhatsApp: 0821-8888-9999\nPendidikan: D3 Manajemen\n"
                    "Work Experience:\n"
                    "Staf Gudang - PT Logistik (2023 - 2024)\n"
                    "Pencatatan stok barang gudang harian.\n"
                    "Sertifikasi: -"
                ),
            },
        ],
        "security_pria": [
            {
                "file": "Simulasi_A_Security_Pria_Semarang.pdf",
                "teks": (
                    "Nama: Teguh Wibowo\nJenis Kelamin: Pria\nDomisili: Semarang, Jawa Tengah\n"
                    "WhatsApp: 0812-9000-1111\nPendidikan: SMA/SMK\n"
                    "Pengalaman Kerja:\n"
                    "Satpam Security - PT Kawasan Industri Semarang (Jan 2023 - Sekarang)\n"
                    "Patroli keamanan pabrik, penjagaan gerbang, pemeriksaan tamu dan kendaraan, monitoring CCTV, tanggap darurat.\n"
                    "Sertifikasi: Gada Pratama, K3"
                ),
            },
            {
                "file": "Simulasi_B_Security_Pria_Kendal.pdf",
                "teks": (
                    "Nama: Hendra Kusuma\nJenis Kelamin: Pria\nDomisili: Kendal, Jawa Tengah\n"
                    "WhatsApp: 0856-9000-2222\nPendidikan: SMK Teknik Otomotif\n"
                    "Pengalaman Kerja:\n"
                    "Petugas Keamanan - Toko Grosir (Jan 2025 - Sekarang)\n"
                    "Menjaga area parkir dan ketertiban pengunjung.\n"
                    "Sertifikasi: -"
                ),
            },
            {
                "file": "Simulasi_C_Security_Gender_Kosong.pdf",
                "teks": (
                    "Nama: Raka Pratama\nDomisili: Semarang, Jawa Tengah\n"
                    "WhatsApp: 0813-9000-3333\nPendidikan: SMA Negeri 3\n"
                    "Pengalaman Kerja:\n"
                    "Security Guard - Hotel Merdeka (Jan 2024 - Sekarang)\n"
                    "Patroli rutin, pemeriksaan akses tamu, dan pelaporan keamanan shift.\n"
                    "Sertifikasi: Gada Pratama"
                ),
            },
            {
                "file": "Simulasi_D_Security_Overqualified_S1.pdf",
                "teks": (
                    "Nama: Fajar Nugroho\nJenis Kelamin: Pria\nDomisili: Semarang, Jawa Tengah\n"
                    "WhatsApp: 0819-9000-4444\nPendidikan: S1 Ekonomi\n"
                    "Pengalaman Kerja:\n"
                    "Staf Administrasi (2022 - 2024)\nSertifikasi: -"
                ),
            },
        ],
    }

    if posisi_key in contoh_khusus:
        return contoh_khusus[posisi_key]

    # Generator umum adaptif untuk 3 posisi lainnya (administrasi_support, sales_marketing, security_wanita)
    gender_line = "Jenis Kelamin: Wanita\n" if posisi_key == "security_wanita" else "Jenis Kelamin: Pria\n"
    pend_kuat = "SMA/SMK" if posisi_key == "security_wanita" else "S1 Manajemen"
    pend_sedang = "D3" if posisi_key in ("administrasi_support", "security_wanita") else "SMA/SMK"
    sert_kuat = "Gada Pratama, K3" if posisi_key == "security_wanita" else "BNSP"

    uraian_kuat_map = {
        "administrasi_support": "Administrasi perkantoran, pengelolaan dokumen dan arsip surat, entri data, rekapitulasi laporan Microsoft Office Excel Word PowerPoint, dan koordinasi operasional.",
        "sales_marketing": "Sales marketing produk ritel dan telekomunikasi, akuisisi pelanggan baru, negosiasi penawaran, canvassing lapangan, dan pencapaian target penjualan bulanan.",
        "security_wanita": "Satuan pengamanan security wanita, pemeriksaan body checking tamu perempuan, penjagaan lobi gedung, patroli keamanan, monitoring CCTV, dan pelayanan ramah.",
    }
    uraian_kuat = uraian_kuat_map.get(posisi_key, f"Berpengalaman penuh pada posisi {nama_posisi}.")

    return [
        {
            "file": f"Simulasi_A_{posisi_key}_Semarang.pdf",
            "teks": (
                f"Nama: Rina Kusuma\n{gender_line}Domisili: Semarang, Jawa Tengah\n"
                f"WhatsApp: 0812-7000-1001\nPendidikan: {pend_kuat}\n"
                f"Pengalaman Kerja:\n{nama_posisi} - PT Maju Bersama (Jan 2022 - Sekarang)\n"
                f"{uraian_kuat}\nSertifikasi: {sert_kuat}"
            ),
        },
        {
            "file": f"Simulasi_B_{posisi_key}_Kudus.pdf",
            "teks": (
                f"Nama: Dimas Setiawan\n{gender_line}Domisili: Kudus, Jawa Tengah\n"
                f"WhatsApp: 0856-7000-1002\nPendidikan: {pend_sedang}\n"
                f"Pengalaman Kerja:\nStaf {nama_posisi} - CV Sejahtera (Jan 2024 - Jun 2025)\n"
                f"Membantu operasional harian {nama_posisi.lower()}, pelaporan rutin, dan kerja tim.\nSertifikasi: -"
            ),
        },
        {
            "file": f"Simulasi_C_{posisi_key}_Perlu_Verifikasi.pdf",
            "teks": (
                f"Nama: Nadia Putri\n"
                f"WhatsApp: 0813-7000-1003\nPendidikan: {pend_kuat}\n"
                f"Pengalaman Kerja:\nStaf Operasional - PT Karya Mandiri (Jan 2023 - Sekarang)\n"
                f"Melakukan koordinasi jadwal kerja harian, dokumentasi aktivitas lapangan, dan pelaporan bulanan.\n"
                f"Sertifikasi: -"
            ),
        },
        {
            "file": f"Simulasi_D_{posisi_key}_Luar_Jateng.pdf",
            "teks": (
                f"Nama: Bagus Saputra\n{gender_line}Domisili: Surabaya, Jawa Timur\n"
                f"WhatsApp: 0821-7000-1004\nPendidikan: SMA/SMK\n"
                f"Pengalaman Kerja:\nFresh graduate lulusan baru 0 tahun pengalaman.\nSertifikasi: -"
            ),
        },
    ]


# ---------------------------------------------------------------------------
# Eksekusi CLI Pipeline Screening Dinamis
# ---------------------------------------------------------------------------
def jalankan_screening(posisi_key: str, config_path: Path, pdf_dir: Path | None) -> None:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    daftar_posisi = cfg["posisi"]
    if posisi_key not in daftar_posisi:
        raise ValueError(f"Posisi '{posisi_key}' tidak ditemukan. Pilihan: {', '.join(daftar_posisi.keys())}")

    pos_cfg = daftar_posisi[posisi_key]
    ambang = cfg["ambang_kategori_default"]
    matcher = SemanticMatcher()

    print("=" * 88)
    print(f"POSISI DINAMIS : {pos_cfg['nama_posisi']} ({posisi_key})")
    print(f"MESIN SEMANTIK : Multilingual Sentence-BERT ({matcher.MODEL_NAME})")
    print(f"METODE MCDA    : Reference-Bounded MARCOS (AAI/AI Tetap per Posisi)")
    print("KRITERIA, BOBOT & BATAS ACUAN (AAI - AI):")
    for k in pos_cfg["kriteria"]:
        print(f"  - {k['kode']} | {k['nama']} | bobot={k['bobot']:.2f} | AAI={k['aai']} | AI={k['ai']}")
    print("=" * 88)

    dokumen_cv: list[dict[str, str]] = []
    if pdf_dir is not None:
        pdf_files = sorted(pdf_dir.glob("*.pdf"))
        if not pdf_files:
            raise FileNotFoundError(f"Tidak ada file .pdf di folder: {pdf_dir}")
        for pf in pdf_files:
            teks = parse_pdf_layout_aware(pf)
            if is_scanned_pdf(teks):
                print(f"[DITOLAK - SCANNED PDF] {pf.name} (< {MIN_CHARS_SCANNED_PDF} karakter teks)")
                continue
            dokumen_cv.append({"file": pf.name, "teks": teks})
    else:
        dokumen_cv = buat_sample_umum(posisi_key, pos_cfg["nama_posisi"])

    catatan_semua: list[dict[str, Any]] = []
    lolos_idx: list[int] = []
    baris_matriks: list[list[float]] = []

    for idx, item in enumerate(dokumen_cv):
        ext = extract_rule_based(item["teks"], nama_fallback=item["file"])
        sem_info = matcher.similarity_sbert_detail(item["teks"], pos_cfg["deskripsi_pekerjaan"])
        sim_sbert = sem_info["skor"]
        hr_res = check_hard_requirements(ext, pos_cfg)

        rec = {
            "file": item["file"],
            "nama": ext["nama"],
            "pendidikan": ext["pendidikan"],
            "pengalaman_thn": ext["pengalaman_tahun"],
            "domisili": f"{ext['domisili']} ({ext['domisili_skor']})",
            "sertifikasi": ", ".join(ext["sertifikasi"]) if ext["sertifikasi"] else "-",
            "sim_sbert": sim_sbert,
            "jumlah_chunk": sem_info["jumlah_chunk"],
            "status_syarat": hr_res["status"],
            "alasan_gagal": hr_res["alasan_gagal"],
            "alasan_verifikasi": hr_res["alasan_verifikasi"],
            "f_K_i": None,
            "kategori": klasifikasi_kategori(None, hr_res["status"], ambang),
            "wa_link": ext["whatsapp_link"],
        }
        catatan_semua.append(rec)

        if hr_res["status"] == "lolos":
            lolos_idx.append(idx)
            vektor = [ambil_nilai_kriteria(k, ext, sim_sbert, pos_cfg) for k in pos_cfg["kriteria"]]
            baris_matriks.append(vektor)

    # Tahap 4: MARCOS hanya pada kandidat lolos syarat wajib
    if lolos_idx:
        nama_lolos = [catatan_semua[i]["nama"] for i in lolos_idx]
        marcos = calculate_marcos(nama_lolos, np.array(baris_matriks), pos_cfg["kriteria"])
        for pos_i, orig_idx in enumerate(lolos_idx):
            fki = float(marcos.hasil_akhir.iloc[pos_i]["f_K_i"])
            catatan_semua[orig_idx]["f_K_i"] = fki
            catatan_semua[orig_idx]["kategori"] = klasifikasi_kategori(fki, "lolos", ambang)

        print("\n[1] Matriks Keputusan Diperluas MARCOS (AAI, Kandidat Lolos, AI):")
        print(marcos.matriks_awal.to_string())
        print("\n[2] Matriks Terbobot MARCOS (V):")
        print(marcos.matriks_terbobot.to_string())
        print("\n[3] Matriks Kesenjangan Terbobot (v_ai - v_ij):")
        print(marcos.matriks_kesenjangan.to_string())
    else:
        print("\n[INFO] Tidak ada kandidat yang langsung lolos ke matriks MARCOS.")

    # Urutkan: lolos (f_K_i desc) -> perlu_verifikasi -> gagal
    prioritas = {"lolos": 0, "perlu_verifikasi": 1, "gagal": 2}
    catatan_semua.sort(key=lambda r: (prioritas[r["status_syarat"]], -(r["f_K_i"] or -1.0)))

    df_out = pd.DataFrame([
        {
            "Rank": (idx + 1) if r["status_syarat"] == "lolos" else "-",
            "Nama": r["nama"],
            "Pendidikan": r["pendidikan"],
            "Exp(Thn)": r["pengalaman_thn"],
            "Domisili": r["domisili"],
            "SBERT": r["sim_sbert"],
            "Chunks": r["jumlah_chunk"],
            "f(Ki)": r["f_K_i"] if r["f_K_i"] is not None else "-",
            "Status": r["status_syarat"],
            "Kategori": r["kategori"],
        }
        for idx, r in enumerate(catatan_semua)
    ])
    print("\n[4] Hasil Akhir Screening & Rekomendasi HRD:")
    print(df_out.to_string(index=False))

    for r in catatan_semua:
        if r["status_syarat"] == "perlu_verifikasi":
            print(f"  [PERLU VERIFIKASI HRD] {r['nama']}: {'; '.join(r['alasan_verifikasi'])}")
        elif r["status_syarat"] == "gagal":
            print(f"  [GAGAL SYARAT WAJIB]   {r['nama']}: {'; '.join(r['alasan_gagal'])}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prototipe Sistem Rekomendasi Screening CV (Hybrid NLP Sentence-BERT + Reference-Bounded MARCOS)"
    )
    parser.add_argument("--posisi", default="technical_support", help="Kode posisi dari posisi_config.json")
    parser.add_argument("--list-posisi", action="store_true", help="Tampilkan daftar 5 posisi PT KAM")
    parser.add_argument("--pdf-dir", type=Path, default=None, help="Folder berisi file CV PDF digital")
    args = parser.parse_args()

    config_path = Path(__file__).parent / "posisi_config.json"
    if args.list_posisi:
        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        print("Daftar 5 Posisi PT Kinarya Alihdaya Mandiri (Tabel 3 & Tabel 4):")
        for idx, (kode, info) in enumerate(cfg["posisi"].items(), start=1):
            print(f"  {idx}. {kode:<22} : {info['nama_posisi']} ({len(info['kriteria'])} kriteria MARCOS)")
        return

    jalankan_screening(args.posisi, config_path, args.pdf_dir)


if __name__ == "__main__":
    main()
