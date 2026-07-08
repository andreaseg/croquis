import copy
import re
from typing import Callable
from tkinter import Tk, Toplevel, StringVar, BooleanVar, END, LEFT, RIGHT, TOP, BOTTOM, X, Y, BOTH, W
from tkinter import simpledialog, messagebox, filedialog, ttk

from croquis.model import *
from croquis.util import parse_timer, shorten_to_location, resolve_image_path, normalize_path
from croquis.i18n import translate
from croquis.watermark import build_watermark_appliers
from croquis.watermark_cache import default_cache_dir, clear_cache_for_directories

# Starting sizes only - _grow_to_fit_content() grows the window to whatever
# the fully-built content actually needs (varies with the active language),
# so these don't need to be re-tuned by hand every time a row gets added.
OPTIONS_WINDOW_SIZE = "640x560"
IMAGESET_WINDOW_SIZE = "780x520"
ERROR_TEXT_COLOR = "#CC3333"

# Language picker labels name each language in its own script, regardless of
# the currently active UI language - not itself translated via translate().
LANGUAGE_LABELS = {"en": "English", "ja": "日本語"}

# Watermark corner picker: unlike LANGUAGE_LABELS, these are ordinary UI text
# (not language names written in their own script), so they go through
# translate() like every other label in this file - only the *English* keys
# here are canonical/stored on the model, same reverse-lookup pattern as
# language_var below.
WATERMARK_CORNERS = ["bottom-right", "bottom-left", "top-right", "top-left"]
WATERMARK_CORNER_LABEL_TEXT = {
    "bottom-right": "Bottom-right",
    "bottom-left": "Bottom-left",
    "top-right": "Top-right",
    "top-left": "Top-left",
}


def _build_tree_crud(
    parent: ttk.Frame,
    on_select: Callable[[str | None], None],
    on_add: Callable[[], None],
    on_remove: Callable[[str], None],
    on_rename: Callable[[str], None],
    language: str = "en",
) -> ttk.Treeview:
    frame = ttk.Frame(parent)
    frame.pack(side=LEFT, fill=Y, padx=8, pady=8)

    tree = ttk.Treeview(frame, show="tree", selectmode="browse", height=14)
    tree.column("#0", width=180)
    tree.pack(side=TOP, fill=Y)

    def selected_name() -> str | None:
        selection = tree.selection()
        return selection[0] if selection else None

    tree.bind("<<TreeviewSelect>>", lambda e: on_select(selected_name()))

    def do_rename():
        name = selected_name()
        if name:
            on_rename(name)

    def do_remove():
        name = selected_name()
        if name:
            on_remove(name)

    button_frame = ttk.Frame(frame)
    button_frame.pack(side=TOP, fill=X, pady=4)
    ttk.Button(button_frame, text=translate("Add", language), command=on_add).pack(
        side=LEFT, padx=2
    )
    ttk.Button(
        button_frame, text=translate("Rename", language), command=do_rename
    ).pack(side=LEFT, padx=2)
    ttk.Button(
        button_frame, text=translate("Remove", language), command=do_remove
    ).pack(side=LEFT, padx=2)

    return tree


def _build_folder_list(
    parent: ttk.Frame,
    paths: list[str],
    shorten: Callable[[str], str] = lambda p: p,
    language: str = "en",
) -> tuple[ttk.Treeview, Callable[[], None]]:
    tree = ttk.Treeview(parent, show="tree", selectmode="browse", height=10)
    tree.column("#0", width=480)
    tree.pack(anchor=W)

    def refresh():
        tree.delete(*tree.get_children())
        for idx, path in enumerate(paths):
            tree.insert("", "end", iid=str(idx), text=path)

    def on_add_folder():
        picked = filedialog.askdirectory(parent=parent)
        if picked:
            paths.append(shorten(picked))
            refresh()

    def on_remove_folder():
        selection = tree.selection()
        if selection:
            del paths[int(selection[0])]
            refresh()

    button_frame = ttk.Frame(parent)
    button_frame.pack(anchor=W, pady=4)
    ttk.Button(
        button_frame, text=translate("Add folder...", language), command=on_add_folder
    ).pack(side=LEFT, padx=2)
    ttk.Button(
        button_frame,
        text=translate("Remove selected", language),
        command=on_remove_folder,
    ).pack(side=LEFT, padx=2)

    return tree, refresh


