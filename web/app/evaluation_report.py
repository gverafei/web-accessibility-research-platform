"""Context of the evaluation report (A11yResearch / SoftwareX report page).

The query and Tranco quality blocks are ported from
version 1.0.0 web/app/routes/experiments.py (experiment_report);
the per-page panels keep the harness evidence (capture_report.details:
findings and the automatic visual verdict).
"""
import json
import math
import os

from axe_metrics import project_wcag
from database import get_connection
from evaluation_analysis import build_experiment_analysis
from result_portability import normalize_url
from settings import as_bool, get_settings
from tranco_sampling import plan_failed_replacements


def report_context(experiment_id, harness_root=None, connect=None):
    """Return the template context, or None when the evaluation does not exist."""
    conn = (connect or get_connection)()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM experiments WHERE id = %s", (experiment_id,))
    experiment = cursor.fetchone()
    if not experiment:
        cursor.close()
        conn.close()
        return None
    experiment["include_wave"] = False
    cursor.execute("""
        SELECT r.*, COALESCE(r.display_name, o.display_name, o.observation_key, r.url) AS display_url,
               o.relative_path, o.pair_key, o.condition_label, o.stratum,
               o.expected_label
        FROM experiment_results r
        LEFT JOIN dataset_observations o ON o.id = r.dataset_observation_id
        WHERE r.experiment_id = %s
        ORDER BY r.id ASC
    """, (experiment_id,))
    results = cursor.fetchall()
    cursor.execute("SELECT * FROM experiment_environment WHERE experiment_id = %s ORDER BY id DESC LIMIT 1",
                   (experiment_id,))
    environment = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) AS total FROM experiment_environment WHERE experiment_id = %s",
                   (experiment_id,))
    environment_count = int((cursor.fetchone() or {}).get("total") or 0)
    if not environment:
        cursor.execute("""
            SELECT ee.* FROM experiment_results r
            JOIN experiment_environment ee ON ee.experiment_id = COALESCE(r.source_experiment_id, r.experiment_id)
            WHERE r.experiment_id = %s ORDER BY ee.id DESC LIMIT 1""", (experiment_id,))
        environment = cursor.fetchone()
        cursor.execute("""
            SELECT COUNT(DISTINCT ee.experiment_id) AS total FROM experiment_results r
            JOIN experiment_environment ee ON ee.experiment_id = COALESCE(r.source_experiment_id, r.experiment_id)
            WHERE r.experiment_id = %s""", (experiment_id,))
        environment_count = int((cursor.fetchone() or {}).get("total") or 0)
    # Method metadata belongs to each URL, because a
    # combined evaluation mixes pages acquired under different environments.
    cursor.execute("""
        SELECT ee.* FROM experiment_environment ee
        JOIN (SELECT DISTINCT COALESCE(r.source_experiment_id, r.experiment_id) AS origin
              FROM experiment_results r WHERE r.experiment_id = %s) o ON o.origin = ee.experiment_id
        ORDER BY ee.id""", (experiment_id,))
    environments = {row["experiment_id"]: row for row in cursor.fetchall()}
    for item in results:
        item["environment"] = environments.get(item.get("source_experiment_id") or item.get("experiment_id")) or environment
    # Remediation runs started from these pages (New remediation, extension).
    cursor.execute("""
        SELECT rr.id, rr.source_result_id, rr.status, rr.total_cost_usd, rr.execution_seconds
        FROM remediation_runs rr JOIN experiment_results r ON r.id = rr.source_result_id
        WHERE r.experiment_id = %s ORDER BY rr.id""", (experiment_id,))
    runs_by_result = {}
    for run in cursor.fetchall():
        if run.get("source_result_id") is not None:
            runs_by_result.setdefault(run["source_result_id"], []).append(run)

    tranco_sample = None
    tranco_quality = None
    tranco_recovery = False
    tranco_active_stratum = None
    pending = experiment["status"] in {"queued", "running"}
    if experiment.get("source_type") == "tranco":
        cursor.execute("SELECT * FROM tranco_samples WHERE experiment_id=%s", (experiment_id,))
        tranco_sample = cursor.fetchone()
        if tranco_sample:
            for key in ("strata", "candidates"):
                if isinstance(tranco_sample.get(key), str):
                    tranco_sample[key] = json.loads(tranco_sample[key])
            tranco_recovery = any(
                int(candidate.get("retry_count") or 0) > 0
                or candidate.get("role") in {"excluded_failed", "selected_replacement"}
                for candidate in tranco_sample.get("candidates") or []
            )
            if pending:
                stored_urls = {item["url"] for item in results}
                pending_url = next(
                    (url.strip() for url in experiment["urls"].splitlines()
                     if url.strip() and url.strip() not in stored_urls),
                    None,
                )
                active_candidate = next(
                    (candidate for candidate in tranco_sample.get("candidates") or []
                     if candidate.get("url") == pending_url),
                    None,
                )
                if active_candidate:
                    tranco_active_stratum = (
                        active_candidate.get("stratum_name")
                        or active_candidate.get("stratum")
                    )
            active_roles = {"selected", "selected_replacement"}
            selected_by_url = {
                normalize_url(candidate["url"]): candidate
                for candidate in tranco_sample.get("candidates") or []
                if candidate.get("role") in active_roles
            }
            results_by_url = {
                normalize_url(item.get("url")): item for item in results
            }
            ordered_strata = sorted(tranco_sample.get("strata") or [],
                                    key=lambda row: int(row.get('rank_min') or 0))
            stratum_design = {stratum.get("label"): dict(stratum, order=index)
                              for index, stratum in enumerate(ordered_strata, 1)}
            for item in results:
                candidate = selected_by_url.get(normalize_url(item.get("url"))) or {}
                design = stratum_design.get(candidate.get("stratum")) or {}
                item["tranco_rank"] = candidate.get("rank")
                item["tranco_stratum_id"] = candidate.get("stratum")
                item["tranco_stratum"] = design.get("display_name") or candidate.get("stratum_name") or candidate.get("stratum")
                item["tranco_stratum_order"] = design.get("order")
                item["tranco_frame_count"] = design.get("frame_count")
                item["tranco_selected_count"] = design.get("selected_count")
            strata_quality = []
            for stratum in tranco_sample.get("strata") or []:
                if int(stratum.get("selected_count") or 0) == 0:
                    continue
                stratum_candidates = [
                    candidate for candidate in tranco_sample.get("candidates") or []
                    if candidate.get("stratum") == stratum.get("label")
                ]
                active = [
                    candidate for candidate in stratum_candidates
                    if candidate.get("role") in active_roles
                ]
                completed = sum(
                    results_by_url.get(normalize_url(candidate.get("url")), {}).get("status") == "completed"
                    for candidate in active
                )
                failed = sum(
                    results_by_url.get(normalize_url(candidate.get("url")), {}).get("status") == "failed"
                    for candidate in active
                )
                excluded = sum(
                    candidate.get("role") == "excluded_failed"
                    for candidate in stratum_candidates
                )
                controlled_retries = sum(
                    int(candidate.get("retry_count") or 0)
                    for candidate in stratum_candidates
                )
                replacement_completed = sum(
                    candidate.get("role") == "selected_replacement"
                    and results_by_url.get(
                        normalize_url(candidate.get("url")), {}
                    ).get("status") == "completed"
                    for candidate in stratum_candidates
                )
                strata_quality.append({
                    **stratum,
                    "completed": completed,
                    "domains_evaluated": completed + excluded + failed,
                    "excluded": excluded,
                    "controlled_retries": controlled_retries,
                    "replacement_share": round(
                        100 * replacement_completed / completed, 1
                    ) if completed else 0,
                })
            failed_urls = {
                item.get("url") for item in results if item.get("status") == "failed"
            }
            retryable = sum(
                candidate.get("role") in active_roles
                and candidate.get("url") in failed_urls
                and int(candidate.get("retry_count") or 0) < 1
                for candidate in tranco_sample.get("candidates") or []
            )
            tranco_quality = {
                "strata": strata_quality,
                "retryable": retryable,
                "replaceable": len(plan_failed_replacements(
                    tranco_sample.get("candidates") or [], failed_urls
                )),
                "excluded": sum(
                    candidate.get("role") == "excluded_failed"
                    for candidate in tranco_sample.get("candidates") or []
                ),
                "target_size": sum(
                    int(stratum.get("selected_count") or 0)
                    for stratum in tranco_sample.get("strata") or []
                ),
                "initial_excluded": sum(
                    candidate.get("role") == "excluded_failed" and not candidate.get("replaces")
                    for candidate in tranco_sample.get("candidates") or []
                ),
                "reserve_failures": sum(
                    candidate.get("role") == "excluded_failed" and bool(candidate.get("replaces"))
                    for candidate in tranco_sample.get("candidates") or []
                ),
                "replacements_used": sum(
                    bool(candidate.get("replaces"))
                    for candidate in tranco_sample.get("candidates") or []
                ),
                "controlled_retries": sum(
                    int(candidate.get("retry_count") or 0)
                    for candidate in tranco_sample.get("candidates") or []
                ),
            }
            population_size = sum(int(stratum.get("frame_count") or 0) for stratum in strata_quality)
            if target_size := sum(int(stratum.get("selected_count") or 0) for stratum in strata_quality):
                finite_correction = math.sqrt((population_size - target_size) / (population_size - 1)) if population_size > 1 else 1
                tranco_quality["worst_case_margin_95"] = round(100 * 1.96 * math.sqrt(.25 / target_size) * finite_correction, 2)
            else:
                tranco_quality["worst_case_margin_95"] = None
            tranco_quality["population_size"] = population_size
            active_failed = sum(
                candidate.get("role") in active_roles
                and candidate.get("url") in failed_urls
                for candidate in tranco_sample.get("candidates") or []
            )
            tranco_quality["reserve_exhausted"] = max(
                0,
                active_failed
                - tranco_quality["retryable"]
                - tranco_quality["replaceable"],
            )
            target_size = tranco_quality["target_size"]
            initial_failures = sum(
                not candidate.get("replaces")
                and (candidate.get("role") == "excluded_failed" or (
                    candidate.get("role") == "selected"
                    and results_by_url.get(normalize_url(candidate.get("url")), {}).get("status") == "failed"
                ))
                for candidate in tranco_sample.get("candidates") or []
            )
            tranco_quality["initial_yield_percent"] = round(
                100 * (target_size - initial_failures) / target_size, 1
            ) if target_size else None
            if sum(item["completed"] for item in strata_quality) < target_size:
                # A requested census with nonresponse must not display a
                # zero sampling margin as though every domain was observed.
                tranco_quality["worst_case_margin_95"] = None


    for item in results:
        for key in ("semantic_findings", "acquisition_signals"):
            value = item.get(key)
            if isinstance(value, str):
                try:
                    item[key] = json.loads(value)
                except Exception:
                    item[key] = []
            elif value is None:
                item[key] = []
        item["remediation_runs"] = runs_by_result.get(item["id"], [])
    cursor.close()
    conn.close()

    report_settings = get_settings()
    results = [project_wcag(row) for row in results]
    # Harness evidence per page: Axe/Lighthouse findings and the visual verdict.
    from capture_report import details
    summary = details(results, harness_root or os.getenv("HARNESS_ROOT", "/data/harness"))
    analysis = build_experiment_analysis(results)
    return dict(
        experiment=experiment,
        results=results,
        summary=summary,
        environment=environment,
        environment_count=environment_count,
        analysis=analysis,
        show_axe_best_practices=as_bool(report_settings["axe_include_best_practices"]),
        show_axe_failed_rules=as_bool(report_settings["show_axe_failed_rules"]),
        show_axe_needs_review=as_bool(report_settings["show_axe_needs_review"]),
        show_axe_densities=as_bool(report_settings["show_axe_densities"]),
        chart_labels=[item.get("display_url") or item["url"] for item in results],
        axe_values=[item["axe_violations"] or 0 for item in results],
        lighthouse_values=[item["lighthouse_score"] or 0 for item in results],
        severity_totals={key: sum(item["axe_" + key] or 0 for item in results)
                         for key in ("critical", "serious", "moderate", "minor")},
        semantic_counts={"low": 0, "medium": 0, "high": 0},
        semantic_category_labels=[],
        semantic_category_values=[],
        wave_category_totals=analysis.get("wave_categories", {}),
        execution_values=[round(item["execution_seconds"] or 0, 2) for item in results],
        dom_values=[item["dom_nodes"] or 0 for item in results],
        image_values=[item["images"] or 0 for item in results],
        tranco_sample=tranco_sample,
        tranco_quality=tranco_quality,
        tranco_recovery=tranco_recovery,
        tranco_active_stratum=tranco_active_stratum,
    )
