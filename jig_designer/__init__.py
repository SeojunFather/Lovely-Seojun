"""NX 지그·치구 반자동 설계 도구 — 형상 계산부 (NX 의존성 없음)."""
from .config import DEFAULTS, load_config
from .layout import Element, Layout, compute_layout
from .bom import bom_rows, write_bom_csv

__all__ = ["DEFAULTS", "load_config", "Element", "Layout", "compute_layout",
           "bom_rows", "write_bom_csv"]
__version__ = "0.5.0"
