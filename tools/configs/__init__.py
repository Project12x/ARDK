"""
Platform Configurations - Hardware-specific asset generation settings.

Provides detailed configurations for each supported retro platform,
including tile limits, color constraints, and generation parameters.
"""

import sys


# Preserve ARDK's two documented import roots without creating two package
# graphs. The leaf module repeats this safeguard for direct module imports.
_THIS_PACKAGE = sys.modules[__name__]
if __name__ == "configs":
    sys.modules.setdefault("tools.configs", _THIS_PACKAGE)
    if "tools" in sys.modules:
        setattr(sys.modules["tools"], "configs", _THIS_PACKAGE)
    _ALTERNATE_PACKAGE = "tools.configs"
elif __name__ == "tools.configs":
    sys.modules.setdefault("configs", _THIS_PACKAGE)
    _ALTERNATE_PACKAGE = "configs"
else:
    _ALTERNATE_PACKAGE = None

from .nes_config import NES_CONFIG, NES_ASSET_CONFIG
from .genesis_config import GENESIS_CONFIG, GENESIS_ASSET_CONFIG
from .snes_config import SNES_CONFIG, SNES_ASSET_CONFIG
from .console_registry import (
    ConsoleRegistryError,
    UnknownConsoleError,
    InvalidConsoleTargetError,
    AmbiguousDisplayDomainError,
    CapabilityDomain,
    DisplayDomain,
    PlaneMapFragmentLayout,
    PlaneMapCapabilities,
    LegacyTileGraphics,
    ConsoleComponent,
    ConsoleTarget,
    ConsoleRegistry,
    normalize_console_token,
    canonical_json as canonical_console_json,
    get_console_registry,
    get_console_target,
    compose_console_target,
    get_plane_map_capabilities,
)
from .platform_registry import (
    get_platform_config,
    get_asset_config,
    list_platforms,
    PLATFORM_REGISTRY,
)

__all__ = [
    # NES
    'NES_CONFIG',
    'NES_ASSET_CONFIG',
    # Genesis
    'GENESIS_CONFIG',
    'GENESIS_ASSET_CONFIG',
    # SNES
    'SNES_CONFIG',
    'SNES_ASSET_CONFIG',
    # Canonical console capabilities
    'ConsoleRegistryError',
    'UnknownConsoleError',
    'InvalidConsoleTargetError',
    'AmbiguousDisplayDomainError',
    'CapabilityDomain',
    'DisplayDomain',
    'PlaneMapFragmentLayout',
    'PlaneMapCapabilities',
    'LegacyTileGraphics',
    'ConsoleComponent',
    'ConsoleTarget',
    'ConsoleRegistry',
    'normalize_console_token',
    'canonical_console_json',
    'get_console_registry',
    'get_console_target',
    'compose_console_target',
    'get_plane_map_capabilities',
    # Registry
    'get_platform_config',
    'get_asset_config',
    'list_platforms',
    'PLATFORM_REGISTRY',
]

if _ALTERNATE_PACKAGE is not None:
    _prefix = f"{__name__}."
    for _module_name, _module in tuple(sys.modules.items()):
        if _module_name.startswith(_prefix):
            sys.modules.setdefault(
                f"{_ALTERNATE_PACKAGE}.{_module_name[len(_prefix):]}",
                _module,
            )
