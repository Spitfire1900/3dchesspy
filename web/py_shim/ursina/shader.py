"""Records a shader's GLSL so the browser build can reuse it verbatim."""


class Shader:
    GLSL = 'GLSL'

    def __init__(self, name='', language=None, vertex='', fragment='', default_input=None, **_):
        self.name = name
        self.vertex = vertex
        self.fragment = fragment
        self.default_input = dict(default_input or {})
