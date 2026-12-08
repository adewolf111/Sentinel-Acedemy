# Talking-head lip-sync clips — integration notes

How the HeyGen-based talking clip capability fits into the existing Jacob Esh production
pipeline. Read this once before the next video.

## What this is (and isn't)

A hybrid addition, not a format overhaul: the channel keeps its current narration-over-B-roll
documentary style for most of each video. A handful of short (10-60s) direct-to-camera moments —
the cold open, and 2-4 key story beats — get replaced with a real lip-synced shot of Jacob
talking, generated from his locked HeyGen photo avatar plus a trimmed piece of his actual
ElevenLabs voiceover. No current AI tool does a full unbroken 10+ minute lip-synced take, so this
is deliberately scoped to short cut-in moments rather than a whole-video talking head.

## One-time setup — DONE (2026-08-21)

Jacob's photo avatar is trained and locked in HeyGen. Treat this exactly like the ElevenLabs
voice_id lock in `character-bible.md` — never re-audition or retrain against a different photo,
or Jacob will visibly not match himself across the channel's talking-head shots.

- **Avatar name:** `jacob-esh-locked`
- **Avatar ID:** `9f18db68c16e4dc29a7156306293faf4` (same value as the group ID — one look)
- **Source photo:** `portraits/image (10).jpg` — the same locked reference used for thumbnails
- **Details saved to:** `talking_avatar_lock.json` in this folder

## The integration is now via HeyGen's native MCP tools, not the old custom script

Earlier drafts of this workflow used a custom `generate_talking_clips.py` script calling
HeyGen's REST API directly, from before HeyGen's official MCP connector was available in this
environment. That connector is now live and is the correct path — its tool schemas are the real,
current ones (the custom script's were reverse-engineered from public docs and guessed in a
couple of spots). **Don't set up a `HEYGEN_API_KEY`/`.env` file for the old script** — it's no
longer needed for this workflow. The relevant MCP tool is `create_video_from_avatar`, which
takes the locked `avatar_id` above plus either a script+voice or an existing audio file — for
this channel, always the audio-file path (see below), never the script+voice path, since the
clip's audio must come from Jacob's real recorded voiceover, not a fresh TTS take.

## Where this fits in a normal production run

- **Stage 2 (script)**: when writing a new video's script, flag which 1-4 short lines/beats are
  candidates for the talking treatment — usually the hook and the "big reveal" or emotional-turn
  moments, the same beats already called out in the retention/beat-sheet sections.
- **Stage 4 (voiceover)**: unchanged — record the full script as normal.
- **Between Stage 4 and 5**: for each flagged beat, cut an exact audio segment out of the real
  recorded voiceover chunk (using `narration.ass`'s word-level timing, the same source of truth
  used to recompute chapter timestamps) via a plain `ffmpeg -ss <start> -to <end> -i chunkNN.mp3
  clip.mp3` in the cloud workspace. Feed that trimmed audio file to HeyGen's
  `create_video_from_avatar` tool (avatar_id above, `audioUrl`/`audioAssetId` — never the
  `script`+`voiceId` fields, and never a whole chunk file or a fresh separate TTS take) — the
  master's audio track must stay the one single voiceover concat+loudnorm pass. The HeyGen clip's
  own audio output gets discarded at assembly time (`-an`); only its video stream is used, muxed
  against the original chunk audio exactly like every other scene.
- **Stage 5 (video assembly)**: once a clip is generated and reviewed, it drops into that scene's
  entry in the normal scene manifest as a plain `"kind": "video"` source — no changes needed to
  `build_scenes.py`, `finalize_video.py`, or the audio pipeline. If the clip's duration already
  matches the trimmed audio segment (it should, since HeyGen syncs to the audio's length), it's
  used as-is; the channel's standard color grade still applies automatically like any other scene.
- **QC**: same bar as everything else this channel generates — watch every clip back before it
  goes near the edit. Check mouth-sync quality specifically (the new failure mode this step
  introduces), plus the usual checks (no warped hands/face, matches the rest of the video's
  continuity).

## Hard rule: once a lip-sync clip is in, it stays in the final master

Once a scene has been upgraded to a HeyGen talking-head clip and passed QC, that clip is the
scene's source of truth for every later step, permanently — never swap it back to plain B-roll,
and never let a later fix silently drop it. This matters because this channel has already needed
mid-pipeline patches (e.g. the subtitle/graphics-collision fix on the Nov-prep video), and those
patches must not regress a lip-sync scene back to its pre-lip-sync version:

- **Mark it in the manifest.** Give the scene's entry an explicit `"lipsync": true` flag (plus
  `"heygen_video_id"`) alongside the normal `"kind": "video"` source, so any script touching the
  manifest later can tell this scene is no longer a plain B-roll slot.
- **Partial re-renders must build from the concat base, not from original per-scene assets.**
  The safe pattern already used on this channel — re-run graphics/subtitle burn-in against the
  already-assembled `_concat_base.mp4` instead of re-rendering all scenes — is correct precisely
  *because* the concat base was built from the manifest and already has the lip-sync clip baked
  in. Never "fix" a scene by re-pulling from the original Grok B-roll asset for a scene that's
  flagged `lipsync: true`.
- **A continuity/QC fix on a lip-sync scene means regenerating the lip-sync clip, not replacing
  it with B-roll.** If Stage 3 continuity review flags a problem on a scene that's already a
  talking-head shot, the fix is a new `create_video_from_avatar` call (same locked avatar_id,
  same trimmed audio) — not falling back to a non-talking-head version, since the script/beat
  sheet was written assuming that beat is a direct-to-camera moment.
- **Final QC checklist addition:** before delivering the master, confirm every beat flagged for
  the talking treatment back in Stage 2 is actually present as the lip-sync clip in the delivered
  video — not a leftover placeholder or the original B-roll.

## Cost

Roughly $2-4 per minute of OUTPUT (verify current numbers at
developers.heygen.com/docs/pricing) — meaningfully pricier per-second than the Grok Imagine
B-roll or ElevenLabs voiceover this channel already uses. For 4 short beats averaging ~20 seconds
each (about 80 seconds of lip-synced output per video), that's roughly $3-5 per video at current
rates. The account has 52 premium credits remaining as of 2026-08-21 (resets 2026-09-05) — check
`get_current_user` before a real batch, since a short clip or two per video is cheap but it's
still worth confirming credits are there before generating.
