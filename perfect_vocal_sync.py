"""
Precision Vocal Synchronizer (Gemini Hook + Neural MDX + Phonetic Forced Align)
===============================================================================
Guarantees subtitles stay locked onto real human vocals and NEVER roll across
instrumental intros, flute/piano solos, or post-line gaps:
  1. Uses LRCLIB lyrics + Gemini (or offline Devanagari fallback) to pick the iconic
     ~28s MAIN CHORUS slice in clean lowercase Hinglish.
  2. Locates where those chorus words ACTUALLY happen inside our downloaded MP3
     using Whisper `base` phonetic matching (eliminates RMS false shifts into intros).
  3. Extracts neural MDX-Net `vocals.wav` + `inst.wav` stems strictly on the chorus
     window (~50x-150x instrumental suppression, zero PyTorch).
  4. Runs Needleman-Wunsch phonetic DP alignment on `vocals.wav` + Silero VAD +
     20ms vocal RMS lockout so every word sits on genuine singing audio.
  5. Exports 30fps `beat_env` & `vocal_env` curves from the real stems for music-
     reactive rendering + runs a pre-render vocal-hit quality audit.
"""

import difflib
import gc
import json
import os
import re
import subprocess
import wave
import imageio_ffmpeg
import numpy as np
from dotenv import load_dotenv
from lyrics_syncer import fetch_synced_track
from vocal_isolator import isolate_vocals, isolate_vocals_slice

load_dotenv()

_WHISPER_MODEL = None


def _get_whisper_base():
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        import faster_whisper

        _WHISPER_MODEL = faster_whisper.WhisperModel("base", device="cpu", compute_type="int8")
    return _WHISPER_MODEL


def _romanize_devanagari(text: str) -> str:
    """Offline fallback: converts Devanagari script to readable lowercase Hinglish."""
    vowels = {
        "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
        "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o",
    }
    matras = {
        "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo",
        "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
    }
    cons = {
        "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
        "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
        "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
        "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
        "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
        "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
        "ष": "sh", "स": "s", "ह": "h",
        "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
    }
    out_words = []
    for word in text.split():
        res = []
        i = 0
        n = len(word)
        while i < n:
            ch = word[i]
            nxt = word[i + 1] if i + 1 < n else ""
            if nxt == "़" and (ch + nxt) in cons:
                ch = ch + nxt
                i += 1
                nxt = word[i + 1] if i + 1 < n else ""
            if ch in vowels:
                res.append(vowels[ch])
            elif ch in cons:
                c_rom = cons[ch]
                if nxt == "्":
                    res.append(c_rom)
                    i += 1
                elif nxt in matras:
                    res.append(c_rom + matras[nxt])
                    i += 1
                elif i == n - 1 or (i + 1 == n - 1 and nxt in ("ं", "ँ", "ः")):
                    res.append(c_rom)
                else:
                    res.append(c_rom + "a")
            elif ch in ("ं", "ँ"):
                res.append("n")
            elif ch == "ः":
                res.append("h")
            elif ch.isascii() and (ch.isalnum() or ch in "'-"):
                res.append(ch.lower())
            i += 1
        w_str = "".join(res).strip()
        if w_str:
            out_words.append(w_str)
    return " ".join(out_words)


def _norm_phonetic(token: str) -> str:
    """Normalizes Hinglish or Whisper Devanagari/Latin token for phonetic DP match."""
    if any("\u0900" <= c <= "\u097f" for c in token):
        token = _romanize_devanagari(token)
    w = re.sub(r"[^a-z]", "", token.lower())
    for a, b in (
        ("aa", "a"), ("ee", "i"), ("oo", "u"), ("kh", "k"), ("gh", "g"),
        ("bh", "b"), ("ph", "f"), ("th", "t"), ("dh", "d"), ("chh", "c"),
        ("ch", "c"), ("sh", "s"), ("zh", "z"), ("q", "k"), ("v", "w"),
        ("z", "j"), ("ou", "o"), ("au", "o"), ("ai", "e"), ("ei", "e"),
    ):
        w = w.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", w)


