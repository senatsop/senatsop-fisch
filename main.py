"""Entry point for Senatsop Fisch macro."""

from senatsop.input_win32 import set_dpi_aware
from senatsop.ui import SenatsopFischApp


def main() -> None:
    set_dpi_aware()
    app = SenatsopFischApp()
    app.mainloop()


if __name__ == "__main__":
    main()
