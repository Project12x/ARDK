# Indexed material lighting

Use tools/pipeline/genesis_material_light.py after packing a PlaneAnimation.
isolate_receiver takes tile bounds, source pixels and a packed clip. Supply
its initial indexed source. It repacks fixed cells, including aliases and
flips, into a private column-major suffix and relocates page references.
Budget the returned clip again before installation. Animated cells reject.

relief_sweep takes a one-byte-per-pixel crop, ordered palette index ramps
and gloss weights, raised opaque rectangles and a horizontal emitter in
pixels. First ramp wins for shared inks. Zero and unlisted inks pass through.
It estimates normals from adjacent ramp levels. Shadow rays project through
the caster at z onto z=0. The output is adjacent 4bpp runs, not whole frames.
Apply from either end with no skips. Test with python -B tools/test_genesis_material_light.py.

rotating_beacon yields indexed receiver bytes and projected shadow pixel
count per clockwise angle from east. radius sets beam half-width in pixels.
searchlight accepts horizontal pixel centers and projects down a wall.
The host supplies material ramps and (x,y,width,height,elevation) casters
in local pixels. Keep caster height strictly below light altitude.
