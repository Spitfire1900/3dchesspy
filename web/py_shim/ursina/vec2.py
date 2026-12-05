class Vec2(tuple):
    def __new__(cls, x=0.0, y=0.0):
        return super().__new__(cls, (float(x), float(y)))
