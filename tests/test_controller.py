"""Click handling shared by the front-ends (no engine or window needed)."""

from chess3d.controller import Controller
from chess3d.engine import Color, GameState, PieceType


class Recorder:
    def __init__(self) -> None:
        self.events: list[str] = []

    def play(self, event: str) -> None:
        self.events.append(event)


def make() -> tuple[Controller, Recorder]:
    sound = Recorder()
    return Controller(sound), sound


def piece_at(ctl: Controller, pos):
    return ctl.game.grid[pos]


def test_select_offers_moves_and_move_flips_turn() -> None:
    ctl, sound = make()
    pawn = piece_at(ctl, (1, 1, 4))
    ctl.click(piece_id=ctl.piece_id(pawn))
    assert ctl.selected is pawn
    assert (1, 3, 4) in ctl.selected_moves
    snap = ctl.snapshot()
    assert {'pos': [1, 3, 4], 'kind': 'move'} in snap['targets']
    ctl.click(square=(1, 3, 4), target=(1, 3, 4))
    assert pawn.pos == (1, 3, 4)
    assert ctl.game.to_move is Color.BLACK
    assert ctl.selected is None
    assert sound.events == ['select', 'move']
    assert ctl.snapshot()['last_move'] == {
        'id': ctl.piece_id(pawn),
        'from': [1, 1, 4],
        'to': [1, 3, 4],
    }


def test_clicking_the_enemy_inspects_without_moves() -> None:
    ctl, _ = make()
    enemy = piece_at(ctl, (1, 6, 4))
    ctl.click(piece_id=ctl.piece_id(enemy))
    snap = ctl.snapshot()
    assert ctl.selected is None and ctl.inspected is enemy
    assert snap['inspecting'] and snap['targets'] == []
    assert snap['card']['side'] == 'Black piece (not your turn)'


def test_empty_space_deselects_with_sound() -> None:
    ctl, sound = make()
    ctl.click(piece_id=ctl.piece_id(piece_at(ctl, (1, 1, 0))))
    ctl.click()
    assert ctl.selected is None
    assert sound.events[-1] == 'deselect'


def test_illegal_target_is_invalid() -> None:
    ctl, sound = make()
    ctl.click(piece_id=ctl.piece_id(piece_at(ctl, (1, 1, 0))))
    ctl.click(square=(1, 5, 5))
    assert ctl.selected is None
    assert sound.events[-1] == 'invalid'


def test_marker_wins_over_a_piece_in_front_unless_it_is_yours() -> None:
    ctl, _ = make()
    pawn = piece_at(ctl, (1, 1, 4))
    other = piece_at(ctl, (1, 1, 5))
    ctl.click(piece_id=ctl.piece_id(pawn))
    # Own piece in front of the marker: re-selects instead of moving...
    ctl.click(piece_id=ctl.piece_id(other), target=(1, 3, 4))
    assert ctl.selected is other
    # ...unless right-click goes through.
    ctl.click(piece_id=ctl.piece_id(pawn))
    ctl.click(piece_id=ctl.piece_id(other), target=(1, 3, 4), through=True)
    assert pawn.pos == (1, 3, 4)


def test_clicking_the_same_spot_cycles_through_pieces_behind() -> None:
    ctl, _ = make()
    a, b = piece_at(ctl, (1, 1, 0)), piece_at(ctl, (1, 1, 1))
    stack = [ctl.piece_id(a), ctl.piece_id(b)]
    ctl.click(piece_id=stack[0], stack=stack)
    assert ctl.selected is a and ctl.cycle_info == (1, 2)
    ctl.click(piece_id=stack[0], stack=stack, same_spot=True)
    assert ctl.selected is b and ctl.cycle_info == (2, 2)
    assert 'Click again' in ctl.snapshot()['card']['hint']
    ctl.click(piece_id=stack[0], stack=stack, same_spot=True)
    assert ctl.selected is a


def test_undo_and_new_game() -> None:
    ctl, sound = make()
    ctl.click(piece_id=ctl.piece_id(piece_at(ctl, (1, 1, 4))))
    ctl.click(target=(1, 3, 4), square=(1, 3, 4))
    assert ctl.snapshot()['can_undo']
    ctl.undo()
    assert ctl.game.to_move is Color.WHITE and not ctl.snapshot()['can_undo']
    assert sound.events[-1] == 'undo'
    ctl.new_game()
    assert sound.events[-1] == 'new_game'
    assert len(ctl.snapshot()['pieces']) == 96


def test_promotion_waits_for_a_choice() -> None:
    ctl, sound = make()
    game = ctl.game
    pawn = piece_at(ctl, (1, 1, 0))
    # Walk a white pawn to rank 6 so its next step promotes (clear the way).
    for target in [(1, 6, 0), (2, 6, 0), (0, 6, 0)]:
        victim = game.grid.pop(target, None)
        if victim:
            victim.captured = True
    game.grid.pop(pawn.pos)
    pawn.pos = (1, 6, 0)
    game.grid[pawn.pos] = pawn
    game._update_state()
    ctl.click(piece_id=ctl.piece_id(pawn))
    promo = [m for m in ctl.selected_moves.values() if m.to[1] == 7]
    assert promo, 'expected a promotion move'
    ctl.click(square=promo[0].to, target=promo[0].to)
    assert ctl.snapshot()['promotion'] and game.to_move is Color.WHITE
    ctl.click(piece_id=ctl.piece_id(pawn))  # modal: ignored
    ctl.choose_promotion(PieceType.PAWN)  # not promotable: ignored
    assert ctl.pending_promotion is not None
    ctl.choose_promotion(PieceType.QUEEN)
    assert pawn.type is PieceType.QUEEN
    assert game.state in (GameState.PLAYING, GameState.WHITE_WINS)
    assert 'promote' in sound.events or 'check' in sound.events or 'win' in sound.events


