(() => {
  "use strict";

  const state = {
    positions: [],
    selectedFiles: [],
    lastResult: null,
    activeMatrix: "matriks_awal",
    activeCategory: "ALL",
    modeOperasi: "evaluasi",
    lastFocusedBeforeModal: null,
  };

  const els = {
    engineStatus: document.getElementById("engineStatus"),
    posisiSelect: document.getElementById("posisiSelect"),
    jobDescBox: document.getElementById("jobDescBox"),
    hardReqList: document.getElementById("hardReqList"),
    criteriaTableBody: document.querySelector("#criteriaTable tbody"),
    dropzone: document.getElementById("dropzone"),
    fileInput: document.getElementById("fileInput"),
    chooseFilesBtn: document.getElementById("chooseFilesBtn"),
    selectedFilesWrap: document.getElementById("selectedFilesWrap"),
    selectedFilesCount: document.getElementById("selectedFilesCount"),
    selectedFilesList: document.getElementById("selectedFilesList"),
    clearFilesBtn: document.getElementById("clearFilesBtn"),
    uploadForm: document.getElementById("uploadForm"),
    submitBtn: document.getElementById("submitBtn"),
    sampleBtn: document.getElementById("sampleBtn"),
    emptySampleBtn: document.getElementById("emptySampleBtn"),
    errorAlert: document.getElementById("errorAlert"),
    infoAlert: document.getElementById("infoAlert"),
    emptyState: document.getElementById("emptyState"),
    loadingState: document.getElementById("loadingState"),
    loadingTitle: document.getElementById("loadingTitle"),
    loadingDesc: document.getElementById("loadingDesc"),
    resultsContainer: document.getElementById("resultsContainer"),
    resultTitle: document.getElementById("resultTitle"),
    resultSubtitle: document.getElementById("resultSubtitle"),
    verifyBanner: document.getElementById("verifyBanner"),
    verifyBannerText: document.getElementById("verifyBannerText"),
    rejectedBox: document.getElementById("rejectedBox"),
    categoryFilter: document.getElementById("categoryFilter"),
    filterEmptyNotice: document.getElementById("filterEmptyNotice"),
    resultsTableBody: document.querySelector("#resultsTable tbody"),
    exportBtn: document.getElementById("exportBtn"),
    mcdaModeSummary: document.getElementById("mcdaModeSummary"),
    mcdaModePill: document.getElementById("mcdaModePill"),
    modeEvaluasiBtn: document.getElementById("modeEvaluasiBtn"),
    modeOperasionalBtn: document.getElementById("modeOperasionalBtn"),
    mcdaWeightsWrap: document.getElementById("mcdaWeightsWrap"),
    weightSumLabel: document.getElementById("weightSumLabel"),
    thSangat: document.getElementById("thSangat"),
    thRek: document.getElementById("thRek"),
    thPert: document.getElementById("thPert"),
    applyMcdaBtn: document.getElementById("applyMcdaBtn"),
    resetMcdaBtn: document.getElementById("resetMcdaBtn"),
    matrixEmptyNotice: document.getElementById("matrixEmptyNotice"),
    matrixTableWrap: document.getElementById("matrixTableWrap"),
    matrixTableHead: document.querySelector("#matrixTable thead"),
    matrixTableBody: document.querySelector("#matrixTable tbody"),
    tabButtons: Array.from(document.querySelectorAll("[data-matrix]")),
    editModal: document.getElementById("editModal"),
    modalCloseBtn: document.getElementById("modalCloseBtn"),
    modalCancelBtn: document.getElementById("modalCancelBtn"),
    modalVerifyAlert: document.getElementById("modalVerifyAlert"),
    editForm: document.getElementById("editForm"),
    editId: document.getElementById("editId"),
    editNama: document.getElementById("editNama"),
    editPendidikan: document.getElementById("editPendidikan"),
    editPengalaman: document.getElementById("editPengalaman"),
    editGender: document.getElementById("editGender"),
    editDomisiliStatus: document.getElementById("editDomisiliStatus"),
    editDomisiliLabel: document.getElementById("editDomisiliLabel"),
    editBidangGroup: document.getElementById("editBidangGroup"),
    editBidangLabel: document.getElementById("editBidangLabel"),
    editBidangSesuai: document.getElementById("editBidangSesuai"),
    editSertifikasi: document.getElementById("editSertifikasi"),
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showError(msg) {
    els.errorAlert.textContent = msg;
    els.errorAlert.hidden = false;
    els.infoAlert.hidden = true;
  }

  function showInfo(msg) {
    els.infoAlert.textContent = msg;
    els.infoAlert.hidden = false;
    els.errorAlert.hidden = true;
  }

  function clearAlerts() {
    els.errorAlert.hidden = true;
    els.infoAlert.hidden = true;
  }

  function setBusy(busy, titleText, descText) {
    els.submitBtn.disabled = busy;
    els.sampleBtn.disabled = busy;
    els.chooseFilesBtn.disabled = busy;
    if (els.emptySampleBtn) els.emptySampleBtn.disabled = busy;

    if (busy) {
      els.loadingTitle.textContent = titleText || "Memproses CV...";
      els.loadingDesc.textContent =
        descText ||
        "Menghitung kecocokan semantik dan peringkat kandidat.";
      els.emptyState.hidden = true;
      els.resultsContainer.hidden = true;
      els.loadingState.hidden = false;
    } else {
      els.loadingState.hidden = true;
    }
  }

  function setEngineBadge(statusClass, textValue) {
    els.engineStatus.innerHTML = `
      <span class="engine-dot ${statusClass}" aria-hidden="true"></span>
      <span class="engine-value">${escapeHtml(textValue)}</span>
    `;
  }

  function statusIconSvg(type) {
    if (type === "pass") {
      return '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3.5 8.5L6.5 11.5L12.5 4.8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    }
    if (type === "verify") {
      return '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="6" stroke="currentColor" stroke-width="1.6"/><path d="M8 5V8.5M8 11H8.01" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>';
    }
    if (type === "warn") {
      return '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M8 3V8.5M8 11.8H8.01" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
    }
    if (type === "fail") {
      return '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4.5 4.5L11.5 11.5M11.5 4.5L4.5 11.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
    }
    return '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="3" fill="currentColor"/></svg>';
  }

  function badgeMeta(kategori) {
    if (kategori === "Sangat Direkomendasikan") return { cls: "badge-pass", icon: "pass", meter: "is-pass" };
    if (kategori === "Direkomendasikan") return { cls: "badge-info", icon: "pass", meter: "" };
    if (kategori === "Dapat Dipertimbangkan") return { cls: "badge-warn", icon: "warn", meter: "is-warn" };
    if (kategori === "Perlu Verifikasi HRD") return { cls: "badge-verify", icon: "verify", meter: "is-verify" };
    return { cls: "badge-fail", icon: "fail", meter: "is-fail" };
  }

  function normalizedCategoryKey(kategori) {
    if (kategori.startsWith("Tidak Direkomendasikan")) return "Tidak Direkomendasikan";
    return kategori;
  }

  function getSelectedPositionConfig() {
    const key = els.posisiSelect.value;
    return state.positions.find((p) => p.key === key) || null;
  }

  function renderPositionDetails(posKey) {
    const pos = state.positions.find((p) => p.key === posKey);
    if (!pos) return;

    els.jobDescBox.textContent = pos.deskripsi_pekerjaan;
    els.hardReqList.innerHTML = pos.hard_requirements_label
      .map((item) => `<li>${escapeHtml(item)}</li>`)
      .join("");

    els.criteriaTableBody.innerHTML = pos.kriteria
      .map(
        (k) => `
        <tr>
          <td><strong>${escapeHtml(k.kode)}</strong></td>
          <td>${escapeHtml(k.nama)}</td>
          <td class="num-col">${Number(k.aai)} - ${Number(k.ai)}</td>
          <td class="num-col">${Math.round(k.bobot * 100)}%</td>
        </tr>`
      )
      .join("");
  }

  function renderSelectedFiles() {
    if (state.selectedFiles.length === 0) {
      els.selectedFilesWrap.hidden = true;
      els.selectedFilesList.innerHTML = "";
      return;
    }

    els.selectedFilesWrap.hidden = false;
    els.selectedFilesCount.textContent = `${state.selectedFiles.length} berkas siap diproses`;
    els.selectedFilesList.innerHTML = state.selectedFiles
      .map(
        (f, i) => `
        <li class="file-item">
          <span class="file-name" title="${escapeHtml(f.name)}">${escapeHtml(f.name)}</span>
          <button type="button" class="file-remove-btn" data-remove-idx="${i}" aria-label="Hapus ${escapeHtml(f.name)}">Hapus</button>
        </li>`
      )
      .join("");

    els.selectedFilesList.querySelectorAll("[data-remove-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.removeIdx);
        state.selectedFiles.splice(idx, 1);
        renderSelectedFiles();
      });
    });
  }

  function addFiles(fileList) {
    const incoming = Array.from(fileList || []);
    for (const f of incoming) {
      const exists = state.selectedFiles.some(
        (old) => old.name === f.name && old.size === f.size
      );
      if (!exists) state.selectedFiles.push(f);
    }
    renderSelectedFiles();
  }

  function renderCategoryFilter(ringkasan, total) {
    const items = [
      { key: "ALL", label: "Semua", count: total },
      { key: "Perlu Verifikasi HRD", label: "Perlu Verifikasi HRD", count: ringkasan["Perlu Verifikasi HRD"] || 0 },
      { key: "Sangat Direkomendasikan", label: "Sangat Direkomendasikan", count: ringkasan["Sangat Direkomendasikan"] || 0 },
      { key: "Direkomendasikan", label: "Direkomendasikan", count: ringkasan["Direkomendasikan"] || 0 },
      { key: "Dapat Dipertimbangkan", label: "Dapat Dipertimbangkan", count: ringkasan["Dapat Dipertimbangkan"] || 0 },
      { key: "Tidak Direkomendasikan", label: "Tidak Direkomendasikan", count: ringkasan["Tidak Direkomendasikan"] || 0 },
    ];

    els.categoryFilter.innerHTML = items
      .map(
        (item) => `
        <button
          type="button"
          class="seg-btn ${state.activeCategory === item.key ? "is-active" : ""}"
          data-filter="${escapeHtml(item.key)}"
          aria-pressed="${state.activeCategory === item.key ? "true" : "false"}"
        >
          <span>${escapeHtml(item.label)}</span>
          <span class="seg-count">${item.count}</span>
        </button>`
      )
      .join("");

    els.categoryFilter.querySelectorAll("[data-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeCategory = btn.dataset.filter;
        if (state.lastResult) {
          renderCategoryFilter(state.lastResult.ringkasan_kategori, state.lastResult.jumlah_kandidat);
          renderCandidateRows(state.lastResult.kandidat);
        }
      });
    });
  }

  function syncModeUi() {
    const isOperasional = state.modeOperasi === "operasional";
    els.modeEvaluasiBtn.classList.toggle("is-active", !isOperasional);
    els.modeEvaluasiBtn.setAttribute("aria-pressed", !isOperasional ? "true" : "false");
    els.modeOperasionalBtn.classList.toggle("is-active", isOperasional);
    els.modeOperasionalBtn.setAttribute("aria-pressed", isOperasional ? "true" : "false");

    els.mcdaModeSummary.textContent = isOperasional
      ? "Mode Operasional aktif. Bobot dan ambang dapat disesuaikan."
      : "Mode Evaluasi aktif. Bobot dan ambang dibekukan sesuai bawaan.";

    const pillLabel = els.mcdaModePill.querySelector("span");
    if (pillLabel) {
      pillLabel.textContent = isOperasional ? "Mode Operasional" : "Mode Evaluasi";
    }

    const inputs = [
      ...Array.from(els.mcdaWeightsWrap.querySelectorAll("input[data-weight-code]")),
      els.thSangat,
      els.thRek,
      els.thPert,
    ];
    inputs.forEach((inp) => {
      inp.disabled = !isOperasional;
    });
    els.applyMcdaBtn.disabled = !isOperasional;
    els.resetMcdaBtn.disabled = !isOperasional;
  }

  function updateWeightSumLabel() {
    const inputs = Array.from(els.mcdaWeightsWrap.querySelectorAll("input[data-weight-code]"));
    const total = inputs.reduce((acc, inp) => acc + (Number(inp.value) || 0), 0);
    const rounded = Math.round(total * 10) / 10;
    els.weightSumLabel.textContent = `Total: ${rounded}%${Math.abs(rounded - 100) > 0.1 ? " (dinormalisasi)" : ""}`;
  }

  function renderMcdaTuningPanel(data) {
    state.modeOperasi = data.mode_operasi || "evaluasi";
    els.mcdaWeightsWrap.innerHTML = data.kriteria
      .map(
        (k) => `
        <div class="mcda-row">
          <label for="w_${escapeHtml(k.kode)}">${escapeHtml(k.kode)} &middot; ${escapeHtml(k.nama)} (%)</label>
          <input
            type="number"
            id="w_${escapeHtml(k.kode)}"
            data-weight-code="${escapeHtml(k.kode)}"
            min="0"
            max="100"
            step="1"
            value="${Math.round(k.bobot * 100)}"
          />
        </div>`
      )
      .join("");

    els.mcdaWeightsWrap.querySelectorAll("input[data-weight-code]").forEach((inp) => {
      inp.addEventListener("input", updateWeightSumLabel);
    });
    updateWeightSumLabel();

    els.thSangat.value = Number(data.ambang.sangat_direkomendasikan).toFixed(2);
    els.thRek.value = Number(data.ambang.direkomendasikan).toFixed(2);
    els.thPert.value = Number(data.ambang.dapat_dipertimbangkan).toFixed(2);

    syncModeUi();
  }

  function collectMcdaParams() {
    const customWeights = {};
    els.mcdaWeightsWrap.querySelectorAll("input[data-weight-code]").forEach((inp) => {
      customWeights[inp.dataset.weightCode] = Math.max(0, Number(inp.value) || 0);
    });
    const customAmbang = {
      sangat_direkomendasikan: Number(els.thSangat.value) || 0.72,
      direkomendasikan: Number(els.thRek.value) || 0.60,
      dapat_dipertimbangkan: Number(els.thPert.value) || 0.48,
    };
    return { customWeights, customAmbang };
  }

  function formatDomisiliChip(ext) {
    if (ext.domisili_status === "jateng" || ext.domisili_status === "semarang" || ext.domisili_status === "jateng_lain") {
      return `Domisili: ${ext.domisili} (1,0)`;
    }
    if (ext.domisili_status === "luar_jateng") {
      return `Domisili: ${ext.domisili} (0,7)`;
    }
    return "Domisili: Tidak tercantum";
  }

  function renderCandidateRows(kandidatList) {
    const filtered =
      state.activeCategory === "ALL"
        ? kandidatList
        : kandidatList.filter((k) => normalizedCategoryKey(k.kategori) === state.activeCategory);

    if (filtered.length === 0) {
      els.resultsTableBody.innerHTML = "";
      els.filterEmptyNotice.hidden = false;
      return;
    }

    els.filterEmptyNotice.hidden = true;
    els.resultsTableBody.innerHTML = filtered
      .map((k) => {
        const ext = k.extracted;
        const meta = badgeMeta(k.kategori);
        const sertText = ext.sertifikasi && ext.sertifikasi.length ? ext.sertifikasi.join(", ") : "tidak terdeteksi";
        const isLolos = k.status_syarat === "lolos";
        const isVerif = k.status_syarat === "perlu_verifikasi";

        let rankHtml = '<span class="rank-badge is-muted">-</span>';
        if (k.rank !== null && k.rank !== undefined) {
          rankHtml = `<span class="rank-badge ${k.rank === 1 ? "is-top" : ""}">#${k.rank}</span>`;
        } else if (isVerif) {
          rankHtml = '<span class="rank-badge is-verify">T3</span>';
        }

        const fkiText = k.f_K_i !== null && k.f_K_i !== undefined ? Number(k.f_K_i).toFixed(4) : "-";
        const fkiPct = k.f_K_i !== null && k.f_K_i !== undefined
          ? Math.max(0, Math.min(100, Math.round(Number(k.f_K_i) * 100)))
          : 0;

        let statusBadge = "";
        if (isLolos) {
          statusBadge = `<span class="badge badge-pass">${statusIconSvg("pass")}<span>Syarat Wajib: Lulus</span></span>`;
        } else if (isVerif) {
          statusBadge = `<span class="badge badge-verify">${statusIconSvg("verify")}<span>Menunggu Verifikasi HRD</span></span>`;
        } else {
          statusBadge = `<span class="badge badge-fail">${statusIconSvg("fail")}<span>Syarat Wajib: Gagal</span></span>`;
        }

        const waButton =
          ext.whatsapp_link && ext.whatsapp_link !== "-"
            ? `<a href="${escapeHtml(ext.whatsapp_link)}" target="_blank" rel="noopener noreferrer" class="btn btn-tinted btn-small">WhatsApp</a>`
            : `<button type="button" class="btn btn-secondary btn-small" disabled>No. WA Kosong</button>`;

        const editBtnClass = isVerif ? "btn btn-primary btn-small" : "btn btn-secondary btn-small";
        const editBtnLabel = isVerif ? "Verifikasi & Koreksi" : "Koreksi Data";

        const alasanHtml = !isLolos
          ? `<p class="hard-reason">${escapeHtml(k.catatan_hard_req)}</p>`
          : "";

        const gapHtml =
          isLolos && k.celah_utama && k.celah_utama !== "Tidak ada kesenjangan berarti"
            ? `<p class="rec-gap">Celah utama: ${escapeHtml(k.celah_utama)}</p>`
            : "";

        const trainingHtml = k.saran_pelatihan
          ? `<p class="rec-training">${escapeHtml(k.saran_pelatihan)}</p>`
          : "";

        const genderChip = ext.gender
          ? `<span class="meta-chip">Gender: ${escapeHtml(ext.gender)}</span>`
          : "";

        const hrdChip = ext.hrd_terverifikasi
          ? `<span class="meta-chip is-verified">Terkonfirmasi HRD</span>`
          : "";

        const scoreCaption = isLolos
          ? "Utilitas MARCOS f(Ki)"
          : (isVerif ? "Menunggu verifikasi Tahap 3" : "Dikeluarkan dari matriks MARCOS");

        return `
          <tr>
            <td class="col-rank">${rankHtml}</td>
            <td>
              <strong class="cand-name">${escapeHtml(k.nama)}</strong>
              <span class="cand-file">${escapeHtml(k.file)}</span>
              <div class="attr-meta">
                <span class="meta-chip">${escapeHtml(ext.pendidikan)}</span>
                <span class="meta-chip">Pengalaman ${escapeHtml(ext.pengalaman_tahun)} thn</span>
                <span class="meta-chip">${escapeHtml(formatDomisiliChip(ext))}</span>
                <span class="meta-chip">Sertifikasi: ${escapeHtml(sertText)}</span>
                ${genderChip}
                ${hrdChip}
              </div>
            </td>
            <td class="col-score">
              <div class="score-primary">${fkiText}</div>
              <div class="score-caption">${scoreCaption}</div>
              <div class="score-meter" aria-hidden="true">
                <div class="score-meter-fill ${meta.meter}" style="width: ${fkiPct}%"></div>
              </div>
              <div class="sem-compare">
                <span>SBERT (Top-2)</span><strong>${Number(k.sim_sbert).toFixed(4)}</strong>
                <span>Potongan CV</span><strong>${k.jumlah_chunk || 1} chunk</strong>
              </div>
            </td>
            <td>
              <div class="badge-row">
                <span class="badge ${meta.cls}">${statusIconSvg(meta.icon)}<span>${escapeHtml(k.kategori)}</span></span>
                ${statusBadge}
              </div>
              ${alasanHtml}
              <p class="rec-detail">${escapeHtml(k.tindak_lanjut)}</p>
              ${gapHtml}
              ${trainingHtml}
            </td>
            <td class="col-act">
              <div class="row-actions">
                <button type="button" class="${editBtnClass}" data-edit-id="${k.id}">${editBtnLabel}</button>
                ${waButton}
              </div>
            </td>
          </tr>`;
      })
      .join("");

    els.resultsTableBody.querySelectorAll("[data-edit-id]").forEach((btn) => {
      btn.addEventListener("click", () => openEditModal(Number(btn.dataset.editId)));
    });
  }

  function renderMatrixTab(matrixKey) {
    if (!state.lastResult) return;
    state.activeMatrix = matrixKey;

    els.tabButtons.forEach((btn) => {
      const active = btn.dataset.matrix === matrixKey;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    const tableData = state.lastResult.marcos[matrixKey];
    if (!tableData || !tableData.rows || tableData.rows.length === 0) {
      els.matrixEmptyNotice.hidden = false;
      els.matrixTableWrap.hidden = true;
      els.matrixTableHead.innerHTML = "";
      els.matrixTableBody.innerHTML = "";
      return;
    }

    els.matrixEmptyNotice.hidden = true;
    els.matrixTableWrap.hidden = false;
    const cols = tableData.columns;

    els.matrixTableHead.innerHTML = `
      <tr>
        <th scope="col">Alternatif / Acuan</th>
        ${cols.map((c) => `<th scope="col" class="num-col">${escapeHtml(c)}</th>`).join("")}
      </tr>`;

    const aiRows = tableData.rows.filter((r) => r.label === "AI");
    const aaiRows = tableData.rows.filter((r) => r.label === "AAI");
    const candRows = tableData.rows.filter((r) => r.label !== "AI" && r.label !== "AAI");
    const orderedRows = [...aiRows, ...candRows, ...aaiRows];

    els.matrixTableBody.innerHTML = orderedRows
      .map((row) => {
        const isIdeal = row.label === "AI";
        const isAnti = row.label === "AAI";
        const rowClass = isIdeal ? "row-ideal" : isAnti ? "row-anti-ideal" : "";
        return `
          <tr class="${rowClass}">
            <td><strong>${escapeHtml(row.label)}</strong></td>
            ${row.values.map((v) => `<td class="num-col">${Number(v).toFixed(4)}</td>`).join("")}
          </tr>`;
      })
      .join("");
  }

  function renderResults(data) {
    state.lastResult = data;
    state.activeCategory = "ALL";

    setEngineBadge("is-ready", `Sentence-BERT · ${data.model_semantik}`);

    els.resultTitle.textContent = `Hasil Screening: ${data.nama_posisi}`;
    els.resultSubtitle.textContent =
      `${data.jumlah_kandidat} CV diproses · ${data.jumlah_masuk_marcos} masuk pemeringkatan`;

    if (data.jumlah_perlu_verifikasi > 0) {
      els.verifyBanner.hidden = false;
      els.verifyBannerText.innerHTML =
        `<strong>${data.jumlah_perlu_verifikasi} kandidat perlu verifikasi HRD</strong> karena ada data wajib yang belum terbaca. ` +
        `Klik <strong>Verifikasi &amp; Koreksi</strong> pada kandidat terkait.`;
    } else {
      els.verifyBanner.hidden = true;
    }

    if (data.ditolak_scanned && data.ditolak_scanned.length > 0) {
      els.rejectedBox.hidden = false;
      els.rejectedBox.innerHTML =
        `<div><strong>Berkas ditolak:</strong> ` +
        data.ditolak_scanned.map((r) => `${escapeHtml(r.file)}: ${escapeHtml(r.alasan)}`).join("; ") +
        "</div>";
    } else {
      els.rejectedBox.hidden = true;
    }

    renderCategoryFilter(data.ringkasan_kategori, data.jumlah_kandidat);
    renderCandidateRows(data.kandidat);
    renderMcdaTuningPanel(data);
    renderMatrixTab(state.activeMatrix);

    els.emptyState.hidden = true;
    els.resultsContainer.hidden = false;
  }

  function getModalFocusables() {
    return Array.from(
      els.editModal.querySelectorAll(
        'button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled])'
      )
    );
  }

  function openEditModal(kandidatId) {
    if (!state.lastResult) return;
    const target = state.lastResult.kandidat.find((k) => k.id === kandidatId);
    if (!target) return;

    state.lastFocusedBeforeModal = document.activeElement;
    const ext = target.extracted;
    const posCfg = getSelectedPositionConfig();
    const hr = posCfg ? posCfg.hard_requirements : {};

    els.editId.value = String(target.id);
    els.editNama.value = ext.nama || "";
    els.editPendidikan.value = ext.pendidikan || "Tidak Terdeteksi";
    els.editPengalaman.value = String(ext.pengalaman_tahun ?? 0);
    els.editGender.value = ext.gender || "";
    els.editDomisiliStatus.value =
      ext.domisili_status === "semarang" || ext.domisili_status === "jateng_lain"
        ? "jateng"
        : (ext.domisili_status || "kosong");
    els.editDomisiliLabel.value = ext.domisili && ext.domisili !== "Tidak Tercantum" ? ext.domisili : "";
    els.editSertifikasi.value = (ext.sertifikasi || []).join(", ");

    if (hr.wajib_bidang_pengalaman) {
      els.editBidangGroup.hidden = false;
      els.editBidangLabel.textContent = `Pengalaman Sesuai Bidang ${hr.label_bidang_pengalaman || "Posisi"}?`;
      if (ext.bidang_pengalaman_sesuai === true) {
        els.editBidangSesuai.value = "true";
      } else if (ext.bidang_pengalaman_sesuai === false) {
        els.editBidangSesuai.value = "false";
      } else {
        els.editBidangSesuai.value = "auto";
      }
    } else {
      els.editBidangGroup.hidden = true;
    }

    if (target.alasan_verifikasi && target.alasan_verifikasi.length > 0) {
      els.modalVerifyAlert.hidden = false;
      els.modalVerifyAlert.innerHTML =
        `<div><strong>Catatan Verifikasi Tahap 3:</strong> ${escapeHtml(target.alasan_verifikasi.join("; "))}</div>`;
    } else {
      els.modalVerifyAlert.hidden = true;
    }

    els.editModal.hidden = false;
    els.editNama.focus();
  }

  function closeEditModal() {
    els.editModal.hidden = true;
    if (state.lastFocusedBeforeModal && typeof state.lastFocusedBeforeModal.focus === "function") {
      state.lastFocusedBeforeModal.focus();
    }
  }

  async function recalculateWithMcda(kandidatList, resetDefault, loadingText) {
    if (!state.lastResult) return;
    clearAlerts();
    setBusy(true, "Menghitung Ulang MARCOS...", loadingText || "Memperbarui skor utilitas Reference-Bounded MARCOS...");

    const bodyPayload = {
      posisi_key: state.lastResult.posisi_key,
      mode_operasi: state.modeOperasi,
      kandidat: kandidatList,
    };

    if (state.modeOperasi === "operasional" && !resetDefault) {
      const { customWeights, customAmbang } = collectMcdaParams();
      bodyPayload.custom_weights = customWeights;
      bodyPayload.custom_ambang = customAmbang;
    }

    try {
      const res = await fetch("/api/recalculate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyPayload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Gagal menghitung ulang peringkat MARCOS.");
      renderResults(data);
      if (resetDefault) {
        showInfo("Bobot dan ambang dikembalikan ke bawaan.");
      } else if (state.modeOperasi === "operasional") {
        showInfo("Peringkat diperbarui.");
      } else {
        showInfo("Data disimpan dan peringkat diperbarui.");
      }
    } catch (err) {
      showError(err.message);
      els.resultsContainer.hidden = false;
    } finally {
      setBusy(false);
    }
  }

  async function runSampleSimulation() {
    clearAlerts();
    setBusy(
      true,
      "Memuat simulasi...",
      "Menghitung kecocokan semantik dan peringkat kandidat."
    );

    try {
      const res = await fetch("/api/sample", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          posisi: els.posisiSelect.value,
          mode_operasi: state.modeOperasi,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Gagal memuat simulasi.");
      renderResults(data);
      showInfo("Data simulasi berhasil dimuat.");
    } catch (err) {
      showError(err.message);
      if (state.lastResult) {
        els.resultsContainer.hidden = false;
      } else {
        els.emptyState.hidden = false;
      }
    } finally {
      setBusy(false);
    }
  }

  async function init() {
    try {
      const res = await fetch("/api/positions");
      const data = await res.json();
      state.positions = data.positions || [];

      els.posisiSelect.innerHTML = state.positions
        .map((p) => `<option value="${escapeHtml(p.key)}">${escapeHtml(p.nama_posisi)}</option>`)
        .join("");

      if (data.engine_error) {
        setEngineBadge("is-error", "Sentence-BERT belum siap");
      } else {
        setEngineBadge("is-ready", `Sentence-BERT · ${data.model_semantik}`);
      }

      if (state.positions.length > 0) {
        renderPositionDetails(state.positions[0].key);
      }
    } catch (err) {
      setEngineBadge("is-error", "Gagal memuat konfigurasi");
      showError("Gagal memuat konfigurasi 5 posisi dari server lokal.");
    }
  }

  // Event Listeners
  els.posisiSelect.addEventListener("change", () => {
    renderPositionDetails(els.posisiSelect.value);
  });

  els.chooseFilesBtn.addEventListener("click", () => els.fileInput.click());
  els.fileInput.addEventListener("change", (e) => {
    addFiles(e.target.files);
    els.fileInput.value = "";
  });

  els.clearFilesBtn.addEventListener("click", () => {
    state.selectedFiles = [];
    renderSelectedFiles();
  });

  ["dragenter", "dragover"].forEach((evt) => {
    els.dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      els.dropzone.classList.add("is-dragover");
    });
  });

  ["dragleave", "drop"].forEach((evt) => {
    els.dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      els.dropzone.classList.remove("is-dragover");
    });
  });

  els.dropzone.addEventListener("drop", (e) => {
    addFiles(e.dataTransfer.files);
  });

  els.uploadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAlerts();

    if (state.selectedFiles.length === 0) {
      showError("Pilih minimal satu berkas CV PDF terlebih dahulu, atau gunakan tombol Muat Contoh Simulasi.");
      return;
    }

    const formData = new FormData();
    formData.append("posisi", els.posisiSelect.value);
    formData.append("mode_operasi", state.modeOperasi);
    state.selectedFiles.forEach((f) => formData.append("files", f));

    setBusy(
      true,
      `Memproses ${state.selectedFiles.length} CV...`,
      "Menghitung kecocokan semantik dan peringkat kandidat."
    );

    try {
      const res = await fetch("/api/screen", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) {
        const extra =
          data.ditolak_scanned && data.ditolak_scanned.length
            ? " Detail: " + data.ditolak_scanned.map((r) => `${r.file} (${r.alasan})`).join("; ")
            : "";
        throw new Error((data.error || "Gagal memproses berkas CV.") + extra);
      }
      renderResults(data);
    } catch (err) {
      showError(err.message);
      if (state.lastResult) {
        els.resultsContainer.hidden = false;
      } else {
        els.emptyState.hidden = false;
      }
    } finally {
      setBusy(false);
    }
  });

  els.sampleBtn.addEventListener("click", runSampleSimulation);
  if (els.emptySampleBtn) {
    els.emptySampleBtn.addEventListener("click", runSampleSimulation);
  }

  els.tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => renderMatrixTab(btn.dataset.matrix));
  });

  els.modeEvaluasiBtn.addEventListener("click", () => {
    if (state.modeOperasi === "evaluasi") return;
    state.modeOperasi = "evaluasi";
    syncModeUi();
    if (state.lastResult) {
      recalculateWithMcda(
        state.lastResult.kandidat,
        true,
        "Mengembalikan ke Mode Evaluasi..."
      );
    }
  });

  els.modeOperasionalBtn.addEventListener("click", () => {
    if (state.modeOperasi === "operasional") return;
    state.modeOperasi = "operasional";
    syncModeUi();
    showInfo("Mode Operasional aktif. Ubah bobot atau ambang lalu klik Terapkan Perubahan.");
  });

  els.applyMcdaBtn.addEventListener("click", () => {
    if (!state.lastResult || state.modeOperasi !== "operasional") return;
    recalculateWithMcda(
      state.lastResult.kandidat,
      false,
      "Menghitung ulang peringkat..."
    );
  });

  els.resetMcdaBtn.addEventListener("click", () => {
    if (!state.lastResult) return;
    recalculateWithMcda(
      state.lastResult.kandidat,
      true,
      "Mengembalikan konfigurasi bawaan..."
    );
  });

  els.modalCloseBtn.addEventListener("click", closeEditModal);
  els.modalCancelBtn.addEventListener("click", closeEditModal);
  els.editModal.addEventListener("click", (e) => {
    if (e.target === els.editModal) closeEditModal();
  });

  document.addEventListener("keydown", (e) => {
    if (els.editModal.hidden) return;
    if (e.key === "Escape") {
      closeEditModal();
      return;
    }
    if (e.key === "Tab") {
      const focusables = getModalFocusables();
      if (focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  });

  els.editForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!state.lastResult) return;

    const targetId = Number(els.editId.value);
    const updatedList = state.lastResult.kandidat.map((k) => {
      if (k.id !== targetId) return k;
      const cloned = structuredClone(k);
      cloned.extracted.nama = els.editNama.value.trim() || cloned.extracted.nama;
      cloned.extracted.pendidikan = els.editPendidikan.value;
      cloned.extracted.pengalaman_tahun = Math.max(0, Number(els.editPengalaman.value) || 0);
      cloned.extracted.pengalaman_perlu_verifikasi = false;
      cloned.extracted.gender = els.editGender.value || null;

      const domStatus = els.editDomisiliStatus.value;
      cloned.extracted.domisili_status = domStatus;
      const customCity = els.editDomisiliLabel.value.trim();
      if (domStatus === "jateng") {
        cloned.extracted.domisili = customCity || "Jawa Tengah";
        cloned.extracted.domisili_skor = 1.0;
        cloned.extracted.domisili_jateng = true;
      } else if (domStatus === "luar_jateng") {
        cloned.extracted.domisili = customCity || "Luar Jawa Tengah";
        cloned.extracted.domisili_skor = 0.7;
        cloned.extracted.domisili_jateng = false;
      } else {
        cloned.extracted.domisili = "Tidak Tercantum";
        cloned.extracted.domisili_skor = 0.0;
        cloned.extracted.domisili_jateng = false;
      }

      if (!els.editBidangGroup.hidden) {
        const bVal = els.editBidangSesuai.value;
        cloned.extracted.bidang_pengalaman_sesuai =
          bVal === "true" ? true : bVal === "false" ? false : null;
      }

      cloned.extracted.sertifikasi = els.editSertifikasi.value
        .split(",")
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);
      cloned.extracted.hrd_terverifikasi = true;
      return cloned;
    });

    closeEditModal();
    await recalculateWithMcda(
      updatedList,
      false,
      "Menyimpan konfirmasi HRD dan menghitung ulang skor Reference-Bounded MARCOS..."
    );
  });

  els.exportBtn.addEventListener("click", async () => {
    if (!state.lastResult) return;
    clearAlerts();
    try {
      const res = await fetch("/api/export-excel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          nama_posisi: state.lastResult.nama_posisi,
          kandidat: state.lastResult.kandidat,
        }),
      });
      if (!res.ok) {
        const errData = await res.json();
        throw new Error(errData.error || "Gagal mengekspor Excel.");
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `hasil_screening_${state.lastResult.posisi_key}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      showError(err.message);
    }
  });

  init();
})();
