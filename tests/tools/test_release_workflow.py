import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/release.yml"


def _itch_job() -> str:
    text = WORKFLOW.read_text(encoding="utf-8")
    match = re.search(r"^  itch:\n(.*?)(?=^  \S|\Z)", text, re.DOTALL | re.MULTILINE)
    assert match, "release.yml has no itch job"
    return match.group(1)


def test_workflow_has_no_pull_request_trigger():
    head = WORKFLOW.read_text(encoding="utf-8").split("\njobs:")[0]
    assert "pull_request" not in head


def test_itch_job_only_runs_for_tag_pushes_after_the_release():
    job = _itch_job()
    assert (
        "if: github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
        in job
    )
    assert re.search(r"needs: \[[^\]]*\brelease\b", job)


def test_itch_job_is_a_no_op_without_the_secret_or_target():
    job = _itch_job()
    assert "BUTLER_API_KEY: ${{ secrets.BUTLER_API_KEY }}" in job
    assert "ITCH_TARGET: ${{ vars.ITCH_TARGET }}" in job
    assert '[ -n "$BUTLER_API_KEY" ] && [ -n "$ITCH_TARGET" ]' in job
    # Every step after the gate waits for it, so the job succeeds without them.
    steps = job.split("\n      - ")[2:]
    assert steps
    for step in steps:
        assert "steps.gate.outputs.enabled == 'true'" in step, step


def test_itch_job_pushes_three_channels_with_the_tag_version():
    job = _itch_job()
    assert "for channel in windows linux mac" in job
    assert '"$ITCH_TARGET:$channel"' in job
    assert '--userversion "$VERSION"' in job
    assert "VERSION: ${{ needs.meta.outputs.version }}" in job
    assert "windows-x64.zip" in job and "linux-x86_64.tar.gz" in job
    assert "macos-arm64.zip" in job
    assert "setup.exe" not in job and ".AppImage" not in job