def _refresh_tree(tree: ttk.Treeview, names: list[str], select: str | None = None):
    tree.delete(*tree.get_children())
    for name in names:
        tree.insert("", "end", iid=name, text=name)
    if select is not None and select in names:
        tree.selection_set(select)
        tree.see(select)


def _parse_percent_or_default(text: str, default: float) -> float:
    """Parses a whole-number percent string (e.g. "30") into a 0-1 fraction,
    falling back to `default` on invalid/out-of-range input. A blank string is
    valid (not a fallback case) and means "whole image" (1.0) - the watermark
    search box is optional. Used for live updates as the user types; on_save()
    uses _parse_percent_strict() to show an inline error instead of silently
    falling back."""
    if not text.strip():
        return 1.0
    try:
        value = float(text)
    except ValueError:
        return default
    if not (0 < value <= 100):
        return default
    return value / 100


def _parse_percent_strict(text: str) -> float | None:
    if not text.strip():
        return 1.0
    try:
        value = float(text)
    except ValueError:
        return None
    if not (0 < value <= 100):
        return None
    return value / 100


def _parse_nonneg_int_or_default(text: str, default: int) -> int:
    try:
        value = int(text.strip())
    except ValueError:
        return default
    if value < 0:
        return default
    return value


def _parse_nonneg_int_strict(text: str) -> int | None:
    try:
        value = int(text.strip())
    except ValueError:
        return None
    if value < 0:
        return None
    return value


def _bucket_label(bucket_key: str) -> str:
    try:
        aspect = float(bucket_key)
    except ValueError:
        return bucket_key
    if abs(aspect - 1.0) < 0.05:
        return "square"
    return "landscape" if aspect > 1.0 else "portrait"


def _format_watermark_warning(warning, image_locations: list[str], language: str) -> str:
    directory = shorten_to_location(warning.directory, image_locations)
    bucket = translate(_bucket_label(warning.bucket), language)
    if warning.kind == "low_confidence":
        return translate(
            "{directory} ({bucket}): no reliable watermark found - image shown unmodified.",
            language,
            directory=directory,
            bucket=bucket,
        )
    if warning.kind == "grow_width":
        return translate(
            "{directory} ({bucket}): watermark may extend past the box - try a larger width %.",
            language,
            directory=directory,
            bucket=bucket,
        )
    if warning.kind == "grow_height":
        return translate(
            "{directory} ({bucket}): watermark may extend past the box - try a larger height %.",
            language,
            directory=directory,
            bucket=bucket,
        )
    return f"{directory} ({bucket}): {warning.kind}"


def _prompt_unique_name(
    parent: Toplevel,
    title: str,
    prompt: str,
    existing,
    language: str = "en",
    initialvalue: str = "",
) -> str | None:
    name = simpledialog.askstring(title, prompt, initialvalue=initialvalue, parent=parent)
    if not name:
        return None
    if name in existing:
        messagebox.showerror(
            title, translate("'{name}' already exists.", language, name=name), parent=parent
        )
        return None
    return name


_MODIFIER_ONLY_KEYSYMS = {
    "Shift_L",
    "Shift_R",
    "Control_L",
    "Control_R",
    "Alt_L",
    "Alt_R",
    "Caps_Lock",
    "Num_Lock",
    "Super_L",
    "Super_R",
}


def _prompt_for_key(parent: Toplevel, language: str = "en") -> str | None:
    dialog = Toplevel(parent)
    dialog.title(translate("Press a key", language))
    dialog.geometry("280x100")
    dialog.transient(parent)
    dialog.grab_set()
    ttk.Label(dialog, text=translate("Press any key...", language), padding=20).pack(
        expand=True
    )

    captured: list[str] = []

    def on_key(event):
        if event.keysym in _MODIFIER_ONLY_KEYSYMS:
            return
        captured.append(event.keysym)
        dialog.destroy()

    dialog.bind("<Key>", on_key)
    dialog.focus_set()
    dialog.wait_window()
    return captured[0] if captured else None


def _build_error_label(window: Toplevel, error_var: StringVar) -> ttk.Label:
    style = ttk.Style()
    style.configure("Error.TLabel", foreground=ERROR_TEXT_COLOR)
    label = ttk.Label(window, textvariable=error_var, style="Error.TLabel")
    label.pack(side=TOP, fill=X, padx=8)
    return label


