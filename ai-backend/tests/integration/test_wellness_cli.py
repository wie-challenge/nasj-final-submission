from pathlib import Path

from nasj_ai.wellness.datasets.cli import main
from nasj_ai.wellness.datasets.storage import verify_release


def test_cli_generate_validate_verify_and_summary_offline(tmp_path: Path) -> None:
    cfg_path = Path("configs/wellness/synthetic.yaml")
    out_dir = tmp_path / "synthetic_out"

    rc = main(
        [
            "generate",
            "--config",
            str(cfg_path),
            "--output",
            str(out_dir),
            "--version",
            "v0.1.0",
            "--seed",
            "42",
        ]
    )
    assert rc == 0

    act_dir = out_dir / "activity" / "v0.1.0"
    phys_dir = out_dir / "physiological" / "v0.1.0"
    assert (act_dir / "manifest.json").exists()
    assert (phys_dir / "manifest.json").exists()

    assert main(["validate", "--path", str(act_dir)]) == 0
    assert main(["verify", "--path", str(act_dir)]) == 0
    assert main(["summary", "--path", str(act_dir)]) == 0

    assert main(["validate", "--path", str(phys_dir)]) == 0
    assert main(["verify", "--path", str(phys_dir)]) == 0
    assert main(["summary", "--path", str(phys_dir)]) == 0

    # Reproducibility check with identical seed into a second directory
    out_dir_2 = tmp_path / "synthetic_out_2"
    assert (
        main(
            [
                "generate",
                "--config",
                str(cfg_path),
                "--output",
                str(out_dir_2),
                "--version",
                "v0.1.0",
                "--seed",
                "42",
            ]
        )
        == 0
    )
    m1 = verify_release(act_dir)
    m2 = verify_release(out_dir_2 / "activity" / "v0.1.0")
    assert m1.num_records == m2.num_records
    assert m1.label_distribution == m2.label_distribution
    assert m1.config_checksum == m2.config_checksum
