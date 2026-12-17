# AI Provider Models — Passing Test Results (2026-12-14)

**Repository:** `govindaala/got-project`  
**Test branch:** `test/ai-provider-full-matrix-2026-12-14`  
**Pull request:** [#83 — Test all models for Gemini, Groq, NVIDIA, Z.ai and Exa](https://github.com/govindaala/got-project/pull/83)  
**Workflow run:** [49337459281](https://github.com/govindaala/got-project/actions/runs/49337459281)  
**Tested commit:** `91baf934335d8c36679518e1f8324faaf2419584`

This document records the models and API checks that returned **PASS** in the second provider-matrix run. A PASS means the particular smoke test used by the workflow succeeded; it is not a guarantee of permanent availability, free usage, production suitability, or every modality/endpoint working.

## Passing models

### Google Gemini

- `gemini-3-flash-preview`
- `gemini-3.1-flash-lite`
- `gemini-3.1-flash-lite-preview`
- `gemini-3.5-flash-lite`
- `gemini-flash-lite-latest`
- `gemini-robotics-er-2-preview`
- `gemma-4-26b-a4b-it`
- `gemma-4-31b-it`

### Groq — Chat

- `allam-2-7b`
- `qwen/qwen3.8-27b`

### Groq — Speech-to-text

- `whisper-large-v3`
- `whisper-large-v3-turbo`

### NVIDIA

- `minimaxai/minimax-m3.1-flash`
- `mistralai/mistral-large-4-1t-a52b`
- `nvidia/ising-calibration-1.5-31b`
- `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`
- `nvidia/nemotron-3-ultra-550b-a55b`
- `nvidia/nemotron-3.5-lightning-30b-a3b`
- `nvidia/nemotron-3.5-super-vl-120b-a12b`
- `nvidia/riva-translate-4b-instruct-v2`
- `poolside/laguna-xs-2.1`
- `stepfun-ai/step-5-preview`
- `thinkingmachines/inkling-2-mini`
- `thinkingmachines/inkling-2-small`
- `z-ai/glm-5.3-flash`

## Passing API checks (not model IDs)

- **Gemini model catalog discovery** — PASS
- **Groq model catalog discovery** — PASS
- **NVIDIA model catalog discovery** — PASS
- **Z.ai model catalog discovery** — PASS
- **Exa Search API** — PASS

## Run summary

| Result | Count |
|---|---:|
| PASS | 30 |
| FAIL | 28 |
| INCONCLUSIVE | 46 |
| **Total records** | **104** |

The 30 PASS records include 25 model tests, 4 provider-catalog discovery checks, and 1 Exa Search API check.

## Important interpretation

- Z.ai's 13 model probes were inconclusive because the API reported insufficient balance or no resource package. This does **not** establish that those models are broken.
- Several Gemini and NVIDIA failures/inconclusive results were caused by quota limits, timeouts, endpoint compatibility, or provider-side availability. Do not treat every non-PASS as a confirmed model defect.
- Groq's two Orpheus tests required terms acceptance. Groq GPT-OSS responses returned HTTP 200 but were not parsed as standard text by the test script; they are not listed as passing.
- This is a dated test snapshot. Re-run the matrix before relying on any model operationally.

