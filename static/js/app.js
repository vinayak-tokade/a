window.SkillSwap = (() => {
  const THEME_KEY = "skillswap_theme";
  const themeToggle = document.getElementById("theme-toggle");
  const notifBtn = document.getElementById("notif-btn");
  const notifPopover = document.getElementById("notif-popover");
  const profileBtn = document.getElementById("profile-pill-btn");
  const profileMenu = document.getElementById("profile-menu");
  const mobileMenuBtn = document.getElementById("mobile-menu-btn");
  const navLinks = document.getElementById("nav-links");

  function getTheme() {
    return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
  }

  function applyTheme(theme) {
    const next = theme === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      // ignore storage restrictions
    }
    if (themeToggle) {
      const label = next === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode";
      themeToggle.setAttribute("aria-label", label);
      themeToggle.setAttribute("title", label);
    }
  }

  applyTheme(getTheme());

  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      applyTheme(getTheme() === "dark" ? "light" : "dark");
    });
  }

  function showToast(message, isError = false) {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = isError ? "toast toast-error" : "toast";
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 3500);
  }

  function formatDateTime(iso) {
    if (!iso) return "—";
    const normalized = iso.endsWith("Z") ? iso : `${iso}Z`;
    const dt = new Date(normalized);
    if (Number.isNaN(dt.getTime())) return iso;
    return (
      dt.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "UTC",
      }) + " UTC"
    );
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text ?? "";
    return div.innerHTML;
  }

  async function refreshNavBalance() {
    try {
      const res = await fetch("/api/members/current");
      if (!res.ok) return;
      const data = await res.json();
      const balEl = document.getElementById("nav-credit-balance");
      if (balEl && data.member) balEl.textContent = data.member.balance;
    } catch {
      // ignore transient network errors
    }
  }

  if (notifBtn && notifPopover) {
    notifBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (profileMenu) profileMenu.classList.add("hidden");
      notifPopover.classList.toggle("hidden");
    });
  }

  if (profileBtn && profileMenu) {
    profileBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (notifPopover) notifPopover.classList.add("hidden");
      const open = !profileMenu.classList.toggle("hidden");
      profileBtn.setAttribute("aria-expanded", String(open));
    });

    profileMenu.addEventListener("click", async (e) => {
      const item = e.target.closest("[data-switch-member]");
      if (!item) return;
      const memberId = Number(item.dataset.switchMember);
      try {
        const res = await fetch("/api/members/switch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ member_id: memberId }),
        });
        const data = await res.json();
        if (!res.ok) {
          showToast(data.error || "Could not switch member.", true);
          return;
        }
        window.location.reload();
      } catch {
        showToast("Network error while switching member.", true);
      }
    });
  }

  document.addEventListener("click", (e) => {
    if (notifPopover && !notifPopover.contains(e.target) && !notifBtn?.contains(e.target)) {
      notifPopover.classList.add("hidden");
    }
    if (profileMenu && !profileMenu.contains(e.target) && !profileBtn?.contains(e.target)) {
      profileMenu.classList.add("hidden");
      profileBtn?.setAttribute("aria-expanded", "false");
    }
  });

  if (mobileMenuBtn && navLinks) {
    mobileMenuBtn.addEventListener("click", () => {
      navLinks.classList.toggle("open");
    });
  }

  return {
    showToast,
    formatDateTime,
    escapeHtml,
    refreshNavBalance,
  };
})();
