# Japanese translations. Keys are the original English UI strings (see
# croquis/i18n.py) - AI-translated, not reviewed by a native speaker, so
# wording/tone in a few spots may be worth a second look later.
TRANSLATIONS: dict[str, str] = {
    # model.py - Mode.get_label()
    "Manual": "手動",
    "Click to go to next image": "クリックして次の画像へ",
    "Timed": "タイマー",
    # main_menu.py
    "Total: {total_time}": "合計: {total_time}",
    "Options...": "オプション...",
    "Configure Images...": "画像を設定...",
    "Image sets": "画像セット",
    "Mode": "モード",
    "Monochrome": "モノクロ",
    "Start Session": "セッション開始",
    # session.py
    "{n}s": "{n}秒",
    "(mirrored)": "（反転）",
    "[END OF SESSION]": "【セッション終了】",
    "Back to menu": "メニューに戻る",
    "[PAUSED]": "【ポーズ中】",
    "Resume": "再開",
    "Skip": "スキップ",
    "Skip / Exclude Image": "スキップ／画像を除外",
    "Extend Timer (+{n}s)": "タイマーを延長 (+{n}秒)",
    "Quit to Menu": "メニューへ戻る",
    # config_editor.py - shared helpers
    "Add": "追加",
    "Rename": "名前を変更",
    "Remove": "削除",
    "Add folder...": "フォルダを追加...",
    "Remove selected": "選択項目を削除",
    "'{name}' already exists.": "「{name}」は既に存在します。",
    "Press a key": "キーを押してください",
    "Press any key...": "任意のキーを押してください...",
    "Cancel": "キャンセル",
    "Save": "保存",
    "New name:": "新しい名前:",
    "Tags (comma-separated):": "タグ（カンマ区切り）:",
    # config_editor.py - Options editor
    "Options": "オプション",
    "General": "一般",
    "Keybindings": "キー割り当て",
    "Window size (WIDTHxHEIGHT):": "ウィンドウサイズ (幅x高さ):",
    "Zen mode (hide session UI until needed)": "禅モード（必要になるまでセッションUIを非表示）",
    "Monochrome by default": "デフォルトでモノクロ",
    "Theme:": "テーマ:",
    "Language:": "言語:",
    "Add mode": "モードを追加",
    "Mode name:": "モード名:",
    "Remove mode": "モードを削除",
    "Remove mode '{name}'?": "モード「{name}」を削除しますか？",
    "Rename mode": "モード名を変更",
    "Manual (click to advance)": "手動（クリックで進む）",
    "Timers (e.g. '3*30s 2m 5m'):": "タイマー（例: '3*30s 2m 5m'）:",
    "Limit (manual mode, 0 = unlimited):": "上限（手動モード、0で無制限）:",
    "Limit must be a whole number of images (0 or more).": (
        "上限は0以上の整数（画像数）で入力してください。"
    ),
    "Default mode:": "デフォルトモード:",
    "(no modes)": "（モードなし）",
    "Open menu / pause": "メニューを開く／ポーズ",
    "Previous image (manual mode)": "前の画像（手動モード）",
    "Next image (manual mode)": "次の画像（手動モード）",
    "'{new_key}' is already bound to '{label}'.": "「{new_key}」は既に「{label}」に割り当てられています。",
    "Click Change..., then press the new key.": "「変更...」をクリックしてから、新しいキーを押してください。",
    "Change...": "変更...",
    "Window size must look like e.g. 1920x1200": "ウィンドウサイズは例: 1920x1200 の形式で入力してください",
    "Mode '{name}': {error}": "モード「{name}」: {error}",
    # config_editor.py - Configure Images editor
    "Configure Images": "画像を設定",
    "Imagesets": "画像セット",
    "Categories": "カテゴリー",
    "Image Locations": "画像フォルダ",
    "Add imageset": "画像セットを追加",
    "Imageset name:": "画像セット名:",
    "Remove imageset": "画像セットを削除",
    "Remove imageset '{name}'?": "画像セット「{name}」を削除しますか？",
    "Rename imageset": "画像セット名を変更",
    "Folders:": "フォルダ:",
    "Hide watermark corner": "透かしの角を非表示にする",
    "Watermark width % (blank = whole image):": "透かしの幅 %（空欄で画像全体）:",
    "Watermark height % (blank = whole image):": "透かしの高さ %（空欄で画像全体）:",
    "Watermark width must be a number between 1 and 100.": (
        "透かしの幅は1から100までの数値を入力してください。"
    ),
    "Watermark height must be a number between 1 and 100.": (
        "透かしの高さは1から100までの数値を入力してください。"
    ),
    "Watermark corner:": "透かしの角:",
    "Bottom-right": "右下",
    "Bottom-left": "左下",
    "Top-right": "右上",
    "Top-left": "左上",
    "Build & Check Watermark Mask": "透かしマスクを作成・確認",
    "Clear watermark cache": "透かしキャッシュを削除",
    "Enable 'Hide watermark corner' first.": "先に「透かしの角を非表示にする」を有効にしてください。",
    "Mask built for all {count} folder(s), no issues found.": (
        "{count} 個のフォルダすべてでマスクを作成しました。問題は見つかりませんでした。"
    ),
    "Watermark cache cleared.": "透かしキャッシュを削除しました。",
    "{directory} ({bucket}): no reliable watermark found - image shown unmodified.": (
        "{directory}（{bucket}）: 信頼できる透かしが見つかりませんでした - 画像はそのまま表示されます。"
    ),
    "{directory} ({bucket}): watermark may extend past the box - try a larger width %.": (
        "{directory}（{bucket}）: 透かしが範囲外に広がっている可能性があります - 幅の%を大きくしてください。"
    ),
    "{directory} ({bucket}): watermark may extend past the box - try a larger height %.": (
        "{directory}（{bucket}）: 透かしが範囲外に広がっている可能性があります - 高さの%を大きくしてください。"
    ),
    "landscape": "横向き",
    "portrait": "縦向き",
    "square": "正方形",
    "Detect & remove (statistical)": "検出して除去（統計的）",
    "Crop it off": "切り取る",
    "Crop width (px):": "切り取る幅 (px):",
    "Crop height (px):": "切り取る高さ (px):",
    "Crop mode always applies - there's nothing to detect.": (
        "切り取りモードは常に適用されます - 検出は行われません。"
    ),
    "Crop width must be a whole number of pixels (0 or more).": (
        "切り取る幅は0以上の整数（ピクセル）で入力してください。"
    ),
    "Crop height must be a whole number of pixels (0 or more).": (
        "切り取る高さは0以上の整数（ピクセル）で入力してください。"
    ),
    "Add category": "カテゴリーを追加",
    "Category name:": "カテゴリー名:",
    "Remove category": "カテゴリーを削除",
    "Remove category '{name}'?": "カテゴリー「{name}」を削除しますか？",
    "Rename category": "カテゴリー名を変更",
    "Folders to search for imageset paths, in addition to the app's own directory:": (
        "画像セットのパスを検索するフォルダ（アプリ自身のフォルダに加えて）:"
    ),
}
