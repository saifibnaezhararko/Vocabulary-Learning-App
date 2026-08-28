/* VocabPractice — shell behaviour: theme, command palette, speech, shortcuts. */
(function () {
  "use strict";

  /* ------------------------------------------------------------------ theme */

  const root = document.documentElement;

  function readTheme() {
    try {
      return localStorage.getItem("theme");
    } catch (e) {
      return null;
    }
  }

  function applyTheme(value) {
    if (value === "dark" || value === "light") root.dataset.theme = value;
    else root.removeAttribute("data-theme");
    try {
      if (value) localStorage.setItem("theme", value);
      else localStorage.removeItem("theme");
    } catch (e) {}
  }

  function systemPrefersDark() {
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  }

  document.addEventListener("click", function (event) {
    const toggle = event.target.closest("[data-theme-toggle]");
    if (!toggle) return;
    const current = readTheme() || (systemPrefersDark() ? "dark" : "light");
    applyTheme(current === "dark" ? "light" : "dark");
  });

  /* ------------------------------------------------------ speech synthesis */

  let voice = null;

  function pickVoice() {
    const voices = window.speechSynthesis ? speechSynthesis.getVoices() : [];
    voice =
      voices.find((v) => /en[-_]GB/i.test(v.lang)) ||
      voices.find((v) => /en[-_]US/i.test(v.lang)) ||
      voices.find((v) => /^en/i.test(v.lang)) ||
      null;
  }

  if (window.speechSynthesis) {
    pickVoice();
    speechSynthesis.addEventListener("voiceschanged", pickVoice);
  }

  window.speakWord = function (text, rate) {
    if (!window.speechSynthesis || !text) return;
    speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-GB";
    utterance.rate = rate || 0.92;
    if (voice) utterance.voice = voice;
    speechSynthesis.speak(utterance);
  };

  document.addEventListener("click", function (event) {
    const button = event.target.closest("[data-speak]");
    if (!button) return;
    event.preventDefault();
    event.stopPropagation();
    window.speakWord(button.dataset.speak, parseFloat(button.dataset.rate) || 0.92);
  });

  /* -------------------------------------------------------- command palette */

  const palette = document.getElementById("palette");
  const paletteInput = document.getElementById("palette-input");
  const paletteResults = document.getElementById("palette-results");

  const PAGES = [
    { label: "Dashboard", sub: "Your daily overview", url: "/dashboard/" },
    { label: "Review due words", sub: "Spaced repetition queue", url: "/review/" },
    { label: "Flashcards", sub: "Flip-card decks with mastery levels", url: "/flashcards/" },
    { label: "Leaderboard", sub: "Daily, weekly, monthly & yearly XP ranks", url: "/leaderboard/" },
    { label: "Word packs", sub: "Browse every pack", url: "/packs/" },
    { label: "Dictionary", sub: "Search the full word bank", url: "/words/" },
    { label: "Word Rush", sub: "60-second speed drill", url: "/rush/" },
    { label: "Learn Mode", sub: "Recognise, then produce", url: "/learn/" },
    { label: "Dictation", sub: "Listen and spell", url: "/dictation/" },
    { label: "Match", sub: "Pair words against the clock", url: "/match/" },
    { label: "Trap Words", sub: "Confusable pairs drill", url: "/confusables/" },
    { label: "Debate Arena", sub: "Argue using your target words", url: "/debate/" },
    { label: "Ambient Reader", sub: "Learn from your own reading", url: "/reader/" },
    { label: "Constellation", sub: "The word bank as a graph", url: "/constellation/" },
    { label: "Word Roots", sub: "Latin & Greek families", url: "/roots/" },
    { label: "Exam Forecast", sub: "Readiness and forgetting curve", url: "/forecast/" },
    { label: "My Decks", sub: "Your own flashcards", url: "/decks/" },
    { label: "Grammar", sub: "Lessons and mock tests", url: "/grammar/" },
    { label: "Bookmarks", sub: "Words you saved", url: "/bookmarks/" },
    { label: "Progress", sub: "Stats, streaks and leeches", url: "/stats/" },
    { label: "Trophy case", sub: "Badges, XP and daily goal", url: "/achievements/" },
  ];

  let selectedIndex = 0;
  let items = [];
  let searchTimer = null;
  let requestToken = 0;

  function openPalette() {
    if (!palette) return;
    palette.hidden = false;
    paletteInput.value = "";
    paletteInput.focus();
    render(PAGES.map(toPageItem), []);
  }

  function closePalette() {
    if (!palette) return;
    palette.hidden = true;
  }

  function toPageItem(page) {
    return { label: page.label, sub: page.sub, url: page.url };
  }

  function render(pages, words) {
    items = [];
    let html = "";

    if (words.length) {
      html += '<div class="palette__group">Words</div>';
      words.forEach(function (word) {
        items.push(word.url);
        html +=
          '<a class="palette__item" href="' +
          word.url +
          '"><span aria-hidden="true">◆</span><span><span class="strong">' +
          escapeHtml(word.english) +
          '</span> <span class="palette__item-sub bn">' +
          escapeHtml(word.bengali) +
          "</span></span></a>";
      });
    }

    if (pages.length) {
      html += '<div class="palette__group">Go to</div>';
      pages.forEach(function (page) {
        items.push(page.url);
        html +=
          '<a class="palette__item" href="' +
          page.url +
          '"><span aria-hidden="true">→</span><span><span class="strong">' +
          escapeHtml(page.label) +
          '</span> <span class="palette__item-sub">' +
          escapeHtml(page.sub) +
          "</span></span></a>";
      });
    }

    if (!items.length) {
      html = '<div class="empty" style="padding:32px 16px;"><span class="empty__icon">◌</span><span>No matches</span></div>';
    }

    paletteResults.innerHTML = html;
    selectedIndex = 0;
    highlight();
  }

  function highlight() {
    const nodes = paletteResults.querySelectorAll(".palette__item");
    nodes.forEach(function (node, index) {
      if (index === selectedIndex) {
        node.setAttribute("aria-selected", "true");
        node.scrollIntoView({ block: "nearest" });
      } else {
        node.removeAttribute("aria-selected");
      }
    });
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
    });
  }

  function runSearch(query) {
    const trimmed = query.trim();
    const pages = PAGES.filter(function (page) {
      return !trimmed || page.label.toLowerCase().indexOf(trimmed.toLowerCase()) !== -1;
    }).map(toPageItem);

    if (trimmed.length < 2) {
      render(pages, []);
      return;
    }

    const token = ++requestToken;
    fetch("/api/search/?q=" + encodeURIComponent(trimmed), {
      headers: { "X-Requested-With": "fetch" },
    })
      .then(function (response) {
        return response.ok ? response.json() : { results: [] };
      })
      .then(function (data) {
        if (token !== requestToken) return; // a newer keystroke already won
        render(pages, data.results || []);
      })
      .catch(function () {
        if (token === requestToken) render(pages, []);
      });
  }

  if (paletteInput) {
    paletteInput.addEventListener("input", function () {
      clearTimeout(searchTimer);
      const value = paletteInput.value;
      searchTimer = setTimeout(function () {
        runSearch(value);
      }, 140);
    });
  }

  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-palette-open]")) {
      event.preventDefault();
      openPalette();
    } else if (palette && event.target === palette) {
      closePalette();
    }
  });

  /* ------------------------------------------------------------- shortcuts */

  document.addEventListener("keydown", function (event) {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || event.target.isContentEditable;

    // Ctrl/Cmd+K opens search from anywhere, including inputs.
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      palette && palette.hidden ? openPalette() : closePalette();
      return;
    }

    if (palette && !palette.hidden) {
      if (event.key === "Escape") {
        event.preventDefault();
        closePalette();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        selectedIndex = Math.min(selectedIndex + 1, items.length - 1);
        highlight();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        selectedIndex = Math.max(selectedIndex - 1, 0);
        highlight();
      } else if (event.key === "Enter" && items[selectedIndex]) {
        event.preventDefault();
        window.location.href = items[selectedIndex];
      }
      return;
    }

    if (typing) return;

    // "/" focuses search, matching the convention from GitHub and friends.
    if (event.key === "/") {
      event.preventDefault();
      openPalette();
      return;
    }

    // Page-level shortcuts opt in by exposing [data-shortcut="<key>"].
    const target = document.querySelector('[data-shortcut="' + cssEscape(event.key.toLowerCase()) + '"]');
    if (target) {
      event.preventDefault();
      target.click();
    }
  });

  function cssEscape(value) {
    return value.replace(/["\\]/g, "\\$&");
  }

  /* ----------------------------------------------------------------- toasts */

  document.querySelectorAll(".toast").forEach(function (toast) {
    setTimeout(function () {
      toast.style.transition = "opacity .3s, transform .3s";
      toast.style.opacity = "0";
      toast.style.transform = "translateX(24px)";
      setTimeout(function () {
        toast.remove();
      }, 320);
    }, 5000);
  });

  /* --------------------------------------------------- progressive web app */

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/static/js/sw.js").catch(function () {});
    });
  }
})();

