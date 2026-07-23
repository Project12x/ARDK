"""Export an approved PalettePlan preview as a runtime Genesis CRAM deployment.

The deployment is deliberately scene-agnostic.  It binds one stable deployment
ID to the approved plan/proof tuple, preserves assignment identities, and
publishes complete occupied 16-color CRAM banks as legal update ranges.
Runtime integrations decide when a deployment ID becomes resident; ARDK does
not encode game events, scene controllers, or VDP scheduling policy.

Reference/reuse record
----------------------
This module directly reuses ARDK's MIT-licensed PalettePlan approval and
PalettePreviewProof replay gates.  Genesis CRAM geometry and range semantics
were checked facts-only against MIT-licensed SGDK commit
``9c26b394f100744814863e44ecf8ec065aafb279`` in ``inc/pal.h`` and
``src/pal.c``: CRAM contains 64 words, palettes are 16-word ranges, and
``PAL_setColors`` addresses a start entry plus a bounded count.  No SGDK source
is copied.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Mapping

from .palette_plan import PalettePlan, PalettePlanApproval
from .palette_preview import (
    PalettePreviewBundle,
    PalettePreviewError,
    require_approved_palette_preview,
)
from .genesis_shadow_highlight import analyze_genesis_shadow_highlight


GENESIS_PALETTE_DEPLOYMENT_SCHEMA = "ardk.genesis-palette-deployment.v1"
GENESIS_PALETTE_DEPLOYMENT_VERSION = "1.0.0"
GENESIS_PALETTE_DEPLOYMENT_ALGORITHM = "approved-preview-occupied-bank-ranges-v1"
GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX = ".palette-deployment.cram.bin"
GENESIS_PALETTE_DEPLOYMENT_METADATA_SUFFIX = ".palette-deployment.json"

_CRAM_BANKS = 4
_COLORS_PER_BANK = 16
_BYTES_PER_COLOR = 2
_CRAM_BYTES = _CRAM_BANKS * _COLORS_PER_BANK * _BYTES_PER_COLOR
_DEPLOYMENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")

GenesisPaletteDeploymentError = PalettePreviewError


def _sha256_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def _digest(value: Any, field: str) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise GenesisPaletteDeploymentError(
            f"{field} must be a lowercase SHA-256 digest"
        )
    return value


def _stable_strings(values: tuple[str, ...], field: str) -> tuple[str, ...]:
    if not values or any(not isinstance(value, str) or not value for value in values):
        raise GenesisPaletteDeploymentError(f"{field} must contain non-empty strings")
    if tuple(sorted(set(values))) != values:
        raise GenesisPaletteDeploymentError(f"{field} must be sorted and unique")
    return values


@dataclass(frozen=True)
class GenesisPaletteDeploymentRange:
    """One complete occupied Genesis CRAM bank."""

    bank_index: int
    cram_start: int
    color_count: int
    source_offset_bytes: int
    byte_length: int
    sha256: str
    assignment_ids: tuple[str, ...]
    palette_access_group_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if isinstance(self.bank_index, bool) or not 0 <= self.bank_index < _CRAM_BANKS:
            raise GenesisPaletteDeploymentError("range bank_index must be 0 through 3")
        expected_start = self.bank_index * _COLORS_PER_BANK
        expected_offset = expected_start * _BYTES_PER_COLOR
        if self.cram_start != expected_start:
            raise GenesisPaletteDeploymentError("range CRAM start does not match its bank")
        if self.color_count != _COLORS_PER_BANK:
            raise GenesisPaletteDeploymentError("deployment ranges must contain 16 colors")
        if self.source_offset_bytes != expected_offset or self.byte_length != 32:
            raise GenesisPaletteDeploymentError("deployment range byte geometry is invalid")
        _digest(self.sha256, "range.sha256")
        _stable_strings(self.assignment_ids, "range.assignment_ids")
        _stable_strings(
            self.palette_access_group_ids,
            "range.palette_access_group_ids",
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "bank_index": self.bank_index,
            "cram_start": self.cram_start,
            "color_count": self.color_count,
            "source_offset_bytes": self.source_offset_bytes,
            "byte_length": self.byte_length,
            "sha256": self.sha256,
            "assignment_ids": list(self.assignment_ids),
            "palette_access_group_ids": list(self.palette_access_group_ids),
        }


@dataclass(frozen=True)
class GenesisPaletteDeployment:
    """Approved runtime-ready CRAM bytes and immutable residency metadata."""

    deployment_id: str
    plan_sha256: str
    approval_sha256: str
    preview_proof_sha256: str
    selected_context_sha256: str
    target_id: str
    display_domain_id: str
    mode_id: str
    palette_format_id: str
    cram_data: bytes
    ranges: tuple[GenesisPaletteDeploymentRange, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.deployment_id, str) or not _DEPLOYMENT_ID.fullmatch(
            self.deployment_id
        ):
            raise GenesisPaletteDeploymentError("deployment_id has invalid characters")
        for field in (
            "plan_sha256",
            "approval_sha256",
            "preview_proof_sha256",
            "selected_context_sha256",
        ):
            _digest(getattr(self, field), field)
        for field in (
            "target_id",
            "display_domain_id",
            "mode_id",
            "palette_format_id",
        ):
            if not isinstance(getattr(self, field), str) or not getattr(self, field):
                raise GenesisPaletteDeploymentError(f"{field} must be a non-empty string")
        if self.display_domain_id != "genesis.vdp":
            raise GenesisPaletteDeploymentError(
                "Genesis palette deployment requires display domain genesis.vdp"
            )
        if self.palette_format_id != "genesis_cram_word":
            raise GenesisPaletteDeploymentError(
                "Genesis palette deployment requires genesis_cram_word"
            )
        if not isinstance(self.cram_data, bytes) or len(self.cram_data) != _CRAM_BYTES:
            raise GenesisPaletteDeploymentError(
                "Genesis palette deployment requires exactly 128 CRAM bytes"
            )
        if not self.ranges:
            raise GenesisPaletteDeploymentError("deployment has no occupied palette ranges")
        banks = tuple(item.bank_index for item in self.ranges)
        if banks != tuple(sorted(set(banks))):
            raise GenesisPaletteDeploymentError(
                "deployment ranges must be ordered by unique CRAM bank"
            )
        for item in self.ranges:
            start = item.source_offset_bytes
            payload = self.cram_data[start:start + item.byte_length]
            if len(payload) != item.byte_length or _sha256_bytes(payload) != item.sha256:
                raise GenesisPaletteDeploymentError(
                    "deployment range digest does not match CRAM bytes"
                )

    @property
    def metadata(self) -> Mapping[str, Any]:
        shadow_highlight = analyze_genesis_shadow_highlight(
            self.cram_data,
            tuple(item.bank_index for item in self.ranges),
        )
        return {
            "schema": GENESIS_PALETTE_DEPLOYMENT_SCHEMA,
            "generator": {
                "name": "ardk",
                "component": "genesis-palette-deployment",
                "version": GENESIS_PALETTE_DEPLOYMENT_VERSION,
                "algorithm": GENESIS_PALETTE_DEPLOYMENT_ALGORITHM,
                "reference_reuse": "internal-direct-reuse-and-sgdk-facts-only",
            },
            "binding": {
                "deployment_id": self.deployment_id,
                "plan_sha256": self.plan_sha256,
                "approval_sha256": self.approval_sha256,
                "preview_proof_sha256": self.preview_proof_sha256,
                "selected_context_sha256": self.selected_context_sha256,
            },
            "target": {
                "target_id": self.target_id,
                "display_domain_id": self.display_domain_id,
                "mode_id": self.mode_id,
                "palette_format_id": self.palette_format_id,
                "cram_word_byte_order": "big",
                "palette_banks": _CRAM_BANKS,
                "colors_per_bank": _COLORS_PER_BANK,
                "cram_bytes": _CRAM_BYTES,
            },
            "residency": {
                "unit": "complete-cram-bank",
                "ranges": [item.to_dict() for item in self.ranges],
            },
            "color_effects": {
                "shadow_highlight": shadow_highlight,
            },
            "artifact": {
                "suffix": GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX,
                "format": "genesis-cram-be16-4x16",
                "bytes": len(self.cram_data),
                "sha256": _sha256_bytes(self.cram_data),
            },
            "application": {
                "state": "runtime-ready",
                "plan_approved": True,
                "preview_source_replayed": True,
                "hardware_write_scheduling": "consumer-owned",
            },
        }

    def to_json(self) -> str:
        return json.dumps(
            self.metadata,
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ) + "\n"


def build_genesis_palette_deployment(
    plan: PalettePlan,
    approval: PalettePlanApproval | None,
    bundle: PalettePreviewBundle | None,
    source_images: Mapping[str, bytes],
    *,
    deployment_id: str,
) -> GenesisPaletteDeployment:
    """Build a runtime deployment after the complete approval/replay gate."""

    require_approved_palette_preview(plan, approval, bundle, source_images)
    assert approval is not None
    assert bundle is not None
    target = bundle.proof.body["target"]
    binding = bundle.proof.body["bindings"]
    grouped: dict[int, dict[str, set[str]]] = {}
    for assignment in bundle.proof.body["assignments"]:
        bank = int(assignment["bank_index"])
        group = grouped.setdefault(bank, {"assignments": set(), "access_groups": set()})
        group["assignments"].add(str(assignment["assignment_id"]))
        group["access_groups"].add(str(assignment["palette_access_group_id"]))

    ranges: list[GenesisPaletteDeploymentRange] = []
    for bank, group in sorted(grouped.items()):
        offset = bank * _COLORS_PER_BANK * _BYTES_PER_COLOR
        payload = bundle.cram_data[offset:offset + 32]
        ranges.append(
            GenesisPaletteDeploymentRange(
                bank_index=bank,
                cram_start=bank * _COLORS_PER_BANK,
                color_count=_COLORS_PER_BANK,
                source_offset_bytes=offset,
                byte_length=len(payload),
                sha256=_sha256_bytes(payload),
                assignment_ids=tuple(sorted(group["assignments"])),
                palette_access_group_ids=tuple(sorted(group["access_groups"])),
            )
        )
    return GenesisPaletteDeployment(
        deployment_id=deployment_id,
        plan_sha256=plan.digest,
        approval_sha256=approval.digest,
        preview_proof_sha256=bundle.proof.digest,
        selected_context_sha256=str(binding["selected_context_sha256"]),
        target_id=str(target["target_id"]),
        display_domain_id=str(target["display_domain_id"]),
        mode_id=str(target["mode_id"]),
        palette_format_id=str(target["palette_format_id"]),
        cram_data=bundle.cram_data,
        ranges=tuple(ranges),
    )


def _output_paths(output_prefix: str | Path) -> dict[str, Path]:
    prefix = Path(output_prefix)
    if not prefix.name:
        raise GenesisPaletteDeploymentError(
            "palette deployment output prefix must have a filename"
        )
    return {
        "cram": Path(f"{prefix}{GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX}"),
        "metadata": Path(f"{prefix}{GENESIS_PALETTE_DEPLOYMENT_METADATA_SUFFIX}"),
    }


def write_genesis_palette_deployment(
    deployment: GenesisPaletteDeployment,
    output_prefix: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Path]:
    """Atomically write CRAM and canonical metadata, refusing collisions."""

    if not isinstance(deployment, GenesisPaletteDeployment):
        raise GenesisPaletteDeploymentError(
            "deployment must be a GenesisPaletteDeployment"
        )
    deployment.__post_init__()
    paths = _output_paths(output_prefix)
    if any(path.is_dir() for path in paths.values()):
        raise GenesisPaletteDeploymentError(
            "palette deployment output path cannot be a directory"
        )
    if not overwrite and any(path.exists() or path.is_symlink() for path in paths.values()):
        raise GenesisPaletteDeploymentError(
            "palette deployment output already exists; pass an explicit overwrite option"
        )
    parent = next(iter(paths.values())).parent
    payloads = {
        "cram": deployment.cram_data,
        "metadata": deployment.to_json().encode("ascii"),
    }
    temporary: dict[str, Path] = {}
    backups: dict[Path, Path] = {}
    installed: list[Path] = []
    completed = False
    try:
        parent.mkdir(parents=True, exist_ok=True)
        for name, data in payloads.items():
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=parent,
                prefix=f".{paths[name].name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
                temporary[name] = Path(handle.name)
        if overwrite:
            for name in ("cram", "metadata"):
                output = paths[name]
                if output.exists() or output.is_symlink():
                    with tempfile.NamedTemporaryFile(
                        mode="wb",
                        dir=parent,
                        prefix=f".{output.name}.",
                        suffix=".backup",
                        delete=False,
                    ) as handle:
                        backup = Path(handle.name)
                    os.replace(output, backup)
                    backups[output] = backup
        for name in ("cram", "metadata"):
            if overwrite:
                os.replace(temporary[name], paths[name])
            else:
                try:
                    os.link(temporary[name], paths[name])
                except FileExistsError:
                    raise GenesisPaletteDeploymentError(
                        "palette deployment output appeared during bundle write"
                    ) from None
                temporary[name].unlink(missing_ok=True)
            installed.append(paths[name])
            del temporary[name]
        completed = True
    except GenesisPaletteDeploymentError:
        for path in installed:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        for output, backup in reversed(tuple(backups.items())):
            try:
                os.replace(backup, output)
                del backups[output]
            except OSError:
                pass
        raise
    except OSError:
        for path in installed:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        for output, backup in reversed(tuple(backups.items())):
            try:
                os.replace(backup, output)
                del backups[output]
            except OSError:
                pass
        raise GenesisPaletteDeploymentError(
            "unable to write palette deployment"
        ) from None
    finally:
        for path in temporary.values():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if completed:
            for backup in backups.values():
                try:
                    backup.unlink(missing_ok=True)
                except OSError:
                    pass
    return paths


__all__ = [
    "GENESIS_PALETTE_DEPLOYMENT_SCHEMA",
    "GENESIS_PALETTE_DEPLOYMENT_VERSION",
    "GENESIS_PALETTE_DEPLOYMENT_ALGORITHM",
    "GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX",
    "GENESIS_PALETTE_DEPLOYMENT_METADATA_SUFFIX",
    "GenesisPaletteDeploymentError",
    "GenesisPaletteDeploymentRange",
    "GenesisPaletteDeployment",
    "build_genesis_palette_deployment",
    "write_genesis_palette_deployment",
]
