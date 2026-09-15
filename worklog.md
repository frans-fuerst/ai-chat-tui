# Worklog

| started (UTC) | duration | prompt | result |
|---|---|---|---|
| 2026-09-15 14:19:17 | 90s | "go!" (Step 1: PyQt6 skeleton pic_prompts.py + fake SVG worker) | ran OK offscreen, 30 rows x 2 cells rendered |
| 2026-09-15 14:34:30 | 380s | "go 2" (Step 2: src.chat LLM worker + prompts-list-testing.txt) | 12/12 SVGs generated+rendered, ~15s each |
| 2026-09-15 15:26:18 | 2100s | "read defaults from svg_gen.yaml, dated dir, argv prompts file" + full run launched | config from yaml only; outdir %Y-%m-%d_%H-%M-%S; 8/60 imgs so far (~135s each) |
| 2026-09-15 15:35:50 | finished early (killed at 15:34) | "proceed, do not wait for completion" | run stopped by user after 11/60 images; app confirmed working |
| 2026-09-15 17:52:48 | 1050s | auto-fit grid + argv[2] images/prompt | relayout verified at 980/1400/2200/640/360 px with 2 and 3 imgs/prompt; live smoke test OK (1 real image) |
| 2026-09-15 18:03:24 | 330s | show error text in cell for invalid SVGs | verified: parse-invalid, blank-render and LLM-error all display message; bad output saved as *.error.svg |
| 2026-09-15 18:32:50 | 700s | fast-default request-data merged w/ yaml (re-read per image) + live green-on-dark stream overlay + params tooltip | verified: 22 config reads for 22 imgs, overlay streams then hides, tooltip has prompt+params |
| 2026-09-15 18:49:31 | 600s | stream overlay: full area, no scrollbars, mouse-transparent + live token count in tooltip | verified: overlay=cell size, bars hidden, auto-scroll to end, WA_TransparentForMouseEvents, completion_tokens via stream_options.include_usage |
| 2026-09-15 19:36:58 | 600s | live stats bar (s/tok/tok-s) + tooltip stats + generation.log | verified: 20px bottom strip, log+stats fill cell, JSONL per file incl. errors, server usage vs chunk estimate |
