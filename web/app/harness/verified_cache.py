"""Zero-token reuse of an accepted, verified remediation.

The ordinary path for a page that the harness already remediated is
deterministic: when the same source document arrives under the same frozen
method (campaign manifest, models, targets, budgets, verifier, evaluator and
code digest), the retained candidate of an earlier accepted run is served again
without calling any model. Models are only used for documents or methods that
have no verified result yet.

The cache is enabled by default and can be disabled per run. Studies that
compare runs disable it so every observation is independent.
"""
import hashlib
import json
import shutil
from pathlib import Path

from .contracts import digest

VERSION = 'verified-remediation-cache-v1'

# Manifest fields that name one campaign instance rather than the method.
INSTANCE_FIELDS = frozenset({'name', 'seed', 'source', 'study_id', 'budget_group', 'digest',
                             'partition', 'campaign_cost_limit'})


def enabled(config):
    """Runs configured before the cache existed keep their original behaviour."""
    return bool((config or {}).get('verified_cache'))


def _file_sha256(path):
    candidate = Path(path or '')
    return hashlib.sha256(candidate.read_bytes()).hexdigest() if path and candidate.is_file() else None


def source_identity(run):
    """Identify the delivered document: network response, else rendered snapshot."""
    response = _file_sha256(run.get('response_source_path'))
    document = response or _file_sha256(run.get('source_snapshot_path'))
    if not document:
        return None
    return {'document_sha256': document,
            'basis': 'network_response' if response else 'rendered_snapshot',
            'captured_url': run.get('captured_url') or run.get('source_url')}


def method_identity(manifest):
    return {key: value for key, value in manifest.items() if key not in INSTANCE_FIELDS}


def key(manifest, run):
    identity = source_identity(run)
    if not identity:
        return None
    return digest({'version': VERSION, 'source': identity, 'method': method_identity(manifest),
                   'targets': [run.get('max_axe'), run.get('min_lighthouse')],
                   'execution_mode': run.get('execution_mode')})


def verified(outcome):
    """Only a remediated candidate that met every target and safeguard is reusable."""
    selected = (outcome or {}).get('selected') or {}
    taxonomy = (outcome or {}).get('taxonomy_measurement') or {}
    return (bool(outcome) and not outcome.get('verified_cache')
            and outcome.get('preserved_success') is True
            and selected.get('original') is False
            and selected.get('technical') == 'passed'
            and taxonomy.get('status') == 'completed'
            and outcome.get('stop_reason') != 'Stopped by user')


def find(cursor, cache_key, run_id):
    # Only runs of the same project: a project never shows or serves another one's work (20 Dec 2026).
    cursor.execute("""SELECT rr.id,rr.accepted_iteration_id,rr.harness_outcome_json,rr.baseline_axe,rr.baseline_lighthouse,
               rr.baseline_ibm,rr.baseline_ibm_score
        FROM remediation_runs rr JOIN experiment_results r ON r.id=rr.source_result_id
        JOIN experiments e ON e.id=r.experiment_id
        WHERE rr.cache_key=%s AND rr.id<>%s AND rr.status='accepted' AND rr.accepted_iteration_id IS NOT NULL
          AND e.project_id=(SELECT e2.project_id FROM remediation_runs r2
                            JOIN experiment_results x2 ON x2.id=r2.source_result_id
                            JOIN experiments e2 ON e2.id=x2.experiment_id WHERE r2.id=%s)
        ORDER BY rr.completed_at DESC,rr.id DESC LIMIT 20""",
                   (cache_key, run_id, run_id))
    for origin in cursor.fetchall():
        outcome = json.loads(origin['harness_outcome_json'] or 'null')
        if not verified(outcome):
            continue
        cursor.execute('SELECT * FROM remediation_iterations WHERE id=%s AND run_id=%s',
                       (origin['accepted_iteration_id'], origin['id']))
        iteration = cursor.fetchone()
        if iteration and iteration.get('output_path') and Path(iteration['output_path']).is_file():
            return origin, outcome, iteration
    return None


def serve(cursor, run_id, cache_key, output_dir, now):
    """Copy the verified candidate into this run. Returns the cache record or None."""
    found = find(cursor, cache_key, run_id)
    if not found:
        return None
    origin, outcome, iteration = found
    source = Path(iteration['output_path'])
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / source.name
    shutil.copyfile(source, target)
    document = hashlib.sha256(target.read_bytes()).hexdigest()
    if document != hashlib.sha256(source.read_bytes()).hexdigest():
        raise ValueError('Cached candidate changed while it was copied')
    url = iteration.get('output_url') or ''
    url = url.replace('/remediations/%d/' % origin['id'], '/remediations/%d/' % run_id)
    record = {'version': VERSION, 'key': cache_key, 'origin_run_id': origin['id'],
              'origin_iteration_id': iteration['id'], 'candidate_sha256': document,
              'model_calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'cost_usd': 0.0,
              'origin_costs': outcome.get('costs'), 'origin_seconds': outcome.get('seconds')}
    reason = ('Served from the verified cache: accepted run %d produced this candidate for the same '
              'source document and frozen method. No model was called.' % origin['id'])
    cursor.execute("""INSERT INTO remediation_iterations (run_id,iteration_number,prompt_text,feedback_text,
        output_path,output_url,decision,decision_reason,generator_provider,generator_model,reviewer_provider,
        reviewer_model,input_tokens,output_tokens,cost_usd,execution_seconds,axe_violations,lighthouse_score,
        created_at) VALUES (%s,1,'',%s,%s,%s,'accept',%s,%s,%s,%s,%s,0,0,0,0,%s,%s,%s)""",
                   (run_id, iteration.get('feedback_text'), str(target), url, reason,
                    iteration['generator_provider'], iteration['generator_model'],
                    iteration['reviewer_provider'], iteration['reviewer_model'],
                    iteration.get('axe_violations'), iteration.get('lighthouse_score'), now))
    accepted = cursor.lastrowid
    from ibm_metrics import copy_iteration
    copy_iteration(cursor, iteration['id'], accepted)
    served = dict(outcome, verified_cache=record, seconds=0.0,
                  costs={'cost_usd': 0.0, 'input_tokens': 0, 'output_tokens': 0, 'known': True, 'call_ids': []})
    cursor.execute("""UPDATE remediation_runs SET status='accepted',current_phase='complete',error_message=NULL,
        progress_percent=100,progress_message=%s,progress_updated_at=%s,accepted_iteration_id=%s,
        baseline_axe=%s,baseline_lighthouse=%s,baseline_ibm=%s,baseline_ibm_score=%s,harness_outcome_json=%s,total_input_tokens=0,
        total_output_tokens=0,total_cost_usd=0,execution_seconds=0,completed_at=%s WHERE id=%s""",
                   ('Served from the verified cache; no model was called.', now, accepted,
                    origin['baseline_axe'], origin['baseline_lighthouse'], origin.get('baseline_ibm'), origin.get('baseline_ibm_score'), json.dumps(served), now, run_id))
    return dict(record, iteration_id=accepted)
