(() => {
  const { showToast, formatDateTime, refreshNavBalance } = window.SkillSwap;

  const watchDemoBtn = document.getElementById("watch-demo-btn");
  const demoModal = document.getElementById("demo-modal");
  const closeDemoBtn = document.getElementById("close-demo-modal");
  const demoDoneBtn = document.getElementById("demo-done-btn");

  const bookModal = document.getElementById("home-book-modal");
  const closeBookBtn = document.getElementById("close-home-book");
  const cancelBookBtn = document.getElementById("cancel-home-book");
  const bookForm = document.getElementById("home-book-form");
  const bookTitleEl = document.getElementById("home-book-title");
  const bookMetaEl = document.getElementById("home-book-meta");
  const bookOfferInput = document.getElementById("home-book-offer-id");
  const bookSlotList = document.getElementById("home-slot-list");
  const bookErrorEl = document.getElementById("home-book-error");
  const bookSubmitBtn = document.getElementById("home-book-submit");

  function closeDemo() {
    if (demoModal) demoModal.classList.add("hidden");
  }

  if (watchDemoBtn && demoModal) {
    watchDemoBtn.addEventListener("click", () => demoModal.classList.remove("hidden"));
  }
  if (closeDemoBtn) closeDemoBtn.addEventListener("click", closeDemo);
  if (demoDoneBtn) demoDoneBtn.addEventListener("click", closeDemo);
  if (demoModal) {
    demoModal.addEventListener("click", (e) => {
      if (e.target === demoModal) closeDemo();
    });
  }

  document.querySelectorAll(".fav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const saved = btn.classList.toggle("saved");
      btn.textContent = saved ? "♥" : "♡";
      showToast(saved ? "Saved to shortlist." : "Removed from shortlist.");
    });
  });

  async function openQuickBook(btn) {
    const offerId = btn.dataset.offerId;
    const title = btn.dataset.offerTitle;
    const mentor = btn.dataset.offerMentor;
    const cost = btn.dataset.offerCost;
    const duration = btn.dataset.offerDuration;

    bookErrorEl.classList.add("hidden");
    bookErrorEl.textContent = "";
    bookTitleEl.textContent = `Book: ${title}`;
    bookMetaEl.textContent = `Mentor: ${mentor} • ${duration} min • ${cost} Credits`;
    bookOfferInput.value = offerId;
    bookSlotList.innerHTML = `<p class="muted-text" style="margin: 0;">Loading available slots...</p>`;
    bookSubmitBtn.disabled = true;
    bookModal.classList.remove("hidden");

    try {
      const res = await fetch(`/api/slots?offer_id=${encodeURIComponent(offerId)}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not load slots.");

      const slots = data.slots || [];
      if (slots.length === 0) {
        bookSlotList.innerHTML = `<p class="muted-text" style="margin: 0;">No available slots left for this offer.</p>`;
        return;
      }

      bookSubmitBtn.disabled = false;
      bookSlotList.innerHTML = slots
        .map(
          (slot, idx) => `
          <label class="slot-option">
            <input type="radio" name="slot_id" value="${slot.id}" ${idx === 0 ? "checked" : ""} />
            <span>${formatDateTime(slot.start_time)}</span>
          </label>
        `
        )
        .join("");
    } catch (err) {
      bookErrorEl.textContent = err.message;
      bookErrorEl.classList.remove("hidden");
    }
  }

  document.querySelectorAll("[data-home-book]").forEach((btn) => {
    btn.addEventListener("click", () => openQuickBook(btn));
  });

  function closeBook() {
    if (bookModal) bookModal.classList.add("hidden");
  }

  if (closeBookBtn) closeBookBtn.addEventListener("click", closeBook);
  if (cancelBookBtn) cancelBookBtn.addEventListener("click", closeBook);
  if (bookModal) {
    bookModal.addEventListener("click", (e) => {
      if (e.target === bookModal) closeBook();
    });
  }

  if (bookForm) {
    bookForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      bookErrorEl.classList.add("hidden");
      const selected = bookForm.querySelector('input[name="slot_id"]:checked');
      if (!selected) {
        bookErrorEl.textContent = "Please choose a time slot.";
        bookErrorEl.classList.remove("hidden");
        return;
      }

      bookSubmitBtn.disabled = true;
      bookSubmitBtn.textContent = "Booking...";
      try {
        const res = await fetch("/api/bookings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            offer_id: bookOfferInput.value,
            slot_id: selected.value,
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          bookErrorEl.textContent = data.error || "Booking rejected.";
          bookErrorEl.classList.remove("hidden");
          bookSubmitBtn.disabled = false;
          bookSubmitBtn.textContent = "Confirm Booking";
          return;
        }
        closeBook();
        showToast(`Booked ${data.booking.id}!`);
        await refreshNavBalance();
        setTimeout(() => window.location.reload(), 700);
      } catch {
        bookErrorEl.textContent = "Network error while booking.";
        bookErrorEl.classList.remove("hidden");
        bookSubmitBtn.disabled = false;
        bookSubmitBtn.textContent = "Confirm Booking";
      }
    });
  }
})();
