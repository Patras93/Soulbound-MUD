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
