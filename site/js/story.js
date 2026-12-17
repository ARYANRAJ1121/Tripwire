(() => {
  "use strict";

  const html = document.documentElement;
  // html.js / html.no-motion / html.no-webgl are set by the tiny inline
  // script in <head>, before first paint, so layout never jumps.
  const noMotion = html.classList.contains("no-motion");

  /* ---------- Corridor scrollytelling ---------- */
  (function corridorStage() {
    const wrap = document.getElementById("corridor-wrap");
    const canvas = document.getElementById("corridor-canvas");
    if (!wrap || !canvas) return;

    const beats = Array.from(wrap.querySelectorAll(".corridor-beat"));
    let corridor = null;
    let visible = false;
    let rafId = null;

    if (!noMotion && window.TripwireCorridor) {
      corridor = new window.TripwireCorridor(canvas);
      if (!corridor.ready) html.classList.add("no-webgl");
    }

    function computeProgress() {
      const rect = wrap.getBoundingClientRect();
      // Fully scrolled past (above or below): not in range, caller should
      // deactivate every beat rather than clamp to the nearest endpoint.
      if (rect.bottom <= 0 || rect.top >= window.innerHeight) return null;
      const total = wrap.offsetHeight - window.innerHeight;
      if (total <= 0) return 0;
      return Math.max(0, Math.min(1, -rect.top / total));
    }

    function updateBeats(p) {
      const idx = p === null ? -1 : Math.min(beats.length - 1, Math.floor(p * beats.length));
      beats.forEach((b, i) => {
        const active = i === idx;
        b.classList.toggle("is-active", active);
        if (active) b.removeAttribute("inert");
        else b.setAttribute("inert", "");
      });
    }

    let lastP;
    function onScroll() {
      const p = computeProgress();
      if (p === lastP) return;
      lastP = p;
      updateBeats(p);
      if (corridor && p !== null) corridor.setProgress(p);
    }

    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    onScroll();

    if (corridor) {
      wrap.addEventListener("mousemove", (e) => {
        const r = wrap.getBoundingClientRect();
        const nx = ((e.clientX - r.left) / r.width) * 2 - 1;
        const ny = ((e.clientY - r.top) / r.height) * 2 - 1;
        corridor.setMouse(nx, ny);
      });

      function loop() {
        if (visible) corridor.draw();
        rafId = requestAnimationFrame(loop);
      }
      if ("IntersectionObserver" in window) {
        const io = new IntersectionObserver((entries) => {
          entries.forEach((en) => {
            visible = en.isIntersecting;
            wrap.classList.toggle("in-view", visible);
          });
        }, { threshold: 0.01 });
        io.observe(wrap);
      } else {
        visible = true;
        wrap.classList.add("in-view");
      }
      rafId = requestAnimationFrame(loop);
    }

    /* ---------- Levers (pull the alarm) ---------- */
    const FAULT_FACTS = {
      "container-kill": { toFail: 13.97, toRecover: 23.54, label: "server killed" },
      "budget-exhaustion": { toFail: 0.16, toRecover: 25.47, label: "budget drained" },
      "network-partition": { toFail: 90.0, toRecover: 4.4, label: "network cut" },
    };
    const leverBtns = Array.from(document.querySelectorAll(".lever-btn"));
    const readout = document.getElementById("alarm-readout");
    leverBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.fault;
        const fact = FAULT_FACTS[id];
        leverBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
        if (corridor) corridor.triggerFault(id);
        if (readout && fact) {
          readout.textContent =
            "Recorded run: " + fact.label + ". " + fact.toFail.toFixed(2) +
            "s to fail, " + fact.toRecover.toFixed(2) + "s to recover.";
        }
      });
    });
  })();

  /* ---------- Spot the wrong answer ---------- */
  (function spotTheWrongAnswer() {
    const guessButtons = Array.from(document.querySelectorAll(".guess-btn"));
    const revealPanel = document.getElementById("spot-reveal");
    const badge = document.getElementById("spot-badge");
    const sealCanvas = document.getElementById("crack-seal");
    if (!guessButtons.length || !revealPanel) return;

    let seal = null;
    if (!noMotion && window.TripwireCrackSeal && sealCanvas) {
      seal = new window.TripwireCrackSeal(sealCanvas);
    }

    let revealed = false;
    function reveal() {
      if (revealed) return;
      revealed = true;
      revealPanel.classList.add("is-shown");
      if (badge) badge.classList.add("is-cracked");
      if (seal && seal.ready) {
        if (noMotion) {
          seal.setProgress(1);
          seal.draw();
        } else {
          const start = performance.now();
          const DUR = 900;
          function step(now) {
            const t = Math.min(1, (now - start) / DUR);
            seal.setProgress(t);
            seal.draw();
            if (t < 1) requestAnimationFrame(step);
          }
          requestAnimationFrame(step);
        }
      }
      revealPanel.scrollIntoView({ behavior: noMotion ? "auto" : "smooth", block: "nearest" });
    }

    guessButtons.forEach((btn) => btn.addEventListener("click", reveal));
  })();
})();
