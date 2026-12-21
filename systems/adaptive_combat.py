# -*- coding: utf-8 -*-
"""Adaptive combat scaling for Soulbound v1.13.30.

This layer does not rewrite authored templates. It computes encounter-local
targets from the actual local party and the actual player being hit.
"""

import math
from decimal import Decimal, ROUND_CEILING, localcontext

V11330_ADAPTIVE_COMBAT_VERSION = "1.13.30"

V11330_TARGET_FIGHT_SECONDS = {
    "normal": 8.0,
    "elite": 10.0,
    "rare": 12.0,
    "mini": 18.0,
    "boss": 28.0,
    "world_boss": 45.0,
}

V11330_TARGET_HP_FRACTION_PER_MOB_ACTION = {
    "normal": 0.07,
    "elite": 0.085,
    "rare": 0.10,
    "mini": 0.12,
    "boss": 0.14,
    "world_boss": 0.16,
}


def adaptive_combat_rank_v11330(template):
    template = template or {}
    raw = str(template.get("rank", "") or "").strip().casefold()
    if (
        template.get("world_boss")
        or template.get("v016_world_boss")
        or template.get("mythic_crypt_boss")
        or template.get("mythic_astral_boss")
        or template.get("uoss_superboss")
        or raw == "world_boss"
    ):
        return "world_boss"
    if (
        template.get("crypt_boss")
        or template.get("astral_boss")
        or template.get("magitek_boss")
        or template.get("machine_boss")
        or template.get("giant_fortress_boss")
        or template.get("boss")
        or template.get("boss_mechanic")
        or raw == "boss"
    ):
        return "boss"
    if template.get("mini_boss") or raw in ("mini", "miniboss", "mini_boss"):
        return "mini"
    if (
        template.get("rare_mob")
        or template.get("rare_variant")
        or template.get("rare_troll")
        or template.get("v016_legendary_rare")
        or raw == "rare"
    ):
        return "rare"
    if template.get("elite_affix") or template.get("elite") or raw == "elite":
        return "elite"
    return "normal"


# v2.32.5: Make *all* high-level hunting grounds meaningful. An authored
# depth/region/stage determines an enemy's threat; player stats remain uncapped
# and there are no entry locks or caps on companion damage.
V2325_DEEP_DUNGEON_FLOOR_KEYS = (
    "crypt_floor", "mythic_crypt_floor", "astral_floor", "mythic_astral_floor",
    "giant_fortress_floor", "magitek_floor", "profession_dungeon_floor",
    "uoss_deep_dungeon_floor",
)
V2325_HIGH_AREA_STAGE_KEYS = (
    "terrain_room_stage_v0362", "generator_level",
    "recommended_mastery", "recommended_level", "v019_stage",
)


