from map.stop_map import cluster_stops

STOPS = [
    (40.4168, -3.7038, "09568", "Parada 1"),
    (40.4169, -3.7039, "09569", "Parada 2"),
    (40.5000, -3.9000, "09570", "Parada 3"),
]


def test_no_cluster_at_high_zoom():
    out = cluster_stops(STOPS, zoom=16, view_lat=40.4168, view_lon=-3.7038, view_span_deg=0.05)
    assert len(out) == 3
    assert all(c["count"] == 1 for c in out)


def test_clusters_at_low_zoom():
    out = cluster_stops(STOPS, zoom=10, view_lat=40.45, view_lon=-3.8, view_span_deg=1.5)
    assert sum(c["count"] for c in out) == 3
    assert any(c["count"] >= 2 for c in out)


def test_single_stop_not_clustered():
    out = cluster_stops([STOPS[0]], zoom=10, view_lat=40.4168, view_lon=-3.7038, view_span_deg=1.0)
    assert len(out) == 1
    assert out[0]["count"] == 1


def test_empty_stops():
    assert cluster_stops([], zoom=10, view_lat=40.4, view_lon=-3.7, view_span_deg=1.0) == []


def test_cluster_preserves_ids_and_names():
    out = cluster_stops(STOPS[:2], zoom=10, view_lat=40.4168, view_lon=-3.7038, view_span_deg=1.0)
    assert len(out) == 1
    assert set(out[0]["ids"]) == {"09568", "09569"}
    assert set(out[0]["names"]) == {"Parada 1", "Parada 2"}
