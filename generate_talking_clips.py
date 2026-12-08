#!/usr/bin/env python3
"""
Generate short lip-synced "talking head" video clips of Jacob through the
HeyGen REST API, driven by an EXISTING audio file (e.g. a trimmed segment of
his ElevenLabs voiceover) rather than HeyGen's own text-to-speech voices.
This is the newest piece of the pipeline - added to support direct-to-camera
hook/key-beat shots that cut in alongside the channel's usual Grok Imagine
B-roll, not to replace the B-roll workflow.

WHAT YOU NEED FIRST:
  1. A HeyGen account and API key from https://app.heygen.com (Settings ->
     API). This is separate from xAI/ElevenLabs billing.
  2. That key available as the HEYGEN_API_KEY environment variable. Either
     export it each session:  export HEYGEN_API_KEY="..."
     ...or save a file named ".env" in this same folder containing the line
     HEYGEN_API_KEY=...  - loaded automatically on every run (see
     _load_dotenv() below), same pattern as the other two generation
     scripts in this folder. Keep this folder private - it's a plain-text
     secret.
  3. This script needs a real internet connection to api.heygen.com /
     upload.heygen.com - it will NOT work from a network-restricted sandbox
     (a cloud agent workspace). Run it on your own computer, same as
     generate_assets.py and generate_voiceover.py.
  4. On Windows, generate_talking.bat in this same folder is a drag-and-drop
     launcher matching the other two - drag a manifest .json onto it.

ONE-TIME SETUP - LOCKING JACOB'S TALKING-PHOTO AVATAR:
HeyGen needs a reference photo trained into a reusable "photo avatar" before
it can generate any lip-synced video. Exactly like the ElevenLabs voice_id
in character-bible.md, THIS SHOULD ONLY BE DONE ONCE, using Jacob's existing
locked front-portrait reference (the same photo used for the thumbnail) -
never a fresh/different photo for a later video, or he'll visibly not be the
same person across the channel's talking-head shots. Run:

    python3 generate_talking_clips.py setup-avatar \
        --photo "/path/to/portraits/front_portrait.jpg" \
        --name "jacob-esh-locked"

This uploads the photo, creates+trains a HeyGen photo-avatar group, polls
until training finishes (a few minutes), and saves the resulting group_id
into talking_avatar_lock.json next to this script. Every later `generate`
run auto-loads that file and reuses the same avatar - you should not need
to run setup-avatar again for this channel. If it's ever missing/deleted,
re-run it against the SAME photo file, not a new one.

GENERATING CLIPS:
Manifest format (JSON), one object per talking-head shot:

    [
      {"id": "hook-open", "audio_path": "/path/to/hook_open_trimmed.mp3"},
      {"id": "chimney-reveal", "audio_path": "/path/to/chimney_line_trimmed.mp3"}
    ]

audio_path must be an ALREADY-TRIMMED clip of just the line(s) you want
lip-synced - typically cut from the real voiceover chunk audio at the exact
timestamps for that beat (Claude can do this precisely with ffmpeg in the
cloud workspace during Stage 5, using narration.ass's word-level timing, the
same way chapter timestamps get recomputed against the real edit). Do NOT
feed this script a whole voiceover chunk - HeyGen will lip-sync the entire
file, and a 10-60 second direct-to-camera shot is the realistic ceiling per
the channel's hybrid approach (see SKILL.md's talking-clip integration
notes) - full-video continuous lip sync isn't something any current tool
does in one unbroken take.

    python3 generate_talking_clips.py generate clips_manifest.json \\
        --out-dir /path/to/talking_clips

The output video's audio track is HeyGen's own re-render of your input
audio, not guaranteed byte-identical to the original. DISCARD it and mux
the clip's VIDEO stream only against the original chunk audio at assembly
time (ffmpeg -an on the HeyGen output, same as any other silent B-roll
scene) - the master's audio timeline should always come from the one real
voiceover concat+loudnorm pass, never from a second TTS/HeyGen render, so
picture and the rest of the video's sound never drift apart.

Once generated, treat the output exactly like a Grok Imagine video clip:
drop it into that scene's manifest entry as a normal `"kind": "video"`
source (see build_scenes.py) - if the clip's own duration already matches
the trimmed audio segment's duration, `build_scenes.py` will use it as-is,
grade and all, no ping-pong looping needed since it's already the right
length.

PRICING (verify current numbers at https://developers.heygen.com/docs/pricing
before a real batch - these move and can change tier): audio-driven lip
sync billed per second of OUTPUT, roughly $0.033-$0.067/sec ($2-4/min) as
of this writing - meaningfully pricier than plain B-roll video generation
or TTS, which is exactly why the channel's approach is a handful of short
key-beat clips (SKILL.md's hybrid pattern), not a full-video treatment.
--estimate-only sums each audio file's duration and prints the cost before
spending anything.

A NOTE ON CURRENCY: HeyGen's API surface was verified against
developers.heygen.com and their public OpenAPI spec as of August 2026, but
this is a fast-moving product - if a call in here 404s or the response
shape looks different than expected, that's more likely the API having
moved than a bug in your manifest. Spot-check the current docs before
assuming this script is broken, and definitely run one single test id with
--estimate-only removed before ever pointing this at a full batch.

Either path still needs the same review step as everything else this
channel generates: watch every clip back before it goes anywhere near the
edit - check mouth-sync quality, no warped hands/face artifacts, and that
Jacob still reads as the same person as the rest of the video.
"""
import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.error
import urllib.parse
import mimetypes


