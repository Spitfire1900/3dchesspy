"""Every tutorial lesson must be solvable, and its wrong answers recoverable."""

import pytest

from chess3d.engine import Color, Game, GameState, MoveKind, PieceType
from chess3d.standard.engine import Game as StandardGame
from chess3d.standard.tutorial import LESSONS as STANDARD_LESSONS
from chess3d.startrek.engine import TriDGame
from chess3d.startrek.tutorial import LESSONS as STARTREK_LESSONS
from chess3d.tutorial import LESSONS

ALL = [
    pytest.param(game, lesson, id=f'{name}-{lesson.title}')
    for name, game, lessons in (
        ('3dc', Game, LESSONS),
        ('standard', StandardGame, STANDARD_LESSONS),
        ('startrek', TriDGame, STARTREK_LESSONS),
    )
    for lesson in lessons
]


def moves(game):
    out = [m for p in game.pieces if p.color is Color.WHITE for m in game.legal_moves(p)]
    if isinstance(game, TriDGame):
        out += game.legal_board_moves()
    return out


@pytest.mark.parametrize(('make', 'lesson'), ALL)
def test_lesson_is_solvable_and_not_trivial(make, lesson):
    game = make()
    lesson.setup(game)
    assert game.state is GameState.PLAYING and not game.in_check
    wins, misses = 0, 0
    for index in range(len(moves(game))):
        lesson.setup(game)
        move = moves(game)[index]
        promotion = getattr(move, 'kind', None) is MoveKind.PROMOTION
        game.apply_move(move, promotion=PieceType.QUEEN if promotion else None)
        if lesson.goal(game, move):
            wins += 1
        else:
            misses += 1
            assert game.undo_move() and game.state is GameState.PLAYING
    assert wins >= 1 and misses >= 1


@pytest.mark.parametrize(('make', 'lesson'), ALL)
def test_lesson_has_text(make, lesson):
    assert lesson.title and lesson.text and lesson.retry and lesson.done
    assert all(len(line) <= 66 for line in lesson.text)
