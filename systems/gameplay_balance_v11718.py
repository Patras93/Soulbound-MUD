"""Shared per-action restoration ceilings for the live game (v117.00.18).

Ceilings bound the amount restored, not resulting HP. A small missing
amount may still be restored completely. No character progression cap.
"""

SINGLE_HEAL_PERCENT = 35
GROUP_HEAL_PERCENT = 20
SUPPORT_SINGLE_PERCENT = 40
SUPPORT_GROUP_PERCENT = 25
REGEN_PULSE_PERCENT = 5
WEAPON_RECOVERY_PERCENT = 10
RUNIC_RECOVERY_PERCENT = 15
SUMMON_RECOVERY_PERCENT = 10
DRAIN_RECOVERY_PERCENT = 25
COMBAT_CONSUMABLE_PERCENT = 40


def bounded_restore(maximum, amount, percent):
    maximum = max(0, int(maximum))
    amount = max(0, int(amount))
    # Integer arithmetic avoids float rounding above large SQLite values.
    limit = max(1, maximum * int(percent) // 100) if maximum else 0
    return min(amount, limit)


def bounded_skill_heal(skill, maximum, amount, *, group=None, support=False):
    if group is None:
        group = skill.get("kind") == "group_heal"
    percent = (
        (SUPPORT_GROUP_PERCENT if support else GROUP_HEAL_PERCENT)
        if group else
        (SUPPORT_SINGLE_PERCENT if support else SINGLE_HEAL_PERCENT)
    )
    return bounded_restore(maximum, amount, percent)


# v117.00.20: significant mana pools cannot turn cost-based healing into
# unlimited recovery. Keep early pools and mana-free physical skills intact.
RECOVERY_MANA_RESERVE = 10_000
RECOVERY_MANA_PERCENT = {"heal": 4, "group_heal": 6, "regen": 3, "drain": 2}


def recovery_skill(skill):
    return skill.get("kind") in RECOVERY_MANA_PERCENT


def paid_skill_mana_cost(actor, skill, nominal):
    nominal = max(0, int(nominal))
    if not nominal:
        return 0
    discounted = max(0, int(round(nominal * actor.equipment_mp_cost_multiplier_v11176())))
    pct = RECOVERY_MANA_PERCENT.get(skill.get("kind"), 0)
    if not pct:
        return discounted
    if skill.get("mec_special") == "heal_beam" and actor.mec_support_effect_v11149():
        pct = RECOVERY_MANA_PERCENT["group_heal"]
    reserve = max(0, int(actor.max_mana()) - RECOVERY_MANA_RESERVE)
    # Discount applies to the base cost, but not the minimum high-pool cost.
    return max(discounted, (reserve * pct + 99) // 100)


def drain_recovery_from_damage(inflicted, percent, class_multiplier):
    inflicted = max(0, int(inflicted))
    if not inflicted or percent <= 0 or class_multiplier <= 0:
        return 0
    return min(inflicted, max(1, int(inflicted * percent * class_multiplier)))
