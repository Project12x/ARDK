from __future__ import annotations

from pathlib import Path

import pytest

from tools.pipeline.generation_contract import GenerationContractError, require_visual_toolchain_pin


ROOT = Path(__file__).resolve().parents[3]


def test_visual_toolchain_pin_is_an_exact_clean_installed_commit() -> None:
    commit = require_visual_toolchain_pin(ROOT / "VISUAL_TOOLCHAIN_PIN.txt")
    assert commit == "55b440bc05fad83c01dd058c064c57448108d776"


def test_visual_toolchain_pin_rejects_non_commit_values(tmp_path: Path) -> None:
    pin = tmp_path / "VISUAL_TOOLCHAIN_PIN.txt"
    pin.write_text("not-a-commit\n", encoding="utf-8")
    with pytest.raises(GenerationContractError):
        require_visual_toolchain_pin(pin)
