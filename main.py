import os
import re
import sys
import json
import tempfile

# The first thing this file does, so a build that never reaches its own window
# can still be told apart from a build that never started. Only a test run that
# named a log file writes it.
def _test_log_path() -> str:
    """Where a test run asked for its log, by argument or by environment."""
    for argument in sys.argv[1:]:
        if argument.startswith("--test-log="):
            return argument.split("=", 1)[1]
    return os.environ.get("IMAGETYPE_TEST_LOG", "")


_EARLY_LOG = _test_log_path()
if _EARLY_LOG:
    try:
        with open(_EARLY_LOG, "a", encoding="utf-8") as _handle:
            _handle.write("start: module imported\n")
    except OSError:
        pass
import shutil
import threading
from pathlib import Path
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFormLayout, QLabel,
    QPushButton, QPlainTextEdit, QComboBox, QFileDialog, QMessageBox, QCheckBox,
    QDialog, QVBoxLayout, QHBoxLayout, QMenu, QInputDialog, QSpinBox,
    QScrollArea, QSplitter, QFrame
)
from PySide6.QtGui import QPixmap, QImage, QKeyEvent, QGuiApplication, QDesktopServices, QAction, QActionGroup, QIcon
from PySide6.QtCore import Qt, QTimer, QUrl, QThread, Signal, QObject
from PIL import Image, ImageDraw, ImageFont
from PIL.ImageQt import ImageQt
from typing import Optional, Dict, Any, Tuple
import arabic_reshaper
from bidi.algorithm import get_display

import fonts
import glyphs
from version import APP_VERSION
GITHUB_VERSION_URL = "https://raw.githubusercontent.com/ahmedthebest31/ImageType/main/version.json"
GITHUB_RELEASES_URL = "https://github.com/ahmedthebest31/ImageType/releases"
GITHUB_URL = "https://github.com/ahmedthebest31/ImageType"
LINKEDIN_URL = "https://www.linkedin.com/in/ahmedthebest"

class PathProvider:
    """Where the program's own files are, and where the user's files go.

    Two places, and never a choice between them. Everything the program needs
    to run (languages, themes, fonts, the templates it ships with) travels
    inside the bundle, so it is found wherever the program is started from: a
    copied folder, a shortcut, a different drive. Everything the user makes
    (their templates, their settings) goes to one per-user folder that the
    program creates itself, so it survives an update and cannot be lost by
    moving the program.
    """

    @staticmethod
    def _is_frozen() -> bool:
        return getattr(sys, 'frozen', False)

    @classmethod
    def resources_dir(cls) -> Path:
        """The read-only files that ship with the program.

        PyInstaller unpacks them to a temporary folder and points _MEIPASS at
        it; from a checkout they are simply beside this file. Nothing here is
        ever written to.
        """
        bundled = getattr(sys, "_MEIPASS", None)
        if bundled:
            return Path(bundled)
        return Path(__file__).resolve().parent

    @classmethod
    def user_dir(cls) -> Path:
        """The one folder for the user's own templates and settings.

        The platform's per-user application folder, worked out from the
        environment rather than from Qt, because this is asked for before a
        QApplication exists: %APPDATA%\\ImageType on Windows,
        ~/Library/Application Support/ImageType on macOS, and the XDG data
        folder on Linux.
        """
        if sys.platform.startswith("win"):
            base = os.environ.get("APPDATA")
            if base:
                return Path(base) / "ImageType"
        elif sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "ImageType"
        xdg = os.environ.get("XDG_DATA_HOME")
        if xdg:
            return Path(xdg) / "imagetype"
        return Path.home() / ".local" / "share" / "imagetype"

    @classmethod
    def get_languages_dir(cls) -> Path:
        return cls.resources_dir() / "languages"

    @classmethod
    def get_themes_dir(cls) -> Path:
        return cls.resources_dir() / "themes"

    @classmethod
    def get_fonts_dir(cls) -> Path:
        return cls.resources_dir() / "fonts"

    @classmethod
    def get_shipped_templates_dir(cls) -> Path:
        return cls.resources_dir() / "templates"

    @classmethod
    def get_user_templates_dir(cls) -> Path:
        return cls.user_dir() / "templates"

    @classmethod
    def get_config_path(cls) -> Path:
        return cls.user_dir() / "config.json"

    @classmethod
    def setup_user_dirs(cls) -> None:
        """Create the user's folders once, and never copy anything into them."""
        for folder in (cls.user_dir(), cls.get_user_templates_dir()):
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue


PathProvider.setup_user_dirs()

CONFIG_FILE = str(PathProvider.get_config_path())
LANGUAGES_DIR = str(PathProvider.get_languages_dir())
FONTS_DIR = str(PathProvider.get_fonts_dir())
# The fonts that ship with the program are offered like installed ones; without
# this the bundled Cairo font was never in the list and could not be picked.
fonts.add_directory(Path(FONTS_DIR))
# Read-only: the templates that ship inside the program.
TEMPLATES_DIR = str(PathProvider.get_shipped_templates_dir())
# Writable: the templates the user makes. A user template with the same name
# as a shipped one wins, so a shipped template can be adjusted by saving it.
USER_TEMPLATES_DIR = str(PathProvider.get_user_templates_dir())
THEMES_DIR = str(PathProvider.get_themes_dir())
TRANSLATIONS = {}
CURRENT_LANG = "en"

def available_languages() -> list[str]:
    """The language files that ship with the program."""
    try:
        return sorted(
            path.stem for path in Path(LANGUAGES_DIR).iterdir() if path.suffix == ".json"
        )
    except OSError:
        return ["en"]


def system_language() -> str:
    """The language the system is set to, when the program ships it."""
    try:
        from PySide6.QtCore import QLocale

        name = QLocale.system().name() or ""
    except Exception:
        name = ""
    code = name.split("_")[0].lower()
    return code if code in available_languages() else "en"


def resolve_language(preference: str) -> str:
    """The language to run in, given what the user chose.

    "system" follows the operating system, and falls back to English when the
    system speaks a language this program does not ship.
    """
    if preference == "system":
        return system_language()
    languages = available_languages()
    return preference if preference in languages else "en"


def load_config() -> Dict[str, Any]:
    config_path = Path(CONFIG_FILE)
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)
            config.setdefault("language", "en")
            config.setdefault("theme", "dark_theme.qss")
            return config
    return {"language": "en", "theme": "dark_theme.qss"}

def save_config(config: Dict[str, Any]) -> None:
    with open(Path(CONFIG_FILE), "w", encoding="utf-8") as f:
        json.dump(config, f, indent=4)

TRANSLATION_ERRORS: list[str] = []


def load_translations() -> None:
    """Read every language file.

    Nothing is shown from here: this runs before the QApplication exists on
    start-up, and a message box without one aborts the process. Problems are
    collected for main() to report once the application is up.
    """
    global TRANSLATIONS
    TRANSLATIONS = {}
    del TRANSLATION_ERRORS[:]
    lang_dir = Path(LANGUAGES_DIR)
    try:
        entries = sorted(lang_dir.iterdir())
    except OSError as error:
        TRANSLATION_ERRORS.append(str(error))
        return
    for filepath in entries:
        if filepath.is_file() and filepath.suffix == ".json":
            lang_code = filepath.stem
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    TRANSLATIONS[lang_code] = json.load(f)
            except (OSError, ValueError) as error:
                TRANSLATION_ERRORS.append(f"{filepath.name}: {error}")
    if not TRANSLATIONS:
        TRANSLATION_ERRORS.append(str(lang_dir))

def tr(key: str, *args: Any) -> str:
    text = TRANSLATIONS.get(CURRENT_LANG, {}).get(key)
    if text is None:
        text = TRANSLATIONS.get("en", {}).get(key, key)
    return text.format(*args)


# Templates written before the editor was refactored stored the Arabic text the
# user saw instead of the value the combo holds, plus separate bold/italic/quran
# flags. They are read through this table so those files keep working.
LEGACY_TEMPLATE_VALUES = {
    "لون ثابت": "solid",
    "خلفية شفافة": "transparent",
    "صورة موجودة": "existing",
    "أبيض": "white",
    "أسود": "black",
    "رمادي": "gray",
    "أزرق": "blue",
    "أزرق فاتح": "lightblue",
    "أخضر": "green",
    "أخضر فاتح": "lightgreen",
    "أصفر": "yellow",
    "أحمر": "red",
    "برتقالي": "orange",
    "وردي": "pink",
    "أعلى اليسار": "top_left",
    "أعلى المنتصف": "top_center",
    "أعلى اليمين": "top_right",
    "وسط اليسار": "middle_left",
    "المنتصف": "center",
    "وسط اليمين": "middle_right",
    "أسفل اليسار": "bottom_left",
    "أسفل المنتصف": "bottom_center",
    "أسفل اليمين": "bottom_right",
}


