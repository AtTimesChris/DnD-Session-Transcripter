import sys
from PySide6.QtWidgets import QApplication, QMessageBox
from .config import load_config, ensure_directories, let_this_program_save, APP_NAME, APP_VERSION
from .logger import configure_logging, qt_message_handler
from PySide6.QtCore import qInstallMessageHandler
from .database import Database
from .main_window import MainWindow

def could_not_start(exc, db_path, config):
    return (f"Local SessionKeeper could not start:\n{exc}\n\nNothing was changed. The log says more:\n{config['logs_dir']}\n\nYour data: {db_path}\n"
            f"Copies of it: {config.get('backups_dir')}" + (f"\nand {config['backup_folder']}" if config.get("backup_folder") else "") +
            "\n\nHow to put a copy back is in README.md, under “Put a backup back”.")


def go_on_without_settings(fault):
    """v2.153: one typing mistake in config.json put every setting back without a word. -> True to go on with the standard settings."""
    from .config import app_root
    return QMessageBox.warning(None, APP_NAME, f"The settings file cannot be read:\n{app_root() / 'config.json'}\n\n{fault}\n\n"
                               "Close: put the mistake right in that file (or copy the newest file from backups\\settings over it) and start again.\n"
                               "Ignore: go on with the standard settings. Your folders, backup folder and colours are then not the ones you chose, and "
                               "nothing you change in the settings is saved. The file stays as it is.",
                               QMessageBox.Close | QMessageBox.Ignore, QMessageBox.Close) == QMessageBox.Ignore


def main():
    config = load_config()
    ensure_directories(config)
    logger = configure_logging(config["logs_dir"])
    logger.info("Starting %s v%s", APP_NAME, APP_VERSION)
    from . import config as settings
    if settings.fault:
        logger.error("config.json cannot be read: %s", settings.fault)
    told, screen = set(), []   # screen: the main window, once it is there
    def log_uncaught(exc_type, exc_value, exc_traceback):
        logger.critical("Uncaught application exception", exc_info=(exc_type, exc_value, exc_traceback))
        try:   # v2.153: a button that failed did nothing and said nothing
            import threading
            what = f"{exc_type.__name__}: {exc_value}"
            if screen and what not in told and threading.current_thread() is threading.main_thread():
                told.add(what); screen[0]._notify_main(f"Something went wrong and was not done ({what[:200]}). The log has the details.")
        except Exception:
            pass
    sys.excepthook = log_uncaught
    try:   # v2.83: a crash inside Qt or the audio driver leaves its place in the log too (it only stopped before)
        import faulthandler
        faulthandler.enable(sys.__stderr__)
    except Exception:
        pass
    qInstallMessageHandler(qt_message_handler)
    from . import icon
    icon.set_app_id()   # v2.80.1: the taskbar groups the window with the desktop shortcut (same AppUserModelID)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    try:
        from PySide6.QtGui import QIcon
        ico = icon.ensure_icon(config["data_dir"])
        if ico:
            app.setWindowIcon(QIcon(ico))   # v2.80.1: the d20 on every window and the taskbar button
    except Exception:
        logger.exception("Could not set the d20 icon")
    from .wheel_guard import install as install_wheel_guard
    install_wheel_guard(app)   # v2.46: the wheel never changes a closed dropdown list
    from . import theme
    theme.configure(config); theme.apply_app_theme(app, config.get("app_theme", "system"))   # v2.47: View → Colours…
    from .window_state import configure as configure_window_state
    configure_window_state(f"{config['data_dir']}/window_state.ini")   # v2.46.1: windows open where you left them
    from . import text_size
    text_size.apply(app)   # v2.80: View → Text size
    from . import one_copy   # v2.83: before anything opens the database
    only = one_copy.OneCopy(config["data_dir"])
    state = only.claim()
    if state == one_copy.SHOWN:
        logger.info("Already open: its window was brought to the front; this second start ends")
        return
    if state == one_copy.SILENT:
        logger.warning("Already open, but it does not answer")
        if QMessageBox.question(None, APP_NAME, "Local SessionKeeper is open already, but it does not answer: it may still be busy, or it hangs.\n\n"
                                "Two copies at once can overwrite each other's work. Wait a moment and try again, or end the old one in Task Manager "
                                "first.\n\nOpen a second copy anyway?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
    if settings.fault and not go_on_without_settings(settings.fault):
        logger.info("Closed: config.json is to be put right first")
        only.release(); return
    from . import busy
    busy.remember_in(f"{config['data_dir']}/busy_times.json")   # v2.150: how long each step takes on this PC, for the busy windows
    db_path = f"{config['data_dir']}/localsessionkeeper.sqlite3"
    note = ""
    try:   # v2.82 (N153): before this version can change any table
        from .run_checks import copy_before_new_version
        from .background import run_blocking_in_thread   # v2.92: it took 6 seconds with nothing on the screen; the note comes after 0.3 s
        app.setQuitOnLastWindowClosed(False)
        try:
            kept, note = run_blocking_in_thread(copy_before_new_version, db_path, config.get("backups_dir", "backups"), APP_VERSION, f"{config['data_dir']}/last_version.txt",
                                                label=f"First start of v{APP_VERSION}: keeping a copy of the database first. This takes a few seconds…")
        finally:
            app.setQuitOnLastWindowClosed(True)
        if kept:
            logger.info("Database copy kept before v%s: %s", APP_VERSION, kept)
        elif note:
            logger.warning(note)
    except Exception:
        logger.exception("Database copy before the new version failed")
        note = "The database copy before this version could not be made: see the log."
    try:
        db = Database(db_path)
        let_this_program_save()   # v2.86: nothing else may write config.json
        window = MainWindow(db, config, logger)
    except Exception as exc:   # v2.153: started from the shortcut, nothing at all appeared
        logger.critical("The program could not start", exc_info=True)
        only.release()
        QMessageBox.critical(None, APP_NAME, could_not_start(exc, db_path, config))
        sys.exit(1)
    screen.append(window)
    let_this_program_save(window._notify_main)
    window.show()
    only.on_show(lambda: one_copy.to_front(window))
    only.on_phone(window.phone_called)   # v2.145: the phone's link was opened

    def look_after_the_watcher():
        try:
            from . import phone_door
            from .config import app_root
            if phone_door.look_after(phone_door.settings_file(config["data_dir"]), app_root()):
                logger.info("Phone link: the watcher was started afresh")
        except Exception:
            logger.exception("Phone link: the watcher")
    import threading
    threading.Thread(target=look_after_the_watcher, daemon=True, name="phone link").start()
    if note:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, lambda: window._notify_main(note))

    def shutdown():
        try:
            from .points_window import finish_running
            finish_running()   # v2.86: a model on this PC that was still asked something
            from .other_readings import finish_all
            finish_all()   # v2.90: Whisper of Other readings
        except Exception:
            logger.exception("Shutdown: a model on this PC")
        try:
            db.checkpoint()
            db.close()
            logger.info("Application shutdown complete")
        except Exception:
            logger.exception("Shutdown error")
        only.release()

    app.aboutToQuit.connect(shutdown)
    code = app.exec()
    sys.exit(code)

if __name__ == "__main__":
    main()
