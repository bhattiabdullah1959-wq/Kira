"""What the C06 "system" panel shows.

Everything is best-effort and reads from inside the container: a value that
cannot be measured is `None`, never a made-up zero. The dashboard renders `None`
as "—" instead of pretending the GPU is idle.
"""

from __future__ import annotations

import asyncio
import glob
import os
import shutil
import subprocess
from typing import Any

from .clients import Hermes, HomeAssistant, Ollama, wyoming_describe
from .config import Settings
from .store import Store


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def host_metrics() -> dict[str, Any]:
    metrics: dict[str, Any] = {
        "cpu_percent": None,
        "load_1m": None,
        "cpu_count": os.cpu_count(),
        "mem_total_mb": None,
        "mem_available_mb": None,
        "cpu_temp_c": None,
        "uptime_s": None,
    }

    load = _read("/proc/loadavg")
    if load:
        try:
            one = float(load.split()[0])
            metrics["load_1m"] = round(one, 2)
            if metrics["cpu_count"]:
                metrics["cpu_percent"] = round(min(100.0, 100.0 * one / metrics["cpu_count"]), 1)
        except (ValueError, IndexError):
            pass

    meminfo = _read("/proc/meminfo")
    if meminfo:
        values = {}
        for line in meminfo.splitlines():
            key, _, rest = line.partition(":")
            if rest:
                values[key.strip()] = int(rest.strip().split()[0])
        total = values.get("MemTotal")
        available = values.get("MemAvailable")
        if total:
            metrics["mem_total_mb"] = round(total / 1024)
        if available:
            metrics["mem_available_mb"] = round(available / 1024)

    temps = []
    for path in glob.glob("/sys/class/thermal/thermal_zone*/temp"):
        raw = _read(path)
        if raw and raw.isdigit():
            temps.append(int(raw) / 1000.0)
    if temps:
        metrics["cpu_temp_c"] = round(max(temps), 1)

    uptime = _read("/proc/uptime")
    if uptime:
        try:
            metrics["uptime_s"] = int(float(uptime.split()[0]))
        except (ValueError, IndexError):
            pass

    return metrics


def _parse_nvidia_smi(stdout: str) -> dict[str, Any] | None:
    """One CSV line from nvidia-smi: utilization, temp, memory used/total, name."""
    line = (stdout or "").strip().splitlines()[0] if (stdout or "").strip() else ""
    parts = [part.strip() for part in line.split(",")]
    if len(parts) < 5:
        return None
    try:
        busy = int(float(parts[0]))
        temp = float(parts[1])
        used = int(float(parts[2]))
        total = int(float(parts[3]))
    except ValueError:
        return None
    return {"present": True, "busy_percent": busy, "temp_c": round(temp, 1),
            "vram_used_mb": used, "vram_total_mb": total, "name": parts[4] or None}