# Qt's currentData() defaults to UserRole, which is where the pixel size lives,
# so the size id is stored one role further along.
SIZE_ID_ROLE = Qt.ItemDataRole.UserRole + 1

# The sizes the editor offers: the three the desktop has always had, then the
# eight social sizes the Android app added in 1.3.0, with the same names and the
# same pixel sizes, so the two products offer the same list. The id is what a
# template stores; several sizes share a pixel size but not a name.
IMAGE_SIZES: Tuple[Tuple[str, str, int, int], ...] = (
    ("standard", "image_dimensions_standard", 1920, 1080),
    ("standard_hd", "image_dimensions_standard_hd", 1280, 720),
    ("square", "image_dimensions_square", 1080, 1080),
    ("portrait", "image_dimensions_portrait", 1080, 1920),
    ("four_by_three", "image_dimensions_four_by_three", 1024, 768),
    ("three_by_four", "image_dimensions_three_by_four", 768, 1024),
    ("ultrawide", "image_dimensions_ultrawide", 2560, 1080),
    ("twitter_header", "image_dimensions_twitter_header", 1500, 500),
    ("facebook_post", "image_dimensions_facebook_post", 1200, 630),
    ("facebook_story", "image_dimensions_facebook_story", 1080, 1920),
    ("instagram_post", "image_dimensions_instagram_post", 1080, 1080),
    ("instagram_story", "image_dimensions_instagram_story", 1080, 1920),
    ("youtube_thumbnail", "image_dimensions_youtube_thumbnail", 1280, 720),
    ("youtube_shorts", "image_dimensions_youtube_shorts", 1080, 1920),
    ("x_post", "image_dimensions_x_post", 1600, 900),
    ("linkedin_post", "image_dimensions_linkedin_post", 1200, 627),
)


def size_dimensions(size_id: str) -> Optional[Tuple[int, int]]:
    """The pixel size behind a size id, or None when the id is unknown."""
    for known_id, _key, width, height in IMAGE_SIZES:
        if known_id == size_id:
            return (width, height)
    return None


def size_id_for_dimensions(dimensions: Any) -> Optional[str]:
    """The first size id with these pixels, for templates that only stored the size."""
    try:
        wanted = tuple(int(value) for value in dimensions)
    except (TypeError, ValueError):
        return None
    for known_id, _key, width, height in IMAGE_SIZES:
        if (width, height) == wanted:
            return known_id
    return None


# The palette the Android app offers, with the same hex values, so a picture
# made by either product looks the same. The names are the stored value: a
# template keeps "lightblue", not "#90CAF9", so a colour can be renamed later.
COLORS: Dict[str, str] = {
    "white": "#FFFFFF",
    "black": "#000000",
    "red": "#E53935",
    "blue": "#1E88E5",
    "green": "#4CAF50",
    "yellow": "#FFEB3B",
    "orange": "#FB8C00",
    "pink": "#E91E63",
    "purple": "#8E24AA",
    "gray": "#757575",
    "cyan": "#00ACC1",
    "magenta": "#D81B60",
    "lightblue": "#90CAF9",
    "lightgreen": "#A5D6A7",
    "islamicgreen": "#009933",
    "emeraldgreen": "#1B8A5A",
    "royalnavy": "#1A3A6B",
    "deepburgundy": "#7A1F3D",
    "warmgold": "#D4A017",
    "softivory": "#F5F0E1",
    "charcoalslate": "#374151",
    "coral": "#FF6F61",
    "skyblue": "#4FC3F7",
}

# The colours light enough to need a dark outline and a dark shadow to stay
# readable, the same set the Android app marks as light.
LIGHT_COLORS = frozenset({
    "white", "yellow", "pink", "cyan", "lightblue", "lightgreen",
    "islamicgreen", "warmgold", "softivory", "coral", "skyblue",
})


def color_value(name: Any) -> str:
    """The colour to draw with.

    A known name becomes its hex value; anything else is handed to Pillow as it
    is, so a template written by an older build still draws.
    """
    if not isinstance(name, str) or not name.strip():
        return "#FFFFFF"
    return COLORS.get(name.strip().lower(), name)


def outline_width_for(font_size: int, enabled: bool = True) -> int:
    """The outline thickness for a text size.

    The phone draws the outline at 8% of the text size, so it stays proportional
    from a caption to a headline. A fixed width looked heavy on small text and
    disappeared on large text.
    """
    if not enabled:
        return 0
    return max(1, round(font_size * 0.08))


def is_light_color(name: Any) -> bool:
    return isinstance(name, str) and name.strip().lower() in LIGHT_COLORS


def flatten_for_jpeg(image: Image.Image) -> Image.Image:
    """Put a transparent picture on white, because JPEG has no transparency."""
    if image.mode != "RGBA":
        return image.convert("RGB") if image.mode != "RGB" else image
    background = Image.new("RGB", image.size, (255, 255, 255))
    background.paste(image, (0, 0), image)
    return background


def combo_values_equal(stored: Any, wanted: Any) -> bool:
    """Compare two combo values, treating a list and a tuple as the same thing."""
    if isinstance(stored, (list, tuple)) and isinstance(wanted, (list, tuple)):
        return tuple(stored) == tuple(wanted)
    return stored == wanted


def sanitize_template_name(name: str) -> str:
    """A file name for a template, without letting the name leave the folder."""
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", str(name or "")).strip(" .")
    cleaned = " ".join(cleaned.split())
    return cleaned[:80]


def migrate_template(template_data: Dict[str, Any]) -> Dict[str, Any]:
    """Read a template written by any version of the editor."""
    if not isinstance(template_data, dict):
        return {}
    migrated = dict(template_data)
    for key in ("background_type", "background_color", "text_color", "text_position"):
        value = migrated.get(key)
        if isinstance(value, str) and value in LEGACY_TEMPLATE_VALUES:
            migrated[key] = LEGACY_TEMPLATE_VALUES[value]

    dimensions = migrated.get("image_dimensions")
    if isinstance(dimensions, str):
        match = re.search(r"(\d{2,5})\s*[x×]\s*(\d{2,5})", dimensions)
        if match:
            migrated["image_dimensions"] = (int(match.group(1)), int(match.group(2)))
        else:
            migrated.pop("image_dimensions", None)
    elif isinstance(dimensions, (list, tuple)) and len(dimensions) == 2:
        try:
            migrated["image_dimensions"] = (int(dimensions[0]), int(dimensions[1]))
        except (TypeError, ValueError):
            migrated.pop("image_dimensions", None)

    # The size box used to hold a fifth of what was drawn (24 meant 120), and
    # the phone's number means the drawn size, so an old template is multiplied
    # back to the size it always drew and marked as being in the new unit.
    font_size = migrated.get("font_size")
    if isinstance(font_size, int) and not isinstance(font_size, bool):
        if migrated.get("font_size_unit") != "px":
            migrated["font_size"] = max(10, min(200, font_size * 5))
        migrated["font_size_unit"] = "px"

    # Quality used to be 95/80/65; the Android app uses 100/80/60 and the two
    # products should write the same file for the same choice.
    quality = migrated.get("image_quality")
    if quality == 95:
        migrated["image_quality"] = 100
    elif quality == 65:
        migrated["image_quality"] = 60

    if not migrated.get("font_style"):
        if migrated.get("quran"):
            migrated["font_style"] = "quran"
        elif migrated.get("bold") and migrated.get("italic"):
            migrated["font_style"] = "bold_italic"
        elif migrated.get("bold"):
            migrated["font_style"] = "bold"
        elif migrated.get("italic"):
            migrated["font_style"] = "italic"
        else:
            migrated["font_style"] = "regular"
    for legacy_key in ("bold", "italic", "quran"):
        migrated.pop(legacy_key, None)
    return migrated

def is_rtl(language: str) -> bool:
    return str(language or "").lower()[:2] in {"ar", "he", "fa", "ur"}


def apply_layout_direction(app: QApplication, language: str) -> None:
    """Mirror the whole window for a right-to-left language."""
    wanted = (
        Qt.LayoutDirection.RightToLeft if is_rtl(language) else Qt.LayoutDirection.LeftToRight
    )
    if app.layoutDirection() != wanted:
        app.setLayoutDirection(wanted)


class AboutDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("dialog_title_about"))
        self.setMinimumWidth(420)
        self.setAccessibleName(tr("dialog_title_about") + " Dialog")

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        name_label = QLabel(f"<b>{tr('about_dialog_name')}</b>")
        name_label.setAccessibleName(tr("about_dialog_name"))
        layout.addWidget(name_label)

        version_label = QLabel(f"<b>{tr('about_dialog_version', APP_VERSION)}</b>")
        version_label.setAccessibleName(tr('about_dialog_version', APP_VERSION))
        layout.addWidget(version_label)

        description_label = QLabel(tr("about_dialog_description_text"))
        description_label.setWordWrap(True)
        description_label.setAccessibleName(tr("about_dialog_description_text"))
        layout.addWidget(description_label)

        developer_label = QLabel(f"{tr('about_dialog_developer')}: Ahmed Samy")
        developer_label.setAccessibleName(tr("about_dialog_developer"))
        layout.addWidget(developer_label)

        email_label = QLabel(f"{tr('about_dialog_email')}: ahmedthebest31@gmail.com")
        email_label.setOpenExternalLinks(True)
        email_label.setAccessibleName(tr("about_dialog_email"))
        layout.addWidget(email_label)

        layout.addStretch()

        close_button = QPushButton(tr("about_dialog_close_button"))
        close_button.setAccessibleName(tr("about_dialog_close_button") + " Button")
        close_button.clicked.connect(self.accept)

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        button_layout.addWidget(close_button)
        button_layout.addStretch()
        layout.addLayout(button_layout)

class AccessiblePlainTextEdit(QPlainTextEdit):
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Backtab:
            self.parentWidget().focusPreviousChild()
            event.accept()
        elif event.key() == Qt.Key.Key_Tab:
            self.parentWidget().focusNextChild()
            event.accept()
        else:
            super().keyPressEvent(event)

