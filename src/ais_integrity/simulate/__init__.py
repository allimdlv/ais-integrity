"""Send made-up ships past the real speed rule, and compare its flags with what was faked."""

from ais_integrity.simulate.run import Finding, Run, run_scenario
from ais_integrity.simulate.scenarios import SCENARIOS, Fault, Scenario, Ship, make_reports

__all__ = ["SCENARIOS", "Fault", "Finding", "Run", "Scenario", "Ship", "make_reports",
           "run_scenario"]
