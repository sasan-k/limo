# UI Style Guide
<!-- Read for any change under ui/. ≤ 60 lines. Tokens: ui/src/styles/theme.css · status map: ui/src/lib/status.ts · icons: ui/src/lib/icons.ts -->

## Foundation
- shadcn/ui (new-york) on Tailwind 4 + `lucide-react`; add primitives with `npx shadcn add <name>`, never hand-roll one shadcn has
- shared pieces first: `PageHeader`, `StatusBadge`, `Notice` (`ErrorNote`, `EmptyState`, `Loading`), `RunMeta`, `Select`, `ProjectGate`
- color = Radix Colors (`@radix-ui/colors`, ADR-16) only via tokens: soft style: neutral slate, `primary` = slate-12 near-black navy (inverts in dark; actions, active nav), `accent` = tomato (links, `--brand-mark` logo), blue secondary in charts; app bg = `--app-bg` soft gradient (slate-3→5, blue glow top-left, warm hint bottom-right) with white cards; state-tinted cards via `TONE_SURFACE` (tone bg; neutral = white): Home tiles Working (progress / danger if stuck), Needs you (warning if > 0), Done (success at 100%), board tickets by status, stuck agent cards; steps 1–2 app bg · 3–5 component bg · 6–8 borders · 9 solid · 11 text (mixed 30% toward 12 for AA) · 12 strong text; `--brand-gradient` navy on project banner and overall cost tile
- status color only via 6 tones `--tone-<t>-{bg,fg,border,solid}` (classes `bg-tone-<t>-bg` …): three colors max (plus slate greys/white): info + progress blue · success navy (slate-12, like a "Paid" pill) · warning + danger tomato · neutral slate; inline error text `text-tone-danger-fg`
- type: Figtree for UI; JetBrains Mono for IDs (RQ-n, TKT-n), paths, code, money, tokens; `tabular-nums` on every number column
- scale: page title `text-3xl font-normal` · big numbers `text-4xl font-light` · section `text-sm font-semibold` · body `text-sm` · meta `text-xs text-muted-foreground`
- spacing (4px grid): page `p-6` · sections `gap-6` · card `p-4 gap-3` · list row `px-3 py-2`
- radius (`--radius` 0.5rem): buttons, badges, nav items `rounded-full`; panels/cards squarish `rounded-lg` (8px), inner boxes and tickets `rounded-md`; cards = no border + soft `shadow-xs`; icon buttons round with border; also `glow-active` (theme.css: info-blue pulsing glow on any card an agent is working on now); top bar working badge: `rounded-full` info-tone pill with `glow-active` and a pinging info dot, "build · TKT-3" or "N agents working" (title lists all), opens Agents; hidden while every agent is idle

## Icons
- lucide only; `size-4` inline/buttons, `size-3.5` in badges, `size-5` page header, `size-8` empty state; `aria-hidden`
- icon-only button: `size="icon"` + `aria-label` + `title`; icon + text button: icon first; agent icon via `<AgentIcon agent>`
- one icon per concept, from `lib/icons.ts`, never ad hoc:
  - nav: Home `LayoutDashboard` · Agents `Bot` · Plan `FileText` · Architecture `Blocks` · Board `SquareKanban` · Inbox `Inbox` · Prompts `ScrollText` · Cost `Coins` · Resolver `LifeBuoy` · Settings `Settings`
  - agents: architecture `Blocks` · spec `FileSearch` · plan `Map` · build `Hammer` · verify `ShieldCheck` · close `Archive` · resolver `LifeBuoy`
  - actions: create `Plus` · run `Play` · retry `RotateCcw` · edit `Pencil` · delete `Trash2` · open external `ExternalLink` · copy `Copy`

## Status badges
- `<StatusBadge kind status />`: soft pill = tone bg + fg + 1px border, icon + label, `text-xs font-medium rounded-md`; never color alone
- tone means what the human should feel: neutral not started · progress agent working · info waiting on others · warning needs you · success done · danger failed
- one map in `lib/status.ts`; unknown status → neutral `CircleHelp`

