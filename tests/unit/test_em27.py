import os
import tempfile

import pytest

import tum_esm_utils


@pytest.mark.order(4)
@pytest.mark.skipif(os.name != "posix", reason="Not supported on Windows")
def test_detect_corrupt_ifgs() -> None:
    """create a temporary directory with a file that
    is not an interferogram at all"""

    with tempfile.TemporaryDirectory() as tmpdir:
        assert len(tum_esm_utils.em27.detect_corrupt_opus_files(tmpdir)) == 0
        test_file_name = os.path.join(tmpdir, "test_ifg")
        with open(test_file_name, "w") as f:
            f.write("corrupt interferogram")
        assert set(tum_esm_utils.em27.detect_corrupt_opus_files(tmpdir).keys()) == {"test_ifg"}

    detection_results = tum_esm_utils.em27.detect_corrupt_opus_files(
        tum_esm_utils.files.rel_to_abs_path("../data/ifgs")
    )
    assert set(detection_results.keys()) == set(
        [
            "md20220409s0e00a.0199",
            "md20220409s0e00a.0200",
            "md20220409s0e00a.0198.json",
        ]
    )


@pytest.mark.order(3)
@pytest.mark.quick
def test_proffast_multipliers() -> None:
    # first row of tests/data/proffast/comb_invparms_ma_SN061_210329-210329.csv
    o2 = 4.35049e28 * tum_esm_utils.em27.PROFFAST_MULTIPLIERS["O2"]
    # dry air holds 20.95 % oxygen; its column follows from the ground pressure (969.22 hPa)
    expected_o2 = 0.2095 * 96922 / (9.80665 * 0.0289647)
    assert abs(o2 / expected_o2 - 1) < 0.03


@pytest.mark.order(3)
@pytest.mark.quick
def test_load_proffast2_result() -> None:
    input_dir = tum_esm_utils.files.rel_to_abs_path("../data/proffast")
    files = [f for f in os.listdir(input_dir) if f.startswith("comb_inv") and f.endswith(".csv")]
    for f in files:
        df = tum_esm_utils.em27.load_proffast2_result(os.path.join(input_dir, f))
        assert len(df) > 2
        assert "UTC" in df.columns
        assert "XCO2" in df.columns
