# -*- coding: utf-8 -*-
"""Fixed authored combat pressure for live worlds, not player/party scaling.

The legacy numeric generator still caps some of its curves at 800. Preserve
its authored stats as lower bounds, then add a single stage-based floor. The
first 100 levels retain their original balancing; special scripted UOSS
encounters, training and seasonal AUTO LVL keep their dedicated mechanics.
No player, account, DB, party or current damage output is read here.
"""
from __future__ import annotations

SAFE = 9_000_000_000_000_000_000
STAGE_KEY = 'authored_combat_stage_v11714'
FIXED_KEY = 'fixed_combat_pressure_v11714'
RANK_HP = {'normal':100, 'elite':135, 'rare':175, 'mini':240, 'boss':400, 'world_boss':600}
RANK_DAMAGE = {'normal':100, 'elite':110, 'rare':125, 'mini':140, 'boss':155, 'world_boss':180}


def positive(value):
    try:
        return max(0, int(value or 0))
    except (ValueError, TypeError, OverflowError):
        return 0


def authored_stage(template):
    """Explicit stage/depth only: do not infer a new stage from boosted HP."""
    if not isinstance(template, dict) or template.get('training_dummy'):
        return 0
    if positive(template.get('crypt_floor')):
        return positive(template['crypt_floor']) + 20
    if positive(template.get('mythic_crypt_floor')):
        return positive(template['mythic_crypt_floor']) + 115
    return max(positive(template.get(key)) for key in (
        STAGE_KEY, 'generator_level', 'v019_stage', 'recommended_level',
        'recommended_mastery', 'terrain_room_stage_v0362', 'endgame_region_mastery',
        'v106_authored_mob_stage', 'v106_authored_boss_stage',
        'astral_floor', 'mythic_astral_floor', 'giant_fortress_floor',
        'magitek_floor', 'profession_dungeon_floor', 'uoss_deep_dungeon_floor'))


def excluded(template):
    return any(template.get(key) for key in (
        'training_dummy', 'source_xp_exact', 'uoss_superboss',
        'uoss_unique_superboss_key', 'boss_companion_v1281',
        'ai_ephemeral_summon_v1160', 'v117_auto_level'))


def fixed_floors(stage, rank='normal'):
    """Continuous ramp above stage 100, monotone beyond 800 (safe integers).

    More pressure from damage than from HP: no per-party HP multiplication.
    Coefficients are initial tuning, not measured TTK for every class.
    """
    stage = positive(stage)
    pressure = stage * max(0, stage - 100)
    hp = 2 * pressure * RANK_HP.get(rank, 100) // 100
    damage = 12 * pressure * RANK_DAMAGE.get(rank, 100) // 10000
    return min(SAFE, hp), min(SAFE, damage)


def apply_fixed_floor(template, stage=None):
    if not isinstance(template, dict) or excluded(template):
        return template
    from systems.adaptive_combat import adaptive_combat_rank_v11330
    stage = max(authored_stage(template), positive(stage))
    if stage <= 100:
        return template
    hp, damage = fixed_floors(stage, adaptive_combat_rank_v11330(template))
    template[STAGE_KEY] = stage
    template[FIXED_KEY] = True
    template['max_hp'] = max(1, positive(template.get('max_hp')), hp)
    template['base_max_hp'] = template['max_hp']
    template['damage'] = max(1, positive(template.get('damage')), damage)
    return template


def live_template(world, template_id, *, captured_stage=0):
    """Current World(lazy=True) only; eager historical audits retain old math.

    All real MudServer instances (including isolated TCP PREDEPLOY) are lazy.
    Never change the static source catalogue during bootstrap/historical audit.
    """
    if not hasattr(world, 'lazy_rooms_v11702'):
        return None
    from data.mobs import MOB_TEMPLATES
    return apply_fixed_floor(MOB_TEMPLATES[template_id], captured_stage)


def risk_bonus(stage, power, legacy_multiplier):
    """Keep old lower-content penalties; taper bonus for extreme stage gaps.

    Fixed fights use the same source calculation for CONSIDER and kill rewards.
    A high label alone is not proof of actual risk for a specialized build.
    """
    stage, power = max(1, positive(stage)), max(1, positive(power))
    if stage <= power or legacy_multiplier <= 1:
        return float(legacy_multiplier)
    # Full legacy bonus through 1.5x power; smoothly approach 1x at 4x.
    taper = max(0., min(1., (4 * power - stage) / (2.5 * power)))
    return 1. + (float(legacy_multiplier) - 1.) * taper
