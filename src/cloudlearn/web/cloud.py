"""Status and reset of the local AWS emulator (Floci, LocalStack or Moto)."""

from __future__ import annotations

from typing import Any

import httpx

TIMEOUT = httpx.Timeout(4.0)


async def status(endpoint: str) -> dict[str, Any]:
    """Detect which emulator answers at ``endpoint`` and whether it is up."""
    if not endpoint:
        return {"configured": False, "up": False, "endpoint": ""}
    base = endpoint.rstrip("/")
    result: dict[str, Any] = {"configured": True, "up": False, "endpoint": endpoint, "name": None, "version": None}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        try:
            info = await client.get(f"{base}/_localstack/info")
            if info.status_code == 200 and info.headers.get("content-type", "").startswith("application/json"):
                data = info.json()
                result.update(up=True, version=data.get("version"))
                result["name"] = "Floci" if data.get("emulator") == "floci" else "LocalStack"
                health = await client.get(f"{base}/_localstack/health")
                if health.status_code == 200:
                    services = health.json().get("services", {})
                    result["services"] = sorted(k for k, v in services.items() if v in ("running", "available"))
                return result
            moto = await client.get(f"{base}/moto-api/")
            if moto.status_code == 200:
                result.update(up=True, name="Moto")
                return result
            result["error"] = f"unexpected answer (HTTP {info.status_code})"
        except httpx.HTTPError as exc:
            result["error"] = f"not reachable ({exc.__class__.__name__})"
    return result


async def reset(endpoint: str) -> dict[str, Any]:
    """Wipe all emulated resources. Terraform state files in lab workspaces become stale."""
    current = await status(endpoint)
    if not current["up"]:
        return {"ok": False, "message": "The AWS emulator is not reachable."}
    base = endpoint.rstrip("/")
    paths = {
        "Floci": ["/_floci/state/reset", "/_localstack/state/reset"],
        "LocalStack": ["/_localstack/state/reset"],
        "Moto": ["/moto-api/reset"],
    }[current["name"]]
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        for path in paths:
            try:
                response = await client.post(base + path)
            except httpx.HTTPError:
                continue
            if response.status_code < 300:
                return {"ok": True, "message": f"{current['name']} was reset: all emulated resources are gone."}
    return {"ok": False, "message": f"{current['name']} did not accept the reset request."}
