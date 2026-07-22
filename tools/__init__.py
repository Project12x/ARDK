"""ARDK tool packages.

The project supports importing pipeline/config modules through either a
repository-root ``tools.*`` path or the historical ``tools/``-on-sys.path
top-level path. This initializer preserves normal qualified package access when
the historical ``configs`` package was imported first.
"""

import sys


_EXISTING_CONFIGS = sys.modules.get("configs")
if _EXISTING_CONFIGS is not None:
    configs = _EXISTING_CONFIGS
    sys.modules.setdefault(f"{__name__}.configs", _EXISTING_CONFIGS)

_EXISTING_PIPELINE = sys.modules.get("pipeline")
if _EXISTING_PIPELINE is not None:
    pipeline = _EXISTING_PIPELINE
    sys.modules.setdefault(f"{__name__}.pipeline", _EXISTING_PIPELINE)
