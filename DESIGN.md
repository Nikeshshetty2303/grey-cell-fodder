---
name: Grey Cell Fodder
description: Feed for the little grey cells.
colors:
  ink-bg: "#161618"
  fg: "#dedee2"
  fg-2: "#ababb3"
  fg-3: "#85858e"
  line: "#2b2b30"
  line-2: "#47474f"
  surface: "#1c1c1f"
  surface-2: "#252529"
  thumb: "#303036"
  accent-brand: "#9dabc4"
  accent-discovery: "#a89fbb"
  accent-new: "#94b3a7"
  accent-error: "#d3a2a5"
  light-ink-bg: "#fafafa"
  light-fg: "#161619"
  light-fg-2: "#484851"
  light-fg-3: "#60606b"
  light-line: "#dedee3"
  light-line-2: "#aaaab3"
  light-surface: "#ffffff"
  light-surface-2: "#f0f0f3"
  light-thumb: "#ffffff"
  light-accent-brand: "#3c5989"
  light-accent-discovery: "#634c88"
  light-accent-new: "#326b56"
  light-accent-error: "#9a3f48"
typography:
  headline:
    fontFamily: '"IBM Plex Sans", system-ui, sans-serif'
    fontSize: "2.125rem"
    fontWeight: 600
    lineHeight: 1.15
    letterSpacing: "-0.025em"
  title:
    fontFamily: '"IBM Plex Sans", system-ui, sans-serif'
    fontSize: "1.125rem"
    fontWeight: 500
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  section:
    fontFamily: '"IBM Plex Sans", system-ui, sans-serif'
    fontSize: "18px"
    fontWeight: 600
    lineHeight: 1.55
    letterSpacing: "-0.015em"
  body:
    fontFamily: '"IBM Plex Sans", system-ui, sans-serif'
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.55
  secondary:
    fontFamily: '"IBM Plex Sans", system-ui, sans-serif'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: '"IBM Plex Sans", system-ui, sans-serif'
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  sm: "8px"
  md: "12px"
  lg: "20px"
  pill: "999px"
spacing:
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "20px"
components:
  button-run:
    backgroundColor: "{colors.fg}"
    textColor: "{colors.ink-bg}"
    rounded: "{rounded.pill}"
    padding: "0 22px"
    height: "40px"
  button-icon:
    textColor: "{colors.fg-3}"
    rounded: "{rounded.sm}"
    size: "36px"
  input-pill:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.fg}"
    rounded: "{rounded.pill}"
    padding: "0 9px"
    height: "36px"
  card-item:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.lg}"
    padding: "12px 22px"
  lane-tab:
    textColor: "{colors.fg-2}"
    rounded: "{rounded.pill}"
    padding: "7px 11px"
  source-toggle:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.pill}"
    size: "30px"
---

# Design System: Grey Cell Fodder

## Overview

**Creative North Star: "The Quiet Reading Desk"**

Grey Cell Fodder looks like a clear desk with today's reading on it. Surfaces are near-neutral, the controls are black and white, and the titles, thumbnails and source icons are what catch the eye. It is used by one person who opens it to find something worth reading in a couple of minutes, so the page is built for scanning and then getting out of the way.

Dark is the default and uses a soft charcoal rather than pure black and white; light is equally supported. Motion is short and quiet, and only says that something arrived, changed or is still working. Bright, many-coloured effects and large loading animations have been turned down by the owner.

**Key Characteristics:**
- Neutral charcoal or off-white, with muted accents
- One typeface, IBM Plex Sans, at a small range of sizes
- Pills for controls, large soft corners for cards
- Flat in dark, one soft ambient shadow in light
- Motion on opacity and transform, off under reduced motion

## Colors

A grey palette with a few dusty accents. Each token has a dark value (the default) and a `light-` value, both set on `:root` in `web/styles.css`.

### Primary
- **Ink** (`fg` on `ink-bg`): text, the Run button, focus rings, the on state of switches and the selected source.

### Secondary
- **Slate Blue** (`accent-brand`): the brand mark, the current sidebar icon, pressed Useful, Skip and Save, and normal usage rings.
- **Muted Rose** (`accent-error`): failures, budget warnings and usage near its limit.
- **Source identity** comes from each company's own logo, the same mark on cards, filters and Settings.

`accent-discovery` and `accent-new` are defined but no style in the stylesheet uses them.

### Neutral
- **Background** (`ink-bg`), **Surface** (`surface`) and **Raised** (`surface-2`): page, cards, and hover or tracks.
- **Text greys** (`fg`, `fg-2`, `fg-3`): titles, descriptions, then metadata.
- **Lines** (`line`, `line-2`): card edges, then control edges and hover.
- **Thumb** (`thumb`): the sliding selection in segmented controls.

