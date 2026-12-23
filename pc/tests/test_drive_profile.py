from drive_profile import LOOP_SECONDS, MAX_RPM, profile_at
from telemetry import GEAR_NEUTRAL

STEP = 1.0 / 120.0
SAMPLES = [profile_at(i * STEP) for i in range(int(LOOP_SECONDS / STEP))]


def test_reaches_200_mph():
    assert max(s.speed_mph for s in SAMPLES) >= 200.0
    assert max(s.speed_mph for s in SAMPLES) <= 200.0 + 1e-9


def test_shifts_through_all_gears_in_order():
    gears = [s.gear for s in SAMPLES]
    ups = []
    for g in gears:
        if g > 0 and (not ups or g != ups[-1]):
            ups.append(g)
        if ups == [1, 2, 3, 4, 5, 6]:
            break
    assert ups == [1, 2, 3, 4, 5, 6]


def test_rpm_never_exceeds_max_and_crosses_shift_flash():
    assert all(0 <= s.rpm <= MAX_RPM for s in SAMPLES)
    assert max(s.rpm for s in SAMPLES) >= 0.95 * MAX_RPM


def test_starts_and_returns_to_neutral_with_menu_segment():
    assert SAMPLES[0].gear == GEAR_NEUTRAL and SAMPLES[0].race_on
    assert any(not s.race_on for s in SAMPLES)
    late = SAMPLES[len(SAMPLES) * 9 // 10:]
    assert any(s.gear == GEAR_NEUTRAL and s.race_on and s.speed_mph == 0 for s in late)
    assert not SAMPLES[-1].race_on


def test_deterministic_and_loops():
    assert profile_at(12.345) == profile_at(12.345)
    assert profile_at(12.345) == profile_at(12.345 + LOOP_SECONDS)
    assert 30 < LOOP_SECONDS < 60
