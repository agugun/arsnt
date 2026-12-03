"""The volume shift reaches every volume (#71): Bo, Rs, Bg and relative volumes are computed with the same shifted
volumes as the densities, so the shift changes Bo and the mass balance closes."""
import dataclasses

import pytest

from arsnt.pvt import engine
from arsnt.pvt.defaults import default_spec


@pytest.mark.parametrize("shift", [True, False])
def test_bo_and_density_agree_by_mass_balance(shift):
    """At the bubble point, a reservoir barrel of oil weighs its stock-tank oil plus its separator gas:
    rho_res * Bo = rho_sto + GOR * rho_gas_sc."""
    spec = dataclasses.replace(default_spec(), volume_shift=shift)
    st = engine.separator_test(spec)
    rho_res = engine.simulate_dl(spec, [])[0]["oil_density"]
    assert rho_res * st["bo_at_pb"] == pytest.approx(st["sto_density"] + st["gor_sm3_sm3"] * st["gas_density_sc"],
                                                     rel=1e-9)


def test_the_volume_shift_changes_bo():
    on, off = (dataclasses.replace(default_spec(), volume_shift=v) for v in (True, False))
    assert engine.separator_test(on)["bo_at_pb"] != pytest.approx(engine.separator_test(off)["bo_at_pb"], rel=1e-3)
    dl_on, dl_off = engine.simulate_dl(on, [80.0]), engine.simulate_dl(off, [80.0])
    assert dl_on[1]["bo_d"] != pytest.approx(dl_off[1]["bo_d"], rel=1e-3)
    pvto_on = engine.generate_black_oil(on, 20.0, 300.0, n=6)["summary"]["bo_at_pb"]
    pvto_off = engine.generate_black_oil(off, 20.0, 300.0, n=6)["summary"]["bo_at_pb"]
    assert pvto_on != pytest.approx(pvto_off, rel=1e-3)
