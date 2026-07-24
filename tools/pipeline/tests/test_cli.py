"""Coverage for cli.py's argparse layer.

No prior test in this repo exercised cli.py directly (confirmed via repo-wide
grep) -- tests instead drove the internals it delegates to
(pipeline.platforms.get_platform, pipeline.core.PipelineConfig). This file is
new territory: the first tests to call create_parser()/build_config()
themselves.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TOOLS_ROOT))

from pipeline.cli import build_config, create_parser  # noqa: E402


@pytest.mark.parametrize("alias", ["pce", "pcengine", "turbografx", "tg16"])
def test_platform_choices_include_pce_aliases(alias):
    args = create_parser().parse_args(["--platform", alias, "x.png", "-o", "out"])
    assert args.platform == alias


def test_background_flag_defaults_to_false():
    args = create_parser().parse_args(["x.png", "-o", "out"])
    assert args.background is False


def test_background_flag_can_be_set():
    args = create_parser().parse_args(["x.png", "-o", "out", "--background"])
    assert args.background is True


def test_pce_bank_flags_have_sane_defaults():
    args = create_parser().parse_args(["x.png", "-o", "out"])
    assert args.pce_max_banks == 16
    assert args.pce_colors_per_bank == 16


def test_pce_bank_flags_can_be_overridden():
    args = create_parser().parse_args([
        "x.png", "-o", "out",
        "--pce-max-banks", "4",
        "--pce-colors-per-bank", "8",
    ])
    assert args.pce_max_banks == 4
    assert args.pce_colors_per_bank == 8


def test_build_config_wires_background_flags_into_export_config():
    args = create_parser().parse_args([
        "--platform", "pce", "x.png", "-o", "out",
        "--background", "--pce-max-banks", "3", "--pce-colors-per-bank", "6",
        "--no-dry-run",
    ])
    config = build_config(args)
    assert config.export.generate_background_screen is True
    assert config.export.pce_max_banks == 3
    assert config.export.pce_colors_per_bank == 6


def test_build_config_background_defaults_false_when_flag_absent():
    args = create_parser().parse_args(["--platform", "genesis", "x.png", "-o", "out"])
    config = build_config(args)
    assert config.export.generate_background_screen is False
