# Aturan & Prinsip `pstack` — AI Coding Tanpa *Slop*

> **Sumber:** [`poteto/pstack`](https://github.com/poteto/pstack) oleh **Lauren Tan** (`@poteto` — Principal Engineer di SpaceX, eks Meta, Netflix, dan React Core Team).  
> **Lisensi:** MIT (Gratis) | **Kompatibel:** Cursor, Claude Code, dan AI coding agent lainnya.  
> **Pelajaran Inti:** *Suruh AI tulis sesedikit mungkin → buang yang nggak perlu → minta bukti nyata, bukan janji.*

---

## 1. Tiga Pilar Utama (Sorotan Utama agar Aman Ditinggal Kerja)

| Pilar | Jenis di `pstack` | Aturan Inti |
| :--- | :--- | :--- |
| **1. Laziness Protocol** | Principle (`principle-laziness-protocol`) | Utamakan perubahan paling kecil yang benar-benar menyelesaikan masalah. Lebih pilih **menghapus kode** daripada menambah kode, wrapper, atau abstraksi baru yang tidak perlu. |
| **2. Comment Sicko** | Subagent (`comment-sicko`) + Command (`/no-comments`) | Reviewer khusus (*read-only*) yang memburu dan membuang komentar sampah (komentar yang cuma mengulang isi kode). Kode harus cukup jelas menjelaskan dirinya sendiri. Komentar hanya boleh ada untuk hal wajib (lisensi, workaround protokol/vendor yang tak terhindarkan, doc publik API, atau directive linter/compiler). |
| **3. Prove It Works** | Principle (`principle-prove-it-works`) | AI **dilarang** menyatakan "selesai" hanya karena kode berhasil di-*compile*, tidak ada error build, atau asumsi "seharusnya sudah jalan". Wajib menjalankan fitur aslinya dan menunjukkan **bukti output aktual** (hasil eksekusi, log runtime, hasil test, atau verifikasi alur UI). |

---

## 2. Daftar Lengkap 24 Engineering Principles di `pstack`

Di repositori resmi `poteto/pstack`, aturan-aturan rekayasa dipecah menjadi **24 prinsip** (`principle-*`) dalam 4 kategori besar. Saat bekerja dalam `/poteto-mode`, AI wajib menyebut prinsip mana yang mendasari setiap keputusan teknisnya.

### A. Core Principles (Ruang Lingkup, Desain & Pemecahan Masalah)
1. **Laziness Protocol** — Bias ke penghapusan kode dan perubahan sekecil mungkin yang tuntas menyelesaikan masalah; hindari over-engineering.
2. **Foundational Thinking** — Tetapkan struktur data dan tipe inti terlebih dahulu sebelum menulis logika.
3. **Redesign from First Principles** — Integrasikan kebutuhan baru seolah memang dirancang sejak hari pertama, bukan menambal bentuk warisan lama.
4. **Attack the Premise** — Jika beberapa perbaikan gagal pada masalah yang sama, berhenti menambal; tuliskan asumsi dasarnya lalu uji asumsi itu secara langsung.
5. **Subtract Before You Add** — Hapus *dead code*, wrapper usang, dan referensi yatim sebelum membangun fitur baru di atasnya.
6. **Minimize Reader Load** — Sederhanakan lapisan yang berlapis-lapis dan *hidden state* agar manusia yang membaca kode tidak terbebani.
7. **Outcome-Oriented Execution** — Fokus langsung ke desain akhir target; jangan simpan lapisan kompatibilitas sementara yang tidak diperlukan.
8. **Experience First** — Prioritaskan hasil dan pengalaman pengguna nyata dibandingkan kenyamanan implementasi developer/AI.
9. **Exhaust the Design Space** — Saat belum ada pola baku, buat 2–3 prototipe alternatif terlebih dahulu untuk membandingkan pendekatan terbaik.
10. **Build the Lever** — Buat skrip/alat bantu untuk pekerjaan berulang atau pembuktian hasil agar reviewer bisa menjalankan ulang verifikasi dengan mudah.

### B. Architecture Principles (Batasan Sistem & Struktur)
11. **Model the Domain** — Representasikan aturan bisnis dan state ke dalam struktur data yang kuat (*state machine*, model bertipe, tabel/registry, reducer) daripada menyebar boolean dan `if/else` di banyak file.
12. **Boundary Discipline** — Validasi dan parsing input ketat di batas luar sistem (*system boundaries*), lalu percaya sepenuhnya pada tipe internal di dalam inti aplikasi agar logika bisnis tetap bersih tanpa boilerplate defensif.
13. **Type System Discipline** — Manfaatkan sistem tipe (*type system*) untuk mencegah state yang tidak valid (*make invalid states unrepresentable*) daripada mengandalkan komentar atau pengecekan runtime berulang.
14. **Make Operations Idempotent** — Pastikan operasi aman dijalankan berulang kali tanpa merusak state atau menimbulkan duplikasi.
15. **Migrate Callers Then Delete Legacy APIs** — Migrasikan semua pemanggil (*callers*) dan hapus API lama dalam gelombang yang sama, tanpa meninggalkan *shim* jangka panjang.
16. **Separate Before Serializing Shared State** — Untuk pekerjaan paralel/agen konkuren, pisahkan ruang kerja (misal *git worktree* atau path terpisah) daripada mengandalkan *locking*.

### C. Verification Principles (Kebenaran & Pengujian)
17. **Prove It Works** — Buktikan perubahan bekerja pada artefak nyata dengan bukti output empiris; *proxy* seperti "berhasil compile", timestamp file, atau klaim "harusnya aman" tidak dihitung.
18. **Fix Root Causes** — Perbaiki akar masalahnya, bukan menutupi gejala.
19. **Sequence Verifiable Units** — Pecah pekerjaan menjadi unit-unit kecil berurutan yang masing-masing bisa diverifikasi secara independen.
20. **Test Behavior Not Implementation** — Uji perilaku yang terlihat dari luar (*behavior*), bukan detail internal implementasi yang rapuh saat refactor.
21. **Explain the Number** — Sebelum memercayai atau melaporkan angka benchmark/performa/latensi, pastikan apa bottleneck aslinya dan pastikan pengukuran tidak salah mengukur hal lain.

### D. Delegation & Meta Principles (Konteks & Kolaborasi Agen)
22. **Guard the Context Window** — Jaga konteks utama tetap bersih; delegasikan pembacaan file besar, output masif, atau tugas *fan-out* ke subagent dan simpan ringkasannya saja di thread utama.
23. **Never Block on the Human** — Jangan membuat agen macet menunggu hal kecil yang sebenarnya bisa dicek/diverifikasi sendiri secara otonom.
24. **Encode Lessons in Structure** — Setiap pelajaran dari bug atau kesalahan harus dikunci ke dalam struktur (tipe, linter, test, atau aturan), bukan sekadar catatan lisan/komentar.

---

## 3. Workflow, Command & Subagent Utama di `pstack`

| Komponen | Fungsi |
| :--- | :--- |
| **`/poteto-mode`** | Router/orkestrator utama: menganalisis tujuan, memilih playbook yang sesuai (bugfix, fitur, investigasi, dll.), menyusun checklist langkah, dan mewajibkan bukti sebelum selesai. |
| **`poteto-agent`** | Subagent pekerja terisolasi yang membaca indeks prinsip `pstack` penuh sebelum mengeksekusi tugas agar konteks utama tetap bersih. |
| **`/no-comments`** | Workflow pembersihan komentar tidak berguna, audit suppress linter/TypeScript, dan *unslopping* kode. |
| **`comment-sicko`** | Subagent reviewer *read-only* yang dipanggil oleh `/no-comments` untuk mengaudit diff/file secara objektif tanpa bias pembuat kode. |
| **`unslop`** | Skill untuk membersihkan prosa, dokumentasi, atau kode dari pola generik khas "AI slop". |

---

## 4. Template Aturan Siap Pakai (Copy-Paste ke `CLAUDE.md` / `.cursorrules`)

Salin blok berikut ke `CLAUDE.md`, `.cursorrules`, atau `.cursor/rules/pstack.mdc` jika ingin langsung menerapkan inti aturan `pstack`:

```markdown
# Engineering Rules (pstack-inspired)

## 1. Laziness Protocol (Minimal Diff & Deletion First)
- Always choose the smallest possible change that completely solves the problem.
- Subtract before you add: prefer deleting dead code, redundant wrappers, and unnecessary abstractions over adding new code.
- Do not introduce speculative helpers, fallback shims, or extra layers unless strictly required.

## 2. Comment Sicko (Zero Slop Comments)
- Do not write comments that merely narrate or restate what the code already says.
- Make code self-explanatory through clear naming, types, and structure instead of adding comments.
- Comments are only allowed for: legal/license headers, unavoidable external protocol/vendor quirks, public API docs, or scoped compiler/linter directives.
- Before finishing, audit your diff and delete every unnecessary comment.

## 3. Prove It Works (Empirical Evidence Only)
- Never claim a task is done based on proxies ("it compiles", "no TypeScript errors", "looks right", or self-reports).
- Actually execute the changed feature, command, test suite, or UI flow and inspect the real runtime output.
- Report concrete verification evidence (commands run + observed output) before declaring completion.

## 4. Core Architecture & Discipline
- Fix root causes, not symptoms. If multiple fixes fail, stop and attack the underlying premise.
- Validate strictly at system boundaries; keep internal domain logic clean and well-typed.
- Test behavior, not implementation details.
- Guard the context window: summarize bulk outputs and keep changes focused in small, verifiable units.
```