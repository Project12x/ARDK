"""Portable, immutable palette planning artifacts.

``PalettePlan`` adapts the existing dry-run scene optimizer into a strict,
canonical artifact.  It never recolors or writes source art.  Approval is a
separate receipt bound to the plan digest so that reviewing a plan cannot
change the identity being reviewed.

The current planner algorithm is deliberately limited to the Genesis VDP
tile/palette domain.  The artifact schema is console-neutral and records the
selected capability context required by future console-specific planners.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import MappingProxyType
from typing import Any, ClassVar, Mapping, Sequence, TYPE_CHECKING


if __name__ == "pipeline.palette_plan":
    sys.modules.setdefault("tools.pipeline.palette_plan", sys.modules[__name__])
elif __name__ == "tools.pipeline.palette_plan":
    sys.modules.setdefault("pipeline.palette_plan", sys.modules[__name__])

if __package__.startswith("tools."):
    from ..configs.console_registry import (
        SCHEMA_ID as CONSOLE_REGISTRY_SCHEMA,
        DEFAULT_REGISTRY_PATH,
        ConsoleRegistryError,
        canonical_json as _canonical_json,
        get_console_target,
    )
else:
    from configs.console_registry import (
        SCHEMA_ID as CONSOLE_REGISTRY_SCHEMA,
        DEFAULT_REGISTRY_PATH,
        ConsoleRegistryError,
        canonical_json as _canonical_json,
        get_console_target,
    )

from .palettes.genesis_palettes import rgb_to_genesis_vdp, snap_to_genesis_color

if TYPE_CHECKING:
    from .art_optimizer import ArtOptimizationReport, ArtSceneManifest, SceneAsset
    from .art_profiles import ArtOptimizationContract


PALETTE_PLAN_SCHEMA = "ardk.palette-plan.v1"
PALETTE_PLAN_APPROVAL_SCHEMA = "ardk.palette-plan-approval.v1"
PALETTE_PLAN_GENERATOR_VERSION = "1.1.0"
PALETTE_PLAN_ALGORITHM = "scene-existing-target-reducer-single-move-v1"
PALETTE_PLAN_REFERENCE_REUSE = "pattern-only"
PALETTE_PLAN_MOVE_ORDERING = (
    "excess-reduction-source-excess-request-added-reuse-scene-bank"
)

_LEGACY_PALETTE_PLAN_GENERATORS = {
    ("1.0.0", "scene-existing-target-reducer-v1"),
}

_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_WINDOWS_ABSOLUTE_RE = re.compile(r"^[A-Za-z]:[/\\]")
_PLAN_BODY_KEYS = {
    "generator",
    "capability",
    "inputs",
    "scene",
    "assignments",
    "analyses",
    "slots",
    "reduction_proposals",
    "move_candidates",
    "solver",
    "application",
}


class PalettePlanError(ValueError):
    """Raised when a palette plan is invalid, stale, or unsafe to apply."""


def _freeze_json(value: Any, field: str = "value") -> Any:
    """Deep-freeze deterministic standard-JSON data."""
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise PalettePlanError(f"{field} contains a non-finite number")
        return value
    if isinstance(value, Mapping):
        frozen: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise PalettePlanError(f"{field} contains a non-string object key")
            frozen[key] = _freeze_json(item, f"{field}.{key}")
        return MappingProxyType(frozen)
    if isinstance(value, Sequence) and not isinstance(
        value, str | bytes | bytearray
    ):
        return tuple(
            _freeze_json(item, f"{field}[{index}]")
            for index, item in enumerate(value)
        )
    raise PalettePlanError(f"{field} contains a non-JSON value")


def _thaw_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _thaw_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json(item) for item in value]
    return value


def _exact_keys(value: Mapping[str, Any], expected: set[str], field: str) -> None:
    actual = set(value)
    missing = sorted(expected - actual)
    unexpected = sorted(actual - expected)
    if missing:
        raise PalettePlanError(
            f"{field} is missing required field(s): {', '.join(missing)}"
        )
    if unexpected:
        raise PalettePlanError(
            f"{field} contains unsupported field(s): {', '.join(unexpected)}"
        )


def _mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise PalettePlanError(f"{field} must be an object")
    if not all(isinstance(key, str) for key in value):
        raise PalettePlanError(f"{field} contains a non-string object key")
    return value


def _array(value: Any, field: str) -> Sequence[Any]:
    if not isinstance(value, Sequence) or isinstance(
        value, str | bytes | bytearray
    ):
        raise PalettePlanError(f"{field} must be an array")
    return value


def _nonempty_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise PalettePlanError(f"{field} must be a non-empty string")
    return value


def _integer(value: Any, field: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise PalettePlanError(f"{field} must be an integer >= {minimum}")
    return value


def _sha256_value(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise PalettePlanError(f"{field} must be a lowercase SHA-256 digest")
    return value


def _json_digest(value: Any) -> str:
    try:
        payload = _canonical_json(_thaw_json(value)).encode("ascii")
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        raise PalettePlanError(f"unable to canonicalize palette plan: {exc}") from None
    return sha256(payload).hexdigest()


def _strict_json_loads(text: str, field: str) -> Mapping[str, Any]:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise PalettePlanError(f"{field} contains duplicate object key {key!r}")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise PalettePlanError(f"{field} contains non-standard number {value!r}")

    try:
        parsed = json.loads(
            text,
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )
    except PalettePlanError:
        raise
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise PalettePlanError(f"invalid {field} JSON: {exc}") from None
    return _mapping(parsed, field)


def _portable_locator(
    path: str | Path,
    anchor: Path,
    *,
    project_root: Path,
    content_sha256: str | None = None,
) -> str:
    """Return a manifest-relative POSIX locator without machine-root identity."""
    resolved = Path(path).resolve()
    try:
        resolved.relative_to(project_root.resolve())
    except ValueError:
        if content_sha256 is None:
            raise PalettePlanError(
                "external palette input requires a content fingerprint"
            ) from None
        locator = f"external/{content_sha256[:16]}/{resolved.name}"
        return locator
    relative = os.path.relpath(resolved, anchor.resolve())
    locator = relative.replace("\\", "/")
    if (
        not locator
        or locator.startswith("/")
        or _WINDOWS_ABSOLUTE_RE.match(locator)
        or "\\" in locator
    ):
        raise PalettePlanError("palette-plan source locator is not portable")
    return locator


def _path_key(path: str | Path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def _same_file_or_path(first: Path, second: Path) -> bool:
    """Compare resolved paths and existing hard-link identities."""
    try:
        if first.resolve() == second.resolve():
            return True
    except RuntimeError:
        raise PalettePlanError(
            "unable to resolve palette plan output/input paths safely"
        ) from None
    try:
        return first.samefile(second)
    except OSError:
        return False


def _reject_protected_output(output: Path, protected_paths: Sequence[Path]) -> None:
    """Prevent a plan write from replacing any exact planner input."""
    if any(_same_file_or_path(output, source) for source in protected_paths):
        raise PalettePlanError(
            "palette plan output must not replace the console registry, a profile, "
            "scene manifest, or source asset"
        )


@dataclass(frozen=True)
class SourceFingerprint:
    """Portable name and exact byte identity for one planner input."""

    source_id: str
    kind: str
    locator: str
    sha256: str
    bytes: int

    def __post_init__(self) -> None:
        _nonempty_string(self.source_id, "source.source_id")
        _nonempty_string(self.kind, "source.kind")
        _nonempty_string(self.locator, "source.locator")
        if (
            self.locator.startswith("/")
            or _WINDOWS_ABSOLUTE_RE.match(self.locator)
            or "\\" in self.locator
        ):
            raise PalettePlanError("source.locator must be a relative POSIX path")
        _sha256_value(self.sha256, "source.sha256")
        _integer(self.bytes, "source.bytes")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SourceFingerprint":
        """Validate and construct a fingerprint from standard-JSON data."""
        data = _mapping(data, "source")
        _exact_keys(
            data,
            {"source_id", "kind", "locator", "sha256", "bytes"},
            "source",
        )
        return cls(
            source_id=data["source_id"],
            kind=data["kind"],
            locator=data["locator"],
            sha256=data["sha256"],
            bytes=data["bytes"],
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a mutable standard-JSON representation."""
        return {
            "source_id": self.source_id,
            "kind": self.kind,
            "locator": self.locator,
            "sha256": self.sha256,
            "bytes": self.bytes,
        }


def _fingerprint(
    path: str | Path,
    *,
    source_id: str,
    kind: str,
    anchor: Path,
    project_root: Path,
) -> SourceFingerprint:
    source_path = Path(path)
    try:
        digest = sha256()
        byte_count = 0
        with source_path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
                byte_count += len(chunk)
    except OSError:
        raise PalettePlanError(f"unable to fingerprint {kind} input") from None
    return SourceFingerprint(
        source_id=source_id,
        kind=kind,
        locator=_portable_locator(
            source_path,
            anchor,
            project_root=project_root,
            content_sha256=digest.hexdigest(),
        ),
        sha256=digest.hexdigest(),
        bytes=byte_count,
    )


