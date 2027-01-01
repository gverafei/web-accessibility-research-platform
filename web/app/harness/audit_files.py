"""Make a stored audit's raw files readable again from its Store blobs.

An audit's raw result points at evaluator files under
/results/raw/origin_*; the same files are kept as Store blobs (artifacts).
When a reused audit's file is gone (cleanup, another machine, a restored
backup), readers such as axe_failure_evidence would silently get no evidence.
This restores each missing file from its blob, verified by checksum, under
/results/raw/restored/<sha256>/ and returns a copy of the raw result whose
paths point there. Present files and the stored record are left unchanged.
"""
import copy
from pathlib import Path

RESTORED = Path('/results/raw/restored')
# raw_result field -> (artifact role in audit['data']['artifacts'], nested key or None)
FIELDS = (('axe', 'axe', 'raw_path'), ('lighthouse', 'lighthouse', 'raw_path'),
          ('taxonomy_supplement_path', 'taxonomy_supplement', None),
          ('source_snapshot_path', 'rendered', None), ('screenshot_path', 'screenshot', None))


def readable_raw_result(store, audit, root=RESTORED):
    data = audit['data']
    raw = data.get('raw_result') or {}
    artifacts = data.get('artifacts') or {}
    result = None
    for field, role, nested in FIELDS:
        holder = raw.get(field) if nested else raw
        key = nested or field
        if not isinstance(holder, dict) or not holder.get(key) or not artifacts.get(role):
            continue
        original = Path(holder[key])
        if original.is_file():
            continue
        record = store.get(artifacts[role])
        target = Path(root) / record['data']['sha256'] / original.name
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(target.suffix + '.part')
            temporary.write_bytes(store.read_blob(artifacts[role]))  # read_blob verifies the checksum
            temporary.replace(target)
        if result is None:
            result = copy.deepcopy(raw)
        (result[field] if nested else result)[key] = str(target)
    return raw if result is None else result
