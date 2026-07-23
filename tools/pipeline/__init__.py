"""
ARDK Pixel Pipeline - Sprite Processing for Retro Platforms.

This package provides tools for processing sprites and assets for
retro gaming platforms, with first-class SGDK/Genesis support.

Modules:
    animation         - Animation metadata extraction and SGDK export
    sheet_assembler   - Sprite sheet assembly and AI-powered dissection
    sgdk_format       - SGDK sprite formatting and validation
    genesis_export    - Genesis 4bpp tile export with mirror optimization
    palette_converter - Cross-platform palette conversion
    palette_manager   - Game-wide palette management and validation
    sgdk_resources    - SGDK resource file (.res) generation
    performance       - Performance budget calculator (scanline/DMA analysis)
    collision_editor  - Collision visualization and debug tools
    animation_fsm     - Animation state machine C code generator
    cross_platform    - Multi-platform asset export (NES, Game Boy, SMS)
    maps              - Tiled TMX/TSX map parsing and SGDK export
    audio             - Audio conversion and SFX management for Genesis
    platforms         - Platform-specific configurations
    processing        - Core image processing
    ai                - AI provider integration
    style             - Style transfer system
    art_profiles      - System capability + game art direction contracts
    palette_plan      - Immutable, source-pinned scene palette proposals
    fallback          - Fallback processing when AI unavailable
    quantization      - Perceptual color science and dithering (Phase 0.7-0.8)
    effects           - Sprite effects (hit flash, damage tint, etc.) (Phase 1.3)
    integrations      - External tool integrations (Aseprite) (Phase 1.8)
"""

import sys


_THIS_PACKAGE = sys.modules[__name__]
if __name__ == "pipeline":
    sys.modules.setdefault("tools.pipeline", _THIS_PACKAGE)
    if "tools" in sys.modules:
        setattr(sys.modules["tools"], "pipeline", _THIS_PACKAGE)
    _ALTERNATE_PACKAGE = "tools.pipeline"
elif __name__ == "tools.pipeline":
    sys.modules.setdefault("pipeline", _THIS_PACKAGE)
    _ALTERNATE_PACKAGE = "pipeline"
else:
    _ALTERNATE_PACKAGE = None

from .art_profiles import (
    ArtProfileError,
    SystemCapabilityProfile,
    GameArtDirectionProfile,
    ArtOptimizationContract,
    load_art_optimization_contract,
)
from .palette_plan import (
    PALETTE_PLAN_SCHEMA,
    PALETTE_PLAN_APPROVAL_SCHEMA,
    PALETTE_PLAN_GENERATOR_VERSION,
    PALETTE_PLAN_ALGORITHM,
    PalettePlanError,
    SourceFingerprint,
    CapabilitySelection,
    PalettePlan,
    PalettePlanApproval,
    require_approved_plan,
    plan_palette_scene,
    write_palette_plan,
    load_palette_plan,
)
from .palette_preview import (
    PALETTE_PREVIEW_PROOF_SCHEMA,
    PALETTE_PREVIEW_GENERATOR_VERSION,
    PALETTE_PREVIEW_ALGORITHM,
    PalettePreviewError,
    PalettePreviewLimits,
    PalettePreviewProof,
    PalettePreviewBundle,
    build_palette_preview_bundle,
    preview_palette_scene,
    write_palette_preview_bundle,
    load_palette_preview_proof,
    load_palette_preview_bundle,
    require_palette_preview_proof,
    require_approved_palette_preview,
    require_approved_palette_preview_scene,
)
from .genesis_plane import (
    GENESIS_PLANE_COMPACTION_SCHEMA,
    GENESIS_PLANE_COMPACTOR_VERSION,
    GENESIS_PLANE_COMPACTION_ALGORITHM,
    GENESIS_PLANE_TILES_SUFFIX,
    GENESIS_PLANE_MAP_SUFFIX,
    GENESIS_PLANE_METADATA_SUFFIX,
    GenesisPlaneError,
    GenesisPlaneCompactionStats,
    GenesisPlaneCompaction,
    compact_palette_preview_assignment,
    compact_palette_preview_bundle,
    write_genesis_plane_compaction,
)
from .genesis_palette_deployment import (
    GENESIS_PALETTE_DEPLOYMENT_SCHEMA,
    GENESIS_PALETTE_DEPLOYMENT_VERSION,
    GENESIS_PALETTE_DEPLOYMENT_ALGORITHM,
    GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX,
    GENESIS_PALETTE_DEPLOYMENT_METADATA_SUFFIX,
    GenesisPaletteDeploymentError,
    GenesisPaletteDeploymentRange,
    GenesisPaletteDeployment,
    build_genesis_palette_deployment,
    write_genesis_palette_deployment,
)
from .genesis_shadow_highlight import (
    GENESIS_SHADOW_HIGHLIGHT_MODES,
    GENESIS_SHADOW_HIGHLIGHT_ANALYSIS,
    genesis_shadow_highlight_capability,
    genesis_shadow_highlight_rgb,
    analyze_genesis_shadow_highlight,
)
if __package__.startswith("tools."):
    from ..configs.console_registry import (
        ConsoleRegistryError,
        UnknownConsoleError,
        InvalidConsoleTargetError,
        AmbiguousDisplayDomainError,
        DisplayDomain,
        PlaneMapFragmentLayout,
        PlaneMapCapabilities,
        ConsoleTarget,
        ConsoleRegistry,
        normalize_console_token,
        canonical_json as canonical_console_json,
        get_console_registry,
        get_console_target,
        compose_console_target,
        get_plane_map_capabilities,
    )
