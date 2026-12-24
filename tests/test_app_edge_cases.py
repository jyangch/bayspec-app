"""Round-2 edge-case, multi-detector, time-dependent, and concurrency tests."""

from concurrent.futures import ThreadPoolExecutor
import html as html_lib
import json
from pathlib import Path
import re
import time
import zipfile

from fastapi.testclient import TestClient
import pytest

import main
import state

EXAMPLE_DATA = Path(__file__).resolve().parents[2] / 'bayspec' / 'examples' / 'data'
QUICKSTART_DIR = EXAMPLE_DATA / 'quickstart'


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


def _unit_files(prefix: str, *, include_bkg: bool = True) -> list[tuple]:
    """Build multipart file tuples for quickstart spectra ('me' or 'he')."""

    files = [
        (
            'src',
            (
                f'{prefix}.src',
                (QUICKSTART_DIR / f'{prefix}.src').read_bytes(),
                'application/octet-stream',
            ),
        ),
        (
            'rsp',
            (
                f'{prefix}.rsp',
                (QUICKSTART_DIR / f'{prefix}.rsp').read_bytes(),
                'application/octet-stream',
            ),
        ),
    ]
    if include_bkg:
        files.append(
            (
                'bkg',
                (
                    f'{prefix}.bkg',
                    (QUICKSTART_DIR / f'{prefix}.bkg').read_bytes(),
                    'application/octet-stream',
                ),
            )
        )
    return files


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_multi_unit_composed_model_discontinuous_notc_and_nou_plot(client: TestClient, tmp_path):
    """Test 2-detector Data, discontinuous notc, optimal rebn, tbabs*cpl, NoU plot, and manual fit."""

    client.post('/data/containers', data={'data_key': 'GRB'})
    r1 = client.post(
        '/data/containers/GRB/units',
        data={
            'unit_key': 'me',
            'stat': 'pgstat',
            'notc_str': '8-30;40-900',
            'grpg_method': 'optimal',
            'rebn_method': 'optimal',
            'rebn_min_sigma': '2',
        },
        files=_unit_files('me'),
    )
    assert r1.status_code == 200 and 'Loaded' in r1.text

    r2 = client.post(
        '/data/containers/GRB/units',
        data={
            'unit_key': 'he',
            'stat': 'pgstat',
            'notc_str': '200-5000',
            'grpg_method': 'threshold',
            'grpg_min_evt': '20',
        },
        files=_unit_files('he'),
    )
    assert r2.status_code == 200 and 'Loaded' in r2.text

    # Re-uploading under an existing unit_key with invalid config must display unit_error visibly.
    r_bad_overwrite = client.post(
        '/data/containers/GRB/units',
        data={'unit_key': 'me', 'stat': 'cstat', 'notc_str': '8-900'},
        files=_unit_files('me', include_bkg=False),
    )
    assert r_bad_overwrite.status_code == 200
    assert 'requires a background spectrum' in r_bad_overwrite.text

    # Compose tbabs * cpl; verify NoU preview on tbabs and vFv preview on composed model.
    client.post('/model/models', data={'model_key': 'AbsCPL'})
    client.post(
        '/model/models/AbsCPL/components',
        data={'library': 'local', 'comp_type': 'tbabs', 'comp_key': 'tbabs'},
    )
    client.post(
        '/model/models/AbsCPL/components',
        data={'library': 'local', 'comp_type': 'cpl', 'comp_key': 'cpl'},
    )
    comp_resp = client.post('/model/models/AbsCPL/compose', data={'expression': 'tbabs * cpl'})
    assert comp_resp.status_code == 200
    assert 'tbabs*cpl' in comp_resp.text.replace(' ', '')

    p_nou = client.get('/model/models/AbsCPL/plot?style=NoU&comps=tbabs&e_lo=-1&e_hi=2')
    assert p_nou.status_code == 200 and 'plotly' in p_nou.text.lower()
    p_vfv = client.get('/model/models/AbsCPL/plot?style=vFv&comps=*,cpl&e_lo=0&e_hi=4')
    assert p_vfv.status_code == 200 and 'plotly' in p_vfv.text.lower()

    client.post('/data/containers/GRB/bind', data={'model_key': 'AbsCPL'})
    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    client.post('/infer/confirm')

    # Manual fit stat & plot
    m_stat = client.post('/infer/manual', data={'par_val_1': '0.1', 'par_val_2': '-1.2'})
    assert m_stat.status_code == 200 and 'stat-tile' in m_stat.text
    m_plot = client.get('/infer/manual/plot')
    assert m_plot.status_code == 200 and 'plotly' in m_plot.text.lower()

    # Run lmfit and check Spectra with rebin=true and rebin=false
    run_resp = client.post(
        '/infer/run',
        data={'sampler': 'lmfit', 'savepath': str(tmp_path / 'out_multi'), 'resume': 'No'},
    )
    task = _wait_for_task(run_resp.text)
    assert task['status'] == 'done', task.get('error')

    for rebin_flag in ('true', 'false'):
        sp = client.get(f'/infer/plots/spectra?style=CE&rebin={rebin_flag}')
        assert sp.status_code == 200 and 'plotly' in sp.text.lower()
        assert '&sigma;' not in sp.text

    sp_vfv = client.get('/infer/plots/spectra?style=vFv&rebin=true')
    assert sp_vfv.status_code == 200
    assert '&nu;' not in sp_vfv.text
    assert '&sigma;' not in sp_vfv.text

    # Verify Bootstrap flux uses MLE (Truth) label.
    flx = client.post('/infer/flux', data={'mkey': 'AbsCPL', 'emin': '10', 'emax': '1000', 'negrid': '200'})
    assert flx.status_code == 200
    assert 'MLE (Truth)' in flx.text

    # Verify Spectra tab markup targets #spectra-plot-container so controls survive first click.
    infer_page = client.get('/infer').text
    assert 'data-target="#spectra-plot-container"' in infer_page


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_multi_pair_link_unlink_and_binding_cleanup(client: TestClient, tmp_path):
    """Test two Data<->Model pairs with parameter linking, unlinking, and delete binding cleanup."""

    for dk, mk, prefix in (('D1', 'M1', 'me'), ('D2', 'M2', 'he')):
        client.post('/data/containers', data={'data_key': dk})
        client.post(
            f'/data/containers/{dk}/units',
            data={'unit_key': prefix, 'stat': 'pgstat', 'notc_str': '200-900', 'grpg_method': 'optimal'},
            files=_unit_files(prefix),
        )
        client.post('/model/models', data={'model_key': mk})
        client.post(
            f'/model/models/{mk}/components',
            data={'library': 'local', 'comp_type': 'pl', 'comp_key': 'pl'},
        )
        client.post(f'/model/models/{mk}/compose', data={'expression': 'pl'})
        client.post(f'/data/containers/{dk}/bind', data={'model_key': mk})

    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    sid = client.cookies.get(main.SESSION_COOKIE)
    infer = state.get(sid)['infer']
    free_before = infer.free_nparams
    assert free_before == 4

    # Link alpha of M1 (par#1) and alpha of M2 (par#3)
    client.post('/infer/link', data={'npids': '2', 'pid_0': '1', 'pid_1': '3'})
    assert infer.free_nparams == 3

    # Confirm and run lmfit; verify the rebuilt MaxLikeFit keeps 3 free params (links preserved).
    client.post('/infer/confirm')
    run_resp = client.post(
        '/infer/run',
        data={'sampler': 'lmfit', 'savepath': str(tmp_path / 'out_linked'), 'resume': 'No'},
    )
    task = _wait_for_task(run_resp.text)
    assert task['status'] == 'done', task.get('error')
    assert state.get(sid)['infer_state']['posterior'].free_nparams == 3

    # Unlink all restores 4 free params.
    client.post('/infer/unlink_all')
    assert state.get(sid)['infer'].free_nparams == 4

    # Deleting D1 clears M1's data_binding; deleting M2 clears D2's model_binding.
    client.post('/model/models/M1/bind', data={'data_key': 'D1'})
    client.delete('/data/containers/D1')
    assert state.get(sid)['model_state']['M1'].get('data_binding') is None

    client.delete('/model/models/M2')
    assert state.get(sid)['data_state']['D2'].get('model_binding') is None


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_pstat_without_bkg_and_1d_fit_end_to_end(client: TestClient, tmp_path):
    """Test source-only pstat (no bkg) and 1D free-parameter fits across 5 backends + zip."""

    client.post('/data/containers', data={'data_key': 'SrcOnly'})
    resp = client.post(
        '/data/containers/SrcOnly/units',
        data={'unit_key': 'me_src', 'stat': 'pstat', 'notc_str': '8-900', 'grpg_method': 'optimal'},
        files=_unit_files('me', include_bkg=False),
    )
    assert resp.status_code == 200 and 'Loaded' in resp.text

    plot_resp = client.get('/data/containers/SrcOnly/units/me_src/plot?style=CE')
    assert plot_resp.status_code == 200 and 'plotly' in plot_resp.text.lower()

    client.post('/model/models', data={'model_key': 'M1D'})
    client.post(
        '/model/models/M1D/components',
        data={'library': 'local', 'comp_type': 'pl', 'comp_key': 'pl'},
    )
    # Freeze BOTH parameters first to test 0-free-parameter rejection
    client.post(
        '/model/models/M1D/components/pl/update',
        data={
            'par_val_1': '-1.5',
            'par_prior_1': 'frozen',
            'par_val_2': '0.0',
            'par_prior_2': 'frozen',
        },
    )
    client.post('/model/models/M1D/compose', data={'expression': 'pl'})
    client.post('/data/containers/SrcOnly/bind', data={'model_key': 'M1D'})
    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    client.post('/infer/confirm')

    resp_0d = client.post('/infer/run', data={'sampler': 'emcee', 'nstep': 100, 'discard': 20})
    assert 'At least 1 free parameter is required' in resp_0d.text

    # Unfreeze logA -> 1 free parameter
    client.post(
        '/model/models/M1D/components/pl/update',
        data={'par_val_2': '0.0', 'par_prior_2': 'unif(-5, 5)'},
    )
    # emcee discard >= nstep guard
    resp_bad_emcee = client.post(
        '/infer/run',
        data={'sampler': 'emcee', 'nstep': 100, 'discard': 100},
    )
    assert 'must be smaller than nstep' in resp_bad_emcee.text

    # ultranest nlive < 40 guard
    resp_bad_un = client.post(
        '/infer/run',
        data={'sampler': 'ultranest', 'nlive': 30, 'dlogz': 2.0},
    )
    assert 'ultranest requires nlive >= 40' in html_lib.unescape(resp_bad_un.text)

    for name, extra in (
        ('lmfit', {'sampler': 'lmfit'}),
        ('iminuit', {'sampler': 'iminuit', 'ncall': 1000}),
        ('emcee', {'sampler': 'emcee', 'nstep': 60, 'discard': 10, 'random_seed': '42'}),
        ('dynesty', {'sampler': 'dynesty', 'nlive': 30, 'dlogz': 2.0, 'random_seed': '42'}),
        ('ultranest', {'sampler': 'ultranest', 'nlive': 40, 'dlogz': 2.0, 'random_seed': '42'}),
    ):
        run_resp = client.post(
            '/infer/run',
            data={'savepath': str(tmp_path / f'1d_{name}'), 'resume': 'No', **extra},
        )
        task = _wait_for_task(run_resp.text)
        assert task['status'] == 'done', f'1D {name} failed: {task.get("error")}'

    # Verify 1D corner, spectra, flux, and download
    assert 'plotly' in client.get('/infer/plots/corner').text.lower()
    assert 'plotly' in client.get('/infer/plots/spectra?style=CE').text.lower()
    flux = client.post('/infer/flux', data={'mkey': 'M1D', 'emin': '10', 'emax': '1000', 'negrid': '200'})
    assert flux.status_code == 200 and 'Energy flux' in flux.text

    dl = client.get('/infer/download')
    assert dl.status_code == 200
    zpath = tmp_path / '1d.zip'
    zpath.write_bytes(dl.content)
    with zipfile.ZipFile(zpath) as zf:
        names = zf.namelist()
    assert not any(n.endswith('save_errors.log') for n in names), names


