# ADR-15: UI style guide — lucide icons, six status tones, one status map
status: accepted
scope: ui
supersedes: none (extends ADR-13)
source: user decision 2026-11-27 (modern UI with icons, proper layouts, badge colors)

<!-- ===== L2 ===== -->
## Decision
`context/ui.md` is the UI style guide. Icons come only from `lucide-react`; every status is shown by
`StatusBadge` using one of six tone token sets and an icon, both taken from one map in `ui/src/lib/status.ts`.

## Why
Consistent, scannable screens: the same status looks the same on every page, in both themes, and agents
building UI tickets follow written rules instead of guessing.

## Rules
- MUST follow `context/ui.md` for any change under `ui/`
- MUST use only `lucide-react` icons, picked from `ui/src/lib/icons.ts` for named concepts
- MUST show statuses only via `StatusBadge` (icon + label + tone); no per-component status colors
- MUST define tones as tokens `--tone-<neutral|info|progress|warning|success|danger>-{bg,fg,border,solid}` in `theme.css` for light and dark

<!-- ===== L3 ===== -->
## Consequences
- a new status needs an entry in `lib/status.ts` (and its unit test) before any UI shows it
- shadcn `iconLibrary` switches from `radix` to `lucide`
