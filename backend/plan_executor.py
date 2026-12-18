"""Plan executor for VehicleGPT: runs validated query plans against SQLite.

This is the only place plans become SQL. Every statement here is written and
controlled by the application, aggregated inside SQLite (never loading whole
tables into memory), fully parameterized, and executed on a read-only
connection (see ``telemetry_service.read_connection``). Values from a query
plan reach SQL only as bound parameters — never as string interpolation.
"""

import telemetry_service
import planner


class UnsupportedIntentError(ValueError):
    """Raised when a plan intent has no executor."""


def execute(plan: dict) -> dict:
    """Execute a validated plan. Returns evidence dict with rows and meta.

    Caller is responsible for validating the plan (planner.plan_is_valid);
    this function re-checks intent + parameters defensively and raises
    UnsupportedIntentError for anything unexpected.
    """
    if not planner.plan_is_valid(plan):
        raise UnsupportedIntentError("Query plan failed validation.")

    intent = plan["intent"]

    with telemetry_service.read_connection() as connection:
        if intent == "count_vehicles":
            return _count_vehicles(connection, plan)
        if intent == "avg_speed_all":
            return _avg_speed_all(connection, plan)
        if intent == "max_speed_all":
            return _max_speed_all(connection, plan)
        if intent == "min_speed_all":
            return _min_speed_all(connection, plan)
        if intent == "speed_difference":
            return _speed_difference(connection, plan)
        if intent == "count_records":
            return _count_records(connection, plan)
        if intent in {
            "fastest_vehicle", "slowest_vehicle",
        }:
            return _extreme_vehicle(connection, plan)
        if intent == "vehicle_summary":
            return _vehicle_summary(connection, plan)
        if intent == "vehicle_speed":
            return _vehicle_speed(connection, plan)
        if intent == "vehicle_speed_at_time":
            return _vehicle_speed_at_time(connection, plan)
        if intent == "vehicle_record_count":
            return _vehicle_record_count(connection, plan)
        if intent == "compare_vehicle_speeds":
            return _compare_vehicle_speeds(connection, plan)
        if intent == "vehicles_speed_threshold":
            return _vehicles_speed_threshold(connection, plan)
        if intent == "acceleration_overview":
            return _acceleration_overview(connection, plan)
        if intent == "data_summary":
            return _data_summary(connection, plan)
        if intent == "congestion_overview":
            return _congestion_overview(connection, plan)
        if intent == "stop_start_analysis":
            return _stop_start_analysis(connection, plan)
        if intent == "vehicle_behavior_overview":
            return _vehicle_behavior_overview(connection, plan)
        if intent == "road_traffic_analysis":
            return _road_traffic_analysis(connection, plan)

    raise UnsupportedIntentError(f"No executor for intent {intent!r}.")


def _round(value, digits=2):
    return round(value, digits) if value is not None else None


# ---------------------------------------------------------------- fleet stats

def _count_vehicles(connection, plan):
    count = connection.execute(
        "SELECT COUNT(DISTINCT vehicle_id) FROM telemetry"
    ).fetchone()[0]
    return {"primary": {"vehicle_count": count}}


def _avg_speed_all(connection, plan):
    if plan.get("aggregate_scope") == "vehicles":
        row_avg = connection.execute(
            "SELECT ROUND(AVG(speed_kmh), 2) FROM telemetry"
        ).fetchone()[0]
        row = connection.execute("""
            SELECT COUNT(DISTINCT vehicle_id), ROUND(AVG(per_vehicle), 2)
            FROM (
                SELECT vehicle_id, AVG(speed_kmh) AS per_vehicle
                FROM telemetry
                GROUP BY vehicle_id
            )
        """).fetchone()
        return {
            "primary": {"average_speed_kmh": row[1], "scope": "vehicles",
                        "vehicle_count": row[0],
                        "row_average_speed_kmh": row_avg},
        }
    row = connection.execute("""
        SELECT COUNT(*), ROUND(AVG(speed_kmh), 2)
        FROM telemetry
    """).fetchone()
    return {
        "primary": {
            "average_speed_kmh": row[1],
            "scope": "rows",
            "record_count": row[0],
        },
    }


def _max_speed_all(connection, plan):
    row = connection.execute(
        "SELECT ROUND(MAX(speed_kmh), 2) FROM telemetry"
    ).fetchone()
    return {"primary": {"maximum_speed_kmh": row[0]}}


