import os
import unittest
from unittest.mock import patch
from test_workspace import db
from automation_worker import tick

class AutomationWorkerTests(unittest.TestCase):
    def test_disabled_by_default(self):
        with patch.dict(os.environ,{"AUTOMATION_SIMULATION_WORKER":"0"}):
            with self.assertRaises(RuntimeError):
                tick(db)
    def test_explicitly_enabled_simulation_only(self):
        with patch.dict(os.environ,{"AUTOMATION_SIMULATION_WORKER":"1",
                                     "LIVE_QUEUE_ENABLED":"0","LIVE_PILOT_ENABLED":"0"}):
            result=tick(db)
            self.assertEqual(set(result),{"simulated","suppressed","waited","completed","paused"})
