"""Descriptive analysis of an evaluation (A11yResearch / SoftwareX report).

Ported from version 1.0.0
web/app/routes/experiments.py (safe_mean ... build_experiment_analysis) so that
evaluations keep the group analysis: measurement matrix, cross-tool
convergence, evidence patterns, ranking, Tranco strata and WebAIM comparison.
WAVE and LLM semantic review are not used by the harness; their fields are
absent and the corresponding parts stay empty.
"""
import json
import math
from math import ceil
from pathlib import Path
from statistics import mean, median, stdev
from urllib.parse import urlsplit

from babel import Locale, UnknownLocaleError
from flask_babel import gettext as _

from axe_metrics import project_wcag


def safe_mean(values):
    values = [v for v in values if v is not None]
    return round(mean(values), 2) if values else 0


def safe_median(values):
    values = [v for v in values if v is not None]
    return round(median(values), 2) if values else 0


def safe_stdev(values):
    values = [v for v in values if v is not None]
    return round(stdev(values), 2) if len(values) > 1 else 0


def pearson_correlation(x_values, y_values):
    pairs = [
        (x, y) for x, y in zip(x_values, y_values)
        if x is not None and y is not None
    ]

    if len(pairs) < 2:
        return None

    x = [p[0] for p in pairs]
    y = [p[1] for p in pairs]

    x_mean = mean(x)
    y_mean = mean(y)

    numerator = sum((xi - x_mean) * (yi - y_mean) for xi, yi in pairs)
    denominator_x = math.sqrt(sum((xi - x_mean) ** 2 for xi in x))
    denominator_y = math.sqrt(sum((yi - y_mean) ** 2 for yi in y))

    if denominator_x == 0 or denominator_y == 0:
        return None

    return round(numerator / (denominator_x * denominator_y), 3)


def rank_values(values):
    sorted_values = sorted((value, index) for index, value in enumerate(values))
    ranks = [0] * len(values)

    i = 0
    while i < len(sorted_values):
        j = i
        while j < len(sorted_values) and sorted_values[j][0] == sorted_values[i][0]:
            j += 1

        average_rank = (i + j + 1) / 2

        for k in range(i, j):
            ranks[sorted_values[k][1]] = average_rank

        i = j

    return ranks


def comparative_percentiles(values, higher_is_better):
    """Return 0–100 within-study percentile ranks, preserving missing values."""
    available = [(index, value) for index, value in enumerate(values) if value is not None]
    scores = [None] * len(values)
    if len(available) < 3:
        return scores

    ordered_values = [(-value if higher_is_better else value) for _, value in available]
    ranks = rank_values(ordered_values)
    denominator = len(available) - 1
    for (index, _), rank in zip(available, ranks):
        scores[index] = round(100 * (len(available) - rank) / denominator, 2)
    return scores


def spearman_correlation(x_values, y_values):
    pairs = [
        (x, y) for x, y in zip(x_values, y_values)
        if x is not None and y is not None
    ]

    if len(pairs) < 2:
        return None

    x = [p[0] for p in pairs]
    y = [p[1] for p in pairs]

    return pearson_correlation(rank_values(x), rank_values(y))


def interpret_correlation(value):
    if value is None:
        return _("Correlation cannot be calculated")

    abs_value = abs(value)

    if abs_value >= 0.7:
        strength = _("strong")
    elif abs_value >= 0.4:
        strength = _("moderate")
    elif abs_value >= 0.2:
        strength = _("weak")
    else:
        strength = _("very weak")

    direction = _("positive") if value > 0 else _("negative")
    return _("%(direction)s %(strength)s correlation", direction=direction, strength=strength)


def correlation_record(x_values, y_values):
    pairs = [(x, y) for x, y in zip(x_values, y_values) if x is not None and y is not None]
    sample_size = len(pairs)
    pearson = pearson_correlation(x_values, y_values) if sample_size >= 3 else None
    spearman = spearman_correlation(x_values, y_values) if sample_size >= 3 else None
    return {
        "n": sample_size,
        "pearson": pearson,
        "spearman": spearman,
        "interpretation": interpret_correlation(spearman),
        "exploratory": sample_size < 10,
    }


