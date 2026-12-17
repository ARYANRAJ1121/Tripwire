# Tripwire site

The marketing/portfolio page for the Tripwire project, in its own folder so it never touches the project's core code or tests.

## What this is

A static site: plain HTML, CSS, and a little vanilla JS. No framework, no build step, no backend, no database, no third-party analytics or CDN fonts/scripts at runtime — everything (including both typefaces) is self-hosted.

Every factual claim on the page is backed by something in the repo and listed in [`../docs/site-facts.md`](../docs/site-facts.md), the ground-truth file written before any design work started.

## Preview locally

No build step — but open it through a local server, not `file://`, so `fetch`/`localStorage`/the copy buttons all work the same way they will in production:

```powershell
cd site
python -m http.server 4173
```

Then open `http://localhost:4173`.

## Structure

```
site/
  index.html            the whole page
  css/styles.css         design tokens (both themes), layout, components
  js/app.js              theme toggle, scenario tabs, tripwire animation, copy buttons
  fonts/                 self-hosted Inter + JetBrains Mono (variable woff2, OFL-licensed)
  data/scenarios.json    the real chaos-run data, as a maintainable reference — the page itself
                          renders the same data directly in HTML (no runtime fetch), so it still
                          works with JS disabled and is crawlable; keep both in sync when a number changes
  og-image.png           real social-share image (not a stock template)
  robots.txt, sitemap.xml
  vercel.json            security headers (CSP, HSTS, frame-deny, etc.) + cache rules
```

## Deploying to Vercel

1. `vercel` (or connect the GitHub repo in the Vercel dashboard) with this `site/` folder as the project root.
2. No framework preset, no build command, output directory `.` (it's already static).
3. `vercel.json` in this folder is picked up automatically for headers/caching.
4. Point your custom domain at the Vercel project in Vercel's dashboard (DNS/domain setup is yours to do — this repo doesn't hold any account or domain credentials).

## A note on the CSP and the one inline script

`index.html` has exactly one inline `<script>`: the JSON-LD structured data block (tested — an external `src` on a JSON-LD script tag is not actually fetched by the browser, so it has to be inline to work at all). `vercel.json`'s CSP allows it by SHA-256 hash (`script-src 'self' 'sha256-...'`) rather than `'unsafe-inline'`, so no other inline script is implicitly allowed. If you ever edit that JSON-LD block, recompute the hash and update `vercel.json`:

```powershell
python -c "import hashlib, base64; content = open('index.html', encoding='utf-8').read(); i = content.index('<script type=\"application/ld+json\">') + len('<script type=\"application/ld+json\">'); j = content.index('</script>', i); print('sha256-' + base64.b64encode(hashlib.sha256(content[i:j].encode()).digest()).decode())"
```

## Updating a claim

If a number changes in the repo (a new eval run, a new finding), update it in both `docs/site-facts.md` (the proof) and the corresponding spot in `index.html` / `data/scenarios.json` (the claim). Don't let the two drift — that's the whole point of the facts file.
