#!/usr/bin/env python3
"""
Generate the channel's voiceover directly through the ElevenLabs REST API,
instead of the manual "paste each chunk into the ElevenLabs website, listen,
download" loop.

WHAT YOU NEED FIRST:
  1. An ElevenLabs API key from https://elevenlabs.io (Profile -> API Keys).
     Pay-as-you-go or any subscription tier works.
  2. That key available as the ELEVENLABS_API_KEY environment variable.
     Either export it each session:  export ELEVENLABS_API_KEY="..."
     ...or save a file named ".env" in this same folder containing the line
     ELEVENLABS_API_KEY=...  - this script loads it automatically on every
     run (see _load_dotenv() below), so you never have to paste it again.
     That file holds your key in plain text, so keep this folder private.
  3. Jacob's voice is already locked - use voice_id Gfpl8Yo74Is0W6cPUWWT
     (see character-bible.md's "Locked ElevenLabs voice" note). Don't run
     `search` for a normal video - that subcommand exists only for the rare
     case of deliberately re-picking the channel's permanent voice.
  4. This script needs a real internet connection to api.elevenlabs.io - it
     will NOT work from a network-restricted sandbox. Run it on your own
     computer. On Windows, generate_voice.bat in this same folder is a
     drag-and-drop launcher: drag a chunked-script manifest .json onto it
     and it handles the estimate/confirm/generate steps for you.

TWO SUBCOMMANDS:

  search  - find candidate voices and download real audio previews so you
            can actually listen before picking one, instead of guessing
            from a text description. This is still a real audition step -
            see the note below on why that matters.

  generate - convert a chunked script (matching your voiceover recording
             guide's chunk breakdown) into audio files, one per chunk, using
             a voice_id you've already picked.

WHY THE VOICE PICK STAYS A HUMAN DECISION:
Searching and previewing candidates is easily automated; picking Jacob's
permanent voice is not something to automate away - which is exactly why
it's already been done and locked (voice_id Gfpl8Yo74Is0W6cPUWWT, see
character-bible.md). `search` still exists for the rare case of the user
deliberately deciding to re-pick, but that's a real decision to make with
fresh auditions, not something to run as part of producing a normal video.

PRICING (verify current numbers at https://elevenlabs.io/pricing/api before
a big batch): roughly $0.05-$0.10 per 1,000 characters depending on model.
The full ~1,500-word pilot script is about 8,000-9,000 characters, so a
full script run costs well under $1 - cheap enough that --estimate-only is
mostly a sanity check here, not a real budget gate like video generation is.

SEARCH USAGE:
    export ELEVENLABS_API_KEY="..."
    python3 generate_voiceover.py search \
        --query "warm narrator grandfather documentary" \
        --gender male --age middle_aged \
        --out-dir /path/to/audition_previews

    Downloads each candidate's preview_url as an mp3 plus a candidates.json
    with voice_id/name/labels, so you can listen and then pass the winning
    voice_id to `generate`.

GENERATE USAGE:
    Manifest format (JSON), one object per recording chunk:

        [
          {"id": "chunk01", "text": "Full narration text of this chunk..."},
          {"id": "chunk02", "text": "Next chunk's narration text..."}
        ]

    python3 generate_voiceover.py generate chunks.json \
        --voice-id 21m00Tcm4TlvDq8ikWAM \
        --out-dir /path/to/voiceover \
        --stability 0.5 --similarity 0.75 --style 0.2

    Only the narration text goes in the manifest - never the italicized
    voice-direction notes from the recording guide (those are for whoever's
    reading the guide, not text to be spoken - see SKILL.md).
"""
import argparse
import json
import os
import sys
import urllib.request
import urllib.error
import urllib.parse


def _load_dotenv():
    """Load KEY=VALUE lines from a .env file next to this script into os.environ,
    without overwriting anything already set - set ELEVENLABS_API_KEY once in a
    .env file here and every future run just works. Not a real secrets manager,
    just a local convenience file - keep it out of anywhere that syncs/shares this
    folder, since it holds your key in plain text."""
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

API_BASE = "https://api.elevenlabs.io"
DEFAULT_MODEL = "eleven_multilingual_v2"
# Jacob's locked voice (see character-bible.md's "Locked ElevenLabs voice" note) -
# never audition/swap for a new video; this default exists so `generate` just works.
JACOB_VOICE_ID = "Gfpl8Yo74Is0W6cPUWWT"
EST_COST_PER_1000_CHARS = 0.10  # verify at https://elevenlabs.io/pricing/api


def api_key():
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise SystemExit(
            "ELEVENLABS_API_KEY is not set. Get a key from https://elevenlabs.io "
            "(Profile -> API Keys) and run:\n"
            "  export ELEVENLABS_API_KEY=\"...\"\n"
            "before running this script."
        )
    return key


def api_get(path, query=None):
    url = f"{API_BASE}{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, method="GET")
    req.add_header("xi-api-key", api_key())
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"API error {e.code} on GET {path}: {e.read().decode(errors='replace')}")


def api_post_audio(path, body):
    url = f"{API_BASE}{path}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    req.add_header("xi-api-key", api_key())
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        raise SystemExit(f"API error {e.code} on POST {path}: {e.read().decode(errors='replace')}")


