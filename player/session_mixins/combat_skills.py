from systems.runtime_activation import enabled as _sb107_runtime_enabled
# Native method implementations with ordinary, declared dependencies.

# -*- coding: utf-8 -*-
"""Class-skill execution for Soulbound combat.

v0.47.0: explicit combat architecture; no compatibility-global injection.
"""
import random
from core.perf_diagnostics_v11320 import equipment_read_snapshot
import time

from world.uoss_superboss_runtime import superboss_healing_blocked_v11179
from systems.gameplay_balance_v11718 import bounded_restore, bounded_skill_heal, REGEN_PULSE_PERCENT, DRAIN_RECOVERY_PERCENT, paid_skill_mana_cost, drain_recovery_from_damage
from systems.party_synergies import (
    party_synergy_damage_multiplier_v11338,
    party_synergy_healing_multiplier_v11338,
    party_synergy2_apply_hit_v11339,
)
from systems.elemental_combat import skill_element_v11339
from systems.soul_ancients_v1330 import evolution_power_multiplier
from systems.soul_evolutions_v1332 import role_evolution
from core.classes_skills import CLASS_SKILLS, effective_skill_mana_cost
from core.progression_600 import SKILL_MAX_LEVEL
from core.progression_resources import class_type_for_name, skill_power_multiplier
from core.bootstrap_economy_professions import GLOBAL_SKILL_BUFF_DURATION_SECONDS
from core.player_math import (
    character_attribute_power,
    character_offensive_build_multiplier,
    mec_vmax_duration_seconds,
)
from data.mobs import MOB_TEMPLATES
from data.rooms import ROOMS
from network.protocol_gameplay_utils import normalize_lookup_text
from world.machine_expansion import v0314_adjust_damage_vs_template
from world.economy_quests import v0863_execute_threshold
from world.uoss_superboss_runtime import superboss_attack_gate_v11137, superboss_helper_profile_v11137

