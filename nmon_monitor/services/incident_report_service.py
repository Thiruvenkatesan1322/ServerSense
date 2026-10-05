"""Build evidence-grounded closure reports for governed agent runs."""
from __future__ import annotations

from io import BytesIO
from math import isfinite
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from django.utils import timezone


REPORT_SCHEMA_VERSION = 1


def _as_list(value: Any) -> List[Any]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _iso(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value or "")


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _confidence_pct(value: Any):
    if value is None or value == "":
        return None
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return None
    return round(max(0.0, min(1.0, confidence)) * 100, 1)


def _peak_process(diagnosis: Dict[str, Any]) -> Dict[str, Any]:
    candidates = [item for item in _as_list(diagnosis.get("top_lab_processes")) if item]
    process = max(candidates, key=lambda item: _number(item.get("cpu_pct")), default={})
    return {
        key: process.get(key)
        for key in ("command", "pid", "owner", "cwd", "executable", "cpu_pct")
        if process.get(key) is not None
    }


def _cause_assessment(state: Dict[str, Any], diagnosis: Dict[str, Any]) -> Dict[str, Any]:
    reasoning = state.get("reasoning") or {}
    reasoning_available = reasoning.get("summary") != (
        "Evidence was gathered, but model reasoning was unavailable."
    )
    process = _peak_process(diagnosis)
    if process:
        summary = (
            f"{process.get('command') or 'An unidentified process'} was the highest-"
            "utilization governed process observed during diagnosis and is a likely "
            "contributor. The available telemetry establishes correlation, not causation."
        )
    else:
        summary = (
            "The live samples confirm the monitored symptom, but the available telemetry "
            "does not establish its initiating cause."
        )
    basis = [diagnosis.get("reason")] if diagnosis.get("reason") else []
    if process:
        basis.append(
            "Observed high-utilization process: "
            f"{process.get('command') or 'unknown'} (PID {process.get('pid') or 'unknown'}, "
            f"owner {process.get('owner') or 'unknown'}, cwd {process.get('cwd') or 'unknown'})."
        )
    return {
        "causality_status": "suspected_not_proven",
        "summary": summary,
        "reasoning_available": reasoning_available,
        "reasoning_confidence_pct": (
            _confidence_pct(reasoning.get("confidence"))
            if reasoning_available else None
        ),
        "observed_contributor": process or None,
        "evidence_basis": basis,
        "disclaimer": (
            "This is an evidence-grounded cause assessment, not proof of root cause. "
            "Confirm application, scheduler, deployment and ownership evidence before "
            "recording a formal root cause."
        ),
    }


def _cpu_report_samples(measurement: Dict[str, Any]) -> List[Dict[str, Any]]:
    stored = _as_list(measurement.get("cpu_samples"))
    snapshots = _as_list(measurement.get("snapshots"))
    fields = {
        "aggregate_value": ("aggregate_values", "aggregate_pct"),
        "max_core_value": ("max_core_values", "max_core_pct"),
        "max_process_value": ("max_lab_process_values", "max_lab_process_pct"),
    }
    count = max(
        len(stored), len(snapshots), len(_as_list(measurement.get("values"))),
        *(len(_as_list(measurement.get(array))) for array, _ in fields.values()),
    )
    result = []
    for index in range(count):
        current = stored[index] if index < len(stored) else {}
        cpu = (snapshots[index].get("cpu") or {}) if index < len(snapshots) else {}
        reading = {}
        for key, (array_name, raw_name) in fields.items():
            values = _as_list(measurement.get(array_name))
            value = current.get(key, values[index] if index < len(values) else cpu.get(raw_name))
            reading[key] = (
                float(value)
                if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)
                else None
            )
        process = reading["max_process_value"]
        reading["process_core_equivalents"] = process / 100.0 if process is not None else None
        reading["logical_cpu_count"] = (
            current.get("logical_cpu_count") or cpu.get("logical_cpu_count")
            or len(cpu.get("per_cpu_pct") or []) or None
        )
        result.append(reading)
    return result


