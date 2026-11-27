# app/fhir/push.py
import httpx

HAPI_BASE = "http://hapi-fhir:8080/fhir"

async def push_resources(bundle: dict):
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(f"{HAPI_BASE}", json=bundle)
        r.raise_for_status()
        return r.json()
