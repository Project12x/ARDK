"""Coverage for platforms.PLATFORMS/get_platform as the single source of
truth for platform aliases, and its consumers (cli.py's --platform choices,
PipelineConfig._validate()).

Before this module existed, platform aliases were independently maintained
in four places (cli.py's argparse choices, PipelineConfig._validate()'s
allowlist, platforms.PLATFORMS, and the console capability registry) and
had already drifted -- 8 of PLATFORMS' 16 platform families were fully
wired but unreachable via the CLI or PipelineConfig, and get_platform()'s
normalization didn't strip underscores the way the console registry's
normalize_console_token() does, so aliases like 'pc_engine'/'mega_drive'
resolved via the registry but raised ValueError via get_platform(). Full
consolidation onto the console capability registry was investigated and
found unrealistic (it models only 5 of 16 platform families and carries no
executable image-encoding dispatch, only hardware-capability data) -- this
instead makes platforms.PLATFORMS itself the single source cli.py/
PipelineConfig derive from, and closes the specific alias gaps found
against the registry for the 5 families it does model.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.cli import create_parser  # noqa: E402
from pipeline.platforms import (  # noqa: E402
    PLATFORMS,
    GenesisConfig,
    NESConfig,
    PCEngineConfig,
    SNESConfig,
    get_platform,
)


def test_cli_platform_choices_are_derived_from_the_platforms_registry():
    action = next(a for a in create_parser()._actions if a.dest == "platform")
    assert set(action.choices) == set(PLATFORMS.keys())


@pytest.mark.parametrize("alias", sorted(PLATFORMS.keys()))
def test_get_platform_resolves_every_registered_alias(alias):
    assert get_platform(alias) is PLATFORMS[alias]


@pytest.mark.parametrize("alias,expected", [
    ("pc_engine", PCEngineConfig),
    ("mega_drive", GenesisConfig),
    ("mega-drive", GenesisConfig),
    ("mega drive", GenesisConfig),
])
def test_get_platform_normalizes_underscores_like_hyphens_and_spaces(alias, expected):
    # console_registry.py's normalize_console_token folds whitespace,
    # hyphens, AND underscores uniformly; get_platform() previously only
    # stripped hyphens and spaces, so registry-valid aliases like
    # 'pc_engine'/'mega_drive' raised ValueError here despite resolving
    # fine via ConsoleRegistry.resolve_target().
    assert get_platform(alias) is expected


@pytest.mark.parametrize("alias,expected", [
    ("fc", NESConfig),
    ("sega_genesis", GenesisConfig),
    ("super_nintendo", SNESConfig),
    ("super nintendo", SNESConfig),
    ("turbografx16", PCEngineConfig),
])
def test_get_platform_resolves_previously_missing_registry_aliases(alias, expected):
    # Concrete alias mismatches found between platforms.PLATFORMS and the
    # console capability registry's target aliases for the 5 platform
    # families the registry models (nes, genesis, snes, game_boy, pce) --
    # game_boy was already fully aligned and needed no fix.
    assert get_platform(alias) is expected