def test_cfg_str_none_rollback_and_schema_change(client: TestClient):
    """Test eatssync str/None Cfg rendering, bad Cfg rollback without 500, and cpl vfv_peak toggle."""

    client.post('/model/models', data={'model_key': 'SyncM'})
    card = client.post(
        '/model/models/SyncM/components',
        data={'library': 'local', 'comp_type': 'eatssync', 'comp_key': 'eats'},
    )
    assert card.status_code == 200
    assert 'placeholder="None (optional)"' in card.text
    assert 'value="rate"' in card.text

    sid = client.cookies.get(main.SESSION_COOKIE)
    eats = state.get(sid)['model_component']['SyncM']['eats']

    # Invalid norm_mode rolls back cleanly instead of causing HTTP 500.
    cfg_rows = eats.cfg_info.data_dict
    norm_idx = cfg_rows['cfg#'][cfg_rows['Parameter'].index('norm_mode')]
    theta_idx = cfg_rows['cfg#'][cfg_rows['Parameter'].index('theta_j')]

    bad = client.post(
        '/model/models/SyncM/components/eats/update',
        data={f'cfg_{norm_idx}': 'invalid_mode'},
    )
    assert bad.status_code == 200
    assert 'Invalid config value for norm_mode' in html_lib.unescape(bad.text)
    assert eats.config['norm_mode'].val == 'rate'

    # Optional None Cfg accepts float and resets cleanly back to None.
    ok_set = client.post(
        '/model/models/SyncM/components/eats/update',
        data={f'cfg_{theta_idx}': '0.1'},
    )
    assert ok_set.status_code == 200
    assert eats.config['theta_j'].val == 0.1

    ok_clear = client.post(
        '/model/models/SyncM/components/eats/update',
        data={f'cfg_{theta_idx}': ''},
    )
    assert ok_clear.status_code == 200
    assert eats.config['theta_j'].val is None

    # cpl vfv_peak toggle changes parameter schema (logEp -> logEc) cleanly without crashing.
    client.post('/model/models', data={'model_key': 'CPLM'})
    client.post(
        '/model/models/CPLM/components',
        data={'library': 'local', 'comp_type': 'cpl', 'comp_key': 'cpl'},
    )
    cpl_comp = state.get(sid)['model_component']['CPLM']['cpl']
    assert 'log$E_p$' in cpl_comp.params
    vfv_idx = cpl_comp.cfg_info.data_dict['cfg#'][
        cpl_comp.cfg_info.data_dict['Parameter'].index('vfv_peak')
    ]
    toggled = client.post(
        '/model/models/CPLM/components/cpl/update',
        data={f'cfg_{vfv_idx}': 'false', 'par_val_2': '999'},
    )
    assert toggled.status_code == 200
    assert 'log$E_c$' in cpl_comp.params
    # Stale par_val_2 from before schema switch must not overwrite the new logEc default.
    assert cpl_comp.params['log$E_c$'].val != 999.0

    # Invalid prior surfaces error visibly.
    bad_prior = client.post(
        '/model/models/CPLM/components/cpl/update',
        data={'par_prior_1': 'bogus(1, 2)'},
    )
    assert bad_prior.status_code == 200
    assert 'Invalid prior' in html_lib.unescape(bad_prior.text)


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_time_interval_model_and_flux_and_parallel_n_workers(client: TestClient, tmp_path):
    """Test time-dependent model with (t1, t2) interval, Flux(time), and n_workers=2."""

    client.post('/data/containers', data={'data_key': 'TimeD'})
    r = client.post(
        '/data/containers/TimeD/units',
        data={
            'unit_key': 'me_t',
            'stat': 'pgstat',
            'notc_str': '8-900',
            'grpg_method': 'optimal',
            'time': '15.0, 25.0',
            'ntgrid': '3',
        },
        files=_unit_files('me'),
    )
    assert r.status_code == 200 and 'Loaded' in r.text

    client.post('/model/models', data={'model_key': 'TimeM'})
    client.post(
        '/model/models/TimeM/components',
        data={'library': 'local', 'comp_type': 'hlecpl', 'comp_key': 'hlecpl'},
    )
    # Freeze t0=0 and tc=10 so hlecpl stays in its physical domain T > tc during lmfit.
    client.post(
        '/model/models/TimeM/components/hlecpl/update',
        data={
            'par_val_4': '0',
            'par_prior_4': 'frozen',
            'par_val_5': '10',
            'par_prior_5': 'frozen',
        },
    )
    client.post('/model/models/TimeM/compose', data={'expression': 'hlecpl'})
    client.post('/data/containers/TimeD/bind', data={'model_key': 'TimeM'})
    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    client.post('/infer/confirm')

    run_resp = client.post(
        '/infer/run',
        data={'sampler': 'lmfit', 'savepath': str(tmp_path / 'out_time'), 'resume': 'No'},
    )
    task = _wait_for_task(run_resp.text)
    assert task['status'] == 'done', task.get('error')

    flux_t = client.post(
        '/infer/flux',
        data={'mkey': 'TimeM', 'emin': '10', 'emax': '1000', 'negrid': '200', 'time': '15.0, 25.0'},
    )
    assert flux_t.status_code == 200 and 'Energy flux' in flux_t.text

    # Parallel spawn n_workers=2 on a native bayspec model (pl) via emcee
    client.post('/model/models', data={'model_key': 'ParPL'})
    client.post(
        '/model/models/ParPL/components',
        data={'library': 'local', 'comp_type': 'pl', 'comp_key': 'pl'},
    )
    client.post('/model/models/ParPL/compose', data={'expression': 'pl'})
    client.post('/data/containers/TimeD/bind', data={'model_key': 'ParPL'})
    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    client.post('/infer/confirm')

    par_resp = client.post(
        '/infer/run',
        data={
            'sampler': 'emcee',
            'nstep': 60,
            'discard': 10,
            'n_workers': 2,
            'random_seed': '42',
            'savepath': str(tmp_path / 'out_workers2'),
            'resume': 'No',
        },
    )
    par_task = _wait_for_task(par_resp.text, timeout=90.0)
    assert par_task['status'] == 'done', par_task.get('error')
    assert any('n_workers=2' in m for m in par_task['messages'])