def _min_speed_all(connection, plan):
    row = connection.execute(
        "SELECT ROUND(MIN(speed_kmh), 2) FROM telemetry"
    ).fetchone()
    return {"primary": {"minimum_speed_kmh": row[0]}}


def _speed_difference(connection, plan):
    row = connection.execute("""
        SELECT ROUND(MAX(speed_kmh), 2), ROUND(AVG(speed_kmh), 2)
        FROM telemetry
    """).fetchone()
    maximum, average = row
    return {
        "primary": {
            "maximum_speed_kmh": maximum,
            "average_speed_kmh": average,
            "difference_kmh": _round(maximum - average) if maximum is not None and average is not None else None,
        },
    }


def _count_records(connection, plan):
    total = connection.execute(
        "SELECT COUNT(*) FROM telemetry"
    ).fetchone()[0]
    return {"primary": {"record_count": total}}


def _extreme_vehicle(connection, plan):
    order = "ASC" if plan["intent"] == "slowest_vehicle" else "DESC"
    label = "maximum" if order == "DESC" else "minimum"
    row = connection.execute(f"""
        SELECT vehicle_id, ROUND(MAX(speed_kmh), 2)
        FROM telemetry
        GROUP BY vehicle_id
        ORDER BY MAX(speed_kmh) {order}
        LIMIT 1
    """).fetchone()
    if row is None or row[0] is None:
        return {"primary": {}, "rows": []}
    return {
        "rows": [{"vehicle_id": row[0], f"{label}_speed_kmh": row[1]}],
        "primary": {"vehicle_id": row[0], f"{label}_speed_kmh": row[1]},
    }


# ------------------------------------------------------------- per-vehicle

def _vehicle_aggregate(connection, vehicle_ids, extra_select="", extra_label=""):
    placeholders = ", ".join("?" for _ in vehicle_ids)
    row = connection.execute(f"""
        SELECT vehicle_id,
               COUNT(*),
               ROUND(AVG(speed_kmh), 2),
               ROUND(MIN(speed_kmh), 2),
               ROUND(MAX(speed_kmh), 2)
               {extra_select}
        FROM telemetry
        WHERE vehicle_id IN ({placeholders})
        GROUP BY vehicle_id
    """, tuple(vehicle_ids)).fetchall()
    return [
        {
            "vehicle_id": r[0],
            "records": r[1],
            "average_speed_kmh": r[2],
            "minimum_speed_kmh": r[3],
            "maximum_speed_kmh": r[4],
            **({extra_label: r[5]} if extra_label else {}),
        }
        for r in row
    ]


def _vehicle_summary(connection, plan):
    vehicle_ids = plan["vehicle_ids"]
    placeholders = ", ".join("?" for _ in vehicle_ids)
    rows = connection.execute(f"""
        SELECT vehicle_id,
               COUNT(*),
               ROUND(AVG(speed_kmh), 2),
               ROUND(MAX(speed_kmh), 2),
               MIN(time_seconds),
               MAX(time_seconds),
               COUNT(DISTINCT road_id),
               COUNT(DISTINCT lane_id)
        FROM telemetry
        WHERE vehicle_id IN ({placeholders})
        GROUP BY vehicle_id
    """, tuple(vehicle_ids)).fetchall()

    result_rows = []
    for r in rows:
        result_rows.append({
            "vehicle_id": r[0],
            "records": r[1],
            "average_speed_kmh": r[2],
            "maximum_speed_kmh": r[3],
            "first_time_seconds": r[4],
            "last_time_seconds": r[5],
            "roads_count": r[6],
            "lanes_count": r[7],
        })
    return {"rows": result_rows, "requested": vehicle_ids}


def _vehicle_speed(connection, plan):
    rows = _vehicle_aggregate(connection, plan["vehicle_ids"])
    return {"rows": rows, "requested": plan["vehicle_ids"],
            "metric": plan.get("metric") or "average_speed"}


