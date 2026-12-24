"""End-to-end regression tests for BaySpec App on bayspec 0.5.0+."""

import html as html_lib
from pathlib import Path
import re
import time
import zipfile

from fastapi.testclient import TestClient
import matplotlib
import pytest

import main
import state

EXAMPLE_DATA = Path(__file__).resolve().parents[2] / 'bayspec' / 'examples' / 'data'
QUICKSTART_DIR = EXAMPLE_DATA / 'quickstart'
PHAII_DIR = EXAMPLE_DATA / 'phaii'


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Return an isolated FastAPI TestClient backed by a temp upload dir."""

    monkeypatch.setattr(main, 'UPLOAD_DIR', tmp_path / 'uploads')
    main.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    state._sessions.clear()
    main._tasks.clear()
    with TestClient(main.app) as test_client:
        yield test_client


def _wait_for_task(html: str, timeout: float = 90.0) -> dict:
    """Extract the SSE task_id from /infer/run HTML and wait for completion."""

    match = re.search(r'/infer/stream/([0-9a-f-]+)', html)
    assert match is not None, f'Expected SSE stream URL in response:\n{html[:600]}'
    task_id = match.group(1)

    deadline = time.time() + timeout
    while time.time() < deadline:
        task = main._tasks[task_id]
        if task['status'] in ('done', 'error'):
            return task
        time.sleep(0.1)
    raise TimeoutError(f'Task {task_id} did not finish within {timeout}s')


def _setup_pl_fit(client: TestClient, *, weight: str = '', freeze_alpha: bool = False) -> None:
    """Create Data1 (quickstart me) <-> Model1 (pl) and confirm Step 1 & 2."""

    client.post('/data/containers', data={'data_key': 'Data1'})
    files = [
        ('src', ('me.src', (QUICKSTART_DIR / 'me.src').read_bytes(), 'application/octet-stream')),
        ('bkg', ('me.bkg', (QUICKSTART_DIR / 'me.bkg').read_bytes(), 'application/octet-stream')),
        ('rsp', ('me.rsp', (QUICKSTART_DIR / 'me.rsp').read_bytes(), 'application/octet-stream')),
    ]
    form_data = {
        'unit_key': 'me',
        'stat': 'pgstat',
        'notc_str': '8-900',
        'grpg_method': 'optimal',
        'grpg_min_evt': '10',
    }
    if weight:
        form_data['weight'] = weight
    resp = client.post('/data/containers/Data1/units', data=form_data, files=files)
    assert resp.status_code == 200
    assert 'Loaded' in resp.text

    client.post('/model/models', data={'model_key': 'Model1'})
    client.post(
        '/model/models/Model1/components',
        data={'library': 'local', 'comp_type': 'pl', 'comp_key': 'pl'},
    )
    if freeze_alpha:
        client.post(
            '/model/models/Model1/components/pl/update',
            data={'par_val_1': '-1.5', 'par_prior_1': 'frozen'},
        )
    client.post('/model/models/Model1/compose', data={'expression': 'pl'})
    client.post('/data/containers/Data1/bind', data={'model_key': 'Model1'})

    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    client.post('/infer/confirm')


def test_pages_branding_and_agg_backend(client: TestClient):
    """Verify matplotlib Agg backend, 0.5.0 metadata, synced logo, and bayspec-app links."""

    assert matplotlib.get_backend().lower() == 'agg'
    assert main.__version__ == '0.5.0'
    assert main.app.version == '0.5.0'

    home = client.get('/')
    assert home.status_code == 200
    assert 'BaySpec App' in home.text
    assert 'v0.5.0' in home.text
    assert '/static/logo.svg' in home.text
    assert 'bayspec-app' in home.text
    assert 'bayspec_app' not in home.text
    assert 'ultranest' in home.text
    assert 'dynesty' in home.text
    assert 'nautilus' in home.text

    for logo_path in ('/static/logo.svg', '/static/logo-dark.svg'):
        logo_resp = client.get(logo_path)
        assert logo_resp.status_code == 200
        assert 'viewBox="0 0 284.25 64"' in logo_resp.text

    for path in ('/data', '/model', '/infer'):
        assert client.get(path).status_code == 200


def test_parse_time_input_variants():
    """Verify scalar and (t1, t2) time interval parsing."""

    assert main._parse_time_input('') is None
    assert main._parse_time_input('5.5') == 5.5
    assert main._parse_time_input('-2.0') == -2.0
    assert main._parse_time_input('0, 10') == (0.0, 10.0)
    assert main._parse_time_input('(1.5, 4.5)') == (1.5, 4.5)
    assert main._parse_time_input('0-10') == (0.0, 10.0)
    assert main._parse_time_input('-5-10') == (-5.0, 10.0)
    assert main._parse_time_input('-10--2') == (-10.0, -2.0)

    with pytest.raises(ValueError):
        main._parse_time_input('10, 5')
    with pytest.raises(ValueError):
        main._parse_time_input('nan')
    with pytest.raises(ValueError):
        main._parse_time_input('bad-input')


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_dataunit_stat_background_guards_and_050_options(client: TestClient):
    """Verify cstat/ppstat without bkg rejection, pstat warning, optimal binning, and time interval."""

    client.post('/data/containers', data={'data_key': 'D1'})
    no_bkg_files = [
        ('src', ('me.src', (QUICKSTART_DIR / 'me.src').read_bytes(), 'application/octet-stream')),
        ('rsp', ('me.rsp', (QUICKSTART_DIR / 'me.rsp').read_bytes(), 'application/octet-stream')),
    ]

    for stat_name in ('cstat', 'ppstat'):
        resp = client.post(
            '/data/containers/D1/units',
            data={'unit_key': f'bad_{stat_name}', 'stat': stat_name, 'notc_str': '8-900'},
            files=no_bkg_files,
        )
        assert resp.status_code == 200
        assert 'requires a background spectrum' in resp.text
        assert 'pstat' in resp.text
        sid = client.cookies.get(main.SESSION_COOKIE)
        assert f'bad_{stat_name}' not in state.get(sid)['data']['D1']

    full_files = [
        *no_bkg_files,
        ('bkg', ('me.bkg', (QUICKSTART_DIR / 'me.bkg').read_bytes(), 'application/octet-stream')),
    ]
    resp_warn = client.post(
        '/data/containers/D1/units',
        data={
            'unit_key': 'pstat_with_bkg',
            'stat': 'pstat',
            'notc_str': '8-900',
            'time': '0, 10',
            'weight': '2.5',
            'negrid': '7',
            'ntgrid': '6',
            'grpg_method': 'optimal',
            'grpg_min_nevt': '5',
        },
        files=full_files,
    )
    assert resp_warn.status_code == 200
    assert 'ignores the background' in resp_warn.text
    sid = client.cookies.get(main.SESSION_COOKIE)
    du = state.get(sid)['data']['D1']['pstat_with_bkg']
    assert du.time == (0.0, 10.0)
    assert du.weight == 2.5
    assert du.negrid == 7
    assert du.ntgrid == 6
    assert du.grpg == {'method': 'optimal', 'min_nevt': 5}

    plot_ce = client.get('/data/containers/D1/units/pstat_with_bkg/plot?style=CE')
    assert plot_ce.status_code == 200
    assert 'plotly' in plot_ce.text.lower()
    plot_cc = client.get('/data/containers/D1/units/pstat_with_bkg/plot?style=CC')
    assert plot_cc.status_code == 200
    assert 'plotly' in plot_cc.text.lower()


@pytest.mark.skipif(not PHAII_DIR.exists(), reason='PHA2 example FITS data not available')
def test_dataunit_phaii_row_and_extver_indexing(client: TestClient):
    """Verify OGIP Type II PHA2/RSP2 loading via src_idx/bkg_idx/rsp_idx."""

    client.post('/data/containers', data={'data_key': 'PHA2Data'})
    files = [
        ('src', ('me.src2', (PHAII_DIR / 'me.src2').read_bytes(), 'application/octet-stream')),
        ('bkg', ('me.bkg2', (PHAII_DIR / 'me.bkg2').read_bytes(), 'application/octet-stream')),
        ('rsp', ('me.rsp2', (PHAII_DIR / 'me.rsp2').read_bytes(), 'application/octet-stream')),
    ]
    resp = client.post(
        '/data/containers/PHA2Data/units',
        data={
            'unit_key': 'me_row0',
            'src_idx': '0',
            'bkg_idx': '0',
            'rsp_idx': '1',
            'stat': 'pgstat',
            'notc_str': '8-900',
        },
        files=files,
    )
    assert resp.status_code == 200
    assert 'Loaded' in resp.text
    sid = client.cookies.get(main.SESSION_COOKIE)
    assert 'me_row0' in state.get(sid)['data']['PHA2Data']


def test_cfg_update_uses_val_setter_and_bumps_version(client: TestClient):
    """Verify editing a Cfg value bumps Par.version so bayspec 0.5.0 caches invalidate."""

    client.post('/model/models', data={'model_key': 'M1'})
    client.post(
        '/model/models/M1/components',
        data={'library': 'local', 'comp_type': 'pl', 'comp_key': 'pl'},
    )
    sid = client.cookies.get(main.SESSION_COOKIE)
    comp = state.get(sid)['model_component']['M1']['pl']
    cfg_key = next(iter(comp.config.keys()))
    ver_before = comp.config[cfg_key].version

    resp = client.post(
        '/model/models/M1/components/pl/update',
        data={'cfg_1': '0.5'},
    )
    assert resp.status_code == 200
    assert comp.config[cfg_key].val == 0.5
    assert comp.config[cfg_key].version > ver_before


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_nautilus_1d_guard_and_unavailable_backend_guard(client: TestClient, monkeypatch):
    """Verify nautilus rejects 1D fits and unavailable backends are blocked cleanly."""

    _setup_pl_fit(client, freeze_alpha=True)
    panel = client.get('/infer')
    assert 'Requires ≥ 2 free parameters' in panel.text

    resp_1d = client.post('/infer/run', data={'sampler': 'nautilus', 'nlive': 50, 'neff': 50})
    assert resp_1d.status_code == 200
    assert 'nautilus requires at least 2 free parameters' in resp_1d.text

    patched = dict(main._AVAILABLE_BACKENDS)
    patched['multinest'] = False
    monkeypatch.setattr(main, '_AVAILABLE_BACKENDS', patched)
    resp_unavail = client.post('/infer/run', data={'sampler': 'multinest', 'nlive': 100})
    assert resp_unavail.status_code == 200
    assert "Backend 'multinest' is not available" in html_lib.unescape(resp_unavail.text)

    # Linking fewer than 2 parameters returns inline validation error (no 404).
    resp_link = client.post('/infer/link', data={'npids': '1', 'pid_0': '1'})
    assert resp_link.status_code == 200
    assert 'Select 2 or more parameters to link.' in resp_link.text


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_custom_model_locks_n_workers_to_one(client: TestClient, tmp_path):
    """Verify dynamic custom models lock n_workers=1 in UI and server execution."""

    custom_code = """
