"""ASCE 7-22 load combinations: §2.3 strength design (LRFD) and §2.4 allowable
stress design (ASD), from the ``action`` of each load case.

Cases of one action add up within a combination where the standard has one
load (D, L), and stand on their own where it chooses one of several (each roof
load L_r, S or R; each wind case W; each seismic case E, both ways round).
"Effects of one or more loads not acting shall be investigated" (§2.3.1,
§2.4.1): each row comes again without L, without its companion roof load and,
beside E, without S.

The factors are in :data:`STRENGTH` and :data:`ALLOWABLE`, one row per
equation. ``tests/fixtures/asce7_22_combinations.json`` holds what they give for
a sample model; the FERS Cloud generator is tested against the same file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# No row has T: its factor is the engineer's (§2.3.4, §2.4.4).
ACTION_TYPES = ("Dead", "Live", "RoofLive", "Snow", "Rain", "Wind", "Seismic", "Temperature")
ROOF_ACTIONS = ("RoofLive", "Snow", "Rain")


@dataclass(frozen=True)
class Row:
    """One equation. ``dead`` multiplies D, plus ``ev``·S_DS where E_v acts;
    ``live`` L; ``roof`` the factor on L_r, S and R, of which one is taken;
    ``wind`` one wind case; ``seismic`` one seismic case times ρ."""

    equation: str
    dead: float
    live: float = 0.0
    roof: Optional[Tuple[float, float, float]] = None
    # The roof load leads: the row exists only where the model has one.
    roof_leads: bool = False
    wind: float = 0.0
    seismic: float = 0.0
    ev: float = 0.0
    snow_with_seismic: float = 0.0
    # §2.3.1 exception 1 (§2.3.6 beside E) may lower this row's 1.0·L to 0.5·L.
    live_reducible: bool = False


# §2.3.1 and §2.3.6 (E = ρ·Q_E ± 0.2·S_DS·D). Snow is a strength-level load in
# ASCE 7-22: 1.0·S where it leads, 0.3·S beside another variable load.
STRENGTH: Sequence[Row] = (
    Row("1.4D", dead=1.4),
    Row("1.2D + 1.6L + (0.5Lr or 0.3S or 0.5R)", dead=1.2, live=1.6, roof=(0.5, 0.3, 0.5)),
    Row(
        "1.2D + (1.6Lr or 1.0S or 1.6R) + L",
        dead=1.2,
        live=1.0,
        roof=(1.6, 1.0, 1.6),
        roof_leads=True,
        live_reducible=True,
    ),
    Row("1.2D + (1.6Lr or 1.0S or 1.6R) + 0.5W", dead=1.2, roof=(1.6, 1.0, 1.6), roof_leads=True, wind=0.5),
    Row(
        "1.2D + 1.0W + L + (0.5Lr or 0.3S or 0.5R)",
        dead=1.2,
        live=1.0,
        roof=(0.5, 0.3, 0.5),
        wind=1.0,
        live_reducible=True,
    ),
    Row("0.9D + 1.0W", dead=0.9, wind=1.0),
    Row(
        "1.2D + Ev + Eh + L + 0.15S",
        dead=1.2,
        live=1.0,
        seismic=1.0,
        ev=0.2,
        snow_with_seismic=0.15,
        live_reducible=True,
    ),
    Row("0.9D - Ev + Eh", dead=0.9, seismic=1.0, ev=-0.2),
)

# §2.4.1 and §2.4.5. Snow, a strength-level load, takes 0.7, and 0.1 beside E and 0.75·L.
ALLOWABLE: Sequence[Row] = (
    Row("D", dead=1.0),
    Row("D + L", dead=1.0, live=1.0),
    Row("D + (Lr or 0.7S or R)", dead=1.0, roof=(1.0, 0.7, 1.0), roof_leads=True),
    Row("D + 0.75L + 0.75(Lr or 0.7S or R)", dead=1.0, live=0.75, roof=(0.75, 0.525, 0.75)),
    Row("D + 0.6W", dead=1.0, wind=0.6),
    Row(
        "D + 0.75L + 0.75(0.6W) + 0.75(Lr or 0.7S or R)",
        dead=1.0,
        live=0.75,
        roof=(0.75, 0.525, 0.75),
        wind=0.45,
    ),
    Row("0.6D + 0.6W", dead=0.6, wind=0.6),
    Row("D + 0.7Ev + 0.7Eh", dead=1.0, seismic=0.7, ev=0.14),
    Row(
        "D + 0.525Ev + 0.525Eh + 0.75L + 0.1S",
        dead=1.0,
        live=0.75,
        seismic=0.525,
        ev=0.105,
        snow_with_seismic=0.1,
    ),
    Row("0.6D - 0.7Ev + 0.7Eh", dead=0.6, seismic=0.7, ev=-0.14),
)


@dataclass
class Combination:
    """A generated combination: its name, ``{load case id: factor}`` and the
    design basis the engine reads (``"Strength"`` or ``"AllowableStress"``)."""

    name: str
    factors: Dict[int, float]
    design_basis: str


def generate(
    cases: Iterable[Tuple[int, Optional[str]]],
    *,
    strength: bool = True,
    allowable: bool = True,
    live_half: bool = False,
    sds: float = 0.0,
    rho: float = 1.0,
) -> List[Combination]:
    """The ASCE 7-22 combinations of load cases given as ``(id, action)``; a
    case without an action is left out.

    ``live_half`` takes §2.3.1 exception 1 (§2.3.6 beside E): 0.5·L in the rows with 1.0·L where
    L_o ≤ 100 psf, outside garages and places of public assembly. ``sds``
    (S_DS) makes E_v = 0.2·S_DS·D; ``rho`` is the redundancy factor on Q_E.
    """
    if sds < 0.0:
        raise ValueError(f"sds must be zero or more; got {sds}")
    if rho <= 0.0:
        raise ValueError(f"rho must be greater than zero; got {rho}")
    by: Dict[str, List[int]] = {a: [] for a in ACTION_TYPES}
    for case_id, action in cases:
        if action is None:
            continue
        if action not in ACTION_TYPES:
            raise ValueError(f"load case {case_id} has action {action!r}; known: {', '.join(ACTION_TYPES)}")
        by[action].append(case_id)
    if not by["Dead"]:
        raise ValueError("ASCE 7 combinations need a load case with action 'Dead'")
    out: List[Combination] = []
    if strength:
        out.extend(_expand(STRENGTH, by, "Strength", live_half, sds, rho))
    if allowable:
        out.extend(_expand(ALLOWABLE, by, "AllowableStress", False, sds, rho))
    return _unique(out)


def _expand(
    rows: Sequence[Row],
    by: Dict[str, List[int]],
    basis: str,
    live_half: bool,
    sds: float,
    rho: float,
) -> List[Combination]:
    tag = "LRFD" if basis == "Strength" else "ASD"
    roofs = [(ROOF_ACTIONS.index(a), cid) for a in ROOF_ACTIONS for cid in by[a]]
    out: List[Combination] = []
    for row in rows:
        if (row.wind and not by["Wind"]) or (row.seismic and not by["Seismic"]):
            continue
        if row.roof is None:
            roof_options: List[Optional[Tuple[int, int]]] = [None]
        elif row.roof_leads:
            if not roofs:
                continue
            roof_options = list(roofs)
        else:
            # The companion roof load also not acting.
            roof_options = list(roofs) + [None] if roofs else [None]
        winds: List[Optional[int]] = list(by["Wind"]) if row.wind else [None]
        quakes: List[Optional[Tuple[int, float]]] = (
            [(cid, s) for cid in by["Seismic"] for s in (1.0, -1.0)] if row.seismic else [None]
        )
        # Beside E one snow case at a time, as beside any other load, or none.
        snows: List[Optional[int]] = (
            (list(by["Snow"]) + [None] if by["Snow"] else [None])
            if row.seismic and row.snow_with_seismic
            else [None]
        )
        full_live = 0.5 if live_half and row.live_reducible else row.live
        lives = [full_live, 0.0] if full_live and by["Live"] else [full_live]
        dead = row.dead + row.ev * sds
        for live in lives:
            for roof in roof_options:
                for wind in winds:
                    for quake in quakes:
                        for snow in snows:
                            out.append(
                                _combination(
                                    row, tag, basis, by, dead, live, roof, wind, quake, snow, rho, roofs
                                )
                            )
    return out


def _combination(
    row: Row,
    tag: str,
    basis: str,
    by: Dict[str, List[int]],
    dead: float,
    live: float,
    roof: Optional[Tuple[int, int]],
    wind: Optional[int],
    quake: Optional[Tuple[int, float]],
    snow: Optional[int],
    rho: float,
    roofs: List[Tuple[int, int]],
) -> Combination:
    factors: Dict[int, float] = {}

    def add(cid: int, f: float) -> None:
        if f != 0.0:
            factors[cid] = factors.get(cid, 0.0) + f

    for cid in by["Dead"]:
        add(cid, dead)
    for cid in by["Live"]:
        add(cid, live)
    parts = []
    if roof is not None:
        kind, cid = roof
        add(cid, row.roof[kind])
        parts.append(f"{ROOF_ACTIONS[kind]} {cid}")
    if wind is not None:
        add(wind, row.wind)
        parts.append(f"Wind {wind}")
    if quake is not None:
        cid, sign = quake
        add(cid, sign * row.seismic * rho)
        parts.append(f"{'+' if sign > 0 else '-'}Seismic {cid}")
    if snow is not None:
        add(snow, row.snow_with_seismic)
        parts.append(f"Snow {snow}")
    if row.live and by["Live"] and live == 0.0:
        parts.append("without L")
    if row.roof is not None and not row.roof_leads and roofs and roof is None:
        parts.append("without Lr, S or R")
    if row.seismic and row.snow_with_seismic and by["Snow"] and snow is None:
        parts.append("without S")
    name = f"{tag} {row.equation}"
    if parts:
        name += " (" + ", ".join(parts) + ")"
    return Combination(name=name, factors=factors, design_basis=basis)


def _unique(combos: List[Combination]) -> List[Combination]:
    """Drops a combination whose factors repeat an earlier one of the same basis:
    a row whose companion loads the model lacks can come out as another row."""
    seen = set()
    out = []
    for c in combos:
        key = (c.design_basis, tuple(sorted((k, round(v, 12)) for k, v in c.factors.items())))
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out
