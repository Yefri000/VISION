"""Reportes generados en el servidor y exportados a CSV, Excel o PDF (docs/README §17)."""

import csv
import io
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit import service as audit
from vision.audit.models import AuditLog
from vision.auth.deps import Ctx, require
from vision.core import clock
from vision.core.timeutil import range_bounds, today, tz
from vision.db.session import get_db
from vision.modules.access.models import AccessPoint, Camera, CameraStatus, CameraStatusEvent
from vision.modules.operations.models import (
    Alert,
    AuthorizationResult,
    Direction,
    IdentificationResult,
    Movement,
    RecognitionEvent,
)
from vision.modules.operations.router import audit_query, movements_query
from vision.modules.persons.models import Person

router = APIRouter(prefix="/api/reports", tags=["reports"])

MAX_ROWS = 50_000

LABELS = {
    "in": "Entrada", "out": "Salida", "authorized": "Autorizado", "denied": "Denegado",
    "not_evaluated": "No evaluado", "identified": "Identificada", "unknown": "Desconocida",
    "uncertain": "Incierta", "technical_error": "Error técnico", "automatic": "Automático", "manual": "Manual",
    "open": "Abierta", "acknowledged": "Reconocida", "in_progress": "En atención", "resolved": "Resuelta",
    "dismissed": "Descartada", "low": "Baja", "medium": "Media", "high": "Alta", "critical": "Crítica",
    "unknown_person": "Persona desconocida", "inactive_person": "Persona inactiva",
    "suspended_person": "Persona suspendida", "uncertain_match": "Coincidencia incierta",
    "camera_offline": "Cámara desconectada", "processing_error": "Error de procesamiento",
    "repeated_attempts": "Intentos repetidos", "pending_review": "Pendiente de revisión",
    "unauthorized_entry": "Ingreso no autorizado",
}


def lbl(v) -> str:
    v = getattr(v, "value", v)
    return LABELS.get(v, v) if isinstance(v, str) else ("" if v is None else str(v))


def fmt_dt(d: datetime | None) -> str:
    return d.astimezone(tz()).strftime("%Y-%m-%d %H:%M:%S") if d else ""


@dataclass
class Report:
    title: str
    subtitle: str
    columns: list[str]
    rows: list[list]
    summary: list[tuple[str, str]]


KINDS = {
    "movements": ("Entradas y salidas", "movements.export"),
    "person": ("Movimientos por persona", "movements.export"),
    "access_points": ("Actividad por punto de acceso", "reports.export"),
    "unknowns": ("Personas desconocidas", "reports.export"),
    "alerts": ("Alertas", "reports.export"),
    "cameras": ("Disponibilidad de cámaras", "reports.export"),
    "summary": ("Resumen del periodo", "reports.export"),
    "audit": ("Auditoría", "audit.export"),
}


def period(kind: str, start: date | None, end: date | None) -> tuple[date, date]:
    t = today()
    if kind == "daily":
        return t, t
    if kind == "weekly":
        return t - timedelta(days=t.weekday()), t
    if kind == "monthly":
        return t.replace(day=1), t
    if not start or not end:
        raise HTTPException(422, "Indica las fechas de inicio y fin.")
    if end < start:
        raise HTTPException(422, "La fecha de fin debe ser posterior a la de inicio.")
    if (end - start).days > 366:
        raise HTTPException(422, "El periodo máximo es de un año.")
    return start, end