@dataclass(frozen=True)
class CapabilitySelection:
    """Exact console context under which the palette proposal was computed."""

    registry_schema: str
    registry_version: int
    target_id: str
    target_sha256: str
    display_domain_id: str
    mode_id: str
    palette_access_group_ids: tuple[str, ...]
    palette_format_id: str
    selected_context: Mapping[str, Any]
    selected_context_sha256: str

    def __post_init__(self) -> None:
        _nonempty_string(self.registry_schema, "capability.registry_schema")
        if self.registry_schema != CONSOLE_REGISTRY_SCHEMA:
            raise PalettePlanError("capability registry schema is unsupported")
        _integer(self.registry_version, "capability.registry_version", 1)
        _nonempty_string(self.target_id, "capability.target_id")
        _sha256_value(self.target_sha256, "capability.target_sha256")
        _nonempty_string(self.display_domain_id, "capability.display_domain_id")
        _nonempty_string(self.mode_id, "capability.mode_id")
        if not isinstance(self.palette_access_group_ids, tuple) or not all(
            isinstance(item, str) and item
            for item in self.palette_access_group_ids
        ):
            raise PalettePlanError(
                "capability.palette_access_group_ids must contain names"
            )
        if tuple(sorted(set(self.palette_access_group_ids))) != (
            self.palette_access_group_ids
        ):
            raise PalettePlanError(
                "capability.palette_access_group_ids must be unique and sorted"
            )
        _nonempty_string(self.palette_format_id, "capability.palette_format_id")
        frozen_context = _freeze_json(
            self.selected_context, "capability.selected_context"
        )
        object.__setattr__(self, "selected_context", frozen_context)
        _sha256_value(
            self.selected_context_sha256,
            "capability.selected_context_sha256",
        )
        if _json_digest(frozen_context) != self.selected_context_sha256:
            raise PalettePlanError("capability selected-context digest mismatch")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CapabilitySelection":
        """Validate and construct a selected console capability context."""
        data = _mapping(data, "capability")
        _exact_keys(
            data,
            {
                "registry_schema",
                "registry_version",
                "target_id",
                "target_sha256",
                "display_domain_id",
                "mode_id",
                "palette_access_group_ids",
                "palette_format_id",
                "selected_context",
                "selected_context_sha256",
            },
            "capability",
        )
        groups = tuple(_array(data["palette_access_group_ids"], "capability groups"))
        return cls(
            registry_schema=data["registry_schema"],
            registry_version=data["registry_version"],
            target_id=data["target_id"],
            target_sha256=data["target_sha256"],
            display_domain_id=data["display_domain_id"],
            mode_id=data["mode_id"],
            palette_access_group_ids=groups,
            palette_format_id=data["palette_format_id"],
            selected_context=data["selected_context"],
            selected_context_sha256=data["selected_context_sha256"],
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a mutable standard-JSON representation."""
        return {
            "registry_schema": self.registry_schema,
            "registry_version": self.registry_version,
            "target_id": self.target_id,
            "target_sha256": self.target_sha256,
            "display_domain_id": self.display_domain_id,
            "mode_id": self.mode_id,
            "palette_access_group_ids": list(self.palette_access_group_ids),
            "palette_format_id": self.palette_format_id,
            "selected_context": _thaw_json(self.selected_context),
            "selected_context_sha256": self.selected_context_sha256,
        }

    def validate_active_registry(self) -> None:
        """Require this selection to match ARDK's currently active registry."""
        try:
            target = get_console_target(self.target_id)
            domain = target.get_display_domain(self.display_domain_id)
        except (ConsoleRegistryError, OSError, TypeError) as exc:
            raise PalettePlanError(f"capability target is unavailable: {exc}") from None
        rebuilt = _build_capability_selection(
            target,
            domain,
            self.mode_id,
            self.palette_access_group_ids,
        )
        if rebuilt.to_dict() != self.to_dict():
            raise PalettePlanError(
                "palette plan capability context does not match the active registry"
            )


def _build_capability_selection(
    target: Any,
    domain: Any,
    mode_id: str,
    group_ids: Sequence[str],
) -> CapabilitySelection:
    graphics = domain.capabilities.get("graphics")
    if not isinstance(graphics, Mapping):
        raise PalettePlanError("selected display domain has no graphics capability")
    resolution = _mapping(graphics.get("resolution"), "capability resolution")
    modes = _array(resolution.get("modes"), "capability display modes")
    mode = next(
        (
            item
            for item in modes
            if isinstance(item, Mapping) and item.get("id") == mode_id
        ),
        None,
    )
    if mode is None:
        raise PalettePlanError(
            f"display mode {mode_id!r} is not exposed by {domain.domain_id!r}"
        )
    palettes = _mapping(graphics.get("palettes"), "capability palettes")
    available_groups = {
        item.get("id"): item
        for item in _array(
            palettes.get("access_groups", ()), "palette access groups"
        )
        if isinstance(item, Mapping) and isinstance(item.get("id"), str)
    }
    selected_groups = []
    for group_id in sorted(set(group_ids)):
        if group_id not in available_groups:
            raise PalettePlanError(
                f"palette access group {group_id!r} is not exposed by "
                f"{domain.domain_id!r}"
            )
        selected_groups.append(_thaw_json(available_groups[group_id]))

    palette_resource_id = palettes.get("resource")
    palette_resource = next(
        (
            item.to_dict()
            for item in target.resource_domains
            if item.domain_id == palette_resource_id
        ),
        None,
    )
    if palette_resource is None:
        raise PalettePlanError("selected palette resource is absent from the target")
    palette_format = target.format_contracts.get("palette")
    if not isinstance(palette_format, str) or not palette_format:
        raise PalettePlanError("selected target has no palette format contract")

    context = {
        "target_id": target.target_id,
        "component_ids": list(target.component_ids),
        "display_domain": {
            "id": domain.domain_id,
            "owner": domain.owner_id,
            "kind": domain.kind,
        },
        "mode": _thaw_json(mode),
        "palette_capability": _thaw_json(palettes),
        "palette_access_groups": selected_groups,
        "palette_resource": palette_resource,
        "palette_format": palette_format,
    }
    return CapabilitySelection(
        registry_schema=CONSOLE_REGISTRY_SCHEMA,
        registry_version=target.registry_version,
        target_id=target.target_id,
        target_sha256=target.digest,
        display_domain_id=domain.domain_id,
        mode_id=mode_id,
        palette_access_group_ids=tuple(sorted(set(group_ids))),
        palette_format_id=palette_format,
        selected_context=context,
        selected_context_sha256=_json_digest(context),
    )


@dataclass(frozen=True)
class PalettePlan:
    """Deep-immutable, canonical palette proposal."""

    body: Mapping[str, Any]
    schema: ClassVar[str] = PALETTE_PLAN_SCHEMA

    def __post_init__(self) -> None:
        frozen = _freeze_json(self.body, "plan")
        object.__setattr__(self, "body", frozen)
        _validate_plan_body(frozen)

    @property
    def digest(self) -> str:
        """SHA-256 of the canonical plan body, excluding its digest envelope."""
        return _json_digest(self.body)

    def __hash__(self) -> int:
        """Return a process-stable hash derived from the canonical digest."""
        return int(self.digest[:16], 16) & ((1 << 63) - 1)

    @property
    def solver_status(self) -> str:
        """Return the normalized palette-reduction solver status."""
        return str(self.body["solver"]["status"])

    def to_dict(self) -> dict[str, Any]:
        """Return the canonical envelope as mutable standard-JSON data."""
        return {
            "schema": self.schema,
            "digest": {"algorithm": "sha256", "value": self.digest},
            "plan": _thaw_json(self.body),
        }

    def to_json(self) -> str:
        """Serialize the canonical envelope with a trailing LF."""
        return _canonical_json(self)

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        validate_active_registry: bool = False,
    ) -> "PalettePlan":
        """Validate and construct a plan from its canonical envelope."""
        data = _mapping(data, "palette plan")
        _exact_keys(data, {"schema", "digest", "plan"}, "palette plan")
        if data["schema"] != cls.schema:
            raise PalettePlanError(f"schema must be {cls.schema!r}")
        digest = _mapping(data["digest"], "palette plan digest")
        _exact_keys(digest, {"algorithm", "value"}, "palette plan digest")
        if digest["algorithm"] != "sha256":
            raise PalettePlanError("palette plan digest algorithm must be sha256")
        expected = _sha256_value(digest["value"], "palette plan digest")
        plan = cls(_mapping(data["plan"], "plan"))
        if plan.digest != expected:
            raise PalettePlanError("palette plan digest mismatch")
        if validate_active_registry:
            plan.capability.validate_active_registry()
        return plan

    @classmethod
    def from_json(
        cls,
        text: str,
        *,
        validate_active_registry: bool = False,
    ) -> "PalettePlan":
        """Parse strict standard JSON and construct a validated plan."""
        return cls.from_dict(
            _strict_json_loads(text, "palette plan"),
            validate_active_registry=validate_active_registry,
        )

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        validate_active_registry: bool = False,
    ) -> "PalettePlan":
        """Load and validate a canonical plan file."""
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            raise PalettePlanError("unable to read palette plan") from None
        return cls.from_json(text, validate_active_registry=validate_active_registry)

    @property
    def capability(self) -> CapabilitySelection:
        """Return the plan's validated selected capability context."""
        return CapabilitySelection.from_dict(self.body["capability"])

    def save(self, path: str | Path, *, overwrite: bool = False) -> Path:
        """Atomically write this plan, refusing replacement by default."""
        return write_palette_plan(self, path, overwrite=overwrite)

    def format_human(self) -> str:
        """Format a concise review summary without changing the plan."""
        scene = self.body["scene"]
        capability = self.body["capability"]
        return "\n".join(
            (
                "ARDK PalettePlan v1",
                f"Scene: {scene['display_name']} ({scene['scene_id']})",
                (
                    "Target: "
                    f"{capability['target_id']} / "
                    f"{capability['display_domain_id']} / "
                    f"{capability['mode_id']}"
                ),
                f"Assignments: {len(self.body['assignments'])}",
                f"Slots: {len(self.body['slots'])}",
                f"Advisory moves: {len(self.body['move_candidates'])}",
                f"Solver: {self.solver_status}",
                "Application: not applied; explicit approval and indexed preview required",
                f"SHA-256: {self.digest}",
            )
        )


