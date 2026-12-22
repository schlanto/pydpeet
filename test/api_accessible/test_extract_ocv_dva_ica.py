import logging
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from pydpeet.res.res_for_unittests.res import Mocks
from src.pydpeet import extract_ocv_dva_ica

RESULT_COLUMNS = ["Capacity_Ah", "SOC", "dV_dQ", "dQ_dV", "DVA_ICA_type"]


@pytest.fixture
def base_args():
    """Provides a fresh dictionary of default arguments for every test."""
    return {
        "df_primitives": Mocks.Mock_extract_ocv_iocv.df_primitives.copy(),
        "config": Mocks.Mock_extract_ocv_iocv.config,
        "min_pause_length": Mocks.Mock_extract_ocv_iocv.min_pause_length,
        "min_loops": Mocks.Mock_extract_ocv_iocv.min_loops,
        "visualize": False,
    }


class Test_extract_ocv_dva_ica_df_primitives:
    def test_valid(self, base_args):
        result = extract_ocv_dva_ica(**base_args)
        assert isinstance(result, pd.DataFrame)
        assert all(col in result.columns for col in RESULT_COLUMNS)
        # Reference values of the Neware checkup test data (2 iOCV blocks)
        assert len(result) == 241
        assert result["DVA_ICA_type"].value_counts().to_dict() == {"Discharge": 122, "Charge": 119}
        valid = result["dV_dQ"].notna() & (result["dV_dQ"] != 0)
        np.testing.assert_allclose(result.loc[valid, "dQ_dV"], 1 / result.loc[valid, "dV_dQ"])

    def test_input_not_modified(self, base_args):
        original = base_args["df_primitives"].copy()
        extract_ocv_dva_ica(**base_args)
        pd.testing.assert_frame_equal(base_args["df_primitives"], original)

    def test_df_and_df_primitives(self, base_args):
        base_args["df"] = Mocks.Mock_extract_ocv_iocv.df.copy()
        with pytest.raises(ValueError, match="not both"):
            extract_ocv_dva_ica(**base_args)

    def test_none(self, base_args):
        base_args["df_primitives"] = None
        with pytest.raises(ValueError, match="No df_primitives"):
            extract_ocv_dva_ica(**base_args)


class Test_extract_ocv_dva_ica_df:
    def test_valid_and_input_not_modified(self, base_args):
        base_args["df_primitives"] = None
        base_args["df"] = Mocks.Mock_extract_ocv_iocv.df.copy()
        original = base_args["df"].copy()
        result = extract_ocv_dva_ica(**base_args)
        assert not result.empty
        assert set(result["DVA_ICA_type"].unique()) <= {"Charge", "Discharge", "Unknown"}
        pd.testing.assert_frame_equal(base_args["df"], original)


class Test_extract_ocv_dva_ica_config:
    def test_none(self, base_args):
        base_args["config"] = None
        with pytest.raises(ValueError, match="config"):
            extract_ocv_dva_ica(**base_args)

    def test_soc_overrides_equal_config(self, base_args):
        """Overrides with the config's own values must give the same result."""
        config = base_args["config"]
        expected = extract_ocv_dva_ica(**base_args)
        base_args["df_primitives"] = Mocks.Mock_extract_ocv_iocv.df_primitives.copy()
        base_args["config"] = replace(config, c_ref=1.0, max_voltage=5.0, min_voltage=1.0)
        result = extract_ocv_dva_ica(
            **base_args,
            soc_c_ref=config.c_ref,
            soc_max_voltage=config.max_voltage,
            soc_min_voltage=config.min_voltage,
        )
        pd.testing.assert_frame_equal(result, expected)

    def test_config_not_modified_by_overrides(self, base_args):
        config = base_args["config"]
        c_ref_before = config.c_ref
        extract_ocv_dva_ica(**base_args, soc_c_ref=1.0)
        assert config.c_ref == c_ref_before


class Test_extract_ocv_dva_ica_empty_result:
    def test_no_block_returns_empty_dataframe(self, base_args, caplog):
        base_args["min_loops"] = 10**6
        with caplog.at_level(logging.WARNING):
            result = extract_ocv_dva_ica(**base_args)
        assert isinstance(result, pd.DataFrame)
        assert result.empty
        assert all(col in result.columns for col in RESULT_COLUMNS)
        assert any("no iOCV block found" in record.message for record in caplog.records)


class Test_extract_ocv_dva_ica_deprecated_names:
    def test_min_pause_lenght(self, base_args):
        expected = extract_ocv_dva_ica(**base_args)
        base_args["df_primitives"] = Mocks.Mock_extract_ocv_iocv.df_primitives.copy()
        min_pause = base_args.pop("min_pause_length")
        with pytest.warns(DeprecationWarning, match="min_pause_length"):
            result = extract_ocv_dva_ica(**base_args, min_pause_lenght=min_pause)
        pd.testing.assert_frame_equal(result, expected)

    def test_savgol_window_lenght_percentage(self, base_args):
        expected = extract_ocv_dva_ica(**base_args, savgol=True, savgol_window_length_percentage=0.1)
        base_args["df_primitives"] = Mocks.Mock_extract_ocv_iocv.df_primitives.copy()
        with pytest.warns(DeprecationWarning, match="savgol_window_length_percentage"):
            result = extract_ocv_dva_ica(**base_args, savgol=True, savgol_window_lenght_percentage=0.1)
        pd.testing.assert_frame_equal(result, expected)