else:
    from configs.console_registry import (
        ConsoleRegistryError,
        UnknownConsoleError,
        InvalidConsoleTargetError,
        AmbiguousDisplayDomainError,
        DisplayDomain,
        PlaneMapFragmentLayout,
        PlaneMapCapabilities,
        ConsoleTarget,
        ConsoleRegistry,
        normalize_console_token,
        canonical_json as canonical_console_json,
        get_console_registry,
        get_console_target,
        compose_console_target,
        get_plane_map_capabilities,
    )


# Animation module (Phase 1.1)
from .animation import (
    AnimationPattern,
    AnimationFrame,
    AnimationSequence,
    AnimationExtractor,
    DEFAULT_TIMING,
    ONE_SHOT_ACTIONS,
    export_sgdk_animations,
    export_animations_json,
    load_animations_json,
    # AI/PixelLab integration (frame-based)
    create_sequence_from_frames,
    assemble_sprite_sheet,
    generate_animation_bundle,
    generate_multi_animation_bundle,
    # Sprite sheet processing (any AI model)
    split_sprite_sheet,
    generate_sprite_sheet_prompt,
    generate_animation_from_sheet,
    batch_generate_from_sheets,
)

# Sheet assembly and dissection (Phase 1.2)
from .sheet_assembler import (
    # Data structures
    FramePlacement,
    SheetLayout,
    DetectedSprite,
    PackingAlgorithm,
    AIProvider,
    # Assembler
    SpriteSheetAssembler,
    # Dissectors
    SheetDissector,
    GridDissector,
    # Convenience functions
    assemble_sheet,
    dissect_sheet,
)

# Palette conversion (Phase 2.0.4)
from .palette_converter import (
    PaletteFormat,
    PaletteInfo,
    PaletteConverter,
    NES_PALETTE,
    GAMEBOY_PALETTE_GREEN,
    GAMEBOY_PALETTE_GRAY,
)

# Commodore 64 VIC-II character export
from .c64_export import (
    C64_CHARACTER_BYTES,
    C64_MAX_CHARACTERS,
    C64_SPRITE_WIDTH,
    C64_SPRITE_HEIGHT,
    C64_SPRITE_DATA_BYTES,
    C64_SPRITE_BLOCK_BYTES,
    C64CharacterMode,
    encode_hires_character,
    encode_multicolor_character,
    encode_hires_sprite,
    decode_hires_sprite,
    export_c64_charset,
    export_c64_charset_ca65,
)

