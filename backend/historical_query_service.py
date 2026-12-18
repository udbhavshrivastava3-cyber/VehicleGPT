
"""Read-only historical queries for VehicleGPT's event and signal tables."""

import json
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import telemetry_service

SIGNALS = {
    "fuel_efficiency": ("fuel efficiency", "km/L"),
    "battery_temperature": ("battery temperature", "degC"),
    "state_of_charge": ("state of charge", "%"),
    "vehicle_speed": ("vehicle speed", "km/h"),
    "engine_rpm": ("engine RPM", "rpm"),
    "accelerator_pedal": ("accelerator pedal", "%"),
    "brake_pressure": ("brake pressure", "bar"),
    "engine_torque": ("engine torque", "Nm"),
    "coolant_temperature": ("coolant temperature", "degC"),
}

def _vehicle_id(question):
    match = re.search(
        r"\bvehicle\s+([A-Za-z0-9._-]{1,32})\b",
        question,
        re.I,
    )

    if not match:
        return None

    candidate = match.group(1)

    non_vehicle_words = {
        "speed",
        "acceleration",
        "telemetry",
        "statistics",
        "data",
        "history",
        "records",
        "signals",
        "behavior",
        "behaviour",
        "overview",
        "recorded",
        "highest",
        "lowest",
        "fastest",
        "slowest",
        "average",
        "maximum",
        "minimum",
        "all",
    }

    if candidate.lower() in non_vehicle_words:
        return None

    return candidate


def _time_window(question):
    """Return UTC ISO boundaries, or (None, None) for all available history."""
    now = datetime.now(timezone.utc)
    text = question.lower()

    if "yesterday" in text:
        local_tz = ZoneInfo("Asia/Kolkata")
        today = now.astimezone(local_tz).date()
        start_local = datetime.combine(
            today - timedelta(days=1),
            datetime.min.time(),
            tzinfo=local_tz,
        )
        end_local = start_local + timedelta(days=1)
        start = start_local.astimezone(timezone.utc)
        end = end_local.astimezone(timezone.utc)
    elif any(term in text for term in ("last two weeks", "last 2 weeks", "past two weeks", "past 2 weeks")):
        start, end = now - timedelta(days=14), now
    elif any(term in text for term in ("last three weeks", "last 3 weeks", "last 21 days")):
        start, end = now - timedelta(days=21), now
    elif any(term in text for term in ("last week", "past week", "last 7 days")):
        start, end = now - timedelta(days=7), now
    else:
        return None, None

    return (
        start.isoformat(timespec="seconds").replace("+00:00", "Z"),
        end.isoformat(timespec="seconds").replace("+00:00", "Z"),
    )

def _source_note(sources):
    synthetic_sources = {
        "synthetic_demo",
        "synthetic_scenario",
    }
    if sources and all(source == "can_simulator" for source in sources):
        return (
            " Data provenance: all returned records originate from "
            "simulated CAN/CAN-FD frames decoded by VehicleGPT. "
            "They are not measurements from a physical vehicle bus."
        )

    if sources and all(source == "recorded_csv" for source in sources):
        return (
            " Data provenance: all returned records originate from "
            "recorded SUMO simulation telemetry. They are not live "
            "vehicle measurements or real-world CAN/ECU data."
        )

    if sources and all(source in synthetic_sources for source in sources):
        labels = sorted(set(sources))
        return (
            " Data provenance: all returned records are synthetic "
            f"test/demo data ({', '.join(labels)}), "
            "not real vehicle measurements."
        )
    if sources and all(source == "someip_simulator" for source in sources):
         return (
             " Data provenance: all returned records originate from "
             "simulated SOME/IP service-event notifications decoded by "
             "VehicleGPT. They are not measurements from a physical "
             "vehicle network."
        )

    non_live_sources = synthetic_sources | {
        "recorded_csv",
        "can_simulator",
        "someip_simulator",
    }

    if any(source in non_live_sources for source in sources):
        return (
            " Data provenance: results include synthetic or recorded "
            "simulation data, which are not live vehicle measurements. "
            "Check each record's source before interpreting it."
        )

    return " Results describe the records available in the local database."