@dataclass(frozen=True)
class PalettePlanApproval:
    """Separate review receipt bound to one immutable PalettePlan digest."""

    plan_sha256: str
    decision: str
    reviewed_by: str
    note: str = ""
    schema: ClassVar[str] = PALETTE_PLAN_APPROVAL_SCHEMA

    def __post_init__(self) -> None:
        _sha256_value(self.plan_sha256, "approval.plan_sha256")
        if self.decision not in {"approved", "rejected"}:
            raise PalettePlanError("approval.decision must be approved or rejected")
        _nonempty_string(self.reviewed_by, "approval.reviewed_by")
        if not isinstance(self.note, str):
            raise PalettePlanError("approval.note must be a string")

    @classmethod
    def approve(
        cls,
        plan: PalettePlan,
        *,
        reviewed_by: str,
        note: str = "",
    ) -> "PalettePlanApproval":
        """Create an approval receipt unless palette reduction is blocked."""
        if plan.solver_status == "blocked":
            raise PalettePlanError("a blocked palette plan cannot be approved")
        return cls(plan.digest, "approved", reviewed_by, note)

    @classmethod
    def reject(
        cls,
        plan: PalettePlan,
        *,
        reviewed_by: str,
        note: str = "",
    ) -> "PalettePlanApproval":
        """Create a rejection receipt bound to the plan digest."""
        return cls(plan.digest, "rejected", reviewed_by, note)

    def validates(self, plan: PalettePlan) -> bool:
        """Return whether this receipt references the supplied plan digest."""
        return self.plan_sha256 == plan.digest

    @property
    def digest(self) -> str:
        """Return SHA-256 of the canonical approval body."""
        return _json_digest(self._body_dict())

    def __hash__(self) -> int:
        """Return a process-stable hash derived from the receipt digest."""
        return int(self.digest[:16], 16) & ((1 << 63) - 1)

    def _body_dict(self) -> dict[str, Any]:
        return {
            "plan_sha256": self.plan_sha256,
            "decision": self.decision,
            "reviewed_by": self.reviewed_by,
            "note": self.note,
        }

    def to_dict(self) -> dict[str, Any]:
        """Return the canonical receipt envelope as mutable JSON data."""
        return {
            "schema": self.schema,
            "digest": {"algorithm": "sha256", "value": self.digest},
            "approval": self._body_dict(),
        }

    def to_json(self) -> str:
        """Serialize the canonical receipt envelope with a trailing LF."""
        return _canonical_json(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PalettePlanApproval":
        """Validate and construct an approval receipt from its envelope."""
        data = _mapping(data, "palette plan approval")
        _exact_keys(
            data,
            {"schema", "digest", "approval"},
            "palette plan approval",
        )
        if data["schema"] != cls.schema:
            raise PalettePlanError(f"schema must be {cls.schema!r}")
        digest = _mapping(data["digest"], "palette plan approval digest")
        _exact_keys(
            digest,
            {"algorithm", "value"},
            "palette plan approval digest",
        )
        if digest["algorithm"] != "sha256":
            raise PalettePlanError("palette plan approval digest must use sha256")
        expected = _sha256_value(
            digest["value"], "palette plan approval digest"
        )
        approval = _mapping(data["approval"], "approval")
        _exact_keys(
            approval,
            {"plan_sha256", "decision", "reviewed_by", "note"},
            "approval",
        )
        result = cls(
            plan_sha256=approval["plan_sha256"],
            decision=approval["decision"],
            reviewed_by=approval["reviewed_by"],
            note=approval["note"],
        )
        if result.digest != expected:
            raise PalettePlanError("palette plan approval digest mismatch")
        return result

    @classmethod
    def from_json(cls, text: str) -> "PalettePlanApproval":
        """Parse strict standard JSON into a validated approval receipt."""
        return cls.from_dict(_strict_json_loads(text, "palette plan approval"))


def require_approved_plan(
    plan: PalettePlan,
    approval: PalettePlanApproval | None,
) -> None:
    """Enforce the future exporter/application approval boundary."""
    if approval is None:
        raise PalettePlanError("palette plan has no approval receipt")
    if not approval.validates(plan):
        raise PalettePlanError("palette plan approval digest does not match the plan")
    if approval.decision != "approved":
        raise PalettePlanError("palette plan approval receipt is not approved")
    if plan.solver_status == "blocked":
        raise PalettePlanError("blocked palette plans cannot be applied")


def _rgb_triplet(value: Any, field: str) -> tuple[int, int, int]:
    rgb = _array(value, field)
    if len(rgb) != 3 or any(
        isinstance(channel, bool)
        or not isinstance(channel, int)
        or not 0 <= channel <= 255
        for channel in rgb
    ):
        raise PalettePlanError(f"{field} must be an RGB triplet")
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def _validate_color_record(value: Any, field: str, format_id: str) -> tuple[int, int, int]:
    record = _mapping(value, field)
    _exact_keys(record, {"rgb", "native"}, field)
    rgb = _rgb_triplet(record["rgb"], f"{field}.rgb")
    native = _mapping(record["native"], f"{field}.native")
    _exact_keys(native, {"format_id", "value"}, f"{field}.native")
    if native["format_id"] != format_id:
        raise PalettePlanError(f"{field}.native format does not match capability")
    native_value = _integer(native["value"], f"{field}.native.value")
    if format_id == "genesis_cram_word":
        if snap_to_genesis_color(*rgb) != rgb:
            raise PalettePlanError(f"{field}.rgb is not Genesis-hardware-valid")
        if rgb_to_genesis_vdp(*rgb) != native_value:
            raise PalettePlanError(f"{field}.native value does not encode its RGB")
    return rgb


def _validate_reduction_replay(
    value: Any,
    field: str,
) -> tuple[set[tuple[int, int, int]], set[tuple[int, int, int]]]:
    proposal = _mapping(value, field)
    before_values = [
        _rgb_triplet(color, f"{field}.union_colors_before[{index}]")
        for index, color in enumerate(
            _array(proposal.get("union_colors_before"), f"{field}.before")
        )
    ]
    after_values = [
        _rgb_triplet(color, f"{field}.union_colors_after[{index}]")
        for index, color in enumerate(
            _array(proposal.get("union_colors_after"), f"{field}.after")
        )
    ]
    before = set(before_values)
    after = set(after_values)
    if len(before) != len(before_values) or len(after) != len(after_values):
        raise PalettePlanError(f"{field} palette unions must contain unique colors")
    current = set(before)
    merges = _array(proposal.get("merges"), f"{field}.merges")
    for expected_step, raw_merge in enumerate(merges, 1):
        merge = _mapping(raw_merge, f"{field}.merges[{expected_step - 1}]")
        if merge.get("step") != expected_step:
            raise PalettePlanError(f"{field} merge steps must be contiguous")
        source = _rgb_triplet(merge.get("source_rgb"), f"{field}.merge.source")
        target = _rgb_triplet(merge.get("target_rgb"), f"{field}.merge.target")
        if source == target or source not in current or target not in current:
            raise PalettePlanError(f"{field} contains an unreplayable color merge")
        current.remove(source)
    if current != after:
        raise PalettePlanError(f"{field} merge replay does not match proposed colors")
    if proposal.get("proposed_unique_colors") != len(after):
        raise PalettePlanError(f"{field} proposed color count is inconsistent")
    if proposal.get("original_unique_colors") != len(before):
        raise PalettePlanError(f"{field} original color count is inconsistent")
    usable = _integer(proposal.get("usable_colors"), f"{field}.usable_colors", 1)
    if proposal.get("required_merges") != max(0, len(before) - usable):
        raise PalettePlanError(f"{field} required merge count is inconsistent")
    if len(merges) != len(before) - len(after):
        raise PalettePlanError(f"{field} applied merge count is inconsistent")
    remaining = max(0, len(after) - usable)
    if proposal.get("remaining_excess") != remaining:
        raise PalettePlanError(f"{field} remaining excess is inconsistent")
    expected_status = "proposed" if remaining == 0 else "blocked"
    if proposal.get("status") != expected_status:
        raise PalettePlanError(f"{field} status is inconsistent")
    return before, after


def _validate_plan_body(body: Mapping[str, Any]) -> None:
    body = _mapping(body, "plan")
    _exact_keys(body, _PLAN_BODY_KEYS, "plan")

    generator = _mapping(body["generator"], "plan.generator")
    _exact_keys(
        generator,
        {"name", "component", "version", "algorithm", "reference_reuse"},
        "plan.generator",
    )
    generator_version = _nonempty_string(
        generator["version"], "plan.generator.version"
    )
    generator_algorithm = _nonempty_string(
        generator["algorithm"], "plan.generator.algorithm"
    )
    generator_identity = (generator_version, generator_algorithm)
    current_generator = generator_identity == (
        PALETTE_PLAN_GENERATOR_VERSION,
        PALETTE_PLAN_ALGORITHM,
    )
    legacy_generator = generator_identity in _LEGACY_PALETTE_PLAN_GENERATORS
    if (
        generator["name"] != "ardk"
        or generator["component"] != "palette-plan"
        or not (current_generator or legacy_generator)
        or generator["reference_reuse"] != PALETTE_PLAN_REFERENCE_REUSE
    ):
        raise PalettePlanError("plan.generator is unsupported")

    capability = CapabilitySelection.from_dict(body["capability"])
    context = _mapping(
        capability.selected_context, "capability.selected_context"
    )
    _exact_keys(
        context,
        {
            "target_id",
            "component_ids",
            "display_domain",
            "mode",
            "palette_capability",
            "palette_access_groups",
            "palette_resource",
            "palette_format",
        },
        "capability.selected_context",
    )
    if context["target_id"] != capability.target_id:
        raise PalettePlanError("capability context target identity is inconsistent")
    context_domain = _mapping(
        context["display_domain"], "capability context display domain"
    )
    context_mode = _mapping(context["mode"], "capability context mode")
    if (
        context_domain.get("id") != capability.display_domain_id
        or context_mode.get("id") != capability.mode_id
        or context["palette_format"] != capability.palette_format_id
    ):
        raise PalettePlanError("capability context selection is inconsistent")
    if (
        capability.display_domain_id != "genesis.vdp"
        or capability.palette_format_id != "genesis_cram_word"
    ):
        raise PalettePlanError(
            "current PalettePlan generator requires the Genesis VDP palette context"
        )
    palette_capability = _mapping(
        context["palette_capability"], "capability context palettes"
    )
    palette_banks = _integer(
        palette_capability.get("banks"), "capability palette banks", 1
    )
    default_usable_colors = _integer(
        palette_capability.get("usable_colors_per_bank"),
        "capability usable colors per bank",
        1,
    )
    context_group_records = [
        _mapping(item, "capability palette group")
        for item in _array(
            context["palette_access_groups"],
            "capability context palette groups",
        )
    ]
    context_group_ids = [
        _nonempty_string(group.get("id"), "capability palette group id")
        for group in context_group_records
    ]
    if len(context_group_ids) != len(set(context_group_ids)):
        raise PalettePlanError("capability context has duplicate palette group ids")
    context_groups = dict(zip(context_group_ids, context_group_records))
    if tuple(sorted(context_groups)) != capability.palette_access_group_ids:
        raise PalettePlanError("capability palette group selection is inconsistent")
    full_group_records = [
        _mapping(item, "palette capability group")
        for item in _array(
            palette_capability.get("access_groups", ()),
            "palette capability access groups",
        )
    ]
    full_group_ids = [
        _nonempty_string(group.get("id"), "palette capability group id")
        for group in full_group_records
    ]
    if len(full_group_ids) != len(set(full_group_ids)):
        raise PalettePlanError("palette capability has duplicate access-group ids")
    full_groups = dict(zip(full_group_ids, full_group_records))
    for group_id, group in context_groups.items():
        if group_id not in full_groups or group != full_groups[group_id]:
            raise PalettePlanError(
                "selected palette access group contradicts palette capability"
            )
    access_group_banks: dict[str, tuple[int, ...]] = {}
    for group_id, group in context_groups.items():
        bank_indices = tuple(
            _integer(
                bank,
                f"capability palette group {group_id!r} bank index",
            )
            for bank in _array(
                group.get("bank_indices", ()),
                f"capability palette group {group_id!r} bank indices",
            )
        )
        if (
            not bank_indices
            or len(set(bank_indices)) != len(bank_indices)
            or any(bank >= palette_banks for bank in bank_indices)
        ):
            raise PalettePlanError(
                "capability palette group bank indices must be non-empty, "
                "unique and in range"
            )
        access_group_banks[group_id] = bank_indices
    palette_resource = _mapping(
        context["palette_resource"], "capability palette resource"
    )
    if palette_resource.get("id") != palette_capability.get("resource"):
        raise PalettePlanError(
            "selected palette resource contradicts palette capability"
        )
    inputs = _mapping(body["inputs"], "plan.inputs")
    _exact_keys(
        inputs,
        {
            "contract_sha256",
            "system_profile",
            "art_direction_profile",
            "scene_manifest",
            "asset_sources",
        },
        "plan.inputs",
    )
    _sha256_value(inputs["contract_sha256"], "plan.inputs.contract_sha256")
    control_fingerprints = [
        SourceFingerprint.from_dict(inputs[name])
        for name in ("system_profile", "art_direction_profile", "scene_manifest")
    ]
    expected_controls = (
        ("system-profile", "system-profile"),
        ("art-direction-profile", "art-direction-profile"),
        ("scene-manifest", "scene-manifest"),
    )
    if any(
        (fingerprint.source_id, fingerprint.kind) != expected
        for fingerprint, expected in zip(control_fingerprints, expected_controls)
    ):
        raise PalettePlanError("plan control fingerprint identities are invalid")
    asset_fingerprints = [
        SourceFingerprint.from_dict(item)
        for item in _array(inputs["asset_sources"], "plan.inputs.asset_sources")
    ]
    if any(item.kind != "scene-asset" for item in asset_fingerprints):
        raise PalettePlanError("plan asset sources must have kind scene-asset")
    if [item.source_id for item in asset_fingerprints] != [
        f"asset-source:{index:04d}" for index in range(len(asset_fingerprints))
    ]:
        raise PalettePlanError("plan asset source IDs must be contiguous")
    if [
        (item.locator, item.sha256) for item in asset_fingerprints
    ] != sorted((item.locator, item.sha256) for item in asset_fingerprints):
        raise PalettePlanError("plan asset sources must use canonical ordering")
    fingerprints = [*control_fingerprints, *asset_fingerprints]
    source_ids = [item.source_id for item in fingerprints]
    if len(source_ids) != len(set(source_ids)):
        raise PalettePlanError("plan input source IDs must be unique")

    scene = _mapping(body["scene"], "plan.scene")
    _exact_keys(
        scene,
        {
            "scene_id",
            "display_name",
            "scene_type",
            "target_system",
            "visible_assets",
            "asset_instances",
        },
        "plan.scene",
    )
    _nonempty_string(scene["scene_id"], "plan.scene.scene_id")
    _nonempty_string(scene["display_name"], "plan.scene.display_name")
    _nonempty_string(scene["target_system"], "plan.scene.target_system")
    if scene["target_system"] != capability.target_id:
        raise PalettePlanError(
            "plan scene target does not match its capability target"
        )

    assignments = _array(body["assignments"], "plan.assignments")
    assignment_ids: set[str] = set()
    assignment_records: dict[str, Mapping[str, Any]] = {}
    scene_indexes: set[int] = set()
    ordered_scene_indexes: list[int] = []
    asset_source_id_set = {item.source_id for item in asset_fingerprints}
    slot_references: set[str] = set()
    for index, raw in enumerate(assignments):
        assignment = _mapping(raw, f"plan.assignments[{index}]")
        required = {
            "assignment_id",
            "source_id",
            "scene_index",
            "asset_id",
            "semantic_role",
            "hardware_role",
            "layer",
            "palette_access_group_id",
            "requested_slot",
            "assigned_slot_id",
            "legacy_slot_label",
            "multiplicity",
            "analysis_status",
            "unique_snapped_colors",
            "estimated_palettes_needed",
            "recommendations",
        }
        _exact_keys(assignment, required, f"plan.assignments[{index}]")
        assignment_id = _nonempty_string(
            assignment["assignment_id"], f"plan.assignments[{index}].assignment_id"
        )
        if assignment_id in assignment_ids:
            raise PalettePlanError("plan assignment IDs must be unique")
        assignment_ids.add(assignment_id)
        assignment_records[assignment_id] = assignment
        scene_index = _integer(
            assignment["scene_index"], f"plan.assignments[{index}].scene_index"
        )
        if scene_index in scene_indexes:
            raise PalettePlanError("plan assignment scene indexes must be unique")
        scene_indexes.add(scene_index)
        ordered_scene_indexes.append(scene_index)
        asset_id = assignment["asset_id"]
        if asset_id is not None and (
            not isinstance(asset_id, str) or not asset_id.strip()
        ):
            raise PalettePlanError("plan assignment asset_id must be a name or null")
        _nonempty_string(
            assignment["semantic_role"],
            f"plan.assignments[{index}].semantic_role",
        )
        _nonempty_string(
            assignment["hardware_role"],
            f"plan.assignments[{index}].hardware_role",
        )
        if assignment["layer"] is not None and not isinstance(
            assignment["layer"], str
        ):
            raise PalettePlanError("plan assignment layer must be a string or null")
        if assignment["requested_slot"] is not None:
            _nonempty_string(
                assignment["requested_slot"],
                f"plan.assignments[{index}].requested_slot",
            )
        _nonempty_string(
            assignment["legacy_slot_label"],
            f"plan.assignments[{index}].legacy_slot_label",
        )
        _integer(
            assignment["multiplicity"],
            f"plan.assignments[{index}].multiplicity",
            1,
        )
        _integer(
            assignment["unique_snapped_colors"],
            f"plan.assignments[{index}].unique_snapped_colors",
        )
        _integer(
            assignment["estimated_palettes_needed"],
            f"plan.assignments[{index}].estimated_palettes_needed",
        )
        if assignment["source_id"] not in asset_source_id_set:
            raise PalettePlanError(
                "plan assignment must reference a scene-asset source"
            )
        slot_references.add(
            _nonempty_string(
                assignment["assigned_slot_id"],
                f"plan.assignments[{index}].assigned_slot_id",
            )
        )
        group_id = assignment["palette_access_group_id"]
        if group_id not in capability.palette_access_group_ids:
            raise PalettePlanError(
                "plan assignment references an unselected palette access group"
            )
    if ordered_scene_indexes != list(range(len(assignments))):
        raise PalettePlanError("plan assignments must follow contiguous scene order")
    if scene["visible_assets"] != len(assignments):
        raise PalettePlanError("plan scene visible-asset count is inconsistent")
    if scene["asset_instances"] != sum(
        assignment["multiplicity"] for assignment in assignments
    ):
        raise PalettePlanError("plan scene asset-instance count is inconsistent")

    slots = _array(body["slots"], "plan.slots")
    slot_ids: set[str] = set()
    bank_indexes: set[int] = set()
    reduction_ids: set[str] = set()
    slot_records: dict[str, Mapping[str, Any]] = {}
    slot_color_sets: dict[
        str, tuple[set[tuple[int, int, int]], set[tuple[int, int, int]]]
    ] = {}
    slotted_assignment_ids: list[str] = []
    for index, raw in enumerate(slots):
        slot = _mapping(raw, f"plan.slots[{index}]")
        required = {
            "slot_id",
            "bank_index",
            "legacy_label",
            "purpose",
            "palette_access_group_ids",
            "usable_colors",
            "baseline_colors",
            "proposed_colors",
            "baseline_status",
            "resolution_status",
            "assignment_ids",
            "reduction_id",
            "recommendations",
        }
        _exact_keys(slot, required, f"plan.slots[{index}]")
        slot_id = _nonempty_string(slot["slot_id"], f"plan.slots[{index}].slot_id")
        bank_index = _integer(
            slot["bank_index"], f"plan.slots[{index}].bank_index"
        )
        if slot_id in slot_ids or bank_index in bank_indexes:
            raise PalettePlanError("plan slots must have unique IDs and bank indexes")
        slot_ids.add(slot_id)
        bank_indexes.add(bank_index)
        slot_records[slot_id] = slot
        _nonempty_string(
            slot["legacy_label"], f"plan.slots[{index}].legacy_label"
        )
        if slot_id != f"{capability.display_domain_id}:bank:{bank_index}":
            raise PalettePlanError("plan slot ID does not match its hardware bank")
        if bank_index >= palette_banks:
            raise PalettePlanError("plan slot bank is outside the selected capability")
        usable = _integer(
            slot["usable_colors"], f"plan.slots[{index}].usable_colors", 1
        )
        declared_groups = tuple(
            _array(
                slot["palette_access_group_ids"],
                f"plan.slots[{index}].palette_access_group_ids",
            )
        )
        if tuple(sorted(set(declared_groups))) != declared_groups or any(
            group_id not in context_groups for group_id in declared_groups
        ):
            raise PalettePlanError(
                "plan slot palette access groups must be selected, unique, and sorted"
            )
        usable_candidates = {
            _integer(
                context_groups[group_id].get("usable_colors_per_bank"),
                f"capability group {group_id!r} usable colors",
                1,
            )
            for group_id in declared_groups
        } or {default_usable_colors}
        if usable_candidates != {usable}:
            raise PalettePlanError(
                "plan slot usable-color budget does not match its access groups"
            )
        color_sets: list[set[tuple[int, int, int]]] = []
        for color_field in ("baseline_colors", "proposed_colors"):
            colors = [
                _validate_color_record(
                    item,
                    f"plan.slots[{index}].{color_field}[{color_index}]",
                    capability.palette_format_id,
                )
                for color_index, item in enumerate(
                    _array(slot[color_field], f"plan.slots[{index}].{color_field}")
                )
            ]
            if len(colors) != len(set(colors)):
                raise PalettePlanError("plan slot colors must be unique")
            color_sets.append(set(colors))
        slot_color_sets[slot_id] = (color_sets[0], color_sets[1])
        if not slot["assignment_ids"]:
            expected_baseline_status = "empty"
        elif len(color_sets[0]) > usable:
            expected_baseline_status = "over_budget"
        elif usable - len(color_sets[0]) <= 2:
            expected_baseline_status = "tight"
        else:
            expected_baseline_status = "fits"
        if slot["baseline_status"] != expected_baseline_status:
            raise PalettePlanError("plan slot baseline status is inconsistent")
        if len(slot["proposed_colors"]) > usable and slot["resolution_status"] != "blocked":
            raise PalettePlanError("over-budget proposed slot must be blocked")
        for assignment_id in _array(
            slot["assignment_ids"], f"plan.slots[{index}].assignment_ids"
        ):
            if assignment_id not in assignment_ids:
                raise PalettePlanError("plan slot references an unknown assignment")
            if assignment_records[assignment_id]["assigned_slot_id"] != slot_id:
                raise PalettePlanError(
                    "plan slot membership contradicts its assignment"
                )
            if assignment_records[assignment_id]["legacy_slot_label"] != slot["legacy_label"]:
                raise PalettePlanError(
                    "plan slot legacy label contradicts its assignment"
                )
            slotted_assignment_ids.append(assignment_id)
        reduction_id = slot["reduction_id"]
        if reduction_id is not None:
            reduction_ids.add(_nonempty_string(reduction_id, "slot reduction ID"))
        elif len(color_sets[0]) > usable:
            raise PalettePlanError("over-budget baseline slot requires a reduction")

    if not slot_references <= slot_ids:
        raise PalettePlanError("plan assignment references an unknown slot")
    if bank_indexes != set(range(palette_banks)):
        raise PalettePlanError("plan must model every selected hardware palette bank")
    if Counter(slotted_assignment_ids) != Counter(assignment_ids):
        raise PalettePlanError("every plan assignment must appear in exactly one slot")
    for assignment_id, assignment in assignment_records.items():
        slot_id = assignment["assigned_slot_id"]
        slot = slot_records[slot_id]
        group_id = assignment["palette_access_group_id"]
        group = context_groups[group_id]
        if slot["bank_index"] not in tuple(group.get("bank_indices", ())):
            raise PalettePlanError(
                "plan assignment uses a bank outside its palette access group"
            )
        if assignment["hardware_role"] not in tuple(group.get("roles", ())):
            raise PalettePlanError(
                "plan assignment hardware role does not match its access group"
            )
    for slot_id, slot in slot_records.items():
        expected_groups = sorted(
            {
                assignment_records[assignment_id]["palette_access_group_id"]
                for assignment_id in slot["assignment_ids"]
            }
        )
        if list(slot["palette_access_group_ids"]) != expected_groups:
            raise PalettePlanError(
                "plan slot palette access groups do not match its assignments"
            )

    proposals = _array(
        body["reduction_proposals"], "plan.reduction_proposals"
    )
    proposal_ids: set[str] = set()
    proposal_slots_by_id: dict[str, str] = {}
    proposal_slot_ids: set[str] = set()
    blocked = any(
        slot["resolution_status"] == "blocked" for slot in slot_records.values()
    )
    for index, raw in enumerate(proposals):
        proposal = _mapping(raw, f"plan.reduction_proposals[{index}]")
        reduction_id = _nonempty_string(
            proposal.get("reduction_id"),
            f"plan.reduction_proposals[{index}].reduction_id",
        )
        if reduction_id in proposal_ids:
            raise PalettePlanError("plan reduction IDs must be unique")
        proposal_ids.add(reduction_id)
        proposal_slot_id = proposal.get("slot_id")
        if proposal_slot_id not in slot_ids:
            raise PalettePlanError("plan reduction references an unknown slot")
        if proposal_slot_id in proposal_slot_ids:
            raise PalettePlanError("plan reductions must target unique slots")
        proposal_slot_ids.add(str(proposal_slot_id))
        proposal_slots_by_id[reduction_id] = str(proposal_slot_id)
        if reduction_id != f"reduction:{proposal_slot_id}":
            raise PalettePlanError("plan reduction ID does not match its slot")
        if (
            proposal.get("legacy_palette_role")
            != slot_records[str(proposal_slot_id)]["legacy_label"]
        ):
            raise PalettePlanError(
                "plan reduction legacy label does not match its slot"
            )
        proposal_assignment_ids = set(
            slot_records[str(proposal_slot_id)]["assignment_ids"]
        )
        for usage in _array(proposal.get("color_usage"), "proposal color usage"):
            for assignment_id in _array(
                _mapping(usage, "proposal color usage").get("assignment_ids"),
                "proposal usage assignment IDs",
            ):
                if assignment_id not in assignment_ids:
                    raise PalettePlanError(
                        "plan reduction usage references an unknown assignment"
                    )
                if assignment_id not in proposal_assignment_ids:
                    raise PalettePlanError(
                        "plan reduction usage references an assignment from another slot"
                    )
        for merge in _array(proposal.get("merges"), "proposal merges"):
            for assignment_id in _array(
                _mapping(merge, "proposal merge").get("affected_assignment_ids"),
                "proposal merge assignment IDs",
            ):
                if assignment_id not in assignment_ids:
                    raise PalettePlanError(
                        "plan reduction merge references an unknown assignment"
                    )
                if assignment_id not in proposal_assignment_ids:
                    raise PalettePlanError(
                        "plan reduction merge references an assignment from another slot"
                    )
        before, after = _validate_reduction_replay(
            proposal, f"plan.reduction_proposals[{index}]"
        )
        slot_id = str(proposal["slot_id"])
        baseline_colors, proposed_colors = slot_color_sets[slot_id]
        if before != baseline_colors or after != proposed_colors:
            raise PalettePlanError(
                "plan reduction colors do not match their referenced slot"
            )
        if proposal.get("usable_colors") != slot_records[slot_id]["usable_colors"]:
            raise PalettePlanError(
                "plan reduction budget does not match its referenced slot"
            )
        if slot_records[slot_id]["resolution_status"] != proposal.get("status"):
            raise PalettePlanError(
                "plan slot resolution status does not match its reduction"
            )
        blocked = blocked or proposal.get("status") == "blocked"
    if proposal_ids != reduction_ids:
        raise PalettePlanError("plan slot/reduction references are inconsistent")
    for slot_id, slot in slot_records.items():
        if slot["reduction_id"] is not None and (
            proposal_slots_by_id.get(slot["reduction_id"]) != slot_id
        ):
            raise PalettePlanError(
                "plan slot reduction reference targets a different slot"
            )
        if slot["reduction_id"] is None:
            baseline_colors, proposed_colors = slot_color_sets[slot_id]
            if baseline_colors != proposed_colors:
                raise PalettePlanError(
                    "plan slot without a reduction must preserve baseline colors"
                )
            if slot["resolution_status"] != slot["baseline_status"]:
                raise PalettePlanError(
                    "plan slot without a reduction must preserve baseline status"
                )

    analyses = _mapping(body["analyses"], "plan.analyses")
    _exact_keys(
        analyses,
        {"assets", "scene_issues", "totals", "verdict"},
        "plan.analyses",
    )
    asset_analyses = _array(analyses["assets"], "plan.analyses.assets")
    if len(asset_analyses) != len(assignments):
        raise PalettePlanError("plan must contain one analysis per assignment")
    analyzed_ids = [
        _mapping(item, f"plan.analyses.assets[{index}]").get("assignment_id")
        for index, item in enumerate(asset_analyses)
    ]
    if analyzed_ids != [item["assignment_id"] for item in assignments]:
        raise PalettePlanError("plan analyses must follow assignment order")
    analysis_colors: dict[str, set[tuple[int, int, int]]] = {}
    for index, raw_analysis in enumerate(asset_analyses):
        analysis = _mapping(raw_analysis, f"plan.analyses.assets[{index}]")
        assignment_id = str(analysis["assignment_id"])
        color = _mapping(
            analysis.get("color"), f"plan.analyses.assets[{index}].color"
        )
        snapped_values = [
            _rgb_triplet(
                value,
                f"plan.analyses.assets[{index}].color.snapped_colors[{color_index}]",
            )
            for color_index, value in enumerate(
                _array(
                    color.get("snapped_colors"),
                    f"plan.analyses.assets[{index}].color.snapped_colors",
                )
            )
        ]
        snapped = set(snapped_values)
        if len(snapped) != len(snapped_values):
            raise PalettePlanError("plan analysis snapped colors must be unique")
        if color.get("unique_snapped_colors") != len(snapped):
            raise PalettePlanError(
                "plan analysis snapped-color count is inconsistent"
            )
        if assignment_records[assignment_id]["unique_snapped_colors"] != len(snapped):
            raise PalettePlanError(
                "plan assignment snapped-color count contradicts its analysis"
            )
        analysis_colors[assignment_id] = snapped
    for slot_id, slot in slot_records.items():
        expected_baseline: set[tuple[int, int, int]] = set()
        for assignment_id in slot["assignment_ids"]:
            expected_baseline.update(analysis_colors[assignment_id])
        if slot_color_sets[slot_id][0] != expected_baseline:
            raise PalettePlanError(
                "plan slot baseline colors do not match assigned analyses"
            )
    _array(analyses["scene_issues"], "plan.analyses.scene_issues")
    _mapping(analyses["totals"], "plan.analyses.totals")
    _mapping(analyses["verdict"], "plan.analyses.verdict")
    move_candidates = _array(body["move_candidates"], "plan.move_candidates")
    if legacy_generator:
        if move_candidates:
            raise PalettePlanError(
                "legacy PalettePlan v1 artifacts cannot contain move candidates"
            )
    else:
        expected_candidates = _build_move_candidates(
            assignments=assignments,
            slots=slots,
            analysis_colors=analysis_colors,
            access_group_banks=access_group_banks,
            palette_format_id=capability.palette_format_id,
        )
        if _thaw_json(move_candidates) != expected_candidates:
            raise PalettePlanError(
                "plan move candidates do not match the canonical single-move search"
            )

    solver = _mapping(body["solver"], "plan.solver")
    _exact_keys(
        solver,
        {"status", "ordering", "cross_slot_assignment"},
        "plan.solver",
    )
    expected_solver_status = "blocked" if blocked else "proposed"
    if solver["status"] != expected_solver_status:
        raise PalettePlanError("plan solver status is inconsistent")
    if legacy_generator:
        if (
            solver["ordering"] != "scene-index-then-hardware-bank"
            or solver["cross_slot_assignment"] != "not-run"
        ):
            raise PalettePlanError(
                "legacy PalettePlan v1 cross-slot solver marker is invalid"
            )
    elif (
        solver["ordering"] != PALETTE_PLAN_MOVE_ORDERING
        or solver["cross_slot_assignment"] != "single-move-candidates"
    ):
        raise PalettePlanError("PalettePlan v1 cross-slot solver marker is invalid")

    application = _mapping(body["application"], "plan.application")
    _exact_keys(
        application,
        {"state", "approval_required", "indexed_preview_required"},
        "plan.application",
    )
    if application != {
        "state": "not-applied",
        "approval_required": True,
        "indexed_preview_required": True,
    }:
        raise PalettePlanError("PalettePlan v1 application boundary is invalid")


def _hardware_role(scene_asset: Any) -> str | None:
    layer = str(scene_asset.layer or "").strip().casefold().replace("-", "_")
    if layer in {"sprite", "sprites", "object", "objects"}:
        return "sprite"
    if layer in {
        "background",
        "backgrounds",
        "bg",
        "plane",
        "planes",
        "plane_a",
        "plane_b",
        "window",
        "tilemap",
        "world",
    }:
        return "background"
    role = str(scene_asset.role or "").strip().casefold()
    if role in {
        "player",
        "hero",
        "enemy",
        "enemies",
        "npc",
        "npcs",
        "fx",
        "effects",
        "projectile",
        "projectiles",
    }:
        return "sprite"
    if role in {
        "background",
        "backgrounds",
        "world_background",
        "terrain",
        "tileset",
        "tilemap",
    }:
        return "background"
    return None


def _select_access_group(domain: Any, system: Any, scene_asset: Any) -> tuple[str, str]:
    graphics = _mapping(domain.capabilities.get("graphics"), "display graphics")
    palettes = _mapping(graphics.get("palettes"), "display palettes")
    groups = [
        _mapping(item, "palette access group")
        for item in _array(palettes.get("access_groups", ()), "palette access groups")
    ]
    explicit = system.palette_access_group
    hardware_role = _hardware_role(scene_asset)
    if explicit:
        group = next((item for item in groups if item.get("id") == explicit), None)
        if group is None:
            raise PalettePlanError(
                f"system profile palette access group {explicit!r} is unavailable"
            )
        roles = tuple(group.get("roles", ()))
        if hardware_role is None and len(roles) == 1:
            hardware_role = str(roles[0])
        if hardware_role is not None and hardware_role not in roles:
            raise PalettePlanError(
                f"asset hardware role {hardware_role!r} cannot use palette group "
                f"{explicit!r}"
            )
        return str(explicit), str(hardware_role or "unspecified")

    if hardware_role is not None:
        candidates = [
            item for item in groups if hardware_role in tuple(item.get("roles", ()))
        ]
        if len(candidates) == 1:
            return str(candidates[0]["id"]), hardware_role
    elif len(groups) == 1:
        roles = tuple(groups[0].get("roles", ()))
        inferred = str(roles[0]) if len(roles) == 1 else "unspecified"
        return str(groups[0]["id"]), inferred

    raise PalettePlanError(
        "scene asset needs an explicit sprite/background layer (or a system "
        "palette_access_group) for role-safe palette planning"
    )


def _assignment_label_map(scene_assets: Sequence[Any], assignment_ids: Sequence[str]) -> dict[str, str]:
    counts = Counter(_path_key(item.path) for item in scene_assets)
    labels: dict[str, str] = {}
    for index, (asset, assignment_id) in enumerate(zip(scene_assets, assignment_ids)):
        resolved = str(Path(asset.path))
        label = asset.asset_id or resolved
        if not asset.asset_id and counts[_path_key(asset.path)] > 1:
            label = f"{resolved}#scene-{index + 1}"
        label_key = str(label)
        if label_key in labels:
            raise PalettePlanError(
                "optimizer reduction labels are ambiguous across scene assignments"
            )
        labels[label_key] = assignment_id
    return labels


def _normalize_path_values(value: Any, path_sources: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return path_sources.get(value, value)
    if isinstance(value, Mapping):
        return {
            str(key): _normalize_path_values(item, path_sources)
            for key, item in value.items()
        }
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return [_normalize_path_values(item, path_sources) for item in value]
    return value


def _normalize_issue(
    issue: Any,
    *,
    assignment_ids: Sequence[str],
    path_sources: Mapping[str, str],
) -> dict[str, Any]:
    return {
        "severity": issue.severity,
        "code": issue.code,
        "message": issue.message,
        "assignment_ids": list(assignment_ids),
        "details": _normalize_path_values(issue.details, path_sources),
    }


def _color_record(rgb: Sequence[int], format_id: str) -> dict[str, Any]:
    channels = [int(rgb[0]), int(rgb[1]), int(rgb[2])]
    if format_id != "genesis_cram_word":
        raise PalettePlanError(
            f"current palette planner cannot encode native format {format_id!r}"
        )
    return {
        "rgb": channels,
        "native": {
            "format_id": format_id,
            "value": rgb_to_genesis_vdp(*channels),
        },
    }


def _build_move_candidates(
    *,
    assignments: Sequence[Mapping[str, Any]],
    slots: Sequence[Mapping[str, Any]],
    analysis_colors: Mapping[str, set[tuple[int, int, int]]],
    access_group_banks: Mapping[str, Sequence[int]],
    palette_format_id: str,
) -> list[dict[str, Any]]:
    """Build canonical advisory moves without changing the baseline plan.

    Each candidate moves one complete scene assignment out of an over-budget
    source slot.  Both affected unions are rebuilt from assignment membership;
    a color shared by an assignment left behind is therefore not reported as
    released.  The destination must fit without a reduction and combined
    excess must strictly improve.  Current reductions are intentionally not
    reused: selecting any candidate requires a newly generated plan.

    The exact-set rebuild, capacity gate, and explicit tie-breaks are a
    pattern-only adaptation of the pinned SuperFamiconv and Porytiles palette
    packers recorded in ``THIRD_PARTY_LICENSES.md``.
    """

    slot_by_id = {str(slot["slot_id"]): slot for slot in slots}
    slot_by_bank = {int(slot["bank_index"]): slot for slot in slots}
    scene_index_by_assignment = {
        str(assignment["assignment_id"]): int(assignment["scene_index"])
        for assignment in assignments
    }
    baseline_by_slot: dict[str, set[tuple[int, int, int]]] = {}
    for slot_id, slot in slot_by_id.items():
        baseline_by_slot[slot_id] = {
            _rgb_triplet(record["rgb"], f"slot {slot_id!r} baseline color")
            for record in slot["baseline_colors"]
        }

    candidates: list[dict[str, Any]] = []
    for assignment in assignments:
        assignment_id = str(assignment["assignment_id"])
        source_slot_id = str(assignment["assigned_slot_id"])
        source_slot = slot_by_id[source_slot_id]
        source_before = baseline_by_slot[source_slot_id]
        source_budget = int(source_slot["usable_colors"])
        source_excess_before = max(0, len(source_before) - source_budget)
        if source_excess_before == 0:
            continue

        moved_colors = analysis_colors[assignment_id]
        source_after: set[tuple[int, int, int]] = set()
        for remaining_id in source_slot["assignment_ids"]:
            if remaining_id != assignment_id:
                source_after.update(analysis_colors[str(remaining_id)])
        source_excess_after = max(0, len(source_after) - source_budget)
        if source_excess_after >= source_excess_before:
            continue

        group_id = str(assignment["palette_access_group_id"])
        for destination_bank in access_group_banks[group_id]:
            destination_slot = slot_by_bank[int(destination_bank)]
            destination_slot_id = str(destination_slot["slot_id"])
            if destination_slot_id == source_slot_id:
                continue

            destination_before = baseline_by_slot[destination_slot_id]
            destination_after = destination_before | moved_colors
            destination_budget = int(destination_slot["usable_colors"])
            destination_excess_before = max(
                0, len(destination_before) - destination_budget
            )
            destination_excess_after = max(
                0, len(destination_after) - destination_budget
            )
            if destination_excess_after != 0:
                continue

            combined_excess_before = (
                source_excess_before + destination_excess_before
            )
            combined_excess_after = source_excess_after + destination_excess_after
            excess_reduction = combined_excess_before - combined_excess_after
            if excess_reduction <= 0:
                continue

            released = source_before - source_after
            added = destination_after - destination_before
            reused = moved_colors & destination_before
            requested_slot = assignment["requested_slot"]
            requested_slot_deviation = (
                requested_slot is not None
                and requested_slot != destination_slot["legacy_label"]
            )
            affected_reduction_ids = sorted(
                {
                    str(reduction_id)
                    for reduction_id in (
                        source_slot["reduction_id"],
                        destination_slot["reduction_id"],
                    )
                    if reduction_id is not None
                }
            )
            request_reason = (
                "requested-slot-deviation"
                if requested_slot_deviation
                else (
                    "requested-slot-preserved"
                    if requested_slot is not None
                    else "no-requested-slot"
                )
            )
            candidates.append(
                {
                    "move_id": (
                        f"move:{int(assignment['scene_index']):04d}:"
                        f"bank:{int(destination_bank)}"
                    ),
                    "assignment_id": assignment_id,
                    "source_slot_id": source_slot_id,
                    "destination_slot_id": destination_slot_id,
                    "palette_access_group_id": group_id,
                    "evaluation_basis": "baseline-unions-before-reduction",
                    "outcome": (
                        "resolves-source-pressure"
                        if source_excess_after == 0
                        else "reduces-source-pressure"
                    ),
                    "requested_slot_deviation": requested_slot_deviation,
                    "source": {
                        "unique_colors_before": len(source_before),
                        "unique_colors_after": len(source_after),
                        "excess_before": source_excess_before,
                        "excess_after": source_excess_after,
                        "colors_released": [
                            _color_record(color, palette_format_id)
                            for color in sorted(released)
                        ],
                    },
                    "destination": {
                        "unique_colors_before": len(destination_before),
                        "unique_colors_after": len(destination_after),
                        "excess_before": destination_excess_before,
                        "excess_after": destination_excess_after,
                        "colors_added": [
                            _color_record(color, palette_format_id)
                            for color in sorted(added)
                        ],
                        "colors_reused": [
                            _color_record(color, palette_format_id)
                            for color in sorted(reused)
                        ],
                    },
                    "combined": {
                        "excess_before": combined_excess_before,
                        "excess_after": combined_excess_after,
                        "excess_reduction": excess_reduction,
                        "palette_entries_before": (
                            len(source_before) + len(destination_before)
                        ),
                        "palette_entries_after": (
                            len(source_after) + len(destination_after)
                        ),
                    },
                    "affected_reduction_ids": affected_reduction_ids,
                    "requires_replan": True,
                    "reasons": [
                        "hardware-access-group-allows-destination",
                        "source-over-budget-relief",
                        "destination-baseline-fits-budget",
                        request_reason,
                        "current-reductions-require-regeneration",
                    ],
                }
            )

    candidates.sort(
        key=lambda candidate: (
            -candidate["combined"]["excess_reduction"],
            candidate["source"]["excess_after"],
            candidate["requested_slot_deviation"],
            len(candidate["destination"]["colors_added"]),
            -len(candidate["destination"]["colors_reused"]),
            scene_index_by_assignment[candidate["assignment_id"]],
            int(slot_by_id[candidate["destination_slot_id"]]["bank_index"]),
            candidate["assignment_id"],
        )
    )
    for rank, candidate in enumerate(candidates, start=1):
        candidate["rank"] = rank
    return candidates


def _normalize_reduction(
    proposal: Any,
    *,
    slot_id: str,
    reduction_id: str,
    assignment_labels: Mapping[str, str],
) -> dict[str, Any]:
    data = proposal.to_dict()
    palette_role = data.pop("palette_role")
    for usage in data["color_usage"]:
        labels = usage.pop("assets")
        try:
            usage["assignment_ids"] = [assignment_labels[label] for label in labels]
        except KeyError as exc:
            raise PalettePlanError(
                f"reduction proposal contains unknown asset label {exc.args[0]!r}"
            ) from None
    for merge in data["merges"]:
        labels = merge.pop("affected_assets")
        try:
            merge["affected_assignment_ids"] = [
                assignment_labels[label] for label in labels
            ]
        except KeyError as exc:
            raise PalettePlanError(
                f"reduction merge contains unknown asset label {exc.args[0]!r}"
            ) from None
    return {
        "reduction_id": reduction_id,
        "slot_id": slot_id,
        "legacy_palette_role": palette_role,
        **data,
    }


def _resolve_report_assignments(
    report: Any,
    scene_assets: Sequence[Any],
) -> list[tuple[Any, Any]]:
    remaining: list[tuple[Any, Any]] = [
        (slot, assignment)
        for slot in report.palette_plan
        for assignment in slot.assigned_assets
    ]
    resolved: list[tuple[Any, Any]] = []
    for scene_asset in scene_assets:
        match_index = next(
            (
                index
                for index, (_slot, assignment) in enumerate(remaining)
                if _path_key(assignment.asset_path) == _path_key(scene_asset.path)
                and assignment.asset_id == scene_asset.asset_id
                and assignment.role == scene_asset.role
                and (
                    scene_asset.palette_role is None
                    or assignment.requested_palette == scene_asset.palette_role
                )
            ),
            None,
        )
        if match_index is None:
            raise PalettePlanError("optimizer report lost a scene palette assignment")
        resolved.append(remaining.pop(match_index))
    if remaining:
        raise PalettePlanError("optimizer report contains extra scene assignments")
    return resolved


def _build_palette_plan(
    contract: "ArtOptimizationContract",
    scene: "ArtSceneManifest",
    report: "ArtOptimizationReport",
    *,
    system_profile: SourceFingerprint,
    art_direction_profile: SourceFingerprint,
    scene_manifest: SourceFingerprint,
    asset_sources: Sequence[SourceFingerprint],
    asset_source_ids_by_path: Mapping[str, str],
) -> PalettePlan:
    """Adapt an existing scene report into PalettePlan v1 without mutation."""
    contract_issues = contract.validate()
    if contract_issues:
        raise PalettePlanError(
            "invalid art optimization contract: " + "; ".join(contract_issues)
        )
    visible_assets = scene.visible_assets
    if not visible_assets:
        raise PalettePlanError("palette planning requires at least one visible scene asset")
    if len(report.assets) != len(visible_assets):
        raise PalettePlanError("optimizer report/scene asset counts do not match")
    asset_ids = [item.asset_id for item in scene.assets if item.asset_id is not None]
    if any(not isinstance(item, str) or not item.strip() for item in asset_ids):
        raise PalettePlanError("scene asset_id values must be non-empty strings")
    if len(asset_ids) != len(set(asset_ids)):
        raise PalettePlanError("scene asset_id values must be unique")

    target_name = contract.system.capability_target or contract.system.system_id
    try:
        target = get_console_target(target_name)
        domain = target.get_display_domain(contract.system.display_domain)
        scene_target = get_console_target(scene.target_system)
    except (ConsoleRegistryError, OSError, TypeError) as exc:
        raise PalettePlanError(f"unable to resolve palette capability target: {exc}") from None
    if scene_target.target_id != target.target_id:
        raise PalettePlanError(
            "scene target does not match the selected palette capability target"
        )
    if domain.kind != "tilemap_vdp" or domain.domain_id != "genesis.vdp":
        raise PalettePlanError(
            "current scene palette algorithm supports only the Genesis VDP "
            "tile/palette domain"
        )
    graphics = _mapping(domain.capabilities.get("graphics"), "display graphics")
    resolution = _mapping(graphics.get("resolution"), "display resolution")
    mode_id = _nonempty_string(resolution.get("default_mode"), "default display mode")

    report_assignments = _resolve_report_assignments(report, visible_assets)
    assignment_ids = [
        f"asset:{item.asset_id}" if item.asset_id else f"scene:{index}"
        for index, item in enumerate(visible_assets)
    ]
    access_selections = [
        _select_access_group(domain, contract.system, item)
        for item in visible_assets
    ]
    selected_group_ids = tuple(sorted({item[0] for item in access_selections}))
    capability = _build_capability_selection(
        target,
        domain,
        mode_id,
        selected_group_ids,
    )

    source_by_path = dict(asset_source_ids_by_path)
    path_sources = {
        str(Path(asset.path)): source_by_path[_path_key(asset.path)]
        for asset in visible_assets
    }
    path_assignments: dict[str, list[str]] = {}
    for asset, assignment_id in zip(visible_assets, assignment_ids):
        path_assignments.setdefault(_path_key(asset.path), []).append(assignment_id)

    assignments: list[dict[str, Any]] = []
    analyses: list[dict[str, Any]] = []
    assignment_by_slot: dict[str, list[str]] = {}
    group_by_assignment: dict[str, str] = {}
    for index, (
        scene_asset,
        analysis,
        (slot, report_assignment),
        assignment_id,
        (group_id, hardware_role),
    ) in enumerate(
        zip(
            visible_assets,
            report.assets,
            report_assignments,
            assignment_ids,
            access_selections,
        )
    ):
        try:
            bank_index = int(slot.palette_role.removeprefix("PAL"))
        except (TypeError, ValueError):
            raise PalettePlanError("optimizer emitted a non-hardware palette label") from None
        slot_id = f"{domain.domain_id}:bank:{bank_index}"
        assignment_by_slot.setdefault(slot_id, []).append(assignment_id)
        group_by_assignment[assignment_id] = group_id
        assignments.append(
            {
                "assignment_id": assignment_id,
                "source_id": source_by_path[_path_key(scene_asset.path)],
                "scene_index": index,
                "asset_id": scene_asset.asset_id,
                "semantic_role": scene_asset.role,
                "hardware_role": hardware_role,
                "layer": scene_asset.layer,
                "palette_access_group_id": group_id,
                "requested_slot": report_assignment.requested_palette,
                "assigned_slot_id": slot_id,
                "legacy_slot_label": slot.palette_role,
                "multiplicity": scene_asset.max_simultaneous,
                "analysis_status": report_assignment.status,
                "unique_snapped_colors": report_assignment.unique_snapped_colors,
                "estimated_palettes_needed": report_assignment.estimated_palettes_needed,
                "recommendations": list(report_assignment.recommendations),
            }
        )
        analyses.append(
            {
                "assignment_id": assignment_id,
                "role": analysis.role,
                "width": analysis.width,
                "height": analysis.height,
                "mode": analysis.mode,
                "color": analysis.color.to_dict(),
                "tiles": analysis.tiles.to_dict(),
                "estimated_sprite_cells": analysis.estimated_sprite_cells,
                "estimated_sprites_per_scanline": analysis.estimated_sprites_per_scanline,
                "issues": [
                    _normalize_issue(
                        issue,
                        assignment_ids=(assignment_id,),
                        path_sources=path_sources,
                    )
                    for issue in analysis.issues
                ],
            }
        )

    assignment_labels = _assignment_label_map(visible_assets, assignment_ids)
    proposal_by_role = {
        item.palette_role: item for item in report.palette_reduction_proposals
    }
    slots: list[dict[str, Any]] = []
    reductions: list[dict[str, Any]] = []
    for slot in report.palette_plan:
        try:
            bank_index = int(slot.palette_role.removeprefix("PAL"))
        except (TypeError, ValueError):
            raise PalettePlanError("optimizer emitted a non-hardware palette label") from None
        slot_id = f"{domain.domain_id}:bank:{bank_index}"
        proposal = proposal_by_role.get(slot.palette_role)
        reduction_id = f"reduction:{slot_id}" if proposal is not None else None
        proposed_rgb = (
            proposal.union_colors_after if proposal is not None else slot.snapped_colors
        )
        resolution_status = proposal.status if proposal is not None else slot.status
        slot_assignment_ids = assignment_by_slot.get(slot_id, [])
        slot_group_ids = sorted(
            {group_by_assignment[item] for item in slot_assignment_ids}
        )
        slots.append(
            {
                "slot_id": slot_id,
                "bank_index": bank_index,
                "legacy_label": slot.palette_role,
                "purpose": slot.purpose,
                "palette_access_group_ids": slot_group_ids,
                "usable_colors": slot.usable_colors,
                "baseline_colors": [
                    _color_record(color, capability.palette_format_id)
                    for color in slot.snapped_colors
                ],
                "proposed_colors": [
                    _color_record(color, capability.palette_format_id)
                    for color in proposed_rgb
                ],
                "baseline_status": slot.status,
                "resolution_status": resolution_status,
                "assignment_ids": slot_assignment_ids,
                "reduction_id": reduction_id,
                "recommendations": list(slot.recommendations),
            }
        )
        if proposal is not None:
            reductions.append(
                _normalize_reduction(
                    proposal,
                    slot_id=slot_id,
                    reduction_id=str(reduction_id),
                    assignment_labels=assignment_labels,
                )
            )

    scene_issue_records = []
    for issue in report.issues:
        linked = (
            path_assignments.get(_path_key(issue.asset_path), [])
            if issue.asset_path
            else []
        )
        scene_issue_records.append(
            _normalize_issue(
                issue,
                assignment_ids=linked,
                path_sources=path_sources,
            )
        )

    analysis_colors = {
        str(analysis["assignment_id"]): {
            tuple(int(channel) for channel in color)
            for color in analysis["color"]["snapped_colors"]
        }
        for analysis in analyses
    }
    selected_groups = _array(
        capability.selected_context["palette_access_groups"],
        "capability palette access groups",
    )
    access_group_banks = {
        str(group["id"]): tuple(int(bank) for bank in group["bank_indices"])
        for group in selected_groups
    }
    move_candidates = _build_move_candidates(
        assignments=assignments,
        slots=slots,
        analysis_colors=analysis_colors,
        access_group_banks=access_group_banks,
        palette_format_id=capability.palette_format_id,
    )

    contract_sha = _json_digest(contract.to_dict())
    blocked = any(item["status"] == "blocked" for item in reductions)
    scene_summary = scene.summary()
    body = {
        "generator": {
            "name": "ardk",
            "component": "palette-plan",
            "version": PALETTE_PLAN_GENERATOR_VERSION,
            "algorithm": PALETTE_PLAN_ALGORITHM,
            "reference_reuse": PALETTE_PLAN_REFERENCE_REUSE,
        },
        "capability": capability.to_dict(),
        "inputs": {
            "contract_sha256": contract_sha,
            "system_profile": system_profile.to_dict(),
            "art_direction_profile": art_direction_profile.to_dict(),
            "scene_manifest": scene_manifest.to_dict(),
            "asset_sources": [item.to_dict() for item in asset_sources],
        },
        "scene": {
            "scene_id": scene.scene_id,
            "display_name": scene.display_name,
            "scene_type": scene.scene_type,
            "target_system": target.target_id,
            "visible_assets": scene_summary["visible_assets"],
            "asset_instances": scene_summary["asset_instances"],
        },
        "assignments": assignments,
        "analyses": analyses,
        "slots": slots,
        "reduction_proposals": reductions,
        "move_candidates": move_candidates,
        "solver": {
            "status": "blocked" if blocked else "proposed",
            "ordering": PALETTE_PLAN_MOVE_ORDERING,
            "cross_slot_assignment": "single-move-candidates",
        },
        "application": {
            "state": "not-applied",
            "approval_required": True,
            "indexed_preview_required": True,
        },
    }
    body["analyses"] = {
        "assets": analyses,
        "scene_issues": scene_issue_records,
        "totals": _normalize_path_values(report.totals, path_sources),
        "verdict": report.verdict,
    }
    return PalettePlan(body)


def _control_fingerprints(
    system_profile_path: Path,
    art_direction_path: Path,
    scene_manifest_path: Path,
    project_root: Path,
) -> tuple[SourceFingerprint, SourceFingerprint, SourceFingerprint]:
    anchor = scene_manifest_path.parent
    return (
        _fingerprint(
            system_profile_path,
            source_id="system-profile",
            kind="system-profile",
            anchor=anchor,
            project_root=project_root,
        ),
        _fingerprint(
            art_direction_path,
            source_id="art-direction-profile",
            kind="art-direction-profile",
            anchor=anchor,
            project_root=project_root,
        ),
        _fingerprint(
            scene_manifest_path,
            source_id="scene-manifest",
            kind="scene-manifest",
            anchor=anchor,
            project_root=project_root,
        ),
    )


def _asset_fingerprints(
    scene: Any,
    scene_manifest_path: Path,
    project_root: Path,
) -> tuple[tuple[SourceFingerprint, ...], dict[str, str]]:
    unique: dict[str, Path] = {}
    for asset in scene.visible_assets:
        key = _path_key(asset.path)
        unique.setdefault(key, Path(asset.path))
    provisional = [
        (
            key,
            _fingerprint(
                path,
                source_id="provisional",
                kind="scene-asset",
                anchor=scene_manifest_path.parent,
                project_root=project_root,
            ),
        )
        for key, path in unique.items()
    ]
    ordered = sorted(
        provisional,
        key=lambda item: (item[1].locator, item[1].sha256),
    )
    fingerprints = []
    source_ids: dict[str, str] = {}
    for index, (key, fingerprint) in enumerate(ordered):
        source_id = f"asset-source:{index:04d}"
        fingerprints.append(
            SourceFingerprint(
                source_id=source_id,
                kind=fingerprint.kind,
                locator=fingerprint.locator,
                sha256=fingerprint.sha256,
                bytes=fingerprint.bytes,
            )
        )
        source_ids[key] = source_id
    return tuple(fingerprints), source_ids


def _discover_project_root(scene_manifest_path: Path) -> Path:
    """Find the nearest explicit ARDK or Git project boundary."""
    for candidate in scene_manifest_path.resolve().parents:
        try:
            if (candidate / ".ardk.yaml").is_file() or (candidate / ".git").exists():
                return candidate
        except OSError:
            continue
    return scene_manifest_path.resolve().parent


def _plan_palette_scene_with_inputs(
    system_profile_path: str | Path,
    art_direction_path: str | Path,
    scene_manifest_path: str | Path,
    *,
    project_root: str | Path | None = None,
) -> tuple[PalettePlan, tuple[Path, ...]]:
    """Build a plan and retain the exact resolved inputs used by the CLI."""
    from .art_optimizer import ArtOptimizer, ArtSceneManifest
    from .art_profiles import load_art_optimization_contract

    system_path = Path(system_profile_path).resolve()
    art_path = Path(art_direction_path).resolve()
    scene_path = Path(scene_manifest_path).resolve()
    portable_root = (
        Path(project_root).resolve()
        if project_root is not None
        else _discover_project_root(scene_path)
    )
    try:
        scene_path.relative_to(portable_root)
    except ValueError:
        raise PalettePlanError("scene manifest must be inside the project root") from None
    before_controls = _control_fingerprints(
        system_path,
        art_path,
        scene_path,
        portable_root,
    )
    contract = load_art_optimization_contract(system_path, art_path)
    contract_issues = contract.validate()
    if contract_issues:
        raise PalettePlanError(
            "invalid art optimization contract: " + "; ".join(contract_issues)
        )
    scene = ArtSceneManifest.load(scene_path)
    if (
        _control_fingerprints(system_path, art_path, scene_path, portable_root)
        != before_controls
    ):
        raise PalettePlanError("planner control input changed while it was being loaded")
    before_assets, source_ids = _asset_fingerprints(
        scene,
        scene_path,
        portable_root,
    )
    report = ArtOptimizer(contract).analyze_scene(scene)
    if (
        _control_fingerprints(system_path, art_path, scene_path, portable_root)
        != before_controls
    ):
        raise PalettePlanError("planner control input changed during analysis")
    after_assets, after_source_ids = _asset_fingerprints(
        scene,
        scene_path,
        portable_root,
    )
    if after_assets != before_assets or after_source_ids != source_ids:
        raise PalettePlanError("scene asset changed during palette analysis")
    plan = _build_palette_plan(
        contract,
        scene,
        report,
        system_profile=before_controls[0],
        art_direction_profile=before_controls[1],
        scene_manifest=before_controls[2],
        asset_sources=before_assets,
        asset_source_ids_by_path=source_ids,
    )
    protected_paths = (
        DEFAULT_REGISTRY_PATH.resolve(),
        system_path,
        art_path,
        scene_path,
        *(Path(asset.path).resolve() for asset in scene.assets),
    )
    return plan, protected_paths


def plan_palette_scene(
    system_profile_path: str | Path,
    art_direction_path: str | Path,
    scene_manifest_path: str | Path,
    *,
    project_root: str | Path | None = None,
) -> PalettePlan:
    """Analyze a scene and return a deterministic, non-mutating PalettePlan."""
    plan, _protected_paths = _plan_palette_scene_with_inputs(
        system_profile_path,
        art_direction_path,
        scene_manifest_path,
        project_root=project_root,
    )
    return plan


def write_palette_plan(
    plan: PalettePlan,
    path: str | Path,
    *,
    overwrite: bool = False,
    protected_paths: Sequence[str | Path] = (),
) -> Path:
    """Atomically write one canonical plan; refuse overwrite by default."""
    output = Path(path)
    protected = tuple(Path(item) for item in protected_paths)
    temporary: Path | None = None
    try:
        _reject_protected_output(output, protected)
        if output.exists() and not overwrite:
            raise PalettePlanError(
                "palette plan output already exists; pass an explicit overwrite option"
            )
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="ascii",
            newline="\n",
            dir=output.parent,
            prefix=f".{output.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(plan.to_json())
            handle.flush()
            os.fsync(handle.fileno())
        _reject_protected_output(output, protected)
        if overwrite:
            os.replace(temporary, output)
            temporary = None
        else:
            try:
                os.link(temporary, output)
            except FileExistsError:
                raise PalettePlanError("palette plan output appeared during write") from None
            linked_temporary = temporary
            temporary = None
            try:
                linked_temporary.unlink()
            except OSError:
                pass
    except PalettePlanError:
        raise
    except OSError:
        raise PalettePlanError("unable to write palette plan") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
    return output


def load_palette_plan(
    path: str | Path,
    *,
    validate_active_registry: bool = False,
) -> PalettePlan:
    """Load a PalettePlan, optionally checking ARDK's active registry."""
    return PalettePlan.load(path, validate_active_registry=validate_active_registry)


__all__ = [
    "PALETTE_PLAN_SCHEMA",
    "PALETTE_PLAN_APPROVAL_SCHEMA",
    "PALETTE_PLAN_GENERATOR_VERSION",
    "PALETTE_PLAN_ALGORITHM",
    "PalettePlanError",
    "SourceFingerprint",
    "CapabilitySelection",
    "PalettePlan",
    "PalettePlanApproval",
    "require_approved_plan",
    "plan_palette_scene",
    "write_palette_plan",
    "load_palette_plan",
]
