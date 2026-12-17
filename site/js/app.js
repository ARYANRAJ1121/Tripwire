(() => {
  "use strict";

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- Theme toggle ---------- */
  const root = document.documentElement;
  const toggleBtn = document.getElementById("theme-toggle");
  const STORAGE_KEY = "tripwire-theme";

  function systemPrefersLight() {
    return window.matchMedia("(prefers-color-scheme: light)").matches;
  }

  function applyTheme(theme) {
    if (theme) {
      root.setAttribute("data-theme", theme);
    } else {
      root.removeAttribute("data-theme");
    }
  }

  (function initTheme() {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "dark" || saved === "light") {
        applyTheme(saved);
        return;
      }
    } catch (e) { /* localStorage unavailable (e.g. file:// preview) */ }
    applyTheme(null); // follow system
  })();

  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const current = root.getAttribute("data-theme") || (systemPrefersLight() ? "light" : "dark");
      const next = current === "dark" ? "light" : "dark";
      applyTheme(next);
      try { localStorage.setItem(STORAGE_KEY, next); } catch (e) { /* ignore */ }
    });
  }

  /* ---------- Mobile nav toggle ---------- */
  (function mobileNav() {
    const toggle = document.getElementById("nav-toggle");
    const links = document.getElementById("nav-links");
    if (!toggle || !links) return;

    function close() {
      links.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
    }
    function open() {
      links.classList.add("open");
      toggle.setAttribute("aria-expanded", "true");
    }

    toggle.addEventListener("click", () => {
      const isOpen = links.classList.contains("open");
      isOpen ? close() : open();
    });
    links.querySelectorAll("a").forEach((a) => a.addEventListener("click", close));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") close();
    });
    window.addEventListener("resize", () => {
      if (window.innerWidth > 860) close();
    });
  })();

  /* ---------- Copy buttons ---------- */
  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const targetId = btn.getAttribute("data-copy-target");
      const target = document.getElementById(targetId);
      if (!target) return;
      const text = target.innerText;
      try {
        await navigator.clipboard.writeText(text);
      } catch (e) {
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      const original = btn.textContent;
      btn.textContent = "Copied";
      btn.setAttribute("data-copied", "true");
      setTimeout(() => {
        btn.textContent = original;
        btn.removeAttribute("data-copied");
      }, 1600);
    });
  });

  /* ---------- Hero tripwire loop ---------- */
  (function heroLoop() {
    const wire = document.getElementById("hero-wire");
    const dot = document.getElementById("hero-wire-dot");
    const outcome = document.getElementById("hero-outcome");
    if (!wire || !dot || !outcome) return;

    const outcomeTitle = outcome.querySelector(".title");
    const outcomeSub = outcome.querySelector(".sub");
    const x0 = 10, x1 = 410;

    const states = [
      { title: "Fails loudly", sub: "clear error — already handled well", cls: "ok" },
      { title: "Looks fine, wrong", sub: "confident bad answer slips through", cls: "bad" },
    ];
    let i = 0;

    function renderOutcome() {
      const s = states[i % states.length];
      outcome.classList.remove("ok", "bad");
      outcome.classList.add(s.cls);
      outcomeTitle.textContent = s.title;
      outcomeSub.textContent = s.sub;
      i += 1;
    }

    if (prefersReducedMotion) {
      renderOutcome();
      return;
    }

    let pos = 0;
    let dir = 1;
    let tripped = false;

    function tick() {
      pos += dir * 4;
      if (pos >= (x1 - x0)) {
        pos = x1 - x0;
        if (!tripped) {
          tripped = true;
          wire.classList.add("tripped");
          dot.classList.add("tripped");
          const node = document.querySelector("#hero-svg .pipeline-node:last-child rect");
          if (node) {
            node.parentElement.classList.add("snap");
            setTimeout(() => node.parentElement.classList.remove("snap"), 320);
          }
          renderOutcome();
          setTimeout(() => { dir = -1; }, 900);
        }
      } else if (pos <= 0 && dir === -1) {
        pos = 0;
        dir = 1;
        tripped = false;
        wire.classList.remove("tripped");
        dot.classList.remove("tripped");
      }
      dot.setAttribute("cx", x0 + pos);
      requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  })();

  /* ---------- Fault scenario tabs + diagram ---------- */
  (function scenarioTabs() {
    const tabs = Array.from(document.querySelectorAll(".scenario-tab"));
    if (!tabs.length) return;

    const diagramWire = document.getElementById("diagram-wire");
    const diagramDot = document.getElementById("diagram-wire-dot");
    const faultBadge = document.getElementById("diagram-fault-badge");
    const faultLabel = document.getElementById("diagram-fault-label");
    const outcomeBox = document.getElementById("diagram-outcome");
    const outcomeTitle = document.getElementById("diagram-outcome-title");
    const outcomeSub = document.getElementById("diagram-outcome-sub");

    const labels = {
      "container-kill": "container killed",
      "budget-exhaustion": "budget drained",
      "network-partition": "network partition",
    };
    const outcomeCopy = {
      "fails-loudly": { title: "Fails loudly", sub: "clear, fast error — already handled well" },
      "fails-loudly-slow": { title: "Fails loudly, slowly", sub: "90s timeout before the clear error" },
    };

    function selectTab(id, { animate = true } = {}) {
      tabs.forEach((t) => {
        const selected = t.dataset.fault === id;
        t.setAttribute("aria-selected", String(selected));
        t.tabIndex = selected ? 0 : -1;
      });
      document.querySelectorAll(".scenario-detail").forEach((panel) => {
        panel.hidden = panel.id !== `panel-${id}`;
      });

      const panel = document.getElementById(`panel-${id}`);
      const outcomeKind = panel ? panel.dataset.outcome : "fails-loudly";
      const copy = outcomeCopy[outcomeKind] || outcomeCopy["fails-loudly"];

      if (faultLabel) faultLabel.textContent = labels[id] || id;
      if (outcomeTitle) outcomeTitle.textContent = copy.title;
      if (outcomeSub) outcomeSub.textContent = copy.sub;
      if (outcomeBox) {
        outcomeBox.classList.remove("ok", "bad");
        outcomeBox.classList.add("ok");
      }

      if (diagramWire && diagramDot && faultBadge && animate && !prefersReducedMotion) {
        diagramWire.classList.remove("tripped");
        diagramDot.classList.remove("tripped");
        faultBadge.style.opacity = "0";
        setTimeout(() => {
          diagramWire.classList.add("tripped");
          diagramDot.classList.add("tripped");
          faultBadge.style.opacity = "1";
          const svg = document.getElementById("diagram-svg");
          if (svg) {
            svg.classList.add("snap");
            setTimeout(() => svg.classList.remove("snap"), 320);
          }
        }, outcomeKind === "fails-loudly-slow" ? 500 : 250);
      } else if (diagramWire && diagramDot && faultBadge) {
        diagramWire.classList.add("tripped");
        diagramDot.classList.add("tripped");
        faultBadge.style.opacity = "1";
      }
    }

    tabs.forEach((tab) => {
      tab.addEventListener("click", () => selectTab(tab.dataset.fault));
      tab.addEventListener("keydown", (e) => {
        const idx = tabs.indexOf(tab);
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault();
          const next = e.key === "ArrowRight" ? (idx + 1) % tabs.length : (idx - 1 + tabs.length) % tabs.length;
          tabs[next].focus();
          selectTab(tabs[next].dataset.fault);
        }
      });
    });

    selectTab(tabs[0].dataset.fault, { animate: false });
  })();
})();