class SessionCombatSkillsMixin:
    def combat_skill_mana_cost_v11191(self, skill, class_name):
        """Resolve exact skill MP, including authored Mec state-dependent costs."""
        cost = effective_skill_mana_cost(skill, class_name)
        if skill.get("mec_authored"):
            if (
                str(skill.get("mec_special", "")) == "starlight_shower"
                and self.mec_vmax_active_v0319()
                and skill.get("uoss_vmax_mp_cost") is not None
            ):
                cost = max(0, int(skill.get("uoss_vmax_mp_cost") or 0))
            elif (
                str(skill.get("mec_branch", "")) == "support"
                and self.mec_support_effect_v11149()
                and skill.get("uoss_support_mp_cost") is not None
            ):
                cost = max(0, int(skill.get("uoss_support_mp_cost") or 0))
        return cost

    def combat_skill_payment_v11720(self, skill, class_name):
        return paid_skill_mana_cost(self, skill, self.combat_skill_mana_cost_v11191(skill, class_name))

    def offensive_skill_damage_type_v11190(self, skill):
        """Canonical physical/magic/feedback scaling channel for damaging skills.

    Mec Feedback is intentionally independent from ordinary physical damage:
    it keeps its own HP/Vitality/Attack mechanics, Feedback Protocol and
    shield interactions instead of inheriting physical-only multipliers.
    """
        if skill.get("mec_authored"):
            branch = str(skill.get("mec_branch", "") or "").strip().lower()
            if branch == "magic":
                return "magic"
            if branch == "feedback":
                return "feedback"
            if branch in {"melee", "ranged"}:
                return "physical"
        return class_type_for_name(self.skill_class_name(skill))

    def offensive_skill_effective_stat_value_v11196(self, scale_name):
        """Raw effective combat stat after equipment; this is the late-game driver."""
        scale_name = str(scale_name or "strength").lower()
        if scale_name in ("attack", "physical_attack"):
            # Source-facing Attack influence maps to Soulbound's complete derived
            # physical attack power: trained STR plus flat Attack/Weapon Power EQ.
            return max(1, int(self.physical_power()))
        if scale_name in ("intelligence", "wisdom", "magic"):
            return max(1, int(self.effective_intelligence()))
        if scale_name in ("dexterity", "agility", "ranged"):
            return max(1, int(self.effective_dexterity()))
        if scale_name in ("will", "willpower"):
            return max(1, int(self.effective_willpower()))
        if scale_name in ("constitution", "vitality", "vit"):
            return max(1, int(self.effective_constitution()))
        return max(1, int(self.effective_strength()))

    def offensive_skill_core_stat_power_v11188(self, skill):
        """Effective offensive stat power including source-faithful flat EQ power."""
        scale_name = str(skill.get("scale", "strength") or "strength").lower()
        flat = self.equipment_flat_power_totals_v11187()
        level = int(self.character.character_level)
        raw_stat = self.offensive_skill_effective_stat_value_v11196(scale_name)
        if scale_name in ("attack", "physical_attack"):
            # physical_power() already contains trained STR + flat Attack +
            # Weapon Power, so never add those flat values a second time.
            return max(1, int(raw_stat))
        stat_power = character_attribute_power(level, raw_stat)
        if scale_name in ("intelligence", "wisdom", "magic", "will", "willpower"):
            stat_power += int(flat["magic_attack"])
        else:
            stat_power += int(flat["attack"]) + int(flat["weapon_power"])
        return max(1, int(stat_power))

    @equipment_read_snapshot
    def offensive_skill_core_power_v11185(self, skill, authored_base=0):
        """Global offensive core driven primarily by real character stats + EQ.

    Character Level alone never grants the late-game multiplier. The large
    progression step comes from the effective primary stat after equipment,
    runes, set bonuses and relics. Skills that explicitly declare a secondary
    stat also receive a smaller Soulbound contribution from that stat.

    authored_base is reserved for an explicit Soulbound/source damage value.
    AP/learning costs must never be passed here as attack power.
    """
        scale_name = str(skill.get("scale", "strength") or "strength").lower()
        primary_value = self.offensive_skill_effective_stat_value_v11196(scale_name)
        stat_power = self.offensive_skill_core_stat_power_v11188(skill)

        secondary_name = str(skill.get("secondary_scale", "") or "").lower()
        secondary_value = 0
        secondary_power = 0
        if secondary_name:
            secondary_value = self.offensive_skill_effective_stat_value_v11196(secondary_name)
            secondary_power = character_attribute_power(
                int(self.character.character_level), secondary_value
            )

        # A secondary source influence is deliberately smaller than the primary.
        # Cosmic Rave, for example, is Attack-led per source while Agility/DEX
        # from the actual build and equipment contributes to a lesser degree.
        secondary_weight = 0.35 if secondary_name else 0.0
        weighted_stat = primary_value + secondary_value * secondary_weight
        build_multiplier = character_offensive_build_multiplier(weighted_stat)

        soul_power = max(0, int(self.character.soul_power()))
        core = (
            int(authored_base or 0)
            + soul_power
            + stat_power
            + int(round(secondary_power * secondary_weight))
        )
        return max(1, int(round(core * build_multiplier)))

    def healing_skill_build_multiplier_v11196(self, skill):
        """Uncapped healing growth from the canonical INT + WILL support build.

    v1.12.5: every healing ability uses the same two healing stats.
    Skill-specific identity still comes from authored heal_pct/base behavior,
    Skill Level, class/race multipliers and special effects; Magic Attack
    remains exclusive to magic damage.
    """
        level = int(self.character.character_level)
        anchor_power = max(
            1,
            int(character_attribute_power(level, 175)),
        )
        canonical_power = max(1, int(self.healing_power_v1125()))
        return max(
            0.20,
            (float(canonical_power) / float(anchor_power)) ** 0.72,
        )

    def healing_skill_amount_v11196(self, skill, target, skill_power):
        """Canonical class-heal amount from INT + WILL + Skill Level + EQ.

    Authored percentage heals preserve their identity, but their potency is
    multiplied by the INT+WILL healing build, then bounded per cast. Source abilities
    without an authored percentage use the same canonical INT+WILL core.
    """
        racial = float(self.character.racial_healing_multiplier())
        class_mult = float(self.character.class_healing_multiplier())
        heal_type = class_type_for_name(self.skill_class_name(skill))
        buff_mult = float(self.skill_buff_multiplier(target_type=heal_type))
        build_mult = float(self.healing_skill_build_multiplier_v11196(skill))
        total_mult = (
            max(0.0, float(skill_power))
            * racial
            * class_mult
            * buff_mult
            * build_mult
            * party_synergy_healing_multiplier_v11338(self)
        )

        authored_pct = skill.get("heal_pct")
        if authored_pct is not None:
            return bounded_skill_heal(skill, target.max_hp(), max(1, int(round(target.max_hp() * max(0.0, float(authored_pct)) * total_mult))))

        # Flat heals use the same canonical support power as percentage heals:
        # INT + WILL from character progression and all equipped stat bonuses.
        stat_core = max(1, int(self.healing_power_v1125()))
        return bounded_skill_heal(skill, target.max_hp(), max(1, int(round(stat_core * total_mult))))

    def regen_duration_seconds_v11196(self, skill_level):
        """Soulbound adaptation for source-defined 'short period' Regen duration.

        UOSS supplies no seconds. Keep the existing 30-second buff scale as the
        low-level anchor and extend it to 90 seconds at Skill Level 600.
        This is Soulbound balance, not a claimed UOSS number.
        """
        level=max(1,min(SKILL_MAX_LEVEL,int(skill_level)))
        progress=(level-1)/float(max(1,SKILL_MAX_LEVEL-1))
        return max(1,int(round(30.0+60.0*(progress ** 0.82))))

    def regen_tick_power_v11196(self, skill_level):
        """Small periodic support heal from INT + WILL."""
        healing_power=max(1,int(self.healing_power_v1125()))
        power=float(skill_power_multiplier(max(1,min(SKILL_MAX_LEVEL,int(skill_level)))))
        racial=float(self.character.racial_healing_multiplier())
        class_mult=float(self.character.class_healing_multiplier())
        return max(
            1,
            int(round(
                healing_power
                * 0.10
                * power
                * racial
                * class_mult
                * party_synergy_healing_multiplier_v11338(self)
            )),
        )

    def satellite_linker_duration_rounds_v11196(self, skill_level, skill):
        """Explicit Soulbound duration adaptation for source-defined short duration."""
        level=max(1,min(SKILL_MAX_LEVEL,int(skill_level)))
        progress=(level-1)/float(max(1,SKILL_MAX_LEVEL-1))
        start=max(1,int(skill.get("soulbound_duration_rounds_level1",3) or 3))
        end=max(start,int(skill.get("soulbound_duration_rounds_level600",8) or 8))
        return max(1,int(round(start+(end-start)*(progress ** 0.82))))

    async def apply_satellite_linker_round_v11196(self):
        """Tick the Mec's one active Satellite Linker effect once per owner round."""
        state=getattr(self,"v11196_satellite_linker",None)
        if not state or not self.character or self.current_hp<=0:
            return 0
        target_key=str(state.get("target_key","") or "")
        target=self.server.world.mobs.get(target_key) if target_key else None
        if (
            not target
            or not target.alive
            or target.room_id!=self.character.room_id
        ):
            self.v11196_satellite_linker=None
            return 0

        skill=next(
            (
                row for row in CLASS_SKILLS.get("Mec",[])
                if str(row.get("mec_special",""))=="satellite_linker"
            ),
            None,
        )
        if not skill:
            self.v11196_satellite_linker=None
            return 0

        # UOSS Base AP is a learning/AP cost, not damage power.
        # Satellite Linker damage comes from Soulbound stats/EQ/Soul Power,
        # Skill Level, Ranged Protocol and its authored tick multiplier.
        base=0
        tick_mult=max(
            0.01,float(skill.get("soulbound_tick_damage_multiplier",0.20) or 0.20)
        )
        mult=(
            self.mec_branch_multiplier_v0319("ranged","satellite_linker")
            * self.offensive_skill_damage_multiplier_v11186(skill,"physical")
        )
        damage=max(
            1,
            int(round(
                self.offensive_skill_core_power_v11185(skill,base)
                * mult
                * tick_mult
            )),
        )
        damage=await self.apply_boss_defense(target,damage)
        damage=self.v0210_adjust_player_damage(damage)
        template=MOB_TEMPLATES[target.template_id]
        damage,note=v0314_adjust_damage_vs_template(
            template,damage,"physical",skill.get("name","Satellite Linker")
        )
        damage,_reaction_note_v11339,_reaction_element_v11339 = (
            party_synergy2_apply_hit_v11339(
                self, target, self.skill_class_name(skill),
                skill.get("name","Satellite Linker"), damage, "physical"
            )
        )
        note=(note or "")+_reaction_note_v11339
        target.hp-=damage
        self._recap52_dealt=int(getattr(self,"_recap52_dealt",0) or 0)+max(0,int(damage))

        remaining=max(0,int(state.get("remaining_rounds",1) or 1)-1)
        state["remaining_rounds"]=remaining
        await self.send(
            f"Satellite Linker: bity trafiają {template['name']} za {damage} obrażeń. "
            f"HP {max(0,target.hp)}.{note}"
        )

        if target.hp<=0:
            self.v11196_satellite_linker=None
            await self.mob_defeated(target)
            return damage
        if remaining<=0:
            self.v11196_satellite_linker=None
            await self.send("Satellite Linker: bity kończą działanie.")
        return damage

    async def apply_active_regen_round_v11196(self):
        """Advance canonical Regen by one owner combat round.

    UOSS says 'every few rounds' without an exact cadence. Soulbound uses
    every 3 owner rounds as an explicit balance adaptation. Multiple Regen
    sources do not stack their healing; the strongest due pulse wins.
    """
        now=time.time()
        due=[]
        expired=[]
        for key,buff in list(self.active_skill_buffs.items()):
            if str(buff.get("canonical_status",""))!="regen":
                continue
            until=float(buff.get("until",0.0) or 0.0)
            if until and now>=until:
                expired.append(key)
                continue
            cadence=max(1,int(buff.get("tick_every_rounds",3) or 3))
            rounds=int(buff.get("regen_round_counter",0) or 0)+1
            buff["regen_round_counter"]=rounds
            if rounds % cadence == 0:
                due.append(max(0,int(buff.get("regen_power",0) or 0)))
        for key in expired:
            self.active_skill_buffs.pop(key,None)
        if not due or self.current_hp<=0 or self.current_hp>=self.max_hp():
            return 0
        if superboss_healing_blocked_v11179(self):
            return 0
        amount=bounded_restore(self.max_hp(), max(due), REGEN_PULSE_PERCENT)
        actual=min(max(0,self.max_hp()-self.current_hp),amount)
        if actual<=0:
            return 0
        self.current_hp+=actual
        self._recap52_heal=int(getattr(self,"_recap52_heal",0) or 0)+actual
        await self.send_combat(
            f"Regen odnawia {actual} HP. HP {self.current_hp} z {self.max_hp()}.",
            "full",
        )
        return actual

    @equipment_read_snapshot
    def offensive_skill_damage_multiplier_v11186(self, skill, skill_class_type=None):
        """Global multiplier path with separate physical, magic and Feedback roles.

    Physical receives physical-only class/race/EQ bonuses. Magic receives
    magic-only class/race/EQ bonuses. Mec Feedback is a third channel: its
    authored HP/Vitality/Attack/shield mechanics remain primary, while only
    all-damage/set/general buffs apply here. This prevents Feedback from
    silently becoming ordinary physical damage.
    """
        resolved_type = skill_class_type or self.offensive_skill_damage_type_v11190(skill)
        multiplier = float(skill.get("mult", 1.0))
        if resolved_type == "physical":
            multiplier *= self.character.class_physical_damage_multiplier()
            multiplier *= self.character.racial_physical_damage_multiplier()
        elif resolved_type == "magic":
            multiplier *= self.character.class_magic_damage_multiplier()
            multiplier *= self.character.racial_magic_damage_multiplier()
        multiplier *= self.character.racial_all_damage_multiplier()
        multiplier *= self.total_set_damage_multiplier()
        multiplier *= self.equipment_damage_multiplier(resolved_type)
        multiplier *= self.skill_buff_multiplier(target_type=resolved_type)
        multiplier *= party_synergy_damage_multiplier_v11338(self, resolved_type)
        from systems.published_28_expansion import skill_damage_multiplier
        from systems.published_32_finale import skill_combo
        from systems.published_33_mechanics import skill_alternation
        from systems.published_34_integration import skill_chain
        skill_id=skill.get('id','')
        multiplier=skill_damage_multiplier(multiplier)
        multiplier=skill_combo(self,skill_id,multiplier)
        multiplier=skill_chain(self,skill_id,multiplier)
        return skill_alternation(self,skill_id,multiplier)

    async def apply_superboss_helper_skill_damage_v11189(self, target):
        """Legacy hook: active helpers now act once per boss round, not per skill."""
        return 0

    async def apply_superboss_helper_after_skill_v11192(self, targets):
        """Let the sourced helper join once per damaging skill action.

    Multi-hit and AoE skills still trigger only one helper strike. The first
    living target that actually belongs to the helper's Superboss encounter
    is selected.
    """
        seen = set()
        for target in list(targets or ()):
            if not target or not target.alive or target.key in seen:
                continue
            seen.add(target.key)
            template = MOB_TEMPLATES[target.template_id]
            if not superboss_helper_profile_v11137(self, template):
                continue
            damage = await self.apply_superboss_helper_skill_damage_v11189(target)
            return target, damage
        return None, 0

    def offensive_aoe_enabled_v11120(self):
        row = self.server.db.conn.execute(
            "SELECT offensive_aoe_enabled FROM player_combat_settings_v11120 WHERE account_id=?",
            (self.account_id,),
        ).fetchone()
        return True if row is None else bool(row["offensive_aoe_enabled"])

    async def handle_aoe_setting_v11120(self, args=""):
        raw = normalize_lookup_text(str(args or "").strip())
        if raw in ("on", "wlacz", "włącz"):
            enabled = True
        elif raw in ("off", "wylacz", "wyłącz"):
            enabled = False
        elif raw in ("", "status"):
            state = "włączone" if self.offensive_aoe_enabled_v11120() else "wyłączone"
            await self.send(f"Ofensywne AoE: {state}. Użyj: aoe on albo aoe off.")
            return
        else:
            await self.send("Użycie: aoe on, aoe off albo aoe.")
            return
        self.server.db.conn.execute(
            "INSERT INTO player_combat_settings_v11120(account_id,offensive_aoe_enabled) VALUES(?,?) "
            "ON CONFLICT(account_id) DO UPDATE SET offensive_aoe_enabled=excluded.offensive_aoe_enabled",
            (self.account_id, 1 if enabled else 0),
        )
        self.server.db.conn.commit()
        await self.send(
            "Ofensywne AoE włączone: umiejętności obszarowe atakują wszystkie cele w lokacji."
            if enabled else
            "Ofensywne AoE wyłączone: umiejętności obszarowe atakują tylko jeden cel."
        )

    async def use_class_skill(self, raw):
                if getattr(self, 'current_hp', 1) <= 0 or getattr(self, 'is_downed_v0371', lambda: False)():
                    await self.send('Martwa lub powalona postać nie może używać umiejętności. Najpierw się odrodź lub poczekaj na wskrzeszenie.')
                    return
                skill, target_text = self.find_skill_from_input(raw)
                if not skill:
                    await self.send("Nie rozpoznaję tej umiejętności albo naturalny skrót jest niejednoznaczny. Wpisz skills albo umiejetnosci i użyj pełnej nazwy.")
                    return

                skill_class = self.skill_class_name(skill)
                mastery = self.class_mastery_level(skill_class)
                if mastery < int(skill["unlock"]):
                    await self.send(
                        f"{skill['name']} wymaga Biegłości klasy {skill['unlock']}. "
                        f"Aktualna Biegłość {skill_class}: {mastery}."
                    )
                    return

                if not self.server.db.knows_skill(self.account_id, skill["id"]):
                    skill_class = self.skill_class_name(skill)
                    teacher_id, teacher = self.class_teacher(skill_class)
                    await self.send(
                        f"Nie znasz jeszcze umiejętności {skill['name']} klasy "
                        f"{skill_class}. Musisz nauczyć się jej u {teacher['name']} "
                        f"w lokacji {ROOMS[teacher['room']]['name']}."
                    )
                    return

                progress = self.server.db.skill_progress(self.account_id, skill["id"])
                skill_level = int(progress["level"])
                # Three Soul evolutions are derived from already saved progress.
                skill_power = skill_power_multiplier(skill_level) * evolution_power_multiplier(
                    skill_level, self.character.soul_level
                )
                # Specializations respect existing skill kinds and targeting.
                # v1.33.0 universal multiplier remains unchanged.
                kind = skill["kind"]
                role_channel = (
                    "offense" if kind in ("damage", "aoe_damage", "execute", "drain")
                    else "healing" if kind in ("heal", "group_heal")
                    else "guard" if kind == "guard" else "none"
                )
                skill_power *= role_evolution(
                    skill, skill_level, self.character.soul_level, role_channel
                )
                # v1.11.40: all ordinary class skills are cooldown-free.
                # Only an explicitly marked mechanic cooldown may block reuse.
                mechanic_lock = bool(skill.get("mechanic_cooldown"))
                effective_cooldown = self.effective_skill_cooldown(skill, skill_level) if mechanic_lock else 0

                now = time.time()
                await self.mec_refresh_vmax_v0319()
                ready_at = self.skill_cooldown_ready_at_v0364(skill) if mechanic_lock else 0.0
                if ready_at > now:
                    await self.send(
                        f"{skill['name']} jest na cooldownie jeszcze {int(ready_at - now + 0.999)} sekund."
                    )
                    return
                mana_cost = self.combat_skill_payment_v11720(skill, skill_class)
                if mana_cost > self.current_mana:
                    await self.send(
                        f"Za mało Many. {skill['name']} wymaga {mana_cost}, a masz {self.current_mana}."
                    )
                    return

                kind = skill["kind"]
                if kind == "passive":
                    await self.send(f"{skill['name']} jest umiejętnością pasywną i działa automatycznie, gdy jest nauczona.")
                    return
                if kind == "boost" and not skill.get("active_special") and str(skill.get("mec_special", "")) != "vmax":
                    await self.send(
                        f"{skill['name']} jest teraz pasywnym wzmocnieniem Automatic. "
                        "Działa stale po nauczeniu i nie wymaga aktywacji."
                    )
                    return
                if kind == "evade" and self.skill_evade:
                    await self.send("Masz już aktywny gwarantowany unik.")
                    return

                # v1.12.7: support identity is needed during Mec target selection,
                # especially Heal Beam, before the later authored-Mec execution block.
                # Resolve it once here so support Heal Beam can safely expand to the
                # whole local party without an UnboundLocalError.
                support_effect = bool(
                    skill.get("mec_authored") and self.mec_support_effect_v11149()
                )
                offensive = kind in ("damage", "drain", "execute", "aoe_damage")
                # v1.12.3: nie każdy źródłowy skill wielocelowy ma kind=aoe_damage.
                # Starlight Shower zachowuje source-faithful kind=damage, ale jego
                # target mode przechodzi między single / diminishing AoE / V-MAX
                # all-enemies. Musi więc korzystać z tej samej puli celów i tego
                # samego globalnego przełącznika aoe on/off co zwykłe AoE.
                _mec_special = str(skill.get("mec_special", "") or "")
                _uses_offensive_aoe_pool_v1123 = (
                    kind == "aoe_damage" or _mec_special == "starlight_shower"
                )
                mob = None
                aoe_mobs = []
                # A learned healing spell can target a living local summon by
                # its visible name. Do not charge MP before verifying the target.
                if kind == "heal" and not skill.get("mec_authored") and target_text:
                    from player.session_mixins.era_sky_v1700 import SUMMONS
                    summon_target=self._v1711_find_companion(target_text,include_party=True)
                    if summon_target:
                        owner,row=summon_target
                        if int(row['hp'])>=int(row['max_hp']):
                            await self.send(f"{skill['name']}: pomocnik ma pełne HP.")
                            return
                        class _SummonHpTarget:
                            def max_hp(self):return int(row['max_hp'])
                        amount=self.healing_skill_amount_v11196(skill,_SummonHpTarget(),skill_power)
                        actual=self._v1711_heal_companion(owner,row,amount)
                        if not actual:
                            await self.send('Leczenie przywołania nie powiodło się (Nullify Healing lub cel nie jest już aktywny).')
                            return
                        self.current_mana-=mana_cost
                        await self.grant_skill_use_xp(skill)
                        await self.send(f"{skill['name']}: {SUMMONS[row['summon_type']][0]} odzyskuje {actual} HP. Mana: {self.current_mana}.")
                        if owner is not self:
                            await owner.send(f"{self.character.name} leczy {SUMMONS[row['summon_type']][0]} za {actual} HP.")
                        if self.combat_mob_key:await self.ensure_realtime_combat()
                        return
                if kind == "group_heal":
                    recipients=list(
                        self.server.party_sessions(
                            self.account_id,same_room=self.character.room_id
                        ) or []
                    )
                    if self not in recipients:
                        recipients.append(self)
                    recipients=[
                        session for session in recipients
                        if not session.closed and session.character
                        and session.current_hp>0
                    ]
                    injured=[
                        session for session in recipients
                        if session.current_hp<session.max_hp()
                    ]
                    summon_injured=[(owner,row) for owner,row in self._v1711_companions_for_healing(include_party=True) if int(row['hp'])<int(row['max_hp'])]
                    if not injured and not summon_injured:
                        await self.send(
                            f"{skill['name']}: nikt w drużynie w tej lokacji "
                            "nie potrzebuje leczenia."
                        )
                        return
                    healable=[
                        session for session in injured
                        if not superboss_healing_blocked_v11179(session)
                    ]
                    # Imported at module scope; importing here shadows prior uses
                    # within this function and crashes the automatic combat loop.
                    summon_healable=[(owner,row) for owner,row in summon_injured if not superboss_healing_blocked_v11179(owner)]
                    if not healable and not summon_healable:
                        await self.send(
                            f"{skill['name']}: Nullify Healing blokuje leczenie "
                            "wszystkich rannych celów."
                        )
                        return

                    # This branch returns before the shared mana deduction below,
                    # so group healing must pay its MP here exactly once.
                    self.current_mana -= mana_cost

                    # Canonical class healing: authored percentage heals use
                    # INT/WILL (or the class-specific pair), while source abilities
                    # such as Healing Wind retain their explicit WILL identity.
                    healed=[]
                    blocked_count=len(injured)-len(healable)
                    for target in healable:
                        target_max=target.max_hp()
                        before=target.current_hp
                        heal=self.healing_skill_amount_v11196(
                            skill,target,skill_power
                        )
                        target.current_hp=min(target_max,before+heal)
                        actual=target.current_hp-before
                        if actual:
                            healed.append((target,actual))
                            if target is not self:
                                await target.send(
                                    f"{self.character.name} używa {skill['name']}. "
                                    f"Odzyskujesz {actual} HP."
                                )
                    from player.session_mixins.era_sky_v1700 import SUMMONS
                    summoned_healed=[]
                    for owner,row in summon_healable:
                        class _SummonHpTarget:
                            def max_hp(self):return int(row['max_hp'])
                        value=self.healing_skill_amount_v11196(skill,_SummonHpTarget(),skill_power)
                        gained=self._v1711_heal_companion(owner,row,value)
                        if gained:
                            summoned_healed.append((owner,row,gained))
                            if owner is not self:
                                await owner.send(f"{self.character.name} używa {skill['name']}: {SUMMONS[row['summon_type']][0]} odzyskuje {gained} HP.")
                    await self.grant_skill_use_xp(skill)
                    total=sum(amount for _target,amount in healed)+sum(amount for _,_,amount in summoned_healed)
                    await self.send(
                        f"{skill['name']}: uleczono {len(healed)} członków drużyny "
                        f"w tej lokacji oraz {len(summoned_healed)} przywołań, łącznie {total} HP."
                        + (
                            f" Nullify Healing zablokował {blocked_count} cel(e)."
                            if blocked_count else ""
                        )
                    )
                    if mana_cost:
                        await self.send(
                            f"Mana: {self.current_mana} z {self.max_mana()}."
                        )
                    if self.combat_mob_key:
                        await self.ensure_realtime_combat()
                    return

                if _uses_offensive_aoe_pool_v1123:
                    if self.auto_fishing or self.auto_fishing_task:
                        await self.stop_auto_fishing(announce=False)
                        await self.send("Auto-łowienie wyłączone z powodu walki.")
                    if self.auto_mining or self.auto_mining_task:
                        await self.stop_auto_mining(announce=False)
                        await self.send("Auto-kopanie wyłączone z powodu walki.")
                    if self.auto_woodcutting or self.auto_woodcutting_task:
                        await self.stop_auto_woodcutting(announce=False)
                        await self.send("Auto-Drwalstwo wyłączone z powodu walki.")
                    self.server.world.refresh()
                    aoe_mobs = [
                        candidate for candidate in self.server.world.room_mobs(self.character.room_id)
                        if candidate.alive
                    ]
                    _allowed_aoe = []
                    for candidate in aoe_mobs:
                        _ok, _reason = superboss_attack_gate_v11137(self, MOB_TEMPLATES[candidate.template_id])
                        if _ok:
                            _allowed_aoe.append(candidate)
                    aoe_mobs = _allowed_aoe
                    if not aoe_mobs:
                        await self.send("Nie ma tutaj żywych przeciwników dla czaru obszarowego.")
                        return
                    if not self.offensive_aoe_enabled_v11120():
                        selected = next(
                            (candidate for candidate in aoe_mobs if candidate.key == self.combat_mob_key),
                            None,
                        )
                        if selected is None and target_text:
                            wanted = normalize_lookup_text(target_text)
                            selected = next(
                                (
                                    candidate for candidate in aoe_mobs
                                    if wanted in normalize_lookup_text(MOB_TEMPLATES[candidate.template_id]["name"])
                                ),
                                None,
                            )
                        aoe_mobs = [selected or aoe_mobs[0]]
                    # Najpierw czyścimy osierocone aggro. Dzięki temu mob nie jest
                    # blokowany przez gracza, którego już nie ma w pokoju lub walce.
                    for candidate in aoe_mobs:
                        self.server.sanitize_mob_engagement(candidate)

                    # Area Bomb ma źródłowy target "All Targetted Enemies": nie może
                    # tworzyć nowego aggro na mobach tylko dlatego, że stoją w pokoju.
                    # W Soulbound lokalna drużyna automatycznie współdzieli walkę, więc
                    # za targetted uznajemy cele już związane z Mecem lub jego lokalnym
                    # party PRZED użyciem Area Bomb.
                    _area_bomb_targeted_only = (
                        str(skill.get("mec_special", "") or "") == "area_bomb"
                    )
                    if _area_bomb_targeted_only:
                        _local_party = (
                            self.server.party_sessions(
                                self.account_id, same_room=self.character.room_id
                            )
                            or [self]
                        )
                        _party_names = {
                            str(sess.character.name)
                            for sess in _local_party
                            if not sess.closed and sess.character
                        }
                        _targetted_keys = {
                            str(sess.combat_mob_key)
                            for sess in _local_party
                            if getattr(sess, "combat_mob_key", None)
                        }
                        for candidate in aoe_mobs:
                            if (
                                str(candidate.engaged_by or "") in _party_names
                                or str(getattr(candidate, "aoe_engaged_by", "") or "") in _party_names
                            ):
                                _targetted_keys.add(str(candidate.key))
                        aoe_mobs = [
                            candidate for candidate in aoe_mobs
                            if str(candidate.key) in _targetted_keys
                        ]
                        if not aoe_mobs:
                            await self.send(
                                "Area Bomb: brak już zaangażowanych przeciwników. "
                                "Ten skill nie rozpoczyna nowej walki."
                            )
                            return

                    # Zachowujemy właściciela aggro sprzed AoE. Obszarówka może zranić
                    # moba walczącego z obcym graczem, ale nie kradnie jego aggro/nagród.
                    aoe_reward_owner = {candidate.key: candidate.engaged_by for candidate in aoe_mobs}
                    available_for_aggro = [
                        candidate for candidate in aoe_mobs
                        if self.server.engagement_allowed(self, candidate)
                    ]
                    for candidate in available_for_aggro:
                        if not _area_bomb_targeted_only and not candidate.engaged_by:
                            if candidate.engaged_at <= 0:
                                candidate.engaged_at = time.monotonic()
                            candidate.engaged_by = self.character.name
                            candidate.combat_turn = 0
                            candidate.player_hits = 0
                            candidate.boss_opening_summoned_v1301 = False
                            candidate.boss_last_summon_turn_v1281 = -1
                        # AoE też może zabić natychmiast: wezwij strażnika
                        # przed rozliczeniem obrażeń obszarowych.
                        if candidate.engaged_by == self.character.name:
                            await self.boss_summon_wave_v1301(candidate, opening=True)
                        # Każdy mob, który po AoE należy do naszego aggro, ma
                        # kontratakować niezależnie od głównego combat_mob_key.
                        if candidate.engaged_by == self.character.name:
                            candidate.aoe_engaged_by = self.character.name
                    # Realtime target ustawiamy tylko na moba, którego wolno nam normalnie
                    # zaatakować. Samo AoE nadal obejmuje cały pokój.
                    mob = next(
                        (candidate for candidate in available_for_aggro if candidate.key == self.combat_mob_key),
                        available_for_aggro[0] if available_for_aggro else None,
                    )
                    if mob is not None:
                        self.combat_mob_key = mob.key
                        # v1.11.13: KAŻDE AoE rozpoczyna wspólną walkę całej lokalnej
                        # drużyny od razu, zanim dedykowane ścieżki Meca/Engineera
                        # zdążą zakończyć handler przez return. Nie ma znaczenia,
                        # czy AoE uruchomił lider czy zwykły członek party.
                        await self.server.auto_assist_party_combat(self, mob)
                elif offensive:
                    if self.auto_fishing or self.auto_fishing_task:
                        await self.stop_auto_fishing(announce=False)
                        await self.send("Auto-łowienie wyłączone z powodu walki.")
                    if self.auto_mining or self.auto_mining_task:
                        await self.stop_auto_mining(announce=False)
                        await self.send("Auto-kopanie wyłączone z powodu walki.")
                    if self.auto_woodcutting or self.auto_woodcutting_task:
                        await self.stop_auto_woodcutting(announce=False)
                        await self.send("Auto-Drwalstwo wyłączone z powodu walki.")
                    mob = await self.skill_combat_target(target_text)
                    if not mob:
                        return
                    _uoss_ok, _uoss_reason = superboss_attack_gate_v11137(self, MOB_TEMPLATES[mob.template_id])
                    if not _uoss_ok:
                        await self.send(_uoss_reason)
                        return

                # Every offensive/debuff path enters the same encounter-local
                # scaler before it can deal its first point of damage. This also
                # covers manual skill openers and room-wide AoE.
                for _adaptive_target_v11330 in list(aoe_mobs or ()):
                    if _adaptive_target_v11330 and _adaptive_target_v11330.alive:
                        self.apply_adaptive_mob_scale_v11330(_adaptive_target_v11330)
                if mob is not None and mob.alive:
                    self.apply_adaptive_mob_scale_v11330(mob)

                if bool(skill.get("soulbound_harmful_debuff")) and mob is None:
                    await self.send(
                        f"{skill['name']} jest szkodliwym debuffem i może być "
                        "użyte wyłącznie na przeciwniku."
                    )
                    return

                _generic_heal_target = None
                if kind == "heal" and not skill.get("mec_authored"):
                    _heal_party=list(
                        self.server.party_sessions(
                            self.account_id,same_room=self.character.room_id
                        ) or []
                    )
                    if self not in _heal_party:
                        _heal_party.append(self)
                    _heal_party=[
                        sess for sess in _heal_party
                        if not sess.closed and sess.character and sess.current_hp>0
                    ]
                    if target_text:
                        _wanted=normalize_lookup_text(target_text)
                        if _wanted in {"self","me","ja","siebie"}:
                            _generic_heal_target=self
                        else:
                            _generic_heal_target=next(
                                (
                                    sess for sess in _heal_party
                                    if sess is not self
                                    and (
                                        _wanted==normalize_lookup_text(sess.character.name)
                                        or _wanted in normalize_lookup_text(sess.character.name)
                                    )
                                ),
                                None,
                            )
                        if _generic_heal_target is None:
                            await self.send(
                                f"{skill['name']} leczy tylko ciebie albo żywego "
                                "sojusznika w tej lokacji. Przeciwnik nie może być celem."
                            )
                            return
                        if _generic_heal_target.current_hp>=_generic_heal_target.max_hp():
                            await self.send(
                                f"{skill['name']}: "
                                f"{_generic_heal_target.character.name} ma już pełne HP."
                            )
                            return
                    else:
                        _injured=[
                            sess for sess in _heal_party
                            if sess.current_hp<sess.max_hp()
                        ]
                        if not _injured:
                            await self.send(
                                f"{skill['name']}: nikt w drużynie w tej lokacji "
                                "nie potrzebuje leczenia."
                            )
                            return
                        _generic_heal_target=min(
                            _injured,
                            key=lambda sess: (
                                sess.current_hp/max(1,sess.max_hp()),
                                sess.current_hp,
                                sess.character.name.lower(),
                            ),
                        )
                    if superboss_healing_blocked_v11179(_generic_heal_target):
                        await self.send(
                            f"Nullify Healing blokuje {skill['name']} na tym celu."
                        )
                        return

                _regen_target = None
                if kind == "regen":
                    _regen_party=list(
                        self.server.party_sessions(
                            self.account_id,same_room=self.character.room_id
                        ) or []
                    )
                    if self not in _regen_party:
                        _regen_party.append(self)
                    _regen_party=[
                        sess for sess in _regen_party
                        if not sess.closed and sess.character and sess.current_hp>0
                    ]
                    if target_text:
                        _wanted=normalize_lookup_text(target_text)
                        if _wanted in {"self","me","ja","siebie"}:
                            _regen_target=self
                        else:
                            _regen_target=next(
                                (
                                    sess for sess in _regen_party
                                    if sess is not self
                                    and (
                                        _wanted==normalize_lookup_text(sess.character.name)
                                        or _wanted in normalize_lookup_text(sess.character.name)
                                    )
                                ),
                                None,
                            )
                        if _regen_target is None:
                            await self.send(
                                "Regen działa tylko na ciebie albo jednego żywego "
                                "sojusznika w tej lokacji. Przeciwnik nie może być celem."
                            )
                            return
                    else:
                        _regen_target=self
                    if _regen_target.current_hp >= _regen_target.max_hp():
                        await self.send(f"{skill['name']}: {_regen_target.character.name} ma już pełne HP. Nie wydano many.")
                        return
                    if superboss_healing_blocked_v11179(_regen_target):
                        await self.send(
                            "Nullify Healing blokuje Regen na tym celu."
                        )
                        return

                _cure_beam_target = None
                if (
                    skill.get("mec_authored")
                    and str(skill.get("mec_special",""))=="cure_beam"
                ):
                    # Soulbound rule: Cure Beam never heals a combat enemy.
                    # No target = self. A named target must be one living local
                    # party ally; mob names are rejected before MP is spent.
                    _party = list(
                        self.server.party_sessions(
                            self.account_id, same_room=self.character.room_id
                        ) or []
                    )
                    if self not in _party:
                        _party.append(self)
                    _party = [
                        sess for sess in _party
                        if not sess.closed and sess.character and sess.current_hp>0
                    ]
                    if target_text:
                        _wanted = normalize_lookup_text(target_text)
                        if _wanted in {"self","me","ja","siebie"}:
                            _cure_beam_target = self
                        else:
                            _cure_beam_target = next(
                                (
                                    sess for sess in _party
                                    if sess is not self
                                    and (
                                        _wanted == normalize_lookup_text(sess.character.name)
                                        or _wanted in normalize_lookup_text(sess.character.name)
                                    )
                                ),
                                None,
                            )
                        if _cure_beam_target is None:
                            await self.send(
                                "Cure Beam leczy tylko ciebie albo jednego żywego "
                                "sojusznika w tej lokacji. Przeciwnik nie może być celem."
                            )
                            return
                    else:
                        _cure_beam_target = self
                    if _cure_beam_target.current_hp >= _cure_beam_target.max_hp():
                        await self.send(f"Cure Beam: {_cure_beam_target.character.name} ma pełne HP. Nie wydano many.")
                        return
                    if superboss_healing_blocked_v11179(_cure_beam_target):
                        await self.send(
                            "Nullify Healing blokuje Cure Beam na tym celu."
                        )
                        return

                _heal_beam_targets = []
                if (
                    skill.get("mec_authored")
                    and str(skill.get("mec_special",""))=="heal_beam"
                ):
                    # Heal Beam never heals combat enemies in Soulbound.
                    # Normal mode = exactly one chosen ally (default self).
                    # Support Effect = the whole living local party.
                    _heal_party = list(
                        self.server.party_sessions(
                            self.account_id, same_room=self.character.room_id
                        ) or []
                    )
                    if self not in _heal_party:
                        _heal_party.append(self)
                    _heal_party = [
                        sess for sess in _heal_party
                        if not sess.closed and sess.character and sess.current_hp>0
                    ]
                    if support_effect:
                        _heal_beam_targets = _heal_party
                        if not _heal_beam_targets:
                            await self.send(
                                "Heal Beam: brak żywych członków drużyny w tej lokacji."
                            )
                            return
                        _heal_beam_targets = [sess for sess in _heal_beam_targets if sess.current_hp < sess.max_hp()]
                        if not _heal_beam_targets:
                            await self.send('Heal Beam: wszyscy żywi członkowie drużyny mają pełne HP. Nie wydano many.')
                            return
                        if all(
                            superboss_healing_blocked_v11179(sess)
                            for sess in _heal_beam_targets
                        ):
                            await self.send(
                                "Nullify Healing blokuje Heal Beam na całej drużynie."
                            )
                            return
                    else:
                        _heal_target = self
                        if target_text:
                            _wanted = normalize_lookup_text(target_text)
                            if _wanted not in {"self","me","ja","siebie"}:
                                _heal_target = next(
                                    (
                                        sess for sess in _heal_party
                                        if sess is not self
                                        and (
                                            _wanted
                                            == normalize_lookup_text(sess.character.name)
                                            or _wanted
                                            in normalize_lookup_text(sess.character.name)
                                        )
                                    ),
                                    None,
                                )
                            if _heal_target is None:
                                await self.send(
                                    "Heal Beam leczy tylko ciebie albo jednego żywego "
                                    "sojusznika w tej lokacji. Przeciwnik nie może być celem."
                                )
                                return
                        if _heal_target.current_hp >= _heal_target.max_hp():
                            await self.send(f"Heal Beam: {_heal_target.character.name} ma pełne HP. Nie wydano many.")
                            return
                        if superboss_healing_blocked_v11179(_heal_target):
                            await self.send(
                                "Nullify Healing blokuje Heal Beam na tym celu."
                            )
                            return
                        _heal_beam_targets = [_heal_target]

                # Mec Jammer: no cast, MP or cooldown unless there is at least one
                # living, paralyzed, previously unjammed non-boss opponent.
                _v1200_jammer_targets=[]
                if str(skill.get('mec_special',''))=='jammer':
                    from systems.summon_ai_v1200 import jammer_eligible
                    _jam_candidates=[mob] if mob else []
                    if support_effect and self.offensive_aoe_enabled_v11120():
                        _jam_candidates=[x for x in self.server.world.room_mobs(self.character.room_id) if x.alive]
                    _v1200_jammer_targets=[x for x in _jam_candidates if x and jammer_eligible(x,MOB_TEMPLATES[x.template_id])]
                    if not _v1200_jammer_targets:
                        await self.send('Jammer: brak sparaliżowanego celu, na którym Stop nie był jeszcze użyty. Bossowie są odporni. Mana i cooldown bez zmian.')
                        return
                self.current_mana -= mana_cost
                if effective_cooldown > 0:
                    self.start_skill_cooldown_v0364(skill, effective_cooldown, now)

                # v0.35.11 contract retained after the combat-module split:
                # one-hit guard/evade skills protect every living party member
                # standing in the caster's room. Ordinary boost skills remain
                # passive Automatic and are handled before reaching this point.
                if kind == "guard":
                    guard_type = class_type_for_name(self.skill_class_name(skill))
                    buff_mult = self.skill_buff_multiplier(target_type=guard_type)
                    scaled_guard = max(
                        1,
                        int(round(skill.get("guard", 0) * skill_power * buff_mult)),
                    )
                    recipients = self.local_party_buff_recipients_v03511()
                    for session in recipients:
                        session.skill_guard = max(session.skill_guard, scaled_guard)
                    await self.send(
                        f"Drużynowy guard {skill['name']} na Skill Level {skill_level}. "
                        f"{len(recipients)} członków w tej lokacji: następne trafienie każdego "
                        f"zostanie dodatkowo zredukowane o {scaled_guard}."
                    )
                    for session in recipients:
                        if session is not self:
                            await session.send(
                                f"{self.character.name} używa {skill['name']}. "
                                f"Twój następny otrzymany cios zostanie dodatkowo "
                                f"zredukowany o {scaled_guard}."
                            )
                    await self.grant_skill_use_xp(skill)
                    if mana_cost:
                        await self.send(f"Mana: {self.current_mana} z {self.max_mana()}.")
                    if self.combat_mob_key:
                        await self.ensure_realtime_combat()
                    return

                if kind == "evade":
                    recipients = self.local_party_buff_recipients_v03511()
                    for session in recipients:
                        session.skill_evade = True
                    await self.send(
                        f"Drużynowy unik {skill['name']} na Skill Level {skill_level}. "
                        f"{len(recipients)} członków w tej lokacji uniknie swojego "
                        "następnego ataku przeciwnika."
                    )
                    for session in recipients:
                        if session is not self:
                            await session.send(
                                f"{self.character.name} używa {skill['name']}. "
                                "Twój następny atak przeciwnika zostanie automatycznie uniknięty."
                            )
                    await self.grant_skill_use_xp(skill)
                    if self.combat_mob_key:
                        await self.ensure_realtime_combat()
                    return

                # v0.31.7: Engineer authored tool mechanics.
                if skill.get("engineer_tool"):
                    special = str(skill.get("engineer_special", ""))
                    upgraded = self.engineer_tool_is_upgraded_v0317(skill)
                    passive_mult = self.engineer_passive_multiplier_v0317(skill)

                    if special == "upgrade":
                        query = (target_text or "").strip()
                        if not query:
                            active = self.engineer_upgraded_tools_v0317()
                            names = [row["name"] for row in CLASS_SKILLS.get("Inżynier", []) if row.get("id") in active]
                            details=[]
                            for row in CLASS_SKILLS.get("Inżynier", []):
                                if row.get("id") in active:
                                    details.append(f"{row['name']} ({self.engineer_upgrade_effect_text_v0319(row.get('engineer_special',''), True)})")
                            await self.send(
                                f"Upgrade 2.0: sloty {len(active)}/{self.engineer_upgrade_slots_v0317()}. " +
                                ("Ulepszone: " + "; ".join(details) + "." if details else "Brak ulepszonych narzędzi.") +
                                " Użyj: Upgrade <nazwa narzędzia> albo Upgrade reset."
                            )
                            return
                        if normalize_lookup_text(query) in ("reset","clear","wyczysc","wyczyść"):
                            self.server.db.conn.execute("DELETE FROM engineer_tool_upgrades_v0317 WHERE account_id=?",(int(self.account_id),))
                            self.server.db.conn.commit()
                            await self.send("Upgrade: wyczyszczono wszystkie sloty ulepszeń Inżyniera.")
                            await self.grant_skill_use_xp(skill)
                            return
                        candidates=[row for row in CLASS_SKILLS.get("Inżynier", []) if row.get("engineer_tool") and row.get("engineer_special") not in ("upgrade","scanner") and row.get("kind") != "passive"]
                        target=None
                        qn=normalize_lookup_text(query)
                        for row in candidates:
                            if qn in {normalize_lookup_text(row.get("name","")), normalize_lookup_text(row.get("id","")), *[normalize_lookup_text(a) for a in row.get("aliases",[])]}:
                                target=row; break
                        if not target:
                            await self.send("Upgrade: nie rozpoznaję narzędzia Inżyniera do ulepszenia.")
                            return
                        current=self.engineer_upgraded_tools_v0317()
                        if target["id"] in current:
                            await self.send(f"{target['name']} jest już ulepszone.")
                            return
                        if len(current) >= self.engineer_upgrade_slots_v0317():
                            await self.send(f"Brak wolnego slotu Upgrade. Masz {len(current)}/{self.engineer_upgrade_slots_v0317()}. Użyj Upgrade reset albo naucz się Silver Gear / Gold Battery.")
                            return
                        if self.available_recipe_item("engineer_upgrade_kit") <= 0:
                            await self.send("Ulepszenie wymaga 1 Zestawu Upgrade Inżyniera. Wykonaj go przez techcraft zestaw upgrade.")
                            return
                        if not self.consume_recipe_item("engineer_upgrade_kit", 1):
                            await self.send("Nie udało się pobrać Zestawu Upgrade Inżyniera.")
                            return
                        self.server.db.conn.execute("INSERT OR IGNORE INTO engineer_tool_upgrades_v0317(account_id,skill_id) VALUES(?,?)",(int(self.account_id),target["id"]))
                        self.server.db.conn.commit()
                        await self.send(f"Upgrade: {target['name']} zostało ulepszone. Zużyto 1 Zestaw Upgrade Inżyniera. Sloty {len(current)+1}/{self.engineer_upgrade_slots_v0317()}.")
                        await self.grant_skill_use_xp(skill)
                        return

                    if special == "scanner":
                        if not mob:
                            return
                        template=MOB_TEMPLATES[mob.template_id]
                        weaknesses=template.get("weaknesses") or template.get("machine_weaknesses") or ("brak jawnych",)
                        resistances=template.get("resistances") or template.get("machine_resistances") or ("brak jawnych",)
                        await self.send(
                            f"Scanner: {template.get('name',mob.template_id)}. HP {max(0,mob.hp)} z {self.mob_effective_max_hp_v11330(mob, template)}. "
                            f"Typ: {'Machine' if template.get('machine') else template.get('type','organic')}. "
                            f"Ranga: {template.get('rank','normal')}. Słabości: {', '.join(map(str,weaknesses))}. "
                            f"Odporności: {', '.join(map(str,resistances))}."
                        )
                        await self.grant_skill_use_xp(skill)
                        return

                    if special == "debilitator":
                        if not mob:
                            return
                        elements=("fire","ice","lightning","water","holy","dark")
                        count=3 if upgraded else 1
                        picked=random.sample(elements,count)
                        duration=45 if self.engineer_skill_known_v0317("v0317_engineer_kinematics") else 30
                        mob.v0317_vulnerabilities=set(picked)
                        mob.v0317_vulnerability_until=time.time()+duration
                        await self.send(f"Debilitator: {MOB_TEMPLATES[mob.template_id]['name']} otrzymuje słabość: {', '.join(picked)} na {duration} s.")
                        await self.grant_skill_use_xp(skill)
                        return

                    if special == "launcher":
                        alive=[target for target in aoe_mobs if target.alive]
                        if not alive:
                            return
                        hits=6 if upgraded else 4
                        targets=random.choices(alive,k=hits)
                        total=0; defeated=[]; seen=set()
                        for target in targets:
                            if not target.alive: continue
                            before=max(1,target.hp)
                            damage=max(1,before//2)
                            target.hp-=damage; total+=damage
                            name=MOB_TEMPLATES[target.template_id]['name']
                            await self.send(f"Launcher: {name} traci połowę bieżącego HP: {damage}. HP {max(0,target.hp)}.")
                            if target.hp<=0 and target.key not in seen:
                                seen.add(target.key); defeated.append(target)
                        helper_target, _helper_damage = await self.apply_superboss_helper_after_skill_v11192(alive)
                        if helper_target is not None and helper_target.hp <= 0 and helper_target.key not in seen:
                            seen.add(helper_target.key)
                            defeated.append(helper_target)
                        await self.grant_skill_use_xp(skill)
                        await self.send(f"Launcher: {hits} pocisków, łączne obrażenia {total}.")
                        for target in defeated:
                            await self.mob_defeated(target)
                        if any(x.alive for x in alive): await self.ensure_realtime_combat()
                        return

                    if special in ("auto_crossbow","mako_gun","bio_blaster","flash","drill","napalm","noise_blaster","chainsaw","mega_bomb","air_anchor"):
                        # Source Base AP is a learning-point cost, never damage power.
                        # Engineer tool damage is therefore built from the normal
                        # Soulbound offensive core plus Skill Level, Upgrade and passives.
                        base=0
                        upgrade_mult=1.30 if upgraded else 1.0
                        if special in ("drill","chainsaw","air_anchor"): upgrade_mult=1.35 if upgraded else 1.0
                        if special=="mako_gun":
                            element="lightning" if upgraded and mob and MOB_TEMPLATES[mob.template_id].get("machine") else random.choice(("fire","ice","lightning","water","holy","dark"))
                        else:
                            element={"bio_blaster":"bio poison","flash":"holy","napalm":"fire","noise_blaster":"sound"}.get(special,"")
                        if special in ("auto_crossbow","bio_blaster","flash","napalm","noise_blaster","mega_bomb"):
                            targets=[x for x in aoe_mobs if x.alive]
                        else:
                            targets=[mob] if mob else []
                        total=0; defeated=[]; seen=set()
                        for i,target in enumerate(targets):
                            template=MOB_TEMPLATES[target.template_id]
                            # Mega Bomb: full damage main target, reduced splash normally.
                            local_mult=(
                                passive_mult
                                * upgrade_mult
                                * skill_power
                                * self.offensive_skill_damage_multiplier_v11186(
                                    skill, self.offensive_skill_damage_type_v11190(skill)
                                )
                            )
                            if special=="mega_bomb" and i>0 and not upgraded: local_mult*=0.55
                            # Chainsaw can use Demi / upgraded Quarter as a floor effect.
                            if special=="chainsaw":
                                remaining_fraction=0.25 if upgraded else 0.50
                                damage=max(int(self.offensive_skill_core_power_v11185(skill, base)*local_mult), int(max(1,target.hp)*(1.0-remaining_fraction)))
                            else:
                                damage=max(1,int(self.offensive_skill_core_power_v11185(skill, base)*local_mult)+random.randint(-3,3))
                            # Drill bypasses boss defense/protect-shell equivalent.
                            if special!="drill": damage=await self.apply_boss_defense(target,damage)
                            damage=self.v0210_adjust_player_damage(damage)
                            # Debilitator vulnerabilities apply to matching elemental tools.
                            if time.time() < float(getattr(target,"v0317_vulnerability_until",0.0) or 0.0) and element in set(getattr(target,"v0317_vulnerabilities",set()) or set()):
                                damage=int(round(damage*1.50))
                            if time.time() < float(getattr(target,"v0317_oiled_until",0.0) or 0.0) and "fire" in element:
                                damage=int(round(damage*1.25))
                            damage,mnote=v0314_adjust_damage_vs_template(template,damage,element or "physical",skill.get("name",""))
                            damage,_reaction_note_v11339,_reaction_element_v11339=(
                                party_synergy2_apply_hit_v11339(
                                    self,target,self.skill_class_name(skill),
                                    skill.get("name",""),damage,element
                                )
                            )
                            mnote=(mnote or "")+_reaction_note_v11339
                            target.hp-=damage; total+=damage
                            await self.send(f"{skill['name']}: {template['name']} otrzymuje {damage} obrażeń. HP {max(0,target.hp)}.{mnote}")
                            if special=="napalm" and upgraded:
                                duration=45 if self.engineer_skill_known_v0317("v0317_engineer_kinematics") else 30
                                target.v0317_oiled_until=time.time()+duration
                            if special=="bio_blaster":
                                duration=(40 if upgraded else 25) + (15 if self.engineer_skill_known_v0317("v0317_engineer_kinematics") else 0)
                                target.v0319_poison_until=time.time()+duration
                                _effect_core=max(
                                    1,self.offensive_skill_core_power_v11185(skill,0)
                                )
                                target.v0319_poison_power=max(
                                    1,int(_effect_core*(0.12 if upgraded else 0.07))
                                )
                            if special=="flash" and upgraded:
                                target.v0319_blind_until=time.time()+45
                                target.v0319_guard_break_until=time.time()+25
                            if special=="drill" and upgraded:
                                target.v0319_armor_break_until=time.time()+30
                            if special=="noise_blaster" and upgraded:
                                target.v0319_silence_until=time.time()+45
                                target.v0319_slow_until=time.time()+30
                            if special=="chainsaw" and upgraded:
                                target.v0319_hp_leak_until=time.time()+30
                            if special=="air_anchor":
                                target.v0319_air_anchor_until=time.time()+(45 if upgraded else 30)
                                _effect_core=max(
                                    1,self.offensive_skill_core_power_v11185(skill,0)
                                )
                                target.v0319_air_anchor_power=max(
                                    1,int(_effect_core*(0.16 if upgraded else 0.10))
                                )
                            if target.hp<=0 and target.key not in seen:
                                seen.add(target.key); defeated.append(target)
                        helper_target, _helper_damage = await self.apply_superboss_helper_after_skill_v11192(targets)
                        if helper_target is not None and helper_target.hp <= 0 and helper_target.key not in seen:
                            seen.add(helper_target.key)
                            defeated.append(helper_target)
                        await self.grant_skill_use_xp(skill)
                        await self.send(f"{skill['name']}: łączne obrażenia {total}." + (" ULEPSZONE." if upgraded else ""))
                        for target in defeated: await self.mob_defeated(target)
                        if any(x.alive for x in targets if x): await self.ensure_realtime_combat()
                        return


                # v0.31.9: Full authored Mec mechanics from the supplied UOSSMUD ability list.
                if skill.get("mec_authored"):
                    special=str(skill.get("mec_special","")); branch=str(skill.get("mec_branch",""))
                    vmax=self.mec_vmax_active_v0319()
                    if special=="vmax":
                        if vmax:
                            await self.send("V-MAX jest już aktywny."); return
                        if self.mec_overheat_active_v0319():
                            await self.send("V-MAX zablokowany przez Overheat do zakończenia akcji regeneracyjnej."); return
                        # Source confirms WILL influence and Skill Level
                        # increasing duration, but supplies no numeric seconds/curve.
                        # Soulbound therefore uses its documented multi-minute curve:
                        # Skill Level 1->600 gives a 200->600 second base at WILL 175,
                        # while uncapped WILL applies an additional soft multiplier.
                        duration=mec_vmax_duration_seconds(
                            skill_level, self.effective_willpower()
                        )
                        self.v0319_vmax_until=time.time()+duration
                        self.v0319_vmax_support_maintained=bool(support_effect)
                        # V-MAX grants its named beneficial package to the Mec only.
                        # Keep each status explicit so Permanence protects the whole
                        # beneficial set from hostile dispels. No unsourced numeric
                        # Protect/Shell/Regen/Praise/Preach values are fabricated.
                        _vmax_statuses=("protect","shell","haste","regen","preach","praise","permanence")
                        for _status in _vmax_statuses:
                            _status_data={
                                "name":_status.capitalize(),"boost":1.0,
                                "until":self.v0319_vmax_until,"source":"V-MAX",
                                "beneficial":True,"canonical_status":_status,
                            }
                            if _status=="praise":
                                _status_data.update({
                                    "affects":"attack",
                                    "source_effect":"raises_attack_power",
                                    "numeric_source_defined":False,
                                })
                            elif _status=="preach":
                                _status_data.update({
                                    "affects":"magic_attack",
                                    "source_effect":"raises_magic_attack",
                                    "source_stat_influence":["will"],
                                    "level_effect":"increases_duration",
                                    "numeric_source_defined":False,
                                })
                            elif _status=="protect":
                                _status_data.update({
                                    "affects":"incoming_physical_damage",
                                    "source_effect":"reduces_physical_damage_taken",
                                    "source_stat_influence":["will"],
                                    "level_effect":"increases_duration",
                                    "properties":["dispelable","extendable","silenceable"],
                                    "numeric_source_defined":False,
                                })
                            elif _status=="shell":
                                _status_data.update({
                                    "affects":"incoming_magic_damage",
                                    "source_effect":"reduces_magic_damage_taken",
                                    "source_stat_influence":["will"],
                                    "level_effect":"increases_duration",
                                    "properties":["dispelable","extendable","silenceable"],
                                    "numeric_source_defined":False,
                                })
                            elif _status=="regen":
                                _status_data.update({
                                    "affects":"hp",
                                    "source_effect":"periodic_small_hp_heal",
                                    "source_stat_influence":["will"],
                                    "level_effect":"increases_duration",
                                    "properties":["dispelable","extendable","reflectable","silenceable"],
                                    "tick_cadence_source_defined":False,
                                    "heal_amount_source_defined":False,
                                    "numeric_source_defined":False,
                                    "tick_every_rounds":3,
                                    "regen_power":self.regen_tick_power_v11196(skill_level),
                                    "regen_round_counter":0,
                                    "soulbound_balance_adaptation":True,
                                })
                            self.active_skill_buffs["v0319_vmax_"+_status]=_status_data
                        self.active_skill_buffs[skill["id"]]={
                            "name":"V-MAX","boost":1.0,"until":self.v0319_vmax_until,
                            "source":self.character.name,
                        }
                        # Source Haste negates Slow when the target is slowed.
                        if hasattr(self,"v0319_slow_until"):
                            self.v0319_slow_until=0.0
                        await self.send(
                            f"V-MAX aktywny przez {duration} s. Protect, Shell, Haste, Regen, "
                            "Preach, Praise i Permanence działają na Meca; Protect zmniejsza otrzymywane obrażenia fizyczne, "
                            "Shell zmniejsza otrzymywane obrażenia magiczne, Regen okresowo odnawia HP, "
                            "Preach podnosi Magic Attack, Praise podnosi Attack, Haste neguje Slow, "
                            "a Permanence chroni korzystne efekty przed wrogim dispellem. "
                            f"Czas wynika ze Skill Level {skill_level} i WILL {self.effective_willpower()}."
                        )
                        await self.grant_skill_use_xp(skill); return

                    if special in ("cure_beam","heal_beam"):
                        # v1.11.45: Cure Beam is a Will-influenced single-target heal.
                        # Soulbound's Support Effect replaces the old separate support weapon:
                        # it heals slightly more and cleanses Blind + Poison.
                        if special=="cure_beam":
                            target=_cure_beam_target or self
                            amount=self.healing_skill_amount_v11196(skill,target,skill_power)
                            if support_effect:
                                amount=max(
                                    1,
                                    int(round(
                                        amount
                                        * float(
                                            skill.get("support_heal_multiplier",1.20)
                                            or 1.20
                                        )
                                    )),
                                )
                            amount=bounded_skill_heal(skill,target.max_hp(),amount,group=False,support=support_effect)
                            before=target.current_hp
                            target.current_hp=min(
                                target.max_hp(),target.current_hp+amount
                            )
                            actual=target.current_hp-before
                            cleansed=[]
                            if support_effect:
                                for attr,label in (
                                    ("v0319_blind_until","Blind"),
                                    ("v0319_poison_until","Poison"),
                                    ("poison_until","Poison"),
                                ):
                                    if float(getattr(target,attr,0.0) or 0.0)>time.time():
                                        setattr(target,attr,0.0)
                                        if label not in cleansed:
                                            cleansed.append(label)
                            await self.send(
                                f"Cure Beam: {target.character.name} odzyskuje {actual} HP."
                                + (
                                    f" Support Effect usuwa: {', '.join(cleansed)}."
                                    if cleansed
                                    else (
                                        " Support Effect zwiększa leczenie."
                                        if support_effect else ""
                                    )
                                )
                            )
                            if target is not self:
                                await target.send(
                                    f"{self.character.name} używa Cure Beam. "
                                    f"Odzyskujesz {actual} HP."
                                    + (
                                        f" Usunięto: {', '.join(cleansed)}."
                                        if cleansed else ""
                                    )
                                )
                            await self.grant_skill_use_xp(skill)
                            return
                        # v1.11.46: Heal Beam scales with Will + Skill Level.
                        # With Soulbound's Support Effect it heals the whole local party
                        # and receives the enhanced-healing bonus from the source ability.
                        if special=="heal_beam":
                            recipients=list(_heal_beam_targets or [self])
                            total=0
                            healed_targets=0
                            blocked_targets=0
                            for sess in recipients:
                                if sess.closed or not sess.character or sess.current_hp<=0:
                                    continue
                                if superboss_healing_blocked_v11179(sess):
                                    blocked_targets+=1
                                    continue
                                amount=self.healing_skill_amount_v11196(
                                    skill,sess,skill_power
                                )
                                if support_effect:
                                    amount=max(
                                        1,
                                        int(round(
                                            amount
                                            * float(
                                                skill.get(
                                                    "support_heal_multiplier",1.20
                                                ) or 1.20
                                            )
                                        )),
                                    )
                                amount=bounded_skill_heal(skill,sess.max_hp(),amount,group=len(recipients)>1,support=support_effect)
                                before=sess.current_hp
                                sess.current_hp=min(
                                    sess.max_hp(),sess.current_hp+amount
                                )
                                actual=sess.current_hp-before
                                total+=actual
                                healed_targets+=1
                                if sess is not self:
                                    await sess.send(
                                        f"{self.character.name} używa Heal Beam. "
                                        f"Odzyskujesz {actual} HP."
                                    )
                            if support_effect:
                                await self.send(
                                    "Heal Beam — Support Effect: wzmocnione leczenie "
                                    f"całej drużyny, {healed_targets} celów, "
                                    f"łącznie {total} HP."
                                    + (
                                        f" Nullify Healing zablokował {blocked_targets} cel(e)."
                                        if blocked_targets else ""
                                    )
                                )
                            else:
                                target=recipients[0]
                                await self.send(
                                    f"Heal Beam: {target.character.name} odzyskuje "
                                    f"{total} HP."
                                )
                            await self.grant_skill_use_xp(skill)
                            return

                    if special in ("cosmic_rave","shoot_all","starlight_shower","shock_soldier","pop_knight","range_fire","dispose","uzi_punch","laser_spin","area_bomb","maelstrom","shock"):
                        alive=[x for x in aoe_mobs if x.alive]
                        # Area Bomb został już ograniczony do źródłowych
                        # "All Targetted Enemies" przed wspólnym etapem nadawania aggro.
                        # Nie filtrujemy go drugi raz po samych combat_mob_key, bo cele
                        # AoE mogą być legalnie oznaczone także przez istniejące aggro.
                        if not alive: return
                        if special=="cosmic_rave" and vmax:
                            # User-provided UOSS combat log confirms five separate
                            # V-MAX : Cosmic Rave strikes. Resolve the random target
                            # again before every strike so later meteors can retarget
                            # another living enemy if an earlier strike kills its target.
                            targets=[None]*5
                        elif special=="starlight_shower" and not vmax:
                            _engaged=set()
                            if self.combat_mob_key: _engaged.add(self.combat_mob_key)
                            for _sess in (self.server.party_sessions(self.account_id,same_room=self.character.room_id) or [self]):
                                if getattr(_sess,"combat_mob_key",None): _engaged.add(_sess.combat_mob_key)
                            _engaged_alive=[x for x in alive if x.key in _engaged]
                            targets=([mob] if len(_engaged_alive)<=1 and mob else (_engaged_alive or ([mob] if mob else [alive[0]])))
                        elif special=="uzi_punch":
                            # Source target is Random Enemies but supplies no hit count.
                            # Soulbound adaptation: choose a random half of living enemies,
                            # rounded up, with a minimum of one distinct target.
                            _uzi_fraction=max(0.01,min(1.0,float(
                                skill.get("random_target_fraction",0.50) or 0.50
                            )))
                            _uzi_count=max(
                                1,min(len(alive),int((len(alive)*_uzi_fraction)+0.999999))
                            )
                            targets=random.sample(list(alive),_uzi_count)
                        else:
                            targets=list(alive)
                        # Source Base AP never enters damage. The authored Mec AoE core
                        # is driven by Soulbound stats/EQ/Soul Power + Skill Level + protocol.
                        base=0; total=0; defeated=[]; seen=set()
                        _cosmic_hits_v1270=0
                        _mec_damage_type = self.offensive_skill_damage_type_v11190(skill)
                        mult=(
                            skill_power
                            * self.mec_branch_multiplier_v0319(branch, special)
                            * self.offensive_skill_damage_multiplier_v11186(
                                skill, _mec_damage_type
                            )
                        )
                        _uzi_feedback_self_damage=0
                        _dispose_feedback_self_damage=0
                        if special=="dispose":
                            _dispose_feedback_self_damage=max(
                                1,int(round(
                                    max(1,int(self.max_hp()))
                                    * float(
                                        skill.get(
                                            "soulbound_feedback_max_hp_pct",0.08
                                        ) or 0.08
                                    )
                                ))
                            )
                        if special=="uzi_punch":
                            # HP influence is inverse here: the attack becomes stronger
                            # as HP decreases. Attack is primary; Vitality maps to CON as
                            # the declared secondary stat in the shared offensive core.
                            _uzi_max_hp=max(1,int(self.max_hp()))
                            _uzi_current_hp=max(0,int(self.current_hp))
                            _uzi_missing_ratio=max(
                                0.0,min(1.0,(_uzi_max_hp-_uzi_current_hp)/float(_uzi_max_hp))
                            )
                            mult *= 1.0 + _uzi_missing_ratio * float(
                                skill.get("missing_hp_max_damage_bonus",0.75) or 0.75
                            )
                            _uzi_shield=bool(
                                self.server.db.equipped_item(self.account_id,"shield")
                            )
                            if _uzi_shield:
                                mult *= float(
                                    skill.get("shield_damage_multiplier",1.20) or 1.20
                                )
                                await self.send("Uzi Punch: założona tarcza wzmacnia atak.")
                            _uzi_feedback_self_damage=max(
                                1,int(round(
                                    _uzi_max_hp
                                    * float(skill.get("feedback_max_hp_pct",0.12) or 0.12)
                                ))
                            )
                        # Cosmic Rave has a lesser Agility influence. A supplied
                        # UOSS combat log confirms that its V-MAX Random Enemies form
                        # performs five separate strikes. Starlight Shower's V-MAX
                        # numeric damage increase remains unspecified by source.
                        for target in targets:
                            if special=="cosmic_rave" and vmax:
                                _living_random=[candidate for candidate in alive if candidate.alive]
                                if not _living_random:
                                    break
                                target=random.choice(_living_random)
                            if not target or not target.alive: continue
                            template=MOB_TEMPLATES[target.template_id]
                            _local_mult=mult
                            _pop_knight_flying=False
                            if special=="pop_knight" and bool(template.get("flying")):
                                _pop_knight_flying=True
                                _local_mult *= float(
                                    skill.get(
                                        "soulbound_flying_damage_multiplier",1.25
                                    ) or 1.25
                                )
                            if special=="starlight_shower" and len(targets)>1 and not vmax:
                                # Source requires diminishing area damage but does not
                                # publish the numeric falloff. Soulbound therefore uses
                                # an explicit inverse-sqrt target-count adaptation: every
                                # engaged target receives the same reduced hit, while
                                # total output still grows sub-linearly with target count.
                                _local_mult *= 1.0 / (float(len(targets)) ** 0.5)
                            elif special in ("shock_soldier","laser_spin","maelstrom","shock","cosmic_rave") and len(targets)>1 and not (special=="cosmic_rave" and vmax):
                                # Source marks these as Diminishing but does not publish
                                # a numeric curve. Soulbound uses an explicit inverse-
                                # sqrt target-count adaptation so every target receives
                                # the same reduced hit while total output grows sub-linearly.
                                _local_mult *= 1.0 / (float(len(targets)) ** 0.5)
                            damage=max(1,int(self.offensive_skill_core_power_v11185(skill, base)*_local_mult)+random.randint(-6,6))
                            # Shoot-All source is Attack + Critical Hit Chance and
                            # explicitly gains both damage and crit chance in V-MAX.
                            # UOSS supplies no numeric increase, so the 1.25x damage
                            # and +15 percentage-point crit values below are explicit
                            # Soulbound balance adaptation, not claimed source numbers.
                            if special=="shoot_all":
                                _shootall_crit_chance=float(self.critical_chance())
                                if vmax:
                                    damage=max(1,int(round(
                                        damage*float(skill.get("vmax_damage_multiplier",1.25) or 1.25)
                                    )))
                                    _shootall_crit_chance=min(
                                        0.75,
                                        _shootall_crit_chance
                                        + float(skill.get("vmax_critical_chance_bonus",0.15) or 0.15),
                                    )
                                crit=random.random() < _shootall_crit_chance
                                if crit:
                                    damage=max(1,int(round(damage*self.critical_multiplier())))
                            else:
                                damage,crit=self.roll_critical_hit(damage)
                            damage=await self.apply_boss_defense(target,damage); damage=self.v0210_adjust_player_damage(damage)
                            element={"laser_spin":"dark","area_bomb":"fire","maelstrom":"water","shock":"lightning","starlight_shower":"magic"}.get(special,"physical")
                            # Carries Elements is represented through the character's one
                            # Soul Weapon profile; physical remains the safe fallback when
                            # the weapon has no explicit elemental trait.
                            if special in ("pop_knight","shock_soldier","cosmic_rave","range_fire","dispose","shoot_all"):
                                _sw_element=str(getattr(self.character,"soul_weapon_element","") or "").casefold()
                                if _sw_element: element=_sw_element
                            if special=="shock":
                                # Shock is simultaneously Lightning and Dark. Apply both
                                # elemental interactions instead of collapsing it to one.
                                damage,note_light=v0314_adjust_damage_vs_template(template,damage,"lightning",skill.get("name",""))
                                damage,note_dark=v0314_adjust_damage_vs_template(template,damage,"dark",skill.get("name",""))
                                note=(note_light or "")+(note_dark or "")
                                _synergy_element_v11339="lightning"
                            else:
                                damage,note=v0314_adjust_damage_vs_template(template,damage,element,skill.get("name",""))
                                _synergy_element_v11339=element
                            damage,_reaction_note_v11339,_reaction_element_v11339=(
                                party_synergy2_apply_hit_v11339(
                                    self,target,self.skill_class_name(skill),
                                    skill.get("name",""),damage,_synergy_element_v11339
                                )
                            )
                            note=(note or "")+_reaction_note_v11339
                            target.hp-=damage; total+=damage
                            if special=="cosmic_rave" and vmax:
                                _cosmic_hits_v1270+=1
                            _crit_note=" KRYTYK." if crit else ""
                            _vmax_note=" V-MAX." if special=="shoot_all" and vmax else ""
                            _flying_note=(
                                " BONUS przeciw Flying."
                                if special=="pop_knight" and _pop_knight_flying
                                else ""
                            )
                            await self.send(
                                f"{skill['name']}: {template['name']} {damage} obrażeń. "
                                f"HP {max(0,target.hp)}.{note}{_crit_note}{_vmax_note}{_flying_note}"
                            )
                            if target.hp<=0 and target.key not in seen: seen.add(target.key); defeated.append(target)
                        helper_target, _helper_damage = await self.apply_superboss_helper_after_skill_v11192(targets)
                        if helper_target is not None and helper_target.hp <= 0 and helper_target.key not in seen:
                            seen.add(helper_target.key)
                            defeated.append(helper_target)
                        await self.grant_skill_use_xp(skill)
                        if special=="cosmic_rave" and vmax:
                            await self.send(
                                f"Atakujesz Cosmic Rave V-MAX: "
                                f"{_cosmic_hits_v1270} trafień, zadajesz łącznie {total} obrażeń. "
                                f"Pokonani: {len(defeated)}."
                            )
                        else:
                            await self.send(f"{skill['name']}: łączne obrażenia {total}, pokonani {len(defeated)}.")
                        for target in defeated:
                            await self.mob_defeated(target)
                        if special=="dispose" and _dispose_feedback_self_damage:
                            self.current_hp-=int(_dispose_feedback_self_damage)
                            self.queue_mec_feedback_repair_v11154(
                                _dispose_feedback_self_damage
                            )
                            await self.send(
                                f"Dispose Feedback: tracisz "
                                f"{_dispose_feedback_self_damage} HP po całej salwie. "
                                f"Masz {max(0,self.current_hp)} z {self.max_hp()} HP."
                            )
                            if self.current_hp<=0:
                                self._last_death_cause_v11341 = {
                                    "killer": "Feedback Dispose",
                                    "ability": "Dispose Feedback",
                                    "damage": int(_dispose_feedback_self_damage),
                                }
                                await self.die("Feedback Dispose")
                                return
                        if special=="uzi_punch" and _uzi_feedback_self_damage:
                            self.current_hp-=int(_uzi_feedback_self_damage)
                            self.queue_mec_feedback_repair_v11154(_uzi_feedback_self_damage)
                            await self.send(
                                f"Uzi Punch Feedback: tracisz {_uzi_feedback_self_damage} HP. "
                                f"Masz {max(0,self.current_hp)} z {self.max_hp()} HP."
                            )
                            if self.current_hp<=0:
                                self._last_death_cause_v11341 = {
                                    "killer": "Feedback Uzi Punch",
                                    "ability": "Uzi Punch Feedback",
                                    "damage": int(_uzi_feedback_self_damage),
                                }
                                await self.die("Feedback Uzi Punch")
                                return
                        if any(x.alive for x in alive): await self.ensure_realtime_combat()
                        return

                    if special in ("hypno_flash","jammer","logic_bomb"):
                        if not mob: return
                        template=MOB_TEMPLATES[mob.template_id]
                        # Source establishes Will/Skill-Level influence and relative
                        # accuracy/duration changes, but provides no numeric curves or
                        # base durations. Keep these effects source-safe instead of
                        # fabricating hit percentages or seconds.
                        if special=="hypno_flash":
                            # Source: Will; Cleanseable + Extendable; Skill Level
                            # increases Accuracy and Duration; support weapon improves
                            # chance to hit. Numeric curves are explicit Soulbound balance.
                            _hypno_level=max(1,min(SKILL_MAX_LEVEL,int(skill_level)))
                            _hypno_progress=(
                                (_hypno_level-1)/float(max(1,SKILL_MAX_LEVEL-1))
                            )
                            _hypno_will=max(1,int(self.effective_willpower()))
                            _hypno_will_ratio=max(0.01,_hypno_will/175.0)
                            _hypno_accuracy=(
                                float(skill.get("soulbound_base_accuracy",0.55) or 0.55)
                                + _hypno_progress
                                * float(
                                    skill.get("soulbound_skill_accuracy_bonus_max",0.25)
                                    or 0.25
                                )
                                + min(
                                    float(
                                        skill.get(
                                            "soulbound_will_accuracy_bonus_max",0.15
                                        ) or 0.15
                                    ),
                                    0.075*(_hypno_will_ratio ** 0.50),
                                )
                            )
                            if self.mec_support_effect_v11149():
                                _hypno_accuracy += float(
                                    skill.get("soulbound_support_accuracy_bonus",0.10)
                                    or 0.10
                                )
                            _hypno_accuracy=max(
                                0.05,min(
                                    float(skill.get("soulbound_accuracy_cap",0.98) or 0.98),
                                    _hypno_accuracy,
                                )
                            )
                            _hypno_start=max(
                                1,int(skill.get("soulbound_duration_rounds_level1",2) or 2)
                            )
                            _hypno_end=max(
                                _hypno_start,
                                int(skill.get("soulbound_duration_rounds_level600",6) or 6),
                            )
                            _hypno_rounds=max(
                                1,int(round(
                                    _hypno_start
                                    + (_hypno_end-_hypno_start)
                                    * (_hypno_progress ** 0.82)
                                ))
                            )
                            _hypno_rounds += min(
                                int(skill.get("soulbound_will_duration_bonus_max",2) or 2),
                                max(0,int(round((_hypno_will_ratio ** 0.50)-1.0))),
                            )
                            if random.random() < _hypno_accuracy:
                                _existing=max(
                                    0,int(getattr(mob,"v11196_hypno_sleep_rounds",0) or 0)
                                )
                                mob.v11196_hypno_sleep_rounds=_existing+_hypno_rounds
                                mob.v11196_hypno_sleep_cleanseable=True
                                await self.send(
                                    f"Hypno Flash: {template['name']} zasypia na "
                                    f"{mob.v11196_hypno_sleep_rounds} akcji przeciwnika. "
                                    f"Celność: {int(round(_hypno_accuracy*100))} procent."
                                )
                            else:
                                await self.send(
                                    f"Hypno Flash: {template['name']} opiera się Sleep. "
                                    f"Celność: {int(round(_hypno_accuracy*100))} procent."
                                )
                            await self.grant_skill_use_xp(skill)
                            self.combat_mob_key=mob.key
                            await self.server.auto_assist_party_combat(self,mob)
                            await self.ensure_realtime_combat()
                            return
                        if special=="jammer":
                            # Preserve the exact eligible set checked before MP debit.
                            targets=[x for x in _v1200_jammer_targets if x and x.alive]
                            if not targets:
                                return
                            _jammer_level=max(1,min(SKILL_MAX_LEVEL,int(skill_level)))
                            _jammer_progress=(
                                (_jammer_level-1)/float(max(1,SKILL_MAX_LEVEL-1))
                            )
                            _jammer_will=max(1,int(self.effective_willpower()))
                            _jammer_will_ratio=max(0.01,_jammer_will/175.0)
                            _jammer_base_accuracy=(
                                float(skill.get("soulbound_base_accuracy",0.50) or 0.50)
                                + _jammer_progress
                                * float(
                                    skill.get("soulbound_skill_accuracy_bonus_max",0.25)
                                    or 0.25
                                )
                                + min(
                                    float(
                                        skill.get(
                                            "soulbound_will_accuracy_bonus_max",0.15
                                        ) or 0.15
                                    ),
                                    0.075*(_jammer_will_ratio ** 0.50),
                                )
                            )
                            _jammer_start=max(
                                1,int(skill.get("soulbound_duration_rounds_level1",8) or 8)
                            )
                            _jammer_end=max(
                                _jammer_start,
                                int(skill.get("soulbound_duration_rounds_level600",16) or 16),
                            )
                            _jammer_rounds=max(
                                1,int(round(
                                    _jammer_start
                                    + (_jammer_end-_jammer_start)
                                    * (_jammer_progress ** 0.82)
                                ))
                            )
                            _jammer_rounds += min(
                                int(skill.get("soulbound_will_duration_bonus_max",4) or 4),
                                max(0,int(round((_jammer_will_ratio ** 0.50)-1.0))),
                            )
                            _jammer_hits=0
                            _jammer_misses=0
                            _jammer_immune=0
                            for _jam_target in targets:
                                _jam_template=MOB_TEMPLATES[_jam_target.template_id]
                                from systems.boss_companions_v1281 import boss_jammer_immune_v1281
                                if boss_jammer_immune_v1281(_jam_template):
                                    _jammer_immune+=1
                                    await self.send(
                                        f"Jammer: {_jam_template['name']} jest bossem "
                                        "i jest odporny na Stop."
                                    )
                                    if _jam_target.engaged_at<=0:
                                        _jam_target.engaged_at=time.monotonic()
                                    if not _jam_target.engaged_by:
                                        _jam_target.engaged_by=self.character.name
                                    await self.server.auto_assist_party_combat(
                                        self,_jam_target
                                    )
                                    continue
                                # One attempted Jammer per actual paralysis event;
                                # even a resisted attempt cannot be spammed.
                                from systems.summon_ai_v1200 import paralysis_token
                                _jam_target.v1200_jammer_attempted_token=paralysis_token(_jam_target)
                                _jam_accuracy=_jammer_base_accuracy
                                _jam_machine=bool(
                                    _jam_template.get("machine")
                                    or str(
                                        _jam_template.get("creature_type","")
                                    ).casefold()=="machine"
                                )
                                if _jam_machine:
                                    _jam_accuracy += float(
                                        skill.get(
                                            "soulbound_machine_accuracy_bonus",0.15
                                        ) or 0.15
                                    )
                                _jam_accuracy=max(
                                    0.05,min(
                                        float(skill.get("soulbound_accuracy_cap",0.98) or 0.98),
                                        _jam_accuracy,
                                    )
                                )
                                _existing=max(
                                    0,int(
                                        getattr(
                                            _jam_target,
                                            "v11196_jammer_stop_rounds",
                                            0,
                                        ) or 0
                                    )
                                )
                                if _existing > 0:
                                    # Jammer is a one-shot disable, not a duration stacker.
                                    # A target may still be affected by other control states
                                    # (for example Logic Bomb Paralyze), but an active Jammer
                                    # Stop is never refreshed or extended by repeated casts.
                                    await self.send(
                                        f"Jammer: {_jam_template['name']} jest już wyłączony przez Stop. "
                                        "Ponowne użycie nie przedłuża działania."
                                    )
                                elif random.random() < _jam_accuracy:
                                    _jam_target.v11196_jammer_stop_rounds=_jammer_rounds
                                    _jam_target.v11196_jammer_stop_cleanseable=True
                                    _jammer_hits+=1
                                    await self.send(
                                        f"Jammer: {_jam_template['name']} zostaje jednorazowo wyłączony "
                                        f"na {_jammer_rounds} akcji. "
                                        f"Celność {int(round(_jam_accuracy*100))} procent."
                                        + (" Bonus Machine." if _jam_machine else "")
                                    )
                                else:
                                    _jammer_misses+=1
                                    await self.send(
                                        f"Jammer: {_jam_template['name']} opiera się Stop. "
                                        f"Celność {int(round(_jam_accuracy*100))} procent."
                                        + (" Bonus Machine." if _jam_machine else "")
                                    )
                                if _jam_target.engaged_at<=0:
                                    _jam_target.engaged_at=time.monotonic()
                                if not _jam_target.engaged_by:
                                    _jam_target.engaged_by=self.character.name
                                await self.server.auto_assist_party_combat(
                                    self,_jam_target
                                )
                            await self.send(
                                f"Jammer: {_jammer_hits} celów zatrzymanych, "
                                f"{_jammer_misses} oparło się, "
                                f"{_jammer_immune} Super Bossów odpornych na Stop."
                                + (
                                    " Support weapon obejmuje wszystkich przeciwników."
                                    if (
                                        support_effect
                                        and self.offensive_aoe_enabled_v11120()
                                    ) else (
                                        " AoE jest wyłączone — Support Effect pozostaje na jednym celu."
                                        if support_effect else ""
                                    )
                                )
                            )
                            await self.grant_skill_use_xp(skill)
                            self.combat_mob_key=mob.key
                            await self.ensure_realtime_combat()
                            return
                        machine=bool(
                            template.get("machine")
                            or str(template.get("creature_type","")).casefold()=="machine"
                        )
                        _logic_level=max(1,min(SKILL_MAX_LEVEL,int(skill_level)))
                        _logic_progress=(
                            (_logic_level-1)/float(max(1,SKILL_MAX_LEVEL-1))
                        )
                        _logic_will=max(1,int(self.effective_willpower()))
                        _logic_will_ratio=max(0.01,_logic_will/175.0)
                        _logic_accuracy=(
                            float(skill.get("soulbound_base_accuracy",0.45) or 0.45)
                            + _logic_progress
                            * float(
                                skill.get("soulbound_skill_accuracy_bonus_max",0.30)
                                or 0.30
                            )
                            + min(
                                float(
                                    skill.get(
                                        "soulbound_will_accuracy_bonus_max",0.15
                                    ) or 0.15
                                ),
                                0.075*(_logic_will_ratio ** 0.50),
                            )
                        )
                        if machine:
                            _logic_accuracy += float(
                                skill.get("soulbound_machine_accuracy_bonus",0.15)
                                or 0.15
                            )
                        _logic_accuracy=max(
                            0.05,min(
                                float(skill.get("soulbound_accuracy_cap",0.98) or 0.98),
                                _logic_accuracy,
                            )
                        )
                        _logic_start=max(
                            1,int(skill.get("soulbound_duration_rounds_level1",3) or 3)
                        )
                        _logic_end=max(
                            _logic_start,
                            int(skill.get("soulbound_duration_rounds_level600",10) or 10),
                        )
                        _logic_rounds=max(
                            1,int(round(
                                _logic_start
                                + (_logic_end-_logic_start)
                                * (_logic_progress ** 0.82)
                            ))
                        )
                        _logic_rounds += min(
                            int(skill.get("soulbound_will_duration_bonus_max",2) or 2),
                            max(0,int(round((_logic_will_ratio ** 0.50)-1.0))),
                        )
                        if random.random() < _logic_accuracy:
                            _logic_effects={"paralyze","silence","slow"}
                            if support_effect:
                                _logic_effects.update({"blind","curse","immobilize"})
                            _existing=max(
                                0,int(getattr(mob,"v11196_logic_bomb_rounds",0) or 0)
                            )
                            _existing_effects=set(
                                getattr(mob,"v11196_logic_bomb_effects",set()) or set()
                            )
                            mob.v11196_logic_bomb_rounds=_existing+_logic_rounds
                            mob.v1200_logic_paralyze_token=int(getattr(mob,'v1200_logic_paralyze_token',0) or 0)+1
                            mob.v11196_logic_bomb_effects=_existing_effects|_logic_effects
                            mob.v11196_logic_bomb_cleanseable=True
                            mob.v11196_logic_paralyze_skip_chance=float(
                                skill.get("soulbound_paralyze_skip_chance",0.50) or 0.50
                            )
                            mob.v11196_logic_slow_skip_every_actions=max(
                                2,int(skill.get("soulbound_slow_skip_every_actions",2) or 2)
                            )
                            mob.v11196_logic_blind_miss_chance=float(
                                skill.get("soulbound_blind_miss_chance",0.35) or 0.35
                            )
                            mob.v11196_logic_curse_damage_multiplier=float(
                                skill.get("soulbound_curse_damage_multiplier",0.80) or 0.80
                            )
                            await self.send(
                                f"Logic Bomb trafia {template['name']}. "
                                f"Statusy: {', '.join(sorted(mob.v11196_logic_bomb_effects))}. "
                                f"Czas: {mob.v11196_logic_bomb_rounds} akcji. "
                                f"Celność: {int(round(_logic_accuracy*100))} procent."
                                + (" Bonus Machine." if machine else "")
                            )
                        else:
                            await self.send(
                                f"Logic Bomb: {template['name']} odpiera wirusa. "
                                f"Celność: {int(round(_logic_accuracy*100))} procent."
                                + (" Bonus Machine." if machine else "")
                            )
                        if mob.engaged_at<=0:
                            mob.engaged_at=time.monotonic()
                        if not mob.engaged_by:
                            mob.engaged_by=self.character.name
                        await self.server.auto_assist_party_combat(self,mob)
                        await self.grant_skill_use_xp(skill)
                        self.combat_mob_key=mob.key
                        await self.ensure_realtime_combat()
                        return

                    if special=="satellite_linker" and mob:
                        # Source: one enemy, Attack + Wisdom, repeated minor laser
                        # damage over a short period; higher Skill Level extends duration.
                        # Source gives no numeric seconds/tick/cadence, so Soulbound
                        # uses the documented owner-round adaptation from metadata.
                        _satellite_rounds=self.satellite_linker_duration_rounds_v11196(
                            skill_level,skill
                        )
                        self.v11196_satellite_linker={
                            "target_key":mob.key,
                            "remaining_rounds":_satellite_rounds,
                            "skill_level":skill_level,
                        }
                        template=MOB_TEMPLATES[mob.template_id]
                        await self.send(
                            f"Satellite Linker: bity otaczają {template['name']} na "
                            f"{_satellite_rounds} rund."
                        )
                        await self.grant_skill_use_xp(skill)
                        self.combat_mob_key=mob.key
                        await self.server.auto_assist_party_combat(self,mob)
                        await self.ensure_realtime_combat()
                        return
                    if special=="tiger_rampage" and mob:
                        # v1.11.50: two heavy blows. One Soul Weapon replaces the
                        # original melee-weapon gate; its element is carried by both hits.
                        template=MOB_TEMPLATES[mob.template_id]
                        # Source Base AP 1800 is AP metadata only, never damage power.
                        # Total two-hit power comes from the normal Soulbound combat core.
                        base=0
                        mult=(
                            skill_power
                            * self.mec_branch_multiplier_v0319("melee", "tiger_rampage")
                            * self.offensive_skill_damage_multiplier_v11186(skill, "physical")
                        )
                        total=0
                        _element=str(getattr(self.character,"soul_weapon_element","") or "physical").casefold()
                        for _hit in range(2):
                            if not mob.alive: break
                            damage=max(1,int((self.offensive_skill_core_power_v11185(skill, base)*mult)/2.0)+random.randint(-6,6))
                            damage,crit=self.roll_critical_hit(damage)
                            damage=await self.apply_boss_defense(mob,damage); damage=self.v0210_adjust_player_damage(damage)
                            damage,note=v0314_adjust_damage_vs_template(template,damage,_element,skill.get("name","Tiger Rampage"))
                            damage,_reaction_note_v11339,_reaction_element_v11339=(
                                party_synergy2_apply_hit_v11339(
                                    self,mob,self.skill_class_name(skill),
                                    skill.get("name","Tiger Rampage"),damage,_element
                                )
                            )
                            note=(note or "")+_reaction_note_v11339
                            mob.hp-=damage; total+=damage
                            await self.send(f"Tiger Rampage: {template['name']} otrzymuje {damage} obrażeń. HP {max(0,mob.hp)}.{note}")
                        broke=False
                        # Source confirms a chance to lower both physical and magical
                        # defense and marks the effect Extendable. UOSS gives no numeric
                        # proc chance, duration or reduction amount, so the values below
                        # are explicit Soulbound balance metadata.
                        if mob.hp > 0 and random.random() < float(
                            skill.get("soulbound_defense_break_proc_chance",0.35) or 0.35
                        ):
                            _break_rounds=max(
                                1,int(skill.get("soulbound_defense_break_rounds",4) or 4)
                            )
                            _existing=max(
                                0,int(
                                    getattr(
                                        mob,"v11196_tiger_defense_break_rounds",0
                                    ) or 0
                                )
                            )
                            mob.v11196_tiger_defense_break_rounds=_existing+_break_rounds
                            mob.v11196_tiger_defense_break_damage_multiplier=max(
                                1.0,
                                float(
                                    skill.get(
                                        "soulbound_defense_break_damage_multiplier",
                                        1.15,
                                    ) or 1.15
                                ),
                            )
                            broke=True
                            await self.send(
                                f"Tiger Rampage uszkadza fizyczną i magiczną obronę "
                                f"{template['name']}. Pozostało "
                                f"{mob.v11196_tiger_defense_break_rounds} akcji osłabienia."
                            )
                        if mob.hp > 0:
                            await self.apply_superboss_helper_after_skill_v11192([mob])
                        await self.grant_skill_use_xp(skill)
                        await self.send(
                            f"Tiger Rampage: 2 ciężkie trafienia, łącznie {total} obrażeń."
                            + (
                                " Obrona fizyczna i magiczna celu spada."
                                if broke else
                                " Obrona celu wytrzymuje uderzenie."
                            )
                        )
                        if mob.hp<=0: await self.mob_defeated(mob)
                        else: await self.ensure_realtime_combat()
                        return
                    if special=="magnify":
                        # Source contract: Attack + Wisdom single-target overload.
                        # Skill Level and Wisdom reduce systems-failure chance; failure
                        # causes weapon Overheat/reboot. UOSS gives no numeric curve or
                        # reboot duration, so the values below are explicit Soulbound
                        # balance metadata, not claimed source numbers.
                        if self.mec_overheat_active_v0319():
                            _recovered=self.mec_finish_overheat_recovery_v0319()
                            await self.send(
                                "Magnify: ta akcja zostaje zużyta na reboot broni. "
                                + ("Overheat zakończony; następne użycie Magnify jest możliwe."
                                   if _recovered else
                                   "Broń nadal pozostaje w Overheat.")
                            )
                            return
                        _magnify_level=max(1,min(SKILL_MAX_LEVEL,int(skill_level)))
                        _magnify_progress=(
                            (_magnify_level-1)/float(max(1,SKILL_MAX_LEVEL-1))
                        )
                        _magnify_wis=max(1,int(self.effective_intelligence()))
                        _magnify_wis_ratio=max(0.01,_magnify_wis/175.0)
                        _magnify_failure=(
                            float(skill.get("soulbound_failure_base_chance",0.35) or 0.35)
                            - _magnify_progress
                            * float(
                                skill.get(
                                    "soulbound_skill_failure_reduction_max",0.20
                                ) or 0.20
                            )
                            - min(
                                float(
                                    skill.get(
                                        "soulbound_wisdom_failure_reduction_max",0.12
                                    ) or 0.12
                                ),
                                float(
                                    skill.get(
                                        "soulbound_wisdom_failure_reduction_anchor",0.06
                                    ) or 0.06
                                ) * (_magnify_wis_ratio ** 0.50),
                            )
                        )
                        _magnify_failure=max(
                            float(skill.get("soulbound_failure_chance_floor",0.02) or 0.02),
                            min(0.95,_magnify_failure),
                        )
                        if random.random() < _magnify_failure:
                            self.v0319_overheat_recovery_pending=True
                            await self.send(
                                f"Magnify: SYSTEMS FAILURE. Broń przechodzi w Overheat/reboot. "
                                f"Ryzyko awarii przy tym użyciu: "
                                f"{int(round(_magnify_failure*100))} procent."
                            )
                        else:
                            await self.send(
                                f"Magnify: przeciążenie stabilne. Ryzyko awarii przy tym użyciu: "
                                f"{int(round(_magnify_failure*100))} procent."
                            )
                    # Other single-target Mec attacks continue through the normal Soulbound damage handler below.

                    # Plural Slash Agility scaling is applied to this use only in the
                    # normal damage calculation below; never mutate the shared skill row.

                if kind == "regen":
                    target=_regen_target or self
                    # UOSS does not expose the exact cadence, HP/tick or seconds.
                    # Soulbound adaptation: small WILL-based pulse every 3 owner
                    # combat rounds, with 30->90 s duration from Skill Level 1->600.
                    _regen_duration=int(round(self.regen_duration_seconds_v11196(skill_level)
                        * role_evolution(skill, skill_level, self.character.soul_level, "regen_duration")))
                    _regen_power=int(round(self.regen_tick_power_v11196(skill_level)
                        * role_evolution(skill, skill_level, self.character.soul_level, "regen_tick")))
                    target.active_skill_buffs["priest_regen"]={
                        "name":"Regen","boost":1.0,
                        "until":time.time()+_regen_duration,
                        "source":self.character.name,"beneficial":True,
                        "canonical_status":"regen",
                        "source_effect":"periodic_small_hp_heal",
                        "source_stat_influence":["will"],
                        "source_duration_scales_with_level":True,
                        "properties":["dispelable","extendable","reflectable","silenceable"],
                        "tick_cadence_source_defined":False,
                        "heal_amount_source_defined":False,
                        "base_duration_source_defined":False,
                        "tick_every_rounds":3,
                        "regen_power":_regen_power,
                        "regen_round_counter":0,
                        "soulbound_balance_adaptation":True,
                    }
                    await self.grant_skill_use_xp(skill)
                    await self.send(
                        f"Regen: {target.character.name} otrzymuje okresową regenerację "
                        f"na {_regen_duration} s. Soulbound: impuls co 3 rundy; "
                        "dokładne liczby UOSS nie są dostępne."
                    )
                    if target is not self:
                        await target.send(
                            f"{self.character.name} nakłada na ciebie Regen na {_regen_duration} s."
                        )
                    if self.combat_mob_key: await self.ensure_realtime_combat()
                    return

                if kind == "heal":
                    # Zwykły heal pozostaje single-target. Jawny cel wskazuje
                    # konkretnego żywego sojusznika; bez celu zachowujemy wygodny
                    # wybór najbardziej rannego żywego członka lokalnej drużyny.
                    target=_generic_heal_target
                    if target is None:
                        await self.send(
                            f"{skill['name']}: brak prawidłowego celu leczenia."
                        )
                        return
                    target_max = target.max_hp()
                    heal = self.healing_skill_amount_v11196(skill,target,skill_power)
                    before = target.current_hp
                    target.current_hp = min(target_max, target.current_hp + heal)
                    actual = target.current_hp - before
                    if target is self:
                        await self.send(
                            f"Używasz {skill['name']} na Skill Level {skill_level}. "
                            f"Odzyskujesz {actual} HP. Masz teraz {target.current_hp} z {target_max} HP."
                        )
                    else:
                        await target.send(
                            f"{self.character.name} używa {skill['name']} na tobie. "
                            f"Odzyskujesz {actual} HP. Masz {target.current_hp} z {target_max} HP."
                        )
                        await self.send(
                            f"Używasz {skill['name']} na {target.character.name}. "
                            f"Przywrócono {actual} HP."
                        )
                    await self.server.party_nearby_broadcast(
                        self,
                        f"{self.character.name}: {skill['name']} leczy {target.character.name} za {actual} HP.",
                        exclude=[self, target],
                        detail="normal",
                        history_category="combat",
                    )
                    if self.character.racial_healing_bonus_percent() > 0:
                        await self.send(
                            f"Bonus rasy {self.character.race}: "
                            f"+{self.character.racial_healing_bonus_percent()} procent mocy leczenia."
                        )
                    class_heal_bonus = int(
                        round((self.character.class_healing_multiplier() - 1.0) * 100)
                    )
                    if class_heal_bonus > 0:
                        await self.send(
                            f"Bonus aktywnych klas: +{class_heal_bonus} procent "
                            "mocy leczenia."
                        )
                    await self.grant_skill_use_xp(skill)
                    if mana_cost:
                        await self.send(f"Mana: {self.current_mana} z {self.max_mana()}.")
                    if self.combat_mob_key:
                        await self.ensure_realtime_combat()
                    return

                if kind == "aoe_damage":
                    aoe_class_type = self.offensive_skill_damage_type_v11190(skill)
                    multiplier = self.offensive_skill_damage_multiplier_v11186(skill, aoe_class_type) * skill_power
                    core_power = self.offensive_skill_core_power_v11185(skill)
                    await self.send(
                        f"Używasz {skill['name']} na Skill Level {skill_level}. "
                        f"Cele w lokacji: {len(aoe_mobs)}."
                    )
                    defeated, survivors = [], []
                    total_damage = 0
                    critical_hits = 0
                    for target in list(aoe_mobs):
                        if not target.alive:
                            continue
                        template = MOB_TEMPLATES[target.template_id]
                        damage = max(1, int(core_power * multiplier) + random.randint(-2, 3))
                        damage, critical = self.roll_critical_hit(damage)
                        if critical:
                            self.record_social_record_v03051("biggest_crit", damage)
                            critical_hits += 1
                        damage = await self.apply_boss_defense(target, damage)
                        damage = self.v0210_adjust_player_damage(damage)
                        _skill_element_v11339 = skill_element_v11339(
                            self.skill_class_name(skill), skill.get("name",""), ""
                        )
                        _typed_hit_v11339 = _skill_element_v11339 or aoe_class_type
                        damage, machine_note = v0314_adjust_damage_vs_template(
                            template, damage, _typed_hit_v11339, skill.get("name", "")
                        )
                        damage,_reaction_note_v11339,_reaction_element_v11339=(
                            party_synergy2_apply_hit_v11339(
                                self,target,self.skill_class_name(skill),
                                skill.get("name",""),damage,_skill_element_v11339
                            )
                        )
                        machine_note=(machine_note or "")+_reaction_note_v11339
                        # 1.80.0: limited cross-attack elemental reactions also
                        # work for existing AoE spells, without changing base XP.
                        if damage>0 and _skill_element_v11339:
                            damage+=await self._v1800_elemental_reaction(target,_skill_element_v11339,damage)
                        target.hp -= damage
                        total_damage += damage
                        marker = " Krytyk." if critical else ""
                        await self.send(f"{template['name']}: {damage} obrażeń.{marker} HP {max(0, target.hp)} z {self.mob_effective_max_hp_v11330(target, template)}.")
                        (defeated if target.hp <= 0 else survivors).append(target)
                    helper_target, _helper_damage = await self.apply_superboss_helper_after_skill_v11192(survivors)
                    if helper_target is not None and helper_target.hp <= 0:
                        if helper_target not in defeated:
                            defeated.append(helper_target)
                        survivors = [target for target in survivors if target.key != helper_target.key]
                    await self.grant_skill_use_xp(skill)
                    if mana_cost:
                        await self.send(f"Mana: {self.current_mana} z {self.max_mana()}.")
                    await self.send(f"{skill['name']}: łączne obrażenia {total_damage}, pokonani przeciwnicy {len(defeated)}.")
                    _party_aoe = (
                        f"{self.character.name}: {skill['name']}, {total_damage} obrażeń łącznie, "
                        f"cele {len(aoe_mobs)}, pokonani {len(defeated)}"
                    )
                    if critical_hits:
                        _party_aoe += f", krytyki {critical_hits}"
                    await self.server.party_combat_broadcast(self, _party_aoe + ".")
                    for target in defeated:
                        owner_name = aoe_reward_owner.get(target.key)
                        reward_session = (
                            self.server.find_character_session(owner_name)
                            if owner_name and owner_name != self.character.name
                            else self
                        )
                        if (
                            reward_session is None
                            or reward_session.closed
                            or not reward_session.character
                            or reward_session.character.room_id != self.character.room_id
                        ):
                            reward_session = self
                        await reward_session.mob_defeated(target)
                    counter = next(
                        (target for target in survivors
                         if target.alive and self.server.engagement_allowed(self, target)),
                        None,
                    )
                    if counter:
                        self.combat_mob_key = counter.key
                        # v1.11.6: Area rozpoczyna wspólną walkę tak samo jak
                        # zwykły atak. Dotyczy to także kierunku członek -> lider.
                        await self.server.auto_assist_party_combat(self, counter)
                        await self.ensure_realtime_combat()
                    elif self.combat_mob_key and not self.server.engagement_allowed(
                        self, self.server.world.mobs.get(self.combat_mob_key)
                    ):
                        self.combat_mob_key = None
                    return

                template = MOB_TEMPLATES[mob.template_id]
                skill_class_type = self.offensive_skill_damage_type_v11190(skill)
                multiplier = self.offensive_skill_damage_multiplier_v11186(skill, skill_class_type) * skill_power
                core_power = self.offensive_skill_core_power_v11185(skill)
                # v1.11.7: wszystkie ofensywne skille Meca korzystają z pasywnej
                # specjalizacji swojej gałęzi. Wcześniej branch multiplier działał
                # głównie w dedykowanej ścieżce AoE, a single-target wpadający do
                # wspólnego handlera omijał Protocol/Mastery.
                if skill.get("mec_authored") and skill.get("mec_branch") in {
                    "melee", "ranged", "feedback", "magic"
                }:
                    multiplier *= self.mec_branch_multiplier_v0319(
                        str(skill.get("mec_branch")), str(skill.get("mec_special",""))
                    )

                _mec_feedback_self_damage=0
                _mec_damage_override=None
                _mec_disable_critical=False
                _mec_compress_missed=False
                _mec_percent_damage_exact=False
                if skill.get("mec_authored"):
                    _mec_special=str(skill.get("mec_special",""))
                    if _mec_special=="compress":
                        # Source contract: percentage damage based on target HP.
                        # Vitality/HP influence compression power, Skill Level raises
                        # Accuracy, full HP and a shield improve compression power.
                        # UOSS supplies no numeric formula, so all values below are
                        # explicit Soulbound balance metadata.
                        _compress_max_hp=max(1,int(self.max_hp()))
                        _compress_current_hp=max(0,int(self.current_hp))
                        _compress_hp_ratio=max(
                            0.0,min(1.0,_compress_current_hp/float(_compress_max_hp))
                        )
                        _compress_vit=max(1,int(self.effective_constitution()))
                        _compress_vit_ratio=max(0.01,_compress_vit/175.0)
                        _compress_level=max(1,min(SKILL_MAX_LEVEL,int(skill_level)))
                        _compress_progress=(
                            (_compress_level-1)/float(max(1,SKILL_MAX_LEVEL-1))
                        )
                        _compress_accuracy=(
                            float(skill.get("base_accuracy",0.65) or 0.65)
                            + _compress_progress
                            * float(skill.get("skill_level_accuracy_bonus_max",0.30) or 0.30)
                            + min(
                                0.10,
                                float(skill.get("vitality_accuracy_bonus_anchor",0.05) or 0.05)
                                * (_compress_vit_ratio ** 0.50),
                            )
                        )
                        _compress_accuracy=max(0.05,min(0.98,_compress_accuracy))
                        _compress_pct=float(
                            skill.get("base_target_current_hp_pct",0.20) or 0.20
                        )
                        if _compress_hp_ratio>=0.999999:
                            _compress_pct += float(
                                skill.get("full_hp_damage_pct_bonus",0.10) or 0.10
                            )
                        _compress_shield=bool(
                            self.server.db.equipped_item(self.account_id,"shield")
                        )
                        if _compress_shield:
                            _compress_pct += float(
                                skill.get("shield_damage_pct_bonus",0.10) or 0.10
                            )
                            await self.send(
                                "Compress: założona tarcza zwiększa siłę kompresji."
                            )
                        _compress_pct += min(
                            0.15,
                            float(skill.get("vitality_damage_pct_anchor",0.05) or 0.05)
                            * (_compress_vit_ratio ** 0.50),
                        )
                        _compress_pct=min(
                            float(skill.get("max_target_current_hp_pct",0.60) or 0.60),
                            max(0.01,_compress_pct),
                        )
                        _mec_disable_critical=True
                        _mec_percent_damage_exact=True
                        if random.random() < _compress_accuracy:
                            _mec_damage_override=max(
                                1,int(round(max(1,int(mob.hp))*_compress_pct))
                            )
                            await self.send(
                                f"Compress trafia. Siła kompresji: "
                                f"{int(round(_compress_pct*100))} procent bieżącego HP celu. "
                                f"Celność: {int(round(_compress_accuracy*100))} procent."
                            )
                        else:
                            _mec_damage_override=0
                            _mec_compress_missed=True
                            await self.send(
                                f"Compress nie trafia. Celność: "
                                f"{int(round(_compress_accuracy*100))} procent."
                            )
                        _mec_feedback_self_damage=max(
                            1,int(round(
                                _compress_max_hp
                                * float(skill.get("feedback_max_hp_pct",0.08) or 0.08)
                            ))
                        )
                    elif _mec_special=="destroy":
                        # Source contract: Attack + Vitality + HP, with power rising
                        # as HP falls. Shield improves damage. Numeric coefficients
                        # are not supplied by UOSS, so these are explicit Soulbound
                        # balance values recorded in skill metadata.
                        _destroy_max_hp=max(1,int(self.max_hp()))
                        _destroy_current_hp=max(0,int(self.current_hp))
                        _destroy_missing_ratio=max(
                            0.0,min(
                                1.0,
                                (_destroy_max_hp-_destroy_current_hp)
                                / float(_destroy_max_hp),
                            )
                        )
                        multiplier *= 1.0 + _destroy_missing_ratio * float(
                            skill.get("missing_hp_max_damage_bonus",0.50) or 0.50
                        )
                        _shield_equipped=bool(
                            self.server.db.equipped_item(self.account_id,"shield")
                        )
                        if _shield_equipped:
                            multiplier *= float(
                                skill.get("shield_damage_multiplier",1.10) or 1.10
                            )
                            await self.send("Destroy: założona tarcza wzmacnia atak.")
                        _mec_feedback_self_damage=max(
                            1,int(round(
                                _destroy_max_hp
                                * float(skill.get("feedback_max_hp_pct",0.06) or 0.06)
                            ))
                        )
                    elif _mec_special=="crush":
                        # Source contract: raw attack power is the difference between
                        # max HP and current HP, capped by experience/Character Level;
                        # Skill Level raises the maximum possible damage and a shield
                        # increases that capacity. The source supplies no numeric curve.
                        _missing_hp=max(0,int(self.max_hp())-int(self.current_hp))
                        _capacity=(
                            int(self.character.character_level)
                            * int(skill.get("capacity_per_character_level",100) or 100)
                            + int(skill_level)
                            * int(skill.get("capacity_per_skill_level",25) or 25)
                        )
                        _shield_equipped=bool(
                            self.server.db.equipped_item(self.account_id,"shield")
                        )
                        if _shield_equipped:
                            _capacity=max(
                                1,int(round(
                                    _capacity
                                    * float(skill.get("shield_capacity_multiplier",1.25) or 1.25)
                                ))
                            )
                            await self.send("Crush: założona tarcza zwiększa limit obrażeń.")
                        _source_crush_damage=min(_missing_hp,max(0,_capacity))
                        _crush_external_mult=(
                            self.offensive_skill_damage_multiplier_v11186(
                                skill,skill_class_type
                            )
                            * self.mec_branch_multiplier_v0319("feedback", "crush")
                        )
                        _mec_damage_override=max(
                            0,int(round(_source_crush_damage*_crush_external_mult))
                        )
                        if _source_crush_damage>0:
                            _mec_feedback_self_damage=max(
                                1,int(round(
                                    _source_crush_damage
                                    * float(skill.get("feedback_source_damage_pct",0.15) or 0.15)
                                ))
                            )
                    elif _mec_special=="robo_tackle":
                        # Source contract: HP before use + Vitality + Attack determine
                        # damage. Lower current HP means lower power; a shield improves
                        # damage; V-MAX raises both attack power and Feedback.
                        #
                        # UOSS supplies no numeric coefficients. These are explicit
                        # Soulbound balance values, intentionally below Kamikaze Crush.
                        _hp_before=max(1,int(self.current_hp))
                        _hp_power_ratio=float(
                            skill.get("current_hp_power_ratio",0.12) or 0.12
                        )
                        core_power += max(0,int(round(_hp_before*_hp_power_ratio)))
                        _shield_equipped=bool(
                            self.server.db.equipped_item(self.account_id,"shield")
                        )
                        if _shield_equipped:
                            multiplier *= float(
                                skill.get("shield_damage_multiplier",1.15) or 1.15
                            )
                            await self.send("Robo Tackle: założona tarcza wzmacnia atak.")
                        if vmax:
                            multiplier *= float(
                                skill.get("vmax_damage_multiplier",1.20) or 1.20
                            )
                        _feedback_pct=float(
                            skill.get(
                                "vmax_feedback_current_hp_pct" if vmax else "feedback_current_hp_pct",
                                0.25 if vmax else 0.10,
                            )
                            or (0.25 if vmax else 0.10)
                        )
                        _mec_feedback_self_damage=max(
                            1,int(round(_hp_before*_feedback_pct))
                        )
                        if vmax:
                            await self.send(
                                "Robo Tackle: V-MAX zwiększa moc ataku i obrażenia Feedback."
                            )
                    elif _mec_special=="kamikaze_crush":
                        # Source contract: HP before use + Vitality + Attack determine
                        # damage; lower current HP means lower power. A shield improves
                        # damage, while V-MAX raises both attack power and Feedback.
                        #
                        # UOSS supplies no numeric coefficients. The values below are
                        # explicit Soulbound balance adaptations recorded in metadata,
                        # not claimed source numbers.
                        _hp_before=max(1,int(self.current_hp))
                        _hp_power_ratio=float(skill.get("current_hp_power_ratio",0.20) or 0.20)
                        core_power += max(0,int(round(_hp_before*_hp_power_ratio)))
                        _shield_equipped=bool(
                            self.server.db.equipped_item(self.account_id,"shield")
                        )
                        if _shield_equipped:
                            multiplier *= float(skill.get("shield_damage_multiplier",1.20) or 1.20)
                        if vmax:
                            multiplier *= float(skill.get("vmax_damage_multiplier",1.30) or 1.30)
                        _feedback_pct=float(
                            skill.get(
                                "vmax_feedback_current_hp_pct" if vmax else "feedback_current_hp_pct",
                                0.45 if vmax else 0.20,
                            )
                            or (0.45 if vmax else 0.20)
                        )
                        _mec_feedback_self_damage=max(
                            1,int(round(_hp_before*_feedback_pct))
                        )
                        if _shield_equipped:
                            await self.send("Kamikaze Crush: założona tarcza wzmacnia atak.")
                        if vmax:
                            await self.send("Kamikaze Crush: V-MAX zwiększa moc ataku i obrażenia Feedback.")

                if kind == "execute":
                    hp_ratio = mob.hp / max(1, self.mob_effective_max_hp_v11330(mob, template))
                    execute_threshold = v0863_execute_threshold(template)
                    if hp_ratio <= execute_threshold:
                        multiplier *= min(2.0, float(skill.get("execute_mult", 1.5)))
                        await self.send(
                            f"Egzekucyjny próg aktywny: przeciwnik ma nie więcej niż "
                            f"{int(round(execute_threshold * 100))} procent HP."
                        )

                if _mec_damage_override is not None:
                    damage=max(0,int(_mec_damage_override))
                    if damage>0 and not _mec_disable_critical:
                        damage, critical = self.roll_critical_hit(damage)
                    else:
                        critical=False
                else:
                    # v83: a single tested source primitive shared with the detached
                    # dawny edytor arena. Do not change Mec, execute or advanced paths.
                    if kind == "damage" and not skill.get("mec_authored"):
                        from systems.uoss_plain_skill_shared_v8300 import plain_skill_damage_roll
                        damage, critical = plain_skill_damage_roll(self, core_power, multiplier)
                    else:
                        damage = max(1, int(core_power * multiplier) + random.randint(-2, 3))
                        damage, critical = self.roll_critical_hit(damage)
                if critical:
                    self.record_social_record_v03051("biggest_crit", damage)
                    if (
                        skill.get("mec_authored")
                        and str(skill.get("mec_special",""))=="crosshair"
                    ):
                        await self.send(
                            f"TRAFIENIE KRYTYCZNE umiejętnością Crosshair! "
                            f"Szansa krytyka: "
                            f"{int(round(self.critical_chance() * 100))} procent."
                        )
                    else:
                        await self.send(
                            f"TRAFIENIE KRYTYCZNE umiejętnością "
                            f"{skill['name']}! Zręczność "
                            f"{self.effective_dexterity()}. "
                            f"Szansa: "
                            f"{int(round(self.critical_chance() * 100))} procent."
                        )
                if damage>0 and not _mec_percent_damage_exact:
                    damage = await self.apply_boss_defense(mob, damage)
                    damage = self.v0210_adjust_player_damage(damage)
                    _damage_element="physical" if skill_class_type == "physical" else "magic"
                    if skill.get("mec_authored") and skill.get("carries_soul_weapon_elements"):
                        _sw_element=str(getattr(self.character,"soul_weapon_element","") or "").casefold()
                        if _sw_element: _damage_element=_sw_element
                    _inferred_element_v11339 = skill_element_v11339(
                        self.skill_class_name(skill),
                        skill.get("name",""),
                        _damage_element if _damage_element not in ("physical","magic") else "",
                    )
                    _typed_hit_v11339 = _inferred_element_v11339 or _damage_element
                    damage, machine_note = v0314_adjust_damage_vs_template(
                        template, damage, _typed_hit_v11339, skill.get("name", ""),
                    )
                    damage,_reaction_note_v11339,_reaction_element_v11339=(
                        party_synergy2_apply_hit_v11339(
                            self,mob,self.skill_class_name(skill),skill.get("name",""),
                            damage,_inferred_element_v11339
                        )
                    )
                    machine_note=(machine_note or "")+_reaction_note_v11339
                elif damage>0:
                    # Compress is explicitly percentage-of-target-HP damage. Do not
                    # turn that percentage into ordinary STR/Attack damage afterward.
                    machine_note=""
                else:
                    machine_note=""
                if damage>0 and not _mec_percent_damage_exact and _inferred_element_v11339:
                    damage+=await self._v1800_elemental_reaction(mob,_inferred_element_v11339,damage)
                _inflicted_hp_v11720 = min(max(0, int(mob.hp)), max(0, int(damage)))
                mob.hp -= damage
                if (
                    skill.get("mec_authored")
                    and str(skill.get("mec_special",""))=="mec_sonata"
                    and mob.hp>0
                ):
                    # Source confirms only a chance to temporarily lower target level
                    # and Extendable. Chance, amount and duration are not numeric in
                    # UOSS, so these are explicit Soulbound balance values.
                    _sonata_proc=float(
                        skill.get("soulbound_level_reduction_proc_chance",0.30) or 0.30
                    )
                    if random.random() < _sonata_proc:
                        _sonata_rounds=max(
                            1,int(skill.get("soulbound_level_reduction_rounds",3) or 3)
                        )
                        _existing=max(
                            0,int(getattr(mob,"v11196_mec_sonata_rounds",0) or 0)
                        )
                        mob.v11196_mec_sonata_rounds=_existing+_sonata_rounds
                        mob.v11196_mec_sonata_power_mult=max(
                            0.01,min(
                                1.0,
                                float(
                                    skill.get(
                                        "soulbound_level_equivalent_power_multiplier",0.90
                                    ) or 0.90
                                ),
                            )
                        )
                        await self.send(
                            f"Mec Sonata: poziomowa moc {template['name']} spada tymczasowo. "
                            f"Efekt potrwa {mob.v11196_mec_sonata_rounds} akcji przeciwnika."
                        )
                _helper_skill_damage = 0
                if mob.hp > 0:
                    _helper_skill_damage = await self.apply_superboss_helper_skill_damage_v11189(mob)
                # v0.34.6: cechy Broni Duszy nie modyfikują skilli/spelli.
                # Lifesteal/Mana/execute/boss bonus z Soul Weapon Traits działa wyłącznie
                # w realtime_player_action(), czyli na zwykłym ataku Broni Duszy.
                self._recap52_dealt=int(getattr(self,"_recap52_dealt",0))+max(0,int(damage))
                await self.send(
                    f"Używasz {skill['name']} na {template['name']}. "
                    f"Zadajesz {damage} obrażeń. Przeciwnik: {max(0, mob.hp)} z {self.mob_effective_max_hp_v11330(mob, template)} HP."
                    + machine_note
                )
                _party_skill = (
                    f"{self.character.name}: {skill['name']}, {damage} obrażeń w {template['name']}"
                )
                if critical:
                    _party_skill += ". Krytyk"
                if mob.hp <= 0:
                    _party_skill += ". Pokonany"
                await self.server.party_combat_broadcast(self, _party_skill + ".")

                if kind == "drain":
                    if template.get("machine"):
                        requested_heal = 0
                        await self.send("Machine nie posiada energii życiowej do wyssania.")
                    else:
                        requested_heal = drain_recovery_from_damage(
                            _inflicted_hp_v11720, skill.get("drain_pct", 0.4),
                            self.character.class_drain_healing_multiplier()
                        )
                    # Drain nadal skaluje się z obrażeniami, ale pojedynczy cast nie
                    # może przywrócić więcej niż 25% maksymalnego HP.
                    heal = (0 if superboss_healing_blocked_v11179(self) else
                            bounded_restore(self.max_hp(), requested_heal, DRAIN_RECOVERY_PERCENT))
                    before = self.current_hp
                    self.current_hp = min(self.max_hp(), self.current_hp + heal)
                    actual = self.current_hp - before
                    await self.send(
                        f"Wysysanie przywraca {actual} HP. Masz {self.current_hp} z {self.max_hp()} HP."
                    )

                self_damage = int(_mec_feedback_self_damage or 0) + skill.get("self_damage", 0)
                if skill.get("self_damage_pct"):
                    self_damage += max(1, int(self.max_hp() * skill["self_damage_pct"]))
                if self_damage:
                    self.current_hp -= self_damage
                    if skill.get("mec_branch")=="feedback" or skill.get("feedback_damage"):
                        self.queue_mec_feedback_repair_v11154(self_damage)
                    await self.send(
                        f"Koszt umiejętności: tracisz {self_damage} HP. "
                        f"Masz {max(0, self.current_hp)} z {self.max_hp()} HP."
                    )
                    if self.current_hp <= 0:
                        self._last_death_cause_v11341 = {
                            "killer": "własna umiejętność",
                            "ability": str(skill.get("name") or "umiejętność"),
                            "damage": int(self_damage),
                        }
                        await self.die("własna umiejętność")
                        return

                await self.grant_skill_use_xp(skill)

                if mana_cost:
                    await self.send(f"Mana: {self.current_mana} z {self.max_mana()}.")

                if mob.hp <= 0:
                    await self.mob_defeated(mob)
                    return

                await self.ensure_realtime_combat()





# OLC 16: optional on-hit status adapter for selected edited/created skills.
# Historical method body and its AST fingerprint remain completely unchanged.
from systems.published_19_status_skills import cast_with_olc_status_v1900 as _olc19_cast
_OLC19_HISTORICAL_CAST = SessionCombatSkillsMixin.use_class_skill
from functools import wraps as _olc19_wraps
@_olc19_wraps(_OLC19_HISTORICAL_CAST)
async def _olc19_status_cast(self, raw):
    return await _olc19_cast(self, raw, _OLC19_HISTORICAL_CAST)
SessionCombatSkillsMixin.use_class_skill = _olc19_status_cast

# v107 staging: a narrow adapter after the historical OLC cast wrapper.
import os as _v107_magitek_env
if _sb107_runtime_enabled():
    from systems.magitek.runtime import install as _v107_magitek_install
    _v107_magitek_install(SessionCombatSkillsMixin)


# v116: observe successful player combat casts without rewriting or replacing
# the historical native skill caster (protected by its AST contract).
from systems.mercenary_tactics_v116 import install_skill_intent_hook_v116 as _v116_install_merc_intent
_v116_install_merc_intent(SessionCombatSkillsMixin)
