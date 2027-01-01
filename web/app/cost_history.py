"""Actual cost and time of earlier remediation runs, by policy and repair model.

Shown in New remediation next to the batch ceiling (URLs x budget
per URL) so the cost of a batch can be judged before launching it. Only finished runs
that called models count: runs served from the verified cache cost nothing and would
understate the estimate. The estimate uses the runs of every project, so a new project has one too.
"""
from database import get_connection

FINISHED = ('accepted', 'completed', 'completed_with_warnings', 'failed', 'stopped')


def policy_history():
    """{policy: {model: {runs, cost, seconds}}} with mean cost (USD) and time (s) per URL."""
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT JSON_UNQUOTE(JSON_EXTRACT(model_config_json,'$.policy')) AS policy,"
            " JSON_UNQUOTE(JSON_EXTRACT(model_config_json,'$.id')) AS model,"
            " COUNT(*) AS runs, AVG(total_cost_usd) AS cost, AVG(execution_seconds) AS seconds"
            " FROM remediation_runs WHERE status IN (" + ','.join(['%s'] * len(FINISHED)) + ")"
            " AND total_cost_usd > 0 AND JSON_EXTRACT(model_config_json,'$.policy') IS NOT NULL"
            " GROUP BY policy, model", FINISHED)
        rows = cursor.fetchall()
    finally:
        cursor.close()
        connection.close()
    history = {}
    for row in rows:
        if row['policy'] in (None, 'null') or not row['model']:
            continue
        history.setdefault(row['policy'], {})[row['model']] = {
            'runs': int(row['runs']), 'cost': round(float(row['cost'] or 0), 4),
            'seconds': round(float(row['seconds'] or 0))}
    return history
