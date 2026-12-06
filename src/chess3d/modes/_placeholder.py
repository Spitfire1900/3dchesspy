"""'Coming soon' screen shared by the mode stubs; Esc/click goes back home."""

from ursina import Button, Entity, Text, camera, color, destroy

from chess3d.app import BRASS_RGB, TEXT_DIM, TEXT_MAIN


class Placeholder(Entity):
    def __init__(self, app, title: str, note: str) -> None:
        super().__init__(parent=camera.ui)
        self.app = app
        Entity(parent=self, model='quad', color=color.rgb32(26, 8, 22), scale=(6, 4), z=1)
        panel = app._panel((0, 0), (0.7, 0.34))
        panel.parent = self
        Text(parent=panel, text=title, origin=(0, 0), y=0.08, z=-0.01, scale=2.6, color=TEXT_MAIN)
        Text(parent=panel, text='COMING SOON', origin=(0, 0), y=0.02, z=-0.01, scale=1.5,
             color=color.rgb32(*BRASS_RGB))  # fmt: skip
        Text(parent=panel, text=note, origin=(0, 0), y=-0.03, z=-0.01, scale=0.9, color=TEXT_DIM)
        back = Button(parent=panel, text='BACK TO HOME  [ESC]', scale=(0.3, 0.05), y=-0.1,
                      z=-0.02, color=color.rgba32(176, 122, 40, 255), text_color=TEXT_MAIN)  # fmt: skip
        back.on_click = self.back

    def back(self) -> None:
        self.app.home.show()

    def input(self, key: str) -> None:
        if key in ('escape', 'enter', 'return'):
            self.back()

    def teardown(self) -> None:
        destroy(self)


def show(app, title: str, note: str = 'This mode is still being built.'):
    return Placeholder(app, title, note).teardown
