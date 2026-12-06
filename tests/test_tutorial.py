"""Every tutorial lesson must be solvable, and its wrong answers recoverable."""

import pytest

from chess3d.engine import Color, Game, GameState, PieceType
from chess3d.tutorial import LESSONS


def moves(game):
    return [m for p in game.pieces if p.color is Color.WHITE for m in game.legal_moves(p)]


@pytest.mark.parametrize('lesson', LESSONS, ids=lambda lesson: lesson.title)
def test_lesson_is_solvable_and_not_trivial(lesson):
    game = Game()
    lesson.setup(game)
    assert game.state is GameState.PLAYING and not game.in_check
    wins, misses = 0, 0
    for move in moves(game):
        lesson.setup(game)
        piece = game.grid[move.frm]
        game.apply_move(game.find_move(piece, move.to), promotion=PieceType.QUEEN)
        if lesson.goal(game, move):
            wins += 1
        else:
            misses += 1
    assert wins >= 1 and misses >= 1


@pytest.mark.parametrize('lesson', LESSONS, ids=lambda lesson: lesson.title)
def test_lesson_has_text(lesson):
    assert lesson.title and lesson.text and lesson.retry and lesson.done
    assert all(len(line) <= 66 for line in lesson.text)
