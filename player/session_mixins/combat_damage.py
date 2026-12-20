# -*- coding: utf-8 -*-
"""Damage and combat-consider calculations.

v0.47.0: explicit combat architecture; no compatibility-global injection.
"""
import math
import random
from core.perf_diagnostics_v11320 import equipment_read_snapshot
import sqlite3
import sys

from core.progression_600 import CHARACTER_MAX_LEVEL
from core.player_math import (
    character_attribute_power,
    character_offensive_build_multiplier,
)
from systems.equipment_crafting import class_equipment_base_stat_pair
from systems.v106_combat_encounter_level import effective_encounter_level_v106
from systems.adaptive_combat import (
    adaptive_combat_rank_v11330,
    adaptive_reward_multiplier_v11330,
    adaptive_target_incoming_fraction_v11330,
    adaptive_target_max_hp_v11330,
    adaptive_beginner_incoming_target_v2005,
    adaptive_encounter_stage_v2325,
    authored_stage_combat_level_v11651,
    authored_party_damage_target_hp_v11652,
)
from systems.elite_variants import elite_average_enemy_multiplier_v11338
from systems.elemental_combat import elemental_expected_incoming_multiplier_v11339
from systems.party_synergies import party_synergy_damage_multiplier_v11338
from data.mobs import MOB_TEMPLATES
from data.rooms import ROOMS  # v2.00.7: CONSIDER region stage (SB-30B15AD1)

MEC_COMBAT_MASTERY_DAMAGE_MULTIPLIER_V1124 = 1.20