# ----------------------------------------------------------- computer opponent
def play_cpu(ctl: Controller) -> None:
    """Do what a front-end does: run the requested search and hand it back."""
    from chess3d.ai import choose_move

    assert ctl.cpu_busy and ctl.cpu_position is not None
    ctl.cpu_finish(ctl.cpu_job, choose_move(ctl.cpu_position, ctl.cpu_level))


def test_cpu_buttons_cycle_level_and_side() -> None:
    ctl, _ = make()
    assert ctl.snapshot()['cpu']['label'] == 'CPU Off'
    for _ in range(8):
        ctl.cycle_cpu_level()
    assert ctl.snapshot()['cpu']['label'] == 'CPU Lv 8'
    ctl.cycle_cpu_level()
    assert ctl.cpu_level is None
    assert ctl.snapshot()['cpu']['side_label'] == 'As Black'
    ctl.cycle_cpu_side()
    assert ctl.snapshot()['cpu']['side_label'] == 'As Both'


def test_cpu_replies_to_a_human_move_and_blocks_clicks_meanwhile() -> None:
    ctl, _ = make()
    ctl.cycle_cpu_level()  # level 1, plays Black
    pawn = piece_at(ctl, (1, 1, 4))
    ctl.click(piece_id=ctl.piece_id(pawn))
    ctl.click(square=(1, 3, 4), target=(1, 3, 4))
    assert ctl.cpu_busy
    assert ctl.snapshot()['status'] == 'Black (computer) is thinking...'
    ctl.click(piece_id=ctl.piece_id(piece_at(ctl, (1, 1, 0))))  # ignored while it thinks
    assert ctl.selected is None
    play_cpu(ctl)
    assert not ctl.cpu_busy and ctl.game.to_move is Color.WHITE
    assert ctl.snapshot()['status'] == 'White to move'


def test_stale_cpu_result_is_discarded() -> None:
    ctl, _ = make()
    ctl.cycle_cpu_level()
    ctl.cycle_cpu_side()
    ctl.cycle_cpu_side()  # Both -> White: the computer opens
    assert ctl.cpu_busy
    job = ctl.cpu_job
    ctl.new_game()  # cancels the search
    assert not ctl.cpu_busy
    ctl.cpu_finish(job, ((1, 1, 4), (1, 3, 4), None))
    assert ctl.game.to_move is Color.WHITE and not ctl.game.history


def test_undo_against_the_computer_takes_back_both_moves() -> None:
    ctl, _ = make()
    ctl.cycle_cpu_level()
    ctl.click(piece_id=ctl.piece_id(piece_at(ctl, (1, 1, 4))))
    ctl.click(square=(1, 3, 4), target=(1, 3, 4))
    play_cpu(ctl)
    assert len(ctl.game.history) == 2
    ctl.undo()
    assert not ctl.game.history and ctl.game.to_move is Color.WHITE


def test_computer_plays_both_sides_until_off() -> None:
    ctl, _ = make()
    ctl.cycle_cpu_level()
    ctl.cycle_cpu_side()  # Black -> Both
    for _ in range(4):
        play_cpu(ctl)
    assert len(ctl.game.history) == 4


# -------------------------------------------------------------------- tutorial
def test_tutorial_wrong_move_is_undone_and_right_move_unlocks_next() -> None:
    ctl, _ = make()
    ctl.tut_start()
    snap = ctl.snapshot()
    assert snap['tutorial']['title'] == 'The pawn' and snap['status'] == 'Tutorial 1/7'
    assert snap['epoch'] == 1 and not snap['can_undo']
    pawn = piece_at(ctl, (1, 1, 3))
    ctl.click(piece_id=ctl.piece_id(pawn))
    ctl.click(square=(1, 2, 3), target=(1, 2, 3))  # one step: not the goal
    assert pawn.pos == (1, 1, 3) and not ctl.tut_wait
    assert 'two-square leap' in ctl.snapshot()['tutorial']['feedback']
    ctl.click(piece_id=ctl.piece_id(pawn))
    ctl.click(square=(1, 3, 3), target=(1, 3, 3))
    tut = ctl.snapshot()['tutorial']
    assert ctl.tut_wait and tut['solved'] and tut['ok'] and tut['next_label'] == 'Next'
    ctl.click(piece_id=ctl.piece_id(pawn))  # board is frozen until Next
    assert ctl.selected is None
    ctl.tut_next()
    assert ctl.snapshot()['tutorial']['title'] == 'The rook' and not ctl.tut_wait


def test_tutorial_exit_restores_a_fresh_game() -> None:
    ctl, _ = make()
    ctl.cycle_cpu_level()
    ctl.tut_start()
    assert not ctl.cpu_busy
    ctl.tut_exit()
    snap = ctl.snapshot()
    assert snap['tutorial'] is None and len(snap['pieces']) == 96
    assert ctl.game.to_move is Color.WHITE