def _grow_to_fit_content(window: Toplevel):
    # The initial OPTIONS_WINDOW_SIZE/IMAGESET_WINDOW_SIZE geometry is only a
    # starting point - actual required height varies with the active
    # language (translated labels can be longer/shorter than English) and
    # tends to drift as rows get added, so grow (never shrink) to whatever
    # the fully-built content actually needs rather than hardcoding a pixel
    # constant that has to be manually re-tuned every time.
    window.update_idletasks()
    required_height = window.winfo_reqheight()
    if required_height > window.winfo_height():
        window.geometry(f"{window.winfo_width()}x{required_height}")


def open_options_editor(
    tk: Tk, config: Config, config_path: str, on_saved: Callable[[], None]
):
    working = copy.deepcopy(config)
    language = working.language

    window = Toplevel(tk)
    window.title(translate("Options", language))
    window.geometry(OPTIONS_WINDOW_SIZE)
    window.transient(tk)
    window.grab_set()

    notebook = ttk.Notebook(window)
    notebook.pack(side=TOP, fill=BOTH, expand=True)

    general_tab = ttk.Frame(notebook)
    keybindings_tab = ttk.Frame(notebook)
    notebook.add(general_tab, text=translate("General", language))
    notebook.add(keybindings_tab, text=translate("Keybindings", language))

    dims_frame = ttk.Frame(general_tab)
    dims_frame.pack(side=TOP, fill=X, padx=8, pady=8)
    ttk.Label(
        dims_frame, text=translate("Window size (WIDTHxHEIGHT):", language)
    ).pack(side=LEFT)
    dimensions_var = StringVar(value=working.dimensions)
    ttk.Entry(dims_frame, textvariable=dimensions_var, width=16).pack(
        side=LEFT, padx=8
    )

    zen_mode_var = BooleanVar(value=working.zen_mode)
    ttk.Checkbutton(
        general_tab,
        text=translate("Zen mode (hide session UI until needed)", language),
        variable=zen_mode_var,
    ).pack(side=TOP, anchor=W, padx=8, pady=(0, 8))

    monochrome_default_var = BooleanVar(value=working.monochrome_default)
    ttk.Checkbutton(
        general_tab,
        text=translate("Monochrome by default", language),
        variable=monochrome_default_var,
    ).pack(side=TOP, anchor=W, padx=8, pady=(0, 8))

    theme_frame = ttk.Frame(general_tab)
    theme_frame.pack(side=TOP, fill=X, padx=8, pady=(0, 8))
    ttk.Label(theme_frame, text=translate("Theme:", language)).pack(side=LEFT)
    theme_var = StringVar(value=working.theme)
    ttk.OptionMenu(
        theme_frame, theme_var, working.theme, "auto", "light", "dark"
    ).pack(side=LEFT, padx=8)

    language_frame = ttk.Frame(general_tab)
    language_frame.pack(side=TOP, fill=X, padx=8, pady=(0, 8))
    ttk.Label(language_frame, text=translate("Language:", language)).pack(side=LEFT)
    language_var = StringVar(
        value=LANGUAGE_LABELS.get(working.language, LANGUAGE_LABELS["en"])
    )
    ttk.OptionMenu(
        language_frame,
        language_var,
        language_var.get(),
        *LANGUAGE_LABELS.values(),
    ).pack(side=LEFT, padx=8)

    body = ttk.Frame(general_tab)
    body.pack(side=TOP, fill=BOTH, expand=True)

    selected_mode: list[str | None] = [None]

    def commit_form():
        name = selected_mode[0]
        if name is None or name not in working.mode:
            return
        mode = working.mode[name]
        mode.manual = manual_var.get()
        mode.timers = timers_var.get()
        mode.manual_limit = _parse_nonneg_int_or_default(limit_var.get(), mode.manual_limit)

    def on_select_mode(name: str | None):
        commit_form()
        selected_mode[0] = name
        if name is None:
            manual_var.set(False)
            timers_var.set("")
            limit_var.set("0")
            return
        mode = working.mode[name]
        manual_var.set(mode.manual)
        timers_var.set(mode.timers)
        limit_var.set(str(mode.manual_limit))

    def on_add_mode():
        name = _prompt_unique_name(
            window,
            translate("Add mode", language),
            translate("Mode name:", language),
            working.mode,
            language=language,
        )
        if not name:
            return
        working.mode[name] = Mode(timers="1m", default=False, manual=False)
        refresh_modes(select=name)
        on_select_mode(name)
        refresh_default_menu()

    def on_remove_mode(name: str):
        if not messagebox.askyesno(
            translate("Remove mode", language),
            translate("Remove mode '{name}'?", language, name=name),
            parent=window,
        ):
            return
        del working.mode[name]
        if default_var.get() == name:
            default_var.set("")
        refresh_modes()
        on_select_mode(None)
        refresh_default_menu()

    def on_rename_mode(name: str):
        new_name = _prompt_unique_name(
            window,
            translate("Rename mode", language),
            translate("New name:", language),
            working.mode,
            language=language,
            initialvalue=name,
        )
        if not new_name:
            return
        working.mode[new_name] = working.mode.pop(name)
        if default_var.get() == name:
            default_var.set(new_name)
        refresh_modes(select=new_name)
        on_select_mode(new_name)
        refresh_default_menu()

    mode_tree = _build_tree_crud(
        body, on_select_mode, on_add_mode, on_remove_mode, on_rename_mode, language
    )

    def refresh_modes(select: str | None = None):
        _refresh_tree(mode_tree, list(working.mode.keys()), select)

    form_frame = ttk.Frame(body)
    form_frame.pack(side=LEFT, fill=BOTH, expand=True, padx=8, pady=8)

    manual_var = BooleanVar(value=False)
    ttk.Checkbutton(
        form_frame,
        text=translate("Manual (click to advance)", language),
        variable=manual_var,
    ).pack(anchor=W)

    ttk.Label(
        form_frame, text=translate("Timers (e.g. '3*30s 2m 5m'):", language)
    ).pack(anchor=W, pady=(8, 0))
    timers_var = StringVar(value="")
    ttk.Entry(form_frame, textvariable=timers_var, width=40).pack(anchor=W)

    ttk.Label(
        form_frame, text=translate("Limit (manual mode, 0 = unlimited):", language)
    ).pack(anchor=W, pady=(8, 0))
    limit_var = StringVar(value="0")
    ttk.Entry(form_frame, textvariable=limit_var, width=8).pack(anchor=W)

    ttk.Label(form_frame, text=translate("Default mode:", language)).pack(
        anchor=W, pady=(16, 0)
    )
    default_var = StringVar(
        value=next((n for n, m in working.mode.items() if m.default), "")
    )
    default_menu_container = ttk.Frame(form_frame)
    default_menu_container.pack(anchor=W)

    def refresh_default_menu():
        for child in default_menu_container.winfo_children():
            child.destroy()
        names = list(working.mode.keys())
        if not names:
            ttk.Label(
                default_menu_container, text=translate("(no modes)", language)
            ).pack()
            return
        if default_var.get() not in names:
            default_var.set(names[0])
        ttk.OptionMenu(
            default_menu_container, default_var, default_var.get(), *names
        ).pack()

    # --- Keybindings tab ---

    KEYBINDING_ACTION_LABELS = {
        "menu": translate("Open menu / pause", language),
        "prev": translate("Previous image (manual mode)", language),
        "next": translate("Next image (manual mode)", language),
    }

    error_var = StringVar(value="")

    keybinding_value_labels: dict[str, ttk.Label] = {}

    def refresh_keybinding_labels():
        for action, label in keybinding_value_labels.items():
            label.config(text=working.keybindings[action])

    def on_change_key(action: str):
        new_key = _prompt_for_key(window, language)
        if not new_key:
            return
        conflicting = next(
            (
                other
                for other, key in working.keybindings.items()
                if key == new_key and other != action
            ),
            None,
        )
        if conflicting:
            error_var.set(
                translate(
                    "'{new_key}' is already bound to '{label}'.",
                    language,
                    new_key=new_key,
                    label=KEYBINDING_ACTION_LABELS[conflicting],
                )
            )
            return
        working.keybindings[action] = new_key
        refresh_keybinding_labels()

    ttk.Label(
        keybindings_tab,
        text=translate("Click Change..., then press the new key.", language),
        padding=(8, 8, 8, 0),
    ).grid(row=0, column=0, columnspan=3, sticky=W)

    for row, action in enumerate(("menu", "prev", "next"), start=1):
        ttk.Label(keybindings_tab, text=KEYBINDING_ACTION_LABELS[action]).grid(
            row=row, column=0, sticky=W, padx=8, pady=4
        )
        value_label = ttk.Label(keybindings_tab, text=working.keybindings[action])
        value_label.grid(row=row, column=1, sticky=W, padx=8)
        keybinding_value_labels[action] = value_label
        ttk.Button(
            keybindings_tab,
            text=translate("Change...", language),
            command=lambda a=action: on_change_key(a),
        ).grid(row=row, column=2, sticky=W, padx=8)

    _build_error_label(window, error_var)

    def on_save():
        if _parse_nonneg_int_strict(limit_var.get()) is None:
            error_var.set(
                translate("Limit must be a whole number of images (0 or more).", language)
            )
            return

        commit_form()

        if not re.match(r"^\d+x\d+$", dimensions_var.get().strip()):
            error_var.set(
                translate("Window size must look like e.g. 1920x1200", language)
            )
            return

        for name, mode in working.mode.items():
            if not mode.manual:
                try:
                    parse_timer(mode.timers)
                except Exception as e:
                    error_var.set(
                        translate("Mode '{name}': {error}", language, name=name, error=e)
                    )
                    return

        for name, mode in working.mode.items():
            mode.default = name == default_var.get()

        working.dimensions = dimensions_var.get().strip()
        working.zen_mode = zen_mode_var.get()
        working.monochrome_default = monochrome_default_var.get()
        working.theme = theme_var.get()
        working.language = next(
            code
            for code, label in LANGUAGE_LABELS.items()
            if label == language_var.get()
        )

        save_config(working, config_path)
        replace_config_fields(config, working)
        window.destroy()
        on_saved()

    button_frame = ttk.Frame(window)
    button_frame.pack(side=BOTTOM, fill=X, padx=8, pady=8)
    ttk.Button(
        button_frame, text=translate("Cancel", language), command=window.destroy
    ).pack(side=RIGHT, padx=4)
    ttk.Button(button_frame, text=translate("Save", language), command=on_save).pack(
        side=RIGHT, padx=4
    )

    refresh_modes()
    refresh_default_menu()
    if working.mode:
        first = next(iter(working.mode.keys()))
        on_select_mode(first)
        mode_tree.selection_set(first)

    _grow_to_fit_content(window)