# Deterministic role-aware C64 background tile lookup tables
from .c64_tile_lut import (
    C64_TILE_LUT_SCHEMA,
    C64_TILE_LUT_GENERATOR_VERSION,
    C64_TILE_LUT_ALGORITHM,
    C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT,
    C64_TILE_LUT_TILE_ID_COUNT,
    C64_TILE_LUT_ENTRIES_PER_PROFILE,
    C64_TILE_LUT_CHARSET_BYTES,
    C64_TILE_LUT_PROFILE_DESCRIPTOR_BYTES,
    C64_TILE_LUT_MAX_PROFILES,
    C64TileLutError,
    C64TileLutKey,
    C64TileLutVariant,
    C64TileLutProfile,
    C64TileLutSample,
    C64TileLutProfileDescriptor,
    C64TileLutBundle,
    build_c64_tile_lut,
)

# Exact NES 2bpp to layered C64 hires sprite conversion
from .c64_layered_sprite import (
    MANIFEST_SCHEMA as C64_LAYERED_SPRITE_MANIFEST_SCHEMA,
    LayeredSpriteError,
    LayeredSpriteLimits,
    LayeredFrame,
    LayeredSpriteBundle,
    decode_nes_2bpp_tile,
    decode_nes_2bpp_tiles,
    assemble_16x16_frame,
    split_indexed_frame,
    reconstruct_indexed_frame,
    c64_sprite_pointer,
    load_pinned_manifest,
    convert_nes_to_c64_layered,
    convert_pinned_files,
    write_bundle,
)

# Exact SNES planar/CGRAM to Genesis scene conversion
from .snes_genesis_scene import (
    MANIFEST_SCHEMA as SNES_GENESIS_SCENE_MANIFEST_SCHEMA,
    SnesGenesisSceneError,
    SnesGenesisSceneLimits,
    SnesGenesisSceneBundle,
    decode_snes_planar_tile,
    decode_snes_planar_tiles,
    pack_genesis_tile,
    decode_genesis_tile,
    snes_bgr555_to_genesis_word,
    decode_genesis_cram_word,
    genesis_name_word,
    pack_genesis_sat_entry,
    load_pinned_scene_manifest,
    convert_snes_to_genesis_scene,
    convert_pinned_scene_files,
    write_scene_bundle,
)

# Genesis export with tile mirroring (Phase 2.0.3) and VDP-ready export (Phase 2.1.2)
from .genesis_export import (
    TileMatch,
    TileOptimizationStats,
    TileFormat,
    flip_tile_h,
    flip_tile_v,
    flip_tile_hv,
    find_tile_match,
    find_tile_match_multiplatform,
    export_genesis_tilemap_optimized,
    # VDP-Ready Export (Phase 2.1.2)
    SpriteAttribute,
    export_sprite_attribute_table,
    export_cram_palette,
    export_tilemap_with_attributes,
    align_for_dma,
    export_vdp_ready_sprite,
)

# SGDK resource file generation (Phase 2.1.1)
from .sgdk_resources import (
    Compression,
    SpriteOptimization,
    TilesetOptimization,
    SpriteResource,
    TilesetResource,
    PaletteResource,
    MapResource,
    ImageResource,
    BinaryResource,
    XGMResource,
    WAVResource,
    SGDKResourceGenerator,
    generate_resources_from_directory,
    sprite_to_res_entry,
)

# Palette management (Game-wide palette definitions)
from .palette_manager import (
    PalettePurpose,
    PaletteSlot,
    ValidationResult,
    PaletteUsageStats,
    PaletteManager,
    create_genesis_game_palettes,
)

# Performance budget calculator (Phase 2.1.3)
from .performance import (
    SeverityLevel,
    ScanlineInfo,
    PerformanceWarning,
    PerformanceReport,
    PerformanceBudgetCalculator,
    analyze_sprite_performance,
)

