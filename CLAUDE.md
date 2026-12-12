# CLAUDE.md

Guidance for Claude Code (claude.ai/code) in this repository.

## What this is

Croquis is a Tkinter desktop app for timed figure-drawing practice: it cycles through
reference images from user-configured folders on a timer, full-screen, packaged as a
single Windows `.exe` via PyInstaller. `README.md` covers usage and the `config.toml`
format.

## Commands

```sh
poetry install --with dev   # Python 3.13–3.15, see pyproject.toml
poetry run croquis          # run from source (== make run)
poetry run pytest           # all tests; e.g. croquis/tests/test_util.py::test_parse_timer
poetry run ruff format      # == make format
poetry run ruff check       # large pre-existing count from the wildcard imports; don't fix those
make build                  # PyInstaller via build.py, copies croquis.exe to repo root
```

`config.toml` is gitignored (per-user image library); running without one writes an
example from `constants.DEFAULT_CONFIG`.

## Architecture

**One `Tk()` root, one shared `Canvas` used only by the session screen.** `main.py`
owns a `select_state(action)` closure switching between two "screens": it
`pack()`s the canvas for `"session"` and `pack_forget()`s it for `"main_menu"`.
`MainMenuApp` is a plain `ttk.Frame` packed into `tk`, not embedded in the canvas.
Menu→session does *not* go through `select_state` (`MainMenuApp.start_session()`
packs the canvas and calls `session.start_session(...)` directly); session→menu and
the CLI's direct-to-session launch do.

**Screen handoff rules** — each screen's app object must tear down its own widgets
(`delete_children()`) *before* handing control back, and owns its key bindings on `tk`
(`bind()` replaces per sequence, it doesn't stack). Skipping the teardown has shipped
as real bugs twice (duplicated main menu; orphaned "ghost" images), see below.

### `main_menu.py` — `MainMenuApp`
- All `ttk`; responsive via grid weights + `sticky="nsew"`, no fixed pixel sizes.
  Always qualify widget classes as `ttk.X` (the file also does `from tkinter import *`
  for constants).
- Holds the full `Config` + config path because it owns the Options / Configure
  Images menu bar (built in `draw_menu()`, torn down in `delete_children()`, so it's
  hidden during sessions).
- Imagesets are multi-select `ttk.Checkbutton`s; modes are `ttk.Radiobutton`s on one
  `StringVar`. "Start Session" merges the checked imagesets (`model.merge_imagesets`)
  and passes `config.image_locations` through for path resolution.
- Category buttons are one-shot presets: they replace the checkbox selection with
  `model.imagesets_matching_category(...)`; no persistent state.
- The "Monochrome" checkbox is a runtime `BooleanVar` seeded from
  `Config.monochrome_default`; toggling it is not saved, it's read once at session start.
- `_on_config_saved()` (the `on_saved` callback for both editors) must re-apply the
  theme (`apply_theme(self.tk, self.config.theme)`), then call `self.delete_children()`
  *before* `self.main_menu_callback("main_menu")`. Missing teardown here once
  rendered a second main menu on top of the old one.

### `session.py` — `SessionApp`
- Playback controls are classic `tk.Button`s with explicit colors from `constants.py`,
  embedded via `canvas.create_window(...)` — an intentional dark overlay, deliberately
  not themed by sv-ttk.
- **Lifecycle / leak rules.** A stale callback reaching `load_image()` on a dead
  instance calls `canvas.create_image(...)`, leaving an untracked image stuck on the
  shared canvas in later sessions (`itemconfigure` on stale ids is a silent no-op; only
  `create_*` leaks). This shipped twice — via a pending `tick()` and via stale
  `tk.bind()` handlers. So:
  - store every `after()` handle (`_tick_after_id`, `_zen_reveal_after_id`) and
    `after_cancel()` it in `delete_children()`;
  - `delete_children()` must `tk.unbind()` every sequence `__init__` bound
    (`MainMenuApp` never rebinds them);
  - keep the `if self.has_ended: return` guards in `tick()`, `configure()`,
    `go_to_image()`, `toggle_menu()`, `_apply_zen_visibility()`. `go_to_image()` is
    the choke point every stale path funnels through.
- `go_to_image(new_index)` is the single state transition, used both to change image
  and to redraw on resize, so it must tell "new image" (reset per-image timer) from
  "same image" (keep timer). `NOT_SET = -1` means both "no timer" and "before first image".
- `load_image()` applies mirror and `apply_monochrome()` once per image *load*,
  cached in `self._image_file`, not per resize redraw.
- **Pause is a menu:** Escape (`keybindings['menu']`), Space (fixed alias, not
  rebindable) and the ☰ button all call `toggle_menu()`. `is_paused` means "menu
  open", which also freezes `tick()`. Menu widgets (resume / exclude / extend timer /
  quit) are always created and toggled `state=NORMAL/HIDDEN` — never conditionally
  created, because `canvas.coords(None, ...)` raises while `canvas.delete(None)` is
  silent. `quit_button_widget` (mid-session) and `restart_widget` (end of sequence)
  are separate on purpose. Extend-timer is hidden in manual mode.
