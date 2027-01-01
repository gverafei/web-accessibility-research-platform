import json
import platform
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from database import get_connection
from settings import evaluator_runtime_config, get_settings
from result_portability import clone_result, normalize_url
from tranco_sampling import (
    TrancoImportError, classify_failure, extend_ordered_reserves,
    fetch_pinned_standard_list, parse_tranco, plan_failed_replacements,
    plan_failed_retries,
)


def now_local(app):
    return datetime.now(ZoneInfo(get_settings()["app_timezone"])).replace(tzinfo=None)


def request_evaluation(app, payload, attempts=3):
    """Survive a transient evaluator restart without failing the whole experiment."""
    last_error = None
    for attempt in range(attempts):
        try:
            response = requests.post(
                f"{app.config['EVALUATOR_URL']}/evaluate",
                json=payload,
                timeout=900,
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            last_error = error
            if attempt + 1 < attempts:
                time.sleep(5)
    raise last_error


# Tranco studies (SoftwareX): attempts and same-stratum recovery.
def begin_tranco_attempt(cursor, experiment_id, url, started_at):
    """Persist the start before navigation so interrupted attempts remain visible."""
    cursor.execute(
        "SELECT COALESCE(MAX(attempt_number), 0) AS number FROM tranco_attempts "
        "WHERE experiment_id=%s AND url=%s",
        (experiment_id, url),
    )
    number = cursor.fetchone()["number"] + 1
    cursor.execute(
        """INSERT INTO tranco_attempts
           (experiment_id,url,attempt_number,status,started_at)
           VALUES (%s,%s,%s,'running',%s)""",
        (experiment_id, url, number, started_at),
    )
    return cursor.lastrowid


def finish_tranco_attempt(cursor, attempt_id, item, wall_seconds, completed_at):
    if attempt_id is None:
        return
    status = "completed" if item.get("status") == "completed" else "failed"
    error = item.get("error") if status == "failed" else None
    cursor.execute(
        """UPDATE tranco_attempts SET status=%s, completed_at=%s,
           wall_seconds=%s, evaluator_seconds=%s, error_category=%s,
           error_message=%s WHERE id=%s""",
        (
            status, completed_at, wall_seconds, item.get("execution_seconds"),
            classify_failure(error) if error else None, error, attempt_id,
        ),
    )


def record_evaluator_interruption(cursor, experiment_id, attempt_id, error, wall_seconds, completed_at):
    """Keep service outages separate from website evaluation failures."""
    if attempt_id is not None:
        cursor.execute(
            """UPDATE tranco_attempts SET status='interrupted',
               completed_at=%s,wall_seconds=%s,
               error_category='service_interruption',
               error_message=%s WHERE id=%s""",
            (completed_at, wall_seconds, str(error), attempt_id),
        )
    cursor.execute(
        "UPDATE experiments SET status='queued' WHERE id=%s AND status='running'",
        (experiment_id,),
    )


def advance_tranco_recovery(cursor, experiment):
    """Queue the next deterministic retry/replacement cycle for a Tranco study."""
    if experiment.get("source_type") != "tranco":
        return False
    experiment_id = experiment["id"]
    cursor.execute(
        "SELECT * FROM tranco_samples WHERE experiment_id=%s FOR UPDATE",
        (experiment_id,),
    )
    sample = cursor.fetchone()
    candidates = sample.get("candidates") if sample else []
    if isinstance(candidates, str):
        candidates = json.loads(candidates)
    stored_strata = sample.get("strata") if sample else []
    if isinstance(stored_strata, str):
        stored_strata = json.loads(stored_strata)
    definitions = tuple(
        (item["label"], item["display_name"], item["rank_min"], item["rank_max"])
        for item in stored_strata
    )
    cursor.execute(
        "SELECT * FROM experiment_results WHERE experiment_id=%s AND status='failed' ORDER BY id",
        (experiment_id,),
    )
    failed_rows = cursor.fetchall()
    if not failed_rows:
        return False
    failed_by_url = {row["url"]: row for row in failed_rows}

    retries = plan_failed_retries(candidates, failed_by_url)
    if retries:
        for candidate in retries:
            row = failed_by_url[candidate["url"]]
            candidate["retry_count"] = 1
            candidate["last_failure_message"] = row.get("error_message")
            cursor.execute("DELETE FROM experiment_results WHERE id=%s", (row["id"],))
        cursor.execute(
            "UPDATE tranco_samples SET candidates=%s WHERE experiment_id=%s",
            (json.dumps(candidates), experiment_id),
        )
        cursor.execute(
            "UPDATE experiments SET status='queued', completed_at=NULL WHERE id=%s",
            (experiment_id,),
        )
        return True

    replacements = plan_failed_replacements(candidates, failed_by_url)
    active_failed = [
        candidate for candidate in candidates
        if candidate.get("role") in {"selected", "selected_replacement"}
        and candidate.get("url") in failed_by_url
    ]
    if len(replacements) < len(active_failed):
        covered = {failed.get("url") for failed, _reserve in replacements}
        exhausted_strata = {
            candidate.get("stratum") for candidate in active_failed
            if candidate.get("url") not in covered
        }
        # A census of a stratum leaves no unseen reserve. Finish with the
        # unmet target visible, rather than downloading the same list again.
        frame_counts = {item["label"]: int(item.get("frame_count") or 0)
                        for item in stored_strata}
        expandable_strata = {
            label for label in exhausted_strata
            if not frame_counts.get(label) or len({
                item["domain"] for item in candidates if item.get("stratum") == label
            }) < frame_counts[label]
        }
        if expandable_strata:
            try:
                list_bytes, filename = fetch_pinned_standard_list(sample["list_id"])
                ranking, metadata = parse_tranco(list_bytes, filename)
                if metadata["list_sha256"] != sample["list_sha256"]:
                    raise TrancoImportError("The pinned Tranco list digest changed.")
                extend_ordered_reserves(
                    ranking, sample["list_id"], sample["sampling_seed"], candidates,
                    expandable_strata, strata_definitions=definitions,
                )
                replacements = plan_failed_replacements(candidates, failed_by_url)
            except TrancoImportError:
                # A list retrieval problem remains an error, not pool exhaustion.
                raise
    if not replacements:
        return False
    urls = [value.strip() for value in experiment["urls"].splitlines() if value.strip()]
    for failed_candidate, reserve in replacements:
        failed_url = failed_candidate["url"]
        failed_row = failed_by_url[failed_url]
        cursor.execute("DELETE FROM experiment_results WHERE id=%s", (failed_row["id"],))
        urls = [reserve["url"] if value == failed_url else value for value in urls]
        failed_candidate["role"] = "excluded_failed"
        failed_candidate["exclusion_reason"] = (
            failed_row.get("error_message") or "evaluation_failed"
        )
        failed_candidate["exclusion_category"] = classify_failure(
            failed_row.get("error_message")
        )
        failed_candidate["replaced_by"] = reserve["url"]
        reserve["role"] = "selected_replacement"
        reserve["replaces"] = failed_url
    cursor.execute(
        "UPDATE tranco_samples SET candidates=%s WHERE experiment_id=%s",
        (json.dumps(candidates), experiment_id),
    )
    cursor.execute(
        "UPDATE experiments SET urls=%s, status='queued', completed_at=NULL WHERE id=%s",
        ("\n".join(urls), experiment_id),
    )
    return True


def pending_evaluation_urls(urls, existing_results):
    """Resume only URLs without a stored result, including stored failures.

    A controlled retry removes its failed result before re-queuing it. Without
    this check, every worker restart silently reevaluates old failures first.
    """
    return [url for url in urls if url not in existing_results]


def discard_interrupted(cursor, experiment, existing_results):
    """Forget pages whose verification was cut by a restart, so that they are acquired again.

    A page is stored before it is verified: without this it would stay completed and without a verdict."""
    if not experiment.get('verify_acquisitions'):
        return
    from accessibility_taxonomy.inventory import discard_acquired
    for url, row in list(existing_results.items()):
        if (row.get('status'), row.get('provenance'), row.get('acquisition_verification')) == ('completed', 'fresh', None):
            cursor.execute("DELETE FROM experiment_results WHERE id=%s", (row['id'],))
            discard_acquired(row.get('source_snapshot_path'))
            del existing_results[url]


def frozen_evidence_complete(row, raw_root='/results/raw'):
    """A stored capture is reusable only if every file the harness replays still exists.

    The source snapshot, the screenshot, its resource package and every viewport
    segment are required: a capture whose files were deleted (for example, after
    a cleanup) would otherwise be cloned with empty paths and fail later.
    """
    root = Path(raw_root).resolve()

    def present(value):
        if not value:
            return False
        path = Path(value).resolve()
        return path.is_relative_to(root) and path.is_file()

    screenshot = row.get('screenshot_path')
    if not (present(row.get('source_snapshot_path')) and present(screenshot)
            and present(f'{screenshot}.resources.json')):
        return False
    descriptor = Path(f'{screenshot}.segments.json')
    if descriptor.exists():
        try:
            segments = json.loads(descriptor.read_bytes()).get('segments') or []
        except (OSError, ValueError):
            return False
        for segment in segments:
            path = Path(segment.get('path') or '')
            if not path.is_absolute():
                path = Path(screenshot).parent / path
            if not present(path):
                return False
    return True


def reuse_frozen_evaluation(cursor, experiment, url, raw_root='/results/raw'):
    """Copy a compatible observation without changing its date or source evidence.

    Tries the most recent compatible captures in order and reuses the first
    whose frozen evidence is complete; with none, the page is captured live.
    """
    if not experiment.get('reuse_cached_results') or not experiment.get('evaluation_signature'):
        return None
    cursor.execute(
        """SELECT r.* FROM experiment_results r
           JOIN experiments e ON e.id = r.experiment_id
           WHERE r.normalized_url = %s AND r.status = 'completed'
             AND e.evaluation_signature = %s AND e.id <> %s
             AND e.source_type = 'url'
             AND e.axe_include_best_practices = %s
             AND e.project_id = (SELECT p.project_id FROM experiments p WHERE p.id = %s)
           ORDER BY COALESCE(r.evaluated_at, r.created_at) DESC, r.id DESC
           LIMIT 20""",
        (normalize_url(url), experiment['evaluation_signature'], experiment['id'],
         bool(experiment.get('axe_include_best_practices')), experiment['id']),
    )
    for cached in cursor.fetchall():
        if frozen_evidence_complete(cached, raw_root):
            # Keep the submitted spelling so restart checks recognize this URL.
            return clone_result(cursor, dict(cached, url=url), experiment['id'], 'cache')
    return None


def store_result(cursor, experiment_id, item, created_at, observation=None):
    if item.get("status") != "completed":
        cursor.execute(
            """
            INSERT INTO experiment_results (
                experiment_id, url, normalized_url, status, provenance, error_message,
                execution_seconds, evaluated_at, created_at
            ) VALUES (%s, %s, %s, %s, 'fresh', %s, %s, %s, %s)
            """,
            (
                experiment_id, item.get("url"), normalize_url(item.get("url")), "failed",
                item.get("error"), item.get("execution_seconds"), created_at, created_at,
            ),
        )
        failed_id = cursor.lastrowid  # the caller removes this row when the page is acquired again
        if item.get('failure_kind'):
            cursor.execute('UPDATE experiment_results SET acquisition_signals=%s WHERE id=%s',
                (json.dumps([item['failure_kind'], 'retryable' if item.get('retryable') else 'review_required']), failed_id))
        if item.get('screenshot_path'):
            # The evaluation keeps blocked pages: evidence without metrics. The page stays failed, so
            # no analysis counts it and it cannot be remediated.
            acquisition = item.get('acquisition') or {}
            cursor.execute('''UPDATE experiment_results SET screenshot_path=%s, screenshot_mode=%s, captured_url=%s,
                page_title=%s, acquisition_signals=%s, source_snapshot_path=%s, response_source_path=%s WHERE id=%s''',
                (item['screenshot_path'], item.get('screenshot_mode'), acquisition.get('captured_url'),
                 acquisition.get('page_title'), json.dumps(acquisition.get('signals', [])),
                 item.get('source_snapshot_path'), item.get('response_source_path'), failed_id))
        if observation:
            attach_dataset_provenance(cursor, failed_id, observation)
        return failed_id

    from accessibility_taxonomy.inventory import acquired_inventory
    acquired_inventory(item)
    semantic = item.get("semantic", {})
    metrics = item.get("html_metrics", {})
    load = item.get("load_metadata", {})
    cursor.execute(
        """
        INSERT INTO experiment_results (
            experiment_id, url, status,
            axe_violations, axe_critical, axe_serious, axe_moderate, axe_minor,
            axe_failed_rules, axe_critical_rules, axe_serious_rules,
            axe_moderate_rules, axe_minor_rules, axe_needs_review, axe_needs_review_rules,
            axe_best_practice_issues, axe_best_practice_rules,
            axe_wcag_violations, axe_wcag_critical, axe_wcag_serious,
            axe_wcag_moderate, axe_wcag_minor, axe_wcag_failed_rules, axe_wcag_needs_review,
            lighthouse_score,
            semantic_status, semantic_risk_level, semantic_summary, semantic_findings,
            semantic_input_tokens, semantic_output_tokens, semantic_total_tokens, semantic_cost_usd,
            cost_incurred_usd,
            html_size, dom_nodes, images, images_without_alt, links, buttons,
            forms, inputs, headings, h1_count, language_declared,
            has_main_landmark, has_nav_landmark, has_header_landmark, has_footer_landmark,
            execution_seconds, network_idle_reached, lazy_scroll_steps,
            dom_stable, dom_stability_wait_ms, screenshot_path, screenshot_mode,
            captured_url, page_title, acquisition_signals, source_snapshot_path, response_source_path,
            axe_raw_path, lighthouse_raw_path, semantic_raw_path,
            normalized_url, provenance, evaluated_at, created_at
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, CAST(%s AS JSON), %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, CAST(%s AS JSON), %s, %s,
            %s, %s, %s, %s, %s, %s, %s
        )
        """,
        (
            experiment_id, item.get("url"), "completed",
            item.get("axe", {}).get("violations", 0),
            item.get("axe", {}).get("critical", 0),
            item.get("axe", {}).get("serious", 0),
            item.get("axe", {}).get("moderate", 0),
            item.get("axe", {}).get("minor", 0),
            item.get("axe", {}).get("failed_rules", 0),
            item.get("axe", {}).get("critical_rules", 0),
            item.get("axe", {}).get("serious_rules", 0),
            item.get("axe", {}).get("moderate_rules", 0),
            item.get("axe", {}).get("minor_rules", 0),
            item.get("axe", {}).get("needs_review", 0),
            item.get("axe", {}).get("needs_review_rules", 0),
            item.get("axe", {}).get("best_practice_issues", 0),
            item.get("axe", {}).get("best_practice_rules", 0),
            item.get("axe", {}).get("wcag_violations", 0),
            item.get("axe", {}).get("wcag_critical", 0),
            item.get("axe", {}).get("wcag_serious", 0),
            item.get("axe", {}).get("wcag_moderate", 0),
            item.get("axe", {}).get("wcag_minor", 0),
            item.get("axe", {}).get("wcag_failed_rules", 0),
            item.get("axe", {}).get("wcag_needs_review", 0),
            item.get("lighthouse", {}).get("accessibility_score"),
            semantic.get("status"), semantic.get("risk_level"), semantic.get("summary"),
            json.dumps(semantic.get("findings", []), ensure_ascii=False),
            semantic.get("input_tokens"), semantic.get("output_tokens"),
            semantic.get("total_tokens"), semantic.get("cost_usd"),
            float(semantic.get("cost_usd") or 0),
            metrics.get("html_size", 0), metrics.get("dom_nodes", 0),
            metrics.get("images", 0), metrics.get("images_without_alt", 0),
            metrics.get("links", 0), metrics.get("buttons", 0),
            metrics.get("forms", 0), metrics.get("inputs", 0),
            metrics.get("headings", 0), metrics.get("h1_count", 0),
            metrics.get("language_declared"), metrics.get("has_main_landmark", False),
            metrics.get("has_nav_landmark", False), metrics.get("has_header_landmark", False),
            metrics.get("has_footer_landmark", False), item.get("execution_seconds"),
            load.get("network_idle_reached"), load.get("scroll_steps"),
            load.get("dom_stable"), load.get("dom_stability_wait_ms"),
            item.get("screenshot_path"), item.get("screenshot_mode"),
            item.get("acquisition", {}).get("captured_url"),
            item.get("acquisition", {}).get("page_title"),
            json.dumps(item.get("acquisition", {}).get("signals", [])),
            item.get("source_snapshot_path"),
            item.get("response_source_path"),
            item.get("axe", {}).get("raw_path"),
            item.get("lighthouse", {}).get("raw_path"), semantic.get("raw_path"),
            normalize_url(item.get("url")), "fresh", created_at, created_at,
        ),
    )
    result_id = cursor.lastrowid
    from ibm_metrics import persist as persist_ibm
    persist_ibm(cursor, 'experiment_results', result_id, item.get('ibm'))
    cursor.execute(
        """
        UPDATE experiment_results
        SET same_domain_links=%s, visible_text_length=%s, aria_attributes=%s,
            uses_aria=%s, skip_links=%s, broken_skip_links=%s, doctype=%s,
            valid_html5_doctype=%s, ambiguous_links=%s
        WHERE id=%s
        """,
        (
            metrics.get("same_domain_links"), metrics.get("visible_text_length"),
            metrics.get("aria_attributes"), metrics.get("uses_aria"),
            metrics.get("skip_links"), metrics.get("broken_skip_links"),
            metrics.get("doctype"), metrics.get("valid_html5_doctype"),
            metrics.get("ambiguous_links"),
            result_id,
        ),
    )
    if observation:
        attach_dataset_provenance(cursor, result_id, observation)
    return result_id


def verify_acquired_result(cursor, experiment, urls, result_id, item):
    """Interface verification right after acquisition.

    A rejected page becomes a failed acquisition (Tranco recovery then replaces
    it from the same stratum); the verdict is stored with the result and New
    remediation later reuses its records instead of calling the model again.
    Budget stops and uncertain calls leave the page unverified, never failed."""
    from harness.acquisition_verification import run as verify_page
    from harness.providers import BudgetStop, UncertainCall
    cursor.execute("SELECT * FROM experiment_results WHERE id=%s", (result_id,))
    result = cursor.fetchone()
    try:
        verdict = verify_page(get_settings(), experiment, urls, result)
    except (BudgetStop, UncertainCall) as error:
        cursor.execute("UPDATE experiment_results SET acquisition_verification='unverified' WHERE id=%s", (result_id,))
        print(f"Acquisition verification stopped for result {result_id}: {error}", flush=True)
        return
    status = 'admitted' if verdict['status'] == 'admitted' else 'rejected'
    cursor.execute("UPDATE experiment_results SET acquisition_verification=%s, acquisition_verification_id=%s WHERE id=%s",
                   (status, verdict['verification_id'], result_id))
    if status == 'rejected':
        message = 'Interface verification rejected the acquisition: ' + str(verdict.get('rationale') or '')[:900]
        cursor.execute("UPDATE experiment_results SET status='failed', error_message=%s WHERE id=%s", (message, result_id))
        item['status'] = 'failed'
        item['error'] = message


def store_environment(cursor, experiment_id, environment, execution_seconds, created_at):
    cursor.execute("DELETE FROM experiment_environment WHERE experiment_id = %s", (experiment_id,))
    cursor.execute(
        """
        INSERT INTO experiment_environment (
            experiment_id, docker_web_image, docker_evaluator_image, python_version,
            node_version, chromium_version, axe_version, lighthouse_version,
            axe_standard, axe_include_best_practices, axe_counting_mode,
            app_timezone,
            openai_model, llm_provider, llm_model, page_load_timeout_ms, network_idle_timeout_ms,
            page_settle_delay_ms, dom_stability_window_ms, dom_stability_timeout_ms,
            lazy_load_scroll, scroll_step_px, scroll_delay_ms, max_scroll_steps,
            evaluator_concurrency, execution_seconds, created_at
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                 %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            experiment_id, environment.get("docker_web_image"),
            environment.get("docker_evaluator_image"), environment.get("python_version"),
            environment.get("node_version"), environment.get("chromium_version"),
            environment.get("axe_version"), environment.get("lighthouse_version"),
            environment.get("axe_standard"), environment.get("axe_include_best_practices"),
            environment.get("axe_counting_mode"),
            environment.get("app_timezone"),
            environment.get("openai_model"), environment.get("llm_provider"),
            environment.get("llm_model"),
            environment.get("page_load_timeout_ms"), environment.get("network_idle_timeout_ms"),
            environment.get("page_settle_delay_ms"), environment.get("dom_stability_window_ms"),
            environment.get("dom_stability_timeout_ms"), environment.get("lazy_load_scroll"),
            environment.get("scroll_step_px"), environment.get("scroll_delay_ms"),
            environment.get("max_scroll_steps"), environment.get("evaluator_concurrency"),
            execution_seconds, created_at,
        ),
    )


class EvaluationInterrupted(Exception):
    """Paused by the user, or without evaluator; the pending pages stay pending."""


def acquire_page(app, conn, cursor, experiment, urls, url, existing_results, runtime_config, live_browser, environment):
    """Acquire one page, verify it and, when it fails, try once more. False stops the evaluation
    here: it was paused, or the evaluator is not available."""
    experiment_id = experiment["id"]
    cursor.execute("SELECT status FROM experiments WHERE id=%s", (experiment_id,))
    current = cursor.fetchone()
    if not current or current.get("status") == "paused":
        return False
    if reuse_frozen_evaluation(cursor, experiment, url) is not None:
        conn.commit()
        return True
    request_payload = {
            "experiment_id": experiment_id,
            "urls": [url],

            "axe_standard": experiment.get("axe_standard") or "wcag22aa",
            "viewport": experiment.get("viewport") or "1920x1080",
            "browser_identity": experiment.get("browser_identity") or "",
            "axe_include_best_practices": bool(experiment.get("axe_include_best_practices")),
            "runtime_config": runtime_config,
        }
    quality_policy = experiment.get('acquisition_quality_policy')
    if quality_policy:
        request_payload['quality_policy'] = (
            json.loads(quality_policy) if isinstance(quality_policy, str) else quality_policy
        )
    attempt_id = None
    if experiment.get("source_type") == "tranco":
        attempt_id = begin_tranco_attempt(cursor, experiment_id, url, now_local(app))
        conn.commit()
    started_monotonic = time.monotonic()
    # An acquisition can fail once and succeed right after (a slow
    # server, an unstable frame). A failed or rejected page is acquired once more before
    # it is reported; only the last attempt is kept. Tranco replaces the page instead.
    attempts = 1 if experiment.get("source_type") == "tranco" else 2
    for attempt in range(1, attempts + 1):
        try:
            with live_browser:
                payload = request_evaluation(app, request_payload)
        except requests.RequestException as error:
            # A missing evaluator is an infrastructure outage, not a
            # failed website. Preserve the candidate and try it again
            # after Docker has restarted the service.
            record_evaluator_interruption(
                cursor, experiment_id, attempt_id, error,
                time.monotonic() - started_monotonic, now_local(app),
            )
            conn.commit()
            time.sleep(30)
            return False
        environment.update(payload.get("environment") or {})
        items = payload.get("results") or [{
            "url": url, "status": "failed",
            "error": "Evaluator returned no URL result.",
            "execution_seconds": 0,
        }]
        stored = []
        for item in items:
            old = existing_results.get(item.get("url"))
            if old and not old.get("source_snapshot_path"):
                cursor.execute("DELETE FROM experiment_results WHERE id=%s", (old["id"],))
            result_id = store_result(cursor, experiment_id, item, now_local(app))
            stored.append(result_id)
            if item.get("status") == "completed" and experiment.get("verify_acquisitions"):
                conn.commit()
                verify_acquired_result(cursor, experiment, urls, result_id, item)
        if attempt == attempts or all(item.get("status") == "completed" for item in items):
            break
        print(f"Acquisition of {url} failed, trying once more: "
              f"{[item.get('error') for item in items]}", flush=True)
        for result_id in stored:
            cursor.execute("DELETE FROM experiment_results WHERE id=%s", (result_id,))
        from accessibility_taxonomy.inventory import discard_acquired
        for item in items:
            discard_acquired(item.get("source_snapshot_path"))
        conn.commit()
    finish_tranco_attempt(cursor, attempt_id, items[0],
                          time.monotonic() - started_monotonic, now_local(app))
    conn.commit()
    return True


def acquire_pages(app, conn, cursor, experiment, urls, pending, existing_results, runtime_config, environment):
    """Acquire the pending pages. The next page is acquired while the previous one is verified:
    verifying replays the frozen page and can take longer than acquiring it. One live page is
    open at a time either way. Tranco goes one by one because a rejected page is replaced."""
    live_browser = threading.Lock()
    if len(pending) < 2 or not experiment.get("verify_acquisitions") or experiment.get("source_type") == "tranco":
        return all(acquire_page(app, conn, cursor, experiment, urls, url, existing_results, runtime_config,
                                live_browser, environment) for url in pending)

    def page(url):
        with app.app_context():
            own = get_connection()
            own_cursor = own.cursor(dictionary=True)
            try:
                if not acquire_page(app, own, own_cursor, experiment, urls, url, existing_results,
                                    runtime_config, live_browser, environment):
                    raise EvaluationInterrupted()
            except BaseException:
                own.rollback()
                raise
            finally:
                own_cursor.close()
                own.close()

    from harness.parallel_calls import ordered
    conn.commit()
    try:
        for _done in ordered(page, pending, workers=2):
            pass
    except EvaluationInterrupted:
        return False
    return True


def process_experiment(app, experiment_id):
    with app.app_context():
        runtime_config = evaluator_runtime_config(get_settings())
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM experiments WHERE id = %s", (experiment_id,))
        experiment = cursor.fetchone()
        if not experiment or experiment["status"] not in {"queued", "running"}:
            cursor.close()
            conn.close()
            return

        cursor.execute(
            "UPDATE experiments SET status='running' WHERE id=%s AND status IN ('queued','running')",
            (experiment_id,),
        )
        # MySQL counts changed rows: an evaluation left running by a stopped worker changes none.
        if experiment["status"] == "queued" and not cursor.rowcount:
            cursor.close()
            conn.close()
            return
        conn.commit()
        urls = [url.strip() for url in experiment["urls"].splitlines() if url.strip()]
        cursor.execute(
            "SELECT id,url,status,acquisition_verification,provenance,source_snapshot_path FROM experiment_results WHERE experiment_id = %s",
            (experiment_id,),
        )
        existing_results = {row["url"]: row for row in cursor.fetchall()}
        discard_interrupted(cursor, experiment, existing_results)
        conn.commit()
        last_environment = {}

        try:
            if not acquire_pages(app, conn, cursor, experiment, urls, pending_evaluation_urls(urls, existing_results),
                                 existing_results, runtime_config, last_environment):
                return

            cursor.execute("SELECT status FROM experiments WHERE id=%s", (experiment_id,))
            current = cursor.fetchone()
            if not current or current.get("status") == "paused":
                return
            cursor.execute(
                "SELECT COALESCE(SUM(execution_seconds), 0) AS total FROM experiment_results WHERE experiment_id = %s",
                (experiment_id,),
            )
            total_execution = cursor.fetchone()["total"]
            if last_environment:
                # Python orchestrates acquisition in the web/worker image;
                # the Node evaluator no longer embeds a Python runtime.
                last_environment["python_version"] = f"Python {platform.python_version()}"
                store_environment(
                    cursor, experiment_id, last_environment, total_execution, now_local(app)
                )
            if advance_tranco_recovery(cursor, experiment):
                conn.commit()
                return
            cursor.execute(
                "UPDATE experiments SET status = 'completed', completed_at = %s WHERE id = %s",
                (now_local(app), experiment_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            cursor.execute(
                "UPDATE experiments SET status = 'failed', completed_at = %s WHERE id = %s",
                (now_local(app), experiment_id),
            )
            conn.commit()
            raise
        finally:
            cursor.close()
            conn.close()


def run_worker(app, poll_seconds=2, additive_tick=None):
    from remediation_concurrency import acquisition_limit, concurrency_limit
    from remediation_queue import AcquisitionQueue, RemediationQueue
    queue = RemediationQueue(app)
    acquisitions = AcquisitionQueue(app)
    try:
        from worker_health import beat
        while True:
            beat({'acquisitions': len(acquisitions.active), 'remediations': len(queue.active)})
            try:
                with app.app_context():
                    from rag_sync_jobs import process_pending
                    if not queue.active and not acquisitions.active and process_pending():
                        time.sleep(poll_seconds)
                        continue
                    settings = get_settings()
                    limit = concurrency_limit(settings)
                    acquisition_slots = acquisition_limit(settings)
                    conn = get_connection()
                    cursor = conn.cursor(dictionary=True)
                    cursor.execute("SELECT id FROM remediation_runs WHERE status IN ('queued','running') ORDER BY created_at ASC LIMIT 5")
                    remediations = cursor.fetchall()
                    cursor.execute(
                        "SELECT id FROM experiments WHERE status IN ('queued','running') ORDER BY created_at ASC LIMIT 5"
                    )
                    jobs = [row['id'] for row in cursor.fetchall()]
                    # Manage URLs: a categorization job queued from the page.
                    cursor.execute("SELECT id FROM url_category_jobs WHERE id=1 AND status IN ('queued','running','stopping')")
                    category_job = cursor.fetchone()
                    cursor.close()
                    conn.close()
                # Remediations and acquisitions each have their own slots, so a
                # long remediation no longer holds new acquisitions back.
                remediating = queue.dispatch([row['id'] for row in remediations], limit)
                acquiring = acquisitions.dispatch(jobs, acquisition_slots)
                if remediating or acquiring:
                    time.sleep(poll_seconds)
                    continue
                if category_job:
                    from classify_site_categories import process_managed_url_categorization
                    with app.app_context():
                        process_managed_url_categorization()
                else:
                    with app.app_context():
                        worked = bool(additive_tick and additive_tick())
                    if not worked:
                        time.sleep(poll_seconds)
            except Exception as error:
                print(f"Experiment worker error: {error}", flush=True)
                time.sleep(poll_seconds)
    finally:
        queue.close()
        acquisitions.close()
