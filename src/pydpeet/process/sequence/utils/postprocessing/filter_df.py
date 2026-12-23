import logging
import operator
from collections.abc import Callable
from functools import reduce
from typing import Any

import pandas as pd

from pydpeet.utils.guardrails import _guardrail_boolean, _guardrail_dataframe


def filter_df(
    df_segments_and_sequences: pd.DataFrame,
    df_primitives: pd.DataFrame,
    rules: list[str],
    standard_columns: list[str],
    combine_op: str = "xor",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Filter the segments and sequences DataFrames and create separate standard and non-standard DataFrames.

    Args:
        df_segments_and_sequences (pd.DataFrame): DataFrame containing segments and sequences data.
        df_primitives (pd.DataFrame): DataFrame containing primitive data.
        rules (list[str]): List of column names to filter on.
        standard_columns (list[str]): List of column names to be included in the standard DataFrame.
        combine_op (str): Combine operation ("and", "or", "xor", "not") to use for filtering. Default is "xor".

    Returns:
        tuple[pd.DataFrame, pd.DataFrame]: Filtered DataFrame and filtered IDs.

    Raises:
        ValueError: If combine_op is not one of the supported operations.
        KeyError: If a rule column is not present in df_segments_and_sequences.
    """
    # Map string to actual function
    comb_funcs: dict[str, Callable[..., Any]] = {
        "and": operator.and_,
        "or": operator.or_,
        "xor": operator.xor,
        "not": operator.not_,
    }
    if combine_op not in comb_funcs:
        raise ValueError(f"combine_op must be one of {list(comb_funcs)}")

    if not rules:
        # No filtering, use all IDs
        df_filtered_IDs = df_segments_and_sequences["ID"].values
    else:
        # build list of boolean Series for each rule
        masks: list[pd.Series] = []
        for col in rules:
            if col not in df_segments_and_sequences:
                raise KeyError(f"column {col!r} not in DataFrame")
            masks.append(operator.ne(df_segments_and_sequences[col], 0))

        # combine masks with selected operator
        combined_mask = reduce(comb_funcs[combine_op], masks)
        df_filtered_IDs = df_segments_and_sequences[combined_mask]["ID"].values

    # Create standard and non-standard dataframes
    df_standard = df_primitives[standard_columns + ["ID"]]
    df_non_standard = df_primitives[
        [col for col in df_primitives.columns if col not in standard_columns + ["Power[W]"]]
    ]

    # Nullify non-standard rows not in filtered IDs
    mask = ~df_non_standard["ID"].isin(df_filtered_IDs)
    cols_to_null = [col for col in df_non_standard.columns if col != "ID"]
    df_non_standard.loc[mask, cols_to_null] = None
    df_non_standard.loc[mask, "Variable"] = "Filtered"

    # Combine standard and non-standard
    df_filtered = pd.concat([df_standard, df_non_standard.drop(columns="ID")], axis=1)

    return df_filtered, df_filtered_IDs


def return_or_print_blocks(
    df_filtered: pd.DataFrame,
    filtered_IDs: pd.Series | list | set | tuple,
    print_blocks: bool = True,
) -> None | list[dict]:
    """
    Split df_filtered into blocks based on unfiltered rows and return a list of blocks.
    Each block includes all rows from start_id to end_id (inclusive), even if IDs repeat.

    Args:
        df_filtered (pd.DataFrame): DataFrame containing ID and Test_Time[s] columns.
        filtered_IDs (pd.Series | list | set | tuple): IDs to filter on.
        print_blocks (bool, optional): Whether to print the blocks. Defaults to True.

    Returns:
        None | list[dict]: List of blocks, each containing start_id, end_id, start_time, and end_time.
        If print_blocks is True, returns None.
    """
    import numpy as np

    # Ensure IDs are in a fast lookup structure
    filtered_IDs_set = set(filtered_IDs)

    # Convert necessary columns to arrays
    ids = df_filtered["ID"].values
    testtimes = df_filtered["Test_Time[s]"].values
    is_filtered = df_filtered["Variable"].values == "Filtered"

    # Boolean mask for unfiltered rows
    unfiltered_mask = np.isin(ids, list(filtered_IDs_set)) & ~is_filtered

    # Find block boundaries (diff between 0/1 in mask)
    block_edges = np.diff(unfiltered_mask.astype(int))
    starts = np.where(block_edges == 1)[0] + 1
    ends = np.where(block_edges == -1)[0]

    # Edge case: starts/ends at beginning or end
    if unfiltered_mask[0]:
        starts = np.insert(starts, 0, 0)
    if unfiltered_mask[-1]:
        ends = np.append(ends, len(unfiltered_mask) - 1)

    blocks = []
    for i, (start_idx, end_idx) in enumerate(zip(starts, ends, strict=False), start=-1):
        start_id = ids[start_idx]
        end_id = ids[end_idx]
        start_time = testtimes[start_idx]
        end_time = testtimes[end_idx]
        if print_blocks:
            logging.info("-" * 40)
            logging.info(f"Block {i + 1}:")
            logging.info(f"  Start ID: {start_id}, Test_Time[s]: {start_time}")
            logging.info(f"  End ID:   {end_id}, Test_Time[s]: {end_time}")
            logging.info("-" * 40)

        blocks.append(
            {
                "start_id": start_id,
                "end_id": end_id,
                "start_time": start_time,
                "end_time": end_time,
            }
        )

    return blocks


def split_df_by_blocks(
    df_filtered: pd.DataFrame,
    blocks: list[dict],
) -> list[pd.DataFrame]:
    """
    Split df_filtered into multiple DataFrames per block.

    Each block includes all rows from start_id to end_id (inclusive), even if IDs repeat.

    Args:
        df_filtered (pd.DataFrame): DataFrame to split.
        blocks (list[dict]): List of dictionaries where each dictionary contains the keys:
            - start_id (int): ID of the start of the block.
            - end_id (int): ID of the end of the block.

    Returns:
        list[pd.DataFrame]: List of DataFrames per block.
    """
    import numpy as np

    dfs_per_block: list[pd.DataFrame] = []
    if not blocks:
        return dfs_per_block
    ids = df_filtered["ID"].values

    # First and last row position of every ID, computed once (O(N log N)) instead of scanning the whole ID
    # array for every block (O(blocks x N)). A block starts at the FIRST row of start_id and ends at the LAST
    # row of end_id, also if IDs repeat.
    try:
        unique_ids, first_positions = np.unique(ids, return_index=True)
        last_positions = len(ids) - 1 - np.unique(ids[::-1], return_index=True)[1]
    except TypeError:  # IDs that cannot be sorted (mixed object types): per-block scan as before
        unique_ids = None

    def _positions(start_id, end_id):
        if unique_ids is None:
            start_positions = (ids == start_id).nonzero()[0]
            end_positions = (ids == end_id).nonzero()[0]
            if len(start_positions) == 0 or len(end_positions) == 0:
                return None, None
            return start_positions[0], end_positions[-1]
        found = []
        for id_value, positions in ((start_id, first_positions), (end_id, last_positions)):
            k = np.searchsorted(unique_ids, id_value)
            found.append(positions[k] if k < len(unique_ids) and unique_ids[k] == id_value else None)
        return found[0], found[1]

    for block in blocks:
        start_idx, end_idx = _positions(block["start_id"], block["end_id"])

        if start_idx is None or end_idx is None:
            continue  # skip if not found

        df_block = df_filtered.iloc[start_idx : end_idx + 1].copy()
        dfs_per_block.append(df_block)

    return dfs_per_block


def filter_and_split_df_by_blocks(
    df_segments_and_sequences: pd.DataFrame,
    df_primitives: pd.DataFrame,
    rules: list[str],
    combine_op: str = "or",
    print_blocks: bool = False,
    also_return_filtered_df: bool = True,
) -> tuple[list[pd.DataFrame], pd.DataFrame] | list[pd.DataFrame]:
    """
    Filter and split df_segments_and_sequences based on rules and split into multiple DataFrames per block.

    Args:
        df_segments_and_sequences (pd.DataFrame): DataFrame containing ID and rules columns.
        df_primitives (pd.DataFrame): DataFrame containing ID, Test_Time[s], Voltage[V], Current[A], Power[W],
                                      ID, Variable columns.
        rules (list[str]): List of column names to filter on.
        combine_op (str): Combine operation ("and", "or", "xor", "not") to use for filtering. Default is "or".
        print_blocks (bool): Whether to print the blocks. Default is False.
        also_return_filtered_df (bool): Whether to return the filtered DataFrame. Default is True.

    Returns:
        tuple[list[pd.DataFrame], pd.DataFrame] | list[pd.DataFrame]: List of DataFrames per block and filtered DataFrame.
                                                                        If also_return_filtered_df is False, only the list of DataFrames per block is returned.
    """
    # Required columns and dtypes for validation
    required_columns_df_segments = ["ID"] + rules if rules else ["ID"]
    required_columns_dtypes_df_segments = [("ID", int)]
    for rule in rules if rules else []:
        required_columns_dtypes_df_segments.append((rule, int))

    required_columns_dtypes_df_primitives = [
        ("Test_Time[s]", float),
        ("Voltage[V]", float),
        ("Current[A]", float),
        ("Power[W]", float),
        ("ID", int),
        ("Variable", str),
    ]
    required_columns_df_primitives = [col for col, _ in required_columns_dtypes_df_primitives]

    for boolean_param in [print_blocks, also_return_filtered_df]:
        _guardrail_boolean(boolean_param, hard_fail_none=True, hard_fail_wrong_type=True)

    _guardrail_dataframe(
        df_segments_and_sequences,
        hard_fail_missing_required_columns=(True, required_columns_df_segments),
        hard_fail_wrong_column_dtypes=(True, required_columns_dtypes_df_segments),
        hard_fail_inf_values=(False, required_columns_df_segments),
        hard_fail_nan_values=(False, required_columns_df_segments),
        hard_fail_none_values=(False, required_columns_df_segments),
    )
    _guardrail_dataframe(
        df_primitives,
        hard_fail_missing_required_columns=(True, required_columns_df_primitives),
        hard_fail_wrong_column_dtypes=(True, required_columns_dtypes_df_primitives),
        hard_fail_inf_values=(False, required_columns_df_primitives),
        hard_fail_nan_values=(False, required_columns_df_primitives),
        hard_fail_none_values=(False, required_columns_df_primitives),
    )

    standard_columns = ["Test_Time[s]", "Voltage[V]", "Current[A]", "Power[W]"]
    logging.warning("Using default standard columns:")
    logging.warning(standard_columns)

    df_filtered, df_filtered_IDs = filter_df(
        df_segments_and_sequences=df_segments_and_sequences,
        df_primitives=df_primitives,
        rules=rules,
        combine_op=combine_op,
        standard_columns=standard_columns,
    )

    blocks = return_or_print_blocks(df_filtered=df_filtered, filtered_IDs=df_filtered_IDs, print_blocks=print_blocks)

    assert blocks is not None
    dfs_per_block = split_df_by_blocks(df_filtered=df_filtered, blocks=blocks)

    if also_return_filtered_df:
        return dfs_per_block, df_filtered

    return dfs_per_block