class ImageProcessorThread(QThread):
    """Renders one image at a time, off the window's thread.

    The window never waits for it. A newer request replaces an older one that
    has not started yet, and a render that is already running is asked to stop
    and its result thrown away, so typing stays responsive while a preview is
    being drawn.
    """

    finished_image = Signal(object, object, str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._pending: Optional[Tuple[Dict[str, Any], str]] = None
        self._cancel = threading.Event()

    # -- the window's side ---------------------------------------------------
    def request(self, params: Dict[str, Any], action: str = "preview") -> None:
        """Hand over the next job; it replaces anything not started yet."""
        with self._lock:
            self._pending = (dict(params), action)
        self._cancel.set()

    def has_pending(self) -> bool:
        with self._lock:
            return self._pending is not None

    def cancel(self) -> None:
        self._cancel.set()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def _take_request(self) -> Optional[Tuple[Dict[str, Any], str]]:
        with self._lock:
            item, self._pending = self._pending, None
        return item

    # -- the worker's side ---------------------------------------------------
    def run(self) -> None:
        while True:
            item = self._take_request()
            if item is None:
                return
            params, action = item
            self._cancel.clear()
            processor = params.pop("processor", None)
            if processor is None:
                continue
            try:
                image = processor.create_image(**params)
            except Exception as error:  # never let a traceback reach the window
                processor.report_render_failure(error)
                continue
            if self.is_cancelled():
                continue
            qimage: Optional[QImage] = None
            if image:
                qim = ImageQt(image)
                qimage = qim.copy()
            if not self.is_cancelled():
                self.finished_image.emit(image, qimage, action)


class ImageTextEditorApp(QMainWindow):
    render_failed = Signal(str)

    def __init__(self, check_updates: bool = True) -> None:
        super().__init__()
        self.loaded_image: Optional[Image.Image] = None
        self.current_image_path: str = ""
        self.generated_image: Optional[Image.Image] = None

        self.font_paths: Dict[str, str] = {
            "regular": str(Path(FONTS_DIR) / "Amiri" / "Amiri-Regular.ttf"),
            "bold": str(Path(FONTS_DIR) / "Amiri" / "Amiri-Bold.ttf"),
            "italic": str(Path(FONTS_DIR) / "Amiri" / "Amiri-Italic.ttf"),
            "bold_italic": str(Path(FONTS_DIR) / "Amiri" / "Amiri-BoldItalic.ttf"),
            "quran": str(Path(FONTS_DIR) / "Amiri" / "AmiriQuran.ttf")
        }

        self._closing = False
        self.processing_thread = ImageProcessorThread(self)
        self.processing_thread.finished_image.connect(self.on_image_processed)
        self.processing_thread.finished.connect(self._on_thread_finished)
        self.render_failed.connect(self.on_render_failed)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(120)
        self.preview_timer.timeout.connect(lambda: self._dispatch_thread("preview"))

        global CURRENT_LANG
        config = load_config()
        # Dark and English stay the defaults on a fresh install: a system that
        # is set up badly should not hand the user a look that is broken.
        self.theme_preference = config.get("theme", "dark_theme.qss")
        self.language_preference = config.get("language", "en")
        CURRENT_LANG = resolve_language(self.language_preference)

        self.apply_theme(self.theme_preference)
        apply_layout_direction(QApplication.instance(), CURRENT_LANG)

        self.setWindowTitle(tr("app_title"))
        icon_path = Path(__file__).resolve().parent / "assets" / "icon_64.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1000, 700)
        self.setup_ui()
        self.retranslate_ui()
        self.set_default_settings()
        self.connect_signals()
        self.load_templates_to_menu()
        self.load_themes_to_menu()
        self.update_preview_live()

        from update_manager import UpdateManager
        self.update_manager = UpdateManager(self, tr, load_config, save_config, APP_VERSION)
        if check_updates:
            self.update_manager.check_for_updates(silent=True)

    def set_default_settings(self) -> None:
        # The same starting point as the phone: a square canvas, Cairo, text
        # fitted to the width.
        self._set_combo_by_id(self.image_dimensions_combo, "square")
        self._set_combo_by_data(self.background_type_combo, "solid")
        self._set_combo_by_data(self.background_color_combo, "black")
        self._set_combo_by_data(self.text_color_combo, "white")
        self._set_combo_by_data(self.text_position_combo, "center")
        self.update_background_options()
        self.toggle_position_combo()

    def setup_menubar(self) -> None:
        menubar = self.menuBar()
        menubar.clear()

        # File Menu
        file_menu = menubar.addMenu(tr("menu_file"))
        new_template_action = file_menu.addAction(tr("menu_file_new_template"))
        new_template_action.triggered.connect(self.new_template)
        save_template_action = file_menu.addAction(tr("menu_file_save_template"))
        save_template_action.triggered.connect(self.save_template)
        delete_template_action = file_menu.addAction(tr("menu_file_delete_template"))
        delete_template_action.triggered.connect(self.delete_template)
        file_menu.addSeparator()
        exit_action = file_menu.addAction(tr("menu_file_exit"))
        exit_action.triggered.connect(self.close)

        # Settings Menu
        settings_menu = menubar.addMenu(tr("menu_settings"))
        self.templates_menu = settings_menu.addMenu(tr("menu_settings_templates"))
        self.themes_menu = settings_menu.addMenu(tr("menu_settings_themes"))
        self.language_menu = settings_menu.addMenu(tr("menu_settings_language"))

        lang_group = QActionGroup(self)
        lang_group.setExclusive(True)

        system_language_action = self.language_menu.addAction(tr("language_system"))
        system_language_action.setCheckable(True)
        system_language_action.triggered.connect(
            lambda checked: self.change_language("system")
        )
        lang_group.addAction(system_language_action)
        if self.language_preference == "system":
            system_language_action.setChecked(True)

        for lang_code, translations in sorted(TRANSLATIONS.items()):
            lang_name = translations.get("lang_name", lang_code)
            action = self.language_menu.addAction(lang_name)
            action.setCheckable(True)
            action.triggered.connect(lambda checked, lang=lang_code: self.change_language(lang))
            lang_group.addAction(action)
            if lang_code == CURRENT_LANG:
                action.setChecked(True)

        # Help Menu
        help_menu = menubar.addMenu(tr("menu_help"))
        about_action = help_menu.addAction(tr("about_action"))
        about_action.triggered.connect(self.show_about_dialog)
        check_for_updates_action = help_menu.addAction(tr("check_for_updates_action"))
        check_for_updates_action.triggered.connect(lambda: self.update_manager.check_for_updates(silent=False))
        help_menu.addSeparator()
        github_action = help_menu.addAction(tr("about_dialog_github"))
        github_action.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(GITHUB_URL)))
        linkedin_action = help_menu.addAction(tr("about_dialog_linkedin"))
        linkedin_action.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(LINKEDIN_URL)))

    def new_template(self) -> None:
        self.text_input.setPlainText("")
        self.font_style_combo.setCurrentIndex(0)
        self.fit_to_width_checkbox.setChecked(False)
        self.image_dimensions_combo.setCurrentIndex(0)
        self.enable_shadow_checkbox.setChecked(True)
        self.loaded_image = None
        self.current_image_path = ""
        
        self.set_default_settings()
        self.update_preview_live()
        
        QMessageBox.information(self, tr("dialog_title_success"), tr("msg_template_reset"))

    def template_files(self) -> Dict[str, Path]:
        """Every template on offer, by file name, the user's own last."""
        found: Dict[str, Path] = {}
        for folder in (Path(TEMPLATES_DIR), Path(USER_TEMPLATES_DIR)):
            if not folder.exists():
                continue
            for path in sorted(folder.iterdir()):
                if path.is_file() and path.suffix == ".json":
                    found[path.name] = path
        return found

    def save_template(self) -> None:
        name, ok = QInputDialog.getText(
            self, tr("dialog_title_save_template"), tr("msg_enter_template_name")
        )
        if not ok:
            return
        name = (name or "").strip()
        file_stem = sanitize_template_name(name)
        if not file_stem:
            QMessageBox.warning(
                self, tr("dialog_title_warning"), tr("msg_template_name_invalid")
            )
            return
        Path(USER_TEMPLATES_DIR).mkdir(parents=True, exist_ok=True)
        template_path = Path(USER_TEMPLATES_DIR) / f"{file_stem}.json"
        if template_path.exists() or (Path(TEMPLATES_DIR) / f"{file_stem}.json").exists():
            answer = QMessageBox.question(
                self,
                tr("dialog_title_save_template"),
                tr("msg_template_overwrite", name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        template_data = self.current_template_data(name)

        try:
            with open(template_path, "w", encoding="utf-8") as f:
                json.dump(template_data, f, indent=4, ensure_ascii=False)
            QMessageBox.information(
                self, tr("dialog_title_success"), tr("msg_template_saved", name)
            )
            self.load_templates_to_menu()
        except OSError as e:
            QMessageBox.critical(
                self, tr("dialog_title_error"), tr("msg_template_save_error", e)
            )

    def current_template_data(self, name: str) -> Dict[str, Any]:
        """Everything a template stores, taken from the controls."""
        return {
            "name": name,
            "text": self.text_input.toPlainText(),
            "font_style": self.font_style_combo.currentData(),
            "font_size": self.font_size_spinbox.value(),
            "font_size_unit": "px",
            "background_type": self.background_type_combo.currentData(),
            "background_color": self.background_color_combo.currentData(),
            "text_color": self.text_color_combo.currentData(),
            "image_dimensions": self.image_dimensions_combo.currentData(),
            "image_dimension": self.image_dimensions_combo.currentData(
                SIZE_ID_ROLE
            ),
            "fit_to_width": self.fit_to_width_checkbox.isChecked(),
            "enable_shadow": self.enable_shadow_checkbox.isChecked(),
            "enable_outline": self.enable_outline_checkbox.isChecked(),
            "text_position": self.text_position_combo.currentData(),
            "image_quality": self.image_quality_combo.currentData(),
            "image_path": self.current_image_path if self.loaded_image else "",
        }

    def delete_template(self) -> None:
        # Only the user's own: a shipped template comes back with the next
        # update, so offering to delete it would be a lie.
        templates_dir = Path(USER_TEMPLATES_DIR)
        names = sorted(
            f.name for f in templates_dir.iterdir() if f.is_file() and f.suffix == ".json"
        ) if templates_dir.exists() else []
        if not names:
            QMessageBox.information(
                self, tr("dialog_title_warning"), tr("msg_no_templates_found")
            )
            return
        choice, ok = QInputDialog.getItem(
            self,
            tr("dialog_title_delete_template"),
            tr("msg_choose_template_to_delete"),
            names,
            0,
            False,
        )
        if not ok or not choice:
            return
        answer = QMessageBox.question(
            self,
            tr("dialog_title_delete_template"),
            tr("msg_confirm_delete_template", choice),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            (templates_dir / choice).unlink()
        except OSError as e:
            QMessageBox.critical(
                self, tr("dialog_title_error"), tr("msg_template_delete_error", e)
            )
            return
        self.load_templates_to_menu()
        QMessageBox.information(
            self, tr("dialog_title_success"), tr("msg_template_deleted", choice)
        )

    def load_templates_to_menu(self) -> None:
        self.templates_menu.clear()

        try:
            templates = self.template_files()
            if not templates:
                no_templates_action = self.templates_menu.addAction(tr("msg_no_templates_found"))
                no_templates_action.setEnabled(False)
                return

            for filename in sorted(templates):
                try:
                    with open(templates[filename], "r", encoding="utf-8") as f:
                        template_data = json.load(f)
                        template_name = template_data.get("name", Path(filename).stem)
                        action = self.templates_menu.addAction(template_name)
                        action.triggered.connect(lambda checked, data=template_data: self.apply_template(data))
                except (json.JSONDecodeError, KeyError):
                    # Silently ignore broken template files
                    continue
        except Exception as e:
            QMessageBox.critical(self, tr("dialog_title_error"), tr("msg_template_load_error", e))

    def apply_template(self, template_data: Dict[str, Any]) -> None:
        try:
            template_data = migrate_template(template_data)
            self.text_input.setPlainText(
                template_data.get("text") or template_data.get("sample_text") or ""
            )

            self._set_combo_by_data(self.font_style_combo, template_data.get("font_style"))
            font_size = template_data.get("font_size")
            if isinstance(font_size, int) and not isinstance(font_size, bool):
                self.font_size_spinbox.setValue(
                    max(self.font_size_spinbox.minimum(), min(self.font_size_spinbox.maximum(), font_size))
                )
            self._set_combo_by_data(self.image_quality_combo, template_data.get("image_quality"))
            self.fit_to_width_checkbox.setChecked(template_data.get("fit_to_width", False))
            self._set_combo_by_data(self.background_type_combo, template_data.get("background_type"))
            self._set_combo_by_data(self.background_color_combo, template_data.get("background_color"))
            self._set_combo_by_data(self.text_color_combo, template_data.get("text_color"))
            size_id = template_data.get("image_dimension")
            if isinstance(size_id, str) and size_dimensions(size_id):
                self._set_combo_by_id(self.image_dimensions_combo, size_id)
            else:
                self._set_combo_by_data(self.image_dimensions_combo, template_data.get("image_dimensions"))
            self.enable_shadow_checkbox.setChecked(template_data.get("enable_shadow", False))
            self.enable_outline_checkbox.setChecked(template_data.get("enable_outline", True))
            self._set_combo_by_data(self.text_position_combo, template_data.get("text_position"))

            image_path = template_data.get("image_path")
            if image_path and Path(image_path).exists():
                self.loaded_image = Image.open(image_path)
                self.current_image_path = image_path
            else:
                self.loaded_image = None
                self.current_image_path = ""
                if image_path:
                    QMessageBox.warning(self, tr("dialog_title_warning"), tr("msg_template_image_not_found"))

            self.update_preview_live()
            self.announce(tr("msg_template_applied"))

        except Exception as e:
            QMessageBox.critical(self, tr("dialog_title_error"), tr("msg_apply_template_error", e))

    def _set_combo_by_data(self, combo: QComboBox, data: Any) -> None:
        """Select the item that carries this value.

        findData compares Qt variants, which never matches the tuples the
        image-size combo stores, so the comparison is done here instead. A
        string that matches an item's id selects that item too, which is how a
        size whose pixels another size shares is restored exactly.
        """
        if data is None:
            return
        for index in range(combo.count()):
            if combo_values_equal(combo.itemData(index), data):
                combo.setCurrentIndex(index)
                return
            if isinstance(data, str) and combo.itemData(index, SIZE_ID_ROLE) == data:
                combo.setCurrentIndex(index)
                return

    def _set_combo_by_id(self, combo: QComboBox, item_id: str) -> None:
        """Select the item whose id is this one."""
        for index in range(combo.count()):
            if combo.itemData(index, SIZE_ID_ROLE) == item_id:
                combo.setCurrentIndex(index)
                return

    def load_themes_to_menu(self) -> None:
        self.themes_menu.clear()
        config = load_config()
        current_theme = config.get("theme", "dark_theme.qss")

        theme_group = QActionGroup(self)
        theme_group.setExclusive(True)

        system_action = self.themes_menu.addAction(tr("theme_system"))
        system_action.setCheckable(True)
        system_action.triggered.connect(lambda checked: self.change_theme("system"))
        theme_group.addAction(system_action)
        if current_theme == "system":
            system_action.setChecked(True)

        try:
            themes_dir = Path(THEMES_DIR)
            if themes_dir.exists():
                theme_files = [f.name for f in themes_dir.iterdir() if f.is_file() and f.suffix == ".qss"]
                for filename in sorted(theme_files):
                    theme_stem = Path(filename).stem
                    theme_key = f"theme_{theme_stem}"
                    theme_fallback_name = theme_stem.replace("_", " ").title()
                    
                    translated_name = tr(theme_key)
                    if translated_name == theme_key:
                        translated_name = theme_fallback_name

                    action = self.themes_menu.addAction(translated_name)
                    action.setCheckable(True)
                    action.triggered.connect(lambda checked, file=filename: self.change_theme(file))
                    theme_group.addAction(action)
                    if filename == current_theme:
                        action.setChecked(True)
        except Exception as e:
            QMessageBox.critical(self, tr("dialog_title_error"), f"Could not load themes: {e}")

    def change_theme(self, theme_file: str) -> None:
        self.apply_theme(theme_file)
        config = load_config()
        config["theme"] = theme_file
        save_config(config)

    def apply_theme(self, theme_file: str) -> None:
        if theme_file == "system":
            # No stylesheet at all: Qt then draws with the platform's own
            # colours, so the program follows the system's light or dark look.
            QApplication.instance().setStyleSheet("")
            return
        theme_path = Path(THEMES_DIR) / theme_file
        try:
            with open(theme_path, "r", encoding="utf-8") as f:
                style_sheet = f.read()
            QApplication.instance().setStyleSheet(style_sheet)
        except FileNotFoundError:
            say(f"Warning: Theme file not found at {theme_path}. Using default.")
            QApplication.instance().setStyleSheet("")
        except Exception as e:
            QMessageBox.critical(self, tr("dialog_title_error"), f"Could not apply theme: {e}")

    def setup_ui(self) -> None:
        """One window, one column of labelled settings, the picture beside it.

        Every control has a label that belongs to it, so a sighted helper can
        see what a box does and a screen reader gets the name from the label
        rather than from a name set in code. The settings stay in this window
        instead of moving into a dialog: the preview has to change while they
        are changed, and a dialog would cover the picture and add a step of
        navigation for someone working with a keyboard and a screen reader.
        """
        self.setup_menubar()
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        outer_layout = QVBoxLayout(central_widget)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        outer_layout.addWidget(self.splitter, 1)

        settings = QWidget()
        self.form_layout = QFormLayout(settings)
        self.form_layout.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.form_layout.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.form_layout.setVerticalSpacing(4)

        # The text to draw.
        self.text_label = QLabel()
        self.text_input = AccessiblePlainTextEdit()
        self.text_input.setMinimumHeight(130)
        self.text_label.setBuddy(self.text_input)
        self.form_layout.addRow(self.text_label, self.text_input)

        # How it is drawn.
        self.font_size_label = QLabel()
        self.font_size_spinbox = QSpinBox()
        # The same numbers the phone offers, and the number means the same
        # thing: the height the text is drawn at, not a fifth of it.
        self.font_size_spinbox.setRange(10, 200)
        self.font_size_spinbox.setValue(60)
        self.font_size_label.setBuddy(self.font_size_spinbox)
        self.form_layout.addRow(self.font_size_label, self.font_size_spinbox)

        self.font_family_label = QLabel()
        self.font_family_combo = QComboBox()
        self.font_family_label.setBuddy(self.font_family_combo)
        self.form_layout.addRow(self.font_family_label, self.font_family_combo)

        self.font_style_label = QLabel()
        self.font_style_combo = QComboBox()
        self.font_style_label.setBuddy(self.font_style_combo)
        self.form_layout.addRow(self.font_style_label, self.font_style_combo)

        self.text_color_label = QLabel()
        self.text_color_combo = QComboBox()
        self.text_color_label.setBuddy(self.text_color_combo)
        self.form_layout.addRow(self.text_color_label, self.text_color_combo)

        self.text_position_label = QLabel()
        self.text_position_combo = QComboBox()
        self.text_position_label.setBuddy(self.text_position_combo)
        self.form_layout.addRow(self.text_position_label, self.text_position_combo)

        # The two choices that switch something on.
        self.fit_to_width_checkbox = QCheckBox()
        self.fit_to_width_checkbox.setChecked(True)
        self.form_layout.addRow(self.fit_to_width_checkbox)
        self.enable_shadow_checkbox = QCheckBox()
        self.enable_shadow_checkbox.setChecked(True)
        self.form_layout.addRow(self.enable_shadow_checkbox)
        self.enable_outline_checkbox = QCheckBox()
        self.enable_outline_checkbox.setChecked(True)
        self.form_layout.addRow(self.enable_outline_checkbox)

        # The canvas.
        self.image_dimensions_label = QLabel()
        self.image_dimensions_combo = QComboBox()
        self.image_dimensions_label.setBuddy(self.image_dimensions_combo)
        self.form_layout.addRow(self.image_dimensions_label, self.image_dimensions_combo)

        self.background_type_label = QLabel()
        self.background_type_combo = QComboBox()
        self.background_type_label.setBuddy(self.background_type_combo)
        self.form_layout.addRow(self.background_type_label, self.background_type_combo)

        self.background_color_label = QLabel()
        self.background_color_combo = QComboBox()
        self.background_color_label.setBuddy(self.background_color_combo)
        self.form_layout.addRow(self.background_color_label, self.background_color_combo)

        # Only shown when the background is a picture of the user's own.
        self.load_image_button = QPushButton()
        self.form_layout.addRow(self.load_image_button)

        self.image_quality_label = QLabel()
        self.image_quality_combo = QComboBox()
        self.image_quality_label.setBuddy(self.image_quality_combo)
        self.form_layout.addRow(self.image_quality_label, self.image_quality_combo)

        buttons = QWidget()
        buttons_layout = QHBoxLayout(buttons)
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.copy_button = QPushButton()
        self.generate_image_button = QPushButton()
        buttons_layout.addWidget(self.copy_button)
        buttons_layout.addWidget(self.generate_image_button)
        self.form_layout.addRow(buttons)

        # A small window scrolls the settings instead of cutting them off.
        settings_scroll = QScrollArea()
        settings_scroll.setWidgetResizable(True)
        settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        settings_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        settings_scroll.setWidget(settings)
        settings_scroll.setMinimumWidth(360)
        self.splitter.addWidget(settings_scroll)

        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        self.image_preview = QLabel()
        self.image_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_preview.setFrameShape(QFrame.Shape.StyledPanel)
        preview_layout.addWidget(self.image_preview)
        self.splitter.addWidget(preview_panel)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([430, 570])

        # A line of text that says what just happened, for anyone who cannot see
        # the preview change. It is announced, not only displayed.
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setAccessibleName(tr("status_label_name"))
        self.status_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        outer_layout.addWidget(self.status_label)

        self.announce_timer = QTimer(self)
        self.announce_timer.setSingleShot(True)
        self.announce_timer.setInterval(700)
        self.announce_timer.timeout.connect(self._announce_preview_ready)

    def connect_signals(self) -> None:
        self.text_input.textChanged.connect(self.update_preview_live)
        self.load_image_button.clicked.connect(self.load_image)
        self.fit_to_width_checkbox.stateChanged.connect(self.toggle_position_combo)
        self.font_size_spinbox.valueChanged.connect(self.update_preview_live)
        self.font_family_combo.currentTextChanged.connect(self.on_font_family_changed)
        self.font_style_combo.currentIndexChanged.connect(self.update_preview_live)
        self.text_color_combo.currentIndexChanged.connect(self.update_preview_live)
        self.enable_shadow_checkbox.toggled.connect(self.update_preview_live)
        self.enable_outline_checkbox.toggled.connect(self.update_preview_live)
        self.text_position_combo.currentIndexChanged.connect(self.update_preview_live)
        self.image_dimensions_combo.currentIndexChanged.connect(self.update_preview_live)
        self.background_type_combo.currentIndexChanged.connect(self.update_background_options)
        self.background_color_combo.currentIndexChanged.connect(self.update_preview_live)
        self.copy_button.clicked.connect(self.copy_image_to_clipboard)
        self.generate_image_button.clicked.connect(self.generate_and_save_image)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("app_title"))
        self.text_label.setText(tr("text_label"))
        self.text_input.setPlaceholderText(tr("text_input_placeholder"))
        self.load_image_button.setText(tr("load_image_button"))
        self.fit_to_width_checkbox.setText(tr("fit_to_width_checkbox"))
        self.font_size_label.setText(tr("font_size_label"))
        self.font_size_spinbox.setAccessibleName(tr("font_size_label"))
        self.font_family_label.setText(tr("font_family_combo_label"))
        self.font_style_label.setText(tr("font_style_combo_label"))
        self.text_color_label.setText(tr("text_color_combo_label"))
        self.text_position_label.setText(tr("text_position_combo_label"))
        self.image_dimensions_label.setText(tr("image_dimensions_combo_label"))
        self.background_type_label.setText(tr("background_type_combo_label"))
        self.image_quality_label.setText(tr("image_quality_combo_label"))
        self.enable_shadow_checkbox.setText(tr("enable_shadow_checkbox"))
        self.enable_shadow_checkbox.setAccessibleName(tr("enable_shadow_checkbox"))
        self.enable_outline_checkbox.setText(tr("enable_outline_checkbox"))
        self.enable_outline_checkbox.setAccessibleName(tr("enable_outline_checkbox"))

        self._populate_font_family_combo()
        self._populate_font_style_combo()

        self._populate_combo(
            self.text_color_combo,
            tr("text_color_combo_label"),
            {name: f"color_{name}" for name in COLORS},
        )

        self._populate_combo(self.text_position_combo, tr("text_position_combo_label"), {
            "top_left": "text_position_top_left", "top_center": "text_position_top_center", "top_right": "text_position_top_right",
            "middle_left": "text_position_middle_left", "center": "text_position_center", "middle_right": "text_position_middle_right",
            "bottom_left": "text_position_bottom_left", "bottom_center": "text_position_bottom_center", "bottom_right": "text_position_bottom_right"
        })

        self._populate_size_combo()

        self._populate_combo(self.background_type_combo, tr("background_type_combo_label"), {
            "existing": "background_type_existing", "transparent": "background_type_transparent", "solid": "background_type_solid_color"
        })

        self._populate_combo(
            self.background_color_combo,
            tr("background_color_label"),
            {name: f"color_{name}" for name in COLORS},
        )

        self._populate_combo(self.image_quality_combo, tr("image_quality_combo_label"), {
            100: "image_quality_high", 80: "image_quality_medium", 60: "image_quality_low"
        })

        self.copy_button.setText(tr("copy_button"))
        self.generate_image_button.setText(tr("generate_and_save_button"))
        self.image_preview.setText(tr("image_preview_placeholder"))
        self.background_color_label.setText(tr("background_color_label"))

        self.setup_menubar()
        self.update_background_options()
        self.toggle_position_combo()
        self.update_preview_live()
        self.on_font_family_changed()

    def _populate_font_style_combo(self) -> None:
        """Offer the styles this family really has a file for.

        A family with no italic file used to keep offering Italic, and picking
        it drew the regular file without a word: nothing on screen and nothing
        spoken said the choice had done nothing. The Quran style only exists for
        the bundled Amiri, so it is only offered there.
        """
        current_data = self.font_style_combo.currentData()
        family = self.font_family_combo.currentText() or "Amiri"
        available = set(fonts.styles_for(family))
        if family.casefold() == "amiri":
            available.add("quran")
        self.font_style_combo.clear()
        self.font_style_combo.setAccessibleName(tr("font_style_combo_label"))
        styles = {
            "regular": "font_style_regular",
            "bold": "font_style_bold",
            "italic": "font_style_italic",
            "bold_italic": "font_style_bold_italic",
            "quran": "font_style_quran",
        }
        offered = [data for data in styles if data in available] or ["regular"]
        for data in offered:
            self.font_style_combo.addItem(tr(styles[data]), data)
        if current_data in offered:
            self._set_combo_by_data(self.font_style_combo, current_data)

    def _populate_font_family_combo(self) -> None:
        current_text = self.font_family_combo.currentText()
        self.font_family_combo.clear()
        self.font_family_combo.setAccessibleName(tr("font_family_combo_label"))

        # Only families that have a font file behind them: a name Qt knows but
        # Pillow cannot open would draw in Amiri without saying so.
        self.font_family_combo.addItem("Amiri")  # the bundled font comes first
        for family in fonts.families():
            if family.casefold() != "amiri":
                self.font_family_combo.addItem(family)

        if current_text:
            self.font_family_combo.setCurrentText(current_text)
        else:
            # The phone starts in Cairo, which ships here too.
            self.font_family_combo.setCurrentText("Cairo")

    def on_font_family_changed(self, family: Optional[str] = None) -> None:
        self._populate_font_style_combo()
        self.update_preview_live()

    def _populate_combo(self, combo: QComboBox, label: str, items: Dict[Any, str]) -> None:
        current_data = combo.currentData()
        combo.clear()
        combo.setAccessibleName(label)
        for data, key in items.items():
            combo.addItem(tr(key), data)
        self._set_combo_by_data(combo, current_data)

    def _populate_size_combo(self) -> None:
        """Fill the size combo, keeping the size that was selected.

        The pixels are the item data, as they always were, so a template that
        only stored the size still applies. The id rides along as a second
        value, because three sizes are 1080x1920 and only the id says which of
        them the user picked.
        """
        combo = self.image_dimensions_combo
        current_id = combo.currentData(SIZE_ID_ROLE)
        current_dimensions = combo.currentData()
        combo.clear()
        combo.setAccessibleName(tr("image_dimensions_combo_label"))
        for size_id, key, width, height in IMAGE_SIZES:
            combo.addItem(tr(key), (width, height))
            combo.setItemData(combo.count() - 1, size_id, SIZE_ID_ROLE)
        if isinstance(current_id, str) and size_dimensions(current_id):
            self._set_combo_by_id(combo, current_id)
        elif current_dimensions is not None:
            self._set_combo_by_data(combo, current_dimensions)

    def current_size_id(self) -> Optional[str]:
        """The id of the size the user picked, or None when nothing is picked."""
        size_id = self.image_dimensions_combo.currentData(SIZE_ID_ROLE)
        return size_id if isinstance(size_id, str) else None

    def toggle_position_combo(self, *args: Any, **kwargs: Any) -> None:
        is_checked = self.fit_to_width_checkbox.isChecked()
        self.text_position_combo.setEnabled(not is_checked)
        self.font_size_spinbox.setEnabled(not is_checked)
        self.update_preview_live()

    def show_about_dialog(self) -> None:
        about_dialog = AboutDialog(self)
        about_dialog.exec()

    def change_language(self, lang_code: str) -> None:
        """Switch language, or follow the system's ("system")."""
        global CURRENT_LANG
        self.language_preference = lang_code
        CURRENT_LANG = resolve_language(lang_code)
        config = load_config()
        config["language"] = lang_code
        save_config(config)
        load_translations()
        apply_layout_direction(QApplication.instance(), CURRENT_LANG)
        self.retranslate_ui()
        self.load_templates_to_menu()
        self.load_themes_to_menu()

    def load_image(self) -> None:
        file_name, _ = QFileDialog.getOpenFileName(self, tr("load_image_button"), "", tr("file_dialog_filter"))
        if file_name:
            try:
                self.loaded_image = Image.open(file_name)
                self.current_image_path = file_name
                self.update_preview_live()
                self.announce(tr("msg_image_loaded"))
            except Exception as e:
                QMessageBox.critical(self, tr("dialog_title_error"), tr("msg_could_not_load_image", e))

    def update_background_options(self, *args: Any, **kwargs: Any) -> None:
        is_solid_color = self.background_type_combo.currentData() == "solid"
        self.background_color_label.setVisible(is_solid_color)
        self.background_color_combo.setVisible(is_solid_color)

        is_existing_image = self.background_type_combo.currentData() == "existing"
        self.load_image_button.setVisible(is_existing_image)

        self.update_preview_live()

    def get_current_params(self) -> Dict[str, Any]:
        return {
            "text": self.text_input.toPlainText(),
            "background_type": self.background_type_combo.currentData(),
            "img_dims": self.image_dimensions_combo.currentData(),
            "bg_color": self.background_color_combo.currentData(),
            "loaded_image": self.loaded_image,
            "font_family": self.font_family_combo.currentText(),
            "font_style": self.font_style_combo.currentData() or "regular",
            "text_color": self.text_color_combo.currentData(),
            "fit_to_width": self.fit_to_width_checkbox.isChecked(),
            "enable_shadow": self.enable_shadow_checkbox.isChecked(),
            "enable_outline": self.enable_outline_checkbox.isChecked(),
            "text_position": self.text_position_combo.currentData(),
            "font_size": self.font_size_spinbox.value()
        }

    def _dispatch_thread(self, action: str = "preview") -> None:
        """Ask for a render without ever blocking the window."""
        params = self.get_current_params()
        params["for_preview"] = (action == "preview")
        params["processor"] = self
        self.processing_thread.request(params, action)
        if not self.processing_thread.isRunning():
            self.processing_thread.start()

    def _on_thread_finished(self) -> None:
        """A request that arrived while the worker was stopping still runs."""
        if self.processing_thread.has_pending() and not self._closing:
            self.processing_thread.start()

    def report_render_failure(self, error: BaseException) -> None:
        """A render that raised is reported instead of vanishing."""
        message = f"{type(error).__name__}: {error}"
        try:
            self.render_failed.emit(message)
        except Exception:
            say(f"[Error] {message}")

    # -- talking to a screen reader -----------------------------------------
    def announce(self, text: str) -> None:
        """Say something without moving focus.

        A QLabel whose text changes is not read out on its own, so the message
        is also sent as an accessibility announcement where Qt supports one
        (6.8 and later), and the label keeps it visible for anyone sighted.
        """
        if not text:
            return
        self.status_label.setText(text)
        try:
            from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent

            event = QAccessibleAnnouncementEvent(self, text)
            try:
                event.setPoliteness(QAccessible.AnnouncementPoliteness.Polite)
            except Exception:
                pass
            QAccessible.updateAccessibility(event)
        except Exception:
            # Older Qt, or a platform without the event: the label still says it.
            return

    def _announce_preview_ready(self) -> None:
        image = self.generated_image
        if image is None:
            return
        self.announce(tr("msg_preview_ready", image.size[0], image.size[1]))

    def _schedule_preview_announcement(self) -> None:
        """Wait until the edits stop before saying the preview is ready."""
        self.announce_timer.start()

    def on_render_failed(self, message: str) -> None:
        """A failed render says so once; it must not spam a dialog per keystroke."""
        say(f"[Error] Could not draw the preview: {message}")
        self.announce(tr("msg_render_failed", message))

    def on_image_processed(self, image: Image.Image, qimage: QImage, action: str) -> None:
        if self._closing or not image or not qimage:
            return

        self.generated_image = image
        pixmap = QPixmap.fromImage(qimage)
        self.image_preview.setPixmap(pixmap.scaled(
            self.image_preview.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        ))

        if action == "save":
            self.save_image(self.generated_image)
        elif action == "copy":
            clipboard = QGuiApplication.clipboard()
            clipboard.setImage(qimage)
            self.announce(tr("msg_image_copied"))
            if not self.generated_image.mode == 'RGBA' or self.background_type_combo.currentData() != "transparent":
                QMessageBox.information(self, tr("dialog_title_success"), tr("msg_image_copied"))
        else:
            self._schedule_preview_announcement()

    def update_preview_live(self, *args: Any, **kwargs: Any) -> None:
        """Coalesce a burst of changes into one render."""
        self.preview_timer.start()

    def generate_and_save_image(self) -> None:
        if not self.text_input.toPlainText():
            QMessageBox.warning(self, tr("dialog_title_warning"), tr("msg_enter_text"))
            return
        if self.background_type_combo.currentData() == "existing" and not self.loaded_image:
            QMessageBox.warning(self, tr("dialog_title_warning"), tr("msg_load_image_first"))
            return
        self._dispatch_thread("save")

    def copy_image_to_clipboard(self) -> None:
        if not self.text_input.toPlainText():
            QMessageBox.warning(self, tr("dialog_title_warning"), tr("msg_enter_text"))
            return
        if self.background_type_combo.currentData() == "existing" and not self.loaded_image:
            QMessageBox.warning(self, tr("dialog_title_warning"), tr("msg_load_image_first"))
            return
        self._dispatch_thread("copy")

    def create_image(self, text: str, background_type: str, img_dims: Tuple[int, int], bg_color: str, loaded_image: Optional[Image.Image], font_family: str, font_style: str, text_color: str, fit_to_width: bool, text_position: str, font_size: int = 120, for_preview: bool = False, enable_shadow: bool = False, enable_outline: bool = True) -> Optional[Image.Image]:
        if not text and not for_preview:
            return None

        base_image = None

        if background_type == "existing":
            if loaded_image:
                base_image = loaded_image.copy().resize(img_dims, Image.Resampling.LANCZOS).convert("RGBA")
            elif for_preview:
                return Image.new("RGB", img_dims, color="gray")
            else:
                return None
        elif background_type == "solid":
            base_image = Image.new("RGB", img_dims, color=color_value(bg_color))
        else: # Transparent
            base_image = Image.new("RGBA", img_dims, (255, 255, 255, 0))

        if text:
            return self.add_text_to_image(base_image, text, font_family, font_style, text_color, fit_to_width, text_position, font_size, enable_shadow, enable_outline)
        return base_image

    def add_text_to_image(self, image: Image.Image, text: str, font_family: str, font_style: str, text_color: str, fit_to_width: bool, text_position: str, font_size: int, enable_shadow: bool, enable_outline: bool = True) -> Image.Image:
        amiri_fallback_path = self.font_paths.get("regular")

        font_identifier = None
        if font_family == "Amiri":
            font_identifier = self.font_paths.get(font_style, amiri_fallback_path)
        else:
            # Pillow needs a file, not a family name, so the family is looked up
            # among the fonts that are really installed.
            font_identifier = fonts.resolve(font_family, font_style) or amiri_fallback_path

        draw = ImageDraw.Draw(image)

        if not Path(font_identifier).exists() and font_family == "Amiri":
             return image

        # A font without a glyph for a character draws an empty box, so the
        # font is swapped for one that has them all before anything is drawn.
        font_identifier = self._font_that_covers(font_identifier, text)

        if fit_to_width:
            self.draw_text_fit_to_width(draw, text, font_identifier, text_color, image.size, enable_shadow, enable_outline)
        else:
            self.draw_text_at_position(draw, text, font_identifier, text_color, image.size, text_position, font_size, enable_shadow, enable_outline)

        return image

    def _font_that_covers(self, font_identifier: str, text: str) -> str:
        """A font file that can draw every character in the text.

        The chosen font is kept when it has the glyphs. Otherwise the bundled
        Amiri is tried, then the bundled Cairo, then any installed font that
        has them all, and finally the font that is missing the fewest. This is
        what stops Arabic from being drawn as a row of boxes when a Latin-only
        font is picked, and it is decided from the font's character map rather
        than from the shape of a drawn box.
        """
        fallback = self.font_paths.get("regular")
        if not text or not font_identifier:
            return font_identifier or fallback
        try:
            missing = glyphs.missing_characters(font_identifier, text)
        except Exception:
            return font_identifier
        if not missing:
            return font_identifier

        candidates = [
            fallback,
            str(Path(FONTS_DIR) / "cairo" / "Cairo-Regular.ttf"),
        ]
        best = font_identifier
        best_missing = len(missing)
        for candidate in candidates:
            if not candidate or not Path(candidate).exists():
                continue
            try:
                candidate_missing = glyphs.missing_characters(candidate, text)
            except Exception:
                continue
            if not candidate_missing:
                return candidate
            if len(candidate_missing) < best_missing:
                best, best_missing = candidate, len(candidate_missing)
        installed = fonts.find_covering(text)
        if installed:
            return installed
        return best

    def draw_text_fit_to_width(self, draw: ImageDraw.ImageDraw, text: str, font_identifier: str, text_color: str, image_size: Tuple[int, int], enable_shadow: bool = False, enable_outline: bool = True) -> None:
        img_width, img_height = image_size
        margin = int(img_width * 0.05)
        target_width = img_width - (2 * margin)

        low_size = 10
        high_size = 1000
        best_size = low_size

        def fits(size: int) -> bool:
            """Both ways: a long word cannot be wrapped, so height alone is not enough."""
            try:
                candidate = ImageFont.truetype(font_identifier, size)
            except IOError:
                candidate = ImageFont.truetype(self.font_paths.get("regular"), size)
            wrapped = self.wrap_text(draw, text, candidate, target_width)
            shaped = get_display(arabic_reshaper.reshape(wrapped))
            left, top, right, bottom = draw.multiline_textbbox(
                (0, 0), shaped, font=candidate, align="center"
            )
            return (bottom - top) < (img_height - (2 * margin)) and (right - left) <= target_width

        while low_size <= high_size:
            mid_size = (low_size + high_size) // 2
            if fits(mid_size):
                best_size = mid_size
                low_size = mid_size + 1
            else:
                high_size = mid_size - 1

        try:
            font = ImageFont.truetype(font_identifier, best_size)
        except IOError:
            font = ImageFont.truetype(self.font_paths.get("regular"), best_size)

        wrapped_text = self.wrap_text(draw, text, font, target_width)
        reshaped_text = get_display(arabic_reshaper.reshape(wrapped_text))
        text_height = draw.multiline_textbbox((0,0), reshaped_text, font=font, align="center")[3]

        y = (img_height - text_height) / 2
        # The outline and the shadow go the other way from the text: dark on a
        # light colour, light on a dark one, which is what the Android app does.
        fill_color = color_value(text_color)
        stroke_color = "#000000" if is_light_color(text_color) else "#FFFFFF"
        # The phone offers the outline as a choice, so the desktop does too,
        # and it is as thick as the phone draws it for this size.
        outline_width = outline_width_for(best_size, enable_outline)
        
        if enable_shadow:
            shadow_color = (0, 0, 0, 128) if is_light_color(text_color) else (255, 255, 255, 128)
            draw.multiline_text((img_width/2 + 2, y + 2), reshaped_text, font=font, fill=shadow_color,
                                anchor="ma", align="center")
                                
        draw.multiline_text((img_width/2, y), reshaped_text, font=font, fill=fill_color,
                            anchor="ma", align="center", stroke_width=outline_width,
                            stroke_fill=stroke_color)

    def wrap_text(self, draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> str:
        lines = text.split('\n')
        wrapped_lines = []
        for line in lines:
            words = line.split()
            if not words:
                wrapped_lines.append('')
                continue

            current_line = words[0]
            for word in words[1:]:
                if draw.textlength(current_line + " " + word, font=font) <= max_width:
                    current_line += " " + word
                else:
                    wrapped_lines.append(current_line)
                    current_line = word
            wrapped_lines.append(current_line)
        return "\n".join(wrapped_lines)

    def draw_text_at_position(self, draw: ImageDraw.ImageDraw, text: str, font_identifier: str, text_color: str, image_size: Tuple[int, int], position: str, font_size: int, enable_shadow: bool = False, enable_outline: bool = True) -> None:
        margin = 20
        try:
            font = ImageFont.truetype(font_identifier, font_size)
        except IOError:
            font = ImageFont.truetype(self.font_paths.get("regular"), font_size)

        # Wrap text to fit image width
        wrapped_text = self.wrap_text(draw, text, font, image_size[0] - (2 * margin))
        reshaped_text = get_display(arabic_reshaper.reshape(wrapped_text))

        # Determine horizontal and vertical alignment from position
        if "left" in position:
            h_align = "left"
            anchor_h = "l"
        elif "right" in position:
            h_align = "right"
            anchor_h = "r"
        else:
            h_align = "center"
            anchor_h = "m"

        if "top" in position:
            anchor_v = "a"
            y = margin
        elif "bottom" in position:
            anchor_v = "d"
            y = image_size[1] - margin
        else: # Middle
            anchor_v = "m"
            y = image_size[1] / 2

        # Calculate X coordinate based on alignment
        if h_align == "left":
            x = margin
        elif h_align == "right":
            x = image_size[0] - margin
        else: # Center
            x = image_size[0] / 2

        anchor = anchor_h + anchor_v
        # The outline and the shadow go the other way from the text: dark on a
        # light colour, light on a dark one, which is what the Android app does.
        fill_color = color_value(text_color)
        stroke_color = "#000000" if is_light_color(text_color) else "#FFFFFF"
        # The phone offers the outline as a choice, so the desktop does too,
        # and it is as thick as the phone draws it for this size.
        outline_width = outline_width_for(font_size, enable_outline)
        
        if enable_shadow:
            shadow_color = (0, 0, 0, 128) if is_light_color(text_color) else (255, 255, 255, 128)
            draw.multiline_text((x + 2, y + 2), reshaped_text, font=font, fill=shadow_color,
                                anchor=anchor, align=h_align)
                                
        draw.multiline_text((x, y), reshaped_text, font=font, fill=fill_color,
                            anchor=anchor, align=h_align, stroke_width=outline_width,
                            stroke_fill=stroke_color)

    def closeEvent(self, event) -> None:
        """Stop the render thread before the window goes away.

        A QThread destroyed while it is running aborts the process, which is
        what closing during a preview used to do.
        """
        self._closing = True
        self.preview_timer.stop()
        self.processing_thread.cancel()
        if not self.processing_thread.wait(3000):
            self.processing_thread.terminate()
            self.processing_thread.wait(1000)
        super().closeEvent(event)

    def save_image(self, image: Image.Image) -> None:
        save_path, selected_filter = QFileDialog.getSaveFileName(self, tr("generate_and_save_button"), "generated_image.png", tr("file_dialog_filter"))
        if save_path:
            try:
                quality = self.image_quality_combo.currentData()

                # For JPG, ensure image is RGB and save with quality
                if save_path.lower().endswith((".jpg", ".jpeg")):
                    image = flatten_for_jpeg(image)
                    image.save(save_path, format="JPEG", quality=quality)
                else: # For PNG and others
                    image.save(save_path, quality=quality)

                self.announce(tr("msg_image_saved", save_path))
                QMessageBox.information(self, tr("dialog_title_success"), tr("msg_image_saved", save_path))
            except Exception as e:
                self.announce(tr("msg_could_not_save_image", e))
                QMessageBox.critical(self, tr("dialog_title_error"), tr("msg_could_not_save_image", e))

def say(message: str) -> None:
    """Write a line if there is anywhere to write it.

    A windowed build started without a console has no stdout at all, so a plain
    print raises there. Inside a Qt slot that exception stops the slot, which is
    how the smoke test came to run for ever instead of quitting: the print
    raised and the quit after it never ran.

    A test run can also name a file in IMAGETYPE_TEST_LOG, so a build that has
    no console can still be followed step by step from outside.
    """
    try:
        print(message, flush=True)
    except Exception:
        pass
    log_path = _test_log_path()
    if not log_path:
        return
    try:
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(message + "\n")
    except OSError:
        return


def run_self_test(window: "ImageTextEditorApp") -> int:
    """Draw a picture, save it in both formats, and read it back.

    The smoke test proves the window opens. This proves the part behind it
    works in the same build: Pillow draws, both file formats are written, and
    Qt can read them back, which is what shows the image plugins PyInstaller
    has to carry were not pruned away. It returns 0 when everything worked.
    """
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        for suffix, image_format in (("png", "PNG"), ("jpg", "JPEG")):
            target = Path(folder) / f"self-test.{suffix}"
            try:
                image = window.create_image(
                    text="ImageType\nاختبار",
                    background_type="solid",
                    img_dims=(400, 200),
                    bg_color="royalnavy",
                    loaded_image=None,
                    font_family="Amiri",
                    font_style="bold",
                    text_color="softivory",
                    fit_to_width=True,
                    text_position="center",
                )
                if image is None:
                    problems.append(f"{suffix}: nothing was drawn")
                    continue
                if image_format == "JPEG":
                    image = flatten_for_jpeg(image)
                image.save(target, format=image_format, quality=95)
                if not target.exists() or target.stat().st_size == 0:
                    problems.append(f"{suffix}: the file was not written")
                    continue
                with Image.open(target) as reopened:
                    reopened.load()
                    if reopened.format != image_format:
                        problems.append(f"{suffix}: saved as {reopened.format}")
                        continue
                # Qt's own reader, which is the plugin PyInstaller had to keep.
                if QImage(str(target)).isNull():
                    problems.append(f"{suffix}: Qt could not read the file back")
                    continue
                say(f"self-test: {suffix} {image.size[0]}x{image.size[1]} ok")
            except Exception as error:  # noqa: BLE001 - the reason is the report
                problems.append(f"{suffix}: {error}")

        # The update check is the only thing that uses requests. If the build
        # lost it, the program still starts and silently stops checking.
        try:
            import requests

            requests.Session()
            say("self-test: requests ok")
        except Exception as error:  # noqa: BLE001 - the reason is the report
            problems.append(f"requests: {error}")

        icon = Path(__file__).resolve().parent / "assets" / "icon_64.png"
        if icon.exists() and QPixmap(str(icon)).isNull():
            problems.append("the window icon could not be read")

    for problem in problems:
        say(f"self-test: {problem}")
    say("self-test: ok" if not problems else "self-test: failed")
    return 0 if not problems else 1


def main() -> None:
    # --smoke-test opens the window, waits one paint, prints a marker and exits
    # 0. CI and the release workflow use it to prove a freshly built artifact
    # really starts on a clean machine.
    arguments = sys.argv[1:]
    smoke_test = "--smoke-test" in arguments
    self_test = "--self-test" in arguments
    say("start: main entered")
    app = QApplication(sys.argv)
    say("start: application created")
    load_translations()
    say("start: translations loaded")
    # A modal warning in a test run would wait for a click nobody can give, so
    # the tests go ahead and report the problem through their exit code.
    if TRANSLATION_ERRORS and not (smoke_test or self_test):
        QMessageBox.warning(
            None,
            "ImageType",
            tr("msg_translations_missing", TRANSLATION_ERRORS[0]),
        )
    window = ImageTextEditorApp(check_updates=not (smoke_test or self_test))
    say("start: window built")
    window.show()
    if smoke_test or self_test:
        say("test: window shown")
    if self_test:
        # The exit code is what a build script can check: a windowed build on
        # Windows has no console to print to. The window is closed before the
        # process ends, because a render thread still running at that moment
        # takes the process down with it instead of letting it exit.
        code = run_self_test(window)
        say("self-test: closing the window")
        window.close()
        say(f"self-test: exiting with {code}")
        sys.exit(code)
    if smoke_test:

        def _finish_smoke_test() -> None:
            say("smoke-test: timer fired")
            window.close()
            say("smoke-test: window closed")
            app.quit()

        QTimer.singleShot(1500, _finish_smoke_test)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