def _cpu_evidence_lines(measurement: Dict[str, Any]) -> List[str]:
    lines = []
    for index, sample in enumerate(measurement.get("cpu_samples") or [], start=1):
        values = {
            key: f"{sample[key]:.1f}%" if sample.get(key) is not None else "Not recorded"
            for key in ("aggregate_value", "max_core_value", "max_process_value")
        }
        cores = sample.get("process_core_equivalents")
        core_text = f"{cores:.2f} logical CPUs" if cores is not None else "Not recorded"
        lines.append(
            f"Sample {index}: Whole-server CPU {values['aggregate_value']}; "
            f"busiest logical CPU {values['max_core_value']}; "
            f"process CPU {values['max_process_value']} of one logical CPU ({core_text})."
        )
    return lines


def _attempts(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    attempts = []
    decisions = {
        int(item.get("attempt") or 0): item
        for item in _as_list(state.get("decisions"))
    }
    for item in _as_list(state.get("attempt_history")):
        policy = item.get("policy") or {}
        action = item.get("action") or {}
        validation = item.get("validation") or {}
        attempt = int(item.get("attempt") or policy.get("attempt") or len(attempts) + 1)
        attempts.append({
            "attempt": attempt,
            "policy_version": policy.get("policy_version"),
            "policy_id": policy.get("policy_id"),
            "action_id": policy.get("action_id") or action.get("action"),
            "action_description": policy.get("description"),
            "parameters": policy.get("parameters") or {},
            "risk": policy.get("risk"),
            "approval": decisions.get(attempt),
            "execution": {
                key: value for key, value in action.items()
                if key not in {"stdout", "stderr"}
            },
            "validation": {
                "healthy": bool(validation.get("healthy")),
                "metric_healthy": bool(validation.get("metric_healthy")),
                "services_healthy": bool(validation.get("services_healthy")),
                "values": _as_list(validation.get("values")),
                "cpu_samples": _cpu_report_samples(validation) if state.get("metric") == "cpu" else [],
                "threshold": validation.get("threshold"),
                "missing_services": _as_list(validation.get("missing_services")),
            },
        })
    return attempts


def _service_protection(state: Dict[str, Any]) -> Dict[str, Any]:
    history = _as_list(state.get("service_gate_history"))
    baseline = next(
        (item for item in history if item.get("gate") == "diagnosis_baseline"),
        history[0] if history else {},
    )
    return {
        "baseline": {
            "sample_count": baseline.get("sample_count"),
            "sample_interval_seconds": baseline.get("sample_interval_seconds"),
            "membership_rule": baseline.get("membership_rule"),
            "protected_system_services": _as_list(
                baseline.get("protected_system_services")
            ),
            "protected_user_services": _as_list(
                baseline.get("protected_user_services")
            ),
            "excluded_transient_system_services": _as_list(
                baseline.get("excluded_transient_system_services")
            ),
            "excluded_transient_user_services": _as_list(
                baseline.get("excluded_transient_user_services")
            ),
        },
        "gates": [{
            "sequence": index + 1,
            "gate": gate.get("gate"),
            "sample_count": gate.get("sample_count"),
            "sample_interval_seconds": gate.get("sample_interval_seconds"),
            "services_healthy": bool(gate.get("services_healthy")),
            "missing_services": _as_list(gate.get("missing_services")),
            "confirmation_rule": gate.get("confirmation_rule") or gate.get("membership_rule"),
        } for index, gate in enumerate(history)],
        "all_gates_healthy": all(
            gate.get("services_healthy", True) for gate in history
        ),
    }


def _recurrence(action: Dict[str, Any]) -> Dict[str, Any]:
    warning = action.get("recurring_cause_warning") or {}
    if not warning.get("recurring"):
        return {
            "recurring": False,
            "completed_matches": int(warning.get("prior_occurrences") or 0),
            "warning_threshold": int(warning.get("minimum_prior_occurrences") or 0),
        }
    real_count = int(warning.get("real_occurrences") or 0)
    return {
        "recurring": True,
        "window_days": warning.get("window_days"),
        "completed_matches": real_count or int(warning.get("prior_occurrences") or 0),
        "synthetic_matches": int(warning.get("synthetic_occurrences") or 0),
        "match_evidence_strength_pct": warning.get("identity_evidence_strength_pct"),
        "match_basis": warning.get("match_basis"),
        "process_identity": warning.get("process_identity") or {},
        "outcomes": (
            warning.get("real_outcomes") if real_count else warning.get("outcomes")
        ) or {},
        "timeline": (
            warning.get("real_timeline") if real_count else warning.get("timeline")
        ) or [],
        "recommendation": warning.get("recommendation"),
        "disclaimer": "Recurrence is evidence of repetition, not proof of root cause.",
    }


def build_incident_report(run: Any) -> Dict[str, Any]:
    state = dict(getattr(run, "state", {}) or {})
    diagnosis = state.get("diagnosis") or {}
    validation = state.get("validation") or {}
    action = state.get("proposed_action") or getattr(run, "proposed_action", {}) or {}
    attempts = _attempts(state)
    created_at = getattr(run, "created_at", None)
    updated_at = getattr(run, "updated_at", None)
    duration_seconds = (
        max(0.0, (updated_at - created_at).total_seconds())
        if created_at and updated_at else None
    )
    diagnosis_values = _as_list(diagnosis.get("values"))
    validation_values = _as_list(validation.get("values"))
    executed_actions = [
        item for item in attempts if item.get("execution", {}).get("executed")
    ]
    policy_learning = action.get("policy_learning") or {}
    service_protection = _service_protection(state)
    status = getattr(run, "status", state.get("status") or "unknown")

    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_type": "governed_incident_resolution",
        "metadata": {
            "run_id": getattr(run, "run_id", state.get("run_id")),
            "ticket": getattr(run, "ticket_text", state.get("ticket") or ""),
            "server": state.get("hostname"),
            "execution_target": state.get("execution_target"),
            "metric": state.get("metric"),
            "status": status,
            "opened_at": _iso(created_at),
            "completed_at": _iso(updated_at),
            "duration_seconds": duration_seconds,
            "generated_at": _iso(timezone.now()),
        },
        "executive_summary": {
            "outcome": status,
            "attempts_completed": len(attempts),
            "actions_executed": len(executed_actions),
            "resolved_by": (
                executed_actions[-1].get("action_id") if executed_actions else None
            ),
            "metric_healthy": bool(validation.get("metric_healthy")),
            "protected_services_healthy": bool(validation.get("services_healthy")),
            "why_resolved": (
                "All post-action metric samples were below the governed threshold and "
                "all protected services were observed."
                if status == "resolved" and validation.get("metric_healthy")
                and validation.get("services_healthy") else
                "The run did not finish with both metric and protected-service health confirmed."
            ),
        },
        "cause_assessment": _cause_assessment(state, diagnosis),
        "diagnosis": {
            "confirmed": bool(diagnosis.get("issue_confirmed")),
            "reason": diagnosis.get("reason"),
            "measurement_basis": diagnosis.get("measurement_basis"),
            "sample_count": diagnosis.get("sample_count"),
            "sample_interval_seconds": diagnosis.get("sample_interval_seconds"),
            "threshold": diagnosis.get("threshold"),
            "values": diagnosis_values,
            "cpu_samples": _cpu_report_samples(diagnosis) if state.get("metric") == "cpu" else [],
            "peak_value": max((_number(value) for value in diagnosis_values), default=None),
            "aggregate_values": _as_list(diagnosis.get("aggregate_values")),
            "max_core_values": _as_list(diagnosis.get("max_core_values")),
            "max_process_values": _as_list(diagnosis.get("max_lab_process_values")),
            "peak_process": _peak_process(diagnosis) or None,
        },
        "resolution": {
            "attempts": attempts,
            "final_validation": {
                "healthy": bool(validation.get("healthy")),
                "metric_healthy": bool(validation.get("metric_healthy")),
                "services_healthy": bool(validation.get("services_healthy")),
                "sample_count": validation.get("sample_count"),
                "sample_interval_seconds": validation.get("sample_interval_seconds"),
                "threshold": validation.get("threshold"),
                "values": validation_values,
                "cpu_samples": _cpu_report_samples(validation) if state.get("metric") == "cpu" else [],
                "peak_value": max(
                    (_number(value) for value in validation_values), default=None
                ),
                "missing_services": _as_list(validation.get("missing_services")),
            },
        },
        "service_protection": service_protection,
        "approvals": _as_list(state.get("decisions")),
        "policy": {
            "effective_version": policy_learning.get("effective_policy_version")
            or (state.get("policy") or {}).get("policy_version"),
            "source": policy_learning.get("source"),
            "learned_policy_active": bool(policy_learning.get("learned_policy_active")),
            "evidence_confidence_pct": policy_learning.get("active_confidence_pct"),
            "applied_changes": _as_list(policy_learning.get("applied_changes")),
            "pending_proposal_not_applied": policy_learning.get("pending_proposal"),
        },
        "risk_assessment": action.get("risk_assessment") or {},
        "recurrence": _recurrence(action),
        "audit_statement": (
            "This report is generated from persisted ServerSense evidence. It does not "
            "upgrade an inferred or recurring suspect into a causally established finding."
        ),
    }


