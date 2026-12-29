"""Wear-to-resume example. No access to real sensors or media sessions.

The harness supplies binary samples, the running FreeRTOS task debounces wear,
and Linux decides whether it may resume the mock media session. The frame's
fold switch is an optional veto, never evidence of a person by itself.
"""
from contextlib import closing
from run import Lab, AWAY, FITTING, IDLE, require


class Music:
    def __init__(self):
        self.playing = True
        self.session = 'player:track1'
        self.revision = 1
        self.ticket = None

    def user_action(self, session, playing):
        # Even a redundant manual pause supersedes an automatic pause.
        self.revision += 1
        self.session, self.playing = session, playing
        self.ticket = None

    def removed(self, now, eligible=True):
        if self.playing:
            self.playing = False
            self.ticket = (self.session, self.revision, now)
        if not eligible:
            self.ticket = None

    def worn(self, now):
        prior, self.ticket = self.ticket, None
        if (prior and not self.playing and prior[:2] == (self.session, self.revision)
                and 0 <= now - prior[2] < 30):  # demo policy, seconds
            self.playing = True


def sample(lab, near, contact, folded=False, valid=True):
    # Pre-thresholded, synthetic inputs. A real sensor HAL belongs on the MCU.
    if not valid or folded or not (near and contact):
        s = lab.read('R')
        require(s.phase == AWAY, s)
    else:
        s = lab.read('W')
        require(s.phase in (FITTING, IDLE), s)
        s = lab.wait(lambda r: r.phase == IDLE)
    require(not s.gate and s.seq == 0, 'wear must not open a display session')
    return s.phase == IDLE


class WearBridge:
    """Host-side observer for this experiment, not yet a device driver."""
    def __init__(self, lab, player):
        self.lab = lab
        self.player = player
        self.worn = True  # start each playback scenario already on the face

    def feed(self, now, near, contact, valid=True):
        previous = self.worn
        self.worn = sample(self.lab, near, contact, valid=valid)
        if not valid or (previous and not self.worn):
            self.player.removed(now, eligible=valid)
        elif self.worn and not previous:
            self.player.worn(now)
        return self.worn


def run():
    with closing(Lab(True)) as lab:
        require(not sample(lab, True, False), 'proximity alone')
        require(not sample(lab, False, True), 'contact alone')
        require(not sample(lab, True, True, folded=True), 'folded')
        require(not sample(lab, True, True, valid=False), 'sensor fault')
        print('PASS four negative synthetic inputs')
        # A deterministic media clock avoids waiting 30 seconds in a test.
        # Wear settling still takes place in the actual FreeRTOS task.
        for name, manual, elapsed, expect in [
            ('short_rewear', None, 3, True),
            ('user_paused_before', 'before', 4, False),
            ('user_paused_after', 'after', 5, False),
            ('player_changed', 'switch', 6, False),
            ('sensor_invalid', 'invalid', 3, False),
            ('sensor_lost_while_off', 'drop', 3, False),
            ('at_limit', None, 30, False),
            ('past_limit', None, 300, False),
        ]:
            player = Music()
            bridge = WearBridge(lab, player)
            require(bridge.feed(19, True, True), 'initial fitting')
            if manual == 'before':
                player.user_action(player.session, False)
            require(not bridge.feed(20, False, False, valid=manual != 'invalid'), 'still worn')
            if manual == 'drop':
                bridge.feed(21, False, False, valid=False)
            require(not player.playing, 'did not pause')
            if manual == 'after':
                player.user_action(player.session, False)
            if manual == 'switch':
                player.user_action('player:track2', False)
            require(bridge.feed(20 + elapsed, True, True), 'rewear missing')
            require(player.playing == expect and player.ticket is None, name)
            print('PASS', name, 'resume' if player.playing else 'stay paused')
        print('PASS no display session was requested')


if __name__ == '__main__':
    run()