- Exclude goes through a caller-supplied `on_exclude_image(path)` callback;
  persistence (`Config.excluded_images` + `save_config`) lives in `main_menu.py` /
  `main.py`, keeping `SessionApp` free of `Config`.
- Prev/next buttons and bindings exist only when `manual` (stored as `self.is_manual`
  in `__init__`, since bindings are set up there).
- **Zen mode** hides timer/path/progress text, the ☰ button, and (for the whole
  session, no reveal) the manual-mode ⏪/⏩ buttons — per the user, Zen is
  keyboard-driven. `shows_prev_next` is the one check for those buttons. `zen_reveal()` sets a
  `time.monotonic()` deadline and cancel-and-replaces one `after()` to re-hide.
  `_zen_final_countdown_active()` keeps the countdown visible once `self.timer` ≤
  `util.zen_reveal_threshold(duration)` (always `False` in manual mode); `tick()`
  re-evaluates every second. The end-of-sequence screen hides ⏪/⏩ too;
  `go_to_image()` re-shows them (if `shows_prev_next`, not paused) when the prev key
  steps back from it.
- **Countdown bar** (`progress_bar_*` in `Config`): a full-width strip at `y=0`, shown
  only while a timed image is on screen (never in manual mode, where its height is
  forced to 0). `load_image()` fits the image *below* it, and the timer text moves
  down by its height; other overlays don't. It's driven by its own
  `_progress_bar_after_id` loop (~30 fps), interpolating within the current second
  via `_second_started_at`. Pause freezes that fraction, and `close_menu()` /
  new images realign the tick phase through `_schedule_tick()`, which replaces the
  pending tick so two tick chains never run at once. Extend Timer grows `_bar_total`,
  so the bar recalculates.

### `monochrome.py`
`apply_monochrome(image)`: BT.601 greyscale (`convert("L")`) plus a sepia tint built
to preserve luminance *by construction* — `SEPIA_REFERENCE_COLOR` is normalized by
its own luminance into per-channel ratios, so blending toward `ratio * L` keeps
luminance `L` at any strength. Strength scales with `L` (neutral shadows, warm
highlights). Channels clip at 255 above roughly `L≈221`; expected, not a bug.

### `model.py`
- Dataclasses `Config`, `Mode`, `ImageSet`, `Category`, deserialized by hand in
  `__post_init__`; `load_config` / `save_config` use `toml` + `dataclasses.asdict()`.
- **Every new `Config` field needs a default** — `Config` is built straight from
  whatever is on disk, so a required field breaks every older `config.toml` (shipped
  once with `category`). Also add it to `DEFAULT_CONFIG` and `config.schema.json`.
- `Foo(**v)` raises on unknown keys. Removed fields must be filtered before
  construction — `REMOVED_IMAGESET_FIELDS` drops the old `watermark_*` keys (the
  watermark feature was removed; it never worked reliably).
- `Mode.default` / `Mode.manual` may be quoted strings (`"True"`) and go through
  `parse_bool()`; top-level bools (`zen_mode`, `monochrome_default`) are native TOML.
- `theme` and `language` are deliberately unvalidated; `theme.apply_theme()` and
  `i18n.translate()` degrade gracefully on unknown values.
- `Category` is only a tag spec. `imagesets_matching_category()` / `merge_imagesets()`
  are pure helpers (used by the CLI and the main menu); merged results are never saved.
- `Mode.get_label(language)` translates "Manual" / "Timed" / "Click to go to next
  image" but not the timer expression or `format_time()` output, which echo the
  user's own config syntax.
- **Keep `config.schema.json` in sync with these dataclasses.** It's a JSON Schema for
  hand-editing `config.toml` (Even Better TOML), wired up via `.taplo.toml`, not a
  `#:schema` comment, because `save_config` rewrites the file and drops comments.
  Tables are `additionalProperties: false`, so a field missing from the schema shows as
  a false error in the editor.

### `constants.py`
- Layout/color constants plus `DEFAULT_CONFIG` (first-run template, parsed with
  `Config(**toml.loads(...))`, so it must stay valid against `Config`).
- `DEFAULT_KEYBINDINGS` is the single source for `Config.keybindings`'s default and
  the `[keybindings]` table in `DEFAULT_CONFIG`.
- The session button colors are sepia-matched hex values computed offline with
  `monochrome.py`'s math (importing `monochrome` here would cycle). Regenerate them
  the same way rather than hand-picking.