@pytest.mark.skipif(not QUICKSTART_DIR.exists(), reason='Example FITS data not available')
def test_history_download_isolation_config_legacy_import_and_concurrency(client: TestClient, tmp_path):
    """Test history-specific zip download, legacy v1 config import, reset, and concurrent downloads."""

    client.post('/data/containers', data={'data_key': 'HD'})
    client.post(
        '/data/containers/HD/units',
        data={'unit_key': 'me', 'stat': 'pgstat', 'notc_str': '8-900', 'grpg_method': 'optimal'},
        files=_unit_files('me'),
    )
    client.post('/model/models', data={'model_key': 'HM'})
    client.post(
        '/model/models/HM/components',
        data={'library': 'local', 'comp_type': 'pl', 'comp_key': 'pl'},
    )
    client.post('/model/models/HM/compose', data={'expression': 'pl'})
    client.post('/data/containers/HD/bind', data={'model_key': 'HM'})
    client.post('/infer/build')
    client.post('/infer/confirm_pairs')
    client.post('/infer/confirm')

    dir1 = tmp_path / 'hist_run1_lmfit'
    dir2 = tmp_path / 'hist_run2_emcee'
    t1 = _wait_for_task(
        client.post('/infer/run', data={'sampler': 'lmfit', 'savepath': str(dir1)}).text
    )
    assert t1['status'] == 'done'
    t2 = _wait_for_task(
        client.post(
            '/infer/run',
            data={'sampler': 'emcee', 'nstep': 60, 'discard': 10, 'savepath': str(dir2)},
        ).text
    )
    assert t2['status'] == 'done'

    # Switch back to Run #1 (idx=1) and download -> must zip dir1, not dir2!
    client.post('/infer/history/select', data={'idx': '1'})
    dl = client.get('/infer/download')
    assert dl.status_code == 200
    assert 'hist_run1_lmfit.zip' in dl.headers.get('content-disposition', '')

    # Concurrent downloads (exercises _MPL_LOCK without rcParams collisions).
    def _do_download():
        r = client.get('/infer/download')
        assert r.status_code == 200
        return len(r.content)

    with ThreadPoolExecutor(max_workers=2) as pool:
        sizes = list(pool.map(lambda _: _do_download(), range(2)))
    assert all(sz > 1000 for sz in sizes)

    # Export config, then import a legacy v1 JSON lacking 0.5.0 fields -> defaults preserved.
    exported = client.get('/config/export')
    assert exported.status_code == 200
    assert json.loads(exported.content)['version'] == 1

    legacy_payload = json.dumps(
        {
            'version': 1,
            'data_state': {},
            'model_state': {},
            'infer_state': {'sampler': 'emcee', 'nstep': 1000, 'discard': 100},
            'editor_state': {},
        }
    ).encode()
    imp = client.post(
        '/config/import',
        files={'config_file': ('legacy.json', legacy_payload, 'application/json')},
    )
    assert imp.status_code == 200
    sid = client.cookies.get(main.SESSION_COOKIE)
    ist = state.get(sid)['infer_state']
    assert ist['neff'] == 3000
    assert ist['dlogz'] == 0.5
    assert ist['n_workers'] == 1

    # Reset session keeps session-scoped savepath and preserves custom models.
    state.get(sid)['custom_models']['keep_me'] = object
    rst = client.post('/config/reset')
    assert rst.status_code == 200
    assert 'keep_me' in state.get(sid)['custom_models']
    assert state.get(sid)['infer_state']['savepath'].startswith('output/')


