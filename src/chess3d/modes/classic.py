"""The existing three-board game: launching it just reveals the scene."""


def launch_3dc(app, tutorial: bool = False):
    app.home.resume_game()
    if tutorial:
        app._tut_start()
