# SPDX-License-Identifier: GPL-2.0-or-later
"""Trusted-owner transition coordinator for Cloud R30-C-FIX1.

One instance per confirmed gaming/1 session. It does not start a frontend,
launch a game, or enable the pilot. The host supplies independently verified
renderer/game-unit lifecycle and the sole local queue owner.
"""
from threading import RLock

from download_queue import Context
from download_protocol import Client, NavigationState
from gaming_v1 import ProtocolError, uuid_text


class Admission:
    def __init__(self, client, controller, *, boot, session, stop_writer,
                 writer_quiescent, frontend_ready, game_exited, verify_transfer):
        if (not isinstance(client, Client) or not client.navigation_admission
                or not uuid_text(boot) or not uuid_text(session)):
            raise ValueError("Navigation admission not negotiated")
        self.client, self.controller = client, controller
        self.boot, self.session = boot, session
        self.stop_writer, self.writer_quiescent = stop_writer, writer_quiescent
        self.frontend_ready, self.game_exited = frontend_ready, game_exited
        self.verify_transfer = verify_transfer
        self.lock = RLock()
        self.token = None
        self.local_fence = None
        self.phase = "NEW"
        self.return_attempted = False
        # No scheduling before a verified browse ticket, even if the caller
        # had previously observed an idle catalog.
        self.controller.observe(Context("UNKNOWN", False, False))

    def _call(self, operation, **options):
        state = self.client.navigation(operation, boot=self.boot, session=self.session, **options)
        if not isinstance(state, NavigationState) or self.verify_transfer(state) is not True:
            raise PermissionError("Navigation transfer identity not verified")
        return state

    def _fence(self):
        if self.local_fence is None:
            self.local_fence = self.controller.begin_handoff()
        self.stop_writer()

    def _quiet(self):
        return (self.local_fence is not None
                and self.controller.handoff_ready(self.local_fence)
                and self.writer_quiescent() is True)

    def _frontend(self):
        if self.frontend_ready() is not True or self.game_exited() is not True:
            raise PermissionError("Frontend or game exit not verified")

    def _browse(self, state, context):
        if (context.mode != "CATALOG" or not self._quiet()
                or state.phase != "BROWSING" or not state.authorized
                or not state.source_quiescent or state.transfer_state not in {None, "PAUSED"}):
            raise PermissionError("Browsing admission not verified")
        self._frontend()
        self.controller.finish_handoff(self.local_fence, context)
        self.token = state.token
        self.local_fence = None
        self.phase = "BROWSING"
        self.return_attempted = False
        return state

    def enter(self, context):
        """First admission after local recovery. No implicit resumed transfer."""
        with self.lock:
            if self.phase not in {"NEW", "ENTERING"}:
                raise RuntimeError("Unexpected navigation entry")
            self._fence()
            self.phase = "ENTERING"
            self._frontend()
            if not self._quiet():
                return None
            return self._browse(self._call("navigation-enter", ready=True), context)

    def pause(self):
        """Call repeatedly while draining; True is the only permission to claim.

        Stop scheduling and signal the local writer before the first wire
        fence. Always send false before attesting durable writer quiescence.
        A lost response leaves the original ticket and local fence intact.
        """
        with self.lock:
            if self.phase not in {"BROWSING", "PAUSING", "READY"}:
                raise RuntimeError("Unexpected navigation launch")
            self._fence()
            self.phase = "PAUSING"
            self._call("launch-pause", token=self.token, ready=False)
            if not self._quiet():
                return False
            state = self._call("launch-pause", token=self.token, ready=True)
            if (state.phase != "LAUNCH_READY" or not state.source_quiescent
                    or state.authorized or state.transfer_state not in {None, "PAUSED"}):
                return False
            self.phase = "READY"
            return True

    def claim_launch(self):
        """One shot; recheck current ticket and local barrier before preparation."""
        with self.lock:
            if self.phase != "READY" or not self._quiet() or self.game_exited() is not True:
                raise PermissionError("Download launch fence not ready")
            state = self._call("navigation-status")
            if (state.token != self.token or state.phase != "LAUNCH_READY"
                    or not state.source_quiescent or state.authorized
                    or state.transfer_state not in {None, "PAUSED"}):
                self.phase = "PAUSING"
                raise PermissionError("Download launch ticket no longer ready")
            self.phase = "GAME"
            return True

    def return_to_catalog(self, context):
        """After game exit, mixed retirement and actual frontend recovery.

        On lost return response query status; adopt only a fresh armed ticket.
        On failure remain fenced. Never repeat an invalidated old mutation.
        """
        with self.lock:
            if self.phase not in {"PAUSING", "READY", "GAME", "RETURNING"}:
                raise RuntimeError("Unexpected navigation return")
            self._frontend()
            if not self._quiet():
                return None
            previous = self.token
            self.phase = "RETURNING"
            state = self._call("navigation-status")
            if state.phase == "BROWSING":
                if not self.return_attempted or state.token == previous or not state.authorized:
                    raise PermissionError("Uncertain navigation return")
            else:
                if state.token != previous:
                    raise PermissionError("Navigation ticket changed before return")
                self.return_attempted = True
                state = self._call("navigation-return", token=previous, ready=True)
            return self._browse(state, context)

    def recover(self, context):
        """After owner restart: reconcile transfer and frontend, never launch.

        Cloud's durable phase may survive daemon restart. A BROWSING ticket
        may need re-arming, while a fenced ticket requires explicit return.
        """
        with self.lock:
            if self.phase not in {"NEW", "RECOVERING"}:
                raise RuntimeError("Unexpected navigation recovery")
            self._fence()
            self.phase = "RECOVERING"
            self._frontend()
            if not self._quiet():
                return None
            try:
                state = self._call("navigation-status")
            except ProtocolError as error:
                if error.code != "NAVIGATION_UNREGISTERED":
                    raise
                state = self._call("navigation-enter", ready=True)
            else:
                if state.phase == "BROWSING":
                    if not state.authorized:
                        state = self._call("navigation-enter", ready=True)
                else:
                    state = self._call("navigation-return", token=state.token, ready=True)
            return self._browse(state, context)

    def leave(self):
        """Before releasing gaming/1 to Kodi, keep both barriers armed."""
        with self.lock:
            if self.phase == "LEFT":
                return True
            if not self.pause():
                return False
            self.claim_launch()
            self.phase = "LEFT"
            # No local finish_handoff: the next owner must reconcile.
            return True


def verify_transfer(state, transfer):
    """Match provider admission to the sole persisted local transfer binding.

    The scheduler must supply its active/recovering Transfer, not a frontend
    identifier. A missing opaque ID after an uncertain start is NOT proof
    of no transfer; reconcile that start before asking for launch permission.
    """
    from download_transfer import Transfer

    if not isinstance(state, NavigationState):
        return False
    if transfer is None:
        return state.transfer_id is None
    if not isinstance(transfer, Transfer) or transfer.failed:
        return False
    remote = transfer.row["remote"]
    if remote is None:
        return not transfer.row["intent"] and state.transfer_id is None
    if state.transfer_id is not None and state.transfer_id != remote:
        return False
    current = transfer.control("status")
    if state.transfer_id is None:
        return current.state in {"COMPLETED", "CANCELLED"} and current.stopped
    return (current.transfer_id, current.epoch, current.state) == (
        state.transfer_id, state.transfer_epoch, state.transfer_state)
