"""The classical event-based TTC baseline (normal flow from the surface of active events, global
expansion fit): it must see an approach as expansion, alarm before contact, stay quiet when the
camera only rotates, and plug into the same evaluation as the spiking detector."""
import math

import numpy as np

from neurodrone.closedloop import open_loop_trial
from neurodrone.config import SNNConfig
from neurodrone.reflex import IMPLS, make_snn
from neurodrone.sim import Box
from neurodrone.ttc_classical import ClassicalTTC
from neurodrone.types import EventPacket


def frames(**kw):
    out = []
    open_loop_trial([Box(x=12, y=0, w=3, h=3)], SNNConfig(), record=out, **kw)
    return out


def test_registered_and_handles_empty_packets():
    assert "classical" in IMPLS
    d = make_snn(128, 96, SNNConfig(impl="classical"))
    assert isinstance(d, ClassicalTTC)
    r = d.process(EventPacket.empty(0, 10_000))
    assert not r.alarm and r.n_events == 0


def test_approach_reads_as_expansion_and_alarms_before_contact():
    d = make_snn(128, 96, SNNConfig(impl="classical"))
    first, signs = None, []
    for f in frames(speed=1.5, dur=7.5):
        r = d.process(f)
        if math.isfinite(d.last_inv_ttc):
            signs.append(d.last_inv_ttc > 0)
        if r.alarm and first is None:
            first = (12 - 1.5 * f.t_end_us / 1e6) / 1.5  # ground-truth TTC at the first alarm
    assert np.mean(signs) > 0.8          # an approach is expansion
    assert first is not None and first > 1.0


def test_rotation_alone_does_not_alarm():
    d = make_snn(128, 96, SNNConfig(impl="classical"))
    alarms = sum(d.process(f).alarm for f in frames(speed=0.0, dur=4.0, yaw_rate_deg_s=30.0))
    assert alarms == 0
