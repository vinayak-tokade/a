(() => {
  const { showToast, formatDateTime, escapeHtml } = window.SkillSwap;

  const balanceEl = document.getElementById("wallet-balance");
  const earnedEl = document.getElementById("wallet-earned");
  const spentEl = document.getElementById("wallet-spent");
  const refundedEl = document.getElementById("wallet-refunded");
  const reconcileBadge = document.getElementById("reconcile-badge");
  const memberNameEl = document.getElementById("wallet-member-name");
  const tbodyEl = document.getElementById("wallet-txn-body");

  async function loadWallet() {
    try {
      const res = await fetch("/api/wallet");
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load wallet");

      const { wallet, transactions } = data;
      balanceEl.textContent = wallet.balance;
      earnedEl.textContent = wallet.total_earned;
      spentEl.textContent = wallet.total_spent;
      refundedEl.textContent = wallet.total_refunded;
      memberNameEl.textContent = wallet.member_name;

      if (wallet.reconciles) {
        reconcileBadge.textContent = "Ledger Reconciled";
        reconcileBadge.classList.remove("is-error");
      } else {
        reconcileBadge.textContent = "Reconciliation Mismatch";
        reconcileBadge.classList.add("is-error");
      }

      if (!transactions || transactions.length === 0) {
        tbodyEl.innerHTML = `<tr><td colspan="6" class="table-empty">No transactions found.</td></tr>`;
        return;
      }

      tbodyEl.innerHTML = transactions
        .map((txn) => {
          const isPos = txn.amount > 0;
          return `
            <tr>
              <td class="mono">${escapeHtml(txn.id)}</td>
              <td>${formatDateTime(txn.created_at)}</td>
              <td>${escapeHtml(txn.txn_type)}</td>
              <td class="mono">${txn.booking_id ? escapeHtml(txn.booking_id) : "—"}</td>
              <td>${escapeHtml(txn.description)}</td>
              <td style="text-align: right;" class="${isPos ? "amount-pos" : "amount-neg"}">
                ${isPos ? "+" : ""}${txn.amount} cr
              </td>
            </tr>
          `;
        })
        .join("");
    } catch (err) {
      showToast(err.message, true);
    }
  }

  loadWallet();
})();
