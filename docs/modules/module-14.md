# Module 14 — Original Design System & Responsive App Shell

**Status:** `AWAITING_REVIEW`  
**Target Date:** Dec 23, 2026  

## 1. Objective
Establish an original, dark-first, production-quality design system, reusable component primitives, typed History API navigation, and a responsive desktop/mobile application shell for Krikbuzz Live — strictly without building M15 match centre, M16 prediction/leaderboard UI, M17 AI UI, or touching any backend code.

## 2. Design Philosophy & Token System
Centralized in `frontend/src/styles/tokens.css` and bridged into Tailwind CSS v4 `@theme inline` (`frontend/src/index.css`):
- **Palette (Night Stadium):**
  - Backgrounds: `--kb-bg-primary: #070d19`, `--kb-bg-secondary: #0c1526`
  - Surfaces: `--kb-surface: #111d33`, `--kb-surface-elevated: #172642`, `--kb-surface-interactive: #1c2f52`
  - Borders: `--kb-border: #20314f`, `--kb-border-strong: #324a73`
  - Accents: `--kb-accent-primary: #22c55e` (vivid cricket emerald, hover `#16a34a`, fg `#052e16`), `--kb-accent-secondary: #38bdf8` (restrained electric blue)
  - Text: `--kb-text-primary: #f1f5f9`, `--kb-text-secondary: #cbd5e1`, `--kb-text-muted: #8fa2bf`
  - Semantic: `--kb-success: #22c55e`, `--kb-warning: #f59e0b`, `--kb-error: #f87171` (with matching subtle tinted bg & border tokens)
- **Typography:** Display `Space Grotesk`, body `Inter`, scoreboard/data `JetBrains Mono` (with `font-variant-numeric: tabular-nums` and system fallbacks).
- **Spacing, Radii, Elevation, Motion:** `--kb-space-1..12`, `--kb-radius-sm|md|lg|pill`, `--kb-shadow-sm|md|focus`, `--kb-transition-fast|normal`, plus `@media (prefers-reduced-motion: reduce)`.

## 3. Component & Layout Inventory
- **Utilities (`src/lib/`):** `cn.ts`, `router.ts` (zero-dependency History API router for `/`, `/matches`, `/leaderboard`), `env.ts` (unchanged).
- **UI Primitives (`src/components/ui/`):** `Icons.tsx` (crisp inline SVGs), `Button.tsx` (`primary|secondary|outline|ghost`, `sm|md|lg`, `loading`, `disabled`, `aria-busy`), `IconButton.tsx` (required `label` → `aria-label`), `Card.tsx` (`standard|elevated|interactive`), `Badge.tsx` (`live|upcoming|completed|success|warning|error`), `LoadingIndicator.tsx` (`role="status"`), `EmptyState.tsx`, `ErrorState.tsx` (`role="alert"` + retry).
- **Layout & Navigation:** `PageContainer.tsx`, `SectionHeading.tsx`, `BrandMark.tsx` (original SVG stumps emblem), `NavItem.tsx` (real `<a>` links, `aria-current="page"`).
- **Cricket Primitives (`src/components/cricket/`):** `TeamAvatar.tsx`, `ScoreTypography.tsx`, `LiveStatusIndicator.tsx`, `MatchStatusBadge.tsx` (icon + text, never color alone), `OversDisplay.tsx`, `StatPill.tsx`.
- **Shell & Pages:** `src/layouts/AppShell.tsx` (skip link, sticky desktop top nav, compact mobile header, Escape-to-close accessible mobile nav panel), `HomePage.tsx` (editorial hero, real live `/api/health` card with retry, honestly labeled placeholder-dash design preview), `MatchesPage.tsx` (M15 placeholder), `LeaderboardPage.tsx` (M16 placeholder).

## 4. Files Created & Modified
- **Created:** `src/styles/tokens.css`, `src/lib/cn.ts`, `src/lib/router.ts`, `src/components/ui/*` (8 files), `src/components/layout/*` (2), `src/components/navigation/*` (2), `src/components/cricket/*` (6), `src/layouts/AppShell.tsx`, `src/pages/*` (3), `src/components/DesignSystem.test.tsx`, `docs/modules/module-14.md`
- **Modified:** `frontend/index.html`, `frontend/src/index.css`, `frontend/src/App.tsx`, `frontend/src/App.test.tsx`, `PROGRESS.md`, `CHANGELOG.md`, `docs/modules/module-13.md`
- **Backend changes:** **None** (zero backend/DB/WS/AI files modified).
- **New npm dependencies:** **None** (`package.json` and `package-lock.json` untouched).

## 5. Verification Results
- **`npm run typecheck` (`tsc --noEmit`):** **PASS** (0 errors)
- **`npm test -- --run` (Vitest + RTL):** **PASS** (`2` files, **`8 passed (8)`**, zero warnings after fixing `act()` waits)
- **`npm run build` (`tsc -b && vite build`):** **PASS** (`dist/index.html 0.92 kB`, `index-DY56Oyrg.css 22.23 kB / gzip 5.34 kB`, `index-DlikLb7D.js 247.39 kB / gzip 75.47 kB`)
- **Bundle secret scan (`dist/`):** **`DIST_SECRET_SCAN_CLEAN`**
- **Live Browser 6-Viewport Visual Verification (`360px`, `390px`, `768px`, `1024px`, `1440px`, `1920px`):** **`PENDING / NOT EXECUTED`** — `browser` subagent could not attach because Chrome remote debugging (`DevToolsActivePort`) is not enabled in this environment. No visual test results were fabricated. Structural responsive classes (`overflow-x: hidden`, Tailwind `md:` desktop/mobile nav switch, `sm:`/`md:`/`lg:` grids, `min-h-11` / `h-11 w-11` touch targets) are in place and unit-tested in jsdom.

## 6. Accessibility Foundations
- Skip-to-main-content link, semantic `<header>`, `<nav aria-label="...">`, `<main id="main-content">`, `<footer>`, logical `h1`/`h2`/`h3` hierarchy.
- Keyboard-navigable `<a>` links with `aria-current="page"`, Escape-to-close mobile menu, `aria-expanded` / `aria-controls`, visible `:focus-visible` ring token.
- Status badges always combine icon/dot + explicit text (never color alone).
- `prefers-reduced-motion: reduce` disables animations and transitions cleanly.

## 7. Known Limitations
- Live rendered screenshot/overflow verification at `360px`, `390px`, `768px`, `1024px`, `1440px`, `1920px` awaits Chrome remote debugging or Playwright (M19).
- No ESLint config exists in `frontend/` yet; `tsc --noEmit` + `tsc -b` enforce strict typing (`strict`, `noUnusedLocals`, `noUnusedParameters`).
- M15 live match centre, M16 predictions/leaderboard/chat UI, and M17 AI commentary/Ask/summary UI are intentionally **not started**.
