#!/usr/bin/env python3
"""
Generate images and videos directly through the xAI Grok Imagine REST API,
instead of the manual "copy prompt into the Grok Imagine website, wait,
download, re-upload to Claude" loop. This calls https://api.x.ai directly and
downloads the results straight into your workspace.

WHAT YOU NEED FIRST:
  1. An xAI API key from https://console.x.ai (this is separate from a
     consumer Grok/X subscription - it's pay-as-you-go API billing, and you
     add payment/credits there directly).
  2. That key available as the XAI_API_KEY environment variable. Either
     export it each session:  export XAI_API_KEY="xai-..."
     ...or, to never have to do that again, save a file named ".env" in this
     same folder containing the line  XAI_API_KEY=xai-...  - this script
     loads it automatically on every run (see _load_dotenv() below). That
     file holds your key in plain text, so keep this folder somewhere
     private, not in a synced/shared/git location.
  3. A manifest JSON file (see format below) listing what to generate. NOTE:
     this script needs a real internet connection to api.x.ai - it will NOT
     work from a network-restricted sandbox (e.g. a cloud agent workspace
     with an egress allowlist). Run it on your own computer.
  4. On Windows, generate_images.bat in this same folder does steps 2-3 for
     you as a drag-and-drop launcher: drag a manifest .json onto it (or
     double-click and paste the path when asked) and it runs the cost
     estimate, asks for a y/n go-ahead, then generates - no typing commands.

This does NOT replace the review step. Grok Imagine (like every AI
generator) still produces real errors - a stray trademark on a prop, a
warped hand, a missing reference shot - so treat everything this script
downloads the same way you'd treat something a human generated: check it
against character-bible.md's continuity list and "known generation quirks"
section before it goes anywhere near an edit.

PRICING (verify current numbers at https://docs.x.ai/developers/pricing
before a big batch - these move):
  Images: roughly $0.02-$0.08 per image depending on model tier and
          resolution.
  Video:  roughly $0.05-$0.25 PER SECOND depending on model tier and
          resolution - this adds up fast across a full scene list. An
          18-scene video with ~15s of video-clip footage per scene is
          ~270 seconds of generated video, which is real money before you
          even get to ping-pong-loop extension. Estimate the batch cost
          with --estimate-only before spending anything.

Manifest format (JSON), one object per generation job:

    [
      {"id": "ref-portrait", "type": "image",
       "prompt": "A photorealistic cinematic documentary close portrait of Jacob Esh, ...",
       "negative_prompt": "No mustache, no modern clothing, ...",
       "aspect_ratio": "16:9", "resolution": "2k"},

      {"id": "scene01", "type": "video",
       "prompt": "Jacob Esh standing at a farmhouse kitchen counter, ...",
       "negative_prompt": "No face morphing, no beard changes, ...",
       "duration": 8, "aspect_ratio": "16:9", "resolution": "1080p"},

      {"id": "scene04", "type": "video",
       "prompt": "Slow push-in on a mason jar of citrus-steeped vinegar, ...",
       "negative_prompt": "No text, no watermark, ...",
       "duration": 8, "aspect_ratio": "16:9", "resolution": "1080p",
       "image_path": "/path/to/an/existing/reference/image.jpg"}
    ]

The xAI API doesn't document a separate negative-prompt field as of this
writing, so this script folds negative_prompt into the end of the prompt
text as "Avoid: ..." - the same content, just delivered the only way the
API currently accepts it. If xAI adds a dedicated field later, update
build_request() below to use it instead.

Usage:
    export XAI_API_KEY="xai-..."
    python3 generate_assets.py manifest.json --out-dir /path/to/output

    # See estimated cost without spending anything:
    python3 generate_assets.py manifest.json --estimate-only

    # Only run specific jobs by id:
    python3 generate_assets.py manifest.json --out-dir ./out --id scene01 --id scene04
"""
import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.error


def _load_dotenv():
    """Load KEY=VALUE lines from a .env file next to this script into os.environ,
    without overwriting anything already set. This means: set XAI_API_KEY once in
    a .env file here, and every future run just works - no re-exporting it in the
    shell each time. Not a real secrets manager, just a local convenience file -
    keep it out of anywhere that syncs/shares this folder (cloud-synced drives,
    git repos, etc.), since it holds your key in plain text."""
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

API_BASE = "https://api.x.ai/v1"
DEFAULT_IMAGE_MODEL = "grok-imagine-image-2.0"
DEFAULT_VIDEO_MODEL = "grok-imagine-video-1.5"

