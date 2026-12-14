(() => {
  const { showToast, formatDateTime, escapeHtml, refreshNavBalance } = window.SkillSwap;

  const form = document.getElementById("create-offer-form");
  const slotsContainer = document.getElementById("offer-slots-container");
  const addSlotBtn = document.getElementById("add-slot-btn");
  const formErrorEl = document.getElementById("mentor-form-error");
  const bookingsListEl = document.getElementById("mentor-bookings-list");
  const offersListEl = document.getElementById("mentor-offers-list");

  function defaultFutureSlotValue(daysAhead = 1, hour = 14) {
    const dt = new Date(Date.now() + daysAhead * 86400 * 1000);
    dt.setUTCHours(hour, 0, 0, 0);
    return dt.toISOString().slice(0, 16);
  }

  function addSlotInput(initialValue = "") {
    const row = document.createElement("div");
    row.className = "slot-input-row";
    row.innerHTML = `
      <input type="datetime-local" class="slot-datetime-input" value="${escapeHtml(initialValue)}" required />
      <button type="button" class="btn btn-secondary btn-sm remove-slot-btn" title="Remove slot">Remove</button>
    `;
    slotsContainer.appendChild(row);
  }

  slotsContainer.addEventListener("click", (e) => {
    const btn = e.target.closest(".remove-slot-btn");
    if (btn) {
      btn.closest(".slot-input-row").remove();
    }
  });

  addSlotBtn.addEventListener("click", () => {
    addSlotInput(defaultFutureSlotValue(2, 16));
  });

  async function loadDashboard() {
    try {
      const res = await fetch("/api/mentor/dashboard");
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load mentor desk");
      renderBookings(data.bookings || []);
      renderOffers(data.offers || []);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  function renderBookings(bookings) {
    if (bookings.length === 0) {
      bookingsListEl.innerHTML = `<div class="empty-box" style="padding: 22px;"><p style="margin: 0;">No learner bookings on your offers yet.</p></div>`;
      return;
    }

    bookingsListEl.innerHTML = bookings
      .map((b) => {
        let actionHtml = "";
        if (b.status === "Booked") {
          actionHtml = `
            <button type="button" class="btn btn-primary btn-sm"
                    data-complete-id="${escapeHtml(b.id)}"
                    ${b.can_complete ? "" : 'title="Session can be completed once its start time is reached"'}>
              Mark Completed (+${b.credits_paid} cr)
            </button>
          `;
        } else if (b.status === "Completed") {
          actionHtml = `<span class="status-badge">Earned +${b.credits_paid} cr</span>`;
        }

        return `
          <article class="session-card">
            <div class="session-main">
              <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                <span class="mono" style="color: var(--text-muted);">${escapeHtml(b.id)}</span>
                <span class="status-pill status-pill-${escapeHtml(b.status)}">${escapeHtml(b.status)}</span>
              </div>
              <h3>${escapeHtml(b.skill_title)}</h3>
              <div class="session-meta-row">
                <span>Learner: <strong>${escapeHtml(b.learner_name)}</strong> (${escapeHtml(b.learner_role)})</span>
                <span>Start: <strong>${formatDateTime(b.start_time)}</strong></span>
                <span>Duration: <strong>${b.duration_minutes} min</strong></span>
                <span>Credits: <strong>${b.credits_paid} cr</strong></span>
              </div>
            </div>
            <div class="session-actions">
              ${actionHtml}
            </div>
          </article>
        `;
      })
      .join("");
  }

  function renderOffers(offers) {
    if (offers.length === 0) {
      offersListEl.innerHTML = `<div class="empty-box" style="padding: 22px;"><p style="margin: 0;">You have not created any offers yet.</p></div>`;
      return;
    }

    offersListEl.innerHTML = offers
      .map((o) => `
        <div class="mentor-offer-row">
          <div>
            <span class="mono" style="color: var(--text-muted);">${escapeHtml(o.id)}</span>
            <strong style="margin-left: 8px;">${escapeHtml(o.title)}</strong>
            <div style="font-size: 0.82rem; color: var(--text-muted); margin-top: 2px;">
              ${escapeHtml(o.category)} • ${escapeHtml(o.level)} • ${o.duration_minutes} min • ${o.credit_cost} cr
            </div>
          </div>
          <div style="font-size: 0.84rem;">
            <strong>${o.open_slots}</strong> / ${o.total_slots} slots open
          </div>
        </div>
      `)
      .join("");
  }

  bookingsListEl.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-complete-id]");
    if (!btn) return;
    const bookingId = btn.dataset.completeId;
    btn.disabled = true;

    try {
      const res = await fetch(`/api/bookings/${encodeURIComponent(bookingId)}/complete`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.error || "Could not complete session.", true);
        btn.disabled = false;
        return;
      }
      showToast(`Completed! +${data.credits_earned} credit(s) added to your wallet.`);
      await Promise.all([refreshNavBalance(), loadDashboard()]);
    } catch {
      showToast("Network error while completing session.", true);
      btn.disabled = false;
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    formErrorEl.classList.add("hidden");

    const slotInputs = Array.from(slotsContainer.querySelectorAll(".slot-datetime-input"));
    const slots = slotInputs.map((el) => el.value).filter(Boolean);

    const payload = {
      title: document.getElementById("offer-title").value.trim(),
      category: document.getElementById("offer-category").value,
      level: document.getElementById("offer-level").value,
      duration_minutes: Number(document.getElementById("offer-duration").value),
      credit_cost: Number(document.getElementById("offer-cost").value),
      description: document.getElementById("offer-desc").value.trim(),
      slots,
    };

    try {
      const res = await fetch("/api/offers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        formErrorEl.textContent = data.error || "Could not create offer.";
        formErrorEl.classList.remove("hidden");
        return;
      }
      showToast(`Published '${data.offer.title}' (${data.offer.id})!`);
      form.reset();
      slotsContainer.innerHTML = "";
      addSlotInput(defaultFutureSlotValue(1, 15));
      loadDashboard();
    } catch {
      formErrorEl.textContent = "Network error while publishing offer.";
      formErrorEl.classList.remove("hidden");
    }
  });

  addSlotInput(defaultFutureSlotValue(1, 15));
  loadDashboard();
})();
