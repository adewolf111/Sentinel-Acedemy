# Standing production rules (read alongside SKILL.md, every video)

Cross-cutting rules the user has locked in for every future Jacob Esh video, on top of the base
`jacob-esh-production` skill. Read this once per video, at Stage 2 (script) and again at Stage 3
(image/video prompts) — the two points where it actually changes what gets written.

## Rule: show, don't tell — every scene's visual must depict the specific thing the script is saying

When the narration explains, names, or describes something concrete (a technique, an object, a
step in a process, a specific claim, a place, a result), the scene covering that line's image or
video prompt must show that specific thing on screen — not a generic mood shot, a loosely-related
establishing shot, or stock "atmosphere" B-roll standing in for it.

**What this changes in the existing pipeline:**

- **Section 6 (Scene-by-Scene Production Plan)** already asks for "narration excerpt covered" and
  "observable action" per scene — this rule makes explicit what those two fields must agree on:
  the observable action has to BE the thing the narration excerpt is talking about, not just
  something happening nearby while that line plays. If a line names a specific object, tool,
  quantity, or step, that specific thing needs to be visibly on screen and legible in the shot —
  not implied, not symbolic.
- **Section 7/8 (image prompts) and Section 9 (video prompts)**: when writing the actual
  generation prompt, work directly from the narration excerpt's specific nouns and actions, not
  from the scene's general topic. "Jacob wraps burlap around the outdoor pump" is a show-don't-tell
  prompt; "Jacob doing autumn chores near the barn" is not, even if it's technically the right
  scene and the right season — it doesn't show the specific thing being described.
- **Scoring test before a prompt ships**: could a viewer mute the video, watch just this shot, and
  correctly guess what the narration is saying at that exact moment? If not, the prompt needs a
  concrete noun/action swapped in from the actual script line, not just a better mood.

**Where this doesn't apply:** pure transition shots, establishing/location-setting shots that
aren't paired with a specific claim, and reflective-close B-roll where the narration has
deliberately pulled back to a broader emotional beat rather than explaining something concrete.
Those stay atmosphere-appropriate — this rule is about scenes tied to the narration *explaining*
something, not every single frame of the video.

**Continuity check stays as-is** — this rule is about which specific thing is shown, the existing
continuity-check line in Section 6 is about whether it's shown consistently with Jacob's locked
character/prop/location bible. Both apply to the same scene at once.

## Other standing rules (documented in full elsewhere, indexed here for one place to check)

- **Lip-sync clips, once placed, are permanent** — see `talking-clips-integration.md`'s "Hard
  rule" section. A HeyGen talking-head clip that's passed QC in a scene must never be reverted to
  plain B-roll by a later fix or re-render.
