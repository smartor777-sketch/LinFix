"""Экран «Справка»."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from ... import __version__
from ..i18n import _
from . import common


class HelpScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.box = common.screen_box(_("Справка"))

        about_button = common.button(_("О программе LinFix"), lambda _: self.show_about())
        about_button.set_halign(Gtk.Align.START)
        self.box.pack_start(about_button, False, False, 0)

    def show_about(self) -> None:
        dialog = Gtk.AboutDialog(transient_for=self.app.window, modal=True)
        dialog.set_program_name("LinFix")
        dialog.set_version(__version__)
        dialog.set_comments(_("LinFix — Linux-панель настройки и диагностики сетевого доступа"))
        dialog.set_website("https://github.com/smartor777-sketch/LinFix")
        dialog.set_website_label("github.com/smartor777-sketch/LinFix")
        dialog.set_license_type(Gtk.License.MIT_X11)
        dialog.set_copyright("© LinFix")
        logo = Gtk.Image.new_from_icon_name("linfix", Gtk.IconSize.DIALOG)
        if logo.get_icon_name():
            dialog.set_logo_icon_name("linfix")
        try:
            dialog.run()
        finally:
            dialog.destroy()