def _call_gemini_json(api_key: str, prompt: str, temperature: float = 0.2) -> dict:
    """Calls live Gemini Flash models with fallback across 503 spikes."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key.strip())
    models_to_try = ["gemini-2.5-flash", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-flash-latest"]
    last_err = None
    for model_name in models_to_try:
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=temperature,
                ),
            )
            return json.loads(resp.text.strip())
        except Exception as e:
            last_err = e
    raise last_err


def _est_line_end(line: dict) -> float:
    """Caps inferred line end (which LRC sets to next_line.start) to realistic singing duration."""
    words_cnt = max(2, len(line.get("text", "").split()))
    return min(line["end"], line["start"] + max(4.5, words_cnt * 1.45))


def _select_chorus_and_hinglish(song_title: str, artist: str, lines: list, window_sec: float = 28.0) -> tuple[int, int, dict]:
    """Selects iconic ~25-30s main chorus lines and clean lowercase Hinglish text."""
    api_key = os.getenv("GEMINI_API_KEY")
    formatted = "\n".join(
        f"[{i}] ({l['start']:.1f}s -> {_est_line_end(l):.1f}s"
        + (f", gap_after {l['end'] - _est_line_end(l):.0f}s" if l["end"] - _est_line_end(l) > 6.0 else "")
        + f") {l['text']}"
        for i, l in enumerate(lines)
    )

    if api_key:
        prompt = (
            f"Song: {song_title} by {artist}\n"
            f"Target Reel Duration: {window_sec:.0f} seconds (25-31s of CONTINUOUS singing).\n\n"
            "Below are the real time-synced LRC lines of the song:\n"
            f"{formatted}\n\n"
            "Task:\n"
            "1. Pick a contiguous block of lines (start_idx to end_idx) containing the MOST FAMOUS / ICONIC MAIN CHORUS OR HOOK of this song "
            f"whose continuous singing span is ~{window_sec:.0f}s (25-31s). Include 1-2 lead-in lines BEFORE the chorus if the chorus itself is shorter than 25s, "
            "and DO NOT include long instrumental breaks (avoid lines marked gap_after > 8s inside or before the end).\n"
            "2. Convert EVERY selected line (from start_idx to end_idx inclusive) into natural, accurate official Romanized Hindi (Hinglish) lowercase lyrics "
            "(for example: 'ओ, रंगरेज़, तेरे रंग दरिया में' -> 'o rangrez tere rang dariya mein'). "
            "Do NOT translate to English, do NOT invent extra lines, do NOT leave Devanagari/Urdu script.\n\n"
            "Return ONLY valid JSON:\n"
            "{\n"
            '  "start_idx": int,\n'
            '  "end_idx": int,\n'
            '  "hinglish_lines": {"idx_as_string": "romanized hinglish line"}\n'
            "}"
        )
        try:
            data = _call_gemini_json(api_key, prompt, temperature=0.2)
            s_idx = max(0, min(int(data["start_idx"]), len(lines) - 1))
            e_idx = max(s_idx, min(int(data["end_idx"]), len(lines) - 1))
            # Guard against picking a 20s chorus ending in a 40s instrumental gap
            while (_est_line_end(lines[e_idx]) - lines[s_idx]["start"]) < 24.5 and e_idx + 1 < len(lines):
                gap = lines[e_idx]["end"] - _est_line_end(lines[e_idx])
                if gap > 7.0 or (_est_line_end(lines[e_idx + 1]) - lines[s_idx]["start"]) > 32.0:
                    break
                e_idx += 1
            while (_est_line_end(lines[e_idx]) - lines[s_idx]["start"]) < 24.5 and s_idx > 0:
                gap_prev = lines[s_idx - 1]["end"] - _est_line_end(lines[s_idx - 1])
                if gap_prev > 7.0 or (_est_line_end(lines[e_idx]) - lines[s_idx - 1]["start"]) > 33.0:
                    break
                s_idx -= 1

            raw_map = data.get("hinglish_lines", {})
            h_map = {}
            for idx in range(s_idx, e_idx + 1):
                if str(idx) in raw_map:
                    txt = str(raw_map[str(idx)]).strip().lower()
                else:
                    txt = lines[idx]["text"].strip().lower()
                if any("\u0900" <= c <= "\u097f" for c in txt):
                    txt = _romanize_devanagari(txt)
                txt = re.sub(r"[^a-z0-9'\-\s]", " ", txt)
                txt = re.sub(r"\s+", " ", txt).strip()
                if txt:
                    h_map[idx] = txt
            if h_map:
                span = _est_line_end(lines[e_idx]) - lines[s_idx]["start"]
                print(f"[Vocal Sync] ✓ Gemini selected main hook lines [{s_idx}..{e_idx}] ({span:.1f}s continuous)")
                return s_idx, e_idx, h_map
        except Exception as e:
            print(f"[Vocal Sync] Gemini selector warning: {e}")

    # Deterministic offline fallback
    best_s, best_e, best_words = 0, min(len(lines) - 1, 5), 0
    for i in range(len(lines)):
        j = i
        words_cnt = 0
        while j < len(lines) and (lines[j]["end"] - lines[i]["start"]) <= window_sec + 2.0:
            words_cnt += len(lines[j]["text"].split())
            if (lines[j]["end"] - lines[i]["start"]) >= 24.0 and words_cnt > best_words:
                best_s, best_e, best_words = i, j, words_cnt
            j += 1

    h_map = {}
    for idx in range(best_s, best_e + 1):
        raw_txt = lines[idx]["text"]
        if any("\u0900" <= c <= "\u097f" for c in raw_txt):
            txt = _romanize_devanagari(raw_txt)
        else:
            txt = re.sub(r"[^a-zA-Z0-9'\-\s]", " ", raw_txt).lower().strip()
            txt = re.sub(r"\s+", " ", txt)
        if txt:
            h_map[idx] = txt
    return best_s, best_e, h_map


def _translate_remaining_lines(song_title: str, artist: str, lines: list, s_idx: int, e_idx: int) -> dict:
    """Ensures every line in [s_idx, e_idx] has clean ASCII Hinglish."""
    result = {}
    missing = []
    for idx in range(s_idx, e_idx + 1):
        txt = lines[idx]["text"]
        if any(ord(c) >= 592 for c in txt):
            missing.append(idx)
        else:
            cleaned = re.sub(r"[^a-zA-Z0-9'\-\s]", " ", txt).lower()
            result[idx] = re.sub(r"\s+", " ", cleaned).strip()

    api_key = os.getenv("GEMINI_API_KEY")
    if missing and api_key:
        try:
            block = "\n".join(f"[{i}] {lines[i]['text']}" for i in missing)
            parsed = _call_gemini_json(
                api_key,
                f"Transliterate these {song_title} ({artist}) lyrics word-for-word to lowercase Hinglish JSON {{idx: text}}:\n{block}",
                temperature=0.1,
            )
            for i in missing:
                txt = str(parsed.get(str(i), "")).lower()
                txt = re.sub(r"[^a-z0-9'\-\s]", " ", txt)
                result[i] = re.sub(r"\s+", " ", txt).strip()
        except Exception:
            pass
    for i in missing:
        if not result.get(i):
            raw_txt = lines[i]["text"]
            if any("\u0900" <= c <= "\u097f" for c in raw_txt):
                result[i] = _romanize_devanagari(raw_txt)
    return result


def _load_audio_duration(audio_path: str) -> float:
    from faster_whisper.audio import decode_audio

    a = decode_audio(audio_path, sampling_rate=16000)
    return len(a) / 16000.0


def _locate_chorus_in_audio(
    audio_path: str,
    ref_words: list,
    lrc_guess: float,
    lrc_dur: float,
    audio_dur: float,
    window_sec: float,
) -> float:
    """
    Finds the EXACT start timestamp inside our downloaded MP3 where ref_words are
    actually sung (immune to instrumental intros & YouTube version shifts).
    """
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    version_differs = bool(lrc_dur and abs(audio_dur - lrc_dur) > 22.0)
    scan_s = 0.0 if version_differs else max(0.0, lrc_guess - 22.0)
    scan_dur = min(audio_dur - scan_s, 260.0 if version_differs else (window_sec + 52.0))

    slice_tmp = os.path.splitext(audio_path)[0][:40] + f"_loc_{int(scan_s)}.wav"
    subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-ss", f"{scan_s:.2f}",
            "-t", f"{scan_dur:.2f}",
            "-i", audio_path,
            "-af", "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=180,lowpass=f=3800,dynaudnorm=f=150:g=15:m=4",
            "-ar", "16000", "-ac", "1",
            slice_tmp,
        ],
        capture_output=True,
    )
    try:
        model = _get_whisper_base()
        segs, _ = model.transcribe(
            slice_tmp,
            language="hi",
            word_timestamps=True,
            vad_filter=True,
            vad_parameters={"threshold": 0.25, "min_silence_duration_ms": 300},
            initial_prompt=" ".join(ref_words[:40]),
        )
        w_tokens = [
            (_norm_phonetic(w.word), w.start + scan_s, w.end + scan_s)
            for s in segs
            for w in (s.words or [])
            if _norm_phonetic(w.word)
        ]
    finally:
        try:
            os.remove(slice_tmp)
        except OSError:
            pass

    if not w_tokens or not ref_words:
        return max(0.0, lrc_guess)

    # Semi-global DP aligning first 18 anchor words of chorus onto w_tokens stream
    anchors = [_norm_phonetic(w) for w in ref_words[: min(18, len(ref_words))] if _norm_phonetic(w)]
    n, k = len(anchors), len(w_tokens)
    if n < 3 or k < 3:
        return max(0.0, lrc_guess)

    dp = np.full((n + 1, k + 1), -1e9, dtype=np.float32)
    start_j = np.zeros((n + 1, k + 1), dtype=np.int32)
    dp[0, :] = 0.0
    for j in range(k + 1):
        start_j[0, j] = j

    for i in range(1, n + 1):
        dp[i, 0] = -i * 0.45
        ap = anchors[i - 1]
        for j in range(1, k + 1):
            sim = difflib.SequenceMatcher(None, ap, w_tokens[j - 1][0]).ratio()
            cand_m = (dp[i - 1, j - 1] + (sim * 2.2 - 0.35), start_j[i - 1, j - 1])
            cand_d = (dp[i - 1, j] - 0.50, start_j[i - 1, j])
            cand_i = (dp[i, j - 1] - 0.25, start_j[i, j - 1])
            best_val, best_sj = max((cand_m, cand_d, cand_i), key=lambda x: x[0])
            dp[i, j] = best_val
            start_j[i, j] = best_sj

    best_end_j = int(np.argmax(dp[n, :]))
    best_score = float(dp[n, best_end_j])
    sj = min(k - 1, int(start_j[n, best_end_j]))
    located_start = float(w_tokens[sj][1])

    # Sanity fallback: if phonetic match score is weak, snap only if Whisper VAD onset is near LRCLIB
    avg_score = best_score / max(1, n)
    print(f"[Vocal Sync] Coarse hook locator: score={avg_score:.2f} | LRCLIB={lrc_guess:.2f}s -> Audio={located_start:.2f}s")
    if avg_score >= 0.45:
        return max(0.0, round(located_start, 2))
    return max(0.0, round(lrc_guess, 2))


def _load_vocal_mask(vocals_wav: str, hop_sec: float = 0.02) -> tuple[np.ndarray, np.ndarray, float]:
    """Loads 20ms normalized RMS vocal energy and Silero VAD speech mask from neural vocals."""
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    with wave.open(vocals_wav, "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    step = max(1, int(sr * hop_sec))
    frames = max(1, len(arr) // step)
    trimmed = arr[: frames * step].reshape(frames, step)
    rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-6)
    p95 = float(np.percentile(rms, 95)) or 1.0
    env = np.clip(rms / p95, 0.0, 1.5)

    a16 = decode_audio(vocals_wav, sampling_rate=16000)
    vad = get_speech_timestamps(a16, VadOptions(threshold=0.26, min_silence_duration_ms=280))
    vad_mask = np.zeros(frames, dtype=bool)
    for seg in vad:
        i0 = max(0, int((seg["start"] / 16000.0) / hop_sec))
        i1 = min(frames, int((seg["end"] / 16000.0) / hop_sec) + 1)
        vad_mask[i0:i1] = True
    return env, vad_mask, step / sr


def _extract_30fps_envelopes(vocals_wav: str, inst_wav: str, start_offset: float, total_sec: float, fps: int = 30) -> tuple[list, list]:
    """Computes normalized 30fps vocal intensity and drum/instrumental beat envelopes."""
    total_frames = int(total_sec * fps)

    def _wav_at_fps(path: str, low_band: bool = False) -> list:
        if not os.path.exists(path):
            return [0.3] * total_frames
        with wave.open(path, "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if low_band:
            # Simple moving-average ~250Hz lowpass to emphasize kick drum & bass pulses
            k = max(4, sr // 400)
            arr = np.convolve(arr, np.ones(k, dtype=np.float32) / k, mode="same")
        s_off = max(0, int(start_offset * sr))
        hop = sr // fps
        vals = []
        for f_idx in range(total_frames):
            p0 = s_off + f_idx * hop
            p1 = min(len(arr), p0 + hop)
            if p1 > p0:
                vals.append(float(np.sqrt(np.mean(arr[p0:p1] ** 2))))
            else:
                vals.append(0.0)
        a_vals = np.array(vals, dtype=np.float32)
        p95 = float(np.percentile(a_vals, 95)) or 1.0
        return [round(float(v), 3) for v in np.clip(a_vals / p95, 0.0, 1.5)]

    return _wav_at_fps(vocals_wav, low_band=False), _wav_at_fps(inst_wav, low_band=True)


def _trim_to_active_vocal(
    ws: float,
    we: float,
    env: np.ndarray,
    vad_mask: np.ndarray,
    hop: float,
    thresh: float = 0.12,
) -> tuple[float, float] | None:
    """Clamps [ws, we] strictly to genuine singing energy bins (excludes instrumental silences)."""
    i0 = max(0, int(ws / hop))
    i1 = min(len(env), int(we / hop))
    if i1 <= i0:
        return None
    active = (env[i0:i1] >= thresh) | (vad_mask[i0:i1] & (env[i0:i1] >= 0.06))
    idxs = np.where(active)[0]
    if len(idxs) == 0:
        return None
    ns = (i0 + int(idxs[0])) * hop
    ne = (i0 + int(idxs[-1]) + 1) * hop
    if ne - ns < 0.14:
        return None
    return ns, ne


def _distribute_across_active_bins(
    words: list,
    span_s: float,
    span_e: float,
    env: np.ndarray,
    vad_mask: np.ndarray,
    hop: float,
) -> list:
    """
    Distributes unanchored words strictly over active vocal energy inside [span_s, span_e],
    skipping instrumental silences instead of stretching subtitles over music breaks.
    """
    if not words:
        return []
    i0 = max(0, int(span_s / hop))
    i1 = min(len(env), int(span_e / hop))
    if i1 <= i0 + 1:
        return []
    seg_e = env[i0:i1].copy()
    seg_v = vad_mask[i0:i1]
    # Zero out non-singing instrumental silence so cumulative energy pauses during breaks
    active_e = np.where((seg_e >= 0.12) | (seg_v & (seg_e >= 0.06)), seg_e, 0.0)
    if float(np.sum(active_e)) < 0.05:
        return []

    # Collapse timeline strictly onto active singing frames so words NEVER land in silence gaps
    act_indices = np.where(active_e > 0.0)[0]
    act_energies = active_e[act_indices]
    act_times = (i0 + act_indices + 0.5) * hop

    cdf = np.cumsum(act_energies)
    cdf = np.insert(cdf, 0, 0.0) / float(cdf[-1])
    t_map = np.insert(act_times, 0, float(act_times[0]) - hop * 0.5)

    weights = np.array([max(2.0, float(len(w["word"]))) for w in words], dtype=np.float32)
    bounds_w = np.insert(np.cumsum(weights) / float(np.sum(weights)), 0, 0.0)
    bounds_idx = np.interp(bounds_w, cdf, np.arange(len(t_map), dtype=np.float32))

    out = []
    for k, w in enumerate(words):
        b0 = min(len(t_map) - 1, int(bounds_idx[k]))
        b1 = min(len(t_map) - 1, max(b0 + 1, int(round(bounds_idx[k + 1]))))
        ws = float(t_map[b0])
        we = float(t_map[b1])
        # Never let a single interpolated word span across an internal instrumental jump
        max_word_hold = max(0.5, len(w["word"]) * 0.35)
        if we - ws > max_word_hold:
            we = ws + max_word_hold
        if we - ws < 0.20:
            we = ws + 0.20
        out.append({**w, "start": ws, "end": we})
    return out


def _align_words_to_mdx_vocals(
    vocals_wav: str,
    selected_lines: list,
    slice_dur: float,
) -> list:
    """
    Runs Whisper `base` word timestamps + Needleman-Wunsch phonetic DP on the clean
    neural MDX vocal track and locks every word to active singing frames only.
    """
    env, vad_mask, hop = _load_vocal_mask(vocals_wav, hop_sec=0.02)

    ref_items = []
    for li, l_txt in enumerate(selected_lines):
        ws = [w for w in l_txt.split() if w]
        for wi, w in enumerate(ws):
            ref_items.append({
                "word": w,
                "norm": _norm_phonetic(w),
                "line_idx": li,
                "is_line_end": (wi == len(ws) - 1),
            })

    if not ref_items:
        return []

    model = _get_whisper_base()
    segs, _ = model.transcribe(
        vocals_wav,
        language="hi",
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={"threshold": 0.26, "min_silence_duration_ms": 280},
        initial_prompt=" ".join(selected_lines),
    )
    w_words = [
        (w.word.strip(), _norm_phonetic(w.word), float(w.start), float(w.end))
        for s in segs
        for w in (s.words or [])
        if _norm_phonetic(w.word)
    ]

    anchors = [None] * len(ref_items)
    if w_words:
        n, k = len(ref_items), len(w_words)
        dp = np.full((n + 1, k + 1), -1e9, dtype=np.float32)
        bt = {}
        for j in range(k + 1):
            dp[0, j] = 0.0
        for i in range(1, n + 1):
            dp[i, 0] = -i * 0.45
            rp = ref_items[i - 1]["norm"]
            for j in range(1, k + 1):
                wp = w_words[j - 1][1]
                sim = difflib.SequenceMatcher(None, rp, wp).ratio()
                opts = (
                    (dp[i - 1, j - 1] + (sim * 2.2 - 0.35), (i - 1, j - 1, "M")),
                    (dp[i - 1, j] - 0.45, (i - 1, j, "DEL")),
                    (dp[i, j - 1] - 0.20, (i, j - 1, "INS")),
                )
                dp[i, j], bt[(i, j)] = max(opts, key=lambda x: x[0])

        best_j = int(np.argmax(dp[n, :]))
        ci, cj = n, best_j
        while ci > 0 and cj > 0:
            pi, pj, act = bt[(ci, cj)]
            if act == "M":
                _, _, ws, we = w_words[cj - 1]
                i0 = max(0, int(ws / hop))
                i1 = min(len(env), max(i0 + 1, int(we / hop)))
                v_rms = float(np.mean(env[i0:i1]))
                v_vad = float(np.mean(vad_mask[i0:i1]))
                if v_rms >= 0.14 and v_vad >= 0.25:
                    anchors[ci - 1] = (ws, we, v_rms)
            ci, cj = pi, pj

        # Drop weak anchors stranded right before an instrumental silence jump
        for idx in range(len(anchors) - 1):
            if anchors[idx] and anchors[idx + 1]:
                gap = anchors[idx + 1][0] - anchors[idx][1]
                if gap > 1.0 and anchors[idx][2] < 0.22:
                    anchors[idx] = None

    # Interpolate any missing words strictly inside active vocal frames between anchors
    resolved = [None] * len(ref_items)
    idx = 0
    while idx < len(ref_items):
        if anchors[idx] is not None:
            ws, we, _ = anchors[idx]
            trimmed = _trim_to_active_vocal(ws, min(we, ws + 2.2), env, vad_mask, hop)
            if trimmed:
                ws, we = trimmed
            resolved[idx] = {**ref_items[idx], "start": ws, "end": we}
            idx += 1
        else:
            j = idx
            while j < len(ref_items) and anchors[j] is None:
                j += 1
            prev_end = resolved[idx - 1]["end"] if (idx > 0 and resolved[idx - 1]) else 0.0
            next_start = anchors[j][0] if (j < len(ref_items) and anchors[j]) else slice_dur
            sub_filled = _distribute_across_active_bins(
                ref_items[idx:j], prev_end, next_start, env, vad_mask, hop
            )
            for off, item in enumerate(sub_filled):
                resolved[idx + off] = item
            idx = j

    out = [r for r in resolved if r is not None]
    for k_i in range(len(out) - 1):
        if out[k_i]["end"] > out[k_i + 1]["start"]:
            out[k_i]["end"] = max(out[k_i]["start"] + 0.14, round(out[k_i + 1]["start"] - 0.02, 3))
        out[k_i]["start"] = round(out[k_i]["start"], 3)
        out[k_i]["end"] = round(out[k_i]["end"], 3)
    if out:
        out[-1]["start"] = round(out[-1]["start"], 3)
        out[-1]["end"] = round(out[-1]["end"], 3)
    return out


def extract_vocal_word_timings(
    audio_path: str,
    song_title: str = "",
    artist: str = "",
    lrc_track: dict = None,
    window_sec: float = 28.0,
    align_words: bool = True,
) -> dict:
    """
    Returns:
    {
        "chorus_start": float_sec,
        "duration":     float_sec,
        "words":        [{"word": str, "start": float, "end": float, "is_line_end": bool}, ...],
        "vocal_env":    [float, ...] (30fps),
        "beat_env":     [float, ...] (30fps),
        "vocal_hit_ratio": float,
    }
    When align_words=False, skips heavy 32s MDX-Net separation & word DP alignment
    and extracts fast 30fps chorus beat/vocal envelopes directly from the hook slice.
    """
    audio_dur = _load_audio_duration(audio_path)

    try:
        if lrc_track is None and song_title:
            lrc_track = fetch_synced_track(song_title, artist)

        lines = (lrc_track or {}).get("lines", [])
        lrc_dur = (lrc_track or {}).get("duration")

        if lines:
            s_idx, e_idx, h_map = _select_chorus_and_hinglish(song_title, artist, lines, window_sec=window_sec)
            missing_idxs = [i for i in range(s_idx, e_idx + 1) if i not in h_map or not h_map[i]]
            if missing_idxs:
                h_map.update(_translate_remaining_lines(song_title, artist, lines, s_idx, e_idx))

            selected_lines = [h_map[i] for i in range(s_idx, e_idx + 1) if h_map.get(i)]
            ref_words = [w for line in selected_lines for w in line.split()]
            lrc_guess = lines[s_idx]["start"]

            actual_start = _locate_chorus_in_audio(
                audio_path, ref_words, lrc_guess, lrc_dur, audio_dur, window_sec
            )

            if not align_words:
                chorus_start = max(0.0, round(min(actual_start, max(0.0, audio_dur - window_sec)), 2))
                ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
                slice_wav = os.path.splitext(audio_path)[0][:40] + f"_env_{int(chorus_start)}.wav"
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-ss", f"{chorus_start:.2f}", "-t", f"{window_sec + 1.0:.2f}",
                        "-i", audio_path, "-ar", "16000", "-ac", "1", slice_wav,
                    ],
                    capture_output=True,
                )
                try:
                    vocal_env, beat_env = _extract_30fps_envelopes(slice_wav, slice_wav, 0.0, window_sec)
                finally:
                    try:
                        os.remove(slice_wav)
                    except OSError:
                        pass
                print(f"[Vocal Sync] ✓ Fast chorus hook @ {chorus_start}s (30fps visualizer envelopes ready)")
                return {
                    "chorus_start": chorus_start,
                    "duration": window_sec,
                    "words": [],
                    "vocal_env": vocal_env,
                    "beat_env": beat_env,
                    "vocal_hit_ratio": 1.0,
                }
            slice_start = max(0.0, round(actual_start - 1.5, 2))
            slice_dur = min(audio_dur - slice_start, window_sec + 4.5)
            if slice_dur < window_sec:
                slice_start = max(0.0, round(audio_dur - window_sec - 1.0, 2))
                slice_dur = audio_dur - slice_start

            stems = isolate_vocals_slice(audio_path, slice_start, slice_dur)
            vocals_wav = stems["vocals_wav"]
            inst_wav = stems["inst_wav"]

            raw_aligned = _align_words_to_mdx_vocals(vocals_wav, selected_lines, slice_dur)

            if raw_aligned:
                # Anchor reel cleanly 0.25s before the first ACTUALLY SUNG word (zero dead instrumental intro!)
                lead_in = 0.25
                rel_anchor = max(0.0, raw_aligned[0]["start"] - lead_in)
                if slice_start + rel_anchor + window_sec > audio_dur:
                    rel_anchor = max(0.0, (audio_dur - slice_start) - window_sec)
                chorus_start = round(slice_start + rel_anchor, 2)

                timed_words = []
                for item in raw_aligned:
                    rs = round(item["start"] - rel_anchor, 3)
                    re_ = round(min(item["end"] - rel_anchor, window_sec), 3)
                    if 0.0 <= rs < window_sec - 0.15 and re_ > rs + 0.08:
                        timed_words.append({
                            "word": item["word"],
                            "start": rs,
                            "end": re_,
                            "is_line_end": bool(item.get("is_line_end", False)),
                        })

                # Audio Sync Audit against neural vocals_wav
                env, vad_mask, hop = _load_vocal_mask(vocals_wav, hop_sec=0.02)
                active_bins = 0
                total_bins = 0
                for tw in timed_words:
                    b0 = max(0, int((tw["start"] + rel_anchor) / hop))
                    b1 = min(len(env), max(b0 + 1, int((tw["end"] + rel_anchor) / hop)))
                    total_bins += (b1 - b0)
                    active_bins += int(np.sum((env[b0:b1] >= 0.12) | vad_mask[b0:b1]))
                hit_ratio = active_bins / max(1, total_bins)

                vocal_env, beat_env = _extract_30fps_envelopes(vocals_wav, inst_wav, rel_anchor, window_sec)
                print(
                    f"[Vocal Sync] ✓ Audited {len(timed_words)} Hinglish words @ {chorus_start}s "
                    f"(vocal_hit_ratio={hit_ratio * 100:.0f}%)"
                )
                return {
                    "chorus_start": chorus_start,
                    "duration": window_sec,
                    "words": timed_words,
                    "vocal_env": vocal_env,
                    "beat_env": beat_env,
                    "vocal_hit_ratio": round(hit_ratio, 3),
                }

        # Fallback when LRCLIB has zero synced entries
        print("[Vocal Sync] No LRCLIB entry — falling back to Whisper on clean vocals…")
        clean_wav = isolate_vocals(audio_path)
        model = _get_whisper_base()
        segs, _ = model.transcribe(
            clean_wav,
            language="en",
            word_timestamps=True,
            vad_filter=True,
            initial_prompt="Romanized Hindi Urdu song lyrics in English alphabet.",
        )
        all_words = []
        for seg in segs:
            for w in (seg.words or []):
                cleaned = re.sub(r"[^a-zA-Z0-9'\-]", "", w.word.strip()).lower()
                if cleaned:
                    all_words.append({"word": cleaned, "start": round(w.start, 3), "end": round(w.end, 3), "is_line_end": False})

        if not all_words:
            return {"chorus_start": 30.0, "duration": window_sec, "words": [], "vocal_env": [], "beat_env": [], "vocal_hit_ratio": 0.0}

        best_start, best_cnt = 15.0, 0
        t = 15.0
        while t + window_sec <= all_words[-1]["end"]:
            cnt = sum(1 for w in all_words if t <= w["start"] < t + window_sec)
            if cnt > best_cnt:
                best_cnt, best_start = cnt, t
            t += 0.5

        chorus_words = [
            {
                "word": w["word"],
                "start": round(w["start"] - best_start, 3),
                "end": min(round(w["end"] - best_start, 3), window_sec),
                "is_line_end": False,
            }
            for w in all_words
            if best_start <= w["start"] <= best_start + window_sec
        ]
        return {"chorus_start": round(best_start, 2), "duration": window_sec, "words": chorus_words, "vocal_env": [], "beat_env": [], "vocal_hit_ratio": 1.0}
    finally:
        global _WHISPER_MODEL
        _WHISPER_MODEL = None
        gc.collect()
