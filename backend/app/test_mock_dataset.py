from .main import get_mock_dataset


def test_mock_dataset_loads():
    data = get_mock_dataset(limit=5)

    assert "items" in data
    assert "count" in data
    assert data["count"] > 0
    assert data["count"] <= 5

    first = data["items"][0]
    assert "id" in first
    assert "text" in first
    assert "label" in first
