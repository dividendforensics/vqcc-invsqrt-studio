"""
Live Playwright Chromium QA + 1080p 30fps Neural TTS Narrated Demo Recorder
for Google Quantum AI VQCC — invsqrt Quantum Circuit Compression Studio.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import edge_tts
from playwright.async_api import async_playwright

LIVE_URL = sys.argv[1] if len(sys.argv) > 1 else "https://dividendforensics.github.io/vqcc-invsqrt-studio/"
ARCHIVE_DIR = Path(r"D:\Hackathons\14_Google_Quantum_AI_VQCC_2027-01")
SHOT_DIR = ARCHIVE_DIR / "screenshots"
VIDEO_DIR = ARCHIVE_DIR / "video"
WORK_DIR = Path(r"D:\tmp\vqcc-video-work")
FFMPEG = r"D:\Tools\ffmpeg\ffmpeg.exe"
FFPROBE = r"D:\Tools\ffmpeg\ffprobe.exe"
VOICE = "en-US-AndrewNeural"

CHAPTERS = [
    (
        "c1_intro",
        "Welcome to VQCC invsqrt Studio, built for Google Quantum AI's one hundred fifty thousand dollar Verifiable Quantum Circuit Compilation challenge on Kaggle.",
        "Ch 1 · VQCC invsqrt Studio Overview",
    ),
    (
        "c2_pipeline",
        "Using official kickmix one point zero, we compress the twenty-two qubit inverse square root oracle from twenty-six thousand four hundred forty-six Toffolis down to two thousand one hundred fifty-nine — a nine point five eight x total qubit times Toffoli compression.",
        "Ch 2 · 9.58x Compression & Compiled Pipeline",
    ),
    (
        "c3_exhaustive",
        "Across all three million one hundred thirty-three thousand four hundred fifty-two valid inputs, our centered Chebyshev Horner circuit achieves zero failures, peaking at zero point nine six zero eight five of the tolerance budget at x equals two million ninety-eight thousand forty-seven.",
        "Ch 3 · Exhaustive 3.13M Domain Audit & Pareto",
    ),
    (
        "c4_oracle",
        "An independent fifty-digit Decimal differential oracle cross-checks the compiled binary dot kmb circuit directly on kickmix Simulator and catches a forty ULP table tamper injection immediately, while working around a real kickmix del lookup address-width quirk.",
        "Ch 4 · 50-Digit Decimal Oracle & Red-Team",
    ),
    (
        "c5_proofs",
        "Finally, six Z3 SMT theorems prove octave normalization, scale invariance, midpoint centering, zero accumulator overflow, clean ancilla restoration, and strict cost compression — packaged with an Apache two point zero repository and ready-to-drop invsqrt dot kmb artifact.",
        "Ch 5 · Z3 6/6 UNSAT Proofs & Kaggle Drop-In",
    ),
]


async def synth_audio():
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    audio_info = []
    for key, text, caption in CHAPTERS:
        mp3_path = WORK_DIR / f"{key}.mp3"
        comm = edge_tts.Communicate(text, VOICE, rate="+2%")
        await comm.save(str(mp3_path))
        probe = subprocess.check_output(
            [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp3_path)],
            text=True,
        ).strip()
        dur = float(probe)
        audio_info.append({"key": key, "mp3": str(mp3_path), "duration": dur, "caption": caption})
        print(f"TTS {key}: {dur:.2f}s")
    return audio_info


async def capture_qa_and_video(audio_info):
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    console_errors = []
    page_errors = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)

        # Pass 1: 1440x900 QA + 4 screenshots
        ctx_qa = await browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page_qa = await ctx_qa.new_page()
        page_qa.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page_qa.on("pageerror", lambda err: page_errors.append(str(err)))

        await page_qa.goto(LIVE_URL, wait_until="load", timeout=60000)
        await page_qa.get_by_text("COMPRESSION").first.wait_for(timeout=15000)
        await page_qa.wait_for_timeout(600)

        overflow = await page_qa.evaluate("document.documentElement.scrollWidth > window.innerWidth")
        print(f"QA_OVERFLOW={overflow}")

        body_t1 = await page_qa.inner_text("body")
        assert "2,159" in body_t1, "Expected 2,159 frontier Toffoli count!"
        assert "0 / 3,133,452" in body_t1, "Expected 0 / 3,133,452 exhaustive audit!"
        await page_qa.screenshot(path=str(SHOT_DIR / "01-compression-and-pipeline.png"))

        # Tab 2: Exhaustive & Pareto
        await page_qa.get_by_role("button", name="2. Exhaustive 3.13M Audit & Pareto").click()
        await page_qa.wait_for_timeout(400)
        await page_qa.evaluate("window.scrollTo(0, 380)")
        await page_qa.wait_for_timeout(300)
        body_t2 = await page_qa.inner_text("body")
        assert "0 / 3,133,452 FAILURES" in body_t2, "Expected exhaustive zero failures badge!"
        await page_qa.screenshot(path=str(SHOT_DIR / "02-exhaustive-audit-and-pareto.png"))

        # Tab 3: Decimal50 Oracle & Red-Team
        await page_qa.get_by_role("button", name="3. Decimal50 Oracle & Red-Team").click()
        await page_qa.wait_for_timeout(350)
        await page_qa.get_by_role("button", name="Inspect Tampered Run").click()
        await page_qa.wait_for_timeout(300)
        await page_qa.evaluate("window.scrollTo(0, 380)")
        await page_qa.wait_for_timeout(300)
        body_t3 = await page_qa.inner_text("body")
        assert "TAMPER DETECTED" in body_t3, "Expected tamper detection badge!"
        await page_qa.screenshot(path=str(SHOT_DIR / "03-decimal50-oracle-redteam.png"))

        # Tab 4: Z3 6/6 Proofs & Kaggle Pack
        await page_qa.get_by_role("button", name="4. Z3 6/6 Proofs & Kaggle Pack").click()
        await page_qa.wait_for_timeout(350)
        await page_qa.evaluate("window.scrollTo(0, 380)")
        await page_qa.wait_for_timeout(300)
        body_t4 = await page_qa.inner_text("body")
        assert "6/6 PROVED (UNSAT)" in body_t4, "Expected Z3 6/6 UNSAT!"
        await page_qa.screenshot(path=str(SHOT_DIR / "04-z3-proofs-and-kaggle-pack.png"))

        await ctx_qa.close()

        # Pass 2: 1920x1080 video recording
        rec_dir = WORK_DIR / "raw_video"
        rec_dir.mkdir(parents=True, exist_ok=True)
        ctx_vid = await browser.new_context(
            viewport={"width": 1920, "height": 1080},
            record_video_dir=str(rec_dir),
            record_video_size={"width": 1920, "height": 1080},
        )
        pv = await ctx_vid.new_page()
        await pv.goto(LIVE_URL, wait_until="load", timeout=60000)
        await pv.get_by_text("COMPRESSION").first.wait_for(timeout=15000)
        await pv.wait_for_timeout(600)

        # Ch 1: Hero & KPIs
        await pv.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        await pv.wait_for_timeout(int(audio_info[0]["duration"] * 1000))

        # Ch 2: Compression table & pipeline
        await pv.evaluate("window.scrollTo({top: 620, behavior: 'smooth'})")
        await pv.wait_for_timeout(4500)
        await pv.evaluate("window.scrollTo({top: 1080, behavior: 'smooth'})")
        await pv.wait_for_timeout(max(1500, int(audio_info[1]["duration"] * 1000) - 4500))

        # Ch 3: Exhaustive audit & Pareto
        await pv.evaluate("window.scrollTo({top: 260, behavior: 'smooth'})")
        await pv.get_by_role("button", name="2. Exhaustive 3.13M Audit & Pareto").click()
        await pv.wait_for_timeout(4000)
        await pv.evaluate("window.scrollTo({top: 620, behavior: 'smooth'})")
        await pv.wait_for_timeout(max(1500, int(audio_info[2]["duration"] * 1000) - 4000))

        # Ch 4: Decimal50 oracle & tamper control
        await pv.get_by_role("button", name="3. Decimal50 Oracle & Red-Team").click()
        await pv.wait_for_timeout(2000)
        await pv.evaluate("window.scrollTo({top: 320, behavior: 'smooth'})")
        await pv.wait_for_timeout(3000)
        await pv.get_by_role("button", name="Inspect Tampered Run").click()
        await pv.wait_for_timeout(max(1500, int(audio_info[3]["duration"] * 1000) - 5000))

        # Ch 5: Z3 proofs & Kaggle drop-in
        await pv.get_by_role("button", name="4. Z3 6/6 Proofs & Kaggle Pack").click()
        await pv.wait_for_timeout(1500)
        await pv.evaluate("window.scrollTo({top: 340, behavior: 'smooth'})")
        await pv.wait_for_timeout(max(1500, int(audio_info[4]["duration"] * 1000) - 5000))
        await pv.evaluate("window.scrollTo({top: 840, behavior: 'smooth'})")
        await pv.wait_for_timeout(3500)

        video_obj = pv.video
        await ctx_vid.close()
        raw_webm = Path(await video_obj.path())
        await browser.close()

    print(f"CONSOLE_ERRORS={len(console_errors)}")
    print(f"PAGE_ERRORS={len(page_errors)}")
    if console_errors:
        print("CONSOLE_ERROR_DETAILS:", console_errors)
    if page_errors:
        print("PAGE_ERROR_DETAILS:", page_errors)
    assert len(console_errors) == 0, f"Console errors detected: {console_errors}"
    assert len(page_errors) == 0, f"Page errors detected: {page_errors}"
    assert not overflow, "Horizontal overflow detected!"
    return raw_webm


def mux_mp4(raw_webm: Path, audio_info):
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    concat_txt = WORK_DIR / "audio_concat.txt"
    concat_txt.write_text("\n".join(f"file '{a['mp3']}'" for a in audio_info), encoding="utf-8")
    narration = WORK_DIR / "narration_full.mp3"
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "libmp3lame", "-q:a", "2", str(narration)], check=True)

    final_mp4 = VIDEO_DIR / "vqcc-invsqrt-studio-demo-narrated.mp4"
    # Build drawtext chapter bar using font-safe ASCII
    filters = ["scale=1920:1080:force_original_aspect_ratio=decrease", "pad=1920:1080:(ow-iw)/2:(oh-ih)/2", "fps=30"]
    t_cur = 0.0
    for a in audio_info:
        dur = a["duration"]
        cap = a["caption"].replace(":", "\\:").replace("'", "")
        filters.append(
            f"drawtext=text='{cap}':fontsize=24:fontcolor=white:box=1:boxcolor=0x080c14cc:boxborderw=10:x=(w-text_w)/2:y=h-58:enable='between(t,{t_cur:.2f},{t_cur+dur:.2f})'"
        )
        t_cur += dur

    vf = ",".join(filters)
    af = "loudnorm=I=-16:TP=-1.5:LRA=11"
    subprocess.run(
        [
            FFMPEG, "-y",
            "-i", str(raw_webm),
            "-i", str(narration),
            "-vf", vf,
            "-af", af,
            "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-shortest", "-movflags", "+faststart",
            str(final_mp4),
        ],
        check=True,
    )
    print(f"FINAL_MP4={final_mp4}")

    probe = subprocess.check_output(
        [FFPROBE, "-v", "error", "-show_entries", "stream=codec_name,width,height,avg_frame_rate", "-show_entries", "format=duration,size", "-of", "json", str(final_mp4)],
        text=True,
    )
    print("FFPROBE:", probe.strip())
    vol = subprocess.run([FFMPEG, "-i", str(final_mp4), "-af", "volumedetect", "-f", "null", "NUL"], capture_output=True, text=True)
    for line in vol.stderr.splitlines():
        if "mean_volume" in line or "max_volume" in line:
            print("VOL:", line.strip())


async def main():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = r"D:\Tools\playwright-browsers"
    audio_info = await synth_audio()
    raw_webm = await capture_qa_and_video(audio_info)
    mux_mp4(raw_webm, audio_info)


if __name__ == "__main__":
    asyncio.run(main())
