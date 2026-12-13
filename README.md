# gsc-indexing-fix-skill

![Zero Dependencies](assets/badge-zero-deps.svg)
![Python 3.8+](assets/badge-python.svg)
![Tests 33/33](assets/badge-tests.svg)
![No GSC OAuth](assets/badge-oauth.svg)

**Zero-OAuth Google Search Console indexing diagnostic & auto-fix engine for GitHub Pages, Lovable, Next.js, Astro, Vite, Cursor, and Claude Code.** Fix **`Sitemap couldn't fetch`**, **`Discovered - currently not indexed`**, and **`Crawled - currently not indexed`** in ten seconds—locally in your browser or with one Python 3.8+ stdlib command.

### 1. Install as an AI Agent Skill (Claude Code · Cursor · Codex · Gemini CLI)

```bash
npx skills add waterdolphinkiller/gsc-indexing-fix-skill
```

### 2. Online Browser Workbench & Repository

- **100% Local Browser Workbench**: [waterdolphinkiller.github.io/gsc-indexing-fix-skill](https://waterdolphinkiller.github.io/gsc-indexing-fix-skill/) (Byte-0 BOM X-Ray, No-JS 2 MB HTML X-Ray, GSC `.zip`/`Table.csv` triage, 2026 AI crawler `robots.txt`)
- **Repository**: https://github.com/waterdolphinkiller/gsc-indexing-fix-skill · **AI Crawler Context**: [llms.txt](docs/llms.txt) · [llms-full.txt](docs/llms-full.txt)
- **License**: MIT · **Runtime**: Python 3.8+ (standard library only, Windows / macOS / Linux)

| Capability | `gsc-indexing-fix-skill` v2.2 | Paid SEO Tools (Ahrefs / Screaming Frog) | Manual / OAuth GSC Setup |
| --- | --- | --- | --- |
| **Cost & Setup** | **Free, 0 min** (Python stdlib, Zero-OAuth) | $99–$259/mo + desktop install | 20–40 min GCP OAuth2 / IAM |
| **Auto-Fixes Repo Files** | **Yes** (idempotent `--fix` + diff) | No (read-only audit reports) | Manual file-by-file edits |
| **Byte-0 BOM & 2 MB Cutoff** | **Yes** (`EF BB BF`, No-JS shell, `.xml.gz`) | Partial / hidden by parser | Invisible in Chrome |
| **AI Agent & CI Gate** | **Cursor / Claude Code / `action.yml` SARIF** | No native PR auto-fix | Manual scripting |

![GSC Indexing Fix CLI Before and After](assets/before-after-terminal.svg)

---

## Fix "Sitemap couldn't fetch" / "Sitemap could not be read"

You ship your site on Tuesday night. Chrome renders `sitemap.xml` cleanly, yet Search Console reports **`Sitemap couldn't fetch`**. Run one command to separate real technical faults from new-domain crawl deferral:

```bash
git clone https://github.com/waterdolphinkiller/gsc-indexing-fix-skill.git
python gsc-indexing-fix-skill/scripts/gsc_fix.py --sitemap https://yourdomain.com/sitemap.xml
```

- **`REAL_FETCH_BLOCKER`**: Catches invisible 3-byte UTF-8 BOM (`EF BB BF`) at byte 0, SPA `text/html` catch-all rewrites, RFC 9309 `robots.txt` blocks, nested `<sitemapindex>`, mixed `http`/`https` hosts, and `>50,000` URL limits—then strips/repairs them cleanly.
- **`LIKELY_GSC_DEFERRED`**: Confirms your XML is valid HTTP 200 and instructs you to run GSC **URL Inspection → Test Live URL** and submit `sitemap.xml?v=1`.

## Fix "Discovered - currently not indexed"

`Discovered - currently not indexed` means Googlebot knows your URL exists but **never fetched it**—so rewriting copy won't fix it. In Google Search Console (**Indexing → Pages**), switch to **All submitted pages**, export **Download CSV** (`.zip` or `Table.csv`), and run:

```bash
# 1) Triage English, Chinese, or European semicolon CSV / .zip exports locally
python scripts/gsc_fix.py --root ./docs --gsc-csv ./Table.csv --error discovered-not-indexed

# 2) Preview fixes safely, then apply idempotent repairs + orphan-rescue hub
python scripts/gsc_fix.py --root ./docs --fix --dry-run
python scripts/gsc_fix.py --root ./docs --fix --generate-html-sitemap
```

This rescues zero-inlink orphan pages by generating `sitemap-links.html`, linking it from `index.html`, and stripping redirects or `noindex` URLs out of `sitemap.xml`.

## Fix "Crawled - currently not indexed" & "Soft 404"

`Crawled - currently not indexed` means Googlebot downloaded your page and held it out of the index. Use the CLI or the browser **HTML X-Ray** tab to catch:

- Empty React/Vite/Lovable JS shells (`#root` / `#app` / `#__next` with zero pre-rendered words before JS)
- Pages exceeding Googlebot's **2 MB HTML parsing cutoff**
- Thin content (`<250` words), `>=75%` near-duplicate overlap, and Soft 404 placeholder phrasing

```bash
python scripts/gsc_fix.py --root ./docs --error crawled-not-indexed
```

## Fix "Duplicate without user-selected canonical" & "Blocked by robots.txt"

Canonical drift (`http` vs `https`, `www` vs apex, trailing slash `/about` vs `/about/`), duplicate `<link rel="canonical">` tags, broken `hreflang` reciprocity, and accidental `robots.txt` blocks (including JS/CSS render assets) are caught and repaired deterministically:

```bash
python scripts/gsc_fix.py --root ./docs --error duplicate-no-canonical --fix
python scripts/gsc_fix.py --root ./docs --error blocked-robots --fix
```

## AI Agent Skill (Cursor / Claude Code) & GitHub Actions CI Gate (v2.2.0)

- **Install as an Agent Skill** (**Claude Code**, **Cursor**, **Codex**, **Gemini CLI**):

```bash
npx skills add waterdolphinkiller/gsc-indexing-fix-skill
```

- **Or install manually**: Drop this repo into `skills/gsc-indexing-fix-skill/`. The agent auto-loads `SKILL.md` whenever you troubleshoot GSC indexing errors or attach `Table.csv`.
- **GitHub Actions CI Gate (`action.yml`)**:

```yaml
- uses: waterdolphinkiller/gsc-indexing-fix-skill@v2
  with:
    root: ./docs
    output: github
    fail-on: blocker
```

Supports `--output sarif` (SARIF 2.1.0), `--check-live-urls` (`X-Robots-Tag: noindex`, redirect chains, non-200), `--share-card`, and `>50,000` URL `<sitemapindex>` sharding.

## Built-In Engineering Guardrails

- **`<sitemapindex>` 1-Level Recursion & Sharding**: Expands child sitemaps cleanly and shards automatically when exceeding 50,000 URLs.
- **Genuine `git log` `<lastmod>`**: Never fabricates mass identical CI build dates (warns if >90% of URLs share one timestamp).
- **RFC 9309 `robots.txt` Longest-Match Engine**: Handles `*` wildcards, `$` end-anchors, and `Allow` precedence identically in CLI and browser.
- **Ephemeral Build Protection**: Refuses to overwrite `dist/`, `out/`, `_site/`, or `build/` unless `--force-build-dir` is passed.
- **Strict Idempotency**: Running `--fix` twice guarantees `0` diff on the second run (`33/33` automated tests passing).

## Static-Site & Vibe-Coding SEO/GEO Suite (5-Step Lifecycle)

These five local-first tools cover the complete lifecycle from source code to Google & AI search indexing:

| Step | Lifecycle Layer | Skill Repository | Live Browser Workbench | Install Single Skill |
| :--- | :--- | :--- | :--- | :--- |
| **01** | **Code & SPA Layer** (Lovable / Bolt / v0 / Vite) | [vibe-coding-seo-skill](https://github.com/waterdolphinkiller/vibe-coding-seo-skill) | [Open X-Ray Tool](https://waterdolphinkiller.github.io/vibe-coding-seo-skill/) | `npx skills add waterdolphinkiller/vibe-coding-seo-skill` |
| **02** | **Hosting Layer** (GitHub Pages / `.nojekyll` / `/repo/`) | [github-pages-seo-skill](https://github.com/waterdolphinkiller/github-pages-seo-skill) | [Open CLI Builder](https://waterdolphinkiller.github.io/github-pages-seo-skill/) | `npx skills add waterdolphinkiller/github-pages-seo-skill` |
| **03** | **Schema & Canonical Layer** (JSON-LD `@graph` / `robots.txt`) | [json-ld-schema-skill](https://github.com/waterdolphinkiller/json-ld-schema-skill) | [Open CanonLD Studio](https://waterdolphinkiller.github.io/json-ld-schema-skill/) | `npx skills add waterdolphinkiller/json-ld-schema-skill` |
| **04** | **AI Discovery Layer** (`llms.txt` v2.1 / GEO / WAF) | [llms-txt-geo-skill](https://github.com/waterdolphinkiller/llms-txt-geo-skill) | [Open GEO Workbench](https://waterdolphinkiller.github.io/llms-txt-geo-skill/) | `npx skills add waterdolphinkiller/llms-txt-geo-skill` |
| **05** | **Search Console & CI Gate** (GSC `Table.csv` / BOM / `action.yml`) | **[gsc-indexing-fix-skill](https://github.com/waterdolphinkiller/gsc-indexing-fix-skill) (You are here)** | [Open GSC Doctor](https://waterdolphinkiller.github.io/gsc-indexing-fix-skill/) | `npx skills add waterdolphinkiller/gsc-indexing-fix-skill` |

**Install All 5 Skills at Once (Hub & Claude Code Marketplace):**

```bash
npx skills add waterdolphinkiller/seo-geo-skills --all -g
```

Explore more local-first open-source developer tools by **[waterdolphinkiller](https://github.com/waterdolphinkiller)** at **[waterdolphinkiller.github.io](https://waterdolphinkiller.github.io/)**.

## License

MIT — see [LICENSE](LICENSE).
