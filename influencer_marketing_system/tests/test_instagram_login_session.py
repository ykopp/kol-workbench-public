import json

from influencer_marketing_system.scripts.instagram_login_session import main


def test_instagram_login_check_can_emit_json_and_output_file(tmp_path, capsys):
    output_path = tmp_path / "ig_status.json"
    status = main(
        [
            "--user-data-dir",
            str(tmp_path / "missing_profile"),
            "--check",
            "--json",
            "--output",
            str(output_path),
        ]
    )

    captured = capsys.readouterr()
    stdout_data = json.loads(captured.out)
    file_data = json.loads(output_path.read_text(encoding="utf-8"))

    assert status == 1
    assert stdout_data["status"] == "needs_login"
    assert file_data == stdout_data
    assert file_data["platform"] == "instagram"
