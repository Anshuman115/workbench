# Interface direction

The dark-only Visual workspace direction was chosen from two reviewed prototypes. A later polish pass applied the `impeccable` and `design-taste` skills (Operate mode, variance 4, motion 3, density 6). This records what was built.

## Scene

One person filing screenshots, prompts and process notes at a desk, usually in the evening. Dark is the deliberate choice for that scene, not a category default, and it is the only mode that ships.

## Palette

Neutral, no blue cast. Two independent tones: the page background and the sidebar, each chosen from four presets in Settings and saved with the library, so the choice follows the account rather than one browser.

- Page: Ink `#0b0b0c`, Charcoal `#141414`, Graphite `#1a1a1a`, Slate `#202020`.
- Sidebar: Void `#050505`, Shadow `#0c0c0c`, Coal `#161616`, Ash `#1e1e1e`.
- Derived surfaces move with the page tone; text, borders and states stay fixed so every combination is legible.
- The accent is near-white, not a hue. Selection reads through a raised fill and a brighter label rather than colour.

## Structure

- My workflow is a diagram of the steps above the chosen prompt. Below 860px of content width the diagram becomes a list, and a prompt opens on its own with a link back. It is read-only: the prompts are changed in Git. The shared rules are their own group below the diagram and open in the same reader.
- Skills is a grouped list. A chosen skill opens on its own in the same reader, with a link back.
- Views with distinct shapes rather than one generic card: Inspirations is a screenshot grid, My workflow is a diagram, Resources is a list of links.
- Sidebar groups: Inspirations, My workflow, Skills, then KEEP (Resources, Prompts, Notes, Tools), then MORE (Inbox, Projects, Archive), with Settings in the footer cluster.
- Inspirations leads with the image. Project assignment is optional, below the upload area. A native dropdown lists persistent projects; creation is available beside it.
- Notes lead with the body; title and project are collapsed below. A new prompt has exactly one field. Tools have their own name/website/usage-note form. Type-specific Add actions never offer a type switch; Quick capture switches the actual fields and retains each type's draft.
- The AI model is set in Settings, never on the server. Test and save asks the model a question first and shows the reason when it fails. A saved key is never shown again.
- A saved item also has Type, tags and status, collapsed below its own fields and open in the Inbox, because a model may have filed it and only the owner can correct that. Inspiration is offered only when the item has an image.
- In the Inbox, tools with a website use the Resources row, so a link sent from a phone opens in one click.

## Resources

Use the same Operate-mode shell and neutral palette. Group links under project headings with one divider per row, a 32px private site icon, a direct title link, readable description and an explicit Edit action. Do not clamp away the useful part of a description on mobile. Native project selection, title/description search, empty/search-error states and load-more retain the existing control language. Double-space opens the type-locked Add link form only outside text entry and dialogs.

## Capture

The extension popup saves as it opens, so one click is the whole action. It shows one status line, the item, then Open and Change. The list of types appears only after Change, or when the item is still in the Inbox and needs a decision. The popup never covers the page with its own script and uses the same neutral tones.

## Notes

Notes carry the document itself. The editor keeps a single text field with a Write and Preview switch, and the preview is rendered on the server so the page never receives unsanitised markup. The preview uses the same panel language as the rest of the dialog: one bordered surface, 68ch measure, 13px prose, 19px first heading. Import lives beside Add note in the Notes header and accepts several files at once.

## Type

- IBM Plex Sans, self-hosted from `/static` in 400 and 600 with `font-display: swap`. No external font request and no CDN dependency.
- Fixed scale: 24 / 19 / 15 / 14 / 13 / 12 / 11px. Prose capped at 68ch.

## Tokens

- Text `#ededed`, muted `#a1a1a1`, disabled `#8a8a8a`, divider `#2b2b2c`.
- Control border per page tone: `#666667` to `#7b7b7c`, held at 3:1 against that tone.
- Primary `#f2f2f2` with `#0c0c0c` label. Selected fill `#2a2a2b`, accent `#f4f4f5`.
- Radius 4 / 6 / 8. Easing `cubic-bezier(0.23, 1, 0.32, 1)`. Z-scale 30 navigation backdrop, 40 sidebar and dialog, 50 toast. Native dialogs use the top layer.

## Contrast

Measured across all four page tones, worst case first: text 13.1:1, muted 5.2:1 on raised, placeholder 5.9:1, primary label 17.5:1, accent on selected 13.1:1, control borders 3.0:1, focus ring 13.7:1. Disabled text keeps 3.9:1 through colour rather than opacity.

## Icons and mark

Lucide, vendored as one inline SVG sprite at a single 1.75 stroke weight. No Unicode glyph stands in for an icon system.

The brand mark is a rounded tile holding three descending bars, read as stages narrowing to a decision. It is the same geometry in the sidebar, the sign-in card and the favicon, generated by `scripts/make_favicons.py` so the SVG and the multi-size ICO cannot drift.

## Behaviour

- Dark only. No theme switch, no light stylesheet, `color-scheme: dark` on every page including sign-in.
- Screenshots first: an inspiration requires an image, never a website link.
- One primary action per screen. Quick capture is secondary so the page action keeps the accent.
- Skeleton on first load; status text reports loading, saving, saved, conflict and failure.
- Native `<dialog>` for editors, Escape and backdrop dismissal, focus shown only with `:focus-visible`.
- One authored moment: dialogs enter at 160ms from `scale(0.985)`. Everything else is state feedback at 120–180ms. Reduced motion removes all of it.
- Touch targets reach 44px below 820px, where the sidebar becomes an overlay and the chip row scrolls sideways.

## Known exceptions

- The sidebar scrolls below roughly 700px of viewport height. At 900px it fits without a scrollbar.
- Thumbnails crop to 4:3 for grid rhythm; the viewer always shows the whole image.