def _text(value: Any) -> str:
    if value is None or value == "":
        return "Not available"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        return ", ".join(_text(item) for item in value) or "None"
    if isinstance(value, dict):
        return ", ".join(f"{key}: {_text(item)}" for key, item in value.items()) or "None"
    return str(value)


def _paragraph(Paragraph, styles, value: Any, style: str = "BodyText"):
    return Paragraph(escape(_text(value)).replace("\n", "<br/>"), styles[style])


def render_incident_report_pdf(report: Dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    )

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title="ServerSense Incident Resolution Report",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="Section",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#31586B"),
        fontSize=12,
        spaceBefore=10,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name="Small",
        parent=styles["BodyText"],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#58656D"),
    ))
    story = [
        Paragraph("ServerSense AI", styles["Title"]),
        Paragraph("Governed Incident Resolution Report", styles["Heading1"]),
        Spacer(1, 5 * mm),
    ]

    metadata = report["metadata"]
    summary = report["executive_summary"]
    header_rows = [
        ["Run ID", metadata.get("run_id")],
        ["Ticket", metadata.get("ticket")],
        ["Server / Metric", f"{metadata.get('server')} / {str(metadata.get('metric') or '').upper()}"],
        ["Outcome", str(summary.get("outcome") or "unknown").upper()],
        ["Attempts / Actions", f"{summary.get('attempts_completed')} / {summary.get('actions_executed')}"],
        ["Policy", report["policy"].get("effective_version")],
    ]
    table = Table([
        [_paragraph(Paragraph, styles, key, "Small"), _paragraph(Paragraph, styles, value, "Small")]
        for key, value in header_rows
    ], colWidths=[42 * mm, 130 * mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EFF3F5")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CAD2D6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([table, Paragraph("Outcome", styles["Section"]),
                  _paragraph(Paragraph, styles, summary.get("why_resolved"))])

    cause = report["cause_assessment"]
    confidence = cause.get("reasoning_confidence_pct")
    confidence_text = (
        f"{confidence}%" if confidence is not None else "not recorded"
    )
    story.extend([
        Paragraph("Cause Assessment", styles["Section"]),
        _paragraph(Paragraph, styles, cause.get("summary")),
        _paragraph(
            Paragraph, styles,
            f"Status: {cause.get('causality_status')}; reasoning confidence: "
            f"{confidence_text}.",
            "Small",
        ),
        _paragraph(Paragraph, styles, cause.get("disclaimer"), "Small"),
    ])

    diagnosis = report["diagnosis"]
    is_cpu = metadata.get("metric") == "cpu"
    story.extend([
        Paragraph("Diagnosis Evidence", styles["Section"]),
        _paragraph(Paragraph, styles, diagnosis.get("reason")),
        _paragraph(
            Paragraph, styles,
            (
                f"CPU saturation threshold: {_text(diagnosis.get('threshold'))}%. "
                "Whole-server and busiest logical CPU use a 0-100% scale; process CPU "
                "uses 100% per logical CPU and can exceed 100%."
                if is_cpu else
                f"Threshold: {_text(diagnosis.get('threshold'))}; samples: "
                f"{_text(diagnosis.get('values'))}; measurement: "
                f"{_text(diagnosis.get('measurement_basis'))}."
            ),
            "Small",
        ),
    ])
    if is_cpu:
        story.extend(_paragraph(Paragraph, styles, line, "Small") for line in _cpu_evidence_lines(diagnosis))
        story.append(Paragraph("Final CPU Validation", styles["Section"]))
        story.extend(
            _paragraph(Paragraph, styles, line, "Small")
            for line in _cpu_evidence_lines(report["resolution"]["final_validation"])
        )

    attempts = report["resolution"]["attempts"]
    story.append(Paragraph("Remediation Timeline", styles["Section"]))
    attempt_rows = [["Attempt", "Policy / Action", "Executed", "Validation"]]
    for item in attempts:
        validation = item.get("validation") or {}
        attempt_rows.append([
            str(item.get("attempt")),
            f"{item.get('policy_version') or 'unknown'}\n{item.get('action_id') or 'none'}",
            _text((item.get("execution") or {}).get("executed")),
            (
                f"metric={_text(validation.get('metric_healthy'))}; "
                f"services={_text(validation.get('services_healthy'))}"
                + ("" if is_cpu else f"; values={_text(validation.get('values'))}")
            ),
        ])
    attempt_table = Table([
        [_paragraph(Paragraph, styles, value, "Small") for value in row]
        for row in attempt_rows
    ], colWidths=[18 * mm, 66 * mm, 22 * mm, 66 * mm], repeatRows=1)
    attempt_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#31586B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CAD2D6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFB")]),
    ]))
    story.append(attempt_table)
    if is_cpu:
        for item in attempts:
            story.append(_paragraph(Paragraph, styles, f"Attempt {item['attempt']} CPU validation", "Section"))
            story.extend(
                _paragraph(Paragraph, styles, line, "Small")
                for line in _cpu_evidence_lines(item["validation"])
            )
    story.extend([PageBreak(), Paragraph("Service Protection", styles["Section"])])

    service = report["service_protection"]
    baseline = service["baseline"]
    story.extend([
        _paragraph(
            Paragraph, styles,
            f"Protected baseline: {len(baseline.get('protected_system_services') or [])} "
            f"system and {len(baseline.get('protected_user_services') or [])} user services. "
            f"Transient exclusions: "
            f"{len(baseline.get('excluded_transient_system_services') or []) + len(baseline.get('excluded_transient_user_services') or [])}.",
        ),
    ])
    gate_rows = [["#", "Gate", "Samples", "Healthy", "Missing"]]
    for gate in service["gates"]:
        gate_rows.append([
            gate.get("sequence"), gate.get("gate"), gate.get("sample_count"),
            gate.get("services_healthy"), gate.get("missing_services"),
        ])
    gate_table = Table([
        [_paragraph(Paragraph, styles, value, "Small") for value in row]
        for row in gate_rows
    ], colWidths=[12 * mm, 55 * mm, 25 * mm, 28 * mm, 52 * mm], repeatRows=1)
    gate_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#31586B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CAD2D6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.extend([gate_table, Paragraph("Approvals", styles["Section"])])
    for decision in report["approvals"]:
        story.append(_paragraph(
            Paragraph, styles,
            f"Attempt {decision.get('attempt')}: {decision.get('decision')} by "
            f"{decision.get('decided_by') or 'unknown'} at "
            f"{decision.get('decided_at') or 'unknown'}. "
            f"Comment: {decision.get('comment') or 'none'}",
            "Small",
        ))

    recurrence = report["recurrence"]
    story.append(Paragraph("Recurrence Context", styles["Section"]))
    story.append(_paragraph(
        Paragraph, styles,
        (
            f"Completed matches: {recurrence.get('completed_matches', 0)}; "
            f"evidence strength: {_text(recurrence.get('match_evidence_strength_pct'))}%. "
            f"{recurrence.get('disclaimer') or 'No recurring warning was triggered.'}"
        ),
    ))
    story.extend([
        Spacer(1, 5 * mm),
        _paragraph(Paragraph, styles, report["audit_statement"], "Small"),
    ])
    document.build(story)
    return buffer.getvalue()