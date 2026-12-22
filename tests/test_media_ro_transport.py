import unittest
from unittest.mock import patch
from gaming_ipc import Lane, Gateway
from gaming_v1 import ProtocolError

PROTOCOL = 'gaming-media-ro/1'

class EditorialTransport(unittest.TestCase):
    def lane(self, enabled):
        lane = Lane('/unused')
        lane.socket = object()
        import time
        lane.last = time.monotonic()
        lane.capabilities = {'features': [PROTOCOL] if enabled else [],
                             'protocols': {PROTOCOL: ['pin', 'release']} if enabled else {}}
        return lane

    def test_legacy_rejects_before_dispatch(self):
        lane = self.lane(False)
        with patch.object(lane, '_roundtrip') as send:
            with self.assertRaises(ProtocolError):
                lane.request(PROTOCOL, {'operation': 'pin'}, 1)
            send.assert_not_called()

    def test_optional_mutation_is_not_replayed(self):
        lane = self.lane(True)
        with patch.object(lane, '_roundtrip', side_effect=TimeoutError), patch.object(lane, 'close'):
            with self.assertRaises(ProtocolError) as error:
                lane.request(PROTOCOL, {'operation': 'pin'}, 1)
            self.assertEqual(error.exception.code, 'IPC_UNCERTAIN')
            self.assertEqual(lane._roundtrip.call_count, 1)

    def test_requires_both_operations(self):
        lane = self.lane(True)
        lane.capabilities['protocols'][PROTOCOL] = ['pin']
        self.assertFalse(lane.supports(PROTOCOL))
