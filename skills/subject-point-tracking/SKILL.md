---
name: subject-point-tracking
description: Independently track subjects with SAM 2.1, export masks, track points with CoTracker3, select reference-frame targets with LocateAnything, correct tracking and review results. Local Python only; no Resolve integration.
---

# Subject & Point Tracking

Runtime source: the installed source directory. Override with `SPT_ROOT`; never infer runtime from the plugin cache or current directory.

Use installed STDIO tools for `doctor`, `start_tracking_job`, `get_job_status`, `cancel_job`, `correct_tracking`, `export_results`. If tools are not exposed in this thread, use the same backend:

```powershell
py -3.12 .\scripts\launch.py doctor
py -3.12 .\scripts\launch.py run --request .\examples\sam-request.json
```

Read the runtime README for CLI examples and `docs/validation.json` for actual tested status. Do not substitute installed files for runtime evidence.

For interactive video import, launch `Start-UI.cmd` and use the native “选择视频” file picker or drop a video into the import area. Path entry requires an actual file, not a folder. Imports are byte-preserving local copies under `runs/imports`; files above 2 GB use the full-path route. Load a video and annotate before starting. See `docs/ui-v2-validation.json` and `tests/ui-import.cjs` for the browser workflow regression.

Route subject/mask tasks to SAM, point/anchor tasks to CoTracker, and natural-language reference-frame requests to `locate`. Save original user wording; translate faithfully into a visual English phrase. Locate cannot establish fastest/continuous movement from a single frame. Open candidate previews and require explicit selection via `select`; never silently pick candidate zero. If unavailable, use manual annotation while reporting natural-language localization unavailable.

All requests use oriented source-display pixels, x right/y down, zero-based frame indices; source timestamps are recorded from ffprobe. Prompt object IDs remain explicit. Invisible or uncertain points are not reliable anchors. SAM masks are segmentation proxies, not film-quality alpha. No camera solving, matting, planar replacement or 3D claims.

For long point tasks use online mode (windowed, not zero-latency). SAM uses bounded segments with overlap masks and automatic memory offload; review joins. Shot cuts require new prompts. Full occlusion/reappearance remains unverified identity until a user correction. `correct` without target/range options and `resume` retain full replay behavior. New `correct` with target_ids/start_frame/end_frame recomputes only that scope and verifies/copies all other masks into a new revision. Refuse reuse on fingerprint, model or artifact mismatch; never silently replay the full source.

Use only explicit video paths or examples; never scan other video projects. Do not overwrite sources, modify other plugins/environments, or invoke Resolve. Preserve prior jobs. Models load in workers only. CPU needs explicit allow_cpu and a <=60-frame range. CoTracker and LocateAnything require enabled local license configuration and purpose matching recorded terms; self-use is not a general commercial exception. See THIRD_PARTY_NOTICES.md.

After a run inspect manifest, QC and actual overlay/black/white review images. Report device, processed range, timing and untested limitations. Do not invent identity confidence or ground-truth metrics. A completed worker still needs visual review.

Current default: WSL ROCm GPU via launch.py --exec. Consult docs/gpu-full-validation.json for the full-video witness. In the UI use full-video by default or the 24-frame short test; new UI explicitly submits direction=both and accepts any clear seed frame; direction defaults to forward for legacy requests. Shot cuts require per-shot prompts. See scripts/repair_wsl_runtime.py for the plugin-only HSA repair after replacing torch. Native CPU fallback is optional and remains bounded.

Version 0.2: use the target list (automatic IDs, editable names and colors). All geometry stays in original display pixels after zoom/pan. Default practical export omits float logits; enable debug_output only when needed. Read docs/UPGRADE.md and docs/upgrade-validation.json for timings and real checks. Computation completed is separate from PENDING visual review; anomalies are engineering heuristics, not confidence.

Localization uses a supervised asynchronous job, one warm model process, a 300-second timeout, and the existing tracking GPU file lock. Use the UI's stage/elapsed display and cancel button; repeated matching requests are coalesced. The UI previews candidates separately and confirms them into the current target before ordinary tracking. CLI `locate` remains synchronous over the same supervisor. Only hash-verified completed results may be cached; model reuse and result-cache timings are not inference speeds. Read docs/LOCALIZATION.md and docs/locate-performance.json. Retain slow/SDPA unless the documented hybrid comparison gate passes. Wait for active work before restarting the service; refresh existing pages afterward.


Version 0.3: read docs/RELATIONS-0.3.md. Use analyse_target_relations / get_relation_status (or CLI relations / relation-status) for explicit boxes on one source frame. Analyse only user-selected regions, preserve IDs, and never treat relation scores as identity confidence. Relation suggestions select targets but do not rewrite masks or automatically accept occlusion recovery. Keep the isolated ONNX CPU environment independent of the verified ROCm environment. UI frame cache is lossless and bounded; original video and masks remain immutable. Preserve upstream attribution and the full modified source offer.
