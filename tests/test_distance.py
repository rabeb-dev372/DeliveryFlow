import math

from core.distance import distance_matrix, haversine_m, road_distance_m, travel_minutes


def test_haversine_zero_and_symmetry():
    assert haversine_m(35.8, 10.6, 35.8, 10.6) == 0
    a = haversine_m(35.8256, 10.6369, 35.7770, 10.8260)
    b = haversine_m(35.7770, 10.8260, 35.8256, 10.6369)
    assert math.isclose(a, b)


def test_haversine_known_value():
    # 1 degré de latitude ≈ 111,2 km
    assert math.isclose(haversine_m(35.0, 10.0, 36.0, 10.0), 111_195, rel_tol=0.005)


def test_road_distance_uses_detour_and_is_int():
    base = road_distance_m(35.83, 10.60, 35.78, 10.82, detour=1.0)
    with_detour = road_distance_m(35.83, 10.60, 35.78, 10.82, detour=1.3)
    assert isinstance(with_detour, int)
    assert math.isclose(with_detour, base * 1.3, rel_tol=0.001)


def test_matrix_shape_diagonal_integers():
    pts = [(35.8, 10.6), (35.85, 10.62), (35.77, 10.82)]
    m = distance_matrix(pts)
    assert len(m) == 3 and all(len(r) == 3 for r in m)
    assert all(m[i][i] == 0 for i in range(3))
    assert all(isinstance(x, int) for r in m for x in r)
    assert m[0][1] == m[1][0]


def test_travel_time_continuous_and_increasing():
    assert travel_minutes(0) == 0
    prev = 0
    for d in range(500, 60_000, 500):
        t = travel_minutes(d)
        assert t >= prev
        prev = t
    # 30 km : 8 km à 30 km/h (16 min) + 22 km à 55 km/h (24 min) = 40 min
    assert travel_minutes(30_000) == 40