**The Ink Button Rule.** The main action is the foreground colour filled, with the background colour as its text. It is never tinted with an accent.

**The Quiet Accent Rule.** By default an accent marks a state or a source. A new screen may use more colour only with a reason it can state.

## Typography

**Display and body:** IBM Plex Sans (400 to 700 from Google Fonts), falling back to `system-ui`.

### Hierarchy
- **Headline** (600, 2.125rem): page titles.
- **Section** (600 to 650, 18px): lane and group titles, run times.
- **Title** (500, 1.125rem): item titles.
- **Body** (400, 15px): running text.
- **Secondary** (400, 14px): descriptions, clamped to two lines and 68ch.
- **Label** (400, 12px to 13px): source lines, ages and card metadata. Counts use tabular numerals.

**The One Family Rule.** Hierarchy comes from size, weight and the three foreground greys, never from a second typeface.

## Layout

A sidebar (226px, or 72px collapsed) beside one centred column, at most 1440px wide with 32px side padding, the same on every view so headings never shift. Settings and Activity fill the same width: source groups sit in columns, topics in a grid and the persona beside what your activity shows. Running text stays within 90ch.

The feed and Saved are a grid of cards at least 320px wide with a 12px gap. Its toolbar is one sticky row of lane tabs, source logos, sort and search, which wraps when the window is narrow.

- **761px to 1023px:** the sidebar is always the 72px rail, so the cards keep two columns.
- **760px and below:** the domain and theme button join the wordmark bar, and the sidebar becomes a top wordmark and a fixed bottom bar with four destinations.
- **500px and below:** the page head stacks, Run takes the remaining width, lane tabs drop their counts, sort and search share a row under the logos, and the toolbar stops sticking.
- **380px and below:** thumbnails and the single domain label are hidden.

## Elevation & Depth

Dark theme is flat: depth comes from tonal steps and lines. Light theme adds one soft ambient shadow to cards.

### Shadow Vocabulary
- **Ambient** (`0 1px 2px rgb(0 0 0 / .04), 0 14px 36px -22px rgb(0 0 0 / .22)`): cards, light theme only.
- **Thumb** (`0 1px 4px rgb(0 0 0 / .18)`): the selected segment.
- **Popover** (`0 12px 32px -8px rgb(0 0 0 / .3)`): the full description shown on hover.

The sidebar, bottom bar and sticky bars are frosted with `backdrop-filter`.

**The Border First Rule.** A surface is separated by a 1px line and a tonal step. Shadow is an extra in light theme, never the only edge.

## Shapes

Controls are pills (Run, toggles, selects, search, tabs) or circles (source filters, theme button). Cards use 20px corners, panels and rows 12px, and small controls and thumbnails 8px. Borders are 1px. Notices are solid 1px panels.

Every pill control is 38px tall (44px on touch screens). Selects and disclosures share one chevron.

## Components

### Buttons
Plain and compact. **Run** is the one filled button: 38px pill, weight 650. Hover lowers opacity to .88. While running it sits at .6 opacity with a 14px thin spinner beside "Running". **Icon actions** (Useful, Skip, Save) are 36px, grey until hovered, and take Slate Blue and a light fill when pressed.

### Segmented controls
Lane and Settings tabs sit in a bordered pill track with a thumb that slides to the selection. Counts are smaller and dimmer than labels.

### Source filters
30px circles (40px on touch) holding the company icon. The selected one gets a foreground border and 1px ring; clicking it again clears the filter.

### Cards
A source line, title with an 80px 16:9 thumbnail floated right, two-line description, then actions and age. Hover strengthens the border. A read item's title dims; a skipped one collapses to one full-width row.

### Inputs
38px pill on `surface` with a `line-2` border. Text fields inside Settings forms use 8px corners on the page background.

### Navigation
Icon and label rows, 44px tall. The current page gets a raised fill, a border and an accent icon.

### Empty, status and hints
One bordered panel or line in place, in plain words. Errors and warnings take the Muted Rose edge.

## Do's and Don'ts

### Do:
- **Do** take every colour from the CSS variables, so both themes follow.
- **Do** check new work on the laptop width first, then at 375px.
- **Do** keep the 2px foreground focus ring with a 3px offset on anything focusable.
- **Do** put motion inside `prefers-reduced-motion: no-preference` and animate opacity or transform.
- **Do** keep company logos as they are, softened only by the dark-theme filter.

### Don't:
- **Don't** add rainbow glows, gradient sheens or other many-coloured effects.
- **Don't** give a loading state its own block on the page; keep it inside the control that started it.
- **Don't** add a second typeface, a framework or a build step.
- **Don't** add a status line or banner that only repeats what the page already shows.
