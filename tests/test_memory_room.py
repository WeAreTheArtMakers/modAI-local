from modai.models import memory_room as mr

# This Mac on 26 Dec 2026 without a model. macOS reported 66% free.
VM = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                     3621.
Pages active:                                 330793.
Pages wired down:                             149102.
File-backed pages:                            235767.
Anonymous pages:                              425073.
Pages stored in compressor:                   762627.
Pages occupied by compressor:                 182576.
"""


def test_programs_do_not_count_as_room():
    row = mr.parse(VM)
    assert row["room"] == row["free"] + row["files"] == 56 + 3683
    assert row["programs"] == 6641 and row["stored"] == 11916


def test_a_start_that_needs_more_than_the_room_is_explained():
    row = mr.compare(mr.parse(VM), 4519)
    assert row["short"] == 4519 - 3739
    assert "4.4 GB" in mr.note(row) and "3.7 GB" in mr.note(row) and "0.8 GB" in mr.note(row)
    assert "4,4 GB" in mr.note(row, turkish=True)


def test_enough_room_or_missing_numbers_say_nothing():
    assert mr.note(mr.compare(mr.parse(VM), 3000)) is None
    assert mr.parse("no numbers") is None and mr.parse(VM.replace("Anonymous", "Other")) is None
    assert mr.compare(None, 4000) is None and mr.note(None) is None