def _vehicle_speed_at_time(connection, plan):
    vehicle_id = plan["vehicle_ids"][0]
    t = float(plan["time_seconds"])
    row = connection.execute("""
        SELECT speed_kmh, time_seconds, road_id
        FROM telemetry
        WHERE vehicle_id = ?
          AND time_seconds BETWEEN ? AND ?
        ORDER BY ABS(time_seconds - ?)
        LIMIT 1
    """, (vehicle_id, t - 0.5, t + 0.5, t)).fetchone()
    if row is None:
        return {"rows": [], "primary": {}, "found": False,
                "vehicle_id": vehicle_id, "time_seconds": t}
    return {
        "rows": [{"speed_kmh": _round(row[0]), "time_seconds": row[1],
                  "road_id": row[2]}],
        "primary": {"speed_kmh": _round(row[0]), "time_seconds": row[1]},
        "found": True,
        "vehicle_id": vehicle_id,
        "requested_time_seconds": t,
    }


def _vehicle_record_count(connection, plan):
    rows = _vehicle_aggregate(connection, plan["vehicle_ids"])
    return {"rows": rows, "requested": plan["vehicle_ids"]}


def _compare_vehicle_speeds(connection, plan):
    rows = _vehicle_aggregate(connection, plan["vehicle_ids"])
    # keep requested order in the answer
    order = {vehicle_id: index for index, vehicle_id in enumerate(plan["vehicle_ids"])}
    rows.sort(key=lambda r: order.get(r["vehicle_id"], 9999))
    higher_by_average = None
    if len(rows) == 2:
        first, second = rows
        if first["average_speed_kmh"] is not None and second["average_speed_kmh"] is not None:
            higher_by_average = (
                first if first["average_speed_kmh"] > second["average_speed_kmh"]
                else second if second["average_speed_kmh"] > first["average_speed_kmh"]
                else None
            )
    return {
        "rows": rows,
        "requested": plan["vehicle_ids"],
        "higher_by_average": higher_by_average,
    }


def _vehicles_speed_threshold(connection, plan):
    threshold = float(plan["threshold_kmh"])
    operator = ">" if plan.get("direction", "above") == "above" else "<"
    hit_rows = connection.execute(f"""
        SELECT vehicle_id, COUNT(*), ROUND(MAX(speed_kmh), 2)
        FROM telemetry
        WHERE speed_kmh {operator} ?
        GROUP BY vehicle_id
        ORDER BY CAST(vehicle_id AS INTEGER), vehicle_id
    """, (threshold,)).fetchall()

    total_vehicles = len(hit_rows)
    total_fleet = connection.execute(
        "SELECT COUNT(DISTINCT vehicle_id) FROM telemetry"
    ).fetchone()[0]
    matches = [
        {"vehicle_id": r[0], "records": r[1], "peak_speed_kmh": r[2]}
        for r in hit_rows[: plan.get("limit", 10)]
    ]
    return {
        "rows": matches,
        "matched_vehicle_count": total_vehicles,
        "truncated": total_vehicles > len(matches),
        "threshold_kmh": threshold,
        "direction": plan.get("direction", "above"),
        "return_count": bool(plan.get("return_count")),
        "total_vehicles": total_fleet,
        "primary": {"threshold_kmh": threshold, "matched_vehicle_count": total_vehicles},
    }


# ------------------------------------------------------------- overviews




def _acceleration_overview(connection, plan):
    row = connection.execute("""
        SELECT COUNT(*),
               ROUND(AVG(acceleration_mps2), 3),
               ROUND(MIN(acceleration_mps2), 2),
               ROUND(MAX(acceleration_mps2), 2),
               ROUND(AVG(CASE WHEN acceleration_mps2 > 0
                              THEN acceleration_mps2 END), 3),
               ROUND(AVG(CASE WHEN acceleration_mps2 < 0
                              THEN acceleration_mps2 END), 3),
               SUM(CASE WHEN acceleration_mps2 < 0 THEN 1 ELSE 0 END),
               SUM(CASE WHEN acceleration_mps2 < -1.0 THEN 1 ELSE 0 END)
        FROM telemetry
    """).fetchone()

    (
        total, overall, minimum, maximum,
        accel_avg, brake_avg, braking, hard_braking
    ) = row

    return {
        "primary": {
            "record_count": total,
            "overall_acceleration_mps2": overall,
            "minimum_acceleration_mps2": minimum,
            "maximum_acceleration_mps2": maximum,
            "speeding_up_average_mps2": accel_avg,
            "braking_average_mps2": brake_avg,
            "braking_records": braking,
            "braking_share_pct": (
                _round(100.0 * braking / total, 1) if total else None
            ),
            "hard_braking_records": hard_braking,
            "hard_braking_share_pct": (
                _round(100.0 * hard_braking / total, 2)
                if total else None
            ),
        },
    }

              
