"""
Aplikasi Web Lokal - Prototipe Sistem Rekomendasi Screening CV
Hybrid NLP (Rule-Based + Multilingual Sentence-BERT) + Reference-Bounded MARCOS
Studi Kasus: 5 Posisi PT Kinarya Alihdaya Mandiri (Penempatan Jawa Tengah)

Cara menjalankan:
  python app.py
Lalu buka browser ke: http://127.0.0.1:5000
"""

from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import tempfile
from typing import Any

from flask import Flask, jsonify, render_template, request, send_file
import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from werkzeug.utils import secure_filename

from hybrid_nlp_marcos import (
    MIN_CHARS_SCANNED_PDF,
    SKALA_PENDIDIKAN,
    SemanticMatcher,
    ambil_nilai_kriteria,
    analisis_rekomendasi_mcda,
    buat_sample_umum,
    calculate_marcos,
    check_hard_requirements,
    extract_rule_based,
    is_scanned_pdf,
    klasifikasi_kategori,
    parse_pdf_layout_aware,
)

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "posisi_config.json"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # Maks 25 MB per batch unggahan

_CONFIG_CACHE: dict[str, Any] = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
_MATCHER: SemanticMatcher | None = None
_MATCHER_ERROR: str | None = None


def get_matcher() -> SemanticMatcher:
    """Inisialisasi model Sentence-BERT sekali (lazy singleton) agar respons web cepat."""
    global _MATCHER, _MATCHER_ERROR
    if _MATCHER is None:
        try:
            _MATCHER = SemanticMatcher()
            _MATCHER_ERROR = None
        except Exception as exc:
            _MATCHER_ERROR = str(exc)
            raise
    return _MATCHER


def format_hard_requirements_label(pos_cfg: dict[str, Any]) -> list[str]:
    hr = pos_cfg.get("hard_requirements", {})
    items: list[str] = []
    if hr.get("min_pendidikan") and hr.get("max_pendidikan"):
        items.append(f"Pendidikan {hr['min_pendidikan']} sampai {hr['max_pendidikan']}")
    elif hr.get("min_pendidikan"):
        items.append(f"Pendidikan minimal {hr['min_pendidikan']}")
    if hr.get("wajib_pengalaman"):
        bidang = hr.get("label_bidang_pengalaman")
        if bidang:
            items.append(f"Berpengalaman di bidang {bidang}")
        else:
            items.append("Memiliki pengalaman kerja")
    if hr.get("wajib_gender"):
        items.append(f"Jenis kelamin: {hr['wajib_gender'].title()}")
    if hr.get("wajib_domisili_jateng"):
        items.append("Domisili Jawa Tengah")
    for sert in hr.get("wajib_sertifikasi") or []:
        items.append(f"Memiliki sertifikasi {sert.upper()}")
    return items


def _resolve_kriteria_dan_ambang(
    pos_cfg: dict[str, Any],
    mode_operasi: str = "evaluasi",
    custom_weights: dict[str, Any] | None = None,
    custom_ambang: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, float], bool]:
    """
    Menyusun konfigurasi kriteria dan ambang aktif:
    - Mode Evaluasi ('evaluasi'): bobot & ambang DIBEKUKAN sesuai konfigurasi kalibrasi posisi.
    - Mode Operasional ('operasional'): mengizinkan simulasi what-if bobot dan ambang oleh HRD.
    """
    ambang_default = _CONFIG_CACHE["ambang_kategori_default"]
    kriteria_aktif = [dict(k) for k in pos_cfg["kriteria"]]
    ambang_aktif = {
        "sangat_direkomendasikan": float(ambang_default["sangat_direkomendasikan"]),
        "direkomendasikan": float(ambang_default["direkomendasikan"]),
        "dapat_dipertimbangkan": float(ambang_default["dapat_dipertimbangkan"]),
    }

    is_operasional = str(mode_operasi or "evaluasi").lower() == "operasional"
    if not is_operasional:
        return kriteria_aktif, ambang_aktif, False

    if custom_weights and isinstance(custom_weights, dict):
        parsed_weights: list[float] = []
        for k in kriteria_aktif:
            raw_val = custom_weights.get(k["kode"], k["bobot"])
            try:
                val = float(raw_val)
            except (TypeError, ValueError):
                val = float(k["bobot"])
            parsed_weights.append(max(0.0, val))
        total_w = sum(parsed_weights)
        if total_w > 0:
            for k, val in zip(kriteria_aktif, parsed_weights):
                k["bobot"] = round(val / total_w, 4)

    if custom_ambang and isinstance(custom_ambang, dict):
        try:
            a_sangat = min(max(float(custom_ambang.get("sangat_direkomendasikan", ambang_aktif["sangat_direkomendasikan"])), 0.10), 0.99)
            a_rek = min(max(float(custom_ambang.get("direkomendasikan", ambang_aktif["direkomendasikan"])), 0.05), a_sangat - 0.01)
            a_pert = min(max(float(custom_ambang.get("dapat_dipertimbangkan", ambang_aktif["dapat_dipertimbangkan"])), 0.01), a_rek - 0.01)
            ambang_aktif = {
                "sangat_direkomendasikan": round(a_sangat, 2),
                "direkomendasikan": round(a_rek, 2),
                "dapat_dipertimbangkan": round(a_pert, 2),
            }
        except (TypeError, ValueError):
            pass

    return kriteria_aktif, ambang_aktif, True


