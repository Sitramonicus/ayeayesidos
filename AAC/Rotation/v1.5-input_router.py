"""
v1.5-input_router.py — Channel-Separated Input Router for Silver Palace NP4 Rotation
Fixes over v1.4:
  - Background-thread-driven Yellow Orb instant-interrupt (`orb_interrupt_enabled` +
    `orb_triggered` flag checked inside every tap/hold/chain/weave so NP4 snaps to the
    next character immediately when Yellow Orb fills, matching NP3's instant swap).
  - Reliable 5-tap slot switching matching NP3's swap_slot_clean() cadence.
  - Scoped QTE guard (`qte_guard_enabled` only armed *after* Cynthia II casts E).
"""

import time


class InputRouter:
    def __init__(self, ctx, gen, qte_check_fn=None):
        self.ctx = ctx
        self.gen = gen
        self._held_keys = set()
        self._lmb_held = False
        self._q_locked_until = {}  # slot_str -> monotonic timestamp
        self._qte_check_fn = qte_check_fn
        self._last_qte_poll = 0.0
        self._qte_cached = False
        self.qte_guard_enabled = False
        self.orb_interrupt_enabled = True
        self.orb_triggered = False
        self.hold_bar_ready = False

    def aborted(self):
        return bool(self.ctx["aborted"](self.gen))

    def should_orb_interrupt(self):
        return self.orb_interrupt_enabled and self.orb_triggered and (not self.is_qte_active())

    def consume_hold_bar(self):
        if self.hold_bar_ready:
            self.hold_bar_ready = False
            return True
        return False

    def is_qte_active(self, force=False):
        if not self.qte_guard_enabled or self._qte_check_fn is None:
            return False
        now = time.monotonic()
        if force or (now - self._last_qte_poll >= 0.045):
            self._last_qte_poll = now
            try:
                self._qte_cached = bool(self._qte_check_fn())
            except Exception:
                self._qte_cached = False
        return self._qte_cached

    def wait_if_paused(self, respect_qte=True):
        while not self.aborted():
            if self.ctx["combat_paused"]():
                time.sleep(0.012)
                continue
            if not self.ctx["is_bg_routing"]() and (self.ctx["u32"].GetAsyncKeyState(0x02) & 0x8000) != 0:
                time.sleep(0.012)
                continue
            if respect_qte and self.is_qte_active():
                self.release_all()
                time.sleep(0.030)
                continue
            return False
        return True

    def sleep_checked(self, duration, step=0.016, stop_on_orb=False):
        end_t = time.monotonic() + max(0.0, float(duration))
        while time.monotonic() < end_t:
            if self.aborted():
                return False
            if self.wait_if_paused():
                return False
            if stop_on_orb and self.should_orb_interrupt():
                return False
            rem = end_t - time.monotonic()
            if rem > 0:
                time.sleep(min(step, rem))
        return not self.aborted()

    def lock_q(self, slot, duration_sec):
        self._q_locked_until[str(slot)] = time.monotonic() + max(0.0, float(duration_sec))

    def is_q_locked(self, slot):
        return time.monotonic() < self._q_locked_until.get(str(slot), 0.0)

    def set_key(self, ch, down):
        ch = str(ch).lower()
        if down:
            if self.aborted():
                return False
            self.ctx["send_key"](ch, True)
            self._held_keys.add(ch)
        else:
            self.ctx["send_key"](ch, False)
            self._held_keys.discard(ch)
        return True

    def set_lmb(self, down):
        if down:
            if self.aborted():
                return False
            self.ctx["send_mouse"](0x0002)
            self._lmb_held = True
        else:
            self.ctx["send_mouse"](0x0004)
            self._lmb_held = False
        return True

    def tap_key(self, ch, hold=(0.019, 0.030), gap=(0.012, 0.022), respect_orb=True):
        if self.wait_if_paused():
            return False
        if respect_orb and self.should_orb_interrupt():
            return False
        ch = str(ch).lower()
        self.set_key(ch, True)
        try:
            time.sleep(self.ctx["human_delay"](*hold))
        finally:
            self.set_key(ch, False)
        if not self.aborted():
            time.sleep(self.ctx["human_delay"](*gap))
        return not self.aborted()

    def tap_q(self, slot, hold=(0.020, 0.034), gap=(0.016, 0.028)):
        if self.is_q_locked(slot):
            return False
        return self.tap_key("q", hold=hold, gap=gap)

    def tap_lmb(self, hold=(0.018, 0.028), gap=(0.010, 0.018), respect_orb=True):
        if self.wait_if_paused():
            return False
        if respect_orb and self.should_orb_interrupt():
            return False
        self.set_lmb(True)
        try:
            time.sleep(self.ctx["human_delay"](*hold))
        finally:
            self.set_lmb(False)
        if not self.aborted():
            time.sleep(self.ctx["human_delay"](*gap))
        return not self.aborted()

    def basic_chain(self, hits=3, interval_gap=(0.020, 0.038)):
        for _ in range(int(hits)):
            if not self.tap_lmb(gap=interval_gap):
                return False
        return True

    def hold_lmb(self, duration, early_stop_fn=None):
        if self.wait_if_paused():
            return False
        if self.should_orb_interrupt():
            return False
        self.set_lmb(True)
        end_t = time.monotonic() + max(0.05, float(duration))
        try:
            while time.monotonic() < end_t:
                if self.aborted() or self.is_qte_active() or self.should_orb_interrupt():
                    return False
                if early_stop_fn is not None and early_stop_fn():
                    break
                time.sleep(0.016)
        finally:
            self.set_lmb(False)
        return not self.aborted()

    def hold_key(self, ch, duration, early_stop_fn=None, poll_sec=0.020, active_lmb=False):
        if self.wait_if_paused():
            return False
        if self.should_orb_interrupt():
            return False
        ch = str(ch).lower()
        self.set_key(ch, True)
        end_t = time.monotonic() + max(0.05, float(duration))
        try:
            while time.monotonic() < end_t:
                if self.aborted() or self.is_qte_active() or self.should_orb_interrupt():
                    return False
                if early_stop_fn is not None and early_stop_fn():
                    break
                if active_lmb:
                    self.tap_lmb(hold=(0.017, 0.024), gap=(0.010, 0.016))
                else:
                    time.sleep(poll_sec)
        finally:
            self.set_key(ch, False)
        return not self.aborted()

    def weave_attack(
        self,
        slot,
        duration,
        allow_e=True,
        allow_f=True,
        allow_q=True,
        hold_bar_action="lmb",
        hold_dur=0.55,
        early_stop_fn=None,
        stop_on_orb=True,
    ):
        """
        NP3-grade continuous attack filler to eliminate dead time:
        Weaves LMB + E (if safe) + F + Q (if safe & unlocked), while watching
        HoldBarWatcher to fire Hold LMB or Hold E (with active LMB like NP3).
        """
        end_t = time.monotonic() + max(0.05, float(duration))
        step = 0
        while time.monotonic() < end_t and not self.aborted():
            if self.wait_if_paused():
                return False
            if early_stop_fn is not None and early_stop_fn():
                break
            if stop_on_orb and self.should_orb_interrupt():
                return False

            if hold_bar_action in ("lmb", "e") and self.consume_hold_bar():
                if hold_bar_action == "lmb":
                    self.hold_lmb(duration=hold_dur)
                else:
                    self.hold_key("e", duration=hold_dur, active_lmb=True)
                continue

            if not self.tap_lmb(respect_orb=stop_on_orb):
                return False
            if allow_e and (step % 2 == 0):
                if not self.tap_key("e", respect_orb=stop_on_orb):
                    return False
            if allow_f and (step % 3 == 1):
                if not self.tap_key("f", respect_orb=stop_on_orb):
                    return False
            if allow_q and (step % 4 == 2):
                self.tap_q(slot)
            step += 1
        return not self.aborted()

    def swap_to(self, slot, taps=5):
        """Matches NP3's reliable 5-tap swap_slot_clean() cadence."""
        if self.wait_if_paused(respect_qte=False):
            return False
        slot_key = str(slot)
        time.sleep(self.ctx["human_delay"](0.032, 0.058))
        for _ in range(int(taps)):
            if self.aborted():
                return False
            self.set_key(slot_key, True)
            try:
                time.sleep(self.ctx["human_delay"](0.024, 0.036))
            finally:
                self.set_key(slot_key, False)
            time.sleep(self.ctx["human_delay"](0.018, 0.030))
        time.sleep(self.ctx["human_delay"](0.025, 0.048))
        return not self.aborted()

    def hold_lmb_across_swap(self, target_slot, charge_sec=0.36, post_swap_hold_sec=0.14):
        """
        Switch-persistent channeling (Captain Kaboom Lv3 Charged Spin, Tinsley Heavy Shot):
        Keeps LMB held down *through* the 4-tap swap keypress so the outgoing character
        finishes spinning/firing off-field while the incoming character enters.
        """
        if self.wait_if_paused():
            return False
        self.set_lmb(True)
        try:
            if not self.sleep_checked(charge_sec):
                return False
            slot_key = str(target_slot)
            for _ in range(4):
                if self.aborted():
                    return False
                self.set_key(slot_key, True)
                try:
                    time.sleep(self.ctx["human_delay"](0.024, 0.036))
                finally:
                    self.set_key(slot_key, False)
                time.sleep(self.ctx["human_delay"](0.018, 0.028))
            self.sleep_checked(post_swap_hold_sec)
        finally:
            self.set_lmb(False)
        return not self.aborted()

    def release_all(self):
        if self._lmb_held:
            try:
                self.ctx["send_mouse"](0x0004)
            except Exception:
                pass
            self._lmb_held = False
        for ch in list(self._held_keys):
            try:
                self.ctx["send_key"](ch, False)
            except Exception:
                pass
        self._held_keys.clear()
