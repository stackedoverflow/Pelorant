# Design

Section 5 of `SPEC.md` holds the exact tokens. This page says how to use them. If a screen could belong to another product after you swap the logo, it is wrong.

## The idea

A navigator sights a known landmark across a pelorus and reads its bearing off a fixed scale. Two or more bearings fix the ship's position. So our screens behave like a good instrument: a still frame, one scale, and one thing that moves.

- **The frame is ink on silver.** Navigation, buttons, selection and focus use ink. Nothing in the frame is blue or gold.
- **Colour is a measurement.** Blue is what is live. Gold is what is being tested. If a mark is coloured, it came from a recorded run.
- **One axis.** On any screen that compares things, every row shares one scale and one zero line. The zero line is the strongest vertical on the page, and other content aligns to it.
- **The sentence comes first.** Each screen opens with a sentence that answers its question. The evidence sits beneath. Numbers support the sentence; they don't replace it.
- **Everything opens.** Every number, dot, bar and passage leads one level down, to the record behind it. The path back is always visible.

## The grid

Rail 224. Page margin 32. Twelve columns, gap 24. Reading text stops at 70 characters. At 1920 the evidence plot grows and the text doesn't.

```
1440
|rail 224 | 32                                                             32|
|Halden   | HR policy                                   [Export] [Promote v13]|
|HR polic | Release 13 against release 12                                     |
|         |                                                                   |
|Domains  | Ready to promote                                    <- 40/650 wide|
|Ask      | Answers improved. No critical group got worse.      <- 16/26      |
|Releases |                                                                   |
|...      |  cols 1-3          cols 4-9                  cols 10-12           |
|         |  group             one shared scale          change     questions  |
|         |  ─────────────────────────│────────────────────────────────────── |
|         |  Unanswerable  Critical   │                                       |
|         |  All questions            │                                       |
|         |                                                                   |
|         |  cols 1-5 What changed    cols 6-8 Hard checks   cols 9-12 Speed  |

390
| HR policy            [menu]|
| Ready to promote           |   verdict 28, not 40
| Answers improved. ...      |
| Unanswerable     Critical  |   each group is two lines:
| ────────●──│───   change   |   name, then plot with its value
| [Promote v13]  stays below |   action bar at the thumb
```

## Where a template would differ

1. **A template opens with four big-number tiles.** We open with a sentence and the plot that justifies it. A number with no interval and no comparison is not evidence.
2. **A template puts every block in a rounded card.** We use the grid, space and one change of tone. Sections are told apart by 48 above and 16 below their heading. Lines appear only on the plot and between table rows.
3. **A template signals status with a coloured pill.** We write what happened, why, and what would change it, with an icon and a word. "Inconclusive" gets the same size and care as "Ready to promote".

## Craft rules

- **Type does the ranking.** Titles use Archivo at width 112. Reading and interface text use 100, dense tables 88. Three sizes per screen region at most. The font file's default weight is 600, so always set the weight.
- **Numbers.** Tabular figures, right-aligned, unit in the header. A real minus sign. Changes in points ("+4.2 pt"), never "%" for a difference between percentages. Always beside their interval or sample size.
- **Marks.** Dot 8, interval line 2, end ticks 6, zero line 1.5 ink, margin line 1 dashed. The live dot is blue and hollow, the candidate gold and filled, so shape tells them apart without colour.
- **Evidence marks sit on `surface` only.** Gold on `sunken` fails contrast in light mode.
- **Rhythm.** Tight inside a group (4 to 8), clear between groups (24 to 32), generous between sections (48 to 64). If spacing looks even everywhere, it is wrong.
- **Density is a choice.** Tables are compact because people compare rows. Text around them is airy because people read it.
- **Hover adds precision, never information.** Anything essential is visible, or one key away.
- **Motion** answers an action. The only planned moment is the verdict landing.
- **Copy** follows SPEC 5.8. No sentence on screen describes the interface itself.

## Going from macro to micro

Domain, release, group, question, trace, passage. Each step keeps the same header position and the same scale where it applies, so moving down feels like turning up a lens rather than changing pages. The breadcrumb names real things: "HR policy / Release 13 / Unanswerable / Can contractors carry over leave?"

The trace is the deepest screen, and it uses the same grammar: stages sit on one time axis, passages move across one rank axis, and the zero line becomes the refusal threshold.

## Before calling a screen done

1. Say in one sentence which question it answers. Blur the screenshot: is that answer still the clearest thing?
2. Check 1440, 1920, 1024 and 390, light, dark and high contrast, with long names, no data, and an error.
3. Use it without a mouse, then with a screen reader's text output.
4. Set it beside the release report. Fix the weakest of the two.