def open_imageset_editor(
    tk: Tk, config: Config, config_path: str, on_saved: Callable[[], None]
):
    working = copy.deepcopy(config)
    language = working.language

    window = Toplevel(tk)
    window.title(translate("Configure Images", language))
    window.geometry(IMAGESET_WINDOW_SIZE)
    window.transient(tk)
    window.grab_set()

    notebook = ttk.Notebook(window)
    notebook.pack(side=TOP, fill=BOTH, expand=True)

    imageset_tab = ttk.Frame(notebook)
    category_tab = ttk.Frame(notebook)
    location_tab = ttk.Frame(notebook)
    notebook.add(imageset_tab, text=translate("Imagesets", language))
    notebook.add(category_tab, text=translate("Categories", language))
    notebook.add(location_tab, text=translate("Image Locations", language))

    # --- Imagesets tab ---

    selected_imageset: list[str | None] = [None]
    imageset_paths: list[str] = []

    def commit_imageset_form():
        name = selected_imageset[0]
        if name is None or name not in working.imageset:
            return
        imageset = working.imageset[name]
        imageset.tags = [
            tag.strip() for tag in imageset_tags_var.get().split(",") if tag.strip()
        ]
        imageset.paths = list(imageset_paths)
        imageset.hide_watermark = watermark_var.get()
        imageset.watermark_width_percent = _parse_percent_or_default(
            watermark_width_var.get(), imageset.watermark_width_percent
        )
        imageset.watermark_height_percent = _parse_percent_or_default(
            watermark_height_var.get(), imageset.watermark_height_percent
        )
        imageset.watermark_corner = next(
            (
                corner
                for corner in WATERMARK_CORNERS
                if translate(WATERMARK_CORNER_LABEL_TEXT[corner], language) == watermark_corner_var.get()
            ),
            "bottom-right",
        )
        imageset.watermark_mode = watermark_mode_var.get() if watermark_mode_var.get() in ("mask", "crop") else "mask"
        imageset.watermark_crop_width_px = _parse_nonneg_int_or_default(
            watermark_crop_width_var.get(), imageset.watermark_crop_width_px
        )
        imageset.watermark_crop_height_px = _parse_nonneg_int_or_default(
            watermark_crop_height_var.get(), imageset.watermark_crop_height_px
        )

    def on_select_imageset(name: str | None):
        commit_imageset_form()
        selected_imageset[0] = name
        imageset_paths.clear()
        if name is None:
            imageset_tags_var.set("")
            watermark_var.set(False)
            watermark_width_var.set("")
            watermark_height_var.set("")
            watermark_corner_var.set(translate(WATERMARK_CORNER_LABEL_TEXT["bottom-right"], language))
            watermark_mode_var.set("mask")
            watermark_crop_width_var.set("0")
            watermark_crop_height_var.set("0")
            watermark_status_var.set("")
            refresh_paths_tree()
            return
        imageset = working.imageset[name]
        imageset_tags_var.set(", ".join(imageset.tags))
        imageset_paths.extend(imageset.paths)
        watermark_var.set(imageset.hide_watermark)
        # Blank means "whole image" (the 1.0 default) - only show a number
        # once the box has actually been narrowed.
        watermark_width_var.set(
            "" if imageset.watermark_width_percent >= 1.0 else str(round(imageset.watermark_width_percent * 100))
        )
        watermark_height_var.set(
            "" if imageset.watermark_height_percent >= 1.0 else str(round(imageset.watermark_height_percent * 100))
        )
        corner = imageset.watermark_corner if imageset.watermark_corner in WATERMARK_CORNERS else "bottom-right"
        watermark_corner_var.set(translate(WATERMARK_CORNER_LABEL_TEXT[corner], language))
        watermark_mode_var.set(imageset.watermark_mode if imageset.watermark_mode in ("mask", "crop") else "mask")
        watermark_crop_width_var.set(str(imageset.watermark_crop_width_px))
        watermark_crop_height_var.set(str(imageset.watermark_crop_height_px))
        watermark_status_var.set("")
        refresh_paths_tree()

    def on_add_imageset():
        name = _prompt_unique_name(
            window,
            translate("Add imageset", language),
            translate("Imageset name:", language),
            working.imageset,
            language=language,
        )
        if not name:
            return
        working.imageset[name] = ImageSet(tags=[], paths=[])
        refresh_imagesets(select=name)
        on_select_imageset(name)

    def on_remove_imageset(name: str):
        if not messagebox.askyesno(
            translate("Remove imageset", language),
            translate("Remove imageset '{name}'?", language, name=name),
            parent=window,
        ):
            return
        del working.imageset[name]
        refresh_imagesets()
        on_select_imageset(None)

    def on_rename_imageset(name: str):
        new_name = _prompt_unique_name(
            window,
            translate("Rename imageset", language),
            translate("New name:", language),
            working.imageset,
            language=language,
            initialvalue=name,
        )
        if not new_name:
            return
        working.imageset[new_name] = working.imageset.pop(name)
        refresh_imagesets(select=new_name)
        on_select_imageset(new_name)

    imageset_tree = _build_tree_crud(
        imageset_tab,
        on_select_imageset,
        on_add_imageset,
        on_remove_imageset,
        on_rename_imageset,
        language,
    )

    def refresh_imagesets(select: str | None = None):
        _refresh_tree(imageset_tree, list(working.imageset.keys()), select)

    imageset_form = ttk.Frame(imageset_tab)
    imageset_form.pack(side=LEFT, fill=BOTH, expand=True, padx=8, pady=8)

    ttk.Label(imageset_form, text=translate("Tags (comma-separated):", language)).pack(
        anchor=W
    )
    imageset_tags_var = StringVar(value="")
    ttk.Entry(imageset_form, textvariable=imageset_tags_var, width=44).pack(anchor=W)

    ttk.Label(imageset_form, text=translate("Folders:", language)).pack(
        anchor=W, pady=(8, 0)
    )
    imageset_paths_tree, refresh_paths_tree = _build_folder_list(
        imageset_form,
        imageset_paths,
        shorten=lambda p: shorten_to_location(p, working.image_locations),
        language=language,
    )

    watermark_var = BooleanVar(value=False)
    ttk.Checkbutton(
        imageset_form,
        text=translate("Hide watermark corner", language),
        variable=watermark_var,
    ).pack(anchor=W, pady=(8, 0))

    watermark_size_frame = ttk.Frame(imageset_form)
    watermark_size_frame.pack(anchor=W)
    ttk.Label(
        watermark_size_frame, text=translate("Watermark width % (blank = whole image):", language)
    ).pack(side=LEFT)
    watermark_width_var = StringVar(value="")
    ttk.Entry(watermark_size_frame, textvariable=watermark_width_var, width=5).pack(
        side=LEFT, padx=(4, 12)
    )
    ttk.Label(
        watermark_size_frame, text=translate("Watermark height % (blank = whole image):", language)
    ).pack(side=LEFT)
    watermark_height_var = StringVar(value="")
    ttk.Entry(watermark_size_frame, textvariable=watermark_height_var, width=5).pack(
        side=LEFT, padx=(4, 0)
    )

    watermark_corner_frame = ttk.Frame(imageset_form)
    watermark_corner_frame.pack(anchor=W, pady=(4, 0))
    ttk.Label(watermark_corner_frame, text=translate("Watermark corner:", language)).pack(side=LEFT)
    watermark_corner_var = StringVar(value=translate(WATERMARK_CORNER_LABEL_TEXT["bottom-right"], language))
    ttk.OptionMenu(
        watermark_corner_frame,
        watermark_corner_var,
        watermark_corner_var.get(),
        *[translate(WATERMARK_CORNER_LABEL_TEXT[corner], language) for corner in WATERMARK_CORNERS],
    ).pack(side=LEFT, padx=8)

    # "Crop it off" is a manual fallback for imagesets where detection can
    # never be confident (e.g. a studio backdrop that's statistically
    # indistinguishable from the watermark everywhere nearby, not just at its
    # edges) - a guaranteed-clean fixed pixel crop instead of a guess. Uses
    # value="mask"/"crop" directly on the Radiobuttons (not a translated-label
    # reverse lookup like the corner OptionMenu needs) since a Radiobutton's
    # displayed text and its stored value are already independent.
    watermark_mode_var = StringVar(value="mask")
    watermark_mode_frame = ttk.Frame(imageset_form)
    watermark_mode_frame.pack(anchor=W, pady=(4, 0))
    ttk.Radiobutton(
        watermark_mode_frame,
        text=translate("Detect & remove (statistical)", language),
        variable=watermark_mode_var,
        value="mask",
    ).pack(side=LEFT, padx=(0, 8))
    ttk.Radiobutton(
        watermark_mode_frame,
        text=translate("Crop it off", language),
        variable=watermark_mode_var,
        value="crop",
    ).pack(side=LEFT)

    watermark_crop_frame = ttk.Frame(imageset_form)
    watermark_crop_frame.pack(anchor=W, pady=(4, 0))
    ttk.Label(watermark_crop_frame, text=translate("Crop width (px):", language)).pack(side=LEFT)
    watermark_crop_width_var = StringVar(value="0")
    ttk.Entry(watermark_crop_frame, textvariable=watermark_crop_width_var, width=6).pack(
        side=LEFT, padx=(4, 12)
    )
    ttk.Label(watermark_crop_frame, text=translate("Crop height (px):", language)).pack(side=LEFT)
    watermark_crop_height_var = StringVar(value="0")
    ttk.Entry(watermark_crop_frame, textvariable=watermark_crop_height_var, width=6).pack(
        side=LEFT, padx=(4, 0)
    )

    watermark_status_var = StringVar(value="")

    def on_build_watermark_mask():
        name = selected_imageset[0]
        if name is None:
            return
        commit_imageset_form()
        imageset = working.imageset[name]
        if not imageset.hide_watermark:
            watermark_status_var.set(translate("Enable 'Hide watermark corner' first.", language))
            return
        if imageset.watermark_mode == "crop":
            watermark_status_var.set(
                translate("Crop mode always applies - there's nothing to detect.", language)
            )
            return
        _, warnings = build_watermark_appliers(
            [imageset], working.image_locations, default_cache_dir(config_path)
        )
        if not warnings:
            watermark_status_var.set(
                translate("Mask built for all {count} folder(s), no issues found.", language, count=len(imageset.paths))
            )
        else:
            watermark_status_var.set(
                "\n".join(_format_watermark_warning(w, working.image_locations, language) for w in warnings)
            )

    def on_clear_watermark_cache():
        name = selected_imageset[0]
        if name is None:
            return
        commit_imageset_form()
        imageset = working.imageset[name]
        search_locations = [".", *working.image_locations]
        directories = [
            normalize_path(resolve_image_path(path, search_locations)) for path in imageset.paths
        ]
        clear_cache_for_directories(directories, default_cache_dir(config_path))
        watermark_status_var.set(translate("Watermark cache cleared.", language))

    watermark_button_frame = ttk.Frame(imageset_form)
    watermark_button_frame.pack(anchor=W, pady=(8, 0))
    ttk.Button(
        watermark_button_frame,
        text=translate("Build & Check Watermark Mask", language),
        command=on_build_watermark_mask,
    ).pack(side=LEFT, padx=(0, 4))
    ttk.Button(
        watermark_button_frame,
        text=translate("Clear watermark cache", language),
        command=on_clear_watermark_cache,
    ).pack(side=LEFT, padx=4)

    ttk.Label(
        imageset_form, textvariable=watermark_status_var, wraplength=440, justify=LEFT
    ).pack(anchor=W, pady=(4, 0))

    # --- Categories tab ---

    selected_category: list[str | None] = [None]

    def commit_category_form():
        name = selected_category[0]
        if name is None or name not in working.category:
            return
        working.category[name].tags = [
            tag.strip() for tag in category_tags_var.get().split(",") if tag.strip()
        ]

    def on_select_category(name: str | None):
        commit_category_form()
        selected_category[0] = name
        if name is None:
            category_tags_var.set("")
            return
        category_tags_var.set(", ".join(working.category[name].tags))

    def on_add_category():
        name = _prompt_unique_name(
            window,
            translate("Add category", language),
            translate("Category name:", language),
            working.category,
            language=language,
        )
        if not name:
            return
        working.category[name] = Category(tags=[])
        refresh_categories(select=name)
        on_select_category(name)

    def on_remove_category(name: str):
        if not messagebox.askyesno(
            translate("Remove category", language),
            translate("Remove category '{name}'?", language, name=name),
            parent=window,
        ):
            return
        del working.category[name]
        refresh_categories()
        on_select_category(None)

    def on_rename_category(name: str):
        new_name = _prompt_unique_name(
            window,
            translate("Rename category", language),
            translate("New name:", language),
            working.category,
            language=language,
            initialvalue=name,
        )
        if not new_name:
            return
        working.category[new_name] = working.category.pop(name)
        refresh_categories(select=new_name)
        on_select_category(new_name)

    category_tree = _build_tree_crud(
        category_tab,
        on_select_category,
        on_add_category,
        on_remove_category,
        on_rename_category,
        language,
    )

    def refresh_categories(select: str | None = None):
        _refresh_tree(category_tree, list(working.category.keys()), select)

    category_form = ttk.Frame(category_tab)
    category_form.pack(side=LEFT, fill=BOTH, expand=True, padx=8, pady=8)

    ttk.Label(category_form, text=translate("Tags (comma-separated):", language)).pack(
        anchor=W
    )
    category_tags_var = StringVar(value="")
    ttk.Entry(category_form, textvariable=category_tags_var, width=44).pack(anchor=W)

    # --- Image Locations tab ---

    ttk.Label(
        location_tab,
        text=translate(
            "Folders to search for imageset paths, in addition to the app's own directory:",
            language,
        ),
        padding=(8, 8, 8, 0),
    ).pack(anchor=W)
    location_form = ttk.Frame(location_tab)
    location_form.pack(side=LEFT, fill=BOTH, expand=True, padx=8, pady=8)
    location_tree, refresh_locations = _build_folder_list(
        location_form, working.image_locations, language=language
    )
    refresh_locations()

    error_var = StringVar(value="")
    _build_error_label(window, error_var)

    def on_save():
        if watermark_var.get():
            if watermark_mode_var.get() == "crop":
                if _parse_nonneg_int_strict(watermark_crop_width_var.get()) is None:
                    error_var.set(
                        translate("Crop width must be a whole number of pixels (0 or more).", language)
                    )
                    return
                if _parse_nonneg_int_strict(watermark_crop_height_var.get()) is None:
                    error_var.set(
                        translate("Crop height must be a whole number of pixels (0 or more).", language)
                    )
                    return
            else:
                if _parse_percent_strict(watermark_width_var.get()) is None:
                    error_var.set(
                        translate("Watermark width must be a number between 1 and 100.", language)
                    )
                    return
                if _parse_percent_strict(watermark_height_var.get()) is None:
                    error_var.set(
                        translate("Watermark height must be a number between 1 and 100.", language)
                    )
                    return

        commit_imageset_form()
        commit_category_form()

        save_config(working, config_path)
        replace_config_fields(config, working)
        window.destroy()
        on_saved()

    button_frame = ttk.Frame(window)
    button_frame.pack(side=BOTTOM, fill=X, padx=8, pady=8)
    ttk.Button(
        button_frame, text=translate("Cancel", language), command=window.destroy
    ).pack(side=RIGHT, padx=4)
    ttk.Button(button_frame, text=translate("Save", language), command=on_save).pack(
        side=RIGHT, padx=4
    )

    refresh_imagesets()
    refresh_categories()
    if working.imageset:
        first = next(iter(working.imageset.keys()))
        on_select_imageset(first)
        imageset_tree.selection_set(first)
    if working.category:
        first = next(iter(working.category.keys()))
        on_select_category(first)
        category_tree.selection_set(first)

    _grow_to_fit_content(window)