def _answer_recorded_sumo_question(conn, question, vehicle_id):
    """Query the full recorded SUMO simulation scenario."""

    text = question.lower()

    if "hard braking" in text:
        signal_name = "acceleration"
        unit = "m/s²"
    elif "acceleration" in text or "braking" in text:
        signal_name = "acceleration"
        unit = "m/s²"
    elif "speed" in text and ("m/s" in text or "meters per second" in text):
        signal_name = "vehicle_speed_mps"
        unit = "m/s"
    elif "speed" in text:
        signal_name = "vehicle_speed"
        unit = "km/h"
    else:
        return None

    clauses = [
        "source = ?",
        "scenario_id = ?",
        "signal = ?",
    ]

    params = [
        "recorded_csv",
        "recorded_csv_sumo_full_v1",
        signal_name,
    ]

    if vehicle_id is not None:
        clauses.append("vehicle_id = ?")
        params.append(vehicle_id)

    where_clause = " AND ".join(clauses)

    row = conn.execute(
        f"""
        SELECT
            COUNT(*) AS sample_count,
            AVG(value) AS average_value,
            MIN(value) AS minimum_value,
            MAX(value) AS maximum_value
        FROM vehicle_signals
        WHERE {where_clause}
        """,
        params,
    ).fetchone()

    if row is None or row["sample_count"] == 0:
        target = f" for vehicle {vehicle_id}" if vehicle_id else ""
        return {
            "answer": (
                f"No {signal_name} records were found{target} "
                "in the full recorded SUMO scenario."
            ),
            "row_count": 0,
            "vehicle_id": vehicle_id,
            "signal": signal_name,
        }

    if "hard braking" in text:
        braking = conn.execute(
            f"""
            SELECT COUNT(*) AS braking_count
            FROM vehicle_signals
            WHERE {where_clause}
              AND value < -1
            """,
            params,
        ).fetchone()

        lines = [
            "Recorded SUMO simulation hard-braking analysis.",
            f"Hard-braking samples (acceleration below -1 m/s²): {braking['braking_count']}.",
        ]

        if vehicle_id is not None:
            lines.append(f"Vehicle: {vehicle_id}.")
        else:
            lines.append("Scope: all vehicles in the recorded SUMO scenario.")

        lines.append(
            "Data provenance: recorded SUMO simulation telemetry. "
            "These are not live vehicle measurements or real CAN/ECU data."
        )

        return {
            "answer": "\n".join(lines),
            "row_count": braking["braking_count"],
            "vehicle_id": vehicle_id,
            "signal": signal_name,
        }

    lines = [
        f"Recorded SUMO simulation analysis: {signal_name}.",
        f"Samples: {row['sample_count']}.",
        f"Average: {round(row['average_value'], 3)} {unit}.",
        f"Minimum: {round(row['minimum_value'], 3)} {unit}.",
        f"Maximum: {round(row['maximum_value'], 3)} {unit}.",
    ]

    if vehicle_id is not None:
        lines.append(f"Vehicle: {vehicle_id}.")
    else:
        lines.append("Scope: all vehicles in the recorded SUMO scenario.")

    if signal_name == "acceleration":
        braking = conn.execute(
            f"""
            SELECT COUNT(*) AS braking_count
            FROM vehicle_signals
            WHERE {where_clause}
              AND value < -1
            """,
            params,
        ).fetchone()

        lines.append(
            f"Hard-braking samples (acceleration below -1 m/s²): "
            f"{braking['braking_count']}."
        )

    lines.append(
        "Data provenance: recorded SUMO simulation telemetry. "
        "These are not live vehicle measurements or real CAN/ECU data."
    )

    return {
        "answer": "\n".join(lines),
        "row_count": row["sample_count"],
        "vehicle_id": vehicle_id,
        "signal": signal_name,
    }

