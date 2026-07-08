BACKGROUND_COLOR = "#121212"

TEXT_SHADOW_OFFSET = 1
TEXT_SHADOW_COLOR = "#000000"

# PAUSE_TEXT_COLOR and BUTTON_TEXT_COLOR ("the whites") below are sepia-tinted
# using the same luminance-preserving math as monochrome.py (computed offline,
# not a live import - monochrome.py already imports LUMA_WEIGHTS/
# SEPIA_REFERENCE_COLOR from this module, so the reverse import would cycle),
# at a low tint strength (0.12) for a barely-perceptible warm cream rather
# than clinical white. Backgrounds stay their original neutral grey - only
# the whites get the sepia treatment.
PAUSE_BACKGROUND_COLOR = "#706B6B"

PAUSE_FONT = ("arial", 40)
PAUSE_TEXT_COLOR = "#FFFCE9"

PATH_FONT = ("arial", 10)
PATH_TEXT_COLOR = "#A0A0A0"

TIMER_FONT = ("arial", 20)
TIMER_TEXT_COLOR = "#A0A0A0"

PROGRESS_FONT = ("arial", 20)
PROGRESS_TEXT_COLOR = "#A0A0A0"

BUTTON_BACKGROUND_COLOR = "#303030"
BUTTON_TEXT_COLOR = "#FFFCE9"
BUTTON_FONT = ("arial", 12)
# Half the gap between the prev/next buttons' centers. Used to be 60 to leave
# room for a pause/play button between them; now that pause is a separate
# burger button (top-left corner), prev/next sit right next to each other.
BUTTON_POSITION_OFFSET = 35
BUTTON_WIDTH = 6
BUTTON_HEIGHT = 1
BUTTON_EDGE_OFFSET = 8

EXTEND_TIMER_SECONDS = 30

ZEN_REVEAL_SECONDS = 10  # brief overlay duration on new image / unpause / extend timer

# Tiered (duration_threshold, reveal_seconds) pairs, checked in order via
# util.zen_reveal_threshold() - the countdown becomes persistently visible once
# an image's remaining time drops to/below reveal_seconds, longer images get a
# longer heads-up before their timer runs out.
ZEN_REVEAL_TIERS = [(600, 60), (120, 30), (30, 10)]
ZEN_REVEAL_FALLBACK_SECONDS = 5

# Vertical layout of the pause/menu overlay, relative to the screen center.
# MENU_BUTTON_Y_OFFSET is the first button's offset; each subsequent button
# adds MENU_BUTTON_SPACING. The buttons (width=20, height=2, font arial 16)
# render at 66px tall (confirmed via winfo_reqheight()), so spacing must
# clear that to leave any visible gap - this leaves a ~7px gap.
MENU_TITLE_Y_OFFSET = -150
MENU_BUTTON_Y_OFFSET = -60
MENU_BUTTON_SPACING = 73

# MENU_BUTTON_TEXT is an icon glyph, not translatable text, so it stays a
# plain constant. The other button-label strings that used to live here
# (RESUME_BUTTON_TEXT, EXCLUDE_BUTTON_TEXT, EXTEND_TIMER_BUTTON_TEXT,
# QUIT_BUTTON_TEXT, MAIN_MENU_START_BUTTON_TEXT,
# MAIN_MENU_MONOCHROME_TOGGLE_TEXT) moved to translate(...) calls at their
# widget-creation call sites - a module-level constant is computed once at
# import time and can't respond to a runtime language change.
MENU_BUTTON_TEXT = "☰"

# Rebindable session keyboard shortcuts. Space is always also bound to "menu"
# as a fixed, non-rebindable alias - see session.py.
DEFAULT_KEYBINDINGS = {"menu": "Escape", "prev": "Left", "next": "Right"}

# ITU-R BT.601 perceptual luma weights - matches Pillow's own "L" (greyscale)
# conversion, used both directly and as the basis for the sepia toning below.
LUMA_WEIGHTS = (0.299, 0.587, 0.114)

# A reference "sepia" brown. Only its ratios (relative to its own perceptual
# luminance) matter - see monochrome.py - so this can be any warm brown that
# looks right, the math guarantees the toning preserves perceptual brightness
# regardless of which reference color is picked here.
SEPIA_REFERENCE_COLOR = (112, 66, 20)

# How strongly the sepia hue shows at full brightness (0 = pure greyscale,
# 1 = fully saturated sepia at white). Kept low for a "slight" tint - shadows
# stay neutral, only highlights pick up warmth, like graphite on paper.
MONOCHROME_TINT_STRENGTH = 0.35

# Statistical watermark detection/removal (watermark.py). Replaces an earlier
# whole-region blur/darken approach - rejected twice on visual quality (read as
# an obvious "patch" no matter how it was tuned, since it touched far more
# pixels than the actual watermark ink). This instead stacks many images from
# the same directory and uses per-pixel cross-image variance to isolate the
# handful of pixels that are actually watermark ink, then inpaints only those.
# If detection isn't confident, no treatment is applied at all (see
# WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD) - there is no blur/darken fallback.

