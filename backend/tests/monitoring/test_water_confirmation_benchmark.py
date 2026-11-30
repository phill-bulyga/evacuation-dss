from benchmarks.water_confirmation import station_for, trial


def test_paired_benchmark_uses_arrival_time_and_detects_false_confirmation() -> None:
    rise = trial(1, "delayed_peer", True, station_for("delayed_peer"))
    fault = trial(1, "delayed_peer", False, station_for("delayed_peer"))
    assert rise.initial_status == fault.initial_status == "unconfirmed_high"
    assert rise.first_confirmation_seconds is not None
    assert rise.first_confirmation_seconds >= 47
    assert fault.first_confirmation_seconds is None
    faulty_pair = trial(1, "false_peer_high", False, station_for("false_peer_high"))
    assert faulty_pair.first_confirmation_seconds is not None
