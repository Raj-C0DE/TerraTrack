from __future__ import annotations

import argparse
import asyncio
import random
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

import httpx


@dataclass
class SimDevice:
    device_id: str
    api_key: str


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Send marked simulated TerraTrack events")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--registration-token", required=True)
    parser.add_argument("--devices", type=int, default=3)
    parser.add_argument("--events", type=int, default=20)
    parser.add_argument("--failure-rate", type=float, default=0.10)
    parser.add_argument("--invalid-gps-rate", type=float, default=0.05)
    parser.add_argument("--repeat-rate", type=float, default=0.25)
    parser.add_argument("--seed", type=int, default=None)
    return parser.parse_args()


async def register(client: httpx.AsyncClient, base: str, registration_token: str, device_id: str) -> SimDevice:
    response = await client.post(
        f"{base}/api/v1/devices/register",
        headers={"X-Registration-Token": registration_token},
        json={"device_id": device_id, "firmware_version": "sim-1.0.0", "is_simulated": True},
    )
    response.raise_for_status()
    body = response.json()
    return SimDevice(device_id=device_id, api_key=body["api_key"])


async def send_event(
    client: httpx.AsyncClient,
    base: str,
    device: SimDevice,
    latitude: float,
    longitude: float,
    vibration: float,
    invalid_gps: bool,
) -> bool:
    if invalid_gps:
        latitude, longitude = 91.0, 181.0
    payload = {
        "event_id": f"sim-{device.device_id}-{uuid4().hex}",
        "device_id": device.device_id,
        "latitude": latitude,
        "longitude": longitude,
        "acceleration_x": round(random.uniform(-2, 2), 3),
        "acceleration_y": round(random.uniform(-2, 2), 3),
        "acceleration_z": round(9.80665 + random.uniform(-1, 1), 3),
        "gyroscope_x": round(random.uniform(-10, 10), 3),
        "gyroscope_y": round(random.uniform(-10, 10), 3),
        "gyroscope_z": round(random.uniform(-10, 10), 3),
        "vibration_magnitude": round(vibration, 3),
        "event_type": "possible_pothole",
        "gps_accuracy": round(random.uniform(3, 18), 2),
        "timestamp": datetime.now(UTC).isoformat(),
        "firmware_version": "sim-1.0.0",
    }
    response = await client.post(
        f"{base}/api/v1/events",
        headers={"X-Device-Api-Key": device.api_key},
        json=payload,
    )
    return response.is_success


async def run() -> None:
    options = args()
    if options.seed is not None:
        random.seed(options.seed)
    base = options.api.rstrip("/")
    async with httpx.AsyncClient(timeout=15) as client:
        devices = [
            await register(client, base, options.registration_token, f"SIM_DEVICE_{index:03d}")
            for index in range(1, options.devices + 1)
        ]
        # These are explicitly simulated coordinates in a staging run. The
        # same shared locations let clustering and unique-device counts exercise.
        shared_locations = [(12.9716, 77.5946), (12.9352, 77.6245), (12.9987, 77.5921)]
        last_location = shared_locations[0]
        successes = 0
        failures = 0
        for index in range(options.events):
            device = devices[index % len(devices)]
            if random.random() < options.failure_rate:
                failures += 1
                continue
            if random.random() < options.repeat_rate:
                latitude, longitude = last_location
            else:
                latitude, longitude = random.choice(shared_locations)
                latitude += random.uniform(-0.00015, 0.00015)
                longitude += random.uniform(-0.00015, 0.00015)
                last_location = (latitude, longitude)
            vibration = random.choice([1.4, 2.1, 3.2, 5.4, 7.8, 10.5, 14.0])
            accepted = await send_event(
                client,
                base,
                device,
                latitude,
                longitude,
                vibration,
                random.random() < options.invalid_gps_rate,
            )
            successes += int(accepted)
            failures += int(not accepted)
            await asyncio.sleep(0.05)
        print(f"simulated devices={len(devices)} accepted={successes} failed_or_skipped={failures}")


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        sys.exit(130)
