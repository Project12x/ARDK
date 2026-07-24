"""
Tests for core/pipeline.py - Phase 0.9

Tests the main Pipeline orchestrator including:
- Input type detection
- Configuration handling
- Safeguard integration
- Event emitting
"""

import json
import pytest
import tempfile
from pathlib import Path
from PIL import Image

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from pipeline.core import (
    Pipeline,
    PipelineConfig,
    SafeguardConfig,
    GenerationConfig,
    ProcessingConfig,
    ExportConfig,
    EventEmitter,
    EventType,
    DryRunActive,
    ValidationFailed,
)
from pipeline.core.config import InputType


class TestPipelineConfig:
    """Tests for PipelineConfig."""

    def test_default_config(self):
        """Default config should have sane defaults."""
        config = PipelineConfig()

        assert config.platform == "genesis"
        assert config.safeguards.dry_run is True
        assert config.safeguards.max_generations_per_run == 5
        assert config.safeguards.max_cost_per_run == 0.50

    def test_custom_platform(self):
        """Custom platform should be stored."""
        config = PipelineConfig(platform="nes")
        assert config.platform == "nes"

    def test_c64_platform(self):
        """C64 should be accepted by the canonical pipeline config."""
        config = PipelineConfig(platform="c64")
        assert config.platform == "c64"

    def test_pce_platform(self):
        """PCE should be accepted by the canonical pipeline config."""
        config = PipelineConfig(platform="pce")
        assert config.platform == "pce"

    def test_pce_alias_normalization(self):
        """PCE aliases must normalize to the canonical 'pce' platform
        string, matching the existing gb->gameboy/commodore64->c64/
        megadrive->genesis pattern. This is not cosmetic: some pipeline
        stages special-case on an exact platform string (e.g.
        Pipeline._extract_palette's 'platform == c64' branch), not just a
        PLATFORMS registry lookup, so an alias left unnormalized would
        silently skip those special cases."""
        for alias in ("pcengine", "turbografx", "tg16"):
            assert PipelineConfig(platform=alias).platform == "pce"

    def test_all_platforms_registry_families_are_accepted(self):
        """PipelineConfig must accept every alias platforms.PLATFORMS
        supports, not a separately hand-maintained subset. Previously only
        8 of 16 platform families were reachable via PipelineConfig even
        though get_platform() already resolved all of them -- e.g.
        PipelineConfig(platform='gba') raised ValueError despite
        get_platform('gba') working fine."""
        from pipeline.platforms import PLATFORMS

        for alias in PLATFORMS:
            PipelineConfig(platform=alias)  # must not raise

    def test_new_registry_aliases_normalize_to_their_exact_string_significant_canonical_form(self):
        """Aliases that some pipeline stage compares against with an exact
        string (the genesis .res-file special case, the pce --background
        gate) must normalize to that canonical spelling regardless of
        which valid spelling was typed -- including the separator-
        containing forms only reachable after widening get_platform()'s
        normalization to also strip underscores."""
        assert PipelineConfig(platform="sega_genesis").platform == "genesis"
        assert PipelineConfig(platform="turbografx16").platform == "pce"
        assert PipelineConfig(platform="pc_engine").platform == "pce"

    def test_custom_safeguards(self):
        """Custom safeguard config should be used."""
        safeguards = SafeguardConfig(
            dry_run=False,
            max_generations_per_run=10,
            max_cost_per_run=2.00
        )
        config = PipelineConfig(safeguards=safeguards)

        assert config.safeguards.dry_run is False
        assert config.safeguards.max_generations_per_run == 10
        assert config.safeguards.max_cost_per_run == 2.00


class TestPipelineInit:
    """Tests for Pipeline initialization."""

    @pytest.fixture
    def config(self, temp_dir):
        """Create test config with temp cache."""
        return PipelineConfig(
            platform="genesis",
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )

    def test_init_creates_safeguards(self, config):
        """Pipeline should create safeguards."""
        pipeline = Pipeline(config)
        assert pipeline.safeguards is not None

    def test_init_creates_event_emitter(self, config):
        """Pipeline should have event emitter."""
        pipeline = Pipeline(config)
        assert pipeline.events is not None

    def test_init_accepts_custom_emitter(self, config):
        """Pipeline should accept custom event emitter."""
        emitter = EventEmitter()
        pipeline = Pipeline(config, event_emitter=emitter)
        assert pipeline.events is emitter

    def test_stores_config(self, config):
        """Pipeline should store config."""
        pipeline = Pipeline(config)
        assert pipeline.config is config


