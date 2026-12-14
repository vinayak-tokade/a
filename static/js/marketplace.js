(() => {
  const { showToast, formatDateTime, escapeHtml, refreshNavBalance } = window.SkillSwap;

  const searchInput = document.getElementById("market-search");
  const categorySelect = document.getElementById("market-category");
  const levelSelect = document.getElementById("market-level");
  const sortSelect = document.getElementById("market-sort");
  const resetBtn = document.getElementById("market-reset");
  const emptyResetBtn = document.getElementById("market-empty-reset");

  const loadingEl = document.getElementById("marketplace-loading");
  const gridEl = document.getElementById("marketplace-grid");
  const emptyEl = document.getElementById("marketplace-empty");
  const countEl = document.getElementById("marketplace-count");

  const bookingModal = document.getElementById("booking-modal");
  const closeBookingBtn = document.getElementById("close-booking-modal");
  const cancelBookingBtn = document.getElementById("cancel-booking-modal");
  const bookingForm = document.getElementById("booking-form");
  const bookingSummary = document.getElementById("booking-summary");
  const bookOfferIdTag = document.getElementById("book-offer-id");
  const bookOfferInput = document.getElementById("book-offer-input");
  const slotRadioList = document.getElementById("slot-radio-list");
  const bookingError = document.getElementById("booking-error");
  const confirmBookingBtn = document.getElementById("confirm-booking-btn");

  let offersCache = [];
  let currentMemberId = null;
  let initialOfferHandled = false;

  async function loadOffers() {
    loadingEl.classList.remove("hidden");
    gridEl.classList.add("hidden");
    emptyEl.classList.add("hidden");

    const params = new URLSearchParams({
      search: searchInput.value.trim(),
      category: categorySelect.value,
      level: levelSelect.value,
      sort: sortSelect.value,
    });

    try {
      const res = await fetch(`/api/offers?${params.toString()}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load offers");
      offersCache = data.offers || [];
      currentMemberId = data.current_member_id;
      renderOffers();

      if (!initialOfferHandled && window.INITIAL_OFFER_ID) {
        initialOfferHandled = true;
        const target = offersCache.find((o) => o.id === window.INITIAL_OFFER_ID);
        if (target && target.open_slots > 0 && target.mentor_id !== currentMemberId) {
          openBookingModal(target.id);
        }
      }
    } catch (err) {
      loadingEl.classList.add("hidden");
      showToast(err.message, true);
    }
  }

  function renderOffers() {
    loadingEl.classList.add("hidden");
    countEl.textContent = `${offersCache.length} offer${offersCache.length === 1 ? "" : "s"} found`;

    if (offersCache.length === 0) {
      gridEl.classList.add("hidden");
      emptyEl.classList.remove("hidden");
      return;
    }

    emptyEl.classList.add("hidden");
    gridEl.classList.remove("hidden");

    gridEl.innerHTML = offersCache
      .map((offer) => {
        const isOwn = offer.mentor_id === currentMemberId;
        const isFull = offer.open_slots === 0;
        const ratingText = offer.rating_count > 0 ? `${offer.avg_rating} (${offer.rating_count})` : "New";

        let actionHtml = "";
        if (isFull) {
          actionHtml = `<button type="button" class="btn btn-secondary btn-sm" disabled>Fully Booked</button>`;
        } else if (isOwn) {
          actionHtml = `<button type="button" class="btn btn-secondary btn-sm" disabled title="You cannot book your own offer">Your Offer</button>`;
        } else {
          actionHtml = `<button type="button" class="btn btn-primary btn-sm" data-book-offer="${escapeHtml(offer.id)}">Book Now</button>`;
        }

        return `
          <article class="offer-card">
            <div class="offer-top">
              <span class="category-tag">${escapeHtml(offer.category)}</span>
              <span class="level-tag">${escapeHtml(offer.level)}</span>
            </div>

            <div>
              <span class="offer-id-code">${escapeHtml(offer.id)}</span>
              <h3 class="offer-title">${escapeHtml(offer.title)}</h3>
              <div class="offer-mentor">Mentor: <strong>${escapeHtml(offer.mentor_name)}</strong></div>
            </div>

            <p class="offer-desc">${escapeHtml(offer.description)}</p>

            <div class="offer-meta">
              <div class="meta-item">
                <span>Rating</span>
                <strong>★ ${ratingText}</strong>
              </div>
              <div class="meta-item">
                <span>Duration</span>
                <strong>${offer.duration_minutes} min</strong>
              </div>
              <div class="meta-item">
                <span>Cost</span>
                <strong>${offer.credit_cost} Credits</strong>
              </div>
              <div class="meta-item">
                <span>Open Slots</span>
                <strong>${offer.open_slots}</strong>
              </div>
            </div>

            <div class="offer-footer">
              <span class="slots-badge ${isFull ? "full" : ""}">
                ${isFull ? "Fully Booked" : `${offer.open_slots} slots open`}
              </span>
              ${actionHtml}
            </div>
          </article>
        `;
      })
      .join("");
  }

  function openBookingModal(offerId) {
    const offer = offersCache.find((o) => o.id === offerId);
    if (!offer) return;

    bookingError.classList.add("hidden");
    bookingError.textContent = "";
    bookOfferIdTag.textContent = offer.id;
    bookOfferInput.value = offer.id;

    bookingSummary.innerHTML = `
      <strong>${escapeHtml(offer.title)}</strong> with <strong>${escapeHtml(offer.mentor_name)}</strong><br/>
      <span style="color: var(--text-muted);">
        Duration: ${offer.duration_minutes} min • Cost: <strong>${offer.credit_cost} credits</strong> • Level: ${escapeHtml(offer.level)}
      </span>
    `;

    if (!offer.slots || offer.slots.length === 0) {
      slotRadioList.innerHTML = `<p style="color: var(--text-muted); margin: 0;">No open slots available.</p>`;
      confirmBookingBtn.disabled = true;
    } else {
      confirmBookingBtn.disabled = false;
      slotRadioList.innerHTML = offer.slots
        .map(
          (slot, idx) => `
          <label class="slot-option">
            <input type="radio" name="slot_id" value="${escapeHtml(slot.id)}" ${idx === 0 ? "checked" : ""} />
            <span>${formatDateTime(slot.start_time)}</span>
          </label>
        `
        )
        .join("");
    }

    bookingModal.classList.remove("hidden");
  }

  function closeModal() {
    bookingModal.classList.add("hidden");
  }

  gridEl.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-book-offer]");
    if (btn) openBookingModal(btn.dataset.bookOffer);
  });

  if (closeBookingBtn) closeBookingBtn.addEventListener("click", closeModal);
  if (cancelBookingBtn) cancelBookingBtn.addEventListener("click", closeModal);
  bookingModal.addEventListener("click", (e) => {
    if (e.target === bookingModal) closeModal();
  });

  bookingForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    bookingError.classList.add("hidden");
    const offerId = bookOfferInput.value;
    const selectedSlot = bookingForm.querySelector('input[name="slot_id"]:checked');
    if (!selectedSlot) {
      bookingError.textContent = "Please select an available time slot.";
      bookingError.classList.remove("hidden");
      return;
    }

    confirmBookingBtn.disabled = true;
    confirmBookingBtn.textContent = "Booking...";

    try {
      const res = await fetch("/api/bookings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ offer_id: offerId, slot_id: selectedSlot.value }),
      });
      const data = await res.json();
      if (!res.ok) {
        bookingError.textContent = data.error || "Booking failed.";
        bookingError.classList.remove("hidden");
        return;
      }

      closeModal();
      showToast(`Confirmed! Booking ${data.booking.id} created.`);
      await Promise.all([refreshNavBalance(), loadOffers()]);
    } catch {
      bookingError.textContent = "Network error while creating booking.";
      bookingError.classList.remove("hidden");
    } finally {
      confirmBookingBtn.disabled = false;
      confirmBookingBtn.textContent = "Confirm Booking";
    }
  });

  function resetAllFilters() {
    searchInput.value = "";
    categorySelect.value = "all";
    levelSelect.value = "all";
    sortSelect.value = "rating_desc";
    loadOffers();
  }

  let debounceTimer = null;
  searchInput.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(loadOffers, 200);
  });
  categorySelect.addEventListener("change", loadOffers);
  levelSelect.addEventListener("change", loadOffers);
  sortSelect.addEventListener("change", loadOffers);
  resetBtn.addEventListener("click", resetAllFilters);
  emptyResetBtn.addEventListener("click", resetAllFilters);

  loadOffers();
})();
