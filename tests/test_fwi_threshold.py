"""Check fixed-cutoff equality, unknown support and denominator behavior."""

from pathlib import Path
import sys
import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).parents[1]/"scripts"))
from fwi_threshold import threshold_labels, threshold_summary


def test_fixed_threshold_is_strict_and_unknowns_are_separate():
    labels=threshold_labels([20,20.001,0,np.nan,-1,25],[True,True,True,True,True,False],20)
    assert labels.tolist()==["below","above","unknown","unknown","unknown","unknown"]
    s=threshold_summary(labels)
    assert s["common_valid_buildings"]==2 and s["unknown_buildings"]==4
    assert s["above_percent_of_common_valid"]==50
    assert s["above_percent_of_mapped_inventory"]==100/6


def test_no_qualified_support_is_not_a_zero_exceedance_rate():
    s=threshold_summary(threshold_labels([25],[False],20))
    assert s["above_percent_of_common_valid"] is None
    assert s["unknown_buildings"]==1


def test_same_cutoff_gives_nested_return_period_counts():
    raw=np.array([[12,21,26],[12,19,25],[12,19,23]])
    assert [threshold_summary(threshold_labels(raw[:,i],[True]*3,20))["above_threshold_count"] for i in range(3)]==[0,1,3]


@pytest.mark.parametrize("threshold",[float('nan'),-1])
def test_invalid_cutoff_is_rejected(threshold):
    with pytest.raises(ValueError,match="Threshold"):
        threshold_labels([20],[True],threshold)