class TestInputTypeDetection:
    """Tests for input type detection."""

    @pytest.fixture
    def pipeline(self, temp_dir):
        """Create pipeline for testing."""
        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        return Pipeline(config)

    def test_detect_png(self, pipeline, sample_png_file):
        """Should detect PNG files."""
        input_type = pipeline._detect_input_type(sample_png_file)
        assert input_type == InputType.PNG

    def test_detect_aseprite_ase(self, pipeline, temp_dir):
        """Should detect .ase files."""
        ase_file = Path(temp_dir) / "test.ase"
        ase_file.write_bytes(b"dummy")  # Create file

        input_type = pipeline._detect_input_type(str(ase_file))
        assert input_type == InputType.ASEPRITE

    def test_detect_aseprite_long(self, pipeline, temp_dir):
        """Should detect .aseprite files."""
        ase_file = Path(temp_dir) / "test.aseprite"
        ase_file.write_bytes(b"dummy")

        input_type = pipeline._detect_input_type(str(ase_file))
        assert input_type == InputType.ASEPRITE

    def test_detect_directory(self, pipeline, temp_dir):
        """Should detect directories."""
        input_type = pipeline._detect_input_type(temp_dir)
        assert input_type == InputType.DIRECTORY

    def test_detect_prompt(self, pipeline):
        """Should detect text prompts."""
        prompt = "pixel art warrior character with sword and shield"
        input_type = pipeline._detect_input_type(prompt)
        assert input_type == InputType.PROMPT

    def test_detect_unknown(self, pipeline, temp_dir):
        """Should return UNKNOWN for unknown files."""
        txt_file = Path(temp_dir) / "test.txt"
        txt_file.write_text("hello")

        input_type = pipeline._detect_input_type(str(txt_file))
        assert input_type == InputType.UNKNOWN