def test_templates_have_no_html5_step_mismatch_or_redeclared_const():
    """Verify number inputs have valid default/min/step combos and HTMX partials avoid top-level const."""

    from decimal import Decimal

    tpl_dir = Path(__file__).resolve().parents[1] / 'templates'
    for tpl in sorted(tpl_dir.rglob('*.html')):
        text = tpl.read_text()
        for tag in re.findall(r'<input\b[^>]*type="number"[^>]*>', text):
            step_m = re.search(r'step="([^"]+)"', tag)
            min_m = re.search(r'min="([^"]+)"', tag)
            val_m = re.search(r'value="([0-9.+-]+)"', tag)
            if not (step_m and min_m and val_m):
                continue
            step_str = step_m.group(1)
            if step_str == 'any':
                continue
            step = Decimal(step_str)
            lo = Decimal(min_m.group(1))
            val = Decimal(val_m.group(1))
            assert val >= lo, f'{tpl.name}: value {val} < min {lo} in {tag}'
            assert (val - lo) % step == 0, f'{tpl.name}: HTML5 stepMismatch in {tag}'

    infer_panel = (tpl_dir / 'partials' / 'infer_panel.html').read_text()
    script_blocks = re.findall(r'<script>(.*?)</script>', infer_panel, flags=re.DOTALL)
    for block in script_blocks:
        for line in block.splitlines():
            assert not re.match(r'^(?:const|let)\s+', line), (
                f'Top-level const/let in HTMX partial breaks re-swap: {line}'
            )
