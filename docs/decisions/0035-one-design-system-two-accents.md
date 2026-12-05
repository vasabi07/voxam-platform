# 0035 - One design system for CLAT and the workspace, two accent colours

- **Status:** Accepted
- **Date:** 2026-12-05
- **Area:** front end, brand

## Context
The two products looked like different companies. CLAT's app pages (Get Pass, Daily GK, Mock) used a clean dark
look the user liked, while its landing and voice pre-exam pages used Clash Display, serif and mono faces. The
workspace and voxam.in used a "terminal" style: mono nav labels (`/chat /study`), `$ start_examination` buttons,
`// problem statement` labels, a version number, a model name ("gpt-4.1-mini") and latency figures. VOXAM has nothing
to do with coding, and the people reading the landing page (students, parents, interviewers) took it as unpolished.
Also found: the CLAT pages asked for `'Inter'`, but no face of that name was loaded, so they rendered in each
machine's system font.

## Options considered
| Option | What we saw | Verdict |
|---|---|---|
| Keep two separate looks | Inconsistent; terminal style reads as a developer tool | rejected |
| One system, both dark, CLAT amber + workspace blue | Most consistent, least risk before the 5 Dec demo; tokens already centralised (`--ws-*`) so most workspace pages change at once | **chosen** |
| One system, workspace light, CLAT dark | Better for long PDF/chat reading, but the products stop looking related | rejected for now |

## Decision
Both products share one design system: near-black `#0A0A0A`, Inter for everything (self-hosted under its own name in
`public/fonts`), light-weight headings, small spaced uppercase labels, the same VO(X)AM header pattern with the product
name, pill buttons, rounded dark cards. Only the accent differs: CLAT amber `#E8C547` (`.theme-clat`), workspace blue
`#5B8DEF` (`.theme-workspace`, `.theme-home` for voxam.in). No monospace or serif faces, no code-style labels, model
names, version numbers or latency figures in the UI. No entrance animations on the landing (content that starts at
opacity 0 stays hidden where scripts run late).

## Consequences
- Tailwind amber shades map to the CLAT amber inside `.theme-clat`, and blue/sky shades to the workspace blue inside
  `.theme-workspace`, so older classes follow the theme without editing each one.
- `--ws-paper` / `--ws-ink` now mean the dark surface and light text; the names are kept so pages did not change.
- Revisit a light workspace reading mode if students find long PDF/chat sessions tiring.
- The CLAT landing keeps its motion wrappers but no hidden starting state, so content shows at load.
- Same day, a clean-up of template patterns (the "AI-generated look"): no icon beside every heading, no trophy,
  ribbons ("Most Popular"), plan icons (Zap/Rocket/Crown) or sparkle icons, no red/amber/green grading of the
  student (one accent; a single warm colour marks weak concepts only on the progress map), no card around every
  block. The workspace exam report is now a document (`components/exam/WorkspaceReport.tsx`): large light score,
  sections split by hairlines with a label column. Five unused template components were deleted.

## Evidence
`nextjs/app/globals.css` (Inter `@font-face`, `.theme-clat`, `.theme-workspace`, `.theme-home`);
`nextjs/app/page.tsx` (new voxam.in home); `nextjs/components/workspace-nav.tsx`, `nextjs/components/clat/ClatHeader.tsx`;
`docs/frontend_audit_2026-12-04.md` F10. Checked in the browser on 5 Dec 2026 at desktop and phone widths.