def build_paired_analysis(results):
    """Build descriptive original/corrected comparisons from manifest metadata."""
    groups = {}
    condition_aliases = {
        "original": "original", "before": "original", "baseline": "original",
        "corrected": "corrected", "fixed": "corrected", "after": "corrected",
    }
    for item in results:
        pair_key = (item.get("pair_key") or "").strip()
        condition = condition_aliases.get((item.get("condition_label") or "").strip().casefold())
        if pair_key and condition and item.get("status") == "completed":
            groups.setdefault(pair_key, {}).setdefault(condition, []).append(item)

    pairs = []
    for pair_key in sorted(groups):
        group = groups[pair_key]
        if len(group.get("original", [])) != 1 or len(group.get("corrected", [])) != 1:
            continue
        original = group["original"][0]
        corrected = group["corrected"][0]
        axe_original = original.get("axe_violations")
        axe_corrected = corrected.get("axe_violations")
        lighthouse_original = original.get("lighthouse_score")
        lighthouse_corrected = corrected.get("lighthouse_score")
        pairs.append({
            "pair_key": pair_key,
            "original_result_id": original.get("id"),
            "corrected_result_id": corrected.get("id"),
            "stratum": original.get("stratum") or corrected.get("stratum"),
            "original_id": original.get("display_url") or original.get("url"),
            "corrected_id": corrected.get("display_url") or corrected.get("url"),
            "axe_original": axe_original,
            "axe_corrected": axe_corrected,
            "axe_reduction": (
                axe_original - axe_corrected
                if axe_original is not None and axe_corrected is not None else None
            ),
            "lighthouse_original": lighthouse_original,
            "lighthouse_corrected": lighthouse_corrected,
            "lighthouse_gain": (
                lighthouse_corrected - lighthouse_original
                if lighthouse_original is not None and lighthouse_corrected is not None else None
            ),
        })

    axe_reductions = [item["axe_reduction"] for item in pairs if item["axe_reduction"] is not None]
    lighthouse_gains = [item["lighthouse_gain"] for item in pairs if item["lighthouse_gain"] is not None]
    return {
        "available": bool(pairs),
        "complete_pairs": len(pairs),
        "candidate_pairs": len(groups),
        "pairs": pairs,
        "axe_mean_reduction": safe_mean(axe_reductions),
        "axe_median_reduction": safe_median(axe_reductions),
        "axe_improved": sum(value > 0 for value in axe_reductions),
        "axe_unchanged": sum(value == 0 for value in axe_reductions),
        "axe_worsened": sum(value < 0 for value in axe_reductions),
        "lighthouse_mean_gain": safe_mean(lighthouse_gains),
        "lighthouse_median_gain": safe_median(lighthouse_gains),
        "lighthouse_improved": sum(value > 0 for value in lighthouse_gains),
        "lighthouse_unchanged": sum(value == 0 for value in lighthouse_gains),
        "lighthouse_worsened": sum(value < 0 for value in lighthouse_gains),
    }