class SessionCombatDamageMixin:
    def adaptive_party_members_v11330(self, mob=None):
                room_id = (
                    getattr(mob, "room_id", None)
                    or (self.character.room_id if self.character else None)
                )
                members = self.server.party_sessions(
                    self.account_id, same_room=room_id
                )
                members = [
                    member for member in members
                    if member and not member.closed and member.character
                    and member.current_hp > 0
                ]
                return members or [self]

    def adaptive_member_dps_v11330(self, member):
                try:
                    try:
                        raw_hit = member.consider_player_expected_hit()
                    except OverflowError:
                        # Never substitute 1 DPS for a player with huge stats.
                        raw_hit = max(member.physical_power(), member.spell_power())
                    hits = max(1, int(member.basic_attack_hit_count_v11196()))
                    interval = max(0.35, float(member.player_action_interval_v11154()))
                    if isinstance(raw_hit, int) and raw_hit.bit_length() > 950:
                        from core.large_number_math import rounded_product, decimal_value
                        return max(1, rounded_product(raw_hit, hits, 1.30,
                                   decimal_value(1) / decimal_value(interval)))
                    per_action = max(1.0, float(raw_hit))
                    return max(1.0, per_action * hits * 1.30 / interval)
                except Exception:
                    return 1.0

    def adaptive_member_mercenary_dps_v1261(self, member):
                """Projected DPS of active hires, using the same five-second owner action
                model as real mercenary combat. Never consumes a turn or writes to DB.
                """
                owner = getattr(member, "character", None)
                server = getattr(member, "server", None)
                db = getattr(server, "db", None)
                if owner is None or db is None or not callable(getattr(db, "mercenary_contracts", None)):
                    return 0.0
                from systems.mercenary_taverns import (
                    COOLDOWN, MERCENARIES, mercenary_owner_real_action_power_v1231,
                )
                from systems.mercenary_growth_v1220 import mercenary_attack_multiplier, mercenary_tactic
                import time
                now_mono = time.monotonic()
                cache = getattr(member, "_adaptive_mercenary_dps_cache_v1261", None)
                if cache and now_mono - cache[0] < 0.8:
                    return cache[1]
                contracts = db.mercenary_contracts(member.account_id)
                now = time.time()
                # The player action estimator includes real equipped damage, hit
                # series and haste. The hire executes independently every COOLDOWN.
                try:
                    try:
                        hit = member.consider_player_expected_hit()
                    except OverflowError:
                        hit = max(member.physical_power(), member.spell_power())
                    baseline = max(1, hit, member.physical_power(), member.spell_power())
                    action_power = mercenary_owner_real_action_power_v1231(member, baseline)
                except (AttributeError, TypeError, ValueError, OverflowError):
                    return 0.0
                owner_level = max(1, int(getattr(owner, "character_level", 1) or 1))
                projected = 0.0
                for row in contracts:
                    role = str(row["role"])
                    spec = MERCENARIES.get(role)
                    if not spec:
                        continue
                    expires = float(row["expires_at"] or 0)
                    if expires > 0 and expires <= now:
                        continue
                    tactic = "automatyczna"
                    if callable(getattr(db, "mercenary_progress_v1220", None)):
                        progress = db.mercenary_progress_v1220(member.account_id, role)
                        tactic = mercenary_tactic(progress["specialization"])
                    # Support roles heal/guard on some turns. Never count those
                    # as simultaneous extra attacks when estimating encounter HP.
                    availability = 0.78 if role in ("kaplan", "paladyn", "druid", "straznik") else 1.0
                    multiplier = mercenary_attack_multiplier(owner_level, tactic)
                    if isinstance(action_power, int) and action_power.bit_length() > 950:
                        from core.large_number_math import rounded_product, decimal_value
                        contribution = rounded_product(action_power,
                            decimal_value(1) / decimal_value(COOLDOWN),
                            max(1.0, float(spec["power"])), multiplier, availability)
                        if not isinstance(projected, int):
                            projected = int(projected)
                        projected += contribution
                    else:
                        projected += (action_power / COOLDOWN) * max(1.0, float(spec["power"])) * multiplier * availability
                projected = max(0.0, projected)
                member._adaptive_mercenary_dps_cache_v1261 = (now_mono, projected)
                return projected

    def adaptive_party_dps_v1261(self, members):
                """Scale enemies only to actual player characters in the room.

                Mercenaries are helpers, not additional player slots or a reason
                to inflate monsters' HP, damage or adaptive reward multiplier.
                Keep the hired allies' combat power unchanged; avoid querying
                mercenary contracts at all on this hot combat-scaling path.
                """
                return sum(self.adaptive_member_dps_v11330(member) for member in members)

    def adaptive_mob_has_active_fighters_v1261(self, mob):
                """No downscaling while ANY player is still fighting this mob."""
                for session in getattr(self.server, "sessions", ()):
                    if (getattr(session, "combat_mob_key", None) == mob.key
                            and not getattr(session, "closed", False)
                            and getattr(session, "current_hp", 0) > 0
                            and getattr(getattr(session, "character", None), "room_id", None) == mob.room_id):
                        return True
                return False


    def apply_adaptive_mob_scale_v11330(self, mob):
                if not mob or not mob.alive or not self.character:
                    return None
                template = MOB_TEMPLATES.get(mob.template_id, {})
                if not isinstance(template, dict) or template.get("training_dummy"):
                    return None
                # Legacy Adaptive Combat remains OFF for enemy damage and
                # reward scaling. A separate authored-stage HP floor protects
                # underlevelled hunting grounds across the entire world.
                from systems.adaptive_switch_v102006 import enabled, reset_mob
                if not enabled():
                    from systems.authored_threat_v11714 import is_fixed_encounter
                    if is_fixed_encounter(template):
                        # The new fixed encounter must not change HP when a
                        # stronger player/party enters or a skill is learned.
                        if getattr(mob, 'adaptive_max_hp_v11330', 0):
                            reset_mob(mob, template)
                        return None
                    from systems.adaptive_combat import authored_stage_challenge_multiplier_v11650
                    import time as _time_v11650
                    members = self.adaptive_party_members_v11330(mob)
                    party_level = max(
                        max(1, int(getattr(member.character, 'character_level', 1) or 1))
                        for member in members
                    )
                    room_v11650 = ROOMS.get(str(getattr(mob, 'room_id', '')), {})
                    # Most equal-level hunts take the extremely cheap legacy
                    # path, without querying companion/contract tables.
                    _stage_v11656 = authored_stage_combat_level_v11651(template, room_v11650)
                    if (_stage_v11656 < party_level - 15
                            and _stage_v11656 < max(25, party_level // 3)):
                        if not self.adaptive_mob_has_active_fighters_v1261(mob):
                            reset_mob(mob, template)
                        return None
                    # The party composition changes far less often than its
                    # combat rounds. Cache helper counts briefly, per owner.
                    mercenaries = companions = 0
                    # v116.65: no retired hired NPCs or player summons may
                    # inflate live mob HP; UOSS helpers are boss-only logic.
                    _no_helpers_v11665 = bool(getattr(self.server.db,
                                           '_retired_player_minions_v11665', False))
                    for member in (() if _no_helpers_v11665 else members):
                        cached = getattr(member, '_world_helpers_count_v11650', None)
                        now = _time_v11650.monotonic()
                        if cached is not None and now - cached[0] < 5.0:
                            hires, pets = cached[1], cached[2]
                        else:
                            db = getattr(getattr(member, 'server', None), 'db', None)
                            hires = pets = 0
                            contracts = getattr(db, 'mercenary_contracts', None)
                            if callable(contracts):
                                for row in contracts(member.account_id):
                                    expiration = float(row['expires_at'] or 0)
                                    if expiration <= 0 or expiration > _time_v11650.time():
                                        hires += 1
                            conn = getattr(db, 'conn', None)
                            if conn is not None:
                                try:
                                    pets = int(conn.execute(
                                        'SELECT COUNT(*) FROM summons_v1700 '
                                        'WHERE account_id=? AND active=1 AND hp>0',
                                        (member.account_id,)).fetchone()[0])
                                except sqlite3.OperationalError:
                                    pets = 0  # Fresh character without summon schema
                            member._world_helpers_count_v11650 = (now, hires, pets)
                        mercenaries += hires
                        companions += pets
                    multiplier = authored_stage_challenge_multiplier_v11650(
                        template, party_level,
                        room_v11650, len(members), mercenaries, companions)
                    base_max = max(1, int(template.get('max_hp', 1) or 1))
                    stage_target = max(base_max, int(round(base_max * multiplier)))
                    # No additional SQLite work here. Use actual player action
                    # estimates (cached briefly), then a bounded helper share.
                    # Do not multiply the stage and output-based HP targets.
                    party_key = tuple(sorted((
                        str(getattr(member, 'account_id', '')),
                        int(getattr(member.character, 'character_level', 1) or 1),
                    ) for member in members))
                    now_dps = _time_v11650.monotonic()
                    cached_dps = getattr(self, '_world_party_dps_v11652', None)
                    if (cached_dps and cached_dps[0] == party_key
                            and now_dps - cached_dps[1] < 5.0):
                        party_dps = cached_dps[2]
                    else:
                        estimate = getattr(self, 'adaptive_party_dps_v1261', None)
                        try:
                            party_dps = estimate(members) if callable(estimate) else 0
                        except (ArithmeticError, AttributeError, TypeError, ValueError):
                            party_dps = 0
                        self._world_party_dps_v11652 = (party_key, now_dps, party_dps)
                    from systems.encounter_burst_v11656 import party_skill_burst_v11656
                    skill_burst = party_skill_burst_v11656(members, now=now_dps)
                    # v116.57: full-powered mercenaries hit BEFORE the owner's
                    # first automatic attack. The old 25% headcount estimate
                    # missed their real owner-derived damage by orders of
                    # magnitude. Take one cached, read-only five-second volley
                    # per owner, not a SQL scan every attack/skill.
                    helper_opening = 0
                    if mercenaries:
                        for member in members:
                            helper_cache = getattr(member, '_world_mercenary_opening_v11657', None)
                            if helper_cache and now_dps - helper_cache[0] < 8.0:
                                contribution = helper_cache[1]
                            else:
                                estimator = getattr(member, 'adaptive_member_mercenary_dps_v1261', None)
                                contribution = 0
                                if callable(estimator):
                                    try:
                                        contribution = max(0, int(estimator(member) * 5))
                                    except (ArithmeticError, AttributeError, KeyError,
                                            TypeError, ValueError):
                                        contribution = 0
                                member._world_mercenary_opening_v11657 = (
                                    now_dps, contribution)
                            helper_opening += contribution
                    damage_target = authored_party_damage_target_hp_v11652(
                        template, base_max, party_level, party_dps,
                        room_v11650, len(members), mercenaries, companions,
                        skill_burst=skill_burst,
                        helper_opening_burst=helper_opening)
                    target_max = max(stage_target, damage_target)
                    if target_max <= base_max:
                        if not self.adaptive_mob_has_active_fighters_v1261(mob):
                            reset_mob(mob, template)
                        return None
                    old_max = max(base_max,
                        int(getattr(mob, 'adaptive_max_hp_v11330', 0) or base_max))
                    if target_max > old_max:
                        # Damage previously dealt remains real; don't heal it.
                        mob.hp = min(target_max, max(1, int(mob.hp)) + target_max - old_max)
                        old_max = target_max
                    elif target_max < old_max and not self.adaptive_mob_has_active_fighters_v1261(mob):
                        old_hp = min(old_max, max(0, int(mob.hp)))
                        mob.hp = max(1, min(target_max,
                            (target_max * old_hp + old_max - 1) // old_max))
                        old_max = target_max
                    mob.adaptive_max_hp_v11330 = old_max
                    mob.adaptive_hp_multiplier_v11330 = round(old_max / base_max, 4)
                    mob.adaptive_reward_multiplier_v11330 = 1.0
                    mob.adaptive_party_size_v11330 = len(members)
                    mob.adaptive_party_dps_v11330 = 0.0
                    mob.adaptive_rank_v11330 = adaptive_combat_rank_v11330(template)
                    return {'max_hp':old_max, 'base_max_hp':base_max,
                            'party_size':len(members), 'hp_multiplier':mob.adaptive_hp_multiplier_v11330,
                            'reward_multiplier':1.0, 'rank':mob.adaptive_rank_v11330}

                members = self.adaptive_party_members_v11330(mob)
                from systems.v106_raid_combat_dps import (
                    is_v106_raid_boss, raid_party_dps_cached_v106,
                )
                # One estimator per encounter. Previously the expensive legacy
                # estimator ran for *every* party member before its answer was
                # discarded for an Astral raid, every combat round.
                if is_v106_raid_boss(mob, template, ROOMS.get(str(getattr(mob, "room_id", "")), {})):
                    party_dps = raid_party_dps_cached_v106(mob, members, template)
                else:
                    party_dps = self.adaptive_party_dps_v1261(members)
                base_max = max(1, int(template.get("max_hp", 1) or 1))
                party_level = max(
                    effective_encounter_level_v106(member.character, mob,
                        MOB_TEMPLATES.get(mob.template_id, {}),
                        ROOMS.get(str(getattr(mob, "room_id", "")), {}))
                    for member in members
                )
                target_max = adaptive_target_max_hp_v11330(
                    base_max, party_dps, template, party_level=party_level,
                    room=globals().get("ROOMS", {}).get(str(getattr(mob, "room_id", "")), {}),
                )
                old_max = max(
                    base_max,
                    int(getattr(mob, "adaptive_max_hp_v11330", 0) or base_max),
                )

                # Active combat may only expand to accommodate additional
                # teammates. An abandoned encounter must not keep the maximum HP
                # left behind by an entirely different (stronger) party.
                active_fighters = self.adaptive_mob_has_active_fighters_v1261(mob)
                if target_max > old_max:
                    damage_already_done = max(0, old_max - max(0, int(mob.hp)))
                    mob.hp = max(1, target_max - damage_already_done)
                    old_max = target_max
                elif target_max < old_max and not active_fighters:
                    # Preserve health *fraction* to prevent healing exploits and
                    # keep any real battle damage when a new player takes over.
                    # Exact integer arithmetic avoids float overflow and
                    # preserves the fraction even for enormous mob HP.
                    remaining_hp = min(old_max, max(0, int(mob.hp)))
                    mob.hp = max(1, min(target_max,
                        (target_max * remaining_hp + old_max - 1) // old_max))
                    old_max = target_max

                mob.adaptive_max_hp_v11330 = old_max
                # Diagnostic floats are bounded by IEEE-754, but the actual
                # HP stays an unrestricted Python integer.
                try:
                    mob.adaptive_hp_multiplier_v11330 = round(old_max / base_max, 6)
                except OverflowError:
                    mob.adaptive_hp_multiplier_v11330 = sys.float_info.max
                mob.adaptive_party_size_v11330 = len(members)
                try:
                    mob.adaptive_party_dps_v11330 = round(float(party_dps), 3)
                except OverflowError:
                    mob.adaptive_party_dps_v11330 = sys.float_info.max
                mob.adaptive_rank_v11330 = adaptive_combat_rank_v11330(template)
                mob.adaptive_reward_multiplier_v11330 = (
                    adaptive_reward_multiplier_v11330(base_max, old_max)
                )
                return {
                    "max_hp": old_max,
                    "base_max_hp": base_max,
                    "party_size": len(members),
                    "party_dps": party_dps,
                    "hp_multiplier": mob.adaptive_hp_multiplier_v11330,
                    "reward_multiplier": mob.adaptive_reward_multiplier_v11330,
                    "rank": mob.adaptive_rank_v11330,
                }

    def adaptive_enemy_damage_multiplier_v11330(self, mob, template=None):
                if not mob or not self.character:
                    return 1.0
                from systems.adaptive_switch_v102006 import enabled
                if not enabled():
                    return 1.0
                template = template or MOB_TEMPLATES.get(mob.template_id, {})
                if not isinstance(template, dict) or template.get("training_dummy"):
                    return 1.0

                party_size = max(
                    1, int(getattr(mob, "adaptive_party_size_v11330", 1) or 1)
                )
                desired = max(
                    1.0,
                    float(self.max_hp())
                    * adaptive_target_incoming_fraction_v11330(
                        template, party_size,
                        player_level=effective_encounter_level_v106(self.character, mob, template,
                            ROOMS.get(str(getattr(mob, "room_id", "")), {})),
                        room=globals().get("ROOMS", {}).get(str(getattr(mob, "room_id", "")), {}),
                    ),
                )
                base_raw = max(1, int(template.get("damage", 1) or 1))
                base_expected = max(
                    1.0, float(self.consider_enemy_expected_hit(template))
                )
                desired = adaptive_beginner_incoming_target_v2005(
                    template,
                    effective_encounter_level_v106(self.character, mob, template,
                            ROOMS.get(str(getattr(mob, "room_id", "")), {})),
                    base_expected,
                    desired,
                    room=ROOMS.get(str(getattr(mob, "room_id", "")), {}),
                )
                if base_expected >= desired:
                    return 1.0

                # Defense is nonlinear because flat mitigation is capped relative
                # to raw damage. Search the raw hit that produces the intended
                # post-defense pressure for THIS target instead of guessing.
                low = float(base_raw)
                high = max(low * 2.0, 2.0)
                probe = dict(template)
                for _ in range(24):
                    probe["damage"] = max(1, int(round(high)))
                    if self.consider_enemy_expected_hit(probe) >= desired:
                        break
                    high *= 2.0
                for _ in range(18):
                    mid = (low + high) / 2.0
                    probe["damage"] = max(1, int(round(mid)))
                    if self.consider_enemy_expected_hit(probe) < desired:
                        low = mid
                    else:
                        high = mid
                return max(1.0, min(1_000_000_000.0, high / float(base_raw)))




    @equipment_read_snapshot
    def player_damage(self):
                c = self.character

                if c.class_type == "physical":
                    build_power, build_stat, _channel = self.basic_attack_build_v11196()
                    base_damage = c.soul_power() + build_power + random.randint(-3, 4)
                    build_multiplier = character_offensive_build_multiplier(build_stat)
                    return max(
                        1,
                        int(
                            round(
                                base_damage
                                * build_multiplier
                                * c.class_physical_damage_multiplier()
                                * c.racial_physical_damage_multiplier()
                                * c.racial_all_damage_multiplier()
                                * self.total_set_damage_multiplier()
                                * self.equipment_damage_multiplier("physical")
                                * party_synergy_damage_multiplier_v11338(self, "physical")
                                * self.basic_attack_inherent_multiplier_v1124()
                            )
                        )
                    )

                # v0.30.17: magiczny autoatak Bronią Duszy skaluje się z Inteligencją,
                # nie z Siłą. Soul Power jest rdzeniem broni, spell_power wkładem INT.
                if self.current_mana >= 4:
                    self.current_mana -= 4
                    build_power, build_stat, _channel = self.basic_attack_build_v11196()
                    base_damage = (
                        c.soul_power()
                        + build_power
                        + random.randint(-3, 4)
                    )
                    build_multiplier = character_offensive_build_multiplier(build_stat)
                    return max(
                        1,
                        int(
                            round(
                                base_damage
                                * build_multiplier
                                * c.class_magic_damage_multiplier()
                                * c.racial_magic_damage_multiplier()
                                * c.racial_all_damage_multiplier()
                                * self.total_set_damage_multiplier()
                                * self.equipment_damage_multiplier("magic")
                                * party_synergy_damage_multiplier_v11338(self, "magic")
                            )
                        )
                    )

                # Bez Many klasa magiczna nadal może uderzyć Bronią Duszy.
                # v0.8.65: taki słabszy atak uruchamia Skupienie Broni Duszy i
                # odzyskuje niewielką część Many. Zapobiega to wielominutowemu
                # utknięciu magicznych klas na słabym autoataku w długich walkach,
                # ale nie daje darmowej regeneracji dopóki Mana nie jest wyczerpana.
                build_power, build_stat, _channel = self.basic_attack_build_v11196()
                base_damage = (
                    c.soul_power()
                    + build_power // 2
                    + random.randint(-2, 2)
                )
                build_multiplier = character_offensive_build_multiplier(build_stat)
                max_mana = self.max_mana()
                mana_focus = min(40, max(4, int(round(max_mana * 0.05))))
                self.current_mana = min(max_mana, self.current_mana + mana_focus)
                self._last_mana_focus_gain = mana_focus
                return max(
                        1,
                        int(
                            round(
                                base_damage
                                * build_multiplier
                                * c.class_magic_damage_multiplier()
                                * c.racial_magic_damage_multiplier()
                                * c.racial_all_damage_multiplier()
                                * self.total_set_damage_multiplier()
                                * party_synergy_damage_multiplier_v11338(self, "magic")
                            )
                        )
                    )

    @equipment_read_snapshot
    def consider_player_expected_hit(self):
                c = self.character
                build_power, build_stat, _channel = self.basic_attack_build_v11196()
                build_multiplier = character_offensive_build_multiplier(build_stat)

                if c.class_type == "physical":
                    base_damage = (
                        c.soul_power()
                        + build_power
                        + 0.5
                    )
                    value = (
                        base_damage
                        * build_multiplier
                        * c.class_physical_damage_multiplier()
                        * c.racial_physical_damage_multiplier()
                        * c.racial_all_damage_multiplier()
                        * self.total_set_damage_multiplier()
                        * self.equipment_damage_multiplier("physical")
                        * party_synergy_damage_multiplier_v11338(self, "physical")
                        * self.basic_attack_inherent_multiplier_v1124()
                    )
                elif self.current_mana >= 4:
                    base_damage = (
                        c.soul_power()
                        + build_power
                        + 0.5
                    )
                    value = (
                        base_damage
                        * build_multiplier
                        * c.class_magic_damage_multiplier()
                        * c.racial_magic_damage_multiplier()
                        * c.racial_all_damage_multiplier()
                        * self.total_set_damage_multiplier()
                        * self.equipment_damage_multiplier("magic")
                        * party_synergy_damage_multiplier_v11338(self, "magic")
                    )
                else:
                    base_damage = (
                        c.soul_power()
                        + build_power / 2.0
                    )
                    value = (
                        base_damage
                        * build_multiplier
                        * c.class_magic_damage_multiplier()
                        * c.racial_magic_damage_multiplier()
                        * c.racial_all_damage_multiplier()
                        * self.total_set_damage_multiplier()
                        * self.equipment_damage_multiplier("magic")
                        * party_synergy_damage_multiplier_v11338(self, "magic")
                    )

                # Średnia wartość uwzględnia prawdopodobieństwo krytyka,
                # ale nie zużywa many i nie wykonuje żadnego rzutu RNG.
                crit_factor = (
                    1.0
                    + self.critical_chance()
                    * (self.critical_multiplier() - 1.0)
                )
                return max(1.0, float(value) * crit_factor)


    def consider_adaptive_preview_v11331(self, mob, template):
                """Preview encounter-local Adaptive Combat without starting or mutating combat."""
                from systems.adaptive_switch_v102006 import enabled
                adaptive_active = enabled()
                members = self.adaptive_party_members_v11330(mob)
                party_size = max(1, len(members))
                party_dps = self.adaptive_party_dps_v1261(members) if adaptive_active else 0.0
                if adaptive_active:
                    from systems.v106_raid_combat_dps import (
                        is_v106_raid_boss, raid_party_dps_cached_v106,
                    )
                    if is_v106_raid_boss(mob, template, ROOMS.get(str(getattr(mob, "room_id", "")), {})):
                        party_dps = raid_party_dps_cached_v106(mob, members, template)

                base_max_hp = max(1, int(template.get("max_hp", 1) or 1))
                party_level = max(
                    effective_encounter_level_v106(member.character, mob,
                        MOB_TEMPLATES.get(mob.template_id, {}),
                        ROOMS.get(str(getattr(mob, "room_id", "")), {}))
                    for member in members
                )
                projected_max_hp = (adaptive_target_max_hp_v11330(
                    base_max_hp, party_dps, template, party_level=party_level,
                    room=globals().get("ROOMS", {}).get(str(getattr(mob, "room_id", "")), {}),
                ) if adaptive_active else base_max_hp)
                active_max_hp = max(
                    0, int(getattr(mob, "adaptive_max_hp_v11330", 0) or 0)
                ) if adaptive_active else 0
                effective_max_hp = max(
                    base_max_hp, projected_max_hp, active_max_hp
                )

                # If the encounter is already scaled, preserve the real current HP.
                # Otherwise preview the same missing-HP amount against projected max
                # without mutating the mob or engaging it.
                live_hp = max(0, int(getattr(mob, "hp", base_max_hp) or 0))
                if active_max_hp > 0:
                    effective_current_hp = min(effective_max_hp, live_hp)
                else:
                    missing_hp = max(0, base_max_hp - min(base_max_hp, live_hp))
                    effective_current_hp = max(0, effective_max_hp - missing_hp)

                world_tier = self.v0210_world_tier_multipliers()
                player_hit = (
                    self.consider_player_expected_hit()
                    / max(1.0, float(world_tier["effective_hp"]))
                )
                player_hits = max(1, int(self.basic_attack_hit_count_v11196()))
                player_action = max(1.0, player_hit * player_hits)

                party_action = 0.0
                for member in members:
                    try:
                        member_tier = member.v0210_world_tier_multipliers()
                        member_hit = (
                            member.consider_player_expected_hit()
                            / max(1.0, float(member_tier["effective_hp"]))
                        )
                        member_hits = max(
                            1, int(member.basic_attack_hit_count_v11196())
                        )
                        party_action += max(1.0, member_hit * member_hits)
                    except Exception:
                        party_action += 1.0
                party_action = max(1.0, party_action)

                base_enemy_hit = self.consider_enemy_expected_hit(template)
                if adaptive_active:
                    adaptive_floor = max(
                        1.0,
                        float(self.max_hp())
                        * adaptive_target_incoming_fraction_v11330(
                            template, party_size,
                            player_level=effective_encounter_level_v106(self.character, mob, template,
                            ROOMS.get(str(getattr(mob, "room_id", "")), {})),
                            room=globals().get("ROOMS", {}).get(str(getattr(mob, "room_id", "")), {}),
                        ),
                    )
                    adaptive_floor = adaptive_beginner_incoming_target_v2005(
                        template,
                        effective_encounter_level_v106(self.character, mob, template,
                            ROOMS.get(str(getattr(mob, "room_id", "")), {})),
                        base_enemy_hit,
                        adaptive_floor,
                        room=ROOMS.get(str(getattr(mob, "room_id", "")), {}),
                    )
                else:
                    adaptive_floor = base_enemy_hit
                enemy_hit = (
                    max(base_enemy_hit, adaptive_floor)
                    * self.v0210_enemy_damage_multiplier()
                    * elite_average_enemy_multiplier_v11338(template)
                )

                return {
                    "base_max_hp": base_max_hp,
                    "max_hp": effective_max_hp,
                    "current_hp": effective_current_hp,
                    "hp_multiplier": effective_max_hp / float(base_max_hp),
                    "reward_multiplier": (adaptive_reward_multiplier_v11330(
                        base_max_hp, effective_max_hp
                    ) if adaptive_active else 1.0),
                    "rank": adaptive_combat_rank_v11330(template),
                    "party_size": party_size,
                    "party_dps": max(1.0, float(party_dps)),
                    "player_hit": max(1.0, float(player_hit)),
                    "player_hits": player_hits,
                    "player_action": player_action,
                    "party_action": party_action,
                    "enemy_hit": max(1.0, float(enemy_hit)),
                    "already_scaled": active_max_hp > 0,
                }


    async def consider_mob(self, query):
                self.server.world.refresh()
                mobs = self.server.world.room_mobs(
                    self.character.room_id
                )

                if not mobs:
                    await self.send(
                        "Nie ma tutaj przeciwnika do oceny."
                    )
                    return

                raw = str(query or "").strip()
                if not raw:
                    if len(mobs) == 1:
                        mob = mobs[0]
                    else:
                        await self.send(
                            "Użycie: consider <mob>. "
                            "Przeciwnicy tutaj: "
                            + ", ".join(
                                MOB_TEMPLATES[m.template_id]["name"]
                                for m in mobs
                            )
                            + "."
                        )
                        return
                else:
                    # v0.8.44: CON używa dokładnie tego samego uniwersalnego
                    # resolvera żywych/zabijalnych mobów co k <mob>. Dzięki temu
                    # działają fragmenty nazw, brak polskich znaków i numer wystąpienia.
                    mob = self.server.world.find_mob(
                        self.character.room_id,
                        raw,
                    )
                    if not mob:
                        npc = self.protected_friendly_npc(raw)
                        if npc:
                            await self.send(
                                f"{npc['name']} jest pokojowym i chronionym NPC-em. "
                                "Komenda con działa tylko na przeciwników, których da się zabić."
                            )
                        else:
                            await self.send(
                                "Nie widzę tutaj takiego żywego przeciwnika do oceny. "
                                "Użyj con <mob>, np. con goblin albo con 2 goblin."
                            )
                        return

                template = MOB_TEMPLATES[mob.template_id]
                rating = self.consider_rating(mob, template)
                damage_type = (
                    "magiczne"
                    if template.get("damage_type") == "magic"
                    else "fizyczne"
                )

                await self.send(
                    f"CONSIDER: {template['name']}."
                )
                await self.send(
                    f"Ocena zagrożenia: {rating['label']}."
                )
                await self.send(
                    f"Poziom postaci: {max(1, int(getattr(self.character, "character_level", 1) or 1))}. "
                    f"Orientacyjna siła bojowa: {self.character_progression_power()}. "
                    "Ocena zagrożenia wynika z prognozy tego starcia, "
                    "a nie z samej liczby siły bojowej."
                )
                _danger_stage = adaptive_encounter_stage_v2325(
                    template, ROOMS.get(str(self.character.room_id), {})
                )
                _hero_level = max(1, int(getattr(self.character, "character_level", 1) or 1))
                if _danger_stage >= _hero_level + 12:
                    await self.send(
                        f"UWAGA: przeciwnik ma zalecany etap {_danger_stage}, "
                        f"a twój Level postaci to {_hero_level}. "
                        "Walka będzie znacznie trudniejsza; nie ma blokady poziomu."
                    )
                # v2.00.6: screen-reader-friendly location vs actual mob tier.
                _room_region = ROOMS.get(str(self.character.room_id), {})
                _region_stage = _room_region.get("region_stage_v2006")
                if _region_stage is not None:
                    await self.send(
                        f"Teren: {_room_region.get('zone', 'Świat')}; "
                        f"etap lokacji {_region_stage}, "
                        f"etap przeciwnika {int(template.get('generator_level', 1) or 1)}. "
                        "Dalsze obozy, ruiny i wymiary mogą być trudniejsze."
                    )
                adaptive = rating["adaptive"]
                from systems.adaptive_switch_v102006 import enabled
                adaptive_state = (
                    "SKALOWANIE WYLACZONE GLOBALNIE"
                    if not enabled() else
                    "aktualna skala aktywnego starcia"
                    if adaptive["already_scaled"]
                    else "prognoza przed rozpoczęciem walki"
                )
                from systems.authored_threat_v11714 import is_fixed_encounter
                policy_label = "Stałe parametry etapu (bez skalowania do graczy)" if is_fixed_encounter(template) and not enabled() else f"Adaptive Combat, {adaptive_state}"
                await self.send(
                    f"{policy_label}: HP "
                    f"{adaptive['current_hp']} z {adaptive['max_hp']}; "
                    f"bazowe max HP {adaptive['base_max_hp']}; "
                    f"mnożnik HP x{adaptive['hp_multiplier']:.2f}; "
                    f"ranga {adaptive['rank']}; lokalna drużyna {adaptive['party_size']}."
                )
                await self.send(
                    f"Bazowy atak szablonu: {template['damage']}. "
                    f"Typ obrażeń: {damage_type}. "
                    f"Szacowane obrażenia odpowiedzi: około "
                    f"{rating['enemy_hit']}."
                )
                await self.send(
                    f"Twój zwykły hit: około {rating['player_hit']}; "
                    f"zwykła akcja: około {rating['player_action']} "
                    f"przy {rating['player_hits']} trafieniach. "
                    f"Łączna zwykła akcja lokalnej drużyny: około "
                    f"{rating['party_action']}."
                )
                action_owner = (
                    "pełnych akcji lokalnej drużyny"
                    if adaptive["party_size"] > 1
                    else "twoich pełnych normalnych akcji"
                )
                await self.send(
                    f"Orientacyjnie: około {rating['turns_to_kill']} {action_owner} "
                    f"do pokonania przeciwnika i około {rating['turns_to_die']} "
                    f"jego skutecznych odpowiedzi do pokonania ciebie przy obecnym HP."
                )
                await self.send(
                    f"Prognozowana rekompensata Adaptive Combat do EXP i waluty: "
                    f"x{adaptive['reward_multiplier']:.2f}. "
                    "Drop chance i unikalne dropy nie są przez ten mnożnik zwiększane."
                )

                if is_fixed_encounter(template):
                    await self.send("Prognoza zwykłych akcji nie uwzględnia leczenia, skilli, V-MAX ani ataków całej grupy potworów.")
                elite_text = template.get(
                    "elite_affix_text"
                )
                if elite_text:
                    await self.send(
                        f"Elitarny affix: {elite_text}"
                    )

                if template.get("rare_troll"):
                    await self.send(
                        "Rzadki wariant trolla."
                    )

                mechanic = template.get("boss_mechanic_text")
                if mechanic:
                    await self.send(
                        f"Mechanika bossa: {mechanic}"
                    )
                elif template.get("boss_mechanic"):
                    await self.send(
                        "To boss ze specjalną mechaniką. "
                        "Ocena consider jest orientacyjna."
                    )

                xp_profile = self.dynamic_kill_xp_profile(template, room_id=self.character.room_id)
                await self.send(
                    f"EXP przy obecnej sile postaci: {xp_profile['label']}, "
                    f"mnożnik x{xp_profile['multiplier']:.2f} dla EXP statów, Soul XP i Class XP. "
                    f"Siła postaci {xp_profile['power']}/{CHARACTER_MAX_LEVEL}, siła przeciwnika około {xp_profile['target']}/{CHARACTER_MAX_LEVEL}."
                )
                await self.send(rating["advice"])
                await self.send(
                    "Consider jest tylko oceną: nie rozpoczyna walki "
                    "i nie uruchamia automatycznej pętli walki."
                )



# v109: export safe domain implementations after the standalone-compatible class.
from .combat_damage_parts_v109 import (
    CombatMasteryV109Mixin,
    CombatIncomingV109Mixin,
    CombatRatingV109Mixin,
    CombatHealthReadOnlyV109Mixin,
)
SessionCombatDamageMixin.mec_combat_mastery_active_v1124 = CombatMasteryV109Mixin.mec_combat_mastery_active_v1124
SessionCombatDamageMixin.basic_attack_inherent_multiplier_v1124 = CombatMasteryV109Mixin.basic_attack_inherent_multiplier_v1124
SessionCombatDamageMixin.basic_attack_build_v11196 = CombatMasteryV109Mixin.basic_attack_build_v11196
SessionCombatDamageMixin.consider_enemy_expected_hit = CombatIncomingV109Mixin.consider_enemy_expected_hit
SessionCombatDamageMixin.consider_rating = CombatRatingV109Mixin.consider_rating
SessionCombatDamageMixin.mob_effective_max_hp_v11330 = CombatHealthReadOnlyV109Mixin.mob_effective_max_hp_v11330
