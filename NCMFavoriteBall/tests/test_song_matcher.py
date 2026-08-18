from app.models import Track
from app.song_matcher import choose_best


def test_exact_match_wins():
    track = Track("Apocalypse", "Cigarettes After Sex")
    songs = [
        {"id": 1, "name": "Apocalypse (Live)", "ar": [{"name": "Other"}]},
        {"id": 2, "name": "Apocalypse", "ar": [{"name": "Cigarettes After Sex"}]},
    ]
    best, score = choose_best(track, songs)
    assert best["id"] == 2
    assert score > 0.9
