<p align="center">
  <a href="https://huggingface.co/spaces/jyangch/bayspec">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="static/logo-dark.svg">
      <img src="static/logo.svg" alt="BaySpec App" width="320">
    </picture>
  </a>
</p>

<p align="center">
  <strong>A Bayesian spectral fitting workbench for high-energy astrophysics.</strong><br/>
  OGIP spectra in. Composed models. Posterior out. All in your browser.
</p>

<p align="center">
  <a href="https://huggingface.co/spaces/jyangch/bayspec"><img alt="Live demo on Hugging Face Spaces" src="https://img.shields.io/badge/Space-Live%20demo-FFD21E?labelColor=1f2937"></a>
  <img alt="Version 0.5.0" src="https://img.shields.io/badge/version-0.5.0-4F46E5?labelColor=1f2937">
  <a href="https://pypi.org/project/bayspec/"><img alt="Powered by bayspec 0.5.0" src="https://img.shields.io/badge/engine-bayspec%200.5.0-06B6D4?labelColor=1f2937"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?labelColor=1f2937&logo=python&logoColor=white">
  <a href="LICENSE"><img alt="License GPL-3.0" src="https://img.shields.io/badge/license-GPL--3.0-9CA3AF?labelColor=1f2937"></a>
</p>

---

**BaySpec App** is a browser front-end for the
[`bayspec`](https://github.com/jyangch/bayspec) library — drop in OGIP
spectra, compose models from several component libraries, and run a
Bayesian sampler or maximum-likelihood optimizer without writing a line
of glue code. Inference progress streams back live over SSE, and a whole
session export/imports as a single JSON.

> **Try it now** → [huggingface.co/spaces/jyangch/bayspec](https://huggingface.co/spaces/jyangch/bayspec)

## Highlights

- **Drag-in OGIP Type I & II spectra.** Source / background / response
  files (`PHA`/`PHA2`, `RSP`/`RSP2`, `RMF`/`RMF2`, `ARF`/`ARF2` with
  optional row / `EXTVER` indices) parse on upload; supports
  `threshold` and Kaastra & Bleeker (2016) `optimal` grouping/rebinning,
  scalar or `(t1, t2)` time intervals, per-unit weights, and integration
  grid settings.
- **Four component libraries.** Local (`bayspec` 0.5+, including
  time-dependent synchrotron models `uzsync` and `eatssync`),
  `astromodels`, `Xspec` (with `abund`, `xsect`, and `cosmo` controls
  when installed), and your own Python functions registered live from
  the Model page. Compose with simple algebra: `tbabs * cpl`.
- **Auto-paired inference.** Every Data ↔ Model binding becomes a fitting
  pair. Tweak, freeze, or link parameters across pairs.
- **Seven inference backends.** Five Bayesian samplers — `emcee` (MCMC),
  `ultranest`, `dynesty`, `nautilus`, and `multinest` (nested sampling)
  — plus two maximum-likelihood optimisers (`lmfit` and `iminuit`) with
  bootstrap uncertainties. Availability is detected automatically at
  startup, progress streams over SSE, and multi-core `n_workers` is
  supported for native models.
- **Interactive Analyzer & Flux calculator.** Parameter summaries
  (including 1σ and 90% CIs), statistics (with optional unit weights),
  information criteria (`AIC`, `AICc`, `BIC`, `WAIC`, `lnZ`), interactive
  corner/data/model plots, integrated energy & photon flux computation,
  and one-click `.zip` export.
- **Recent runs at a glance.** Last 3 inferences as chips in the
  Inference panel, with a stale-binding warning if the displayed run no
  longer matches the current setup.
- **Compare runs.** Side-by-side best-fit ± 1σ across history entries,
  CSV-exportable.
- **Save & resume.** Bundle every UI choice and parameter into a portable
  JSON file. FITS uploads stay local — re-attach them after import.
- **Reset, never restart.** Wipe Data / Models / Pairs / Inference in one
  click; custom-model registrations survive.
- **Workflow at a glance.** A five-stage Data → Model → Pairs → Inference
  → Analyzer indicator in the sidebar tracks where you are.

## Quickstart

Requires Python 3.12+ and `bayspec>=0.5.0`.

```sh
git clone https://github.com/jyangch/bayspec-app.git
cd bayspec-app

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn main:app --reload
```

Open <http://127.0.0.1:8000> and follow the workflow:
**Data** (upload spectra) → **Model** (pick or compose components, bind
to a Data container) → **Inference** (configure sampler, run, inspect
posterior and flux).

### Optional components

- **Pure-pip nested samplers (`ultranest`, `dynesty`, `nautilus`)** —
  installed automatically via `bayspec[samplers]>=0.5.0` in
  `requirements.txt`. Note that `nautilus` requires at least 2 free
  parameters.
- **`Xspec` model library** — the XSPEC tab activates only if
  `xspec-models-cxc` (with HEASoft / Xspec ≥ 12.12.1) is importable in
  your Python environment.
- **MultiNest sampler** — requires compiled MultiNest + `pymultinest`;
  without it, `emcee`, `ultranest`, `dynesty`, `nautilus`, `lmfit`, and
  `iminuit` remain available.

## Run on Hugging Face Spaces

A live, public deployment lives at
<https://huggingface.co/spaces/jyangch/bayspec>. The Space is a Docker
SDK build of this repo — the included `Dockerfile` plus a small YAML
header on the Space-side README are everything HF needs to build and
serve the app.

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
static/logo.svg      Light-mode BaySpec logo (synced with bayspec)
static/logo-dark.svg Dark-mode BaySpec logo (synced with bayspec)
docs/                Internal conventions (docstring standard, etc.)
```

A single FastAPI process, no JS framework — HTMX swaps server-rendered
fragments into the page. All session data lives in a per-process dict
keyed by a cookie; restarting the server clears every session.

## Citation and upstream

BaySpec App is a front-end. The fitting machinery lives in the
[`bayspec`](https://pypi.org/project/bayspec/) library — please cite
that project when publishing results.

## License

GPL-3.0 — see [`LICENSE`](LICENSE).
