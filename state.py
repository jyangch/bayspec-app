"""Per-session in-memory state store."""

from typing import Any
import uuid

_sessions: dict[str, dict[str, Any]] = {}


def _new(session_id: str | None = None) -> dict[str, Any]:
    """Create a fresh per-session state dictionary with bayspec 0.5.0 defaults."""

    default_savepath = f'output/{session_id[:8]}' if session_id else 'output'
    return {
        # {data_key: bayspec.data.data.Data} -- Data container holds {unit_key: DataUnit}
        'data': {},
        # {data_key: {"model_binding": str|None, "units": {unit_key: {form fields, error, warning}}}}
        'data_state': {},
        # {model_key: bayspec.model.model.Model} -- composed/leaf model objects
        'model': {},
        # {model_key: {component_key: bayspec.model.model.Model}} -- individual leaf components
        'model_component': {},
        # {model_key: {"expression": str, "data_binding": str|None, error fields, ...}}
        'model_state': {},
        'infer': None,
        'infer_state': {
            'pairs': [],  # Auto-derived from data-model bindings
            'nlink': 0,  # Number of parameter link groups
            'links': {},  # {idx: [par_id, ...]}
            'sampler': 'emcee',
            'nstep': 3000,
            'discard': 500,
            'nlive': 500,
            'neff': 3000,
            'dlogz': 0.5,
            'dynamic': False,
            'dynesty_sample': 'auto',
            'step_sampler': '',
            'n_workers': 1,
            'random_seed': None,
            'ncall': 10000,
            'savepath': default_savepath,
            'resume': False,
            'result': None,
            'stat_ic': None,
            'posterior': None,
            'error': None,
            # Run history -- list of {sampler, when, elapsed, posterior,
            # savepath, pair_hash, pairs, result_html, stat_ic_html}; latest at
            # index 0, capped at 3.
            'history': [],
            'history_idx': 0,
        },
        'custom_models': {},
        'editor_state': {'status': None, 'status_type': 'success'},
    }


def get(session_id: str) -> dict[str, Any]:
    """Return the session dictionary for ``session_id``, creating one if absent."""

    if session_id not in _sessions:
        _sessions[session_id] = _new(session_id)

    return _sessions[session_id]


def new_id() -> str:
    """Return a newly generated UUID4 session identifier."""

    return str(uuid.uuid4())
