/* DslDiagramGenerator site behaviour. Loaded in <head> without defer so the
 * stored colour scheme applies before first paint. Everything else waits for
 * the document. No dependencies. */
(function () {
  "use strict";

  var root = document.documentElement;
  var KEY = "dsl-site-theme";
  var ORDER = ["auto", "light", "dark"];
  var LABEL = {
    auto: "Colour scheme: automatic. Switch to light",
    light: "Colour scheme: light. Switch to dark",
    dark: "Colour scheme: dark. Switch to automatic"
  };

  function stored() {
    try {
      var value = window.localStorage.getItem(KEY);
      return value === "light" || value === "dark" ? value : "auto";
    } catch (error) {
      return "auto";
    }
  }

  /* data-theme on <html> drives both the site palette and every inline
   * diagram (conf.py sets diagram_scheme_attribute = "data-theme"). With no
   * attribute both follow the operating system preference. */
  function apply(mode) {
    if (mode === "auto") {
      root.removeAttribute("data-theme");
    } else {
      root.setAttribute("data-theme", mode);
    }
    root.setAttribute("data-theme-choice", mode);
  }

  var current = stored();
  root.classList.add("js");
  apply(current);

  function ready(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
    } else {
      fn();
    }
  }

  function setupThemeToggle() {
    var buttons = document.querySelectorAll("[data-theme-toggle]");
    function sync() {
      buttons.forEach(function (button) {
        var label = button.querySelector("[data-theme-label]");
        if (label) label.textContent = LABEL[current];
        button.setAttribute("title", LABEL[current]);
      });
    }
    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        current = ORDER[(ORDER.indexOf(current) + 1) % ORDER.length];
        try {
          if (current === "auto") window.localStorage.removeItem(KEY);
          else window.localStorage.setItem(KEY, current);
        } catch (error) { /* storage unavailable: this page only */ }
        apply(current);
        sync();
      });
    });
    window.addEventListener("storage", function (event) {
      if (event.key === KEY) { current = stored(); apply(current); sync(); }
    });
    sync();
  }

  function setupNavigation() {
    var toggle = document.querySelector(".nav-toggle");
    var nav = document.getElementById("site-nav");
    var backdrop = document.querySelector("[data-nav-close]");
    if (!toggle || !nav) return;
    // The drawer is in use whenever the stylesheet shows the menu button.
    var narrow = {
      get matches() { return window.getComputedStyle(toggle).display !== "none"; }
    };

    var behind = document.querySelectorAll(".site-main, .page-toc--rail, .site-footer");
    function isOpen() { return root.classList.contains("nav-open"); }
    function setOpen(open, returnFocus) {
      root.classList.toggle("nav-open", open);
      toggle.setAttribute("aria-expanded", String(open));
      if (backdrop) backdrop.hidden = !open;
      behind.forEach(function (element) { element.inert = open; });
      if (open) {
        // A link, not the search box: focusing an input opens phone keyboards.
        var first = nav.querySelector("a[aria-current='page']") || nav.querySelector("a");
        if (first) {
          first.focus({ preventScroll: true });
          reveal(first);
        }
      } else if (returnFocus) {
        toggle.focus();
      }
    }
    // Centre a link inside the sidebar's own scroll box, never the page.
    function reveal(link) {
      var box = nav.getBoundingClientRect();
      var at = link.getBoundingClientRect();
      if (at.bottom > box.bottom || at.top < box.top) {
        nav.scrollTop += at.top - box.top - (box.height - at.height) / 2;
      }
    }
    toggle.addEventListener("click", function () { setOpen(!isOpen(), true); });
    if (backdrop) backdrop.addEventListener("click", function () { setOpen(false, true); });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && isOpen()) setOpen(false, true);
    });
    nav.addEventListener("click", function (event) {
      if (event.target.closest("a") && narrow.matches) setOpen(false, false);
    });
    window.addEventListener("resize", function () {
      if (!narrow.matches && isOpen()) setOpen(false, false);
    });

    // Mark the current page for assistive technology; Sphinx only adds a class.
    nav.querySelectorAll("a.current").forEach(function (link) {
      if (link.getAttribute("href") === "#") link.setAttribute("aria-current", "page");
    });

    setupSidebarGroups(nav);

    // Keep the current entry in view in a long sidebar.
    var current = nav.querySelector("a[aria-current='page']");
    if (current && !narrow.matches) reveal(current);
  }

  /* Name each caption's list after its caption, and fold the branches that
   * do not hold the current page. Without the script every level stays open. */
  function setupSidebarGroups(nav) {
    var count = 0;
    function uid(prefix) { count += 1; return prefix + count; }

    nav.querySelectorAll("p.caption").forEach(function (caption) {
      var list = caption.nextElementSibling;
      if (!list || list.tagName !== "UL") return;
      if (!caption.id) caption.id = uid("site-nav-group-");
      list.setAttribute("aria-labelledby", caption.id);
      if (list.classList.contains("current")) caption.classList.add("is-current");
    });

    nav.querySelectorAll("li").forEach(function (item) {
      var link = item.querySelector(":scope > a");
      var branch = item.querySelector(":scope > ul");
      if (!link || !branch) return;
      if (!link.id) link.id = uid("site-nav-link-");
      if (!branch.id) branch.id = uid("site-nav-branch-");
      var button = document.createElement("button");
      button.type = "button";
      button.className = "site-sidebar__expand";
      button.setAttribute("aria-controls", branch.id);
      button.setAttribute("aria-labelledby", link.id);
      button.innerHTML = '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" width="16" height="16"><path d="m9 6 6 6-6 6"/></svg>';
      function set(open) {
        button.setAttribute("aria-expanded", String(open));
        branch.hidden = !open;
        item.classList.toggle("is-open", open);
      }
      set(item.classList.contains("current"));
      button.addEventListener("click", function () {
        set(button.getAttribute("aria-expanded") !== "true");
      });
      item.classList.add("has-branch");
      item.insertBefore(button, branch);
    });
  }

  function setupSearchShortcut() {
    document.addEventListener("keydown", function (event) {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
      var target = event.target;
      if (target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName))) return;
      var inputs = document.querySelectorAll(".site-search__input, .body form input[name='q']");
      for (var i = 0; i < inputs.length; i += 1) {
        if (inputs[i].offsetParent !== null) {
          event.preventDefault();
          inputs[i].focus();
          inputs[i].select();
          return;
        }
      }
    });
    // Prefill the header box on the search results page.
    var query = new URLSearchParams(window.location.search).get("q");
    if (query) {
      document.querySelectorAll(".site-search__input").forEach(function (input) {
        input.value = query;
      });
    }
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try {
        if (document.execCommand("copy")) resolve(); else reject(new Error("copy"));
      } catch (error) {
        reject(error);
      } finally {
        document.body.removeChild(area);
      }
    });
  }

  function setupCopyButtons() {
    document.querySelectorAll(".body div.highlight").forEach(function (block) {
      var pre = block.querySelector("pre");
      if (!pre || block.querySelector(".copy-button")) return;
      var button = document.createElement("button");
      button.type = "button";
      button.className = "copy-button";
      button.textContent = "Copy";
      button.setAttribute("aria-label", "Copy code to clipboard");
      var status = document.createElement("span");
      status.className = "visually-hidden";
      status.setAttribute("role", "status");
      button.addEventListener("click", function () {
        copyText(pre.innerText.replace(/\n$/, "")).then(function () {
          button.textContent = "Copied";
          button.classList.add("is-done");
          status.textContent = "Copied to clipboard";
        }, function () {
          button.textContent = "Select and copy";
          status.textContent = "Copy failed; select the text instead";
        });
        window.setTimeout(function () {
          button.textContent = "Copy";
          button.classList.remove("is-done");
          status.textContent = "";
        }, 1800);
      });
      block.classList.add("has-copy");
      block.appendChild(button);
      block.appendChild(status);
    });
  }

  /* Wide tables scroll inside their own focusable region instead of
   * widening the page. */
  function setupTables() {
    var count = 0;
    document.querySelectorAll(".body table.docutils").forEach(function (table) {
      if (table.parentElement && table.parentElement.classList.contains("table-scroll")) return;
      var wrap = document.createElement("div");
      wrap.className = "table-scroll";
      table.parentNode.insertBefore(wrap, table);
      wrap.appendChild(table);
      var caption = table.querySelector("caption");
      function update() {
        if (wrap.scrollWidth > wrap.clientWidth + 1) {
          wrap.setAttribute("tabindex", "0");
          wrap.setAttribute("role", "region");
          if (caption) {
            if (!caption.id) { count += 1; caption.id = "table-caption-" + count; }
            wrap.setAttribute("aria-labelledby", caption.id);
          } else {
            wrap.setAttribute("aria-label", "Table, scrolls horizontally");
          }
        } else {
          wrap.removeAttribute("tabindex");
          wrap.removeAttribute("role");
          wrap.removeAttribute("aria-label");
          wrap.removeAttribute("aria-labelledby");
        }
      }
      update();
      window.addEventListener("resize", update);
    });
  }

  /* "On this page": the inline copy (narrow screens) sits under the page
   * title; the rail copy (wide screens) marks the section being read. */
  function setupPageToc() {
    var inline = document.querySelector("[data-page-toc-inline]");
    var heading = document.querySelector(".body h1");
    if (inline && heading) heading.parentNode.insertBefore(inline, heading.nextSibling);

    var rail = document.querySelector(".page-toc--rail");
    if (!rail || !("IntersectionObserver" in window)) return;
    var links = {};
    rail.querySelectorAll("a[href^='#']").forEach(function (link) {
      var id = decodeURIComponent(link.getAttribute("href").slice(1));
      if (id) links[id] = link;
    });
    var sections = [];
    Object.keys(links).forEach(function (id) {
      var target = document.getElementById(id);
      if (target) sections.push(target);
    });
    if (!sections.length) return;
    var visible = {};
    function mark() {
      var active = null;
      for (var i = 0; i < sections.length; i += 1) {
        if (visible[sections[i].id]) active = sections[i].id;
      }
      if (!active) return;
      Object.keys(links).forEach(function (id) {
        links[id].classList.toggle("is-active", id === active);
      });
    }
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) { visible[entry.target.id] = entry.isIntersecting; });
      mark();
    }, { rootMargin: "-80px 0px -55% 0px" });
    sections.forEach(function (section) { observer.observe(section); });
  }

  /* A heading's permalink sits inside it, so its title would join the
   * heading's accessible name. Name each heading by its own text instead. */
  function setupHeadingNames() {
    var count = 0;
    document.querySelectorAll(".body :is(h1, h2, h3, h4, h5, h6)").forEach(function (heading) {
      var link = heading.querySelector(":scope > a.headerlink");
      if (!link || heading.hasAttribute("aria-labelledby")) return;
      var text = document.createElement("span");
      count += 1;
      text.id = "site-heading-text-" + count;
      while (heading.firstChild && heading.firstChild !== link) text.appendChild(heading.firstChild);
      heading.insertBefore(text, link);
      heading.setAttribute("aria-labelledby", text.id);
    });
  }

  /* Gallery previews are scaled to fit their card and never scroll, so the
   * card link is the single stop for keyboard users. */
  function setupGallery() {
    document.querySelectorAll(".gallery-card .dsl-diagram[tabindex]").forEach(function (region) {
      region.setAttribute("tabindex", "-1");
    });
  }

  ready(function () {
    setupThemeToggle();
    setupNavigation();
    setupHeadingNames();
    setupPageToc();
    setupSearchShortcut();
    setupCopyButtons();
    setupTables();
    setupGallery();
  });
})();
