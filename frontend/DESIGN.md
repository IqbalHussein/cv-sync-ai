# CVSyncAI 2.0 design brief

**Subject:** a job seeker (students and early-career people first) checks how well they fit a specific job, sees the proof, and fixes their resume.
**Primary job of the UI:** make the fit *verifiable*. Every claim the app makes points at a line of the person's own resume.

## Concept: the marked-up proof
A resume is a document someone marks up with highlighters and a red pencil. The app treats it the same way.
The resume is shown as a typeset document (serif, real margins), and the job's requirements are the markup:
green highlighter where a requirement is met, yellow where it's partial, a red pencil underline in the margin where it's missing.
**The one bold element:** on the Fit tab, hovering or focusing a requirement sweeps a highlighter across the resume lines it cites
(a ~250 ms left-to-right background-size animation), and the document scrolls them into view. Everything else stays quiet.

## Tokens
| Token | Hex | Use |
|---|---|---|
| `paper` | `#EEF1F5` | App background (cool slate, not cream) |
| `sheet` | `#FFFFFF` | Document surface, panels |
| `ink` | `#172033` | Text |
| `ink-soft` | `#5A6478` | Secondary text |
| `rule` | `#D5DAE3` | Borders, dividers |
| `cobalt` | `#2F4BFF` | Interactive: links, primary buttons, focus ring |
| `met` | bg `#C9F2C7`, text `#1D6B38` | Highlighter green |
| `partial` | bg `#FFE88F`, text `#735600` | Highlighter yellow |
| `gap` | `#D2384B` | Red pencil: underline / margin mark, never a filled block |
| `flag` | bg `#FFF1D6`, border `#E8A33D` | Grounding warnings in Tailor |

Dark mode: paper `#121722`, sheet `#1A2030`, ink `#E6E9F0`, ink-soft `#9AA3B5`, rule `#2C3446`; highlighters at ~35% opacity over sheet with lighter text.

**Type**
- UI: **Instrument Sans** (400/500/600). Sizes 13 / 15 / 18 / 24 / 32, line-height 1.45 for body.
- Document (resume, cover letter, tailored bullets): **Newsreader** (400/500, optical sizes), 16–17 px, line-height 1.6, max ~70ch.
- No all-caps labels, no eyebrow labels above headings, no monospace data labels, no "→" on buttons, no middle-dot meta strings (use separate elements or commas).

**Shape:** radius 6 px on controls, 2 px on the document sheet (it's paper), no shadows except a single soft one under the document sheet. Panels are separated by `rule` borders, not stacks of identical cards.

## Fit score display
Not a big number with a gradient. Show a **requirement strip**: one horizontal bar of segments, one per requirement, width ∝ weight (must = 2, nice = 1),
colored by status (met green, partial yellow, gap = white with red hatch). The score (e.g. "50% fit") sits beside it at 18 px, plus "1 must-have missing" in red if any.
The same strip appears small in the job list rows.

## Layout
```
┌──────────────┬───────────────────────────────────────────────────────┐
│ CVSyncAI     │  Backend Engineer, Platform                           │
│              │  Northwind Labs, Toronto (Hybrid)        [Open post]  │
│ Jobs      12 │  [▇▇▇▇▇░░▇▇▇] 50% fit  1 must-have missing            │
│ Learn next   │  Fit | Tailor | Cover letter                          │
│ My resume    │ ┌────────────────────────┬──────────────────────────┐ │
│              │ │ Requirements           │  ┌ resume sheet ───────┐ │ │
│ ── saved ──  │ │ ● Must-have            │  │ Jordan Lee           │ │ │
│ Backend…  50 │ │   ✓ Strong SQL   L6 L9 │  │ ▓▓ highlighted L6 ▓▓ │ │ │
│ Full-st…  82 │ │   ½ Docker/K8s   L5    │  │ …                    │ │ │
│ Data en…  41 │ │   ✗ AWS                │  │                      │ │ │
│ [+ Add job]  │ │ ○ Nice to have         │  └──────────────────────┘ │ │
└──────────────┴─┴────────────────────────┴──────────────────────────┴─┘
```
- Left-aligned everywhere. Sidebar 248 px; collapses to a top bar + sheet on mobile, and the Fit view stacks (requirements, then document).
- Requirements are grouped Must-have / Nice to have (that grouping is real information). Each row: status mark, requirement text, reason on expand, citation chips (`L6`) that also highlight on hover.
- **Tailor tab:** two columns per bullet: original (struck through lightly in ink-soft when accepted) and rewritten. Accept / Reject per bullet, "Accept all without warnings". Flags render as amber inline marks on the offending span with the message on hover/focus. Export bar at bottom: "Download .docx", "Download PDF".
- **Learn next:** horizontal bars per skill, length = jobs unlocked (solid cobalt) with jobs missing as a lighter extension; resources listed under each skill.
- **Onboarding (no resume yet):** a single sheet-shaped drop zone ("Drop your resume, PDF or text") with a paste-text alternative; then "Add your first job" with three ways: paste a job link, a company's job board link (Greenhouse, Lever, Ashby), or paste the posting text.

## Copy
Plain, specific, sentence case. Buttons say what happens: "Add job", "Check fit", "Tailor my resume", "Download .docx". Empty states direct: "No jobs yet. Paste a job link to check your fit."
Errors say what happened and what to do: "That page needs a login, so we can't read it. Paste the posting text instead."

## Motion
Only the highlighter sweep, plus functional transitions (tab switch, row expand) ≤ 150 ms. Respect `prefers-reduced-motion` (no sweep, instant highlight).