async def build(db: AsyncSession, kind: str, start: date, end: date, person_id: uuid.UUID | None) -> Report:
    s, e = range_bounds(start, end)
    live = Movement.expires_at > clock.now()
    sub = f"Del {start:%d/%m/%Y} al {end:%d/%m/%Y}"
    if kind in ("movements", "person"):
        if kind == "person":
            if not person_id:
                raise HTTPException(422, "Elige la persona.")
            p = await db.get(Person, person_id)
            if p is None:
                raise HTTPException(404, "La persona no existe.")
            sub = f"{p.full_name}. {sub}"
        rows = (await db.execute(movements_query(person_id=person_id, start=start, end=end)
                                 .order_by(Movement.occurred_at).limit(MAX_ROWS + 1))).all()
        data = [[fmt_dt(m.occurred_at), lbl(m.direction), p.full_name if p else "Desconocida", cat or "", pt, cam or "",
                 lbl(m.identification_result), lbl(m.authorization_result), m.authorization_reason or "", lbl(m.source)]
                for m, p, cat, pt, cam in rows[:MAX_ROWS]]
        ins = sum(1 for r in data if r[1] == "Entrada")
        return Report(KINDS[kind][0], sub, ["Fecha y hora", "Tipo", "Persona", "Categoría", "Punto de acceso", "Cámara",
                                            "Identificación", "Autorización", "Motivo", "Origen"], data,
                      [("Entradas", str(ins)), ("Salidas", str(len(data) - ins)), ("Total", str(len(data)))])
    if kind == "access_points":
        q = (select(AccessPoint.name, Movement.direction, Movement.authorization_result, func.count())
             .join(Movement, Movement.access_point_id == AccessPoint.id)
             .where(Movement.occurred_at >= s, Movement.occurred_at < e, live)
             .group_by(AccessPoint.name, Movement.direction, Movement.authorization_result))
        agg: dict[str, list[int]] = {}
        for name, d, auth, n in (await db.execute(q)).all():
            row = agg.setdefault(name, [0, 0, 0])
            row[0 if d == Direction.entry else 1] += n
            if auth == AuthorizationResult.denied:
                row[2] += n
        data = [[k, v[0], v[1], v[2], v[0] + v[1]] for k, v in sorted(agg.items())]
        return Report(KINDS[kind][0], sub, ["Punto de acceso", "Entradas", "Salidas", "Denegados", "Total"], data,
                      [("Puntos con actividad", str(len(data)))])
    if kind == "unknowns":
        q = (select(RecognitionEvent, Camera.name, AccessPoint.name)
             .outerjoin(Camera, Camera.id == RecognitionEvent.camera_id)
             .outerjoin(AccessPoint, AccessPoint.id == Camera.access_point_id)
             .where(RecognitionEvent.result.in_([IdentificationResult.unknown, IdentificationResult.uncertain]),
                    RecognitionEvent.last_seen_at >= s, RecognitionEvent.last_seen_at < e,
                    RecognitionEvent.expires_at > clock.now())
             .order_by(RecognitionEvent.last_seen_at).limit(MAX_ROWS))
        data = [[fmt_dt(r.last_seen_at), lbl(r.result), cam or "", pt or "", "Sí" if r.crossed_line else "No",
                 lbl(r.direction) if r.direction else "", f"{r.similarity:.2f}" if r.similarity is not None else ""]
                for r, cam, pt in (await db.execute(q)).all()]
        return Report(KINDS[kind][0], sub, ["Fecha y hora", "Resultado", "Cámara", "Punto", "Cruzó la línea",
                                            "Dirección", "Mejor similitud"], data, [("Eventos", str(len(data)))])
    if kind == "alerts":
        q = (select(Alert, Person.first_names, Person.last_names, AccessPoint.name)
             .outerjoin(Person, Person.id == Alert.person_id)
             .outerjoin(AccessPoint, AccessPoint.id == Alert.access_point_id)
             .where(Alert.created_at >= s, Alert.created_at < e, Alert.expires_at > clock.now())
             .order_by(Alert.created_at).limit(MAX_ROWS))
        data = [[a.number, fmt_dt(a.created_at), lbl(a.type), lbl(a.priority), lbl(a.status),
                 f"{fn} {ln}" if fn else "", pt or "", a.description, fmt_dt(a.resolved_at)]
                for a, fn, ln, pt in (await db.execute(q)).all()]
        open_n = sum(1 for r in data if r[4] in ("Abierta", "Reconocida", "En atención"))
        return Report(KINDS[kind][0], sub, ["N.º", "Fecha y hora", "Tipo", "Prioridad", "Estado", "Persona", "Punto",
                                            "Descripción", "Cerrada"], data,
                      [("Alertas", str(len(data))), ("Pendientes", str(open_n))])
    if kind == "cameras":
        cams = (await db.execute(select(Camera).order_by(Camera.name))).scalars().all()
        span = (e - s).total_seconds()
        data = []
        for c in cams:
            evs = (await db.execute(select(CameraStatusEvent).where(CameraStatusEvent.camera_id == c.id,
                                                                    CameraStatusEvent.created_at < e)
                                    .order_by(CameraStatusEvent.created_at))).scalars().all()
            state, t, online = None, s, 0.0
            for ev in evs:
                at = max(ev.created_at, s)
                if state == CameraStatus.online and at > t:
                    online += (at - t).total_seconds()
                state, t = ev.status, at
            end_t = min(e, clock.now())
            if state == CameraStatus.online and end_t > t:
                online += (end_t - t).total_seconds()
            in_range = [ev for ev in evs if ev.created_at >= s]
            drops = sum(1 for ev in in_range if ev.status == CameraStatus.offline)
            data.append([c.name, c.access_point.name, f"{100 * online / span:.1f} %" if span else "",
                         drops, lbl(c.status)])
        return Report(KINDS[kind][0], sub + ". Disponibilidad calculada con los cambios de estado registrados.",
                      ["Cámara", "Punto de acceso", "Disponibilidad", "Desconexiones", "Estado actual"], data,
                      [("Cámaras", str(len(data)))])
    if kind == "summary":
        local_day = func.date(func.timezone(literal_column(f"'{tz()}'"), Movement.occurred_at))
        q = (select(local_day, Movement.direction, func.count()).where(Movement.occurred_at >= s,
                                                                       Movement.occurred_at < e, live)
             .group_by(text("1"), text("2")))
        per: dict[date, list[int]] = {}
        for d, dr, n in (await db.execute(q)).all():
            per.setdefault(d, [0, 0])[0 if dr == Direction.entry else 1] += n
        alert_day = func.date(func.timezone(literal_column(f"'{tz()}'"), Alert.created_at)).label("d")
        alerts = dict((await db.execute(select(alert_day, func.count())
                                        .where(Alert.created_at >= s, Alert.created_at < e,
                                               Alert.expires_at > clock.now())
                                        .group_by(text("1")))).all())
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        data = [[d.strftime("%d/%m/%Y"), per.get(d, [0, 0])[0], per.get(d, [0, 0])[1], alerts.get(d, 0)] for d in days]
        return Report(KINDS[kind][0], sub, ["Día", "Entradas", "Salidas", "Alertas"], data,
                      [("Entradas", str(sum(r[1] for r in data))), ("Salidas", str(sum(r[2] for r in data))),
                       ("Alertas", str(sum(r[3] for r in data)))])
    if kind == "audit":
        rows = (await db.execute(audit_query(None, None, start, end).order_by(AuditLog.id).limit(MAX_ROWS))).scalars()
        data = [[r.id, fmt_dt(r.occurred_at), r.actor_label or "", r.action, r.entity_type or "", r.entity_id or "",
                 str(r.ip) if r.ip else "", str(r.details)[:300]] for r in rows]
        return Report(KINDS[kind][0], sub, ["ID", "Fecha y hora", "Actor", "Acción", "Entidad", "ID entidad", "IP",
                                            "Detalle"], data, [("Registros", str(len(data)))])
    raise HTTPException(404, "Tipo de reporte desconocido.")


