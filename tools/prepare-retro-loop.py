#!/usr/bin/env python3
"""Offline loop mastering for authorized audio; not needed by packaging.

Uses a similar rhythmic/spectral region for the two overlap ends, then rotates
the result so the file boundary is inside continuous, unaltered audio. Requires
ffmpeg, numpy and scipy. Never overwrites an input or modifies user favorites.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy import signal

RATE = 44100
HOP = 441


def decode(path):
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path),
                                   "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"])
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).copy()


def features(x):
    mono = x.mean(axis=1)
    f, _, z = signal.stft(mono, RATE, nperseg=2048, noverlap=2048-HOP)
    power = np.abs(z)**2
    bands = np.geomspace(60, 12000, 25)
    b = np.stack([power[(f>=a)&(f<c)].sum(axis=0) for a,c in zip(bands,bands[1:])])
    log = np.log1p(1e6*b)
    onset = np.maximum(0, np.diff(log, axis=1, prepend=log[:, :1])).mean(axis=0)
    # normalized low-dimensional spectral shape and relative onsets
    shape = log / np.maximum(1e-8, np.linalg.norm(log, axis=0))
    onset = onset / max(1e-8, np.percentile(onset, 95))
    return shape, np.clip(onset, 0, 3)


def master(x):
    if len(x) < 8*RATE:
        raise ValueError("Need at least eight seconds of audio")
    shape, onset = features(x)
    n = len(onset)
    # Avoid the original start/end fades. Compare one-second contexts at each
    # prospective overlap, searching periods in the last ~2/3 of the excerpt.
    span = 100
    overlap = 28  # 280 ms smooth raised-cosine overlap
    left = range(40, min(300, n//4), 2)
    right_max = min(n - 85, int(len(x)/HOP) - 85)
    min_period = max(500, int(n*.58))
    best = None
    for a in left:
        lo = a + min_period
        if lo >= right_max:
            continue
        bs = np.arange(lo, right_max, 2)
        offsets = np.arange(-25, span-25, 4)
        offsets = offsets[(a+offsets)>=0]
        bs = bs[(bs+offsets[-1]) < n]
        if len(bs) == 0:
            continue
        aa = shape[:, a+offsets]
        bb = shape[:, bs[:, None]+offsets]
        score = 1 - np.einsum("ft,fbt->b", aa, bb)/len(offsets)
        score += .22*np.mean(np.abs(onset[a+offsets]-onset[bs[:,None]+offsets]), axis=1)
        # Keep a generous loop, preferring the best matching rhythmic region.
        score += .025*(1-(bs-a)/(right_max-a))
        k = int(np.argmin(score))
        candidate = (float(score[k]), a, int(bs[k]))
        if best is None or candidate < best:
            best = candidate
    if best is None:
        raise ValueError("No matching loop region")
    _, a, b = best
    start, tail, length = a*HOP, b*HOP, overlap*HOP
    # A half-cosine gives zero slope at both blend endpoints. Keep the
    # boundary at a later point of the original contiguous middle region.
    w = (.5-.5*np.cos(np.linspace(0, np.pi, length, dtype=np.float32)))[:,None]
    blend = x[tail:tail+length]*(1-w) + x[start:start+length]*w
    middle = x[start+length:tail]
    y = np.concatenate((blend, middle))
    # Pick a quiet derivative in a 30 ms window well inside contiguous audio.
    center = len(y)//2
    candidates = np.arange(center, min(center+int(.03*RATE), len(y)-2))
    cut = int(candidates[np.argmin(np.max(np.abs(y[candidates]-y[candidates-1]),axis=1))])
    y = np.concatenate((y[cut:], y[:cut]))
    return y, {"start_sample":start,"tail_sample":tail,"overlap_samples":length,
               "rotation_sample":cut,"match_score":round(best[0],6)}


def measures(y):
    delta = np.max(np.abs(y[0]-y[-1]))
    derivative = np.abs(np.diff(y,axis=0))
    window = RATE//20
    rms = lambda z: float(np.sqrt(np.mean(z**2)))
    return {"samples":len(y),"rate":RATE,
            "seam_step":round(float(delta),7),
            "normal_step_p99":round(float(np.percentile(derivative,99)),7),
            "seam_rms_ratio":round(rms(y[:window])/max(1e-9,rms(y[-window:])),5),
            "seam_min_rms":round(min(rms(y[:window]), rms(y[-window:])),7)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    if args.input.resolve()==args.output.resolve() or args.output.exists():
        parser.error("Output must be a new file")
    y, details = master(decode(args.input))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    subprocess.run(["ffmpeg","-v","error","-nostdin","-n","-f","f32le","-ar",str(RATE),
                    "-ac","2","-i","-","-c:a","libvorbis","-b:a","64000","-map_metadata","-1",
                    "-f","ogg",str(args.output)],input=y.astype("<f4").tobytes(),check=True)
    decoded = decode(args.output)
    result = {"source_sha256":hashlib.sha256(args.input.read_bytes()).hexdigest(),
              "sha256":hashlib.sha256(args.output.read_bytes()).hexdigest(),
              "bytes":args.output.stat().st_size,**details,**measures(decoded)}
    print(json.dumps(result,sort_keys=True))


if __name__ == "__main__":
    main()