def _nvidia_metrics() -> dict[str, Any] | None:
    """NVIDIA via nvidia-smi when the container has the driver utilities."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        proc = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total,name",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2.0, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return _parse_nvidia_smi(proc.stdout)


def gpu_metrics() -> dict[str, Any]:
    """NVIDIA via nvidia-smi, else AMD via sysfs. Missing is None, never zero."""
    found = _nvidia_metrics()
    if found is not None:
        return found
    out: dict[str, Any] = {"present": False, "busy_percent": None, "temp_c": None, "vram_used_mb": None,
                           "vram_total_mb": None, "name": None}
    for card in sorted(glob.glob("/sys/class/drm/card[0-9]")):
        busy = _read(f"{card}/device/gpu_busy_percent")
        if busy is None:
            continue
        out["present"] = True
        try:
            out["busy_percent"] = int(busy)
        except ValueError:
            pass
        for hwmon in glob.glob(f"{card}/device/hwmon/hwmon*"):
            temp = _read(f"{hwmon}/temp1_input")
            if temp and temp.lstrip("-").isdigit():
                out["temp_c"] = round(int(temp) / 1000.0, 1)
                break
        used = _read(f"{card}/device/mem_info_vram_used")
        total = _read(f"{card}/device/mem_info_vram_total")
        if used and used.isdigit():
            out["vram_used_mb"] = round(int(used) / 1024 / 1024)
        if total and total.isdigit():
            out["vram_total_mb"] = round(int(total) / 1024 / 1024)
        name = _read(f"{card}/device/product_name")
        if name:
            out["name"] = name
        break
    return out


async def collect(
    settings: Settings,
    ha: HomeAssistant,
    hermes: Hermes,
    ollama: Ollama,
    store: Store,
) -> dict[str, Any]:
    models_task = ollama.loaded_models()
    hermes_task = hermes.healthy()
    ha_task = ha.api_ok()
    ollama_up_task = ollama.up()
    # nvidia-smi is a subprocess (100-500 ms); keep it off the event loop so a
    # status refresh cannot stall an in-flight conversation request.
    gpu_task = asyncio.to_thread(gpu_metrics)
    wyoming_task = asyncio.gather(
        *[wyoming_describe(address) for address in settings.wyoming.values()]
    )
    satellite_task = _satellites(ha)

    models, (hermes_ok, caps), ha_ok, ollama_ok, gpu, wyoming_ok, satellites = await asyncio.gather(
        models_task, hermes_task, ha_task, ollama_up_task, gpu_task, wyoming_task, satellite_task
    )
    # Look services up by name, not by position: KIRA_WYOMING may list them in
    # any order, and indexing put the panel's Whisper/Piper/Wake lights on the
    # wrong services.
    wyoming = {name.lower(): ok for name, ok in zip(settings.wyoming.keys(), wyoming_ok)}

    loaded = [
        {
            "name": m.get("name") or m.get("model"),
            "size_mb": round((m.get("size") or 0) / 1024 / 1024) if m.get("size") else None,
            "vram_mb": round((m.get("size_vram") or 0) / 1024 / 1024) if m.get("size_vram") else None,
            "context": m.get("context_length"),
        }
        for m in models
    ]
    brain_loaded = any(
        str(item["name"] or "").split(":")[0] == settings.brain_model.split(":")[0]
        for item in loaded
    )

    services = {
        "homeassistant": ha_ok,
        "hermes": hermes_ok,
        "ollama": ollama_ok,
        "whisper": wyoming.get("whisper", False),
        "piper": wyoming.get("piper", False),
        "openwakeword": wyoming.get("openwakeword", False),
        "zigbee": await _zigbee(ha, settings),
        "frigate": await _http_up(settings.frigate_url + "/api/version"),
    }

    return {
        "host": host_metrics(),
        "gpu": gpu,
        "ollama": {"models": loaded, "brain_loaded": brain_loaded,
                   "brain_model": settings.brain_model, "vision_model": settings.vision_model},
        "hermes": {"up": hermes_ok, "model": (caps or {}).get("model"),
                   "features": (caps or {}).get("features")},
        "services": services,
        "cameras": settings.cameras,
        "satellites": satellites,
        "brain": {
            "mode": store.get_setting("brain_mode", "local"),
            "remote_endpoint": store.get_setting("brain_remote_endpoint", ""),
        },
        "quiet_hours": settings.quiet_hours,
    }


async def _satellites(ha: HomeAssistant) -> list[dict[str, Any]]:
    try:
        states = await ha.states("assist_satellite")
    except Exception:  # noqa: BLE001 - status must never raise into the endpoint
        return []
    out = []
    for state in states:
        attrs = state.get("attributes") or {}
        out.append({
            "entity_id": state.get("entity_id"),
            "name": attrs.get("friendly_name") or state.get("entity_id"),
            "state": state.get("state"),
            "area": attrs.get("area_id"),
        })
    return out


async def _zigbee(ha: HomeAssistant, settings: Settings) -> bool | None:
    if not settings.zigbee_entity:
        return None  # not configured; the panel shows "—"
    state = await ha.get_state(settings.zigbee_entity)
    if state is None:
        return None
    return state.get("state") not in {"unavailable", "unknown", "off", "disconnected"}


async def _http_up(url: str) -> bool:
    import httpx

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(url)
            return resp.status_code < 500
    except httpx.HTTPError:
        return False

