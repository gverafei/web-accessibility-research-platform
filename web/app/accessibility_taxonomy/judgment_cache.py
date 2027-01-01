"""Exact-evidence reuse, never a vote or model/worker-dependent comparison."""
import threading

from harness.contracts import digest

VERSION = 'exact-evidence-judgment-cache-v1'


def key(model, criterion, evidence, images=()):
    return 'taxonomy-judgment-' + digest({'version': VERSION, 'model': model,
        'criterion': criterion, 'evidence': evidence, 'images': list(images)})


def lookup(store, ident):
    try:
        saved = store.get(ident)
        return saved['data']['answer'], saved['id']
    except KeyError:
        return None, None


def save(store, providers, ident, answer, parent):
    with store.named_lock(ident):
        cached, reference = lookup(store, ident)
        if reference:
            return reference
        return store.append('taxonomy_judgment_cache', {'version': VERSION,
            'answer': answer, 'parent_judgment_id': parent}, providers.campaign, ident)['id']


ASKING = set()  # evidence that a thread of this process is judging now
TURN = threading.Condition()


def judge(store, keys, ask, keep):
    """Answer every question of ``keys`` ({name: evidence key}), each distinct evidence once.

    Batches of a census run at the same time and 5 % of their questions repeat the evidence of
    another batch: only one of them asks, and the others wait for its answer. ``ask(names, part)``
    returns {name: answer}; ``part`` is empty when it covers everything unanswered. ``keep(key, answer)``
    stores an answer and returns its record, or None when it cannot be reused (a refusal)."""
    answers, references, pending, expected = {}, {}, dict(keys), None
    while True:
        with TURN:
            for name, evidence in list(pending.items()):
                answer, reference = lookup(store, evidence)
                if reference:
                    answers[name], references[name] = answer, reference
                    del pending[name]
            if not pending:
                return answers, references
            distinct = {}
            for name, evidence in pending.items():
                distinct.setdefault(evidence, name)
            expected = expected or set(distinct)
            mine = {evidence: name for evidence, name in distinct.items() if (str(store.root), evidence) not in ASKING}
            if not mine:
                TURN.wait(5)
                continue
            claimed = {(str(store.root), evidence) for evidence in mine}
            ASKING.update(claimed)
        try:
            names = list(mine.values())
            fresh = ask(names, '' if set(mine) == expected else ':' + digest(names)[:16])
            for evidence, asked in mine.items():
                reference = keep(evidence, fresh[asked])
                for name in [name for name, other in pending.items() if other == evidence]:
                    answers[name] = fresh[asked]
                    if reference:
                        references[name] = reference
                    del pending[name]
        finally:
            with TURN:
                ASKING.difference_update(claimed)
                TURN.notify_all()