def build_experiment_analysis(results):
    results = [project_wcag(row) for row in results]
    valid_results = [item for item in results if item.get("status") == "completed"]
    total_urls = len(results)
    completed_urls = len(valid_results)
    axe_values = [item.get("axe_violations") for item in valid_results]
    axe_critical_values = [
        item.get("axe_critical") or 0
        if item.get("axe_violations") is not None else None
        for item in valid_results
    ]
    lighthouse_values = [item.get("lighthouse_score") for item in valid_results]
    dom_values = [item.get("dom_nodes") for item in valid_results]
    image_values = [item.get("images") for item in valid_results]
    execution_values = [item.get("execution_seconds") for item in valid_results]
    wave_errors_values = [
        item.get("wave_errors") if item.get("wave_status") == "completed" else None
        for item in valid_results
    ]
    wave_aim_values = [
        item.get("wave_aim_score") if item.get("wave_status") == "completed" else None
        for item in valid_results
    ]
    semantic_values = [
        len(item.get("semantic_findings") or [])
        if item.get("semantic_status") == "completed" else None
        for item in valid_results
    ]
    semantic_severity_values = {
        severity: [
            sum(
                1 for finding in (item.get("semantic_findings") or [])
                if finding.get("severity") == severity
            ) if item.get("semantic_status") == "completed" else None
            for item in valid_results
        ]
        for severity in ("high", "medium", "low")
    }
    semantic_severity_values["unknown"] = [
        sum(
            1 for finding in (item.get("semantic_findings") or [])
            if finding.get("severity") not in {"high", "medium", "low"}
        ) if item.get("semantic_status") == "completed" else None
        for item in valid_results
    ]
    axe_density_values = [
        round((axe or 0) * 1000 / dom, 2) if dom and axe is not None else None
        for axe, dom in zip(axe_values, dom_values)
    ]
    weighted_density_values = []
    for item in valid_results:
        dom = item.get("dom_nodes")
        weighted = (
            4 * (item.get("axe_critical") or 0)
            + 3 * (item.get("axe_serious") or 0)
            + 2 * (item.get("axe_moderate") or 0)
            + (item.get("axe_minor") or 0)
        )
        weighted_density_values.append(round(weighted * 1000 / dom, 2) if dom else None)

    complete_core_indices = [
        index for index, values in enumerate(zip(axe_values, lighthouse_values))
        if all(value is not None for value in values)
    ]
    ranking_includes_wave = bool(complete_core_indices) and all(
        wave_aim_values[index] is not None for index in complete_core_indices
    )
    composite_axe = [None] * completed_urls
    composite_lighthouse = [None] * completed_urls
    composite_wave_aim = [None] * completed_urls
    composite_scores = [None] * completed_urls
    composite_disagreement = [None] * completed_urls

    if len(complete_core_indices) >= 3:
        complete_axe = [axe_values[index] for index in complete_core_indices]
        complete_lighthouse = [lighthouse_values[index] for index in complete_core_indices]
        axe_percentiles = comparative_percentiles(complete_axe, higher_is_better=False)
        lighthouse_percentiles = comparative_percentiles(complete_lighthouse, higher_is_better=True)
        aim_percentiles = None
        if ranking_includes_wave:
            complete_aim = [wave_aim_values[index] for index in complete_core_indices]
            aim_percentiles = comparative_percentiles(complete_aim, higher_is_better=True)

        for position, index in enumerate(complete_core_indices):
            components = [
                axe_percentiles[position],
                lighthouse_percentiles[position],
            ]
            composite_axe[index], composite_lighthouse[index] = components
            if aim_percentiles is not None:
                composite_wave_aim[index] = aim_percentiles[position]
                components.append(aim_percentiles[position])
            composite_scores[index] = round(mean(components), 2)
            composite_disagreement[index] = round(max(components) - min(components), 2)

    total_axe = sum(value for value in axe_values if value is not None)
    total_critical = sum(item.get("axe_critical") or 0 for item in valid_results)
    total_serious = sum(item.get("axe_serious") or 0 for item in valid_results)
    total_moderate = sum(item.get("axe_moderate") or 0 for item in valid_results)
    total_minor = sum(item.get("axe_minor") or 0 for item in valid_results)

    total_semantic_findings = sum(value for value in semantic_values if value is not None)
    total_wave_errors = sum(value for value in wave_errors_values if value is not None)
    total_wave_credits = sum(item.get("wave_credits_used") or 0 for item in valid_results)
    total_wave_cost = round(sum(
        float(item.get("wave_cost_usd") or 0)
        for item in valid_results if (item.get("provenance") or "fresh") == "fresh"
    ), 6)
    total_llm_tokens = sum(item.get("semantic_total_tokens") or 0 for item in valid_results)
    total_llm_cost = round(sum(
        float(item.get("semantic_cost_usd") or 0)
        for item in valid_results if (item.get("provenance") or "fresh") == "fresh"
    ), 6)

    # IBM Equal Access: violations (main count) and its status percentage (0-100, like Lighthouse).
    ibm_values = [item.get("ibm_violations") for item in valid_results]
    ibm_score_values = [item.get("ibm_score") for item in valid_results]
    correlations = {
        "axe_ibm": correlation_record(axe_values, ibm_values),
        "ibm_score_lighthouse": correlation_record(ibm_score_values, lighthouse_values),
        "ibm_lighthouse": correlation_record(ibm_values, lighthouse_values),
        "axe_lighthouse": {
            **correlation_record(axe_values, lighthouse_values),
        },
        "axe_critical_lighthouse": correlation_record(
            axe_critical_values, lighthouse_values
        ),
        "axe_density_lighthouse": correlation_record(axe_density_values, lighthouse_values),
        "dom_axe": correlation_record(dom_values, axe_values),
        "dom_axe_density": correlation_record(dom_values, axe_density_values),
        "images_axe": correlation_record(image_values, axe_values),
        "semantic_axe": correlation_record(semantic_values, axe_values),
        "wave_axe": correlation_record(wave_errors_values, axe_values),
        "wave_lighthouse": correlation_record(wave_errors_values, lighthouse_values),
        "wave_aim_lighthouse": correlation_record(wave_aim_values, lighthouse_values),
        "wave_aim_axe_density": correlation_record(wave_aim_values, axe_density_values),
        "wave_aim_axe": correlation_record(wave_aim_values, axe_values),
        "time_dom": correlation_record(execution_values, dom_values),
    }

    semantic_category_counts = {}

    wave_category_totals = {
        "errors": sum(item.get("wave_errors") or 0 for item in valid_results if item.get("wave_status") == "completed"),
        "contrast": sum(item.get("wave_contrast_errors") or 0 for item in valid_results if item.get("wave_status") == "completed"),
        "alerts": sum(item.get("wave_alerts") or 0 for item in valid_results if item.get("wave_status") == "completed"),
        "features": sum(item.get("wave_features") or 0 for item in valid_results if item.get("wave_status") == "completed"),
        "structure": sum(item.get("wave_structure") or 0 for item in valid_results if item.get("wave_status") == "completed"),
        "aria": sum(item.get("wave_aria") or 0 for item in valid_results if item.get("wave_status") == "completed"),
    }

    for item in valid_results:
        for finding in item.get("semantic_findings", []):
            category = finding.get("category")
            if category:
                semantic_category_counts[category] = semantic_category_counts.get(category, 0) + 1

    top_semantic_categories = sorted(
        semantic_category_counts.items(),
        key=lambda item: item[1],
        reverse=True
    )[:3]

    ranked_pages = sorted(
        [
            {
                "result_id": item.get("id"),
                "url": item.get("url"),
                "display_name": item.get("display_url") or item.get("url"),
                "is_local_html": bool(item.get("dataset_observation_id")),
                "axe_issues": item.get("axe_violations"),
                "axe_density": density,
                "weighted_density": weighted,
                "composite_score": composite_scores[index],
                "tool_disagreement": composite_disagreement[index],
                "composite_components": {
                    "axe": composite_axe[index],
                    "lighthouse": composite_lighthouse[index],
                    "wave_aim": composite_wave_aim[index],
                },
                "lighthouse": item.get("lighthouse_score"),
                "wave_aim": item.get("wave_aim_score") if item.get("wave_status") == "completed" else None,
                "screenshot_path": item.get("screenshot_path"),
                "screenshot_mode": item.get("screenshot_mode"),
                "sensitive_preview": item.get("site_category") == "Adult Content",
            }
            for index, (item, density, weighted) in enumerate(zip(valid_results, axe_density_values, weighted_density_values))
            if item.get("axe_violations") is not None
        ],
        key=lambda item: (
            item["composite_score"] is not None,
            item["composite_score"] if item["composite_score"] is not None else -1,
            item["axe_issues"] if item["axe_issues"] is not None else -1,
        ),
        reverse=True,
    )
    derived_by_id = {
        page["result_id"]: page for page in ranked_pages
    }
    measurement_rows = []
    for item in results:
        findings = item.get("semantic_findings") or []
        derived = derived_by_id.get(item.get("id"), {})
        measurement_rows.append({
            **item,
            "axe_density": derived.get("axe_density"),
            "weighted_density": derived.get("weighted_density"),
            "semantic_findings_count": len(findings) if item.get("semantic_status") == "completed" else None,
            "semantic_high_count": sum(1 for finding in findings if finding.get("severity") == "high"),
            "semantic_medium_count": sum(1 for finding in findings if finding.get("severity") == "medium"),
            "semantic_low_count": sum(1 for finding in findings if finding.get("severity") == "low"),
        })
    composite_coverage = sum(value is not None for value in composite_scores)

    def quartiles(values):
        ordered = sorted(float(value) for value in values if value is not None)
        if not ordered:
            return {"q1": None, "median": None, "q3": None, "whisker_low": None, "whisker_high": None, "outliers": []}
        def percentile(position):
            index = (len(ordered) - 1) * position
            lower = int(index)
            upper = min(lower + 1, len(ordered) - 1)
            return round(ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower), 2)
        q1, middle, q3 = percentile(.25), percentile(.5), percentile(.75)
        spread = q3 - q1
        lower_fence, upper_fence = q1 - 1.5 * spread, q3 + 1.5 * spread
        within_fences = [value for value in ordered if lower_fence <= value <= upper_fence]
        return {
            "q1": q1, "median": middle, "q3": q3,
            "whisker_low": within_fences[0], "whisker_high": within_fences[-1],
            "outliers": [value for value in ordered if value < lower_fence or value > upper_fence],
        }

    def axe_rule_counts(item):
        path = item.get("axe_raw_path")
        if not path:
            return {}
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            return {
                entry.get("id"): len(entry.get("nodes", []))
                for entry in payload.get("violations", []) if entry.get("id")
            }
        except (OSError, ValueError, TypeError):
            return {}

    webaim_rule_map = {
        # This crosswalk intentionally follows WAVE error items, not every Axe
        # rule associated with the same WCAG success criterion. WAVE reports
        # missing select labels as an alert, for example, so select-name is not
        # part of the WebAIM Million "missing form labels" proxy below.
        "Low contrast": {"color-contrast"},
        "Missing alternative text": {"image-alt", "input-image-alt", "area-alt"},
        "Missing form labels": {"label"},
        "Empty links": {"link-name"},
        "Empty buttons": {"button-name", "input-button-name"},
        "Missing document language": {"html-has-lang", "html-lang-valid"},
    }
    rule_counts_by_result = {item.get("id"): axe_rule_counts(item) for item in valid_results}
    rule_ids_by_result = {
        result_id: set(counts) for result_id, counts in rule_counts_by_result.items()
    }
    rule_sets = list(rule_ids_by_result.values())
    def design_weight(item):
        frame = float(item.get("tranco_frame_count") or 0)
        selected = float(item.get("tranco_selected_count") or 0)
        return frame / selected if frame and selected else 1.0

    total_design_weight = sum(design_weight(item) for item in valid_results)

    def weighted_mean(field):
        pairs = [(float(item[field]), design_weight(item)) for item in valid_results if item.get(field) is not None]
        return round(sum(value * weight for value, weight in pairs) / sum(weight for _value, weight in pairs), 2) if pairs else None

    def weighted_percent(predicate):
        return round(100 * sum(design_weight(item) for item in valid_results if predicate(item)) / total_design_weight, 1) if total_design_weight else 0

    def observed_percent(predicate):
        return round(100 * sum(1 for item in valid_results if predicate(item)) / len(valid_results), 1) if valid_results else 0

    webaim_common_errors = [
        {
            "name": name,
            "pages": sum(bool(rule_ids & ids) for rule_ids in rule_sets),
            "percent": weighted_percent(lambda item, ids=ids: bool(rule_ids_by_result.get(item.get("id"), set()) & ids)),
        }
        for name, ids in webaim_rule_map.items()
    ]
    six_common_rules = set().union(*webaim_rule_map.values())
    weighted_six_common_issues = sum(
        sum(rule_counts_by_result.get(item.get("id"), {}).get(rule, 0) for rule in six_common_rules)
        * design_weight(item)
        for item in valid_results
    )
    weighted_all_issues = sum(
        (item.get("axe_violations") or 0) * design_weight(item)
        for item in valid_results
    )
    observed_six_common_issues = sum(
        sum(rule_counts_by_result.get(item.get("id"), {}).get(rule, 0) for rule in six_common_rules)
        for item in valid_results
    )
    observed_all_issues = sum(item.get("axe_violations") or 0 for item in valid_results)
    webaim_2026_common_error_rates = [83.9, 53.1, 51.0, 46.3, 30.6, 13.5]
    warp_common_error_rates = [row["percent"] for row in webaim_common_errors]
    webaim_pattern_benchmark = {
        "categories": len(webaim_common_errors),
        "pearson": pearson_correlation(warp_common_error_rates, webaim_2026_common_error_rates),
        "spearman": spearman_correlation(warp_common_error_rates, webaim_2026_common_error_rates),
        "mean_absolute_gap": round(mean(abs(warp - wave) for warp, wave in zip(
            warp_common_error_rates, webaim_2026_common_error_rates
        )), 1),
    }

    minimum_research_group_size = max(5, ceil(len(valid_results) * .005))

    def grouped_research_rows(key, missing_label, minimum_size=minimum_research_group_size):
        groups = {}
        for item in valid_results:
            label = str(item.get(key) or "").strip() or missing_label
            groups.setdefault(label, []).append(item)
        overall = weighted_mean("axe_violations") or 0
        def group_mean(items):
            pairs = [(float(item.get("axe_violations") or 0), design_weight(item)) for item in items]
            return round(sum(value * weight for value, weight in pairs) / sum(weight for _value, weight in pairs), 2) if pairs else None
        rows = [{
            "name": name,
            "pages": len(items),
            "estimated_pages": round(sum(design_weight(item) for item in items)),
            "axe_mean": group_mean(items),
            "difference_percent": round(100 * ((group_mean(items) or 0) - overall) / overall, 1) if overall else None,
        } for name, items in groups.items() if len(items) >= minimum_size]
        return sorted(rows, key=lambda row: (
            row["difference_percent"] is None,
            row["difference_percent"] if row["difference_percent"] is not None else float("inf"),
            -row["pages"],
            row["name"],
        ))

    for item in valid_results:
        hostname = (urlsplit(item.get("captured_url") or item.get("url") or "").hostname or "").lower()
        item["_research_tld"] = hostname.rsplit(".", 1)[-1] if "." in hostname else "Undeclared"

    def base_language(code):
        normalized = str(code or "").strip().replace("_", "-")
        if not normalized:
            return "Undeclared"
        base = normalized.split("-", 1)[0].lower()
        return {"iw": "he", "in": "id", "ji": "yi"}.get(base, base)

    def humanize_language_rows(rows):
        for row in rows:
            code = row["name"]
            row["code"] = None if code == "Undeclared" else code
            if row["code"] is None:
                row["display_name"] = "No language specified"
                row["name"] = row["display_name"]
                continue
            try:
                display_name = Locale.parse(code.replace("_", "-"), sep="-").get_display_name("en")
            except (UnknownLocaleError, ValueError):
                display_name = None
            row["display_name"] = display_name.title() if display_name else code
            row["name"] = row["display_name"]
        return rows

    for item in valid_results:
        item["_research_language"] = base_language(item.get("language_declared"))

    completed_count = len(valid_results)
    weighted_image_total = sum((item.get("images") or 0) * design_weight(item) for item in valid_results)
    weighted_missing_alt_total = sum((item.get("images_without_alt") or 0) * design_weight(item) for item in valid_results)
    structure_benchmark = {
        "images_mean": weighted_mean("images"),
        "images_without_alt_mean": weighted_mean("images_without_alt"),
        "images_missing_alt_percent": round(100 * weighted_missing_alt_total / weighted_image_total, 1) if weighted_image_total else 0,
        "inputs_mean": weighted_mean("inputs"),
        "headings_mean": weighted_mean("headings"),
        "pages_without_headings_percent": weighted_percent(lambda item: (item.get("headings") or 0) == 0),
        "pages_multiple_h1_percent": weighted_percent(lambda item: (item.get("h1_count") or 0) > 1),
        "main_landmark_percent": weighted_percent(lambda item: bool(item.get("has_main_landmark"))),
        "any_landmark_percent": weighted_percent(lambda item: any(bool(item.get(field)) for field in (
            "has_main_landmark", "has_nav_landmark", "has_header_landmark", "has_footer_landmark"
        ))),
    }
    webaim_tld_error_means = {
        "gov": 18.5, "edu": 23.0, "us": 30.5, "xyz": 31.9, "io": 34.9,
        "ca": 36.0, "uk": 40.9, "org": 44.2, "nl": 45.5, "de": 46.3,
        "co": 49.8, "fr": 53.3, "net": 53.3, "com": 56.2, "au": 56.6,
        "eu": 57.0, "es": 57.0, "jp": 57.3, "in": 58.3, "it": 59.5,
        "br": 62.5, "pl": 67.1, "cz": 73.2, "ru": 75.4, "vn": 78.6,
        "cn": 82.6, "ua": 103.1,
    }
    tld_rows = grouped_research_rows("_research_tld", "Undeclared")
    for row in tld_rows:
        row["webaim_mean"] = webaim_tld_error_means.get(row["name"])
    comparable_tld_rows = [row for row in tld_rows if row["webaim_mean"] is not None]
    stable_tld_rows = [row for row in comparable_tld_rows if row["pages"] >= 10]
    tld_pattern_benchmark = {
        "groups": len(stable_tld_rows),
        "pearson": pearson_correlation(
            [row["axe_mean"] for row in stable_tld_rows],
            [row["webaim_mean"] for row in stable_tld_rows],
        ),
        "spearman": spearman_correlation(
            [row["axe_mean"] for row in stable_tld_rows],
            [row["webaim_mean"] for row in stable_tld_rows],
        ),
    }
    webaim_comparison = {
        "pages": completed_count,
        "minimum_research_group_size": minimum_research_group_size,
        "axe_mean": weighted_mean("axe_violations"),
        "dom_mean": round(weighted_mean("dom_nodes") or 0),
        "elements_per_issue": round(
            sum((item.get("dom_nodes") or 0) * design_weight(item) for item in valid_results)
            / sum((item.get("axe_violations") or 0) * design_weight(item) for item in valid_results), 1
        ) if sum((item.get("axe_violations") or 0) * design_weight(item) for item in valid_results) else None,
        "pages_with_wcag_failures_percent": weighted_percent(lambda item: (item.get("axe_wcag_violations") or 0) > 0),
        "observed_pages_with_wcag_failures_percent": observed_percent(lambda item: (item.get("axe_wcag_violations") or 0) > 0),
        "pages_with_five_or_fewer_percent": weighted_percent(lambda item: (item.get("axe_violations") or 0) <= 5),
        "observed_pages_with_five_or_fewer_percent": observed_percent(lambda item: (item.get("axe_violations") or 0) <= 5),
        "pages_with_ten_or_fewer_percent": weighted_percent(lambda item: (item.get("axe_violations") or 0) <= 10),
        "observed_pages_with_ten_or_fewer_percent": observed_percent(lambda item: (item.get("axe_violations") or 0) <= 10),
        "six_common_error_share_percent": round(100 * weighted_six_common_issues / weighted_all_issues, 1) if weighted_all_issues else 0,
        "observed_six_common_error_share_percent": round(100 * observed_six_common_issues / observed_all_issues, 1) if observed_all_issues else 0,
        "ambiguous_link_pages_percent": weighted_percent(lambda item: (item.get("ambiguous_links") or 0) > 0),
        "observed_ambiguous_link_pages_percent": observed_percent(lambda item: (item.get("ambiguous_links") or 0) > 0),
        "ambiguous_links_affected_mean": round(
            sum((item.get("ambiguous_links") or 0) * design_weight(item) for item in valid_results if (item.get("ambiguous_links") or 0) > 0)
            / sum(design_weight(item) for item in valid_results if (item.get("ambiguous_links") or 0) > 0), 1
        ) if any((item.get("ambiguous_links") or 0) > 0 for item in valid_results) else 0,
        "common_errors": webaim_common_errors,
        "pattern_benchmark": webaim_pattern_benchmark,
        "structure": structure_benchmark,
        "tlds": comparable_tld_rows,
        "tld_pattern_benchmark": tld_pattern_benchmark,
        "aria_attributes_mean": weighted_mean("aria_attributes"),
        "aria_pages_percent": weighted_percent(lambda item: bool(item.get("uses_aria"))),
        "skip_link_pages_percent": weighted_percent(lambda item: (item.get("skip_links") or 0) > 0),
        "broken_skip_links_percent": round(100 * sum(item.get("broken_skip_links") or 0 for item in valid_results) / sum(item.get("skip_links") or 0 for item in valid_results), 1) if sum(item.get("skip_links") or 0 for item in valid_results) else 0,
        "html5_doctype_percent": weighted_percent(lambda item: bool(item.get("valid_html5_doctype"))),
        "languages": humanize_language_rows(grouped_research_rows("_research_language", "Undeclared")),
        "categories": grouped_research_rows("site_category", "Unclassified"),
        "category_sources": sorted({
            str(item.get("site_category_source") or "").strip()
            for item in valid_results if item.get("site_category") and item.get("site_category_source")
        }),
    }

    tranco_groups = {}
    for item in valid_results:
        group = item.get("tranco_stratum_id") or item.get("tranco_stratum")
        if group:
            tranco_groups.setdefault(group, []).append(item)
    tranco_strata = []
    tranco_axe_total = sum(
        float(item.get("axe_violations") or 0)
        for items in tranco_groups.values() for item in items
    )
    for group, items in sorted(tranco_groups.items(), key=lambda pair: (
            pair[1][0].get('tranco_stratum_order') or 0, pair[0])):
        axe = [item.get("axe_violations") for item in items if item.get("axe_violations") is not None]
        critical = [item.get("axe_critical") for item in items if item.get("axe_critical") is not None]
        lighthouse = [item.get("lighthouse_score") for item in items if item.get("lighthouse_score") is not None]
        wave_aim = [item.get("wave_aim_score") for item in items if item.get("wave_aim_score") is not None]
        ibm = [item.get("ibm_violations") for item in items if item.get("ibm_violations") is not None]
        ibm_score = [item.get("ibm_score") for item in items if item.get("ibm_score") is not None]
        llm_high = [
            sum(1 for finding in (item.get("semantic_findings") or []) if finding.get("severity") == "high")
            for item in items if item.get("semantic_status") == "completed"
        ]
        tranco_strata.append({
            "name": items[0].get('tranco_stratum') or group,
            "n": len(items),
            "zero_critical_percent": round(100 * sum((value or 0) == 0 for value in critical) / len(critical), 1) if critical else 0,
            "lighthouse_90_percent": round(100 * sum((value or 0) >= 90 for value in lighthouse) / len(lighthouse), 1) if lighthouse else 0,
            "axe_issue_share_percent": round(100 * sum(axe) / tranco_axe_total, 1) if tranco_axe_total else 0,
            "axe_mean": safe_mean(axe),
            "lighthouse_mean": safe_mean(lighthouse),
            "ibm_n": len(ibm),
            "ibm_mean": safe_mean(ibm) if ibm else None,
            "ibm_score_mean": safe_mean(ibm_score) if ibm_score else None,
            "ibm": quartiles(ibm),
            "ibm_score": quartiles(ibm_score),
            "axe": quartiles(axe),
            "critical": quartiles(critical),
            "lighthouse": quartiles(lighthouse),
            "wave_aim": quartiles(wave_aim),
            "llm_high": quartiles(llm_high),
        })

    return {
        "paired": build_paired_analysis(results),
        "general": {
            "total_urls": total_urls,
            "completed_urls": completed_urls,
            "failed_urls": total_urls - completed_urls,
            "total_axe": total_axe,
            "total_semantic_findings": total_semantic_findings,
            "total_wave_errors": total_wave_errors,
            "total_wave_credits": total_wave_credits,
            "total_wave_cost": total_wave_cost,
            "total_llm_tokens": total_llm_tokens,
            "total_llm_cost": total_llm_cost,
            "total_api_cost": round(total_wave_cost + total_llm_cost, 6),
            "wave_aim_mean": safe_mean(wave_aim_values),
            "lighthouse_mean": safe_mean(lighthouse_values),
            "total_ibm": sum(value for value in ibm_values if value is not None),
            "ibm_measured": sum(value is not None for value in ibm_values),
            "ibm_needs_review": sum(item.get("ibm_needs_review") or 0 for item in valid_results),
            "ibm_recommendations": sum(item.get("ibm_recommendations") or 0 for item in valid_results),
            "ibm_score_mean": safe_mean(ibm_score_values),
            "ibm_score_median": safe_median(ibm_score_values),
            "lighthouse_median": safe_median(lighthouse_values),
            "axe_density_mean": safe_mean(axe_density_values),
            "weighted_density_mean": safe_mean(weighted_density_values),
            "dom_mean": safe_mean(dom_values),
            "execution_mean": safe_mean(execution_values),
            "execution_stdev": safe_stdev(execution_values),
            "reused_results": sum(
                item.get("provenance") in {"cache", "composed", "imported"}
                for item in valid_results
            ),
        },
        "coverage": {
            "axe": sum(value is not None for value in axe_values),
            "lighthouse": sum(value is not None for value in lighthouse_values),
            "ibm": sum(value is not None for value in ibm_values),
            "wave": sum(value is not None for value in wave_errors_values),
            "composite": composite_coverage,
            "semantic": sum(value is not None for value in semantic_values),
        },
        "severity": {
            "critical": total_critical,
            "serious": total_serious,
            "moderate": total_moderate,
            "minor": total_minor,
        },
        "correlations": correlations,
        "top_semantic_categories": top_semantic_categories,
        "wave_categories": wave_category_totals,
        "tranco_strata": tranco_strata,
        "webaim_comparison": webaim_comparison,
        "ranked_pages": ranked_pages,
        "measurement_rows": measurement_rows,
        "measurement_extras": [
            {
                "evaluated_at": str(item.get("evaluated_at") or item.get("created_at") or ""),
                "provenance": item.get("provenance") or "fresh",
                "source_experiment": item.get("source_experiment_id"),
                "dom": item.get("dom_nodes"),
                "images": item.get("images"),
                "links": item.get("links"),
                "headings": item.get("headings"),
                "runtime": round(item.get("execution_seconds"), 2) if item.get("execution_seconds") is not None else None,
                "axe_best_practice": item.get("axe_best_practice_issues"),
                # The only model use of an acquisition is
                # its Visual verification (see capture_report).
                "verification_tokens": (item.get("verification_usage") or {}).get("tokens"),
                "verification_cost": (item.get("verification_usage") or {}).get("cost_usd"),
                "tranco_rank": item.get("tranco_rank"),
                "tranco_stratum": item.get("tranco_stratum"),
                "site_category": item.get("site_category") or _("Unclassified"),
                "tranco_stratum_order": item.get("tranco_stratum_order"),
            }
            for item in results
        ],
        "ranking_mode": "composite" if composite_coverage >= 3 else "unavailable",
        "ranking_includes_wave": ranking_includes_wave and composite_coverage >= 3,
        "ranking_tool_count": 3 if ranking_includes_wave and composite_coverage >= 3 else 2,
        "chart": {
            # Every visible report label must use the page's single global name.
            # The technical URL remains available on the result for navigation and exports.
            "labels": [item.get("display_url") or item.get("display_name") or item.get("url") for item in valid_results],
            "axe": axe_values,
            "axe_critical_only": axe_critical_values,
            "axe_density": axe_density_values,
            "weighted_density": weighted_density_values,
            "composite_score": composite_scores,
            "tool_disagreement": composite_disagreement,
            "lighthouse": lighthouse_values,
            "ibm": ibm_values,
            "ibm_score": ibm_score_values,
            "ibm_needs_review": [item.get("ibm_needs_review") for item in valid_results],
            "ibm_recommendations": [item.get("ibm_recommendations") for item in valid_results],
            "dom": dom_values,
            "execution": execution_values,
            "critical": [item.get("axe_critical") or 0 for item in valid_results],
            "serious": [item.get("axe_serious") or 0 for item in valid_results],
            "moderate": [item.get("axe_moderate") or 0 for item in valid_results],
            "minor": [item.get("axe_minor") or 0 for item in valid_results],
            "wave_errors": [item.get("wave_errors") if item.get("wave_status") == "completed" else None for item in valid_results],
            "wave_contrast": [item.get("wave_contrast_errors") if item.get("wave_status") == "completed" else None for item in valid_results],
            "wave_alerts": [item.get("wave_alerts") if item.get("wave_status") == "completed" else None for item in valid_results],
            "wave_features": [item.get("wave_features") if item.get("wave_status") == "completed" else None for item in valid_results],
            "wave_structure": [item.get("wave_structure") if item.get("wave_status") == "completed" else None for item in valid_results],
            "wave_aria": [item.get("wave_aria") if item.get("wave_status") == "completed" else None for item in valid_results],
            "wave_aim": wave_aim_values,
            "semantic_high": semantic_severity_values["high"],
            "semantic_medium": semantic_severity_values["medium"],
            "semantic_low": semantic_severity_values["low"],
            "semantic_unknown": semantic_severity_values["unknown"],
        },
    }

