"""powermetrics plist parsing and local energy estimates."""
import datetime as dt
import json
import os
import plistlib
import re
import statistics
from typing import Any

from .metrics import read_rows


def _norm_key(key: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _timestamp_value(value: Any) -> float | None:
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=dt.timezone.utc)
        return value.timestamp()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            text = value.replace("Z", "+00:00")
            return dt.datetime.fromisoformat(text).timestamp()
        except ValueError:
            return None
    return None


def _component_dicts(obj: Any, found: list[dict] | None = None) -> list[dict]:
    if found is None:
        found = []
    if isinstance(obj, dict):
        local = {}
        for key, value in obj.items():
            nk = _norm_key(key)
            num = _number(value)
            if num is None:
                continue
            if nk in ("cpupower", "cpupowermw", "cpu"):
                local["cpu_mw"] = num
            elif nk in ("gpupower", "gpupowermw", "gpu"):
                local["gpu_mw"] = num
            elif nk in ("anepower", "anepowermw", "ane", "neuralenginepower"):
                local["ane_mw"] = num
        if local:
            found.append(local)
        for value in obj.values():
            if isinstance(value, (dict, list)):
                _component_dicts(value, found)
    elif isinstance(obj, list):
        for value in obj:
            _component_dicts(value, found)
    return found


def _extract_sample(obj: Any, index: int) -> dict | None:
    if not isinstance(obj, dict):
        return None
    candidates = _component_dicts(obj)
    if not candidates:
        return None
    powers = {}
    for candidate in candidates:
        for key, value in candidate.items():
            powers.setdefault(key, value)
    cpu = powers.get("cpu_mw")
    gpu = powers.get("gpu_mw")
    ane = powers.get("ane_mw")
    if cpu is None and gpu is None and ane is None:
        return None
    ts = None
    for key in ("timestamp", "time", "date"):
        if key in obj:
            ts = _timestamp_value(obj.get(key))
            if ts is not None:
                break
    if ts is None:
        for key, value in obj.items():
            if "time" in str(key).lower():
                ts = _timestamp_value(value)
                if ts is not None:
                    break
    cpu = cpu or 0.0
    gpu = gpu or 0.0
    ane = ane or 0.0
    return {
        "index": index,
        "timestamp": ts,
        "cpu_mw": cpu,
        "gpu_mw": gpu,
        "ane_mw": ane,
        "total_mw": cpu + gpu + ane,
    }


def _load_plist_documents(path: str) -> list[Any]:
    with open(path, "rb") as f:
        data = f.read()
    try:
        return [plistlib.loads(data)]
    except Exception:
        pass
    docs = []
    if data.lstrip().startswith(b"<?xml"):
        parts = re.split(rb"(?=<\?xml)", data)
        for part in parts:
            part = part.strip()
            if not part:
                continue
            try:
                docs.append(plistlib.loads(part))
            except Exception:
                continue
    if not docs:
        raise ValueError("no valid plist document found")
    return docs


def parse_powermetrics(path: str) -> list[dict]:
    """Parse CPU, GPU and ANE milliwatt samples from one or more plists."""
    docs = _load_plist_documents(path)
    samples = []
    for i, doc in enumerate(docs):
        if isinstance(doc, list):
            for item in doc:
                sample = _extract_sample(item, len(samples))
                if sample:
                    samples.append(sample)
        else:
            sample = _extract_sample(doc, len(samples))
            if sample:
                samples.append(sample)
    if not samples:
        raise ValueError("no CPU, GPU or ANE power samples found")
    if all(s["timestamp"] is None for s in samples):
        start = 0.0
        for s in samples:
            s["timestamp"] = start + s["index"]
            s["timestamp_assumed"] = True
    else:
        first = next((s["timestamp"] for s in samples if s["timestamp"] is not None), 0.0)
        last_seen = first
        for s in samples:
            if s["timestamp"] is None:
                s["timestamp"] = last_seen + 1.0
                s["timestamp_assumed"] = True
            last_seen = s["timestamp"]
    samples.sort(key=lambda s: s["timestamp"])
    return samples


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def analyze_power(samples: list[dict], idle_seconds: float, site_reviews: int) -> dict:
    if not samples:
        raise ValueError("no power samples")
    t0 = samples[0]["timestamp"]
    idle = [s for s in samples if s["timestamp"] - t0 <= idle_seconds]
    active = [s for s in samples if s["timestamp"] - t0 > idle_seconds]
    if not idle:
        idle = samples[:1]
    if not active:
        raise ValueError("idle interval covers every sample; no active benchmark samples remain")
    diffs = [b["timestamp"] - a["timestamp"] for a, b in zip(samples, samples[1:])]
    diffs = [d for d in diffs if d > 0]
    interval = statistics.median(diffs) if diffs else 1.0
    idle_mean = {
        "cpu_mw": _mean([s["cpu_mw"] for s in idle]),
        "gpu_mw": _mean([s["gpu_mw"] for s in idle]),
        "ane_mw": _mean([s["ane_mw"] for s in idle]),
    }
    idle_mean["total_mw"] = sum(v or 0.0 for v in idle_mean.values())
    net_joules = 0.0
    active_component_j = {"cpu_j": 0.0, "gpu_j": 0.0, "ane_j": 0.0}
    for s in active:
        cpu_excess = max(0.0, s["cpu_mw"] - (idle_mean["cpu_mw"] or 0.0))
        gpu_excess = max(0.0, s["gpu_mw"] - (idle_mean["gpu_mw"] or 0.0))
        ane_excess = max(0.0, s["ane_mw"] - (idle_mean["ane_mw"] or 0.0))
        active_component_j["cpu_j"] += cpu_excess * interval / 1000.0
        active_component_j["gpu_j"] += gpu_excess * interval / 1000.0
        active_component_j["ane_j"] += ane_excess * interval / 1000.0
        net_joules += (cpu_excess + gpu_excess + ane_excess) * interval / 1000.0
    first_active = active[0]["timestamp"]
    active_duration = max(interval, active[-1]["timestamp"] - first_active + interval)
    return {
        "sample_count": len(samples),
        "idle_sample_count": len(idle),
        "active_sample_count": len(active),
        "sample_interval_s": interval,
        "idle_seconds_input": idle_seconds,
        "idle_mean_mw": idle_mean,
        "active_duration_s": active_duration,
        "net_local_energy_j": net_joules,
        "net_local_energy_by_component_j": active_component_j,
        "site_reviews_count": site_reviews,
        "joules_per_site": net_joules / site_reviews if site_reviews else None,
        "remote_model_energy": "unknown",
        "scope": "local steps only; remote model energy is unknown",
        "assumptions": [
            "the first idle_seconds of the capture are the idle baseline",
            "each powermetrics sample represents the median observed sampling interval",
            "negative excess power per component is clamped to zero",
            "the capture must be aligned with local benchmark work; the parser cannot separate local computation from waiting on remote calls",
        ],
    }


def write_power(run_dir: str, plist_path: str, idle_seconds: float) -> dict:
    rows = read_rows(run_dir)
    samples = parse_powermetrics(plist_path)
    result = analyze_power(samples, idle_seconds, len(rows))
    result["plist"] = os.path.abspath(plist_path)
    result["run_dir"] = os.path.abspath(run_dir)
    with open(os.path.join(run_dir, "power.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    return result