/* VocabPractice — interaction layer.

   Everything here is decoration: pointer glow, ripples, count-ups, reveals,
   the mobile drawer. It is kept in a separate IIFE from the shell behaviour
   above so that a failure here can never take the command palette or the
   theme toggle down with it. Each enhancement checks for its own hooks and
   does nothing if the page has none. */
(function () {
  "use strict";

  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  function motionOK() {
    return !reduced.matches;
  }

  /* ------------------------------------------------------------ spotlight */

  /* Cards read the cursor through --mx/--my. Delegated and rAF-throttled so
     a grid of forty cards still costs one listener and one write per frame. */

  var SPOTLIGHT = ".card--interactive, .pack-card, .feature, .root-card";
  var pending = null;

  document.addEventListener(
    "pointermove",
    function (event) {
      if (!motionOK() || event.pointerType === "touch") return;
      var card = event.target.closest && event.target.closest(SPOTLIGHT);
      if (!card) return;
      pending = { card: card, x: event.clientX, y: event.clientY };
      requestSpotlight();
    },
    { passive: true }
  );

  var spotlightQueued = false;

  function requestSpotlight() {
    if (spotlightQueued) return;
    spotlightQueued = true;
    requestAnimationFrame(function () {
      spotlightQueued = false;
      if (!pending) return;
      var box = pending.card.getBoundingClientRect();
      pending.card.style.setProperty("--mx", (pending.x - box.left) + "px");
      pending.card.style.setProperty("--my", (pending.y - box.top) + "px");
      pending = null;
    });
  }

  /* --------------------------------------------------------------- ripple */

  var RIPPLE = ".btn, .option, .rating__btn, .chip, .nav-item, .tabbar__item";

  document.addEventListener("pointerdown", function (event) {
    if (!motionOK()) return;
    var host = event.target.closest && event.target.closest(RIPPLE);
    if (!host || host.disabled) return;

    var box = host.getBoundingClientRect();
    var size = Math.max(box.width, box.height);
    var ink = document.createElement("span");
    ink.className = "ripple";
    ink.style.width = ink.style.height = size + "px";
    ink.style.left = event.clientX - box.left - size / 2 + "px";
    ink.style.top = event.clientY - box.top - size / 2 + "px";

    // The host needs to clip and position the ink; most already do.
    if (getComputedStyle(host).position === "static") host.style.position = "relative";
    host.appendChild(ink);
    setTimeout(function () {
      ink.remove();
    }, 620);
  });

  /* ------------------------------------------------------------- count-up */

  /* Stat values tick up from zero the first time they are seen. Only plain
     integers qualify — anything with a unit or a decimal is left alone. */

  function countUp(node) {
    var raw = node.textContent.trim().replace(/,/g, "");
    if (!/^\d{1,7}$/.test(raw)) return;
    var target = parseInt(raw, 10);
    if (!motionOK() || target < 2) return;

    var duration = Math.min(950, 260 + target * 9);
    var start = 0;

    node.style.minWidth = node.getBoundingClientRect().width + "px";
    node.textContent = "0";

    function step(now) {
      if (!start) start = now;
      var t = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - t, 3);
      node.textContent = Math.round(target * eased).toLocaleString();
      if (t < 1) requestAnimationFrame(step);
      else node.style.minWidth = "";
    }
    requestAnimationFrame(step);
  }

  /* ----------------------------------------------------- progress from 0 */

  function growBars(scope) {
    (scope || document).querySelectorAll(".progress__bar").forEach(function (bar) {
      if (bar.dataset.grown) return;
      bar.dataset.grown = "1";
      var target = bar.style.width;
      if (!target || !motionOK()) return;
      bar.style.width = "0%";
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          bar.style.width = target;
        });
      });
    });
  }

  /* --------------------------------------------------------- scroll reveal */

  function setupReveal() {
    var main = document.querySelector(".content, #main");
    if (!main || !("IntersectionObserver" in window)) return;

    // Only things that actually paint. A <script> tag never intersects, so
    // observing one just leaves a permanently "unrevealed" node behind.
    var SKIP = /^(SCRIPT|STYLE|TEMPLATE|LINK|META|NOSCRIPT)$/;
    var blocks = Array.prototype.filter.call(main.children, function (node) {
      if (node.nodeType !== 1) return false;
      if (SKIP.test(node.tagName)) return false;
      if (node.hasAttribute("data-no-reveal")) return false;
      return getComputedStyle(node).display !== "none";
    });
    if (!blocks.length) return;

    // Only claim the class once the observer is definitely wired up, so a
    // throw above leaves the page in its plain, fully visible state.
    document.documentElement.classList.add("js-reveal");

    blocks.forEach(function (block, index) {
      block.setAttribute("data-reveal", "");
      block.style.setProperty("--reveal-delay", Math.min(index, 6) * 55 + "ms");
    });

    var observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-in");
          observer.unobserve(entry.target);
          entry.target.querySelectorAll(".stat__value, [data-count]").forEach(countUp);
          growBars(entry.target);
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.05 }
    );

    blocks.forEach(function (block) {
      observer.observe(block);
    });

    // Belt and braces — but only if the observer never fired at all. A blanket
    // timer would reveal everything below the fold too, which is the thing the
    // observer exists to avoid.
    setTimeout(function () {
      if (main.querySelector("[data-reveal].is-in")) return;
      blocks.forEach(function (block) {
        block.classList.add("is-in");
      });
    }, 1200);
  }

  /* ------------------------------------------------------- scroll progress */

  function setupScrollProgress() {
    if (!document.querySelector(".shell")) return;
    var meter = document.createElement("div");
    meter.className = "scroll-progress";
    document.body.appendChild(meter);

    var queued = false;
    window.addEventListener(
      "scroll",
      function () {
        if (queued) return;
        queued = true;
        requestAnimationFrame(function () {
          queued = false;
          var height = document.documentElement.scrollHeight - window.innerHeight;
          var ratio = height > 0 ? window.scrollY / height : 0;
          meter.style.transform = "scaleX(" + Math.min(1, Math.max(0, ratio)) + ")";
        });
      },
      { passive: true }
    );
  }

  /* ----------------------------------------------------------- nav drawer */

  /* Below 900px the sidebar is hidden and the tab bar only carries five of
     the seventeen destinations. The drawer clones the sidebar so nothing is
     desktop-only. */

  function setupDrawer() {
    var sidebar = document.querySelector(".sidebar");
    var topbar = document.querySelector(".topbar");
    if (!sidebar || !topbar) return;

    var toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "nav-toggle";
    toggle.setAttribute("aria-label", "Open navigation");
    toggle.setAttribute("aria-expanded", "false");
    toggle.innerHTML = "&#9776;";
    topbar.insertBefore(toggle, topbar.firstChild);

    var backdrop = document.createElement("div");
    backdrop.className = "drawer-backdrop";
    backdrop.hidden = true;

    var drawer = sidebar.cloneNode(true);
    drawer.className = "drawer";
    drawer.setAttribute("aria-label", "Navigation");
    drawer.hidden = true;

    document.body.appendChild(backdrop);
    document.body.appendChild(drawer);

    function open() {
      backdrop.hidden = false;
      drawer.hidden = false;
      requestAnimationFrame(function () {
        backdrop.classList.add("is-open");
        drawer.classList.add("is-open");
      });
      toggle.setAttribute("aria-expanded", "true");
      document.body.style.overflow = "hidden";
    }

    function close() {
      backdrop.classList.remove("is-open");
      drawer.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
      document.body.style.overflow = "";
      setTimeout(function () {
        backdrop.hidden = true;
        drawer.hidden = true;
      }, 420);
    }

    toggle.addEventListener("click", function () {
      if (drawer.classList.contains("is-open")) close();
      else open();
    });
    backdrop.addEventListener("click", close);
    drawer.addEventListener("click", function (event) {
      if (event.target.closest("a")) close();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && drawer.classList.contains("is-open")) close();
    });
    window.addEventListener("resize", function () {
      if (window.innerWidth > 900 && drawer.classList.contains("is-open")) close();
    });
  }

  /* ------------------------------------------------------------- confetti */

  /* Exposed for templates to call on a completed goal or a passed pack:
     onclick="vpConfetti()". */

  window.vpConfetti = function (count) {
    if (!motionOK()) return;
    var colours = ["#6d63f0", "#9852ef", "#c840e8", "#2dd4c4", "#fbbf24", "#f9695a"];
    var total = count || 80;
    var frag = document.createDocumentFragment();

    for (var i = 0; i < total; i++) {
      var piece = document.createElement("i");
      piece.className = "confetti-piece";
      piece.style.left = Math.random() * 100 + "vw";
      piece.style.background = colours[i % colours.length];
      piece.style.setProperty("--fall", (1.9 + Math.random() * 1.6).toFixed(2) + "s");
      piece.style.animationDelay = (Math.random() * 0.45).toFixed(2) + "s";
      piece.style.opacity = (0.65 + Math.random() * 0.35).toFixed(2);
      frag.appendChild(piece);
    }

    document.body.appendChild(frag);
    setTimeout(function () {
      document.querySelectorAll(".confetti-piece").forEach(function (piece) {
        piece.remove();
      });
    }, 4200);
  };

  /* ----------------------------------------------------------- htmx swaps */

  /* Swapped-in fragments never carry the reveal attribute, so they only need
     their progress bars grown and their numbers ticked. */

  document.body.addEventListener("htmx:afterSwap", function (event) {
    var scope = event.target || document;
    growBars(scope);
    scope.querySelectorAll(".stat__value, [data-count]").forEach(countUp);
  });

  /* ------------------------------------------------------------------ init */

  setupReveal();
  setupScrollProgress();
  setupDrawer();
  growBars(document);
})();
