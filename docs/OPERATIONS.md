# TerraTrack operations and acceptance checks

## Device enrollment

1. Open the deployed dashboard and sign in as the administrator.
2. Go to **Admin settings → Register device**.
3. Enter the device ID and firmware version.
4. Copy the one-time API key into `DEVICE_API_KEY` in the sketch. Never put it in a frontend build or commit it.
5. Set the deployed HTTPS origin and the SIM APN, upload, and watch the serial output.

## API authentication

- Device routes use `X-Device-Api-Key`; each device has a separate Argon2 hash in PostgreSQL.
- `POST /api/v1/devices/register` is protected by the separate `X-Registration-Token` and is intended for controlled enrollment.
- Dashboard routes use an administrator JWT. The WebSocket uses the short-lived dashboard token as `?token=` because browser WebSocket clients cannot set arbitrary headers.
- PostgreSQL credentials never appear in the device sketch or browser.

## Verification checklist

The following are the checks to run after deployment. A check is only complete when its observed output is recorded in the release ticket:

- [ ] `GET /health` returns HTTP 200.
- [ ] `GET /ready` returns HTTP 200 and database `ok`.
- [ ] Swagger loads at `/docs`.
- [ ] Admin login returns a JWT and protected analytics reject an absent JWT.
- [ ] A registered device receives a one-time key; a wrong key returns 401.
- [ ] A valid event returns `accepted=true`; replaying the same `event_id` returns `duplicate=true`.
- [ ] Invalid coordinates are rejected with 422 before database insertion.
- [ ] Nearby possible-pothole events create/update one PostGIS cluster; unique device count is distinct by `device_id`.
- [ ] A WebSocket client receives an event after ingestion.
- [ ] The scheduler generates the completed daily period at the configured Asia/Kolkata time.
- [ ] Authenticated PDF and CSV downloads contain the report's actual totals and hotspots.
- [ ] Restart the application and verify `/ready`, migrations, stored events, and report files remain available.
- [ ] Power off the development laptop; access the cloud URL from another network to verify laptop independence.
- [ ] Complete the physical sequence only with a real SIM7600G-H board, GNSS antenna, MPU6050, and road test. Do not mark it complete based on simulator traffic.

## Simulator-only checks

Run the simulator against a staging database with an explicit `is_simulated` registration. It exercises multi-device clustering, repeated events, invalid GPS, and network failures. Keep the staging database separate from production and retain the `SIM` labels in the dashboard.
