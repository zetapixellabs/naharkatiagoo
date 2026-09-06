/* NaharkatiaGo shared UI kit — confirmation modal + toast notifications.
   Kept dependency-free so it works everywhere the app already loads JS. */
(function () {
  function confirmDialog(opts) {
    opts = opts || {};
    return new Promise((resolve) => {
      const overlay = document.createElement("div");
      overlay.className = "ngo-modal-overlay";
      overlay.innerHTML = `
        <div class="ngo-modal" role="alertdialog" aria-modal="true" aria-labelledby="ngo-modal-title">
          <div class="ngo-modal-icon ${opts.danger ? "danger" : ""}">${opts.icon || "⚠️"}</div>
          <h3 id="ngo-modal-title">${opts.title || "Are you sure?"}</h3>
          <p class="muted">${opts.message || ""}</p>
          <div class="ngo-modal-actions">
            <button type="button" class="btn btn-outline" data-a="no">${opts.cancelText || "Go back"}</button>
            <button type="button" class="btn ${opts.danger ? "btn-danger-solid" : "btn-primary"}" data-a="yes">${opts.confirmText || "Confirm"}</button>
          </div>
        </div>`;
      document.body.appendChild(overlay);
      document.body.classList.add("ngo-modal-lock");
      requestAnimationFrame(() => overlay.classList.add("open"));

      function close(result) {
        overlay.classList.remove("open");
        document.body.classList.remove("ngo-modal-lock");
        setTimeout(() => overlay.remove(), 180);
        resolve(result);
      }
      overlay.addEventListener("click", (e) => {
        if (e.target === overlay) close(false);
      });
      overlay.querySelector('[data-a="no"]').addEventListener("click", () => close(false));
      overlay.querySelector('[data-a="yes"]').addEventListener("click", () => close(true));
      const onKey = (e) => {
        if (e.key === "Escape") { close(false); document.removeEventListener("keydown", onKey); }
      };
      document.addEventListener("keydown", onKey);
    });
  }

  let toastTimer = null;
  function toast(message, kind) {
    let el = document.getElementById("ngo-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "ngo-toast";
      el.className = "ngo-toast";
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.className = "ngo-toast show" + (kind ? " " + kind : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 3600);
  }

  window.NGOUI = { confirm: confirmDialog, toast: toast };
})();

/* ---------------- Mobile nav (hamburger) ---------------- */
(function () {
  const toggle = document.getElementById("nav-toggle");
  const topbar = document.querySelector(".topbar");
  if (!toggle || !topbar) return;
  toggle.addEventListener("click", () => {
    const open = topbar.classList.toggle("nav-open");
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
  });
  topbar.querySelectorAll("nav a").forEach((a) => {
    a.addEventListener("click", () => topbar.classList.remove("nav-open"));
  });
})();
