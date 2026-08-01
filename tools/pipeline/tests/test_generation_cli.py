from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.pipeline.cli import run_generation_command


def test_generate_plan_is_hashed_zero_write_and_does_not_import_a_provider(capsys) -> None:
    assert run_generation_command(
        [
            "plan",
            "--provider",
            "pixellab",
            "--endpoint",
            "https://api.pixellab.ai/v2/create-character-8dir",
            "--model",
            "pixel-lab-v2",
            "retro-modern current bearer",
        ]
    ) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["mode"] == "dry-run"
    assert plan["request"]["prompt_sha256"]
    assert "retro-modern current bearer" not in json.dumps(plan)


def test_generate_execute_refuses_to_construct_a_provider_without_explicit_policy(capsys) -> None:
    assert run_generation_command(
        [
            "execute",
            "--provider",
            "pixellab",
            "--endpoint",
            "https://api.pixellab.ai/v2/create-character-8dir",
            "--model",
            "pixel-lab-v2",
            "retro-modern current bearer",
        ]
    ) == 2
    assert "execute=True" in capsys.readouterr().err


def test_generate_plan_refuses_a_mismatched_shared_visual_tool(monkeypatch, capsys) -> None:
    import pipeline.generation_contract as generation_contract

    def reject_pin(_pin_path):
        raise generation_contract.GenerationContractError("shared visual-toolchain pin mismatch")

    monkeypatch.setattr(generation_contract, "require_visual_toolchain_pin", reject_pin)

    assert run_generation_command(
        [
            "plan",
            "--provider",
            "pixellab",
            "--endpoint",
            "https://api.pixellab.ai/v2/create-character-8dir",
            "--model",
            "pixel-lab-v2",
            "retro-modern current bearer",
        ]
    ) == 2
    assert "pin mismatch" in capsys.readouterr().err


def test_module_entry_point_runs_the_safe_plan() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.pipeline.cli",
            "generate",
            "plan",
            "--provider",
            "pixellab",
            "--endpoint",
            "https://api.pixellab.ai/v2/create-character-8dir",
            "--model",
            "pixel-lab-v2",
            "retro-modern current bearer",
        ],
        cwd=Path(__file__).resolve().parents[3],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["mode"] == "dry-run"


def test_legacy_provider_package_does_not_import_the_optional_shared_tool() -> None:
    script = """
import builtins
original_import = builtins.__import__
def guarded_import(name, *args, **kwargs):
    if name == 'visual_toolchain' or name.startswith('visual_toolchain.'):
        raise ModuleNotFoundError('visual_toolchain intentionally unavailable')
    return original_import(name, *args, **kwargs)
builtins.__import__ = guarded_import
import tools.pipeline.ai_providers
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[3],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
