import numpy as np

from safeplant.agent.scenarios import first_alarm_index


def test_first_alarm_rule_fault_and_nominal():
    t = np.arange(0, 10, 1.0)
    alarm = np.array([0,1,0,0,1,0,1,0,0,0], dtype=bool)
    assert first_alarm_index(t, alarm, onset=3.0, trip=6.0, nominal=False) == 4
    assert first_alarm_index(t, alarm, onset=None, trip=None, nominal=True) == 1
    assert first_alarm_index(t, alarm, onset=7.0, trip=9.0, nominal=False) is None
