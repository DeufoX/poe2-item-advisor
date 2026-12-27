"""Build de besta com duas armas: qual conjunto dispara munição e qual lança granadas.

A base Trarthan Cannon (e o único Redemption) tem "Cannot load or fire Ammunition": lança granadas, mas não
dispara Incendiary Shot e as outras habilidades de munição. Ela só serve no conjunto das granadas, e cada arma
tem que ser medida com a habilidade que ela usa.
"""
import dataclasses

from item_parser import weapon_family

NO_AMMO = "cannot load or fire ammunition"
NO_AMMO_STAT = "implicit.stat_3663551379"          # id desse mod no trade
CANNONS = {"trarthan cannon", "redemption"}
# gemas com a etiqueta Ammunition / Grenade no PoB (Data/Gems.lua)
AMMO = {s.lower() for s in (
    "Armour Piercing Rounds", "Explosive Shot", "Fragmentation Rounds", "Galvanic Rounds", "Glacial Bolt",
    "Graven Stakes", "Hailstorm Rounds", "High Velocity Rounds", "Ice Shards", "Incendiary Shot", "Permafrost Bolts",
    "Plasma Blast", "Rapid Shot", "Requiem", "Shockburst Shards", "Siege Cascade", "Stormblast Bolts")}
GRENADE = {s.lower() for s in (
    "Cluster Grenade", "Explosive Grenade", "Flash Grenade", "Gas Grenade", "Mortar Cannon", "Oil Grenade",
    "Sulphite Grenade", "Voltaic Grenade")}


def no_ammo(item):
    """O item (seu ou do trade) não dispara munição?"""
    return ((item.base or "").lower() in CANNONS or (item.name or "").lower() in CANNONS
            or any(NO_AMMO in (m.text or "").lower() for m in item.mods))


def guide_skills(profile, kind):
    """Habilidades de munição (AMMO) ou granada (GRENADE) da etapa do guia."""
    stage = getattr(profile, "stage", None)
    return [s["name"] for s in (stage.skills if stage else []) if s["name"].lower() in kind]


def _cannon_sets(profile, gear):
    """Conjuntos (1, 2, 3) em que o guia pede, ou você usa, uma arma que não dispara munição."""
    out = set()
    for bi in profile.stage.items:
        if bi.slot == "Weapon" and ((bi.unique or "").lower() in CANNONS or (bi.base or "").lower() in CANNONS):
            out.add(int(bi.inventory_id[-1]))
    if gear is not None and gear.pob_file is not None:
        for n in (1, 2, 3):
            pos = type("P", (), {"inventory_id": f"Weapon{n}", "slot": "Weapon"})
            if any(no_ammo(it) for it in gear.equipped_for(pos)):
                out.add(n)
    return out


def role(profile, gear, target):
    """O que a arma dessa posição dispara: "ammo", "grenade" ou None (a build não separa as armas)."""
    if target is None or target.slot != "Weapon" or not guide_skills(profile, AMMO):
        return None
    cannons = _cannon_sets(profile, gear)
    if not cannons or not guide_skills(profile, GRENADE):
        return None
    return "grenade" if int(target.inventory_id[-1]) in cannons else "ammo"


def blocked(profile, gear, target):
    """Por que uma arma sem munição não serve nessa posição ("" = serve)."""
    ammo = guide_skills(profile, AMMO)
    if target is None or target.slot != "Weapon" or not ammo:
        return ""
    n = int(target.inventory_id[-1])
    cannons = _cannon_sets(profile, gear)
    if n in cannons:
        return ""
    # o primeiro conjunto sem canhão é o da munição; os outros podem ficar com as granadas
    main = next((i for i in (1, 2, 3) if i not in cannons), None)
    if n != main and guide_skills(profile, GRENADE):
        return ""
    nades = guide_skills(profile, GRENADE)
    spot = next(iter(sorted(cannons)), 2 if main == 1 else 1)
    return (f"Não dispara munição, e na {target.label} a build usa {', '.join(ammo)}. "
            + (f"Esta arma só serve na Arma {spot}, para {', '.join(nades)}." if nades else
               "Esta arma só lança granadas, que a build não usa."))


def only_grenades(profile):
    """Aviso para o canhão quando não dá para saber em qual das suas armas ele entraria."""
    ammo, nades = guide_skills(profile, AMMO), guide_skills(profile, GRENADE)
    return (f"Não dispara munição: não serve na arma da {', '.join(ammo)}"
            + (f", só na que lança {', '.join(nades)}." if nades else ", e a build não usa granadas."))


def position_for(item, profile, gear):
    """Besta que você dropou: a posição em que ela entra (canhão = a das granadas, o resto = a da munição).
    None quando a build não separa as armas."""
    if gear is None or gear.pob_file is None or item.slot != "Weapon" or not guide_skills(profile, AMMO):
        return None
    if weapon_family(item.item_class) != "crossbow" and weapon_family(item.base or "") != "crossbow":
        return None
    cannons, cannon = _cannon_sets(profile, gear), no_ammo(item)
    if not cannon and not cannons:
        return None
    main = next((i for i in (1, 2, 3) if i not in cannons), 1)
    n = main
    if cannon and guide_skills(profile, GRENADE):
        n = min(cannons) if cannons else (2 if main == 1 else 1)
    weapons = [bi for bi in gear.scan_items(profile.stage.items) if bi.slot == "Weapon"]
    for bi in weapons:
        if bi.inventory_id == f"Weapon{n}":
            return bi
    if not weapons:
        return None
    return dataclasses.replace(weapons[0], inventory_id=f"Weapon{n}", model_from=weapons[0].label)