# Rough per-unit cost estimates for --estimate-only. Verify against
# https://docs.x.ai/developers/pricing before trusting these for a large batch.
EST_IMAGE_COST = 0.06   # per image, mid-tier/2k assumption
EST_VIDEO_COST_PER_SEC = 0.15  # per second, mid-tier/1080p assumption


class JobError(Exception):
    """A single job failed (API error, timed-out poll, download failure). Caught
    per-job in main() so one bad job doesn't lose the results of every other job
    in the batch - important since you've already paid for whatever succeeded."""


def api_key():
    key = os.environ.get("XAI_API_KEY")
    if not key:
        raise SystemExit(
            "XAI_API_KEY is not set. Get a key from https://console.x.ai and run:\n"
            "  export XAI_API_KEY=\"xai-...\"\n"
            "before running this script."
        )
    return key


def api_request(method, path, body=None, timeout=180, max_attempts=3):
    # Image generation is a slow, synchronous call (the server waits for the
    # image to be ready before responding), so a read timeout here doesn't
    # necessarily mean anything went wrong - it can just mean the request was
    # still cooking when the socket gave up. Retrying a plain network/timeout
    # error a couple of times (with a short backoff) survives that instead of
    # losing the whole batch on one slow response. A real API error response
    # (HTTPError - bad request, auth, rate limit, etc.) is NOT retried, since
    # that's a definitive answer from the server, not a dropped connection.
    url = f"{API_BASE}{path}"
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(1, max_attempts + 1):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {api_key()}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            err_body = e.read().decode(errors="replace")
            raise JobError(f"API error {e.code} on {method} {path}: {err_body}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < max_attempts:
                wait = 10 * attempt
                print(f"  ({method} {path} hiccup: {e} - retrying in {wait}s, attempt {attempt}/{max_attempts})")
                time.sleep(wait)
            else:
                raise JobError(f"network error on {method} {path} after {max_attempts} attempts: {e}")


def download(url, out_path, max_attempts=3):
    # Some CDNs 403 requests carrying urllib's default "Python-urllib/x.y"
    # user-agent, treating it as a bot - a real browser-like UA header fixes
    # this without needing any auth on the (already-temporary/scoped) asset URL.
    # Also retries on plain network hiccups/timeouts for the same reason as
    # api_request above - the file has already been paid for, so it's worth
    # a couple of retries before giving up and surfacing the URL for a manual
    # grab.
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    })
    last_err = None
    for attempt in range(1, max_attempts + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp, open(out_path, "wb") as f:
                f.write(resp.read())
            return
        except Exception as e:
            last_err = e
            if attempt < max_attempts:
                wait = 10 * attempt
                print(f"  (download hiccup: {e} - retrying in {wait}s, attempt {attempt}/{max_attempts})")
                time.sleep(wait)
    raise last_err


def build_prompt(job):
    prompt = job["prompt"]
    neg = job.get("negative_prompt")
    if neg:
        prompt = f"{prompt}\n\nAvoid: {neg}"
    return prompt


def generate_image(job, out_dir):
    body = {
        "model": job.get("model", DEFAULT_IMAGE_MODEL),
        "prompt": build_prompt(job),
        "n": job.get("n", 1),
        "aspect_ratio": job.get("aspect_ratio", "16:9"),
        "resolution": job.get("resolution", "2k"),
        "quality": job.get("quality", "medium"),
        "response_format": "url",
    }
    print(f"[{job['id']}] requesting image...")
    resp = api_request("POST", "/images/generations", body)
    paths = []
    for i, item in enumerate(resp.get("data", [])):
        suffix = f"_{i}" if len(resp["data"]) > 1 else ""
        out_path = os.path.join(out_dir, f"{job['id']}{suffix}.jpg")
        try:
            download(item["url"], out_path)
        except Exception as e:
            # The generation itself succeeded (money already spent) - only the
            # download failed. Surface the URL so it can be grabbed manually
            # (in a browser, or re-run) instead of losing this job entirely.
            raise JobError(f"generated but download failed ({e}). URL was: {item['url']}")
        paths.append(out_path)
        print(f"[{job['id']}] saved {out_path}")
    return paths


def generate_video(job, out_dir, poll_interval=5, timeout=900):
    body = {
        "model": job.get("model", DEFAULT_VIDEO_MODEL),
        "prompt": build_prompt(job),
        "duration": job.get("duration", 8),
        "aspect_ratio": job.get("aspect_ratio", "16:9"),
        "resolution": job.get("resolution", "1080p"),
    }
    if job.get("image_path"):
        # Image-to-video: send as base64. Kept simple/inline here rather than
        # a separate upload step, since the API accepts inline image data.
        import base64
        with open(job["image_path"], "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        body["image"] = {"b64_json": b64}

    print(f"[{job['id']}] requesting video generation...")
    resp = api_request("POST", "/videos/generations", body)
    request_id = resp["request_id"]

    start = time.time()
    while True:
        if time.time() - start > timeout:
            raise JobError(f"timed out after {timeout}s waiting on request {request_id}")
        status_resp = api_request("GET", f"/videos/{request_id}")
        status = status_resp.get("status")
        if status == "done":
            video_url = status_resp["video"]["url"]
            out_path = os.path.join(out_dir, f"{job['id']}.mp4")
            try:
                download(video_url, out_path)
            except Exception as e:
                raise JobError(f"generated but download failed ({e}). URL was: {video_url}")
            print(f"[{job['id']}] saved {out_path}")
            return out_path
        elif status == "failed":
            raise JobError(f"generation failed: {status_resp}")
        elif status == "expired":
            raise JobError(f"request expired before completing: {status_resp}")
        else:
            print(f"[{job['id']}] status={status}, waiting {poll_interval}s...")
            time.sleep(poll_interval)


def estimate_cost(jobs):
    total = 0.0
    for job in jobs:
        if job["type"] == "image":
            n = job.get("n", 1)
            total += EST_IMAGE_COST * n
        elif job["type"] == "video":
            total += EST_VIDEO_COST_PER_SEC * job.get("duration", 8)
    return total


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest", help="Path to the generation-jobs manifest JSON")
    ap.add_argument("--out-dir", default=None, help="Directory to save generated assets to (required unless --estimate-only)")
    ap.add_argument("--id", action="append", default=None, help="Only run this job id; repeat for multiple. Default: all jobs.")
    ap.add_argument("--estimate-only", action="store_true", help="Print an estimated cost for the batch and exit without generating anything or requiring an API key")
    ap.add_argument("--force", action="store_true", help="Regenerate even if an output file for this job id already exists (default: skip already-completed jobs, so a re-run after a partial failure doesn't re-pay for work already done)")
    args = ap.parse_args()

    with open(args.manifest) as f:
        jobs = json.load(f)

    if args.id:
        jobs = [j for j in jobs if j["id"] in set(args.id)]

    if args.estimate_only:
        total = estimate_cost(jobs)
        n_images = sum(1 for j in jobs if j["type"] == "image")
        n_videos = sum(1 for j in jobs if j["type"] == "video")
        video_secs = sum(j.get("duration", 8) for j in jobs if j["type"] == "video")
        print(f"{n_images} image job(s), {n_videos} video job(s) totaling ~{video_secs}s of video")
        print(f"Estimated cost: ~${total:.2f} (rough estimate - check https://docs.x.ai/developers/pricing for current rates)")
        return

    if not args.out_dir:
        raise SystemExit("--out-dir is required unless using --estimate-only")
    os.makedirs(args.out_dir, exist_ok=True)

    results = {}
    failures = {}
    for job in jobs:
        jid = job["id"]
        # Match on the exact job id (or id + "_N" for multi-image jobs), not a plain
        # startswith - a startswith check treats job "scene05" as already done the
        # moment "scene05-hands.jpg" exists from an unrelated job, silently skipping
        # scene05's own generation and mislabeling it "succeeded" against the wrong
        # file. Exact-stem matching avoids that collision for any hyphenated id.
        existing = [
            p for p in os.listdir(args.out_dir)
            if (p.endswith(".jpg") or p.endswith(".mp4"))
            and (os.path.splitext(p)[0] == jid or os.path.splitext(p)[0].startswith(jid + "_"))
        ]
        if existing and not args.force:
            print(f"[{jid}] already have {existing} - skipping (use --force to regenerate)")
            results[jid] = existing
            continue
        try:
            if job["type"] == "image":
                results[jid] = generate_image(job, args.out_dir)
            elif job["type"] == "video":
                results[jid] = generate_video(job, args.out_dir)
            else:
                raise ValueError(f"Unknown job type {job['type']!r} for job {jid}")
        except JobError as e:
            print(f"[{jid}] FAILED: {e}")
            failures[jid] = str(e)

    log_path = os.path.join(args.out_dir, "_generation_log.json")
    with open(log_path, "w") as f:
        json.dump({"succeeded": results, "failed": failures}, f, indent=2)

    print(f"\n{len(results)} job(s) succeeded, {len(failures)} failed. Log written to {log_path}")
    if failures:
        print("Failed job ids:", ", ".join(failures))
        print("Re-run the same command to retry just the failed ones - already-completed")
        print("jobs are skipped automatically, so this won't re-pay for those.")
    print("Now review every asset against character-bible.md's continuity list and")
    print("\"known generation quirks\" section before it goes into the edit.")


if __name__ == "__main__":
    main()
