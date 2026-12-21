from colab_mcp import logs, remote


def test_ffmpeg():
    line = "Duration: 00:02:00.00\nframe= 15 fps=20 time=00:01:00.00 speed=2x"
    assert logs.summary(line) == {
        "frame": 15,
        "fps": 20,
        "encoded_seconds": 60,
        "speed": 2,
        "percent": 50,
        "eta_seconds": 30,
    }
    assert logs.summary("out_time=00:00:10.0\nspeed=0x") == {
        "encoded_seconds": 10,
        "speed": 0,
    }
    assert logs.compact("a\na\nWARNING\nWARNING", True) == "WARNING [x2]"


def test_incremental(tmp_path, monkeypatch):
    monkeypatch.setattr(remote, "ROOT", tmp_path)
    (tmp_path / "job").mkdir()
    (tmp_path / "job" / "output.log").write_bytes(b"a\nbb\n")
    a = remote.read_log("job", 0, 3)
    b = remote.read_log("job", a["next_offset"], 3)
    assert a["text"] + b["text"] == "a\nbb\n"
    assert remote.read_log("job", b["next_offset"], 3)["text"] == ""


def test_final_frame_precedes_end():
    assert logs.summary("out_time=00:00:01.9\nprogress=end\n", 2)["percent"] == 100