def adaptive_dungeon_floor_v2325(template):
    """Read explicit dungeon-depth tags, if any (kept for earlier callers)."""
    if not isinstance(template, dict) or template.get("training_dummy"):
        return 0
    depths = []
    for key in V2325_DEEP_DUNGEON_FLOOR_KEYS:
        try:
            value = int(template.get(key) or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if value > 0:
            depths.append(value)
    return max(depths, default=0)


def adaptive_encounter_stage_v2325(template, room=None):
    """Authoritative threat stage for a fight in a dungeon or high-level area.

    Prefer real floor/room metadata, with template stage also covering event
    enemies, Ocean encounters, high-tier bosses and dynamically created mobs.
    A noncombat hub or training dummy never gets a threat stage. Avoid relying
    on template ``level`` (which often means a different progression system).
    """
    if not isinstance(template, dict) or template.get("training_dummy"):
        return 0
    from systems.authored_threat_v11714 import STAGE_KEY, BALANCED_KEY, restored_depth_stage
    candidates = [adaptive_dungeon_floor_v2325(template)]
    for key in (STAGE_KEY, BALANCED_KEY):
        if template.get(key):
            candidates.append(int(template[key]))
    for data in (template, room):
        if not isinstance(data, dict):
            continue
        if data.get("training_dummy"):
            return 0
        candidates.append(max(adaptive_dungeon_floor_v2325(data), restored_depth_stage(data)))
        for key in V2325_HIGH_AREA_STAGE_KEYS:
            try:
                stage = int(data.get(key) or 0)
            except (TypeError, ValueError, OverflowError):
                continue
            if stage > 0:
                candidates.append(stage)
    return max(candidates)


def adaptive_dungeon_pressure_v2325(template, character_level, room=None):
    """Return (HP multiplier percent, incoming damage multiplier) for high areas.

    This uses the area's *actual recommended combat stage*, not the party's
    combined power or an arbitrary name. Floor/area depth may be unlimited;
    relative extra HP/damage saturates after a 600-level mismatch for sensible
    encounter timing, while the authored base difficulty keeps increasing.
    """
    if character_level is None:
        return 100, 1.0
    stage = adaptive_encounter_stage_v2325(template, room)
    # Only high-level terrain is affected; low level enemies and novice areas
    # retain their existing combat balance and beginner damage protection.
    if stage < 100:
        return 100, 1.0
    level = max(1, int(character_level))
    gap = min(600, max(0, stage - level - 25))
    if not gap:
        return 100, 1.0
    hp_percent = 100 + (60 * gap // 100) + (10 * gap * gap // 10_000)
    damage_multiplier = 1.0 + 0.38 * (gap / 100.0)
    return hp_percent, round(damage_multiplier, 4)



# v3.00.0: dangerous enemies do not become trivial merely because a lower-level
# character owns powerful gear, many classes or high-stat mercenaries. This is a
# *soft* encounter modifier: it never locks a fight, alters the player's data,
# penalizes the ally's own damage or changes experience rewards directly.
def adaptive_underlevel_pressure_v3000(template, character_level, room=None):
    """(HP percent, incoming multiplier), measured against authored stage.

    Every genuine recommended stage is covered, including level 1-99 regions.
    The first five levels of mismatch are grace; after that the challenge rises
    continuously relative to the hero's level. Large gaps saturate *only the
    relative bonus* for computational safety; authored dungeon/floor difficulty
    continues its own unbounded scaling.
    """
    if character_level is None:
        return 100, 1.0
    stage = adaptive_encounter_stage_v2325(template, room)
    if stage <= 0:
        return 100, 1.0
    level = max(1, int(character_level))
    deficit = max(0, stage - level - 5)
    if deficit == 0:
        return 100, 1.0
    # Compare as integers first: infinite floor IDs may exceed float limits.
    denominator = max(15, (level + 1) // 2)
    relative_gap = (16.0 if deficit >= 16 * denominator
                    else deficit / denominator)
    hp_percent = 100 + round(75.0 * relative_gap + 14.0 * relative_gap ** 1.5)
    incoming = 1.0 + min(3.8, 0.42 * relative_gap)
    return hp_percent, round(incoming, 4)


# v11.00.13: actual level disadvantage, not a restriction on player damage.
# The stage is an authored requirement; 20+ levels of disadvantage must be
# threatening even to exceptionally equipped characters and their companions.
V110013_RANK_PRESSURE = {
    "normal": 1.0, "elite": 1.35, "rare": 1.55,
    "mini": 2.0, "boss": 2.7, "world_boss": 3.6,
}


def underlevel_threat_v110013(template, character_level, room=None):
    """Return severity (>=0) and rank strength; no effect at proper level.

    Fractions depend on *level difference*, not equipment, class count,
    summons, mercenary contracts or capped stat values. Never modifies XP.
    """
    if character_level is None:
        return 0.0, 1.0
    stage = adaptive_encounter_stage_v2325(template, room)
    if stage <= 0:
        return 0.0, 1.0
    level = max(1, int(character_level))
    gap = max(0, stage - level)
    if gap <= 5:
        return 0.0, 1.0
    # Soft ramp until 20; at +20 the severe curve starts. Bounded severity
    # preserves numeric stability for unbounded dungeon floor IDs.
    severity = 60.0 if gap >= 905 else (gap - 5) / 15.0
    return severity, V110013_RANK_PRESSURE[adaptive_combat_rank_v11330(template)]


def underlevel_hp_multiplier_v110013(template, character_level, room=None):
    severity, rank = underlevel_threat_v110013(template, character_level, room)
    if severity <= 0:
        return 1.0
    return 1.0 + rank * (3.0 * severity + 5.0 * severity * severity)


def underlevel_incoming_fraction_v110013(template, character_level, room=None):
    severity, rank = underlevel_threat_v110013(template, character_level, room)
    if severity <= 0:
        return 0.0
    # At level 18 vs requirement 57 normal foes target >=100% HP per action;
    # bosses and world bosses hit harder. No reductions to raw player damage.
    return min(2.75, (0.13 * severity + 0.37 * severity ** 1.5) * rank)


def adaptive_combined_pressure_v3000(template, character_level, room=None):
    """Keep previous high-area guarantees; strengthen any underleveled area."""
    old_hp, old_damage = adaptive_dungeon_pressure_v2325(template, character_level, room)
    new_hp, new_damage = adaptive_underlevel_pressure_v3000(template, character_level, room)
    return max(old_hp, new_hp), max(old_damage, new_damage)


def adaptive_target_max_hp_v11330(base_max_hp, party_dps, template, party_level=None, room=None):
    """Target enough HP for several seconds of the current party's real output."""
    base = max(1, int(base_max_hp or 1))
    # Use decimal, not a floating-point product: massive player/mercenary DPS
    # must never overflow to inf or fall back to a hard HP ceiling.
    raw_dps = Decimal(str(party_dps or 1))
    if not raw_dps.is_finite():
        raise ValueError("Encounter DPS must be finite")
    dps = max(Decimal(1), raw_dps)
    rank = adaptive_combat_rank_v11330(template)
    seconds = Decimal(str(V11330_TARGET_FIGHT_SECONDS[rank]))
    elite_multiplier = Decimal(str(
        (template or {}).get("elite_hp_multiplier_v11338", 1.0) or 1.0
    ))
    if not elite_multiplier.is_finite():
        raise ValueError("Elite HP multiplier must be finite")
    elite_multiplier = max(Decimal(1), elite_multiplier)
    with localcontext() as ctx:
        ctx.prec = max(40, len(dps.as_tuple().digits) + 18)
        target = max(base, int((dps * seconds).to_integral_value(rounding=ROUND_CEILING)))
        # Apply the elite extension to the full target, including authored HP.
        target = max(base, int(
            (Decimal(target) * elite_multiplier).to_integral_value(rounding=ROUND_CEILING)
        ))
    # Parties far below their hunting-ground stage cannot turn a stage-400
    # encounter into stage-100 farming just by grouping.
    hp_percent, _ = adaptive_combined_pressure_v3000(template, party_level, room)
    if hp_percent > 100:
        target = (target * hp_percent + 99) // 100
    # Extra armor/health against much lower-level parties also protects against
    # full-strength summons and mercenaries without nerfing their actual hits.
    boost = underlevel_hp_multiplier_v110013(template, party_level, room)
    if boost > 1.0:
        target = target * int(boost)
    return target



def authored_stage_combat_level_v11651(template, room=None):
    """Combat-level recommendation, separate from numeric Generator stage.

    Crypt templates have had Generator stage = 79 + floor since v12.00.2;
    that stage is already used to create their high *authored* HP/damage.
    Treating it as a second player-level deficit multiplied the very same
    dungeon difficulty again (floor 60 / level 73 became x33 HP in v116.50).
    This is a soft recommendation, not an entry gate or EXP requirement.
    """
    stage = adaptive_encounter_stage_v2325(template, room)
    if not isinstance(template, dict):
        return stage
    # Normal crypts are already tougher than open-world mobs of the same
    # floor, and the first crypt floor is deliberately an endgame location.
    # +20 is for the *extra encounter modifier only*, not for generated HP.
    floor = adaptive_dungeon_floor_v2325({'crypt_floor':template.get('crypt_floor')}) if template.get('crypt_floor') is not None else 0
    if floor:
        return floor + 20
    mythic = adaptive_dungeon_floor_v2325({'mythic_crypt_floor':template.get('mythic_crypt_floor')}) if template.get('mythic_crypt_floor') is not None else 0
    if mythic:
        # Mythic starts at the genuinely late-game combat stage (115 + floor),
        # not floor+60. Authored difficulty is still built exactly once.
        return mythic + 115
    return stage


def authored_stage_challenge_multiplier_v11650(
        template, character_level, room=None, real_players=1, mercenaries=0, companions=0):
    """v116.51: modest, bounded GLOBAL resistance against farming above level.

    Preserve all authored HP/damage, dungeon rank mechanics, boss profiles,
    full strength of hires and summons, and the 1–6 *real* player cap.
    Never stack the old squared level gap and full companion multiplier.
    Only the optional extra HP changes, never rewards or character damage.
    """
    if not isinstance(template, dict) or template.get('training_dummy') or character_level is None:
        return 1.0
    stage = authored_stage_combat_level_v11651(template, room)
    level = max(1, int(character_level))
    deficit = max(0, stage - level - 5)
    if not deficit:
        return 1.0
    # The original v116.50 formula grew quadratically and could turn a
    # normal dungeon mob into a boss even before its authored rank/HP.
    # sqrt is smooth, scales even at extremely high stages and is capped.
    gap = min(1000, deficit)
    stage_factor = 1.0 + min(0.75, 0.04 * math.sqrt(gap))
    fighters = max(1, min(6, int(real_players)))
    assistants = max(0, min(18, int(mercenaries)))
    pets = max(0, min(24, int(companions)))
    # Helpers already provide 100% of their own damage, so their *count*
    # cannot also multiply enemy health several-fold. In a six-player party
    # the extra HP remains bounded while hired assistance still matters.
    team_factor = 1.0 + min(0.32,
        0.04 * (fighters - 1) + 0.012 * assistants + 0.008 * pets)
    return round(min(2.30, stage_factor * team_factor), 4)



# v116.00.52: a short, bounded survival floor based on the CURRENT LOCAL
# PLAYERS' actual attack cadence, rather than blindly multiplying monster HP
# by the number of hires. The floor is applied only in a level-appropriate or
# more difficult zone. Overlevelled players can still farm old areas quickly.
# Each rank retains its authored HP, mechanics, base rewards and relative role.
V11652_COMBAT_SECONDS_TENTHS = {
    "normal": 35, "elite": 45, "rare": 55,
    "mini": 75, "boss": 110, "world_boss": 150,
}
V11652_COMBAT_HP_CEILINGS = {
    "normal": 40, "elite": 50, "rare": 60,
    "mini": 75, "boss": 100, "world_boss": 130,
}


def authored_party_damage_target_hp_v11652(
        template, base_hp, player_level, party_dps, room=None,
        real_players=1, mercenaries=0, companions=0, *, skill_burst=0,
        helper_opening_burst=0):
    """Supplement authored HP only where the party actually outdamages it.

    This target is a NON-stacking MAXIMUM with stage-based resistance, never
    its product. Real DPS from all players is sampled on a short per-session
    cache. Hires/pets make a bounded *estimated* contribution, do not occupy
    player slots and are not modified. At low DPS the target is unchanged.
    """
    base = max(1, int(base_hp or 1))
    if (not isinstance(template, dict) or template.get('training_dummy')
            or player_level is None):
        return base
    stage = authored_stage_combat_level_v11651(template, room)
    level = max(1, int(player_level))
    # v116.56: ordinary old starter zones stay easy; high-tier hunting
    # grounds and real dungeons up to 40 levels behind the player remain
    # useful fights for an advanced party when their actual skill burst is huge.
    burst = max(0, int(skill_burst or 0))
    tier_ok = stage >= level - 15
    # A level-85 player should not one-shot genuine stage-30+ hunting
    # grounds solely because an older release classified them as obsolete.
    # Starter rooms remain trivial; a high-level player still dominates
    # sectors below roughly a third of their level.
    burst_ok = (burst > 0 or int(helper_opening_burst or 0) > 0) and stage >= max(25, level // 3)
    if stage <= 0 or not (tier_ok or burst_ok):
        return base
    try:
        dps = max(0, int(party_dps or 0))
    except (ValueError, OverflowError, TypeError):
        return base
    if not dps and not burst:
        return base
    rank = adaptive_combat_rank_v11330(template)
    real = max(1, min(6, int(real_players)))
    hires = max(0, min(18, int(mercenaries)))
    pets = max(0, min(24, int(companions)))
    # Mercenaries have full-powered five-second actions, not additional player
    # slots or guaranteed simultaneous bursts. The 35%/25% factors are
    # intentionally below their theoretical maximum damage to protect weak
    # parties from inflated projections. No bonus without measured player DPS.
    helper_percent = 100 + min(300, (35 * hires + 25 * pets) // real)
    target = ((dps * V11652_COMBAT_SECONDS_TENTHS[rank] * helper_percent)
              + 999) // 1000
    # The v116.52 relative HP ceiling could be below a SINGLE real skill
    # (e.g. a powerful Mec versus a 55k-HP mythical opponent). Its old DPS
    # floor remains capped for compatibility, but actual trained-skill burst
    # is independently targeted to ~2-4 complete offensive rotations.
    burst_rotations = {'normal':2, 'elite':2, 'rare':3,
                       'mini':3, 'boss':4, 'world_boss':4}
    # Hires and pets may act before the owner's first standard hit. Count
    # them as a bounded share of one burst, never as extra real players.
    helper_burst_percent = 100 + min(100, (25 * hires + 10 * pets) // real)
    burst_target = ((burst * burst_rotations[rank] * helper_burst_percent + 99)
                    // 100) if burst_ok or tier_ok else 0
    # The number of hires does not describe their damage: nine companions
    # inherited from a 10M-hit owner can finish the mob before the first
    # player's action.  Estimate a first five-second hired volley through
    # their actual non-mutating combat model (cached by the caller).
    helper = max(0, int(helper_opening_burst or 0))
    # A skill and the helper first wave can land in the SAME action cycle.
    # MAX(skill, helper) would still let that combined volley kill in one turn.
    # Use roughly two rotations, and no multiplication by unrelated zones.
    combined_target = ((burst * 100 + helper * 65) * burst_rotations[rank] + 99) // 100
    return max(base, min(base * V11652_COMBAT_HP_CEILINGS[rank], target),
               burst_target, combined_target)

def adaptive_reward_multiplier_v11330(base_max_hp, scaled_max_hp):
    """Diminishing, uncapped compensation for actual extra combat effort.

    Logarithmic growth avoids exponential economy inflation; unlike the former
    3x ceiling, harder fights continue improving the reward. No changes to the
    no-party-penalty and other independent reward rules.
    """
    base = max(1, int(base_max_hp or 1))
    scaled = max(base, int(scaled_max_hp or base))
    if scaled == base:
        return 1.0
    # log2(huge_int) is supported by Python without converting the integer
    # to float first; dividing huge ints would overflow at ~1e308.
    log_ratio = max(0.0, math.log2(scaled) - math.log2(base))
    return round(1.0 + 0.5 * log_ratio, 4)



def adaptive_target_incoming_fraction_v11330(template, party_size=1, player_level=None, room=None):
    """Per-action health pressure, including high-level regions and dungeons.

    Ordinary and level-appropriate fights retain their old balance.
    """
    rank = adaptive_combat_rank_v11330(template)
    base = float(V11330_TARGET_HP_FRACTION_PER_MOB_ACTION[rank])
    party_pressure = min(1.28, 1.0 + 0.04 * max(0, int(party_size or 1) - 1))
    normal = min(0.22, base * party_pressure)
    _, underlevel_multiplier = adaptive_combined_pressure_v3000(template, player_level, room)
    previous = min(0.45, normal * underlevel_multiplier)
    return max(previous, underlevel_incoming_fraction_v110013(template, player_level, room))


def adaptive_beginner_incoming_target_v2005(template, player_level, base_expected, desired, room=None):
    """Avoid adaptive one-shots from *ordinary* enemies against new players.

    Adaptive HP pressure remains intact for experienced players and for bosses.
    For low-level characters, never let a common enemy multiply its authored
    expected damage by an enormous factor solely because the player has high HP
    from Constitution/equipment. The raw authored strike is never reduced.
    Hires/summons neither raise nor lower this limit and remain fully effective.
    """
    base = max(1.0, float(base_expected))
    target = max(base, float(desired))
    if adaptive_combat_rank_v11330(template) != "normal":
        return target
    level = max(1, int(player_level or 1))
    # A high-level area's enemy is not a harmless beginner mob. Keeping the
    # original 1.5x novice protection here let level-1 players face level-80
    # foes without feeling the intended threat. Ordinary novice zones retain it.
    if adaptive_encounter_stage_v2325(template, room) >= level + 12:
        return target
    if level >= 65:
        return target
    # Level 1-15: up to +50% relative to the authored, defense-aware strike.
    # Smoothly release the protection as players advance; no lvl-9 cliff.
    multiplier = 1.50 * (1.10 ** max(0, level - 15))
    return max(base, min(target, base * multiplier))


def adaptive_combat_audit_v11330():
    errors = []
    ranks = ("normal", "elite", "rare", "mini", "boss", "world_boss")
    seconds = [V11330_TARGET_FIGHT_SECONDS[r] for r in ranks]
    pressure = [V11330_TARGET_HP_FRACTION_PER_MOB_ACTION[r] for r in ranks]
    if any(b < a for a, b in zip(seconds, seconds[1:])):
        errors.append("fight seconds are not monotonic by rank")
    if any(b < a for a, b in zip(pressure, pressure[1:])):
        errors.append("incoming pressure is not monotonic by rank")

    sample = {"rank": "normal"}
    if adaptive_target_max_hp_v11330(1000, 1000, sample) < 8000:
        errors.append("solo DPS does not raise ordinary mob HP enough")
    if adaptive_target_max_hp_v11330(1000, 4000, sample) <= adaptive_target_max_hp_v11330(1000, 1000, sample):
        errors.append("party DPS does not increase encounter HP")
    if adaptive_target_incoming_fraction_v11330({"rank": "boss"}, 4) <= adaptive_target_incoming_fraction_v11330({"rank": "normal"}, 1):
        errors.append("boss/party incoming pressure does not exceed solo normal pressure")
    if adaptive_reward_multiplier_v11330(1000, 1000) != 1.0:
        errors.append("base reward multiplier must remain 1.0")
    if not 1.0 < adaptive_reward_multiplier_v11330(1000, 16000) < 4.0:
        errors.append("adaptive reward multiplier out of bounds")

    # v1.13.37 production tuning matrix. Simulate local parties of 1-4 with
    # proportional real DPS. This protects both sides of the game-feel target:
    # ordinary mobs cannot collapse back to one-hit paper and cannot turn into
    # runaway sponges just because more players stand in the room.
    party_profiles = {}
    previous_normal_hp = 0
    for party_size in range(1, 5):
        party_dps = 1200.0 * party_size
        normal_hp = adaptive_target_max_hp_v11330(
            1000, party_dps, {"rank": "normal"}
        )
        boss_hp = adaptive_target_max_hp_v11330(
            5000, party_dps, {"rank": "boss"}
        )
        normal_seconds = normal_hp / party_dps
        boss_seconds = boss_hp / party_dps
        normal_pressure = adaptive_target_incoming_fraction_v11330(
            {"rank": "normal"}, party_size
        )
        boss_pressure = adaptive_target_incoming_fraction_v11330(
            {"rank": "boss"}, party_size
        )
        party_profiles[party_size] = {
            "party_dps": int(party_dps),
            "normal_hp": int(normal_hp),
            "normal_seconds": round(normal_seconds, 3),
            "boss_hp": int(boss_hp),
            "boss_seconds": round(boss_seconds, 3),
            "normal_pressure": round(normal_pressure, 5),
            "boss_pressure": round(boss_pressure, 5),
        }
        if normal_hp <= previous_normal_hp and previous_normal_hp:
            errors.append(
                f"party {party_size}: ordinary mob HP did not grow with local DPS"
            )
        previous_normal_hp = normal_hp
        if not 7.95 <= normal_seconds <= 8.05:
            errors.append(
                f"party {party_size}: ordinary target drifted from ~8s to {normal_seconds:.3f}s"
            )
        if not 27.95 <= boss_seconds <= 28.05:
            errors.append(
                f"party {party_size}: boss target drifted from ~28s to {boss_seconds:.3f}s"
            )
        if not 0.0 < normal_pressure < boss_pressure <= 0.22:
            errors.append(
                f"party {party_size}: incoming pressure ordering/cap invalid"
            )

    if adaptive_combat_rank_v11330({"uoss_superboss": True}) != "world_boss":
        errors.append("UOSS Super Boss is not classified as world_boss")
    elite_base = adaptive_target_max_hp_v11330(
        1000, 1200, {"rank": "elite"}
    )
    armored_elite = adaptive_target_max_hp_v11330(
        1000, 1200, {"rank": "elite", "elite_hp_multiplier_v11338": 1.20}
    )
    if armored_elite <= elite_base:
        errors.append("v1.13.38 armored elite HP multiplier is not respected")
    if not 7.0 <= V11330_TARGET_FIGHT_SECONDS["normal"] <= 10.0:
        errors.append("ordinary mob fight target left reviewed 7-10 second band")
    if not 24.0 <= V11330_TARGET_FIGHT_SECONDS["boss"] <= 32.0:
        errors.append("boss fight target left reviewed 24-32 second band")
    if not 40.0 <= V11330_TARGET_FIGHT_SECONDS["world_boss"] <= 55.0:
        errors.append("world boss fight target left reviewed 40-55 second band")

    return {
        "version": V11330_ADAPTIVE_COMBAT_VERSION,
        "production_matrix_version": "1.13.38",
        "party_profiles": party_profiles,
        "errors": errors,
        "error_count": len(errors),
    }


ADAPTIVE_COMBAT_AUDIT_V11330 = adaptive_combat_audit_v11330()
