"""Current experimental worker boundary, independent of provider adapters."""
from .contracts import ContractError
import re
# V8 fixed fourteen model/reasoning pairs, which rejected
# every model the researcher added in Models. v9 keeps the boundary as a rule:
# an explicit OpenRouter model id and a known reasoning setting. The catalogue
# itself (remediation_model_choices.validate_catalog) checks each model against
# the provider's reviewed metadata. Every v8 pair still passes.
VERSION = 'controlled-worker-configurations-v9'
EFFORTS = frozenset({None, 'none', 'minimal', 'low', 'medium', 'high', 'xhigh'})
MODEL_ID = re.compile(r'[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.:/-]+')
MESSAGE = 'Choose a permitted model and reasoning configuration.'

def allowed(model):
    ident = str(model.get('model') or '')
    return (model.get('provider', 'openrouter') == 'openrouter'
            and bool(MODEL_ID.fullmatch(ident))
            and not ident.startswith(('ollama/', 'openrouter/'))
            and model.get('reasoning_effort') in EFFORTS)

def validate(workers):
    if not workers or any(not allowed(worker) for worker in workers):
        raise ContractError(MESSAGE)