| kind | status · tone · icon |
|---|---|
| requirement | new neutral `CircleDashed` · specifying progress `LoaderCircle` (spin) · questions warning `MessageCircleQuestion` · ticketed info `ListChecks` · done success `CircleCheck` · failed danger `CircleX` |
| ticket | todo neutral `Circle` · planned progress `Map` · built progress `Hammer` · verified progress `ShieldCheck` · review info `GitPullRequest` · done success `CircleCheck` · blocked danger `OctagonAlert` · abandoned neutral `Archive` |
| run | queued neutral `Clock` · running progress `LoaderCircle` (spin) · succeeded success `CircleCheck` · failed danger `CircleX` · interrupted warning `CirclePause` |
| incident | open warning `TriangleAlert` · resolved success `CircleCheck` · needs_human danger `Hand` |
| agent | idle neutral `Coffee` · active info `LoaderCircle` (spin) · stuck danger `OctagonAlert` |
| inbox | question warning `MessageCircleQuestion` · escalation danger `Hand` · budget warning `Wallet` (its item: amount field for the limit it hit, prefilled ×2, "spent $x of $y", **Raise and continue** `TrendingUp`) |
| adr | proposed info `CircleDashed` · accepted success `CircleCheck` · rejected danger `CircleX` · superseded neutral `Archive` |
| outcome (run list) | moved success `CircleArrowRight` · blocked danger `OctagonAlert` · no_change warning `CircleMinus` · failed danger `CircleX` · running progress `LoaderCircle` (spin) · done neutral `CircleCheck` · escalated danger `Hand` |
| call | ok success · error danger · rejected warning `Ban` |
- counts (nav, column headers): small solid pill; Inbox count uses `warning` solid
- text highlighting (`lib/richText.ts` + `RichText`): scenarios, plans, run output, requirement docs/files, spec reports and context docs; Gherkin: tags bold violet, keyword bold indigo + title semibold, step words bold teal, quoted values amber; Markdown: headings bold indigo, list markers cyan, IDs (TKT-n, REQ-n …) grass, `code` plum chip, **bold** semibold, front-matter keys cyan, comments muted; section titles (h3) in ticket/requirement panels indigo
- identity hues (`lib/hues.ts`, `--hue-<1..8>-{bg,fg,border,solid}`): one per agent and per RQ-n (cycles by number); Radix violet, teal, amber, indigo, grass, plum, pink, cyan (steps 3 · 11→12 · 6 · 9), never blue or tomato, which carry status; identity only, never status

## Shell
- left sidebar `w-56` (icons only `w-14` below `lg`): app bg, no border; tomato round logo, nav (icon in its page hue `PAGE_HUE` + label; active = navy pill), Inbox count (navy pill); total cost of all projects pinned at the bottom as one big light number, no label
- top bar `h-14`, no border: project picker left (only on Home, Plan, Architecture, Board, Cost, Settings); runner switch + theme toggle right
- content `min-w-0 overflow-auto`, centered `max-w-[75rem]` (Board stays full width); Home stat tiles 3 per row; every page = page header + body

