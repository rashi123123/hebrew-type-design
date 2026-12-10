# Evidence-driven corrections

Run these commands in the installed skill or standalone checkout. Use a private commission folder for every project command. The original and accepted master geometry remains in the local revision history.

```sh
python studio.py design-guide PROJECT --glyphs ה --rule HE_LEG_CLEARANCE --style humanist
python studio.py repair-plan PROJECT --weight 400
```

The guide selects Hebrew anatomy, physical regions, bounded interventions, counterexamples and proof words. The plan compiles the current authored master, shapes the words available at this stage and returns located observations. It requires a production master after the two design decisions. A production glyph locked by the designer cannot be edited by repair. A missing plan entry can mean the drawing lacks the required geometry or contexts.

Copy the plan's `source`, `font_hash` and chosen `target_id` into an owner-only JSON input. For a he leg with the drawing's existing local parameter, the transaction has this shape. Supply actual hash strings from the plan.

```json
{
  "weight": 400,
  "search": {
    "source": "SOURCE_DRAWING_HASH",
    "font_hash": "COMPILED_TTF_HASH",
    "target": "TARGET_ID",
    "handle": {"token": "leg_lift"},
    "limit_fu": 96,
    "budget": 8
  }
}
```

Submit it using `repair PROJECT --project ID --branch BRANCH --head HEAD --request ID --input INPUT`. Each successful mutation returns the next head. The search enumerates at most eight positive and negative changes at quarter, half, three-quarter and full range. The author sets the effort and maximum movement. Trials record actual compiled measurements, source scope, adverse changes, constraints and the stop outcome.

| Target | Required drawing or layout | Editable handle |
|---|---|---|
| Detached ה leg | Two contours, a separate left leg below the roof, and two ink intervals on each of three vertical sample lines | Authored overridable scalar named by `{"token":"leg_lift"}` or its project-specific equivalent |
| Repeated tight right bearing | Same physical edge crowds two distinct neighbors in two distinct proof words after shaping | `{}` permits one advance change. A coordinate expression retains its existing dependencies. |
| Exceptional tight pair | Direct numeric kerning pair; a repeated bearing problem has priority | `{}` permits only the existing pair value to change |
| Below/inside/above mark contact | An actual shared ink sample; direction and placement reviewed in context | Existing numeric base attachment, e.g. `{"anchor":"bottom","axis":"y"}` |
| Other covered observations | Case advice for narrow white, distinctions, stem or balance | Manual outline review or a recorded design exception |

The 1.5 px he-leg prompt, −60 fu pair trigger, 8 fu trial gap and 160 fu loose-context check are first-party review heuristics in a 1,000 fu em. The bearing measure uses physical order after shaping. It requires two **different neighbors and words**. When only one exceptional pair remains, the designer may investigate the pair value. If an already open neighbor would become substantially looser, that bearing trial is rejected. Accepted local changes can improve one measurement without resolving its full deficit. The report records that residual.

A sampled contact is cleared by the automatic search only when the named base and mark still exist at their located indices and their resulting ink bounds are disjoint. Tapered joins, intended contacts, final forms and ambiguous letter identities can need a human decision. To retain a deliberate feature, include an `exception` explaining the design intent in the search input. The transaction stores a record and proposes no change. Inconclusive and unsupported cases similarly preserve the current geometry.

## Compare, accept or decline

Open `impact PROJECT`'s `before_after` HTML. The before and after are compiled from the exact two candidate sources at the studied master. Use `impact --include-private` for the trial details. A full family check compares all currently available, complete masters and requested binaries. For an unfinished repertoire its status is `partial_master_only`; every production gate remains in force.

The `apply` input needs the proposal hash, full affected glyph list, the `reviewed_proof` hash returned by `impact`, the actor and explicit positive decision evidence. A partial glyph selection, a different rendered artifact, a stale drawing or an intervening revision invalidates the approval. To decline, use `reject-repair` with the original `proposal`, `reviewed_proof`, `actor` and `reason`. Both operations use normal transaction identifiers, head validation and request replay protection. A pending proposal must be resolved before another search. An expired repair can still be explicitly declined using its exact proposal and proof hashes. If the family compiler fails or a blocker appears at a new location, the result is held for manual review and the source master stays intact. A proposal, an AI review and a decision to apply a drawing edit each leave distribution permissions unchanged.

The before reference hashes the canonical JSON `evidence_document` from `repair-plan` (also `before_document` in the saved search). The candidate reference hashes `candidate_document`. Resolve the JSON Pointer after the hash in the named document to read the exact measurement. Its `font_hash` identifies the associated compiled TTF. The separate HTML hash binds the human decision to its actual before/after page.