def _data_summary(connection, plan):
    row = connection.execute("""
        SELECT COUNT(*),
               COUNT(DISTINCT vehicle_id),
               ROUND(AVG(speed_kmh), 2),
               ROUND(MIN(speed_kmh), 2),
               ROUND(MAX(speed_kmh), 2),
               MIN(time_seconds),
               MAX(time_seconds),
               COUNT(DISTINCT road_id),
               COUNT(DISTINCT lane_id),
               COUNT(DISTINCT road_id || '/' || lane_id)
        FROM telemetry
    """).fetchone()
    r = connection.execute("""
        SELECT ROUND(MIN(acceleration_mps2), 2), ROUND(MAX(acceleration_mps2), 2)
        FROM telemetry
    """).fetchone()
    return {
        "primary": {
            "record_count": row[0],
            "vehicle_count": row[1],
            "average_speed_kmh": row[2],
            "minimum_speed_kmh": row[3],
            "maximum_speed_kmh": row[4],
            "first_time_seconds": row[5],
            "last_time_seconds": row[6],
            "roads_count": row[7],
            "lanes_count": row[8],
            "road_lane_pairs": row[9],
            "acceleration_min_mps2": r[0],
            "acceleration_max_mps2": r[1],
        },
    }


def _congestion_overview(connection, plan):
    row = connection.execute("""
        SELECT COUNT(*),
               ROUND(AVG(speed_kmh), 2),
               SUM(CASE WHEN speed_kmh < 5 THEN 1 ELSE 0 END),
               SUM(CASE WHEN acceleration_mps2 < -1 THEN 1 ELSE 0 END),
               ROUND(AVG(CASE WHEN speed_kmh > 30 THEN speed_kmh END), 2)
        FROM telemetry
    """).fetchone()
    total, average, slow, braking, fast_avg = row
    return {
        "primary": {
            "record_count": total,
            "average_speed_kmh": average,
            "slow_records_under_5kmh": slow,
            "slow_share_pct": _round(100.0 * slow / total, 1) if total else None,
            "hard_braking_records_under_negative_1": braking,
            "braking_share_pct": _round(100.0 * braking / total, 1) if total else None,
            "average_speed_above_30kmh": fast_avg,
        },
    }

def _stop_start_analysis(connection, plan):
    limit = plan.get("limit", 5)

    rows = connection.execute("""
        WITH relevant_states AS (
            SELECT
                vehicle_id,
                time_seconds,
                CASE
                    WHEN speed_kmh <= 5 THEN 0
                    WHEN speed_kmh >= 10 THEN 1
                END AS driving_state
            FROM telemetry
            WHERE speed_kmh <= 5 OR speed_kmh >= 10
        ),
        state_history AS (
            SELECT
                vehicle_id,
                time_seconds,
                driving_state,
                LAG(driving_state) OVER (
                    PARTITION BY vehicle_id
                    ORDER BY time_seconds
                ) AS previous_state
            FROM relevant_states
        ),
        transitions AS (
            SELECT
                vehicle_id,
                SUM(
                    CASE
                        WHEN previous_state IS NOT NULL
                         AND driving_state != previous_state
                        THEN 1 ELSE 0
                    END
                ) AS transition_count
            FROM state_history
            GROUP BY vehicle_id
        ),
        vehicle_stats AS (
            SELECT
                vehicle_id,
                COUNT(*) AS records,
                ROUND(AVG(speed_kmh), 2) AS average_speed_kmh,
                SUM(CASE WHEN speed_kmh <= 5 THEN 1 ELSE 0 END)
                    AS low_speed_records,
                SUM(CASE WHEN acceleration_mps2 < -1 THEN 1 ELSE 0 END)
                    AS hard_braking_records
            FROM telemetry
            GROUP BY vehicle_id
        )
        SELECT
            s.vehicle_id,
            s.records,
            s.average_speed_kmh,
            s.low_speed_records,
            ROUND(100.0 * s.low_speed_records / s.records, 1),
            s.hard_braking_records,
            ROUND(100.0 * s.hard_braking_records / s.records, 2),
            COALESCE(t.transition_count, 0)
        FROM vehicle_stats AS s
        LEFT JOIN transitions AS t ON t.vehicle_id = s.vehicle_id
        WHERE s.records >= 10
        ORDER BY
            COALESCE(t.transition_count, 0) DESC,
            s.low_speed_records * 1.0 / s.records DESC,
            s.hard_braking_records DESC,
            s.records DESC,
            s.vehicle_id
        LIMIT ?
    """, (limit,)).fetchall()

    result_rows = [
        {
            "vehicle_id": row[0],
            "records": row[1],
            "average_speed_kmh": row[2],
            "low_speed_records": row[3],
            "low_speed_share_pct": row[4],
            "hard_braking_records": row[5],
            "hard_braking_share_pct": row[6],
            "transition_count": row[7],
        }
        for row in rows
    ]

    return {
        "rows": result_rows,
        "primary": {
            "candidate_count": len(result_rows),
            "minimum_records_per_vehicle": 10,
            "low_speed_threshold_kmh": 5,
            "moving_speed_threshold_kmh": 10,
            "hard_braking_threshold_mps2": -1,
        },
    }
