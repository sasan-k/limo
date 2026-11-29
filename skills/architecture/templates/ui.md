# UI Style Guide
<!-- Only for projects with a UI. Read for any change under <ui dir>. ≤ 60 lines.
     Tokens: <theme file> · status map: <status map file> · icons: <icon map file> -->

## Foundation
- component kit: <e.g. shadcn/ui on Tailwind>; icon set: <one library only>; add primitives with <cmd>
- color only via tokens: neutrals <name>; `primary` = actions; `accent` = selection, active nav, links, focus ring
- status color only via 6 tones: neutral · info · progress · warning · success · danger (`<token pattern>`)
- type: <UI font>; <mono font> for IDs, paths, code, money; tabular numbers in columns
- scale: page title <cls> · section <cls> · body <cls> · meta <cls>
- spacing: page <cls> · sections <cls> · card <cls> · list row <cls>
- radius / elevation: <controls>, <panels>; shadow only on <overlays>

## Icons
- sizes: inline <n> · badge <n> · page header <n> · empty state <n>; decorative icons `aria-hidden`
- icon-only button: `aria-label` + tooltip/title
- one icon per concept (from <icon map file>):
  - nav: <Page> `<Icon>` · …
  - domain objects / actions: <concept> `<Icon>` · …

## Status badges
- one badge component: tone bg + fg + border, icon + label; never color alone
- tone meaning: neutral not started · progress working · info waiting on others · warning needs the user · success done · danger failed
- one map in <status map file>; unknown status → neutral

| kind | status · tone · icon |
|---|---|
| <entity> | <status> <tone> `<Icon>` · … |

## Shell
- <navigation: sidebar/top bar, widths, collapse rule>
- <global controls and where they sit>

## Page patterns
- page header: <icon + title + description; actions; one primary>
- <pattern> (<pages>): <layout rule>
- states: loading = skeleton in final shape · empty = icon + sentence + action · error = alert + retry

## Copy
- <case, button verbs, number/time/money formats as the code formats them>

## Checks
- <a11y/contrast checks per page and theme; where a new status must be registered>
