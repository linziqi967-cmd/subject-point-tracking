"""STDIO tools expose existing backend operations, never arbitrary commands."""
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from . import core
from .schema import Request, Prompt

mcp = FastMCP('Subject & Point Tracking')
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

@mcp.tool(annotations=READ)
def doctor() -> dict:
    """Read local configuration and model readiness; does not load models or download files."""
    return core.doctor()

@mcp.tool(annotations=WRITE)
def start_tracking_job(request: Request) -> dict:
    """Queue local tracking and immediately return job_id. Coordinates are oriented source pixels."""
    return core.start(request.model_dump(exclude_none=True))

@mcp.tool(annotations=READ)
def get_job_status(job_id: str) -> dict:
    """Read progress and errors; return a summary rather than full per-frame arrays."""
    result = core.status(job_id)
    return {k: result.get(k) for k in ['job_id', 'status', 'stage', 'progress', 'error', 'elapsed_seconds', 'device_name', 'quality_warnings', 'timings', 'anomaly_summary', 'review_status', 'processed_frames']}

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def cancel_job(job_id: str) -> dict:
    """Request cancellation at next safe boundary; preserve all completed outputs."""
    return core.cancel(job_id)

@mcp.tool(annotations=WRITE)
def correct_tracking(job_id: str, prompts: list[Prompt], target_ids: list[int] | None = None, start_frame: int | None = None, end_frame: int | None = None) -> dict:
    """Create a preserved revision; target/range options enable verified partial correction, otherwise legacy full replay."""
    return core.correct(job_id, [p.model_dump(exclude_none=True) for p in prompts], target_ids, start_frame, end_frame)

@mcp.tool(annotations=READ)
def export_results(job_id: str) -> dict:
    """Return paths to masks, tracks and preview already exported by the worker."""
    return core.export(job_id)

@mcp.tool(annotations=WRITE)
def analyse_target_relations(video: str, frame: int, regions: list[dict], predicates: list[str] | None = None,
                             threshold: float = 0.4, topk: int = 12) -> dict:
    """Analyse relations between explicit source-pixel boxes on one frame. Returns an async task; never modifies tracking."""
    from .relations import submit
    return submit(video, frame, regions, predicates, threshold, topk)

@mcp.tool(annotations=READ)
def get_relation_status(task_id: str) -> dict:
    """Read relation scores and cache timings. Scores are not tracking identity confidence."""
    from .relations import status
    return status(task_id)

def main():
    mcp.run(transport='stdio')