## Page patterns
- page header: icon in a round-cornered card tile + title + one-line description left; actions right; at most one primary button per view
- list–detail (Plan): list panel `20rem` + detail panel; selected row accent-soft; reading width `max-w-3xl`; nothing selected → intake form
- stacked cards (Inbox): `max-w-3xl` column · editor + side panel (Prompts): pickers in page header, history `20rem` right
- drawer (ticket details): right `max-w-xl`, Escape or `X` closes
- board: one column per stage (`lib/stages.ts`): todo · planning (queued todo or plan running) · building (planned) · verifying (built) · closing (verified) · in review (review) · any other status (e.g. awaiting approval) · done · blocked · abandoned; a ticket sits in the stage it is in now and moves on as each stage ends; a planned ticket whose build has not started stays in planning ("planned · waiting for TKT-n" / "planned · waiting its turn", muted `Clock`); drop on planning queues; under the planning header an outline **Plan N** button (`Sparkles`; N = queued todo tickets; off at 0) starts one batch plan run; while that run waits for a slot or runs it reads "Planning N…" (off; "Waiting for a free agent slot." under it while queued) and its tickets show "waiting to plan" / "planning…" (board `batch`); errors under it; `w-64` on `bg-muted`; header = tone dot + name + count; card (`rounded-md`, no stripe, tinted by status tone) = tone status icon + mono ID, RQ chip in its hue, title (2-line clamp), dependencies, a muted `Undo2` line with the reason when its latest move took it back to an earlier column (re-plan, review comments, a retry), its issue chip (`CircleDot #7`, click opens the issue in a new tab), its PR/MR chip (`PR #51`, tinted by state: open blue, merged violet, closed muted; click opens the PR in a new tab, not the details) and its spend so far (`$1.85`, mono, bottom right; hidden at $0); details panel: a warning callout while the ticket waits on a human (its inbox reason/detail, the latest non-resolver run's first 12 output lines, issue link, "answer with Continue in the Inbox"); header links the issue (`Issue #7`) and the PR/MR (`PR #51 · open`), new tab; while it is open an outline **Check MR** (`RefreshCw`) reads it now and says what it found, and while the ticket is in review a "Review feedback for Build" textarea with **Send to Build** (`Send`); facts as chips (RQ in its hue, scope, tries warning-tinted when > 1), Cost, tokens and tool calls under them (Cost tile in the Cost page hue, Tokens tile in the Board hue, Tool calls tile in the Architecture hue, stacked token bar by kind, per-agent rows: agent chip, runs, tokens, tool calls, $ and a bar in the agent's hue), a History section (every status change newest first: time · who (Limo, `<agent> run`, fx), from → to, why); runs with an agent-hue chip; no colored left stripes (user: disliked); an activity line says what happens to it now (spinning "verifying…" etc. while an agent works on it, red "stuck building" when its agent is stuck, amber "waiting for you" while the inbox holds it; replaces "queued to plan"); glows while an agent works on it
- Agents: "Working now" (active cards, larger `p-4`, glow) above "All agents" (stuck first), grids `auto-fill minmax(19rem|16rem)`, then "Runs"; card `rounded-lg border-2` in its agent hue (hue border, `HUE_SOFT` header band with a solid hue icon tile + name `text-lg` + model dropdown (`ModelPicker`, saves at once) + state badge; stuck = danger border), body: cost as the big mono number, then icon facts (icon + mono value, label sr-only + title); idle cards keep their colors. Runs: table of the last 100 runs newest first (live via SSE): started (compact time), agent chip in its hue, ticket (or RQ) + "try n" (not for resolver), result as an outcome badge ("planned → built", "stayed planned", "retry build", "escalated to you"), cost right
- Home (opens first): gradient project banner, 6 stat tiles, then 2 columns: Tickets (stage bar + counts), Requirements (progress + $), Cost by agent (bars in agent hue) | Needs you, Agent activity; each panel links to its page (`lib/dashboard.ts` stages)
- Resolver (`LifeBuoy`, project page, `max-w-4xl`): ticket filter input, then one card per incident newest first (`article` "TKT-n incident k"): header mono ID #k, time, outcome badge (applied success, suggested/escalated/sent to you warning, could not act danger, resolving progress, you replied info); label/value rows Why (trigger in words, ticket status then, the stage run and its error) · Sent by (runner / you with your reply / verify) · Resolver (run line with model and cost, diagnosis + confidence, reasoning, action JSON, Run log / Report links) · Result (what came of it, the moves it caused: from → to · time · reason) · Files (bundle, report). The ticket details show the same cards for that ticket in a Resolver section after Plan, once the resolver has been called on it
- Settings: `max-w-3xl` column of `SettingsSection`s (section title + description, actions right, controls on a card; `Field` label above input, `Fact` label/value rows): Projects (list picks the app's project; Add project form with Test) · Project · name (Approval mode, Remove project with type-the-name confirm) · Repositories (Add repo form with Test; one `article` per repo: facts, Test connection + Sync workspace, default branch form, Remove repo except the first) · Agents (model per agent + Context audit switch) · Budgets · Engine (read-only); text inputs = shadcn `Input`
- multi-repo: Architecture shows a Repo select above the run bar when a project has more than one repo; board cards show the plan's repo chip (`FolderGit2`, mono) and "part of TKT-n"
- table (Cost, tool calls): header `text-xs uppercase tracking-wide text-muted-foreground`; numbers right-aligned mono; totals as a stat tile
- states: loading = Skeleton in final shape · empty = icon + one sentence + the action · error = destructive Alert + Retry
- live (SSE): spin only what is running; updates never move focus or scroll position

## Copy
- sentence case; buttons are verbs ("Create tickets"); formats only from `lib/format.ts`: money `$0.40`, tokens `52,000 tokens`, time always US Eastern `2026-11-26 09:05 EST` (compact `11-26 09:05`, full in title)
## Checks
- Playwright + axe AA on every page in light and dark; new status → add to `lib/status.ts` and its unit test