def _vehicle_behavior_overview(connection, plan):
    """Combine existing, database-grounded behavior indicators."""

    summary = _data_summary(connection, plan)
    acceleration = _acceleration_overview(connection, plan)
    congestion = _congestion_overview(connection, plan)
    stop_start = _stop_start_analysis(connection, {"limit": 5})

    return {
        "primary": {
            "summary": summary.get("primary", {}),
            "acceleration": acceleration.get("primary", {}),
            "congestion": congestion.get("primary", {}),
            "stop_start": stop_start.get("primary", {}),
        },
        "rows": stop_start.get("rows", []),
    }
def _road_traffic_analysis(connection, plan):
    """Rank roads by recorded speed and low-speed observation share."""
    limit = plan.get("limit", 5)

    rows = connection.execute("""
        SELECT
            road_id,
            COUNT(*) AS records,
            ROUND(AVG(speed_kmh), 2) AS average_speed_kmh,
            SUM(CASE WHEN speed_kmh < 5 THEN 1 ELSE 0 END)
                AS low_speed_records,
            ROUND(
                100.0 * SUM(CASE WHEN speed_kmh < 5 THEN 1 ELSE 0 END)
                / COUNT(*),
                1
            ) AS low_speed_share_pct
        FROM telemetry
        WHERE road_id IS NOT NULL
          AND TRIM(road_id) != ''
        GROUP BY road_id
        HAVING COUNT(*) >= 10
        ORDER BY average_speed_kmh ASC, records DESC, road_id ASC
        LIMIT ?
    """, (limit,)).fetchall()

    slowest_roads = [
        {
            "road_id": row[0],
            "records": row[1],
            "average_speed_kmh": row[2],
            "low_speed_records": row[3],
            "low_speed_share_pct": row[4],
        }
        for row in rows
    ]

    low_speed_rows = connection.execute("""
        SELECT
            road_id,
            COUNT(*) AS records,
            ROUND(AVG(speed_kmh), 2) AS average_speed_kmh,
            SUM(CASE WHEN speed_kmh < 5 THEN 1 ELSE 0 END)
                AS low_speed_records,
            ROUND(
                100.0 * SUM(CASE WHEN speed_kmh < 5 THEN 1 ELSE 0 END)
                / COUNT(*),
                1
            ) AS low_speed_share_pct
        FROM telemetry
        WHERE road_id IS NOT NULL
          AND TRIM(road_id) != ''
        GROUP BY road_id
        HAVING COUNT(*) >= 10
        ORDER BY
            low_speed_share_pct DESC,
            records DESC,
            road_id ASC
        LIMIT ?
    """, (limit,)).fetchall()

    highest_low_speed_share = [
        {
            "road_id": row[0],
            "records": row[1],
            "average_speed_kmh": row[2],
            "low_speed_records": row[3],
            "low_speed_share_pct": row[4],
        }
        for row in low_speed_rows
    ]

    return {
        "primary": {
            "minimum_records_per_road": 10,
            "low_speed_threshold_kmh": 5,
        },
        "rows": slowest_roads,
        "slowest_roads": slowest_roads,
        "highest_low_speed_share": highest_low_speed_share,
    }
