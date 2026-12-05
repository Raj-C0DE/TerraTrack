        content = render_pdf(report)
    return Response(content=content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="terratrack-{report_id}.pdf"'})


@router.get("/reports/{report_id}/csv")
async def report_csv(report_id: UUID, _: Annotated[AdminUser, Depends(require_admin)], db: Annotated[AsyncSession, Depends(get_db)]) -> Response:
    report = await db.get(Report, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="CSV report not found")
    try:
        content = (
            _optional_report_storage(get_settings()).read(report.csv_key)
            if report.csv_key
            else render_csv(report)
        )
    except Exception:
        logger.warning("Stored CSV unavailable for report %s; rendering it on demand", report_id, exc_info=True)
        content = render_csv(report)
    return Response(content=content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="terratrack-{report_id}.csv"'})


@router.get("/reports/{report_id}", response_model=ReportSummary)
async def get_report(report_id: UUID, _: Annotated[AdminUser, Depends(require_admin)], db: Annotated[AsyncSession, Depends(get_db)]) -> ReportSummary:
    report = await db.get(Report, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return ReportSummary.model_validate(report)


@admin_router.get("/settings", response_model=SettingsResponse)
async def get_settings_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SettingsResponse:
    settings = get_settings()
    values = {row.key: row.value for row in (await db.scalars(select(SystemSetting))).all()}
    return SettingsResponse(
        event_threshold_mps2=float(values.get("event_threshold_mps2", settings.event_threshold_mps2)),
        max_gps_accuracy_meters=float(values.get("max_gps_accuracy_meters", settings.max_gps_accuracy_meters)),
        cluster_radius_meters=float(values.get("cluster_radius_meters", settings.cluster_radius_meters)),
        min_unique_device_confirmations=int(values.get("min_unique_device_confirmations", settings.min_unique_device_confirmations)),
        event_cooldown_seconds=int(values.get("event_cooldown_seconds", settings.event_cooldown_seconds)),
        report_time=values.get("report_time", settings.report_time),
        report_timezone=settings.report_timezone,
        data_retention_days=int(values.get("data_retention_days", settings.data_retention_days)),
        simulation_mode_enabled=(values.get("simulation_mode_enabled", str(settings.simulation_mode_enabled)).lower() == "true"),
    )


@admin_router.patch("/settings", response_model=SettingsResponse)
async def update_settings(
    payload: SettingsUpdateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SettingsResponse:
    for key, value in payload.model_dump(exclude_none=True).items():
        setting = await db.get(SystemSetting, key)
        if setting:
            setting.value = str(value)
        else:
            db.add(SystemSetting(key=key, value=str(value)))
    await db.commit()
    return await get_settings_endpoint(db)


@admin_router.post("/reports/generate", response_model=ReportSummary)
async def generate_report(
    db: Annotated[AsyncSession, Depends(get_db)],
    period_type: str = Query(..., pattern="^(daily|weekly|monthly)$"),
    anchor: Annotated[date | None, Query()] = None,
) -> ReportSummary:
    settings = get_settings()
    anchor = anchor or (datetime.now(ZoneInfo(settings.report_timezone)).date() - timedelta(days=1))
    start, end = period_bounds(period_type, anchor, settings)
    report = await build_report(db, period_type, start, end, settings, _optional_report_storage(settings))
    await db.commit()
    return ReportSummary.model_validate(report)


async def websocket_admin(websocket: WebSocket) -> None:
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=4401)
        return
    from jose import JWTError, jwt

    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
        if payload.get("scope") != "admin" or not payload.get("sub"):
            raise ValueError
    except (ValueError, JWTError):
        await websocket.close(code=4401)
        return
    await manager.connect(websocket, "live")
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(websocket, "live")
    except (RuntimeError, ConnectionError):
        await manager.disconnect(websocket, "live")


def rate_limit_middleware(max_requests: int = 120, window_seconds: int = 60):
    async def middleware(request: Request, call_next):
        if request.url.path in {"/health", "/ready"} or request.url.path.startswith("/docs"):
            return await call_next(request)
        now = time.monotonic()
        client = request.client.host if request.client else "unknown"
        bucket = [timestamp for timestamp in _request_buckets[client] if timestamp > now - window_seconds]
        if len(bucket) >= max_requests:
            return Response("Rate limit exceeded", status_code=429, headers={"Retry-After": str(window_seconds)})
        bucket.append(now)
        _request_buckets[client] = bucket
        started = time.perf_counter()
        response = await call_next(request)
        logger.info(
            "http_request method=%s path=%s status=%s duration_ms=%.2f",
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
        return response

    return middleware
