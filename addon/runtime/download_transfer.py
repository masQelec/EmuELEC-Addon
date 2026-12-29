# SPDX-License-Identifier: GPL-2.0-or-later
"""Durable binding of a local R29 job to Cloud's opaque transfer identity.

The owner serializes control operations on this object. Reads may happen in
the one local worker; the stop flag and worker join barrier remain separate
from Cloud source quiescence. No live UI or supervisor activation here.
"""
import json

from download_protocol import Manifest, authenticate, match, HEX_ID, sha
from download_queue import Job, _unique


class Transfer:
    def __init__(self, client, job, access, manifest=None, *, key_reader=None):
        if not isinstance(job, Job) or not match(HEX_ID, job.transfer_id):
            raise ValueError("Invalid persistent Cloud request ID")
        self.client, self.job, self.access = client, job, access
        self.failed = False
        raw = access("manifest")
        record = access("wire")
        if raw is None:
            if record is not None:
                raise ValueError("Missing durable signed envelope")
            if manifest is None or job.epoch or job.done:
                raise ValueError("Missing authenticated envelope")
            raw = manifest.raw
        elif manifest is not None and manifest.raw != raw:
            raise ValueError("Manifest cannot change for an existing job")
        # A supplied manifest is not a trust bypass; verify the durable original.
        if record is None:
            if manifest is None or job.epoch or job.done:
                raise ValueError("Missing wire journal")
            expected = manifest.plan.manifest_sha256
            system = manifest.plan.system
            row = dict(schema=1, request=job.transfer_id, digest=expected, system=system,
                       intent=False, remote=None)
        else:
            row = json.loads(record, object_pairs_hook=_unique)
            if (not isinstance(row, dict) or set(row) != {"schema","request","digest","system","intent","remote"}
                    or type(row["schema"]) is not int or row["schema"] != 1
                    or row["request"] != job.transfer_id or type(row["intent"]) is not bool
                    or row["remote"] is not None and (not row["intent"] or not match(HEX_ID,row["remote"]))):
                raise ValueError("Invalid download wire journal")
            expected, system = row["digest"], row["system"]
        fields = {} if key_reader is None else {"key_reader": key_reader}
        checked = authenticate(raw, library=job.library, game=job.game, revision=job.revision,
                               system=system, manifest_digest=expected, **fields)
        if sum(f.size for f in checked.plan.files) != job.total:
            raise ValueError("Manifest size differs from job")
        self.manifest = checked
        self.row = row
        if record is None:
            access("manifest", raw)
            self._save(row)

    def _save(self, row):
        if self.failed:
            raise RuntimeError("Reload download wire journal")
        try:
            self.access("wire", json.dumps(row, sort_keys=True, separators=(",",":")).encode())
        except BaseException:
            self.failed = True
            raise
        self.row = row

    def start(self):
        """Persist request ID/intent before first mutation; replay only this ID."""
        if self.failed:
            raise RuntimeError("Reload download wire journal")
        if not self.row["intent"]:
            self._save(dict(self.row, intent=True))
        if self.row["remote"] is None:
            state = self.client.start(self.manifest, self.job.transfer_id)
            self._save(dict(self.row, remote=state.transfer_id))
            return state
        return self.control("status")

    def control(self, operation, *, epoch=None):
        if self.failed or self.row["remote"] is None:
            raise RuntimeError("Download transfer needs identity reconciliation")
        return self.client.control(self.manifest, operation, self.row["remote"], epoch=epoch)

    def reader(self, state):
        if self.failed or self.row["remote"] != state.transfer_id:
            raise ValueError("Reader transfer mismatch")
        return lambda path, offset, count: self.client.read(self.manifest,state,path,offset,count)

    def complete(self, *, verify_publication, worker_joined):
        if self.failed or self.row["remote"] is None or worker_joined is not True:
            raise RuntimeError("Download worker has not settled")
        return self.client.complete(self.manifest, self.row["remote"], verify_publication=verify_publication)

    def stopped(self, state, *, worker_joined):
        return (not self.failed and self.row["remote"] == state.transfer_id
                and worker_joined is True and state.stopped)