# Collision visualization (Phase 2.2.3)
from .collision_editor import (
    CollisionBox,
    CollisionVisualizer,
    render_collision_debug,
    export_collision_debug_image,
)

# Animation FSM code generator (Phase 2.2.2)
from .animation_fsm import (
    ConditionType,
    Transition,
    AnimationState,
    FSMValidationResult,
    AnimationFSM,
    create_character_fsm,
)

# Cross-platform export (Phase 2.2.1)
from .cross_platform import (
    Platform,
    PlatformSpec,
    ExportConfig,
    ExportResult,
    CrossPlatformExporter,
    export_multi_platform,
    get_platform_info,
    PLATFORM_SPECS,
)

# Tiled map integration (Phase 3.0)
from .maps import (
    # Enums
    CollisionType,
    ObjectType,
    # Data classes
    TileLayer,
    MapObject,
    ObjectLayer,
    TileProperties,
    Tileset,
    TiledMap,
    MapExportConfig,
    MapExportResult,
    # Classes
    TiledParser,
    CollisionExporter,
    SGDKMapExporter,
    MapVisualizer,
    # Convenience functions
    load_tiled_map,
    export_map_to_sgdk,
    extract_collision,
)

# Audio pipeline (Phase 3.1)
from .audio import (
    # Enums
    AudioFormat,
    SFXPriority,
    # Constants
    GENESIS_SAMPLE_RATES,
    DEFAULT_SFX_RATE,
    DEFAULT_MUSIC_RATE,
    Z80_CPU_USAGE,
    # Data classes
    AudioInfo,
    ConversionResult,
    SoundEffect,
    SFXBank,
    # Classes
    AudioConverter,
    SFXManager,
    # Convenience functions
    convert_audio,
    analyze_audio,
    validate_audio,
)

# Perceptual quantization and dithering (Phase 0.7-0.8)
from .quantization import (
    # Perceptual color science (Phase 0.7)
    find_nearest_perceptual,
    find_nearest_rgb,
    extract_optimal_palette,
    rgb_to_lab,
    lab_to_rgb,
    calculate_color_distance,
    PerceptualQuantizer,
    # Dithering algorithms (Phase 0.8)
    floyd_steinberg_numba,
    ordered_dither_numba,
    atkinson_dither_numba,
    DitherEngine,
    DitherResult,
    dither_image,
    get_available_methods,
    get_bayer_matrix,
    is_numba_available,
    NUMBA_AVAILABLE,
)

# Sprite effects (Phase 1.3)
from .effects import (
    SpriteEffects,
    EffectConfig,
    EffectResult,
    # Convenience functions
    white_flash,
    damage_tint,
    silhouette,
    outline,
    drop_shadow,
    glow,
    palette_swap,
    generate_hit_variants,
    batch_generate_effects,
    # Genesis helpers
    create_genesis_hit_palette,
    create_damage_palette,
)

# Aseprite integration (Phase 1.8)
from .integrations import (
    AsepriteExporter,
    AsepriteExportResult,
    AsepriteFrame,
    AsepriteTag,
    AsepriteLayer,
    AsepriteMetadata,
    parse_aseprite_json,
    frames_to_animation_sequences,
    is_aseprite_available,
)

