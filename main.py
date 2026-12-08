"""Run the desktop app, or its isolated download process."""

import sys


def main() -> None:
    # Keep Qt out of the worker. This entry point also works in a frozen app.
    if sys.argv[1:2] == ["--worker"]:
        if sys.argv[2:3] == ["--instagram-photos"]:
            from downloader.photos import download_photos

            download_photos(*sys.argv[3:])
            return

        from yt_dlp import main as download

        download(sys.argv[2:])
        return


    from PySide6.QtWidgets import QApplication

    from downloader.window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Downloader")
    app.setOrganizationName("Downloader")
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    if sys.argv[1:2] == ["--check-build"]:
        from downloader.build_check import check_bundle

        app.processEvents()
        check_bundle()
        window.close()
        return
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
