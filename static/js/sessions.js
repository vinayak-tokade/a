(() => {
  const { showToast, formatDateTime, escapeHtml, refreshNavBalance } = window.SkillSwap;

  const loadingEl = document.getElementById("sessions-loading");
  const listEl = document.getElementById("sessions-list");
  const emptyEl = document.getElementById("sessions-empty");

  const rateModal = document.getElementById("rate-modal");
  const closeRateBtn = document.getElementById("close-rate-modal");
  const cancelRateBtn = document.getElementById("cancel-rate-modal");
  const rateForm = document.getElementById("rate-form");
  const rateBookingInput = document.getElementById("rate-booking-id");
  const rateLabelEl = document.getElementById("rate-session-label");
  const rateCommentEl = document.getElementById("rate-comment");
  const rateErrorEl = document.getElementById("rate-error");
  const starPicker = document.getElementById("star-picker");

  let selectedScore = 5;

  function renderStars(score) {
    selectedScore = score;
    starPicker.querySelectorAll(".star-btn").forEach((btn) => {
      const s = Number(btn.dataset.score);
      btn.classList.toggle("active", s <= score);
    });
  }

  starPicker.addEventListener("click", (e) => {
    const btn = e.target.closest(".star-btn");
    if (btn) renderStars(Number(btn.dataset.score));
  });

  async function loadSessions() {
    loadingEl.classList.remove("hidden");
    listEl.classList.add("hidden");
    emptyEl.classList.add("hidden");

    try {
      const res = await fetch("/api/sessions");
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load sessions");
      renderSessions(data.sessions || []);
    } catch (err) {
      loadingEl.classList.add("hidden");
      showToast(err.message, true);
    }
  }

  function renderSessions(sessions) {
    loadingEl.classList.add("hidden");
    if (sessions.length === 0) {
      listEl.classList.add("hidden");
      emptyEl.classList.remove("hidden");
      return;
    }

    emptyEl.classList.add("hidden");
    listEl.classList.remove("hidden");

    listEl.innerHTML = sessions
      .map((s) => {
        let actionsHtml = "";
        if (s.can_cancel) {
          actionsHtml += `
            <button type="button" class="btn btn-danger btn-sm"
                    data-cancel-id="${escapeHtml(s.id)}"
                    data-refund="${s.refund_preview}"
                    data-rule="${escapeHtml(s.refund_rule)}">
              Cancel Session (Refund: ${s.refund_preview} cr)
            </button>
          `;
        }
        if (s.can_rate) {
          actionsHtml += `
            <button type="button" class="btn btn-primary btn-sm"
                    data-rate-id="${escapeHtml(s.id)}"
                    data-rate-title="${escapeHtml(s.skill_title)}"
                    data-rate-mentor="${escapeHtml(s.mentor_name)}">
              Rate Mentor
            </button>
          `;
        } else if (s.rating_score) {
          actionsHtml += `<span class="status-badge">Rated ★ ${s.rating_score}/5</span>`;
        }

        const cancelInfo =
          s.status === "Cancelled"
            ? `<span>Refunded: <strong>${s.refunded_credits} cr</strong>${s.forfeited_credits > 0 ? ` • Platform Held: ${s.forfeited_credits} cr` : ""}</span>`
            : "";

        return `
          <article class="session-card">
            <div class="session-main">
              <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                <span class="mono" style="color: var(--text-muted);">${escapeHtml(s.id)}</span>
                <span class="status-pill status-pill-${escapeHtml(s.status)}">${escapeHtml(s.status)}</span>
                <span class="level-tag">${escapeHtml(s.category)}</span>
              </div>
              <h3>${escapeHtml(s.skill_title)}</h3>
              <div class="session-meta-row">
                <span>Mentor: <strong>${escapeHtml(s.mentor_name)}</strong></span>
                <span>Start: <strong>${formatDateTime(s.start_time)}</strong></span>
                <span>Duration: <strong>${s.duration_minutes} min</strong></span>
                <span>Paid: <strong>${s.credits_paid} cr</strong></span>
                ${cancelInfo}
              </div>
            </div>

            <div class="session-actions">
              ${actionsHtml}
            </div>
          </article>
        `;
      })
      .join("");
  }

  listEl.addEventListener("click", async (e) => {
    const cancelBtn = e.target.closest("[data-cancel-id]");
    if (cancelBtn) {
      const bookingId = cancelBtn.dataset.cancelId;
      const refund = cancelBtn.dataset.refund;
      const rule = cancelBtn.dataset.rule;
      if (!window.confirm(`Cancel booking ${bookingId}?\nRefund policy: ${rule}\nExpected refund: ${refund} credit(s).`)) {
        return;
      }

      cancelBtn.disabled = true;
      try {
        const res = await fetch(`/api/bookings/${encodeURIComponent(bookingId)}/cancel`, { method: "POST" });
        const data = await res.json();
        if (!res.ok) {
          showToast(data.error || "Cancellation failed.", true);
          cancelBtn.disabled = false;
          return;
        }
        showToast(`Cancelled ${bookingId}. Refunded ${data.refunded_credits} credit(s).`);
        await Promise.all([refreshNavBalance(), loadSessions()]);
      } catch {
        showToast("Network error while cancelling session.", true);
        cancelBtn.disabled = false;
      }
      return;
    }

    const rateBtn = e.target.closest("[data-rate-id]");
    if (rateBtn) {
      rateBookingInput.value = rateBtn.dataset.rateId;
      rateLabelEl.textContent = `${rateBtn.dataset.rateTitle} with ${rateBtn.dataset.rateMentor}`;
      rateCommentEl.value = "";
      rateErrorEl.classList.add("hidden");
      renderStars(5);
      rateModal.classList.remove("hidden");
    }
  });

  function closeRate() {
    rateModal.classList.add("hidden");
  }

  if (closeRateBtn) closeRateBtn.addEventListener("click", closeRate);
  if (cancelRateBtn) cancelRateBtn.addEventListener("click", closeRate);
  rateModal.addEventListener("click", (e) => {
    if (e.target === rateModal) closeRate();
  });

  rateForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    rateErrorEl.classList.add("hidden");
    const bookingId = rateBookingInput.value;

    try {
      const res = await fetch(`/api/bookings/${encodeURIComponent(bookingId)}/rate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ score: selectedScore, comment: rateCommentEl.value.trim() }),
      });
      const data = await res.json();
      if (!res.ok) {
        rateErrorEl.textContent = data.error || "Could not submit rating.";
        rateErrorEl.classList.remove("hidden");
        return;
      }
      closeRate();
      showToast("Rating saved! Offer average rating updated.");
      loadSessions();
    } catch {
      rateErrorEl.textContent = "Network error while saving rating.";
      rateErrorEl.classList.remove("hidden");
    }
  });

  loadSessions();
})();
