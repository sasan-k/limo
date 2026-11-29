# ADR-16: Radix Colors as the palette guideline
status: accepted
scope: ui
supersedes: none
source: NFR-10

<!-- ===== L2 ===== -->
## Decision
The UI palette is Radix Colors (`@radix-ui/colors`, pinned): slate neutrals, indigo brand, one 12-step scale per tone and identity hue, with its dark scales under `.dark`. Theme tokens in `ui/src/styles/theme.css` map onto scale steps by their job.

## Why
The human asked for a borrowed, well-known color guideline, more color than near-black, and a modern look. Radix gives tested light and dark pairs and a fixed job per step, so new colors follow a rule instead of hand-picked values.

## Rules
- MUST take every color from a Radix scale step through a theme token (ADR-13 still holds)
- MUST use steps by job: 1–2 app bg · 3–5 component bg · 6–8 borders · 9 solid · 11 text · 12 strong text
- MUST mix small text 30% toward step 12 where step 11 on step 3 is below AA in light mode

<!-- ===== L3 ===== -->
## Consequences
- tones: neutral slate · info blue · progress violet · warning amber · success grass · danger red
- adding a hue = import its two CSS files and map bg 3 / fg 11+ / solid 9
