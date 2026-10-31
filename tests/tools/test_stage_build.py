from tools import stage_build


def test_stage_build_copies_audio(tmp_path, monkeypatch):
    monkeypatch.setattr(stage_build, "DEST", tmp_path / "app")
    stage_build.main()
    staged = tmp_path / "app/assets/audio"
    assert (staged / "sfx.json").is_file() and (staged / "music.json").is_file()


def test_staged_app_loads_its_music_from_another_directory(tmp_path, monkeypatch):
    """The staged copy finds its own audio, whatever the working directory is."""
    import subprocess
    import sys

    staged = tmp_path / "app"
    monkeypatch.setattr(stage_build, "DEST", staged)
    stage_build.main()
    code = (
        "import sys, pyxel\n"
        f"sys.path.insert(0, {str(staged)!r})\n"
        "pyxel.init(64, 64, headless=True)\n"
        "from echo_shift.ui.audio import Audio\n"
        "audio = Audio()\n"
        "print(sorted(audio.music), audio.enabled)\n"
    )
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=elsewhere,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    expected = ["clear_sting", "final", "play_calm", "play_replay", "title"]
    assert result.stdout.strip() == f"{expected} True"
