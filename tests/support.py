"""Keep each workroom and its SQLite files private to one test."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from glazewash.workshop.examples import FORM, item, mount, pages, press, shim, spec
from glazewash.workshop.runbook import Runbook


class Case(TestCase):
    def setUp(self):
        memory = '/dev/shm' if os.access('/dev/shm', os.W_OK) else None
        temp = self.enterContext(TemporaryDirectory(prefix='glazewash-', dir=memory))
        self.root = Path(temp)
        self.runbook = Runbook(self.root)

    def payload(self, name, input_data):
        path = self.root / name
        path.write_text(json.dumps(input_data), encoding='utf-8')
        return str(path)

    def receive(self, name, *rows):
        return self.runbook.inbox.receive(FORM, {'delivery': name, 'readings': list(rows)})