def to_csv(r: Report) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(r.columns)
    w.writerows(r.rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM: Excel abre bien los acentos


def to_xlsx(r: Report) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = r.title[:31]
    ws.append([r.title])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([r.subtitle])
    ws.append([])
    ws.append(r.columns)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F5EFF")
    for row in r.rows:
        ws.append(row)
    for i, col in enumerate(r.columns, start=1):
        width = max([len(str(col))] + [len(str(x[i - 1])) for x in r.rows[:500]]) + 2
        ws.column_dimensions[ws.cell(row=4, column=i).column_letter].width = min(width, 60)
    ws.freeze_panes = "A5"
    if r.summary:
        ws.append([])
        for k, v in r.summary:
            ws.append([k, v])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def to_pdf(r: Report, author: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    out = io.BytesIO()
    wide = len(r.columns) > 5
    page = landscape(A4) if wide else A4
    doc = SimpleDocTemplate(out, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title=r.title, author="VISION")
    st = getSampleStyleSheet()
    cell = st["BodyText"].clone("cell", fontSize=7.5, leading=9)
    head = cell.clone("head", textColor=colors.white, fontName="Helvetica-Bold")
    story = [Paragraph(f"VISION · {r.title}", st["Title"]), Paragraph(r.subtitle, st["Normal"]),
             Paragraph(f"Generado el {fmt_dt(clock.now())} por {author}.", st["Normal"]), Spacer(1, 4 * mm)]
    if r.summary:
        story.append(Paragraph("   ".join(f"<b>{k}:</b> {v}" for k, v in r.summary), st["Normal"]))
        story.append(Spacer(1, 4 * mm))
    if r.rows:
        def esc(x):
            return str(x).replace("&", "&amp;").replace("<", "&lt;")

        data = [[Paragraph(esc(c), head) for c in r.columns]] + [[Paragraph(esc(c), cell) for c in row] for row in r.rows]
        t = LongTable(data, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F5EFF")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F4F9")]),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DDE3EE")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(t)
    else:
        story.append(Paragraph("No hay datos en el periodo seleccionado.", st["Normal"]))
    doc.build(story)
    return out.getvalue()


@router.get("/catalog")
async def catalog(ctx: Ctx = Depends(require("reports.view"))) -> list[dict]:
    return [{"kind": k, "title": t, "allowed": perm in ctx.permissions} for k, (t, perm) in KINDS.items()]


@router.get("/{kind}")
async def export(
    kind: str, fmt: str = Query("csv", pattern="^(csv|xlsx|pdf)$"),
    period_: str = Query("custom", alias="period", pattern="^(daily|weekly|monthly|custom)$"),
    start: date | None = None, end: date | None = None, person_id: uuid.UUID | None = None,
    ctx: Ctx = Depends(require("reports.view")), db: AsyncSession = Depends(get_db),
):
    if kind not in KINDS:
        raise HTTPException(404, "Tipo de reporte desconocido.")
    perm = KINDS[kind][1]
    if perm not in ctx.permissions:
        raise HTTPException(403, "No tienes permiso para exportar este reporte.")
    d0, d1 = period(period_, start, end)
    report = await build(db, kind, d0, d1, person_id)
    if fmt == "csv":
        body, media = to_csv(report), "text/csv; charset=utf-8"
    elif fmt == "xlsx":
        body, media = to_xlsx(report), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body, media = to_pdf(report, ctx.user.full_name), "application/pdf"
    name = f"vision-{kind}-{d0:%Y%m%d}-{d1:%Y%m%d}.{fmt}"
    await audit.record(db, ctx.actor, "reports.export", details={"kind": kind, "format": fmt, "from": str(d0),
                                                                 "to": str(d1), "rows": len(report.rows)})
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