# Aspect ratio (width/height) is rounded to this many decimal places to group
# same-orientation images of *different resolutions* into one statistics pass
# (corner-anchored per-image box + resize to a shared reference size makes
# them comparable) - see watermark.py's _aspect_bucket_key(). Coarse enough to
# pool most of a real library's size variety, fine enough not to mix portrait
# and landscape (which produced ghosting/misaligned masks when tried).
WATERMARK_ASPECT_BUCKET_PRECISION = 1

# Percentile of a bucket's own per-pixel variance used as the "typical
# (non-watermark) background variance" baseline - a pixel's variance well
# below this, relative to the rest of the region, suggests a constant overlay
# rather than varying photo content.
WATERMARK_VARIANCE_PERCENTILE = 75
# Exponent on normalized brightness when combining with the variance signal -
# suppresses low-variance-but-dark false positives from incidental recurring
# background structure (e.g. a scene element that happens to look similar
# across many samples), since watermark ink is reliably bright.
WATERMARK_BRIGHTNESS_POWER = 0.5
# The combined variance+brightness confidence score is renormalized by its own
# this-percentile value so genuinely confident detections actually reach 1.0
# instead of topping out around 0.6-0.9 (which left letters faintly but
# legibly visible even after inpainting, confirmed empirically).
WATERMARK_ALPHA_NORM_PERCENTILE = 99.5
# Exponent applied after renormalization - <1 pushes mid-confidence pixels up
# rather than leaving a long, ambiguous gray tail.
WATERMARK_ALPHA_CURVE = 0.6
# Threshold used to binarize the confidence score into a hard watermark/not
# mask. A *soft*, continuous blend (no threshold) was tried first and still
# left letters legible even at "high" confidence - binarizing (then
# dilating back out via the morphological cleanup below) is what actually
# erases them.
WATERMARK_BINARY_THRESHOLD = 0.35

# Iterative diffusion inpaint applied only to masked (watermark) pixels: each
# pass blurs the working image, then re-injects the untouched original at
# non-masked pixels, so real background information diffuses in from outside
# the mask rather than the masked area just smearing itself. Tuned
# empirically - a weaker radius=4/iterations=25 pass left letters legible.
WATERMARK_INPAINT_ITERATIONS = 80
WATERMARK_INPAINT_BLUR_RADIUS = 3

# If more than this fraction of the search box ends up flagged as "watermark"
# after the max sample retry, the detector doesn't trust itself - a uniform/
# static background (e.g. a studio backdrop) is statistically indistinguishable
# from a constant overlay, so trying to remove it would blur most of the
# region. No mask is used in that case; the directory is reported as a warning
# instead of guessing.
WATERMARK_CONFIDENCE_FALLBACK_THRESHOLD = 0.3
# Sample counts for the statistics pass - this is a one-time, disk-cached
# precompute, not a hot path, so it's worth trying harder before giving up.
# A low-confidence result on the initial (cheaper) sample is retried once at
# the larger count before being reported as unconfident.
WATERMARK_INITIAL_SAMPLE_COUNT = 150
WATERMARK_MAX_SAMPLE_COUNT = 600
# A bucket with fewer available images than this never attempts detection at
# all (statistics from very few samples are unreliable) - reported directly as
# a low-confidence warning.
WATERMARK_MIN_BUCKET_SIZE = 20
# How close (as a fraction of box width/height) flagged pixels need to get to
# the search box's *inner* edges (the edges away from the anchor corner - the
# other two already coincide with the image's own edge) to trigger a "the box
# should be bigger" warning, since that suggests the real watermark extends
# past what's configured.
WATERMARK_BOUNDARY_WARNING_MARGIN = 0.02

# Grid weights for the main menu's responsive layout, not pixel sizes.
# Columns: [imagesets, mode, start button]
MAIN_MENU_COL_WEIGHTS = [5, 3, 3]
# Rows: [category presets, imagesets/mode/start, description]
MAIN_MENU_ROW_WEIGHTS = [0, 3, 1]

DEFAULT_CONFIG = """
dimensions="1920x1200"
image_locations = ["images"]
excluded_images = []
zen_mode = false
theme = "auto"
language = "en"
monochrome_default = false

[keybindings]
menu = "Escape"
prev = "Left"
next = "Right"

[mode.classic]
default = "True"
timers = "30s 30s 30s 1m 1m 1m 2m 2m 5m 10m"

[mode.classroom]
manual = "True"
manual_limit = 0

[imageset.example1]
tags = ["example"]
paths = [
#    "path-to-image-folder"
]

[imageset.example2]
tags = ["example"]
paths = [
#    "path-to-image-folder"
]

[category.example]
tags = ["example"]
""".strip()
