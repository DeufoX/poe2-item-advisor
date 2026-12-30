"""Teste sem o jogo: avalia itens de exemplo contra a build escolhida.

Uso:  .venv\\Scripts\\python teste_itens.py [--preco]
"""
import sys

import build_loader
import evaluator
import item_parser
from build_loader import BuildProfile
from pricing import Pricer, PriceError

RING = """Item Class: Rings
Rarity: Rare
Doom Loop
Ruby Ring
--------
Requires: Level 52
--------
Item Level: 74
--------
{ Implicit Modifier — Elemental, Fire, Resistance }
+25(20-30)% to Fire Resistance (implicit)
--------
{ Prefix Modifier "Fecund" (Tier: 3) — Mana }
+118(105-124) to maximum Mana
{ Prefix Modifier "Thaumaturgist's" (Tier: 4) — Caster Damage }
+23(21-25) to Intelligence
{ Suffix Modifier "of the Comet" (Tier: 2) — Caster, Speed }
17(16-18)% increased Cast Speed
{ Suffix Modifier "of the Tempest" (Tier: 5) — Elemental, Lightning, Resistance }
+28(26-30)% to Lightning Resistance
"""

BOW = """Item Class: Bows
Rarity: Rare
Storm Thirst
Recurve Bow
--------
Physical Damage: 30-55
Critical Hit Chance: 5.00%
Attacks per Second: 1.10
--------
Requires: Level 40, 70 Dex
--------
Item Level: 60
--------
85% increased Physical Damage
+2 to Level of all Projectile Skills
"""

BOOTS = """Item Class: Boots
Rarity: Magic
Runner's Dunerunner Sandals of the Fox
--------
Quality: +10% (augmented)
Evasion Rating: 120
Energy Shield: 40
--------
Requires: Level 59
--------
Item Level: 65
--------
25% increased Movement Speed
+30% to Cold Resistance
"""

BELT = """Item Class: Belts
Rarity: Unique
Birthright Buckle
Wide Belt
--------
Requires: Level 30
--------
Item Level: 70
--------
+10 Charm Slots (implicit)
--------
+40 to maximum Life
"""

CURRENCY = """Item Class: Stackable Currency
Rarity: Currency
Exalted Orb
--------
Stack Size: 3/20
--------
Augments a Rare item with a new random modifier
"""

SAMPLES = {"anel raro": RING, "arco raro": BOW, "botas mágicas": BOOTS, "único da build": BELT,
           "moeda": CURRENCY}


def main():
    with_price = "--preco" in sys.argv
    guides = build_loader.discover()
    guide = next((g for g in guides if "SPARK" in g), next(iter(guides)))
    stage = guides[guide][-1]
    prof = BuildProfile.from_stage(stage)
    print(f"Build: {guide} / {stage.name} — defesa: {prof.defence}\n")
    pricer = Pricer("Conquerors of Wraeclast", "poe2-item-advisor/0.1 (ferramenta pessoal)")
    if with_price:
        pricer.load_static()
        pricer.load_ninja()
    cfg = {"sell_threshold_exalted": 5, "good_score": 55}
    for label, txt in SAMPLES.items():
        it = item_parser.parse(txt, pricer.bases)
        ev = evaluator.evaluate(it, prof)
        value, ptxt = None, ""
        if with_price:
            try:
                if it.rarity == "Unique":
                    r = pricer.price_unique(it.name, it.base); value = r.exalted
                    ptxt = f"{pricer.fmt(r.exalted)} ({r.count} anúncios)"
                elif it.rarity == "Rare":
                    r = pricer.price_rare(it); value = r.exalted
                    ptxt = f"{pricer.fmt(r.exalted)} ({r.count} anúncios, {r.note}) {r.url}"
                elif not it.is_equipment:
                    u = pricer.ninja_value(it.name); value = u * it.stack if u else None
                    ptxt = f"{pricer.fmt(u)} cada (poe.ninja)"
            except PriceError as e:
                ptxt = f"erro: {e}"
        evaluator.decide(ev, value, cfg)
        print(f"=== {label}: {it.display_name} [{it.item_class}/{it.rarity}] slot={it.slot} base={it.base!r}")
        print(f"    mods: {[(m.key, m.value, m.kind, m.tier) for m in it.mods]}")
        print(f"    score={ev.score}  veredito={[v for v, _ in ev.verdicts]}  preço={ptxt}")
        for s, r in ev.reasons:
            print(f"     {s} {r}")
        print()


if __name__ == "__main__":
    main()