def download(url, out_path):
    with urllib.request.urlopen(url, timeout=60) as resp, open(out_path, "wb") as f:
        f.write(resp.read())


def cmd_search(args):
    query = {"page_size": args.limit}
    if args.query:
        query["search"] = args.query
    if args.gender:
        query["gender"] = args.gender
    if args.age:
        query["age"] = args.age
    if args.accent:
        query["accent"] = args.accent

    resp = api_get("/v2/voices", query)
    voices = resp.get("voices", [])
    if not voices:
        print("No candidates found - try loosening the query/filters.")
        return

    os.makedirs(args.out_dir, exist_ok=True)
    candidates = []
    for v in voices:
        entry = {
            "voice_id": v.get("voice_id"),
            "name": v.get("name"),
            "labels": v.get("labels", {}),
        }
        preview_url = v.get("preview_url")
        if preview_url:
            preview_path = os.path.join(args.out_dir, f"{v.get('name', v.get('voice_id'))}.mp3")
            preview_path = preview_path.replace("/", "_")
            try:
                download(preview_url, preview_path)
                entry["preview_file"] = preview_path
                print(f"{v.get('name')}  (voice_id={v.get('voice_id')})  labels={v.get('labels')}  -> {preview_path}")
            except Exception as e:
                print(f"{v.get('name')}: failed to download preview ({e})")
        candidates.append(entry)

    with open(os.path.join(args.out_dir, "candidates.json"), "w") as f:
        json.dump(candidates, f, indent=2)
    print(f"\n{len(candidates)} candidate(s) saved to {args.out_dir}/candidates.json")
    print("Listen to the previews and pick a voice_id before running `generate` -")
    print("whichever one you pick becomes permanent for the whole channel.")


def cmd_generate(args):
    with open(args.manifest) as f:
        chunks = json.load(f)

    if args.id:
        chunks = [c for c in chunks if c["id"] in set(args.id)]

    total_chars = sum(len(c["text"]) for c in chunks)
    est_cost = (total_chars / 1000) * EST_COST_PER_1000_CHARS
    print(f"{len(chunks)} chunk(s), {total_chars} characters total, ~${est_cost:.2f} estimated")

    if args.estimate_only:
        return

    if not args.out_dir:
        raise SystemExit("--out-dir is required unless using --estimate-only")
    os.makedirs(args.out_dir, exist_ok=True)

    voice_settings = {
        "stability": args.stability,
        "similarity_boost": args.similarity,
        "style": args.style,
        "use_speaker_boost": not args.no_speaker_boost,
    }

    for chunk in chunks:
        print(f"[{chunk['id']}] generating ({len(chunk['text'])} chars)...")
        body = {
            "text": chunk["text"],
            "model_id": args.model,
            "voice_settings": voice_settings,
        }
        audio = api_post_audio(f"/v1/text-to-speech/{args.voice_id}", body)
        out_path = os.path.join(args.out_dir, f"{chunk['id']}.mp3")
        with open(out_path, "wb") as f:
            f.write(audio)
        print(f"[{chunk['id']}] saved {out_path}")

    print(f"\nDone. QC every chunk before moving on: correct pronunciation, no artifacts,")
    print("consistent pacing/character across chunks - regenerate just the chunk that's off")
    print("rather than the whole script (see SKILL.md's voiceover section).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("search", help="Find and download preview audio for candidate voices")
    sp.add_argument("--query", default=None, help="Free-text search, e.g. 'warm narrator grandfather documentary'")
    sp.add_argument("--gender", default=None)
    sp.add_argument("--age", default=None, help="e.g. middle_aged, old")
    sp.add_argument("--accent", default=None)
    sp.add_argument("--limit", type=int, default=10)
    sp.add_argument("--out-dir", required=True)
    sp.set_defaults(func=cmd_search)

    gp = sub.add_parser("generate", help="Convert a chunked script manifest to voiceover audio")
    gp.add_argument("manifest", help="Path to the chunked script JSON manifest")
    gp.add_argument("--voice-id", default=JACOB_VOICE_ID, help=f"ElevenLabs voice_id to use (default: Jacob's locked voice, {JACOB_VOICE_ID})")
    gp.add_argument("--out-dir", default=None, help="Directory to save generated audio to")
    gp.add_argument("--id", action="append", default=None, help="Only generate this chunk id; repeat for multiple")
    gp.add_argument("--model", default=DEFAULT_MODEL)
    gp.add_argument("--stability", type=float, default=0.5)
    gp.add_argument("--similarity", type=float, default=0.75)
    gp.add_argument("--style", type=float, default=0.2)
    gp.add_argument("--no-speaker-boost", action="store_true")
    gp.add_argument("--estimate-only", action="store_true", help="Print character count and estimated cost only, no API calls")
    gp.set_defaults(func=cmd_generate)

    args = ap.parse_args()
    if args.cmd == "generate" and not args.estimate_only and not args.voice_id:
        ap.error("--voice-id is required unless using --estimate-only")
    args.func(args)


if __name__ == "__main__":
    main()
