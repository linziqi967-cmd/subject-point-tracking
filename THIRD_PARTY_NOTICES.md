# Third-party sources and purpose restrictions

SAM 2 code and checkpoints: https://github.com/facebookresearch/sam2 — Apache-2.0.
CoTracker3 code and checkpoints: https://github.com/facebookresearch/co-tracker — CC-BY-NC-4.0. Noncommercial use only; research performed for commercial advantage is not automatically exempt.
LocateAnything-3B: https://huggingface.co/nvidia/LocateAnything-3B — NVIDIA license for academic and nonprofit research only. Qwen2.5-3B component carries the Qwen Research License; MoonViT component is MIT. This is not general commercial authorization.

Restricted models are disabled by default. Review applicable terms before enabling.

See docs/upstream/revisions.json for pinned revisions. Review upstream terms and remote code separately. Models and vendor sources are excluded.

Optional ByteTrack: https://github.com/FoundationVision/ByteTrack (MIT). Optional BoT-SORT: https://github.com/NirAharon/BoT-SORT (MIT). Neither is installed or claimed as functional. Both need real detector results and separate end-to-end validation; no detector/ReID/YOLO stack is bundled.

Official sample clips are used only for local noncommercial validation; see examples/inputs/provenance.json. No user media is uploaded. Sample availability is not an unrestricted media license.


## RelateAnything 0.3 integration

Based on RelateAnything by Maëlic Neau: https://github.com/Maelic/RelateAnything
Code revision 06766fdf56752ca535fc9b971fca99ce563676d0, AGPL-3.0-only with NOTICE section 7 attribution. Obtain the upstream source and notices at the pinned revision and place them in vendor/relateanything-06766fdf. This integration source is offered under AGPL-3.0-only; the model has separate DINOv3 model-card terms.
