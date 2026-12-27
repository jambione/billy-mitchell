"""The console without picture and sound (`billy/systems/nes/bare.py`): on a cartridge of our own, and beside the emulator."""
import random

import pytest

from billy import config
from billy.abstractions import Step
from billy.games.metroid import samus
from billy.games.metroid.rom import ROM_FILE, Rom
from billy.systems.nes import bare
from billy.systems.nes.controller import DOWN, LEFT, RIGHT, UP
from billy.systems.nes.controller import START as START_BUTTON
from billy.systems.nes.system import NesSystem

# Counts pictures in $10 and $11, reads the pad into $12, and adds that up in $13.
START = """78 D8 A2 FF 9A A9 80 8D 00 20
           4C 0A 80"""                                                      # and there it waits, at $800A
EVERY_PICTURE = """48 E6 10 D0 02 E6 11  A9 01 8D 16 40 4A 8D 16 40
                   A2 08 AD 16 40 4A 26 12 CA D0 F7  A5 13 18 65 12 85 13 68 40"""


def cartridge(start: str = START, every_picture: str = EVERY_PICTURE, mapper: int = 0) -> bytes:
    code = bytes.fromhex(start)
    program = bytearray(code + bytes.fromhex(every_picture)).ljust(0x4000, b"\0")
    program[0x3FFA:0x4000] = (0x8000 + len(code)).to_bytes(2, "little") + b"\x00\x80\x00\x80"
    return b"NES\x1a" + bytes([1, 0, (mapper & 15) << 4, mapper & 0xF0]) + bytes(8) + bytes(program)


def switched_on(**how) -> bare.BareSession:
    console = bare.connect(cartridge(**how))
    if console is None:
        pytest.skip("no C compiler")
    console.restore(bytes(bare._State(pc=0x8000, s=0xFD, p=0x24)))
    return console


def test_a_program_runs_on_it():
    console, pictures, total = switched_on(), 0, 0
    dice = random.Random(1)
    for _ in range(100):
        frames, buttons = dice.randint(1, 9), dice.randint(0, 255)
        console.skim([Step(frames, buttons)])
        seen = int(f"{buttons:08b}"[::-1], 2)                               # the pad says one button after the other
        pictures, total = pictures + frames, (total + frames * seen) % 256
        ram = console.read_state().ram
        assert (ram[0x10] + 256 * ram[0x11], ram[0x12], ram[0x13]) == (pictures, seen, total)
    assert pictures > 256 and len(ram) == bare.MEMORY


def test_a_game_can_be_saved_and_gone_back_to():
    console = switched_on()
    console.skim([Step(5, 1)])
    saved, moves = console.clone_state(), [Step(7, 3), Step(2, 200)]
    console.send_plan(moves)
    after = console.clone_state()
    console.restore(saved)
    assert console.read_state().ram[0x10] == 5
    console.send_plan(moves)
    assert console.clone_state() == after != saved


@pytest.mark.parametrize("does, trouble", [("AD 15 40", "asks the sound chip"), ("02 EA EA", "isn't in the book"),
                                           ("AD 00 50", "isn't there"), ("8D 17 40", "interrupted")])
def test_what_it_cant_do_it_says(does, trouble):
    console = switched_on(start="A9 00 " + does + " 4C 05 80")
    with pytest.raises(bare.CantTell, match=trouble):
        console.skim([Step(1, 0)])


def test_what_isnt_a_saved_game_it_doesnt_take():
    with pytest.raises(bare.CantTell, match="saved"):
        switched_on().restore(b"no such thing" * 100)


def test_a_cartridge_it_doesnt_know_it_wont_take():
    assert bare.connect(cartridge(mapper=4)) is None


def test_without_a_compiler_there_is_none(monkeypatch, tmp_path):
    source = tmp_path / "bare.c"
    source.write_bytes(bare.SOURCE.read_bytes())
    monkeypatch.setattr(bare, "SOURCE", source)
    monkeypatch.setattr(bare.shutil, "which", lambda name: None)
    bare._built.cache_clear()
    try:
        assert bare.connect(cartridge()) is None
    finally:
        bare._built.cache_clear()


@pytest.mark.skipif(not ROM_FILE.exists(), reason="no cartridge")
def test_it_does_the_same_as_the_emulator():
    """What he finds out on the one he does on the other, so nothing may differ. And hurrying makes no difference either."""
    emulator, dice = samus.open_game(), random.Random(2)
    try:
        console = bare.connect(Rom.load().data)
        if console is None:
            pytest.skip("no C compiler")
        console.restore(emulator.clone_state())
        for n in range(300):
            move = [Step(8, dice.choice([0, 1, 1, 65, 129, 193, 2, 130, 16, 32, 64, 128]))]
            before = emulator.clone_state() if n % 20 == 0 else None
            emulator.skim(move)
            console.skim(move)
            ram = emulator.read_state().ram
            assert console.read_state().ram == ram, n
            if before:
                emulator.restore(before)
                emulator.send_plan(move)
                assert emulator.read_state().ram == ram
    finally:
        emulator.close()


ZELDA = config.ROMS_DIR / "zelda.nes"


@pytest.mark.skipif(not ZELDA.exists(), reason="no cartridge")
def test_it_does_the_same_while_the_picture_scrolls():
    """Zelda waits for the first sprite to touch something, and reads the picture while it is drawn."""
    emulator, dice = NesSystem("LegendOfZeldaPRG0-Nes", ram_size=bare.MEMORY, every_button=True).connect(), random.Random(1)
    try:
        emulator.wait_until_live()
        console = bare.connect(ZELDA.read_bytes())
        if console is None:
            pytest.skip("no C compiler")
        while emulator.read_state().ram[0x12] != 5:                         # until Link can move
            emulator.skim([Step(3, START_BUTTON), Step(20, 0)])
        console.restore(emulator.clone_state())
        rooms = set()
        for n in range(500):
            way = dice.choice([UP, DOWN, LEFT, RIGHT]) if n % 12 == 0 else way
            emulator.skim([Step(8, way)])
            console.skim([Step(8, way)])
            ram = emulator.read_state().ram
            rooms.add(ram[0xEB])
            assert console.read_state().ram == ram, n
        assert len(rooms) > 1
    finally:
        emulator.close()