def _df_to_table_dict(df: Any) -> dict[str, Any]:
    rows = []
    for idx_label, row in df.iterrows():
        rows.append({
            "label": str(idx_label),
            "values": [round(float(v), 4) for v in row.tolist()],
        })
    return {
        "columns": [str(c) for c in df.columns.tolist()],
        "rows": rows,
    }


def _evaluate_candidates_with_marcos(
    posisi_key: str,
    raw_items: list[dict[str, Any]],
    mode_operasi: str = "evaluasi",
    custom_weights: dict[str, Any] | None = None,
    custom_ambang: dict[str, Any] | None = None,
    rejected_files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """
    Menjalankan Tahap 4 (Filter Hard Requirements + 7 Langkah Reference-Bounded MARCOS)
    dan Tahap 5 (4 Kategori, Kesenjangan v_ai - v_ij, Saran Tindak Lanjut).
    Kandidat gagal syarat wajib dan Perlu Verifikasi HRD dikeluarkan dari matriks MARCOS.
    """
    pos_cfg = _CONFIG_CACHE["posisi"][posisi_key]
    kriteria_aktif, ambang_aktif, is_operasional = _resolve_kriteria_dan_ambang(
        pos_cfg,
        mode_operasi=mode_operasi,
        custom_weights=custom_weights,
        custom_ambang=custom_ambang,
    )

    kandidat_records: list[dict[str, Any]] = []
    lolos_indices: list[int] = []
    baris_matriks: list[list[float]] = []

    for idx, item in enumerate(raw_items):
        ext = item["extracted"]
        sim_sbert = round(max(0.0, float(item.get("sim_sbert", 0.0))), 4)
        jumlah_chunk = int(item.get("jumlah_chunk", 1))
        hr_res = check_hard_requirements(ext, pos_cfg)

        status_syarat = hr_res["status"]
        rec = {
            "id": int(item.get("id", idx + 1)),
            "file": item["file"],
            "nama": ext["nama"],
            "extracted": ext,
            "sim_sbert": sim_sbert,
            "jumlah_chunk": jumlah_chunk,
            "status_syarat": status_syarat,
            "lolos_hard_req": hr_res["lolos_hard_req"],
            "perlu_verifikasi": hr_res["perlu_verifikasi"],
            "alasan_gagal": hr_res["alasan_gagal"],
            "alasan_verifikasi": hr_res["alasan_verifikasi"],
            "bidang_keyword_hits": hr_res["bidang_keyword_hits"],
            "catatan_hard_req": (
                "Memenuhi seluruh syarat wajib"
                if status_syarat == "lolos"
                else (
                    "; ".join(hr_res["alasan_verifikasi"])
                    if status_syarat == "perlu_verifikasi"
                    else "; ".join(hr_res["alasan_gagal"])
                )
            ),
            "S_i": None,
            "K_minus": None,
            "K_plus": None,
            "f_K_i": None,
            "rank": None,
        }
        kandidat_records.append(rec)

        if status_syarat == "lolos":
            lolos_indices.append(idx)
            vektor = [ambil_nilai_kriteria(k, ext, sim_sbert, pos_cfg) for k in kriteria_aktif]
            baris_matriks.append(vektor)

    # Tahap 4B: Reference-Bounded MARCOS khusus kandidat berstatus 'lolos'
    label_lolos = [f"#{kandidat_records[i]['id']} {kandidat_records[i]['nama']}" for i in lolos_indices]
    matriks_np = np.array(baris_matriks, dtype=float) if baris_matriks else np.empty((0, len(kriteria_aktif)))
    marcos = calculate_marcos(label_lolos, matriks_np, kriteria_aktif)

    norm_map: dict[int, list[float]] = {}
    gap_map: dict[int, list[float]] = {}
    for pos_i, orig_idx in enumerate(lolos_indices):
        row_h = marcos.hasil_akhir.iloc[pos_i]
        kandidat_records[orig_idx]["S_i"] = float(row_h["S_i"])
        kandidat_records[orig_idx]["K_minus"] = float(row_h["K_minus"])
        kandidat_records[orig_idx]["K_plus"] = float(row_h["K_plus"])
        kandidat_records[orig_idx]["f_K_i"] = float(row_h["f_K_i"])
        norm_map[orig_idx] = [float(v) for v in marcos.matriks_normalisasi.iloc[pos_i + 1].tolist()]
        gap_map[orig_idx] = [float(v) for v in marcos.matriks_kesenjangan.iloc[pos_i].tolist()]

    # Tahap 5: 4 Kategori + Analisis Kesenjangan + Saran Tindak Lanjut
    for orig_idx, rec in enumerate(kandidat_records):
        kategori = klasifikasi_kategori(rec["f_K_i"], rec["status_syarat"], ambang_aktif)
        rec["kategori"] = kategori
        analisis = analisis_rekomendasi_mcda(
            posisi_key=posisi_key,
            kriteria_cfg=kriteria_aktif,
            norm_values=norm_map.get(orig_idx),
            gap_values=gap_map.get(orig_idx),
            extracted=rec["extracted"],
            status_syarat=rec["status_syarat"],
            alasan_gagal=rec["alasan_gagal"],
            alasan_verifikasi=rec["alasan_verifikasi"],
            kategori=kategori,
            pos_cfg=pos_cfg,
        )
        rec["keunggulan"] = analisis["keunggulan"]
        rec["kesenjangan"] = analisis["kesenjangan"]
        rec["celah_utama"] = analisis["celah_utama"]
        rec["tindak_lanjut"] = analisis["tindak_lanjut"]
        rec["saran_pelatihan"] = analisis["saran_pelatihan"]

    # Urutkan: lolos (f_K_i desc) -> perlu_verifikasi -> gagal
    urutan_status = {"lolos": 0, "perlu_verifikasi": 1, "gagal": 2}
    kandidat_records.sort(
        key=lambda r: (urutan_status[r["status_syarat"]], -(r["f_K_i"] if r["f_K_i"] is not None else -1.0))
    )
    rank_counter = 1
    for rec in kandidat_records:
        if rec["status_syarat"] == "lolos":
            rec["rank"] = rank_counter
            rank_counter += 1
        else:
            rec["rank"] = None

    ringkasan_kategori = {
        "Sangat Direkomendasikan": 0,
        "Direkomendasikan": 0,
        "Dapat Dipertimbangkan": 0,
        "Perlu Verifikasi HRD": 0,
        "Tidak Direkomendasikan": 0,
    }
    for rec in kandidat_records:
        kat = rec["kategori"]
        if kat.startswith("Tidak Direkomendasikan"):
            ringkasan_kategori["Tidak Direkomendasikan"] += 1
        elif kat in ringkasan_kategori:
            ringkasan_kategori[kat] += 1

    utilitas_rows = [
        {
            "label": str(row["Kandidat"]),
            "values": [
                round(float(row["S_i"]), 4),
                round(float(row["K_minus"]), 4),
                round(float(row["K_plus"]), 4),
                round(float(row["f_K_i"]), 4),
            ],
        }
        for _, row in marcos.hasil_akhir.iterrows()
    ]

    return {
        "posisi_key": posisi_key,
        "nama_posisi": pos_cfg["nama_posisi"],
        "mode_operasi": "operasional" if is_operasional else "evaluasi",
        "mode_semantik": "sbert",
        "model_semantik": SemanticMatcher.MODEL_NAME,
        "mode_marcos": "Reference-Bounded (AAI & AI Tetap per Posisi)",
        "jumlah_kandidat": len(kandidat_records),
        "jumlah_masuk_marcos": len(lolos_indices),
        "jumlah_perlu_verifikasi": ringkasan_kategori["Perlu Verifikasi HRD"],
        "kriteria": kriteria_aktif,
        "ambang": ambang_aktif,
        "ringkasan_kategori": ringkasan_kategori,
        "kandidat": kandidat_records,
        "ditolak_scanned": rejected_files or [],
        "marcos": {
            "matriks_awal": _df_to_table_dict(marcos.matriks_awal),
            "matriks_normalisasi": _df_to_table_dict(marcos.matriks_normalisasi),
            "matriks_terbobot": _df_to_table_dict(marcos.matriks_terbobot),
            "matriks_kesenjangan": _df_to_table_dict(marcos.matriks_kesenjangan),
            "utilitas": {
                "columns": ["S_i", "K_i-", "K_i+", "f(K_i)"],
                "rows": utilitas_rows,
            },
        },
    }


def run_screening_pipeline(
    posisi_key: str,
    dokumen_cv: list[dict[str, str]],
    mode_operasi: str = "evaluasi",
    custom_weights: dict[str, Any] | None = None,
    custom_ambang: dict[str, Any] | None = None,
    rejected_files: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Menjalankan Tahap 2 (Hybrid NLP Rule-Based + Sentence-BERT) hingga Tahap 5."""
    pos_cfg = _CONFIG_CACHE["posisi"][posisi_key]
    matcher = get_matcher()

    raw_items: list[dict[str, Any]] = []
    for idx, doc in enumerate(dokumen_cv, start=1):
        ext = extract_rule_based(doc["teks"], nama_fallback=doc["file"])
        sem_info = matcher.similarity_sbert_detail(doc["teks"], pos_cfg["deskripsi_pekerjaan"])
        raw_items.append({
            "id": idx,
            "file": doc["file"],
            "extracted": ext,
            "sim_sbert": sem_info["skor"],
            "jumlah_chunk": sem_info["jumlah_chunk"],
        })

    return _evaluate_candidates_with_marcos(
        posisi_key=posisi_key,
        raw_items=raw_items,
        mode_operasi=mode_operasi,
        custom_weights=custom_weights,
        custom_ambang=custom_ambang,
        rejected_files=rejected_files,
    )


# ---------------------------------------------------------------------------
# Routes Web & API
# ---------------------------------------------------------------------------
@app.get("/")
def index() -> str:
    return render_template("index.html")


@app.get("/api/positions")
def api_positions():
    positions = []
    for key, info in _CONFIG_CACHE["posisi"].items():
        positions.append({
            "key": key,
            "nama_posisi": info["nama_posisi"],
            "deskripsi_pekerjaan": info["deskripsi_pekerjaan"],
            "hard_requirements": info["hard_requirements"],
            "hard_requirements_label": format_hard_requirements_label(info),
            "kriteria": info["kriteria"],
        })
    return jsonify({
        "perusahaan": _CONFIG_CACHE["metadata"]["perusahaan"],
        "wilayah": _CONFIG_CACHE["metadata"]["wilayah_penempatan"],
        "ambang_default": _CONFIG_CACHE["ambang_kategori_default"],
        "model_semantik": SemanticMatcher.MODEL_NAME,
        "engine_ready": _MATCHER is not None,
        "engine_error": _MATCHER_ERROR,
        "positions": positions,
    })


@app.post("/api/screen")
def api_screen():
    posisi_key = request.form.get("posisi", "").strip()
    if posisi_key not in _CONFIG_CACHE["posisi"]:
        return jsonify({"error": "Posisi pekerjaan tidak valid."}), 400

    mode_operasi = request.form.get("mode_operasi", "evaluasi").strip().lower()
    files = request.files.getlist("files")
    if not files or all(not f.filename for f in files):
        return jsonify({"error": "Unggah minimal satu berkas CV berformat PDF."}), 400

    dokumen_cv: list[dict[str, str]] = []
    rejected_files: list[dict[str, str]] = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        for file_storage in files:
            if not file_storage.filename:
                continue
            fname = secure_filename(file_storage.filename)
            if not fname.lower().endswith(".pdf"):
                rejected_files.append({
                    "file": file_storage.filename,
                    "alasan": "Format bukan PDF.",
                })
                continue

            save_path = Path(tmp_dir) / fname
            file_storage.save(str(save_path))
            try:
                teks = parse_pdf_layout_aware(save_path)
            except Exception as exc:
                rejected_files.append({
                    "file": file_storage.filename,
                    "alasan": f"Gagal membaca struktur PDF: {exc}",
                })
                continue

            if is_scanned_pdf(teks):
                rejected_files.append({
                    "file": file_storage.filename,
                    "alasan": (
                        f"Berkas terdeteksi sebagai scanned PDF / berbasis gambar "
                        f"(< {MIN_CHARS_SCANNED_PDF} karakter teks digital)."
                    ),
                })
                continue

            dokumen_cv.append({"file": file_storage.filename, "teks": teks})

    if not dokumen_cv:
        return jsonify({
            "error": "Tidak ada berkas CV PDF digital berbasis teks yang berhasil diproses.",
            "ditolak_scanned": rejected_files,
        }), 400

    try:
        hasil = run_screening_pipeline(
            posisi_key=posisi_key,
            dokumen_cv=dokumen_cv,
            mode_operasi=mode_operasi,
            rejected_files=rejected_files,
        )
    except Exception as exc:
        return jsonify({"error": f"Gagal menjalankan mesin Sentence-BERT: {exc}"}), 500

    return jsonify(hasil)


@app.post("/api/sample")
def api_sample():
    payload = request.get_json(silent=True) or {}
    posisi_key = str(payload.get("posisi", "technical_support")).strip()
    mode_operasi = str(payload.get("mode_operasi", "evaluasi")).strip().lower()
    if posisi_key not in _CONFIG_CACHE["posisi"]:
        return jsonify({"error": "Posisi pekerjaan tidak valid."}), 400

    nama_posisi = _CONFIG_CACHE["posisi"][posisi_key]["nama_posisi"]
    dokumen_cv = buat_sample_umum(posisi_key, nama_posisi)
    try:
        hasil = run_screening_pipeline(
            posisi_key=posisi_key,
            dokumen_cv=dokumen_cv,
            mode_operasi=mode_operasi,
        )
    except Exception as exc:
        return jsonify({"error": f"Gagal menjalankan mesin Sentence-BERT: {exc}"}), 500
    return jsonify(hasil)


@app.post("/api/recalculate")
def api_recalculate():
    """
    Menghitung ulang setelah:
    - Tahap 3: Verifikasi & koreksi atribut oleh HRD (termasuk mengonfirmasi kandidat Perlu Verifikasi HRD)
    - Tahap 4 (Mode Operasional): Simulasi what-if perubahan bobot kriteria & ambang kategori
    """
    payload = request.get_json(silent=True) or {}
    posisi_key = str(payload.get("posisi_key", "")).strip()
    mode_operasi = str(payload.get("mode_operasi", "evaluasi")).strip().lower()
    kandidat_in = payload.get("kandidat")

    if posisi_key not in _CONFIG_CACHE["posisi"]:
        return jsonify({"error": "Posisi pekerjaan tidak valid."}), 400
    if not isinstance(kandidat_in, list) or not kandidat_in:
        return jsonify({"error": "Data kandidat tidak ditemukan untuk dihitung ulang."}), 400

    raw_items: list[dict[str, Any]] = []
    for idx, k in enumerate(kandidat_in, start=1):
        ext = dict(k.get("extracted") or {})
        pend = ext.get("pendidikan", "Tidak Terdeteksi")
        if pend not in SKALA_PENDIDIKAN:
            pend = "Tidak Terdeteksi"
        ext["pendidikan"] = pend
        ext["pendidikan_terdeteksi"] = pend != "Tidak Terdeteksi"
        ext["skor_pendidikan"] = SKALA_PENDIDIKAN[pend]

        dom_status = ext.get("domisili_status", "kosong")
        if dom_status in ("jateng", "semarang", "jateng_lain"):
            ext["domisili_status"] = "jateng"
            ext["domisili_skor"] = 1.0
            ext["domisili_jateng"] = True
        elif dom_status == "luar_jateng":
            ext["domisili_skor"] = 0.7
            ext["domisili_jateng"] = False
        else:
            ext["domisili_skor"] = 0.0
            ext["domisili_jateng"] = False

        ext["pengalaman_tahun"] = max(0.0, float(ext.get("pengalaman_tahun", 0.0) or 0.0))
        sert_list = ext.get("sertifikasi") or []
        if isinstance(sert_list, str):
            sert_list = [s.strip().lower() for s in sert_list.split(",") if s.strip()]
        ext["sertifikasi"] = sert_list
        ext["jumlah_sertifikasi"] = len(sert_list)

        raw_items.append({
            "id": int(k.get("id", idx)),
            "file": str(k.get("file", f"CV_{idx}.pdf")),
            "extracted": ext,
            "sim_sbert": float(k.get("sim_sbert", 0.0) or 0.0),
            "jumlah_chunk": int(k.get("jumlah_chunk", 1) or 1),
        })

    hasil = _evaluate_candidates_with_marcos(
        posisi_key=posisi_key,
        raw_items=raw_items,
        mode_operasi=mode_operasi,
        custom_weights=payload.get("custom_weights"),
        custom_ambang=payload.get("custom_ambang"),
    )
    return jsonify(hasil)


@app.post("/api/export-excel")
def api_export_excel():
    """Mengekspor hasil screening (murni Sentence-BERT + Reference-Bounded MARCOS) ke Excel (.xlsx)."""
    payload = request.get_json(silent=True) or {}
    nama_posisi = str(payload.get("nama_posisi", "Posisi")).strip()
    kandidat = payload.get("kandidat") or []
    if not kandidat:
        return jsonify({"error": "Belum ada data kandidat untuk diekspor."}), 400

    wb = Workbook()
    ws = wb.active
    ws.title = "Hasil Screening CV"

    headers = [
        "Rank",
        "Nama Kandidat",
        "Nama File CV",
        "Pendidikan",
        "Pengalaman (Thn)",
        "Domisili",
        "Skor Domisili",
        "Sertifikasi",
        "Skor Semantik (SBERT)",
        "Jumlah Chunk",
        "Utilitas MARCOS f(Ki)",
        "Status Syarat Wajib",
        "Kategori Rekomendasi",
        "Celah Utama",
        "Saran Tindak Lanjut",
        "Saran Pelatihan / Catatan",
        "Tautan WhatsApp",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="0F2B46", end_color="0F2B46", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for k in kandidat:
        ext = k.get("extracted") or {}
        sert_str = ", ".join(ext.get("sertifikasi") or []) or "-"
        status_map = {
            "lolos": "Lulus",
            "perlu_verifikasi": "Perlu Verifikasi HRD",
            "gagal": "Gagal",
        }
        status_teks = status_map.get(k.get("status_syarat", ""), "-")
        ws.append([
            k.get("rank") if k.get("rank") is not None else "-",
            k.get("nama", "-"),
            k.get("file", "-"),
            ext.get("pendidikan", "-"),
            ext.get("pengalaman_tahun", 0),
            ext.get("domisili", "-"),
            ext.get("domisili_skor", 0),
            sert_str,
            k.get("sim_sbert", "-"),
            k.get("jumlah_chunk", 1),
            k.get("f_K_i") if k.get("f_K_i") is not None else "-",
            status_teks,
            k.get("kategori", "-"),
            k.get("celah_utama", "-"),
            k.get("tindak_lanjut", "-"),
            k.get("saran_pelatihan", "-") or "-",
            ext.get("whatsapp_link", "-"),
        ])

    for col in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 42)

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    safe_name = secure_filename(nama_posisi.lower().replace(" ", "_")) or "screening"
    return send_file(
        stream,
        as_attachment=True,
        download_name=f"hasil_screening_{safe_name}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


if __name__ == "__main__":
    print("=" * 72)
    print("Prototipe Web Screening CV - PT Kinarya Alihdaya Mandiri")
    print("Hybrid NLP (Rule-Based + Multilingual SBERT) + Reference-Bounded MARCOS")
    print("Buka di browser: http://127.0.0.1:5000")
    print("=" * 72)
    app.run(host="127.0.0.1", port=5000, debug=False)