from collections import OrderedDict
import numpy as np
from bayspec.model.model import Model
from bayspec.util.param import Cfg, Par
from bayspec.util.prior import unif

class test_custom_pl(Model):
    def __init__(self):
        super().__init__()
        self.expr = 'test_custom_pl'
        self.type = 'add'
        self.config = OrderedDict()
        self.config['redshift'] = Cfg(0)
        self.params = OrderedDict()
        self.params['alpha'] = Par(-1.5, unif(-4, 0))
        self.params['logA'] = Par(0.0, unif(-4, 4))

    def func(self, E, T=None, O=None):
        E = np.asarray(E, dtype=float)
        return 10 ** self.params['logA'].value * (E / 100.0) ** self.params['alpha'].value
"""
    reg = client.post('/model/user-library/register', data={'code': custom_code})
    assert reg.status_code == 200
    assert 'Registered: test_custom_pl' in reg.text

    client.post('/data/containers', data={'data_key': 'DataC'})
    files = [
        ('src', ('me.src', (QUICKSTART_DIR / 'me.src').read_bytes(), 'application/octet-stream')),
        ('bkg', ('me.bkg', (QUICKSTART_DIR / 'me.bkg').read_bytes(), 'application/octet-stream')),
        ('rsp', ('me.rsp', (QUICKSTART_DIR / 'me.rsp').read_bytes(), 'application/octet-stream')),
    ]
    client.post(
        '/data/containers/DataC/units',
        data={'unit_key': 'me', 'stat': 'pgstat', 'notc_str': '8-900', 'grpg_method': 'optimal'},
        files=files,
    )
    client.post('/model/models', data={'model_key': 'ModelC'})
    client.post(
        '/model/models/ModelC/components',
        data={'library': 'user', 'comp_type': 'test_custom_pl', 'comp_key': 'cpl_user'},
    )
    client.post('/model/models/ModelC/compose', data={'expression': 'cpl_user'})
    client.post('/data/containers/DataC/bind', data={'model_key': 'ModelC'})
    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    client.post('/infer/confirm')

    infer_html = client.get('/infer').text
    assert 'Locked to 1' in infer_html

    out_dir = tmp_path / 'out_custom'
    run_resp = client.post(
        '/infer/run',
        data={
            'sampler': 'emcee',
            'nstep': 60,
            'discard': 10,
            'n_workers': 4,
            'random_seed': '42',
            'savepath': str(out_dir),
            'resume': 'No',
        },
    )
    task = _wait_for_task(run_resp.text)
    assert task['status'] == 'done', task.get('error')
    assert any('forcing n_workers=1' in m for m in task['messages'])


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_all_050_backends_analyzer_flux_and_zip_download(client: TestClient, tmp_path):
    """Exercise lmfit, iminuit, emcee, ultranest, dynesty, nautilus, plots, flux, and zip export."""

    _setup_pl_fit(client, weight='2.0')

    backend_configs = [
        ('lmfit', {'sampler': 'lmfit'}),
        ('iminuit', {'sampler': 'iminuit', 'ncall': 2000}),
        ('emcee', {'sampler': 'emcee', 'nstep': 80, 'discard': 20, 'n_workers': 1, 'random_seed': '42'}),
        ('dynesty', {'sampler': 'dynesty', 'nlive': 40, 'dlogz': 2.0, 'dynamic': 'No', 'dynesty_sample': 'auto', 'random_seed': '42'}),
        ('ultranest', {'sampler': 'ultranest', 'nlive': 40, 'dlogz': 2.0, 'step_sampler': '', 'random_seed': '42'}),
        ('nautilus', {'sampler': 'nautilus', 'nlive': 40, 'neff': 50, 'random_seed': '42'}),
    ]

    for idx, (name, extra) in enumerate(backend_configs):
        out_dir = tmp_path / f'run_{idx}_{name}'
        resp = client.post(
            '/infer/run',
            data={'savepath': str(out_dir), 'resume': 'No', **extra},
        )
        assert resp.status_code == 200
        task = _wait_for_task(resp.text, timeout=120.0)
        assert task['status'] == 'done', f'{name} failed: {task.get("error")}'

        sid = client.cookies.get(main.SESSION_COOKIE)
        ist = state.get(sid)['infer_state']
        assert '90% CI' in ist['result']
        assert 'Weight' in ist['stat_ic']
        if name in ('emcee', 'dynesty', 'ultranest', 'nautilus'):
            assert 'WAIC' in ist['stat_ic']
            assert 'lnZ' in ist['stat_ic']

    # Verify corner plot renders cleanly without raw LaTeX '$'
    corner = client.get('/infer/plots/corner')
    assert corner.status_code == 200
    assert 'plotly' in corner.text.lower()
    assert 'p1(alpha)' in corner.text
    assert r'$\alpha$' not in corner.text

    # Verify spectra plot styles + rebin toggle
    for style in ('CE', 'CC', 'vFv'):
        spec = client.get(f'/infer/plots/spectra?style={style}&rebin=true')
        assert spec.status_code == 200
        assert 'plotly' in spec.text.lower()

    # Verify Flux tab endpoint
    flux = client.post(
        '/infer/flux',
        data={'mkey': 'Model1', 'emin': '10', 'emax': '1000', 'negrid': '200', 'time': ''},
    )
    assert flux.status_code == 200
    assert 'Energy flux' in flux.text
    assert 'Photon flux' in flux.text
    assert '90% CI' in flux.text

    bad_flux = client.post('/infer/flux', data={'mkey': 'Model1', 'emin': '100', 'emax': '10'})
    assert '0 &lt; emin &lt; emax' in bad_flux.text

    # Verify history switching + isolated post.Model flux calculation
    sel = client.post('/infer/history/select', data={'idx': '1'})
    assert sel.status_code == 200
    flux_prev = client.post(
        '/infer/flux',
        data={'mkey': 'Model1', 'emin': '10', 'emax': '1000', 'negrid': '200', 'time': ''},
    )
    assert flux_prev.status_code == 200
    assert 'Energy flux' in flux_prev.text

    # Verify run comparison across history
    cmp_html = client.get('/infer/compare')
    assert cmp_html.status_code == 200
    assert 'compare-table' in cmp_html.text

    # Verify .zip export with zero save_errors.log and both plotly .html and matplotlib .pdf
    dl = client.get('/infer/download')
    assert dl.status_code == 200
    zip_path = tmp_path / 'download.zip'
    zip_path.write_bytes(dl.content)
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
    assert not any(n.endswith('save_errors.log') for n in names), names
    assert any(n.endswith('ctsspec.html') for n in names), names
    assert any(n.endswith('ctsspec.pdf') for n in names), names
    assert any(n.endswith('corner.html') for n in names), names
    assert any(n.endswith('corner.pdf') for n in names), names


def test_degenerate_corner_plot_returns_warning_not_crash(client: TestClient):
    """Verify _corner_plot_div handles degenerate posteriors cleanly without crashing."""

    from bayspec.infer.analyzer import Posterior
    import numpy as np

    class _DegeneratePost(Posterior):
        def __init__(self):
            pass

        @property
        def free_nparams(self):
            return 2

        @property
        def param_sample(self):
            return np.zeros((2, 2))

    html = main._corner_plot_div(_DegeneratePost())
    assert 'too degenerate' in html


@pytest.mark.skipif(
    not QUICKSTART_DIR.exists() or not main._AVAILABLE_BACKENDS.get('multinest', False),
    reason='Requires example data and compiled MultiNest library',
)
def test_multinest_locked_execution(client: TestClient, tmp_path):
    """Verify MultiNest runs cleanly under _MULTINEST_LOCK with verbose=False."""

    _setup_pl_fit(client)
    out_dir = tmp_path / 'run_multinest'
    resp = client.post(
        '/infer/run',
        data={
            'sampler': 'multinest',
            'nlive': 50,
            'random_seed': '42',
            'savepath': str(out_dir),
            'resume': 'No',
        },
    )
    assert resp.status_code == 200
    task = _wait_for_task(resp.text, timeout=90.0)
    assert task['status'] == 'done', task.get('error')
    sid = client.cookies.get(main.SESSION_COOKIE)
    assert 'lnZ' in state.get(sid)['infer_state']['stat_ic']
