import numpy as np
import pandas as pd

from src.pydpeet import split_df_by_blocks


def _df(ids):
    return pd.DataFrame({"ID": ids, "Test_Time[s]": np.arange(len(ids), dtype=float)})


class Test_split_df_by_blocks_df_filtered:
    def test_valid(self):
        df = _df([1, 1, 2, 2, 3, 3])
        result = split_df_by_blocks(df, [{"start_id": 1, "end_id": 2}, {"start_id": 3, "end_id": 3}])
        assert [r["Test_Time[s]"].tolist() for r in result] == [[0, 1, 2, 3], [4, 5]]

    def test_repeating_ids_use_first_start_and_last_end(self):
        df = _df([1, 2, 3, 1, 2, 3, 4])
        result = split_df_by_blocks(df, [{"start_id": 2, "end_id": 3}, {"start_id": 3, "end_id": 2}])
        assert [r.index.tolist() for r in result] == [[1, 2, 3, 4, 5], [2, 3, 4]]

    def test_missing_id_is_skipped(self):
        df = _df([1, 2, 3])
        result = split_df_by_blocks(
            df, [{"start_id": 9, "end_id": 2}, {"start_id": 1, "end_id": 9}, {"start_id": 1, "end_id": 1}]
        )
        assert [r.index.tolist() for r in result] == [[0]]

    def test_float_and_object_ids(self):
        blocks = [{"start_id": 1, "end_id": 2}]
        assert split_df_by_blocks(_df([1.0, 2.0, 3.0]), blocks)[0].index.tolist() == [0, 1]
        mixed = _df(np.array([1, "a", 2, None], dtype=object))  # not sortable -> per-block scan
        assert split_df_by_blocks(mixed, blocks)[0].index.tolist() == [0, 1, 2]

    def test_blocks_are_copies(self):
        df = _df([1, 1, 2])
        block = split_df_by_blocks(df, [{"start_id": 1, "end_id": 1}])[0]
        block.loc[0, "Test_Time[s]"] = -1.0
        assert df.loc[0, "Test_Time[s]"] == 0.0


class Test_split_df_by_blocks_blocks:
    def test_empty(self):
        assert split_df_by_blocks(_df([1, 2]), []) == []
