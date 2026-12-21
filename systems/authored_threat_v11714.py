# -*- coding: utf-8 -*-
"""Fixed authored combat pressure for live worlds, not player/party scaling.

The legacy generator caps some curves at 800. v11714 supplies a stage-based
floor; v11716 adds a final stage/rank ceiling to the actual live spawn path
so overlapping historic difficulty boosts cannot create disproportionate
HP or damage. Ordinary stages 1-100, special scripted UOSS encounters (except the eight Ethereal superbosses),
training and seasonal AUTO LVL retain their own rules; advanced dungeon
entry floors use the same envelope as deeper floors.
No player, account, DB, party or current damage output is read here.
"""
from __future__ import annotations

SAFE = 9_000_000_000_000_000_000
STAGE_KEY = 'authored_combat_stage_v11714'
FIXED_KEY = 'fixed_combat_pressure_v11714'
BALANCED_KEY = 'static_balance_stage_v11716'
RANK_HP = {'normal':100, 'elite':135, 'rare':175, 'mini':240, 'boss':400, 'world_boss':600}
RANK_DAMAGE = {'normal':100, 'elite':110, 'rare':125, 'mini':140, 'boss':155, 'world_boss':180}


def positive(value):
    try:
        return max(0, int(value or 0))
    except (ValueError, TypeError, OverflowError):
        return 0


def restored_depth_stage(template):
    """Recover uncapped authored depth for families with a legacy 800 plateau.

    Only explicit dungeon metadata is accepted. Keep legacy source tables and
    their per-floor rewards; never infer a combat stage from inflated HP.
    """
    if not isinstance(template, dict) or template.get('v117_auto_level'):
        return 0
    floor = positive(template.get('ethereal_floor_v1140'))
    if floor and template.get('ethereal_infinite_v1140') in ('void', 'holy', 'shadow'):
        return 180 + floor * 6
    floor = positive(template.get('v1100_floor') or template.get('v1100_infinite_floor'))
    start = {'krypta':180, 'wieza':420, 'chaos':650}.get(template.get('v1100_infinite'))
    if floor and start is not None:
        return start + 5 * floor
    floor = positive(template.get('v1500_echo_floor'))
    if floor:
        return 280 + 4 * floor
    floor = positive(template.get('v2100_floor'))
    if floor and (template.get('v2100_titan') or template.get('v2100_titan_stage_v11717')):
        return max(300 + 2 * floor, positive(template.get('v2100_titan_stage_v11717')))
    return 0


def authored_stage(template):
    """Explicit stage/depth only: do not infer a new stage from boosted HP."""
    if not isinstance(template, dict) or template.get('training_dummy'):
        return 0
    if positive(template.get('crypt_floor')):
        return positive(template['crypt_floor']) + 20
    if positive(template.get('mythic_crypt_floor')):
        return positive(template['mythic_crypt_floor']) + 115
    return max(restored_depth_stage(template), *(positive(template.get(key)) for key in (
        STAGE_KEY, 'generator_level', 'v019_stage', 'recommended_level',
        'recommended_mastery', 'terrain_room_stage_v0362', 'endgame_region_mastery',
        'v106_authored_mob_stage', 'v106_authored_boss_stage',
        'astral_floor', 'mythic_astral_floor', 'giant_fortress_floor',
        'magitek_floor', 'profession_dungeon_floor', 'uoss_deep_dungeon_floor')))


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


def live_balance_stage(template, captured_stage=0):
    """Use the actual combat recommendation, not the older XP-only depth.

    Normal Crypt floor 520 is stage 599 (79 + floor), even when the legacy
    reward/risk stage is 540. The explicit depth also survives generator caps.
    """
    from systems.adaptive_combat import adaptive_encounter_stage_v2325
    stage = max(authored_stage(template), positive(captured_stage),
                adaptive_encounter_stage_v2325(template))
    if positive(template.get('crypt_floor')):
        stage = max(stage, 79 + positive(template['crypt_floor']))
    if positive(template.get('mythic_crypt_floor')):
        stage = max(stage, 115 + positive(template['mythic_crypt_floor']))
    return stage


def static_ceiling(stage, rank='normal'):
    """One bounded stage budget, not an absolute HP cap or player scaling.

    At equal stage the ceiling for a boss is four times the normal HP budget;
    the world-boss ceiling is six times. The old v11714 floors remain below
    this envelope. Both curves grow quadratically up to integer safety.
    """
    square = positive(stage) ** 2
    hp = 8 * square * RANK_HP.get(rank, 100) // 100
    damage = 4 * square * RANK_DAMAGE.get(rank, 100) // 1000
    return min(SAFE, hp), min(SAFE, damage)


