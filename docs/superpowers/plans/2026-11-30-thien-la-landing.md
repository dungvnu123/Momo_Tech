# Thiên La Landing Page (`web/gioi-thieu.html`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `web/gioi-thieu.html` preserving the full 14-section layout, choreography, WebGL/Canvas effects, Bento schematics, interactive previews, and FAQ deck from `index.html`, rethemed to the **MoMo TechDay 2026 (T2)** pink-and-white/wine palette and Thiên La Vietnamese content while passing CSP (`script-src 'self'`) and asset versioning.

**Architecture:** Extract styles, HTML, and scripts out of the monolithic `index.html` into Thiên La's static `web/` structure (`web/gioi-thieu.html`, `web/styles/landing.css`, `web/js/landing/init.js`, `web/js/landing/engine.js`, `web/js/landing/widgets.js`), vendor Lenis/GSAP/ScrollTrigger/Three locally in `web/vendor/` to satisfy `CSP`, eliminate `iframe srcdoc` and `supabase.co` external URLs, and link the page from `web/index.html`.

**Tech Stack:** Static HTML5, CSS3 (MoMo TechDay 2026 tokens + `Be Vietnam Pro`), Vanilla JS, local Three.js `0.160.1`, GSAP `3.12.5` + ScrollTrigger, Lenis `1.1.18`, FastAPI `StaticFiles` + `app/backend/web/assets.py`.

---

### Task 1: Vendor external JS/CSS libraries locally for CSP compliance
**Files:**
- Create: `web/vendor/lenis.css`
- Create: `web/vendor/lenis.min.js`
- Create: `web/vendor/gsap.min.js`
- Create: `web/vendor/ScrollTrigger.min.js`
- Create: `web/vendor/three.module.js` (and `three.core.js` if imported by `three.module.js`)
- Create: `web/js/landing/mount-gl.js` (replaces inline importmap + module script)

- [ ] **Step 1:** Download exact versions used by `index.html` (`lenis@1.1.18`, `gsap@3.12.5`, `three@0.160.1`) into `web/vendor/` and inspect `three.module.js` for any relative imports.
- [ ] **Step 2:** Verify `three.module.js` has no unresolved external/CDN imports and `mount-gl.js` cleanly imports from `../../vendor/three.module.js` and calls `window.NOCTURNE?.mountGL(THREE)`.

### Task 2: Extract & retheme CSS (`web/styles/landing.css`) to MoMo TechDay 2026 (T2)
**Files:**
- Create: `web/styles/landing.css`

- [ ] **Step 1:** Extract the base `<style>` from `index.html` (formatted cleanly) into `web/styles/landing.css`, prepend `@import url("tokens.css");` and `@import url("brand.css");`.
- [ ] **Step 2:** Override `:root` and section themes using MoMo TechDay 2026 T2 tokens (`--pink-100: #fee5f6`, `--pink-50: #fef1f9`, `--pink-200: #fecced`, `--momo-pink: #a50064`, `--pink-600: #d42a87`, `--pink-900: #8b104e`, `--ink-900: #1c171a`, `--ink-700: #443b41`, `--color-muted: #6b5d66`, `--ink-200: #e7e4e6`, `--kv-plum: #1b0c13`, `--kv-wine: #471027`, `--kv-magenta: #881a47`, `--kv-pink: #fa74a9`, `--kv-blush: #ffe4f0`), switching `Be Vietnam Pro` as `--sans`/`--serif` and ensuring full AA contrast across light pink/white sections and wine-gradient showcase blocks.

### Task 3: Extract & adapt JS engines (`web/js/landing/init.js`, `engine.js`, `widgets.js`)
**Files:**
- Create: `web/js/landing/init.js`
- Create: `web/js/landing/engine.js`
- Create: `web/js/landing/widgets.js`

- [ ] **Step 1:** Move Script 0 + Script 1 (intro veil & smooth anchor navigation) to `web/js/landing/init.js`, updating `umbra-*` keys to `thienla-*`.
- [ ] **Step 2:** Extract Script 2 (`NOCTURNE`) into `web/js/landing/engine.js`, retheming internal canvas/WebGL hex colors (`#000000`, `#C9A227`, `#EBD38A`, `#E26226`, `#0C0C0F`) to MoMo TechDay T2 colors (`#fee5f6`, `#a50064`, `#d42a87`, `#fa74a9`, `#471027`, `#1b0c13`), and replacing any Umbra demo strings inside IDE/calculator/stack interactions with Thiên La Vietnamese data (events, graph, DeepSeek tools, simulation metrics).
- [ ] **Step 3:** Extract Script 5 into `web/js/landing/widgets.js`, removing `iframe srcdoc` (blocked by CSP) and rendering the interactive shader/button/toggle showcase directly on local DOM/Canvas elements.

### Task 4: Build `web/gioi-thieu.html` & link from `web/index.html`
**Files:**
- Create: `web/gioi-thieu.html`
- Modify: `web/index.html:86-99`

- [ ] **Step 1:** Create `web/gioi-thieu.html` keeping the 14-section structure (`intro`, `masthead`, `drawer`, `hero`, `transform`, `problem`, `ships`, `formats`, `stack`, `components`, `system`, `craft`, `worth`, `proof`, `pricing`→`access`, `faq`, `close`) with zero inline `<script>`, zero `cdn.*` URLs, zero `supabase.co` URLs, local `assets/brand/thien-la-logo-cf4276e4a5.png`, and complete Thiên La Vietnamese copy, real measured metrics (`77/86`, `960 triệu đ`, `0,0165%`, `58/58`, `12/12`, `200.000` hồ sơ mô phỏng), and working links to `./`, `vi/`, `flows/`, `huong-dan.html`.
- [ ] **Step 2:** Add `<a href="gioi-thieu.html" target="_blank" rel="noopener">...Giới thiệu Thiên La<span>↗</span></a>` in `web/index.html` `.resource-links`.

### Task 5: Verify CSP, asset versioning, unit tests, and live browser rendering
**Files:**
- Test: `tests/test_web_assets.py`, `tests/test_web_security.py`, full `unittest` suite

- [ ] **Step 1:** Run `uv run python -m unittest discover -s tests` and verify `version_assets` against a temp copy of `web/` cleanly hashes `gioi-thieu.html` & `landing.css` assets.
- [ ] **Step 2:** Stop the Visual Companion server, remove temporary `.superpowers/` brainstorm artifacts if untracked and unwanted, verify `http://127.0.0.1:4420/gioi-thieu.html` in a real browser (desktop & mobile) for zero CSP errors, zero 404s, working animations and links.
