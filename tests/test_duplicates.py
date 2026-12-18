from backend.duplicate_detection import find_duplicates


def test_finds_similar_pairs_without_self_or_repeats(fixture_issues):
    pairs = find_duplicates(fixture_issues, 0.4)
    keys = [(p["a"], p["b"]) for p in pairs]
    assert (1, 2) in keys and (14, 15) in keys
    assert len(set(keys)) == len(keys) and all(a < b for a, b in keys)
    assert all(p["score"] >= 0.4 and p["terms"] and p["reason"].startswith("Potential duplicate") for p in pairs)


def test_threshold_and_edge_cases(fixture_issues):
    assert len(find_duplicates(fixture_issues, 0.3)) >= len(find_duplicates(fixture_issues, 0.6))
    assert find_duplicates([]) == [] and find_duplicates(fixture_issues[:1]) == []
    empty = [{"number": n, "title": "", "body": "", "state": "open"} for n in (1, 2)]
    assert find_duplicates(empty) == []