def answer_historical_question(question, context=None):
    """Answer supported historical questions, or return None to use normal flow."""
    text = question.lower()
    vehicle_id = _vehicle_id(question)

    # Resolve references to a previously discussed vehicle.
    if vehicle_id is None and context:
        previous_vehicles = context.get("last_vehicle_ids") or []

        refers_to_previous_vehicle = any(
            term in text
            for term in (
                "its",
                "it",
                "that vehicle",
                "this vehicle",
                "same vehicle",
                "that one",
                "same one",
            )
        )

        if refers_to_previous_vehicle and len(previous_vehicles) == 1:
            vehicle_id = str(previous_vehicles[0])

    start, end = _time_window(question)

    asks_before_warning = (
        "before" in text
        and any(word in text for word in ("battery", "overheating", "temperature warning"))
    )
    asks_adas = any(term in text for term in ("adas", "disengagement", "disengaged"))
    asks_warning = any(term in text for term in ("overheating", "battery warning", "temperature warning"))
    asks_fuel = any(term in text for term in ("fuel efficiency", "fuel economy", "efficiency drop"))
    asks_signal = any(term in text for term in ("battery temperature", "state of charge", "battery charge"))
    asks_can = any(
        term in text
        for term in (
            "can bus",
            "can-fd",
            "classic can",
            "can signal",
            "can data",
            "can telemetry",
            "can vehicle speed",
            "can speed",
            "can battery temperature",
            "engine rpm",
            "rpm",
            "accelerator pedal",
            "brake pressure",
        )
    )
    asks_someip = any(
        term in text
        for term in (
            "some/ip",
            "someip",
            "some ip",
            "some/ip signal",
            "some/ip data",
            "some/ip vehicle speed",
            "some/ip engine torque",
            "some/ip coolant temperature",
        )
    )
    asks_sumo = any(
        term in text
        for term in (
            "acceleration",
            "hard braking",
            "sumo",
            "simulation telemetry",
        )
    )

    if not (
        asks_before_warning
        or asks_adas
        or asks_warning
        or asks_fuel
        or asks_signal
        or asks_sumo
        or asks_can
        or asks_someip
    ):
        return None

    with telemetry_service.read_connection() as conn:
        if asks_sumo:
            result = _answer_recorded_sumo_question(
                conn,
                question,
                vehicle_id,
            )

            if result is not None:
                return result
        # "What happened before the battery overheating warning?"
        if asks_before_warning:
            clauses = ["event_type = ?"]
            params = ["battery_temperature_warning"]
            if vehicle_id is not None:
                clauses.append("vehicle_id = ?")
                params.append(vehicle_id)

            warning = conn.execute(
                f"""
                SELECT timestamp, vehicle_id, severity, source, details_json
                FROM vehicle_events
                WHERE {" AND ".join(clauses)}
                ORDER BY timestamp DESC
                LIMIT 1
                """,
                params,
            ).fetchone()

            if warning is None:
                return {
                    "answer": "No battery-temperature warning event was found in the local event history.",
                    "row_count": 0,
                }

            warning_time = warning["timestamp"]
            vid = warning["vehicle_id"]
            warning_dt = datetime.fromisoformat(warning_time.replace("Z", "+00:00"))
            lookback = (warning_dt - timedelta(hours=6)).isoformat(
                timespec="seconds"
            ).replace("+00:00", "Z")

            events = conn.execute(
                """
                SELECT timestamp, event_type, severity, source, details_json
                FROM vehicle_events
                WHERE vehicle_id = ? AND timestamp >= ? AND timestamp < ?
                ORDER BY timestamp ASC
                LIMIT 50
                """,
                (vid, lookback, warning_time),
            ).fetchall()

            signals = conn.execute(
                """
                SELECT timestamp, signal, value, unit, source
                FROM vehicle_signals
                WHERE vehicle_id = ? AND timestamp >= ? AND timestamp < ?
                ORDER BY timestamp DESC
                LIMIT 30
                """,
                (vid, lookback, warning_time),
            ).fetchall()

            try:
                details = json.loads(warning["details_json"] or "{}")
            except (ValueError, TypeError):
                details = {}

            lines = [
                f"Latest battery-temperature warning: vehicle {vid} at {warning_time}.",
                f"Severity: {warning['severity']}.",
            ]

            if details.get("temperature_c") is not None:
                lines.append(
                    f"The event details report {details['temperature_c']} °C."
                )

            if events:
                lines.append("Events in the preceding six hours:")
                for event in events:
                    lines.append(
                        f"- {event['timestamp']}: {event['event_type']} "
                        f"(severity: {event['severity']}, source: {event['source']})."
                    )
            else:
                lines.append("No earlier events were recorded in the six-hour lookback.")

            if signals:
                lines.append("Most recent recorded signals before the warning:")
                for signal in signals[:10]:
                    lines.append(
                        f"- {signal['timestamp']}: {signal['signal']} = "
                        f"{signal['value']} {signal['unit']} "
                        f"(source: {signal['source']})."
                    )
            else:
                lines.append("No signal samples were found before the warning.")

            sources = [warning["source"]] + [r["source"] for r in signals]
            lines.append(_source_note(sources))
            return {"answer": "\n".join(lines), "row_count": len(events) + len(signals) + 1}

        # ADAS and other historical events.
        if asks_adas or asks_warning:
            event_type = (
                "adas_disengagement"
                if asks_adas
                else "battery_temperature_warning"
            )

            clauses = ["event_type = ?"]
            params = [event_type]
            if vehicle_id is not None:
                clauses.append("vehicle_id = ?")
                params.append(vehicle_id)
            if start:
                clauses.append("timestamp >= ?")
                params.append(start)
            if end:
                clauses.append("timestamp < ?")
                params.append(end)

            rows = conn.execute(
                f"""
                SELECT timestamp, vehicle_id, event_type, severity, source, details_json
                FROM vehicle_events
                WHERE {" AND ".join(clauses)}
                ORDER BY timestamp DESC
                LIMIT 100
                """,
                params,
            ).fetchall()

            if not rows:
                period = " in the requested time range" if start else ""
                return {
                    "answer": f"No {event_type.replace('_', ' ')} events were found{period}.",
                    "row_count": 0,
                }

            lines = [f"Found {len(rows)} matching event(s):"]
            for row in rows:
                lines.append(
                    f"- {row['timestamp']}: vehicle {row['vehicle_id']}; "
                    f"{row['event_type']}; severity {row['severity']}; "
                    f"source {row['source']}."
                )
                try:
                    details = json.loads(row["details_json"] or "{}")
                except (ValueError, TypeError):
                    details = {}
                if details:
                    lines.append(f"  Details: {details}")

            lines.append(_source_note([r["source"] for r in rows]))
            return {"answer": "\n".join(lines), "row_count": len(rows)}

        # Fuel-efficiency, battery and CAN historical signals.
        signal_name = None

        if asks_fuel:
            signal_name = "fuel_efficiency"
        elif "battery temperature" in text:
            signal_name = "battery_temperature"
        elif "state of charge" in text or "battery charge" in text:
            signal_name = "state_of_charge"
        elif asks_can and ("engine rpm" in text or "rpm" in text):
            signal_name = "engine_rpm"
        elif asks_can and "accelerator pedal" in text:
            signal_name = "accelerator_pedal"
        elif asks_can and "brake pressure" in text:
            signal_name = "brake_pressure"
        elif asks_can and ("vehicle speed" in text or "can speed" in text):
            signal_name = "vehicle_speed"
        elif asks_someip and "engine torque" in text:
            signal_name = "engine_torque"
        elif asks_someip and "coolant temperature" in text:
            signal_name = "coolant_temperature"
        elif asks_someip and ("vehicle speed" in text or "speed" in text):
            signal_name = "vehicle_speed"

        if signal_name:
            signal_label, unit = SIGNALS[signal_name]
            clauses = ["signal = ?"]
            params = [signal_name]


            if asks_can:
                clauses.append("source = ?")
                params.append("can_simulator")

                if "can-fd" in text:
                    clauses.append(
                        "json_extract(metadata_json, '$.protocol') = ?"
                    )
                    params.append("CAN-FD")
                elif "classic can" in text:
                    clauses.append(
                        "json_extract(metadata_json, '$.protocol') = ?"
                    )
                    params.append("CAN")

            if asks_someip:
                clauses.append("source = ?")
                params.append("someip_simulator")

                clauses.append(
                    "json_extract(metadata_json, '$.protocol') = ?"
                )
                params.append("SOME/IP")

            if asks_someip:
                clauses.append("source = ?")
                params.append("someip_simulator")
            if asks_someip:
                clauses.append(
                    "json_extract(metadata_json, '$.protocol') = ?"
                )
                params.append("SOME/IP")

                if "can-fd" in text:
                    clauses.append(
                        "json_extract(metadata_json, '$.protocol') = ?"
                    )
                    params.append("CAN-FD")
                elif "classic can" in text:
                    clauses.append(
                        "json_extract(metadata_json, '$.protocol') = ?"
                    )
                    params.append("CAN")

            if vehicle_id is not None:
                clauses.append("vehicle_id = ?")
                params.append(vehicle_id)
            if start:
                clauses.append("timestamp >= ?")
                params.append(start)
            if end:
                clauses.append("timestamp < ?")
                params.append(end)

            rows = conn.execute(
                f"""
                SELECT timestamp, vehicle_id, value, unit, source
                FROM vehicle_signals
                WHERE {" AND ".join(clauses)}
                ORDER BY timestamp ASC
                LIMIT 10000
                """,
                params,
            ).fetchall()

            if not rows:
                return {
                    "answer": (
                        f"No {signal_label} measurements were found in the "
                        "local signal history for that selection."
                    ),
                    "row_count": 0,
                }

            values = [row["value"] for row in rows]
            first, last = rows[0], rows[-1]

            lines = [
                f"Historical {signal_label} analysis: {len(rows)} sample(s).",
                f"First sample: {first['value']} {unit} at {first['timestamp']} (vehicle {first['vehicle_id']}).",
                f"Last sample: {last['value']} {unit} at {last['timestamp']} (vehicle {last['vehicle_id']}).",
                f"Minimum: {min(values)} {unit}; maximum: {max(values)} {unit}.",
                f"Change from first to last sample: {round(last['value'] - first['value'], 3)} {unit}.",
            ]

            if signal_name == "fuel_efficiency":
                drops = [
                    (rows[i - 1]["value"] - rows[i]["value"], rows[i])
                    for i in range(1, len(rows))
                    if rows[i]["value"] < rows[i - 1]["value"]
                ]

                if drops:
                    drop, row = max(drops, key=lambda item: item[0])
                    lines.append(
                        f"Largest single-sample decrease: {round(drop, 3)} {unit} "
                        f"at {row['timestamp']} (vehicle {row['vehicle_id']})."
                    )
                else:
                    lines.append(
                        "No decrease between consecutive samples was detected."
                    )

            lines.append(_source_note([r["source"] for r in rows]))
            return {"answer": "\n".join(lines), "row_count": len(rows)}

    return None