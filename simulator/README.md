# TerraTrack simulator

This simulator is for development/staging only. Every device it registers has `is_simulated=true`, and every event is permanently marked as simulated in the database. Do not point it at a production API unless the administrator has explicitly enabled a separate simulation mode.

Enable simulation mode in the staging environment first (`SIMULATION_MODE_ENABLED=true`), then run:

```powershell
python -m simulator.run --api http://localhost:8000 --registration-token registration-change-me --devices 3 --events 20
```

Options include `--failure-rate`, `--invalid-gps-rate`, `--repeat-rate`, `--device-count`, and `--events`. The simulator uses real HTTP requests, authenticated device API keys, nearby coordinates, repeated locations, invalid coordinates, and connection failures; it does not bypass the API.
