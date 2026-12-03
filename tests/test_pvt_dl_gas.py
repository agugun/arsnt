"""Differential liberation counts the liberated gas as PVT labs do (#82): every mole of it, as ideal gas at standard
conditions, including what would condense there. Two lab reports (Sodir 15/12-4, 31/2-14) give their Rs this way
from their own Bo, oil density and liberated gas molecular weights, to 0.3-0.4%; the model's DL now satisfies the
same mass balance, stage by stage."""
import pytest

from arsnt.pvt import engine
from arsnt.pvt.defaults import default_spec


@pytest.fixture(scope="module")
def dl():
    psat = engine.saturation_pressure(default_spec())
    return engine.simulate_dl(default_spec(), [psat * f for f in (0.8, 0.6, 0.4, 0.2, 0.08)])


def test_each_stage_s_gas_is_its_liberated_mass_as_ideal_gas(dl):
    """Delta Rs = Delta(Bo * rho) / MW_gas * V_sc(ideal), per m3 of residual oil: the check that found the labs'
    convention, on the model's own numbers."""
    for above, below in zip(dl, dl[1:]):
        mass = above["bo_d"] * above["oil_density"] - below["bo_d"] * below["oil_density"]     # kg per m3 residual
        moles = mass / below["gas_mw"]                                                       # kmol
        assert above["rs_d"] - below["rs_d"] == pytest.approx(moles * 1000 * engine.V_SC_IDEAL, rel=1e-6)


def test_the_rich_last_stage_gas_counts_in_full(dl):
    """The last stage liberates the richest gas, part of which condenses at standard conditions: it is counted."""
    first, last = dl[1], dl[-1]                    # the gas liberated on reaching the first and the last pressure
    assert last["pressure"] == engine.P_SC and last["rs_d"] == 0 and dl[0]["gas_mw"] is None
    assert last["gas_mw"] > 1.3 * first["gas_mw"]
    assert dl[-2]["rs_d"] > 0                       # what the last stage liberates, all of it


def test_the_ideal_molar_volume_at_standard_conditions():
    assert engine.V_SC_IDEAL == pytest.approx(0.023690, rel=1e-4)        # m3/mol at 15.56 C, 1.01325 bar