### `util.py`
- `parse_timer`, `parse_bool`, `images_in_path` (recursive), `format_time`.
- Path resolution: `resolve_image_path(path, locations)` returns the first
  `os.path.join(location, path)` that is a directory, else the raw path; callers always
  prepend `"."` so the app's own directory is searched. `shorten_to_location()` is the
  inverse (used by "Add folder..."); `os.path.relpath` raises `ValueError` across
  drives on Windows and must be caught.
- `generate_random_image_sequence` uses `_sample_with_repeats()` (whole-pool
  reshuffles) when the pool is smaller than the slot count; an empty pool raises a
  friendly `Exception("No images found...")`.
- Exclusion matching uses `normalize_path()` (`normcase(abspath(...))`) — case-folding
  matters on Windows.
- `zen_reveal_threshold()` lives here so its tiers are unit-testable without Tk.
- `resource_path()` resolves bundled resources (`icon.ico`) under PyInstaller; unrelated
  to image folders.

### `error_modal.py`
Uncaught exceptions from `start()` show a standalone fatal-error `Tk()` window, then
exit. It can fire before `config` loads, so it calls `apply_theme(tk)` with the
default `"auto"` and isn't translated. Startup / event-handler exceptions surface here,
not in a console.

### `config_editor.py`
- `open_options_editor` / `open_imageset_editor` open a modal `Toplevel` of `ttk`
  widgets working on `copy.deepcopy(config)` (Cancel discards). Save validates
  **inline** via `error_var` — never `show_error_modal`, which calls `sys.exit` — then
  `save_config` → `model.replace_config_fields(config, working)` → `on_saved()`.
- `ttk.Treeview(show="tree")` stands in for `Listbox`. **Inserting a duplicate `iid`
  raises `TclError`**, and folder lists can contain duplicates, so
  `_build_folder_list()` uses positional iids (`str(index)`) regenerated on each refresh.
- Keybindings tab: "Change..." opens a blocking key-capture modal (`grab_set()` +
  `bind("<Key>")` + `wait_window()`), rejecting bare modifier keysyms and keys already
  bound to another action.
- General tab: `language_var` stores the display label from `LANGUAGE_LABELS` and is
  reverse-looked-up on save; `theme_var` stores raw `auto`/`light`/`dark`.
- The Options window's starting size must fit the General tab or Save/Cancel get
  clipped (shipped once). `_grow_to_fit_content()` handles growth; verify with
  `winfo_reqheight()` after `update_idletasks()` in a headless script when adding rows.

### `theme.py`
`apply_theme(tk, theme="auto")` wraps `sv_ttk.set_theme(resolved, root=tk)`;
`"light"`/`"dark"` are used as-is, anything else uses `darkdetect`. Themes are
per-root: call it once per `Tk()` with `ttk` widgets (`main.py`, `error_modal.py`).
Safe to re-call on the same root, which is how Options applies a theme live.

### `i18n.py` / `locales/`
- `translate(key, language="en", **kwargs)`: the key is the English text itself, so a
  missing translation degrades to English. Named `translate`, not `_`, because `_` is
  used as a throwaway variable in this codebase.
- `language` is passed explicitly (from `Config.language`) — a pure function, no global
  state. Catalogs are plain dicts (`locales/ja.py`), bundled by PyInstaller like any
  module.
- **No translatable text in module-level constants** — call `translate()` at widget
  creation time (`start_session()`, `draw_menu()`), which rebuilds on every save, so
  a language change applies immediately. Icon glyphs (☰, ⏪, ⏩) stay constants.
- Deliberately untranslated: `f"Croquis: {name}"` titles, the progress counter,
  `error_modal.py`, raw exception text (the surrounding `error_var` text *is*
  translated), and `LANGUAGE_LABELS` (each language named in its own script).

## Conventions and gotchas

- **Imports:** files use `from tkinter import *` / `from croquis.x import *`; match
  that style. **Exceptions:** `config_editor.py` and `error_modal.py` import explicit
  names, so a typo'd unqualified `Button(...)` raises `NameError` instead of silently
  creating an unthemed classic widget. Don't "fix" either way.
- **Geometry managers:** one parent can't mix `grid` and `pack`, and inside a
  `canvas.create_window(...)` widget Tk *silently ignores* the conflict instead of
  raising, so hiding just doesn't happen. Use `grid_remove()` / `grid()`, or reuse
  one widget set and update its text instead of toggling visibility.

## Testing

`croquis/tests/` covers pure logic only (`test_util`, `test_model`, `test_monochrome`,
`test_i18n`). `test_i18n.py` checks that `{placeholder}` names in each `ja` value
match its English key.

To verify Tk behavior, build the real `Tk()` / `Canvas` / app objects in a throwaway
script — no `mainloop()`, call `tk.update()` and inspect `winfo_ismapped()`,
`.cget(...)`, `.invoke()`. `start_session()` doesn't return the `SessionApp`; a
capturing subclass plus a temporary module-attribute monkeypatch gets at it.