__all__ = [
    # Canonical console capability registry
    'ConsoleRegistryError',
    'UnknownConsoleError',
    'InvalidConsoleTargetError',
    'AmbiguousDisplayDomainError',
    'DisplayDomain',
    'ConsoleTarget',
    'ConsoleRegistry',
    'normalize_console_token',
    'canonical_console_json',
    'get_console_registry',
    'get_console_target',
    'compose_console_target',
    'get_plane_map_capabilities',
    'PlaneMapFragmentLayout',
    'PlaneMapCapabilities',
    # Art optimization profile contracts
    'ArtProfileError',
    'SystemCapabilityProfile',
    'GameArtDirectionProfile',
    'ArtOptimizationContract',
    'load_art_optimization_contract',
    # Immutable palette planning artifacts
    'PALETTE_PLAN_SCHEMA',
    'PALETTE_PLAN_APPROVAL_SCHEMA',
    'PALETTE_PLAN_GENERATOR_VERSION',
    'PALETTE_PLAN_ALGORITHM',
    'PalettePlanError',
    'SourceFingerprint',
    'CapabilitySelection',
    'PalettePlan',
    'PalettePlanApproval',
    'require_approved_plan',
    'plan_palette_scene',
    'write_palette_plan',
    'load_palette_plan',
    # Digest-bound indexed palette preview proofs
    'PALETTE_PREVIEW_PROOF_SCHEMA',
    'PALETTE_PREVIEW_GENERATOR_VERSION',
    'PALETTE_PREVIEW_ALGORITHM',
    'PalettePreviewError',
    'PalettePreviewLimits',
    'PalettePreviewProof',
    'PalettePreviewBundle',
    'build_palette_preview_bundle',
    'preview_palette_scene',
    'write_palette_preview_bundle',
    'load_palette_preview_proof',
    'load_palette_preview_bundle',
    'require_palette_preview_proof',
    'require_approved_palette_preview',
    'require_approved_palette_preview_scene',
    # Proof-bound Genesis plane target bytes
    'GENESIS_PLANE_COMPACTION_SCHEMA',
    'GENESIS_PLANE_COMPACTOR_VERSION',
    'GENESIS_PLANE_COMPACTION_ALGORITHM',
    'GENESIS_PLANE_TILES_SUFFIX',
    'GENESIS_PLANE_MAP_SUFFIX',
    'GENESIS_PLANE_METADATA_SUFFIX',
    'GenesisPlaneError',
    'GenesisPlaneCompactionStats',
    'GenesisPlaneCompaction',
    'compact_palette_preview_assignment',
    'compact_palette_preview_bundle',
    'write_genesis_plane_compaction',
    # Approved Genesis CRAM deployment artifacts
    'GENESIS_PALETTE_DEPLOYMENT_SCHEMA',
    'GENESIS_PALETTE_DEPLOYMENT_VERSION',
    'GENESIS_PALETTE_DEPLOYMENT_ALGORITHM',
    'GENESIS_PALETTE_DEPLOYMENT_CRAM_SUFFIX',
    'GENESIS_PALETTE_DEPLOYMENT_METADATA_SUFFIX',
    'GenesisPaletteDeploymentError',
    'GenesisPaletteDeploymentRange',
    'GenesisPaletteDeployment',
    'build_genesis_palette_deployment',
    'write_genesis_palette_deployment',
    # Genesis VDP shadow/highlight palette intelligence
    'GENESIS_SHADOW_HIGHLIGHT_MODES',
    'GENESIS_SHADOW_HIGHLIGHT_ANALYSIS',
    'genesis_shadow_highlight_capability',
    'genesis_shadow_highlight_rgb',
    'analyze_genesis_shadow_highlight',
    # Animation (Phase 1.1)
    'AnimationPattern',
    'AnimationFrame',
    'AnimationSequence',
    'AnimationExtractor',
    'DEFAULT_TIMING',
    'ONE_SHOT_ACTIONS',
    'export_sgdk_animations',
    'export_animations_json',
    'load_animations_json',
    # AI/PixelLab integration (frame-based)
    'create_sequence_from_frames',
    'assemble_sprite_sheet',
    'generate_animation_bundle',
    'generate_multi_animation_bundle',
    # Sprite sheet processing (any AI model)
    'split_sprite_sheet',
    'generate_sprite_sheet_prompt',
    'generate_animation_from_sheet',
    'batch_generate_from_sheets',
    # Sheet assembly and dissection (Phase 1.2)
    'FramePlacement',
    'SheetLayout',
    'DetectedSprite',
    'PackingAlgorithm',
    'AIProvider',
    'SpriteSheetAssembler',
    'SheetDissector',
    'GridDissector',
    'assemble_sheet',
    'dissect_sheet',
    # Palette conversion (Phase 2.0.4)
    'PaletteFormat',
    'PaletteInfo',
    'PaletteConverter',
    'NES_PALETTE',
    'GAMEBOY_PALETTE_GREEN',
    'GAMEBOY_PALETTE_GRAY',
    # Commodore 64 character and hires sprite export
    'C64_CHARACTER_BYTES',
    'C64_MAX_CHARACTERS',
    'C64_SPRITE_WIDTH',
    'C64_SPRITE_HEIGHT',
    'C64_SPRITE_DATA_BYTES',
    'C64_SPRITE_BLOCK_BYTES',
    'C64CharacterMode',
    'encode_hires_character',
    'encode_multicolor_character',
    'encode_hires_sprite',
    'decode_hires_sprite',
    'export_c64_charset',
    'export_c64_charset_ca65',
    # Deterministic C64 role-aware background tile lookup tables
    'C64_TILE_LUT_SCHEMA',
    'C64_TILE_LUT_GENERATOR_VERSION',
    'C64_TILE_LUT_ALGORITHM',
    'C64_TILE_LUT_ATTRIBUTE_ROLE_COUNT',
    'C64_TILE_LUT_TILE_ID_COUNT',
    'C64_TILE_LUT_ENTRIES_PER_PROFILE',
    'C64_TILE_LUT_CHARSET_BYTES',
    'C64_TILE_LUT_PROFILE_DESCRIPTOR_BYTES',
    'C64_TILE_LUT_MAX_PROFILES',
    'C64TileLutError',
    'C64TileLutKey',
    'C64TileLutVariant',
    'C64TileLutProfile',
    'C64TileLutSample',
    'C64TileLutProfileDescriptor',
    'C64TileLutBundle',
    'build_c64_tile_lut',
    # Exact NES 2bpp to layered C64 hires sprite conversion
    'C64_LAYERED_SPRITE_MANIFEST_SCHEMA',
    'LayeredSpriteError',
    'LayeredSpriteLimits',
    'LayeredFrame',
    'LayeredSpriteBundle',
    'decode_nes_2bpp_tile',
    'decode_nes_2bpp_tiles',
    'assemble_16x16_frame',
    'split_indexed_frame',
    'reconstruct_indexed_frame',
    'c64_sprite_pointer',
    'load_pinned_manifest',
    'convert_nes_to_c64_layered',
    'convert_pinned_files',
    'write_bundle',
    # Exact SNES planar/CGRAM to Genesis scene conversion
    'SNES_GENESIS_SCENE_MANIFEST_SCHEMA',
    'SnesGenesisSceneError',
    'SnesGenesisSceneLimits',
    'SnesGenesisSceneBundle',
    'decode_snes_planar_tile',
    'decode_snes_planar_tiles',
    'pack_genesis_tile',
    'decode_genesis_tile',
    'snes_bgr555_to_genesis_word',
    'decode_genesis_cram_word',
    'genesis_name_word',
    'pack_genesis_sat_entry',
    'load_pinned_scene_manifest',
    'convert_snes_to_genesis_scene',
    'convert_pinned_scene_files',
    'write_scene_bundle',
    # Genesis export with tile mirroring (Phase 2.0.3)
    'TileMatch',
    'TileOptimizationStats',
    'TileFormat',
    'flip_tile_h',
    'flip_tile_v',
    'flip_tile_hv',
    'find_tile_match',
    'find_tile_match_multiplatform',
    'export_genesis_tilemap_optimized',
    # VDP-Ready Export (Phase 2.1.2)
    'SpriteAttribute',
    'export_sprite_attribute_table',
    'export_cram_palette',
    'export_tilemap_with_attributes',
    'align_for_dma',
    'export_vdp_ready_sprite',
    # SGDK resource file generation (Phase 2.1.1)
    'Compression',
    'SpriteOptimization',
    'TilesetOptimization',
    'SpriteResource',
    'TilesetResource',
    'PaletteResource',
    'MapResource',
    'ImageResource',
    'BinaryResource',
    'XGMResource',
    'WAVResource',
    'SGDKResourceGenerator',
    'generate_resources_from_directory',
    'sprite_to_res_entry',
    # Palette management
    'PalettePurpose',
    'PaletteSlot',
    'ValidationResult',
    'PaletteUsageStats',
    'PaletteManager',
    'create_genesis_game_palettes',
    # Performance budget calculator (Phase 2.1.3)
    'SeverityLevel',
    'ScanlineInfo',
    'PerformanceWarning',
    'PerformanceReport',
    'PerformanceBudgetCalculator',
    'analyze_sprite_performance',
    # Collision visualization (Phase 2.2.3)
    'CollisionBox',
    'CollisionVisualizer',
    'render_collision_debug',
    'export_collision_debug_image',
    # Animation FSM code generator (Phase 2.2.2)
    'ConditionType',
    'Transition',
    'AnimationState',
    'FSMValidationResult',
    'AnimationFSM',
    'create_character_fsm',
    # Cross-platform export (Phase 2.2.1)
    'Platform',
    'PlatformSpec',
    'ExportConfig',
    'ExportResult',
    'CrossPlatformExporter',
    'export_multi_platform',
    'get_platform_info',
    'PLATFORM_SPECS',
    # Tiled map integration (Phase 3.0)
    'CollisionType',
    'ObjectType',
    'TileLayer',
    'MapObject',
    'ObjectLayer',
    'TileProperties',
    'Tileset',
    'TiledMap',
    'MapExportConfig',
    'MapExportResult',
    'TiledParser',
    'CollisionExporter',
    'SGDKMapExporter',
    'MapVisualizer',
    'load_tiled_map',
    'export_map_to_sgdk',
    'extract_collision',
    # Audio pipeline (Phase 3.1)
    'AudioFormat',
    'SFXPriority',
    'GENESIS_SAMPLE_RATES',
    'DEFAULT_SFX_RATE',
    'DEFAULT_MUSIC_RATE',
    'Z80_CPU_USAGE',
    'AudioInfo',
    'ConversionResult',
    'SoundEffect',
    'SFXBank',
    'AudioConverter',
    'SFXManager',
    'convert_audio',
    'analyze_audio',
    'validate_audio',
    # Perceptual quantization and dithering (Phase 0.7-0.8)
    'find_nearest_perceptual',
    'find_nearest_rgb',
    'extract_optimal_palette',
    'rgb_to_lab',
    'lab_to_rgb',
    'calculate_color_distance',
    'PerceptualQuantizer',
    'floyd_steinberg_numba',
    'ordered_dither_numba',
    'atkinson_dither_numba',
    'DitherEngine',
    'DitherResult',
    'dither_image',
    'get_available_methods',
    'get_bayer_matrix',
    'is_numba_available',
    'NUMBA_AVAILABLE',
    # Sprite effects (Phase 1.3)
    'SpriteEffects',
    'EffectConfig',
    'EffectResult',
    'white_flash',
    'damage_tint',
    'silhouette',
    'outline',
    'drop_shadow',
    'glow',
    'palette_swap',
    'generate_hit_variants',
    'batch_generate_effects',
    'create_genesis_hit_palette',
    'create_damage_palette',
    # Aseprite integration (Phase 1.8)
    'AsepriteExporter',
    'AsepriteExportResult',
    'AsepriteFrame',
    'AsepriteTag',
    'AsepriteLayer',
    'AsepriteMetadata',
    'parse_aseprite_json',
    'frames_to_animation_sequences',
    'is_aseprite_available',
]

__version__ = '3.8.0'

if _ALTERNATE_PACKAGE is not None:
    _prefix = f"{__name__}."
    for _module_name, _module in tuple(sys.modules.items()):
        if _module_name.startswith(_prefix):
            sys.modules.setdefault(
                f"{_ALTERNATE_PACKAGE}.{_module_name[len(_prefix):]}",
                _module,
            )
