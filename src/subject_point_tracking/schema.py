"""Strict public inputs. All coordinates are oriented source-display pixels."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Prompt(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    object_id: int = Field(ge=1, le=100000)
    frame: int = Field(ge=0)
    box: tuple[float, float, float, float] | None = None
    points: list[tuple[float, float]] = Field(default_factory=list, max_length=512)
    labels: list[Literal[0, 1]] = Field(default_factory=list)
    mask: str | None = None

    @model_validator(mode='after')
    def check(self):
        if not (self.box or self.points or self.mask):
            raise ValueError('Prompt needs box, points or initial mask')
        if len(self.points) != len(self.labels):
            raise ValueError('Each point needs a positive/negative label')
        if self.box and (self.box[2] <= self.box[0] or self.box[3] <= self.box[1]):
            raise ValueError('Box must have positive area')
        return self

class Query(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    point_id: int = Field(ge=1)
    frame: int = Field(ge=0)
    x: float = Field(ge=0)
    y: float = Field(ge=0)

class Target(BaseModel):
    model_config = ConfigDict(extra='forbid')
    object_id: int = Field(ge=1, le=100000)
    name: str = Field(min_length=1, max_length=80)
    color: str = Field(pattern=r'^#[0-9a-fA-F]{6}$')

class Request(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    video: str
    backend: Literal['sam2', 'cotracker'] = 'sam2'
    start_frame: int = Field(default=0, ge=0)
    end_frame: int | None = Field(default=None, ge=0)
    device: Literal['cuda', 'cpu'] = 'cuda'
    allow_cpu: bool = False
    mode: Literal['offline', 'online'] = 'offline'
    prompts: list[Prompt] = Field(default_factory=list, max_length=256)
    targets: list[Target] = Field(default_factory=list, max_length=256)
    direction: Literal['forward', 'backward', 'both'] = 'forward'
    debug_output: bool = False
    queries: list[Query] = Field(default_factory=list, max_length=1024)
    grid_roi: tuple[float, float, float, float] | None = None
    grid_size: int = Field(default=5, ge=2, le=32)
    max_frames_per_segment: int = Field(default=240, ge=2, le=2000)
    max_side: int = Field(default=640, ge=64, le=1920)
    cut_threshold: float = Field(default=0.55, gt=0, le=1)
    mask_area_jump_ratio: float = Field(default=3, gt=1)
    seed: int = 0
    language: str | None = None
    localization_id: str | None = None
    correction_history: list[dict] = Field(default_factory=list)

    @model_validator(mode='after')
    def check(self):
        if self.end_frame is not None and self.end_frame < self.start_frame:
            raise ValueError('Invalid processing range')
        if self.backend == 'sam2' and not self.prompts:
            raise ValueError('SAM requires explicit prompts; locate candidates must be confirmed')
        if self.backend == 'cotracker' and not (self.queries or self.grid_roi):
            raise ValueError('CoTracker requires queries or a grid ROI')
        ids = [q.point_id for q in self.queries]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate point_id')
        target_ids = [t.object_id for t in self.targets]
        if len(target_ids) != len(set(target_ids)):
            raise ValueError('Duplicate target object_id')
        return self
