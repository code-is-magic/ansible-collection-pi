"""Export counts only. Loaded explicitly by deploy.py for its one invocation."""
import json
import os
from pathlib import Path
from ansible.plugins.callback import CallbackBase


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = 'aggregate'
    CALLBACK_NAME = 'demo_deployment'
    CALLBACK_NEEDS_ENABLED = True

    def v2_playbook_on_stats(self, stats):
        summary = {host: stats.summarize(host) for host in stats.processed}
        Path(os.environ['DEMO_DEPLOY_STATS']).write_text(json.dumps(summary))
