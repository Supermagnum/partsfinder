from partsfinder.packages import allowed_packages, normalize_package_code, package_area


def test_1111_allows_nearest_larger_only():
    assert allowed_packages("1111") == ["1111", "1210", "1812"]


def test_0402_allows_next_two_by_area():
    # 0402 area=0.5; larger: 0603=1.28, 0805=2.5, …
    assert allowed_packages("0402") == ["0402", "0603", "0805"]


def test_never_smaller():
    allowed = allowed_packages("0805")
    min_area = package_area("0805")
    for code in allowed:
        assert package_area(code) >= min_area - 1e-12
    assert "0603" not in allowed
    assert "0402" not in allowed


def test_normalize_package():
    assert normalize_package_code("0402 (1005 Metric)") == "0402"
    assert normalize_package_code("C0603") == "0603"
    assert normalize_package_code("0603x4") == "0603"
