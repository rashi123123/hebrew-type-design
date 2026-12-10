# Role assignments and evidence

Run `python studio.py review-plan PROJECT` to see the current role assignments, target proof IDs and exact stored HTML hashes. The default output omits proof text and annotations. `--include-private` also returns observations recorded on the current branch. `python studio.py design-guide PROJECT` returns the private, brief-specific words, glyph exercises, sizes and references.

| Role | Input and deliverable |
| --- | --- |
| Creative director | Select comparable words, intended sizes and three construction principles. Keep the original prompt separate from this working brief. |
| Hebrew typographer | Check anatomical landmarks, finals, confusable letters and writing tradition. Identify the glyph, word and size where a distinction fails. |
| Glyph designer | Draw the shared controls. Keep initial geometry, annotated edits and revised proofs. Use local overrides to repair specific forms. |
| Spacing and kerning specialist | Compare word rhythm, pair gaps and the change with kerning disabled. Identify the side bearing or pair to edit. |
| OpenType engineer | Inspect coverage, direction runs, mark anchors, line metrics, named instances and compiled formats. Record the artifact and weight. |
| Visual critic | Open the actual rendered page at the specified size. Record the visible weakness, exact word, glyphs and correction. Inspect the resulting revision. |
| QA engineer | Re-run binary diagnostics, compatibility tools and target-size proofs. Preserve evidence and unresolved findings for the human reviewer. |

## Host execution

The studio is the local data store. The host schedules agents. After the operator authorizes sharing the specific proof with another agent, use the host's actual delegation tool to give the critic a rendered page or permitted raster, target word, sizes and intended reading distance. Include only the permitted material. A proof page embeds recoverable font data. Give the designer the critic's observations after the review. Use separate runs for the critic and designer. Preserve their real execution identifiers. A textual description or a check of the source coordinates alone cannot support a visual review.

When a host has one agent, do the same passes sequentially and record `single_agent`. If visual inspection is unavailable, return the local render to an authorized reviewer. `human` records what that reviewer actually observed. The studio validates the proof and artifact hashes and stores who reported each observation. The host or operator supplies evidence of inspection and identity. The software does not attest to reviewer independence. Creative choices remain the operator's separate `choose` and `approve` decisions.

## Review cycles

| Route | Before presenting | After selection and during production |
| --- | --- | --- |
| Quick | Use the brief’s one or two directions when quick_directions is 1 or 2. The default remains three revised sets of 6–8 controls. Start with one control word at the intended size. | A logo or lettering study can end with the refined control proof. A font build still requires the approved alphabet, support and binary checks. |
| Balanced | In each direction record a critic's observation on an earlier render, correct the outlines, and compare real words across the brief's sizes. | Present the selected refinement for a separate approval. Complete the requested alphabet and support. Review the whole text and the output at each contracted size. |
| Professional | Carry out the Balanced cycle and additionally record a critique on each current corrected render, including the selected refinement. | Present the actual compiled family. Record typographic, spacing, OpenType and QA observations on that build's proof. Complete the artifact-bound compatibility report before metadata handoff. |

Read a sketch with `view PROJECT --direction A --round 1`. Use `--before-after` on a later round. Record an observation with the standard mutation envelope and the `review` command. Copy the exact `proof` and `artifact` from the target in `review-plan`. These identify the immutable rendered HTML even when a compatible archived page has a refreshed display copy.

```json
{
  "role": "critic", "execution": "single_agent", "reviewer": "Local designer",
  "direction": "A", "word": "הדר", "size_px": 18, "glyphs": ["ד", "ר"],
  "severity": "warning",
  "observation": "The right roof on dalet disappears beside resh at the smallest size.",
  "remediation": "Project the dalet roof past its stem and recheck the adjoining space.",
  "render_evidence": "Observed the initial Regular word at 18 px in the local browser.",
  "proof": "<copy current proof ID>", "artifact": "<copy current HTML hash>"
}
```

Replace the example's observations with the actual review. A separate-agent record also requires differing `designer_run` and `reviewer_run` values. Record a blocking defect as `block`, correct it and review the new proof. Other supported levels are `info`, `recommendation` and `warning`. Histories retain earlier reports. Branches keep independent review records.

Run `check-tools` against the current build with `["ots", "freetype", "fontbakery", "webfont"]`. Inspect the artifact-level results with `compatibility`. Professional handoff requires a current, complete report. [Release evidence and local tools](evidence.md)

When a reviewer wants another drawing of one alternative, use `reopen` at direction selection with `mode` set to `revise-directions`, the current `proof`, a `note` and `directions` such as `["B"]`. The original three sets, comments and comparisons are retained. Each requested direction must receive another outline revision before presentation.