def ethereal_superboss(template):
    # Narrow opt-in, not every scripted UOSS encounter. Protect exact-source
    # rewards, helpers and seasonal clones even if they inherit a boss flag.
    return bool(template.get('ethereal_superboss_v1140')
                and template.get('uoss_unique_superboss_key')
                and not any(template.get(k) for k in (
                    'training_dummy', 'source_xp_exact', 'boss_companion_v1281',
                    'ai_ephemeral_summon_v1160', 'v117_auto_level')))


def ethereal_superboss_ceiling(stage):
    hp, damage = static_ceiling(stage, 'world_boss')
    # A party superboss can take twice a world boss's HP budget, but has
    # only 25% extra raw damage. A six-person team is not required by code.
    return min(SAFE, hp * 2), min(SAFE, damage * 5 // 4)


def is_fixed_encounter(template):
    return bool((template.get(FIXED_KEY) or template.get(BALANCED_KEY))
                and (not excluded(template) or ethereal_superboss(template)))


def periodic_heal_amount(template, percent):
    """Fixed fights retain healing mechanics but not a healing wall."""
    hp = max(1, positive(template.get('max_hp')))
    if not is_fixed_encounter(template):
        return max(1, int(round(hp * (percent / 100.0))))
    cap = min(percent, 2 if percent == 4 else 3)
    return max(1, (hp * cap + 50) // 100)


def fixed_lifesteal_amount(template, damage, percent):
    """Fixed encounters heal from HP actually lost, not overkill damage."""
    damage = positive(damage)
    if not damage:
        return 0
    hp = max(1, positive(template.get('max_hp')))
    return min(max(1, int(round(damage * percent))), max(1, hp * 4 // 100))


def _sync_healing_text(template):
    mechanic = template.get('boss_mechanic')
    if mechanic == 'necro_regen':
        template['boss_mechanic_text'] = 'Co czwarty kontratak: Nekroregeneracja odnawia 3 procent maksymalnego HP bossa.'
    elif mechanic in ('void_regen', 'astral_regen'):
        template['boss_mechanic_text'] = 'Co czwarty kontratak regeneruje 3 procent maksymalnego HP bossa; co trzeci wzmacnia magię.'
    if template.get('elite_affix') == 'regenerating':
        template['elite_affix_text'] = 'Regenerujący: co trzecią odpowiedź odnawia 2 procent maksymalnego HP.'
    elif template.get('elite_affix') == 'vampiric':
        template['elite_affix_text'] = 'Wampiryczny: odnawia 25 procent faktycznie odebranego HP, do 4 procent własnego maksymalnego HP na trafienie.' 


def apply_live_balance(template, captured_stage=0):
    """Final live spawn/respawn envelope, applied once after legacy refresh.

    Preserve within-budget authored identity/affixes and all reward/identity fields.
    The separate balance-stage marker must NOT change the v11714 reward stage
    or grant a new stat-XP adjustment to early Crypt encounters.
    """
    if not isinstance(template, dict):
        return template
    if ethereal_superboss(template):
        stage = live_balance_stage(template, captured_stage)
        if stage > 0:
            hi_hp, hi_damage = ethereal_superboss_ceiling(stage)
            template['max_hp'] = template['base_max_hp'] = min(hi_hp, max(1, positive(template.get('max_hp'))))
            template['damage'] = min(hi_damage, max(1, positive(template.get('damage'))))
            # No FIXED_KEY: preserve the pre-existing unique boss reward path.
            template[BALANCED_KEY] = stage
        return template
    if excluded(template):
        return template
    from systems.adaptive_combat import adaptive_combat_rank_v11330, adaptive_dungeon_floor_v2325
    stage = live_balance_stage(template, captured_stage)
    # Advanced dungeon starts (Crypt stage 80, Astral stage 100, etc.)
    # use the envelope earlier than normal hunting grounds, avoiding a
    # sudden HP drop just after the entry floors. Ordinary 1-100 stays old.
    if stage <= 100 and not (stage >= 80 and adaptive_dungeon_floor_v2325(template)):
        return template
    apply_fixed_floor(template, captured_stage)
    rank = adaptive_combat_rank_v11330(template)
    low_hp, low_damage = fixed_floors(stage, rank)
    high_hp, high_damage = static_ceiling(stage, rank)
    hp = min(high_hp, max(1, low_hp, positive(template.get('max_hp'))))
    damage = min(high_damage, max(1, low_damage, positive(template.get('damage'))))
    template['max_hp'] = template['base_max_hp'] = hp
    template['damage'] = damage
    template[BALANCED_KEY] = stage
    _sync_healing_text(template)
    return template


def live_template(world, template_id, *, captured_stage=0):
    """Current World(lazy=True) only; eager historical audits retain old math.

    All real MudServer instances (including isolated TCP PREDEPLOY) are lazy.
    Never change the static source catalogue during bootstrap/historical audit.
    """
    if not hasattr(world, 'lazy_rooms_v11702'):
        return None
    from data.mobs import MOB_TEMPLATES
    return apply_live_balance(MOB_TEMPLATES[template_id], captured_stage)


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