def _load_dotenv():
    """Load KEY=VALUE lines from a .env file next to this script into os.environ,
    without overwriting anything already set - same convenience pattern as
    generate_assets.py / generate_voiceover.py. Not a real secrets manager, just
    a local plain-text file - keep this folder private."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

API_BASE = "https://api.heygen.com"
UPLOAD_BASE = "https://upload.heygen.com"
LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "talking_avatar_lock.json")
EST_COST_PER_SEC = 0.05  # mid-point of the $0.033-$0.067/sec range - verify at developers.heygen.com/docs/pricing
POLL_INTERVAL_SEC = 8
POLL_TIMEOUT_SEC = 20 * 60


def api_key():
    key = os.environ.get("HEYGEN_API_KEY")
    if not key:
        raise SystemExit(
            "HEYGEN_API_KEY is not set. Get a key from https://app.heygen.com "
            "(Settings -> API) and run:\n"
            "  export HEYGEN_API_KEY=\"...\"\n"
            "before running this script, or save it into a .env file next to this script."
        )
    return key


def _request(method, url, body=None, extra_headers=None, timeout=60):
    data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("x-api-key", api_key())
    if isinstance(body, (dict, list)):
        req.add_header("Content-Type", "application/json")
    for k, v in (extra_headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"API error {e.code} on {method} {url}: {e.read().decode(errors='replace')}")


def upload_asset(file_path):
    """Uploads to the separate upload.heygen.com host and returns the asset's
    id/url, used both for the reference photo and for audio files."""
    mime, _ = mimetypes.guess_type(file_path)
    mime = mime or "application/octet-stream"
    with open(file_path, "rb") as f:
        data = f.read()
    resp = _request("POST", f"{UPLOAD_BASE}/v1/asset", body=data,
                     extra_headers={"Content-Type": mime}, timeout=180)
    asset = resp.get("data", resp)
    return asset


def cmd_setup_avatar(args):
    if os.path.exists(LOCK_FILE) and not args.force:
        with open(LOCK_FILE) as f:
            existing = json.load(f)
        raise SystemExit(
            f"A talking-avatar lock already exists ({LOCK_FILE}, group_id="
            f"{existing.get('group_id')}, photo={existing.get('photo')}).\n"
            "This should only be set up once per channel, exactly like the ElevenLabs "
            "voice lock - re-running this would risk a visibly different-looking Jacob "
            "across videos. Pass --force only if you're deliberately replacing the "
            "reference (e.g. it was set up wrong the first time)."
        )

    print(f"Uploading reference photo {args.photo} ...")
    photo_asset = upload_asset(args.photo)
    image_key = photo_asset.get("image_key") or photo_asset.get("id") or photo_asset.get("url")

    print("Creating photo avatar group ...")
    group = _request("POST", f"{API_BASE}/v2/photo_avatar/avatar_group/create",
                      body={"name": args.name, "image_key": image_key})
    group_id = (group.get("data") or group).get("id")
    if not group_id:
        raise SystemExit(f"Unexpected response creating avatar group: {group}")

    print(f"Training group {group_id} ...")
    _request("POST", f"{API_BASE}/v2/photo_avatar/train", body={"group_id": group_id})

    print("Polling training status (this typically takes a few minutes) ...")
    deadline = time.time() + POLL_TIMEOUT_SEC
    status = "pending"
    while time.time() < deadline:
        resp = _request("GET", f"{API_BASE}/v2/photo_avatar/train/status/{group_id}")
        status = (resp.get("data") or resp).get("status", "pending")
        print(f"  status: {status}")
        if status == "ready":
            break
        if status == "failed":
            raise SystemExit(f"Training failed: {resp}")
        time.sleep(POLL_INTERVAL_SEC)
    else:
        raise SystemExit("Timed out waiting for avatar training - check HeyGen's dashboard directly.")

    with open(LOCK_FILE, "w") as f:
        json.dump({"group_id": group_id, "name": args.name, "photo": args.photo}, f, indent=2)
    print(f"\nLocked. Saved {LOCK_FILE} - every future `generate` run will reuse group_id={group_id}")
    print("automatically. Do not re-run setup-avatar for this channel unless deliberately")
    print("replacing the reference photo.")


def _locked_group_id():
    if not os.path.exists(LOCK_FILE):
        raise SystemExit(
            f"No talking-avatar lock found at {LOCK_FILE}. Run `setup-avatar` once first "
            "(see this script's docstring) using Jacob's existing locked front-portrait photo."
        )
    with open(LOCK_FILE) as f:
        return json.load(f)["group_id"]


def _probe_duration_sec(path):
    """Best-effort duration probe via ffprobe if available, else None (estimate
    just won't include that file's exact seconds - the real API call still works
    fine without this, it only affects the --estimate-only cost preview)."""
    import subprocess
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15,
        )
        return float(r.stdout.decode().strip())
    except Exception:
        return None


def cmd_generate(args):
    with open(args.manifest) as f:
        clips = json.load(f)
    if args.id:
        clips = [c for c in clips if c["id"] in set(args.id)]

    total_sec = 0.0
    unknown = 0
    for c in clips:
        d = _probe_duration_sec(c["audio_path"])
        if d is None:
            unknown += 1
        else:
            total_sec += d
    est_cost = total_sec * EST_COST_PER_SEC
    print(f"{len(clips)} clip(s), ~{total_sec:.1f}s total audio, ~${est_cost:.2f} estimated"
          + (f" ({unknown} file(s) couldn't be probed - ffprobe not found, cost is a partial estimate)" if unknown else ""))

    if args.estimate_only:
        return

    if not args.out_dir:
        raise SystemExit("--out-dir is required unless using --estimate-only")
    os.makedirs(args.out_dir, exist_ok=True)
    group_id = args.group_id or _locked_group_id()

    for c in clips:
        print(f"[{c['id']}] uploading audio {c['audio_path']} ...")
        audio_asset = upload_asset(c["audio_path"])
        audio_asset_id = audio_asset.get("id") or audio_asset.get("url")

        print(f"[{c['id']}] requesting generation ...")
        body = {
            "video_inputs": [{
                "character": {
                    "type": "talking_photo",
                    "talking_photo_id": group_id,
                },
                "voice": {
                    "type": "audio",
                    "audio_asset_id": audio_asset_id,
                },
            }],
            "dimension": {"width": args.width, "height": args.height},
        }
        resp = _request("POST", f"{API_BASE}/v2/video/generate", body=body)
        video_id = (resp.get("data") or resp).get("video_id")
        if not video_id:
            raise SystemExit(f"[{c['id']}] unexpected response: {resp}")

        print(f"[{c['id']}] polling video_id={video_id} ...")
        deadline = time.time() + POLL_TIMEOUT_SEC
        video_url = None
        while time.time() < deadline:
            status_resp = _request("GET", f"{API_BASE}/v1/video_status.get?video_id={video_id}")
            data = status_resp.get("data") or status_resp
            status = data.get("status")
            print(f"  status: {status}")
            if status == "completed":
                video_url = data.get("video_url")
                break
            if status == "failed":
                raise SystemExit(f"[{c['id']}] generation failed: {data.get('error')}")
            time.sleep(POLL_INTERVAL_SEC)
        if not video_url:
            raise SystemExit(f"[{c['id']}] timed out waiting for HeyGen to finish rendering.")

        out_path = os.path.join(args.out_dir, f"{c['id']}.mp4")
        with urllib.request.urlopen(video_url, timeout=120) as resp_dl, open(out_path, "wb") as f:
            f.write(resp_dl.read())
        print(f"[{c['id']}] saved {out_path}")

    print("\nDone. Watch every clip back before it goes near the edit - mouth-sync quality, no")
    print("warped hands/face, and that Jacob still reads as the same person as the rest of the")
    print("video. video_url expires in 7 days on HeyGen's side, so these local copies are the")
    print("ones that matter from here on.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("setup-avatar", help="ONE-TIME: lock Jacob's HeyGen photo avatar from his existing reference photo")
    sp.add_argument("--photo", required=True, help="Path to Jacob's existing locked front-portrait reference photo")
    sp.add_argument("--name", default="jacob-esh-locked")
    sp.add_argument("--force", action="store_true", help="Overwrite an existing lock - only for deliberately replacing the reference")
    sp.set_defaults(func=cmd_setup_avatar)

    gp = sub.add_parser("generate", help="Generate lip-synced clips from a manifest of {id, audio_path}")
    gp.add_argument("manifest", help="Path to the clips JSON manifest")
    gp.add_argument("--out-dir", default=None)
    gp.add_argument("--id", action="append", default=None, help="Only generate this clip id; repeat for multiple")
    gp.add_argument("--group-id", default=None, help="Override the locked avatar group_id (normally auto-loaded from talking_avatar_lock.json)")
    gp.add_argument("--width", type=int, default=1920)
    gp.add_argument("--height", type=int, default=1080)
    gp.add_argument("--estimate-only", action="store_true", help="Print total audio duration and estimated cost only, no API calls")
    gp.set_defaults(func=cmd_generate)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
