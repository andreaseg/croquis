from tkinter import *
import sys
import os

from croquis.util import *
from croquis.constants import *
from croquis.session import start_session
from croquis.main_menu import start_main_menu, MenuSelection
from croquis.error_modal import show_error_modal
from croquis.model import *
from croquis.theme import apply_theme
from croquis.watermark import build_watermark_appliers
from croquis.watermark_cache import default_cache_dir

CONFIG_PATH = "config.toml"


def start():
    try:
        _start()
    except Exception as e:
        show_error_modal(e)

def _start():
    if not os.path.exists(CONFIG_PATH):
        print("No config.toml found, generating example configuration")
        with open(CONFIG_PATH, mode="w") as f:
            f.write(DEFAULT_CONFIG)

    config = load_config(CONFIG_PATH)

    print("Modes:")
    for mode_name, mode in config.mode.items():
        print(f" {mode_name}:")
        print(f"  - Default: {mode.default}")
        print(f"  - Timers: {mode.timers}")

    print("Imagests:")
    for session_name, session in config.imageset.items():
        print(f" {session_name}:")
        print(f"  - Tags: [{', '.join(session.tags)}]")
        print(f"  - Paths:")
        for path in session.paths:
            print(f"     - {path}")

    print("All tags:")
    for tag in config.tags():
        print(f"  - {tag}")

    if len(sys.argv) == 2:
        _, picked_session = sys.argv
        picked_mode = [
            mode_name for (mode_name, mode) in config.mode.items() if mode.default
        ][0]
        action = "session"
    elif len(sys.argv) == 3:
        _, picked_session, picked_mode = sys.argv
        action = "session"
    else:
        action = "main_menu"

    tk = Tk()
    apply_theme(tk, config.theme)
    tk.iconbitmap(resource_path("icon.ico"))
    tk.geometry(config.dimensions)

    width, height = [int(s) for s in config.dimensions.split("x")]

    canvas = Canvas(tk, width=width, height=height, background=BACKGROUND_COLOR)

    # Created once and reused across every "main_menu" re-entry via the
    # select_state closure below, so the user's picks survive leaving and
    # returning to the menu (session end, Options/Configure Images save) -
    # only the very first draw gets a random default, see MenuSelection.
    menu_selection = MenuSelection()

    def on_exclude_image(path: str):
        normalized = normalize_path(path)
        if normalized not in {normalize_path(p) for p in config.excluded_images}:
            config.excluded_images.append(normalized)
            save_config(config, CONFIG_PATH)

    def select_state(action: str):
        if action == "session":
            if picked_session in config.imageset:
                source_imagesets = [config.imageset[picked_session]]
                session = source_imagesets[0]
            elif picked_session in config.category:
                matches = imagesets_matching_category(
                    config.imageset, config.category[picked_session]
                )
                source_imagesets = list(matches.values())
                session = merge_imagesets(source_imagesets)
            else:
                raise Exception(
                    f"'{picked_session}' not configured, add [imageset.{picked_session}] or [category.{picked_session}] to config.toml"
                )

            mode = config.mode[picked_mode]
            paths = session.paths

            print(f"Session: {picked_session}")
            print(f"Mode: {picked_mode}")
            print(f"Timers: {mode.timers}")

            if not paths:
                raise Exception(
                    f"No paths specified, add paths to session in config.toml"
                )

            print("Picked from bundles:")
            for path in paths:
                print(f" - {path}")
            watermark_map, _warnings = build_watermark_appliers(
                source_imagesets, config.image_locations, default_cache_dir(CONFIG_PATH)
            )
            canvas.pack(fill="both", expand=True)
            start_session(
                tk,
                canvas,
                f"{picked_session} - {picked_mode}",
                session,
                mode,
                (width, height),
                select_state,
                config.image_locations,
                False,
                config.excluded_images,
                config.keybindings,
                on_exclude_image,
                config.zen_mode,
                config.language,
                watermark_map,
            )

        elif action == "main_menu":
            canvas.pack_forget()
            start_main_menu(
                tk,
                canvas,
                config,
                CONFIG_PATH,
                callback=select_state,
                selection=menu_selection,
            )

        else:
            raise Exception(f"Unknow action type '{action}'")

    select_state(action)

    tk.mainloop()


if __name__ == "__main__":
    start()