class TestSafeguardEnforcement:
    """Tests for safeguard enforcement."""

    @pytest.fixture
    def dry_run_pipeline(self, temp_dir):
        """Create pipeline with dry-run enabled."""
        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        return Pipeline(config)

    def test_dry_run_is_default(self, dry_run_pipeline):
        """Dry-run should be enabled by default."""
        assert dry_run_pipeline.safeguards.dry_run is True

    def test_confirm_method(self, temp_dir):
        """confirm() should update confirmation state."""
        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                require_confirmation=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        pipeline = Pipeline(config)

        assert not pipeline.safeguards._confirmed
        pipeline.confirm()
        assert pipeline.safeguards._confirmed

    def test_dry_run_blocks_real_sprite_export(self, temp_dir):
        """process() must not write real files when dry_run=True.

        Previously process()/_process_image() never called
        check_dry_run() anywhere in their call chain (unlike generate(),
        which correctly gates on it) -- dry-run mode silently did nothing
        for plain image conversion despite being the CLI's documented
        default. Mirrors generate()'s dry-run report shape."""
        img = Image.new("RGBA", (32, 32), (0, 0, 0, 255))
        pixels = img.load()
        for y in range(8, 24):
            for x in range(8, 24):
                pixels[x, y] = (255, 0, 0, 255)
        img_path = Path(temp_dir) / "sprite.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="nes",
            safeguards=SafeguardConfig(
                dry_run=True,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        output_dir = Path(temp_dir) / "output"
        result = pipeline.process(str(img_path), str(output_dir))

        assert result["success"] is True
        assert result["dry_run"] is True
        assert "report" in result
        assert not output_dir.exists() or not any(output_dir.iterdir())

    def test_dry_run_blocks_pce_background_export(self, temp_dir):
        """process() must not write real files for --background exports
        either when dry_run=True (same gap as the plain sprite path)."""
        img = Image.new("RGB", (16, 8), (255, 0, 0))
        img_path = Path(temp_dir) / "bg.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="pce",
            export=ExportConfig(generate_background_screen=True),
            safeguards=SafeguardConfig(
                dry_run=True,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        output_dir = Path(temp_dir) / "output"
        result = pipeline.process(str(img_path), str(output_dir))

        assert result["success"] is True
        assert result["dry_run"] is True
        assert not output_dir.exists() or not any(output_dir.iterdir())

    def test_dry_run_blocks_aseprite_export_before_dispatch(self, temp_dir, monkeypatch):
        """The dry-run gate must fire before _process_aseprite is ever
        called, not just before _process_image/_process_pce_background --
        a single gate in process() should cover all three real-write paths."""
        calls = {"aseprite": 0}
        monkeypatch.setattr(
            Pipeline, "_process_aseprite",
            lambda self, *a, **kw: calls.__setitem__("aseprite", calls["aseprite"] + 1),
        )

        ase_path = Path(temp_dir) / "character.ase"
        ase_path.write_bytes(b"")  # content irrelevant -- dispatch must never reach it

        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        result = pipeline.process(str(ase_path), str(Path(temp_dir) / "output"))

        assert result["success"] is True
        assert result["dry_run"] is True
        assert calls["aseprite"] == 0

    def test_no_dry_run_still_writes_real_sprite_export(self, temp_dir):
        """Sanity check: dry_run=False (the existing tested path) must
        still perform real conversion -- the new gate must not block it."""
        img = Image.new("RGBA", (32, 32), (0, 0, 0, 255))
        pixels = img.load()
        for y in range(8, 24):
            for x in range(8, 24):
                pixels[x, y] = (255, 0, 0, 255)
        img_path = Path(temp_dir) / "sprite.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="nes",
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        output_dir = Path(temp_dir) / "output"
        result = pipeline.process(str(img_path), str(output_dir))

        assert result["success"] is True
        assert "dry_run" not in result
        assert output_dir.exists()
        assert any(output_dir.iterdir())


class TestEventEmitting:
    """Tests for event emission."""

    @pytest.fixture
    def event_capture(self):
        """Fixture to capture emitted events."""
        class EventCapture:
            def __init__(self):
                self.events = []

            def handler(self, event):
                self.events.append(event)

        return EventCapture()

    def test_emitter_on(self, temp_dir, event_capture):
        """Should register event handlers."""
        emitter = EventEmitter()
        emitter.on(EventType.PROGRESS, event_capture.handler)

        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        pipeline = Pipeline(config, event_emitter=emitter)

        # Emit progress event directly
        pipeline.events.emit_progress(50.0, "Test message", "test_stage")

        assert len(event_capture.events) == 1
        assert event_capture.events[0].percent == 50.0

    def test_emitter_on_all(self, temp_dir, event_capture):
        """on_all should receive all event types."""
        emitter = EventEmitter()
        emitter.on_all(event_capture.handler)

        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        pipeline = Pipeline(config, event_emitter=emitter)

        # Emit multiple event types
        pipeline.events.emit_progress(25.0, "Progress", "stage1")
        pipeline.events.emit_stage_start("test", 1, 3)

        assert len(event_capture.events) == 2


class TestPipelineGetStatus:
    """Tests for get_status method."""

    def test_get_status_returns_dict(self, temp_dir):
        """get_status should return dictionary."""
        config = PipelineConfig(
            platform="genesis",
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        pipeline = Pipeline(config)

        status = pipeline.get_status()

        assert isinstance(status, dict)
        assert "platform" in status
        assert "safeguards" in status
        assert status["platform"] == "genesis"

    def test_get_status_includes_safeguards(self, temp_dir):
        """get_status should include safeguard info."""
        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                max_generations_per_run=10,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        pipeline = Pipeline(config)

        status = pipeline.get_status()
        sg = status["safeguards"]

        assert sg["dry_run"] is True
        assert sg["generations_remaining"] == 10


class TestInputValidation:
    """Tests for input validation."""

    @pytest.fixture
    def pipeline(self, temp_dir):
        """Create pipeline for testing."""
        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                validate_inputs=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        return Pipeline(config)

    def test_validate_nonexistent_file(self, pipeline, temp_dir):
        """Should raise ValidationFailed for missing file."""
        with pytest.raises(ValidationFailed):
            pipeline.safeguards.validate_input("/nonexistent/file.png")

    def test_validate_prompt_too_short(self, pipeline):
        """Should raise ValidationFailed for short prompt."""
        with pytest.raises(ValidationFailed):
            pipeline.safeguards.validate_prompt("ab")


class TestProcessMethods:
    """Tests for process methods (with dry-run)."""

    @pytest.fixture
    def pipeline(self, temp_dir):
        """Create pipeline for testing."""
        config = PipelineConfig(
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        pipeline = Pipeline(config)
        pipeline.confirm()  # Skip confirmation
        return pipeline

    def test_process_validates_output(self, pipeline, sample_png_file, temp_dir):
        """process() should validate output directory."""
        output_dir = Path(temp_dir) / "output"

        # Should not raise - creates output dir
        result = pipeline.process(sample_png_file, str(output_dir))

        # Dry-run should report success without doing work
        assert "dry_run" in result or "error" not in result

    def test_pipeline_extract_palette_for_pce_uses_real_quantized_colors(self, temp_dir):
        """_extract_palette's default (non-c64, non-forced, offline) path
        previously fell through to the generic NES-oriented extractor for
        every platform including pce, whose 'palette indices' PCEngineConfig
        then silently misinterpreted as raw GRB333 words unrelated to the
        actual sprite pixels. A transparent background + solid red sprite
        must now produce a palette whose entries genuinely trace back to
        the real pixel content -- verified via an exact round-trip (pure
        red survives GRB333 quantization losslessly), which the old
        NES-index misinterpretation could not have produced by chance."""
        from pipeline.platforms import PCEngineConfig

        img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        pixels = img.load()
        for y in range(8, 24):
            for x in range(8, 24):
                pixels[x, y] = (255, 0, 0, 255)
        img_path = Path(temp_dir) / "sprite.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="pce",
            offline_mode=True,
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        result = pipeline.process(str(img_path), str(Path(temp_dir) / "output"))

        assert result["success"] is True
        palette = result["palette"]
        assert len(palette) == 16
        assert all(0 <= word <= 511 for word in palette)
        # Slot 0 is the reserved transparent placeholder (black).
        assert palette[0] == 0x000
        # The dominant real color (red, the only opaque content in the
        # image) must appear and decode losslessly -- (255,0,0) is an
        # exact GRB333 lattice point, so this is not a tolerance match.
        assert PCEngineConfig.get_palette_rgb([palette[1]])[0] == (255, 0, 0)

    def test_pipeline_process_rejects_background_flag_for_non_pce_platform(self, temp_dir):
        """--background only makes sense for PC Engine's multi-bank export;
        every other platform's generate_tile_data uses one global palette."""
        config = PipelineConfig(
            platform="nes",
            export=ExportConfig(generate_background_screen=True),
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        img = Image.new("RGB", (16, 8), (255, 0, 0))
        img_path = Path(temp_dir) / "bg.png"
        img.save(img_path)

        result = pipeline.process(str(img_path), str(Path(temp_dir) / "output"))

        assert result["success"] is False
        assert "pc engine" in result["error"].lower()

    def test_pipeline_process_pce_background_writes_three_files_and_metadata(self, temp_dir):
        """--background on a PCE platform must run the multi-bank
        optimizer and write chr/bank/pal files plus metadata, not the
        per-sprite flow."""
        img = Image.new("RGB", (16, 8))
        pixels = img.load()
        for y in range(8):
            for x in range(16):
                pixels[x, y] = (255, 0, 0) if x < 8 else (0, 255, 0)
        img_path = Path(temp_dir) / "bg.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="pce",
            export=ExportConfig(
                generate_background_screen=True,
                pce_max_banks=2,
                pce_colors_per_bank=4,
            ),
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        output_dir = Path(temp_dir) / "output"
        result = pipeline.process(str(img_path), str(output_dir))

        assert result["success"] is True
        chr_bytes = (output_dir / "background_chr.bin").read_bytes()
        bank_bytes = (output_dir / "background_bank.bin").read_bytes()
        pal_bytes = (output_dir / "background_pal.bin").read_bytes()
        assert len(chr_bytes) == 2 * 32  # 2 tiles (16x8 px / 8x8)
        assert len(bank_bytes) == 2
        assert len(pal_bytes) == 512

        metadata = json.loads((output_dir / "metadata.json").read_text())
        assert metadata["platform"] == "PCE"
        assert metadata["width_tiles"] == 2
        assert metadata["height_tiles"] == 1
        assert 1 <= metadata["bank_count"] <= 2

    def test_pipeline_process_pce_background_rejects_genuine_transparency(self, temp_dir):
        """_process_pce_background must let optimize_pce_background_screen's
        own alpha-transparency rejection fire, not silently discard alpha by
        pre-converting to RGB before calling it. A background source with
        real (non-fully-opaque) transparent pixels must fail loudly, not
        quietly encode arbitrary garbage RGB in place of transparency.

        Matches this pipeline's established convention (no other stage in
        _process_image's call chain catches and dict-ifies internal
        ValueErrors either -- they propagate to the CLI's top-level
        try/except), rather than inventing a new catch-and-return pattern
        just for this one method."""
        from pipeline.pce_screen import PceScreenError

        img = Image.new("RGBA", (8, 8), (255, 0, 0, 255))
        pixels = img.load()
        pixels[0, 0] = (0, 0, 0, 0)  # genuinely transparent, not just present alpha channel
        img_path = Path(temp_dir) / "bg.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="pce",
            export=ExportConfig(generate_background_screen=True),
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        with pytest.raises(PceScreenError, match="alpha transparency"):
            pipeline.process(str(img_path), str(Path(temp_dir) / "output"))

    def test_pipeline_process_pce_background_accepts_opaque_rgba(self, temp_dir):
        """A fully-opaque RGBA source (alpha channel present but always 255)
        must still succeed -- only genuine transparency should be rejected."""
        img = Image.new("RGBA", (8, 8), (255, 0, 0, 255))
        img_path = Path(temp_dir) / "bg.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="pce",
            export=ExportConfig(generate_background_screen=True),
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        result = pipeline.process(str(img_path), str(Path(temp_dir) / "output"))

        assert result["success"] is True

    def test_pipeline_process_pce_background_accepts_uppercase_platform_string(self, temp_dir):
        """The background-vs-non-PCE gate must not be case-sensitive: an
        uppercase or mixed-case platform string that PipelineConfig already
        accepts and normalizes must not be silently treated as 'not PCE'."""
        img = Image.new("RGB", (8, 8), (255, 0, 0))
        img_path = Path(temp_dir) / "bg.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="PCE",
            export=ExportConfig(generate_background_screen=True),
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        result = pipeline.process(str(img_path), str(Path(temp_dir) / "output"))

        assert result["success"] is True

    def test_pipeline_process_pce_sprite_path_calls_generate_sprite_or_tile_data(self, temp_dir, monkeypatch):
        """Regression guard for the _convert_sprites wiring change: PCE
        sprite export must go through generate_sprite_or_tile_data (which
        picks the 16x16 sprite-cell format), never the raw
        generate_tile_data forward directly -- both happen to produce the
        same byte LENGTH for a 16x16 image, so only a call-site spy (not a
        length check) can catch a revert of the one-line _convert_sprites
        change."""
        from pipeline.processing import SpriteConverter

        calls = {"dispatch": 0, "tile_only": 0}
        original_dispatch = SpriteConverter.generate_sprite_or_tile_data
        original_tile_only = SpriteConverter.generate_tile_data

        def spy_dispatch(self, indexed):
            calls["dispatch"] += 1
            return original_dispatch(self, indexed)

        def spy_tile_only(self, indexed):
            calls["tile_only"] += 1
            return original_tile_only(self, indexed)

        monkeypatch.setattr(SpriteConverter, "generate_sprite_or_tile_data", spy_dispatch)
        monkeypatch.setattr(SpriteConverter, "generate_tile_data", spy_tile_only)

        img = Image.new("RGBA", (32, 32), (0, 0, 0, 255))
        pixels = img.load()
        for y in range(8, 24):
            for x in range(8, 24):
                pixels[x, y] = (255, 0, 0, 255)
        img_path = Path(temp_dir) / "sprite.png"
        img.save(img_path)

        config = PipelineConfig(
            platform="pce",
            generation=GenerationConfig(width=16, height=16),
            processing=ProcessingConfig(target_size=16),
            safeguards=SafeguardConfig(
                dry_run=False,
                require_confirmation=False,
                cache_dir=str(Path(temp_dir) / ".cache"),
            ),
        )
        pipeline = Pipeline(config)
        pipeline.confirm()

        result = pipeline.process(str(img_path), str(Path(temp_dir) / "output"))

        assert result["success"] is True
        assert calls["dispatch"] >= 1
        assert calls["tile_only"] == 0


class TestExportConfig:
    """Tests for ExportConfig's PC Engine background-export fields."""

    def test_pce_background_export_defaults(self):
        export = ExportConfig()
        assert export.generate_background_screen is False
        assert export.pce_max_banks == 16
        assert export.pce_colors_per_bank == 16


class TestLazyLoading:
    """Tests for lazy loading of heavy modules."""

    @pytest.fixture
    def pipeline(self, temp_dir):
        """Create pipeline for testing."""
        config = PipelineConfig(
            offline_mode=True,  # Prevent AI loading
            safeguards=SafeguardConfig(
                dry_run=True,
                cache_dir=str(Path(temp_dir) / ".cache")
            )
        )
        return Pipeline(config)

    def test_ai_analyzer_not_loaded_initially(self, pipeline):
        """AI analyzer should not be loaded until needed."""
        assert pipeline._ai_analyzer is None

    def test_aseprite_exporter_not_loaded_initially(self, pipeline):
        """Aseprite exporter should not be loaded until needed."""
        assert pipeline._aseprite_exporter is None

    def test_pixellab_client_not_loaded_initially(self, pipeline):
        """PixelLab client should not be loaded until needed."""
        assert pipeline._pixellab_client is None
