<p align="center">
  <a href="https://huggingface.co/spaces/jyangch/bayspec">
    <img src="static/logo.svg" alt="BaySpec" height="72">
  </a>
</p>

<p align="center">
  <strong>A Bayesian spectral fitting workbench for high-energy astrophysics.</strong><br/>
  OGIP spectra in. Composed models. Posterior out. All in your browser.
</p>

<p align="center">
  <a href="https://huggingface.co/spaces/jyangch/bayspec"><img alt="Live demo on Hugging Face Spaces" src="https://img.shields.io/badge/Space-Live%20demo-FFD21E?labelColor=1f2937"></a>
  <a href="https://pypi.org/project/bayspec/"><img alt="Powered by bayspec" src="https://img.shields.io/badge/engine-bayspec-4F46E5?labelColor=1f2937"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?labelColor=1f2937&logo=python&logoColor=white">
  <a href="LICENSE"><img alt="License GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-06B6D4?labelColor=1f2937"></a>
</p>

---

BaySpec is the browser-side companion to the
[`bayspec`](https://github.com/jyangch/bayspec) library. Drop in OGIP
spectra, compose models from four component libraries, and run a Bayesian
sampler or maximum-likelihood optimizer — without writing a line of glue
code. Progress streams back live over SSE, and the whole session
export/imports as a single JSON.

> **Try it now** → [huggingface.co/spaces/jyangch/bayspec](https://huggingface.co/spaces/jyangch/bayspec)

## Highlights

- **Drag-in OGIP spectra.** Source / background / response triplets parse
  on upload; metadata, counts, exposure, and effective area surface
  immediately.
- **Four component libraries.** Local (`bayspec`), `astromodels`, XSPEC
  (when available), and your own Python functions registered live from the
  Model page. Compose with simple algebra: `tbabs * cpl`.
- **Auto-paired inference.** Every Data ↔ Model binding becomes a fitting
  pair. Tweak, freeze, or link parameters across pairs.
- **emcee, ultranest, ML.** Bayesian samplers by default, plus a
  maximum-likelihood optimizer for quick checks. Live progress over SSE.
- **Recent runs at a glance.** Last 3 inferences as chips in the Inference
  panel, with a stale-binding warning if the displayed run no longer
  matches the current setup.
- **Compare runs.** Side-by-side best-fit ± 1σ across history entries,
  CSV-exportable.
- **Save & resume.** Bundle every UI choice and parameter into a portable
  JSON file. FITS uploads stay local — re-attach them after import.
- **Reset, never restart.** Wipe Data / Models / Pairs / Inference in one
  click; custom-model registrations survive.
- **Workflow at a glance.** A five-stage Data → Model → Pairs → Inference
  → Analyzer indicator in the sidebar tracks where you are.

## Quickstart

Requires Python 3.12+.

```sh
git clone https://github.com/jyangch/bayspec_app.git
cd bayspec_app

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn main:app --reload
```

Open <http://127.0.0.1:8000> and follow the workflow:
**Data** (upload spectra) → **Model** (pick or compose components, bind to
a Data container) → **Inference** (configure sampler, run, inspect
posterior).

### XSPEC components (optional)

The XSPEC library tab activates only if `xspec` is importable in your
Python environment. The rest of the app works without it.

## Run on Hugging Face Spaces

A live, public deployment lives at
<https://huggingface.co/spaces/jyangch/bayspec>. This repo doubles as a
Docker-SDK Space — the YAML header at the top of this README and the
`Dockerfile` are everything HF needs to build and serve the app.

The HF free tier resets the filesystem on container restart, so uploaded
FITS files and exported fits are lost between sleeps. Enable Persistent
Storage in the Space settings if that matters.

## Under the hood

```
main.py              FastAPI app — every route, helper, and SSE worker
state.py             Per-session in-memory state store (cookie-keyed)
templates/           Jinja2 templates (base.html + one per page + partials)
static/style.css     UI styles (design tokens, components, layout)
static/app.js        Tiny client-side glue (HTMX is the main driver)
static/logo.svg      The badge above
docs/                Internal conventions (docstring standard, etc.)
```

A single FastAPI process, no JS framework — HTMX swaps server-rendered
fragments into the page. All session data lives in a per-process dict
keyed by a cookie; restarting the server clears every session.

## Citation and upstream

BaySpec is a front-end. The fitting machinery lives in the
[`bayspec`](https://pypi.org/project/bayspec/) library — please cite that
project when publishing results.

## License

GPL-3.0 — see [`LICENSE`](LICENSE).
