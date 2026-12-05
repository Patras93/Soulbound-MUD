# -*- coding: utf-8 -*-
"""Soulbound v0.49.0 Session assembly from focused mixins."""
from player.session_mixins.minions_party_monitor_v11665 import SessionMinionsPartyMonitorV11665Mixin
from player.session_mixins.lockouts_v11706 import SessionLockoutsV11706Mixin
from core.perf_diagnostics_v11320 import equipment_read_snapshot


from player.session_mixins.no_hires_minion_spells_v11664 import SessionNoHiresMinionSpellsV11664Mixin
from player.session_mixins.achievement_xp_v11331 import SessionAchievementXpV11331Mixin
from player.session_mixins.living_empire_v7000 import SessionLivingEmpireV7000Mixin
from player.session_mixins.profesje6 import SessionProfesje6Mixin
from player.session_mixins.core_progression import SessionCoreProgressionMixin
from player.session_mixins.io_auth_character import SessionIOAuthCharacterMixin
from player.session_mixins.equipment_stats import SessionEquipmentStatsMixin
from player.session_mixins.perception_maps import SessionPerceptionMapsMixin
from player.session_mixins.progress_titles import SessionProgressTitlesV0580Mixin
from player.session_mixins.progress_gaps import SessionProgressGapsV0590Mixin
from player.session_mixins.crafting_orders import SessionCraftingOrdersV0600Mixin
from player.session_mixins.equipment_compare import SessionEquipmentCompareV0600Mixin
from player.session_mixins.item_sources import SessionItemSourcesV0610Mixin
from player.session_mixins.world_progression import SessionWorldProgressionMixin
from player.session_mixins.help_codex_profile import SessionHelpCodexProfileMixin
from player.session_mixins.mail_attachments import SessionMailAttachmentsV0614Mixin
from player.session_mixins.social_expansion import SessionSocialExpansionMixin
from player.session_mixins.friends import SessionFriendsMixin
from player.session_mixins.courier_delivery import SessionCourierDeliveryMixin
from player.session_mixins.movement_party_social import SessionMovementPartySocialMixin
from player.session_mixins.professions_storage_guide import SessionProfessionsStorageGuideMixin
from player.session_mixins.admin_gathering_sales import SessionAdminGatheringSalesMixin
from player.session_mixins.crafting_inventory_equipment import SessionCraftingInventoryEquipmentMixin
from player.session_mixins.quests import SessionQuestsMixin
from player.session_mixins.skills_combat import SessionSkillsCombatMixin
from player.session_mixins.crafting_expansion import SessionCraftingExpansionV03114Mixin
from player.session_mixins.forge_guilds import SessionForgeGuildsMixin
from player.session_mixins.progression_accessibility import SessionProgressionAccessibilityV03052Mixin
from player.session_mixins.professions import SessionProfessionsV03053Mixin
from player.session_mixins.tech_crafting import SessionTechCraftingV03111Mixin
from player.session_mixins.milestone import SessionMilestoneV0320Mixin
from player.session_mixins.ocean import SessionOceanV1000Mixin
from player.session_mixins.exploration_professions import SessionExplorationProfessionsV1100Mixin
from player.session_mixins.command_special_handlers import SessionCommandSpecialHandlersMixin
from player.session_mixins.activity_guidance import SessionActivityGuidanceV0560Mixin
from player.session_mixins.mercenary_taverns import SessionMercenaryTavernsMixin
from player.session_mixins.world_crises_v1220 import SessionWorldCrisesV1220Mixin
from player.session_mixins.quality_of_life_v1180 import SessionQualityOfLifeV1180Mixin
from player.session_mixins.upgrade_v1193 import SessionUpgradeV1193Mixin
from player.session_mixins.great_world import SessionGreatWorldV1200Mixin
from player.session_mixins.six_eras_v1310 import SessionSixErasV1310Mixin
from player.session_mixins.soul_ancients_v1330 import SessionSoulAncientsV1330Mixin
from player.session_mixins.imperial_economy_v1320 import SessionImperialEconomyV1320Mixin
from player.session_mixins.imperial_economy_v1321 import SessionImperialEconomyV1321Mixin
from player.session_mixins.living_empires_v1340 import SessionLivingEmpiresV1340Mixin
from player.session_mixins.ocean4_v1350 import SessionOcean4V1350Mixin
from player.session_mixins.master_professions_v2200 import SessionMasterProfessionsV2200Mixin
from player.session_mixins.eras_v2000 import SessionErasV2000Mixin
from player.session_mixins.economy4_v1360 import SessionEconomy4V1360Mixin
from player.session_mixins.legendary_achievements_v1370 import SessionLegendaryAchievementsV1370Mixin
from player.session_mixins.forgotten_v1500 import SessionForgottenV1500Mixin
from player.session_mixins.titans_v2100 import SessionTitansV2100Mixin
from player.session_mixins.era_legends_v1600 import SessionEraLegendsV1600Mixin
from player.session_mixins.era_sky_v1700 import SessionSkyV1700Mixin
from player.session_mixins.command_registry import SessionCommandRegistryMixin
from player.session_mixins.command_loop import SessionCommandLoopMixin
from player.session_mixins.item_protection_v1280 import SessionItemProtectionV1280Mixin
from player.session_mixins.password_recovery_v1222 import SessionPasswordRecoveryV1222Mixin


class Session(
    SessionLockoutsV11706Mixin,
    SessionMinionsPartyMonitorV11665Mixin,
    SessionNoHiresMinionSpellsV11664Mixin,
    SessionAchievementXpV11331Mixin,
    SessionLivingEmpireV7000Mixin,
    SessionProfesje6Mixin,
    SessionTitansV2100Mixin,
    SessionForgottenV1500Mixin,
    SessionSkyV1700Mixin,
    SessionEraLegendsV1600Mixin,
    SessionLegendaryAchievementsV1370Mixin,
    SessionEconomy4V1360Mixin,
    SessionOcean4V1350Mixin,
    SessionMasterProfessionsV2200Mixin,
    SessionErasV2000Mixin,
    SessionLivingEmpiresV1340Mixin,
    SessionImperialEconomyV1321Mixin,
    SessionItemProtectionV1280Mixin,
    SessionCoreProgressionMixin,
    SessionIOAuthCharacterMixin,
    SessionEquipmentStatsMixin,
    SessionPerceptionMapsMixin,
    SessionProgressTitlesV0580Mixin,
    SessionProgressGapsV0590Mixin,
    SessionCraftingOrdersV0600Mixin,
    SessionEquipmentCompareV0600Mixin,
    SessionItemSourcesV0610Mixin,
    SessionWorldProgressionMixin,
    SessionHelpCodexProfileMixin,
    SessionMailAttachmentsV0614Mixin,
    SessionSocialExpansionMixin,
    SessionFriendsMixin,
    SessionCourierDeliveryMixin,
    SessionMovementPartySocialMixin,
    SessionProfessionsStorageGuideMixin,
    SessionAdminGatheringSalesMixin,
    SessionCraftingInventoryEquipmentMixin,
    SessionQuestsMixin,
    SessionSkillsCombatMixin,
    SessionCraftingExpansionV03114Mixin,
    SessionForgeGuildsMixin,
    SessionProgressionAccessibilityV03052Mixin,
    SessionProfessionsV03053Mixin,
    SessionTechCraftingV03111Mixin,
    SessionMilestoneV0320Mixin,
    SessionOceanV1000Mixin,
    SessionExplorationProfessionsV1100Mixin,
    SessionCommandSpecialHandlersMixin,
    SessionActivityGuidanceV0560Mixin,
    SessionMercenaryTavernsMixin,
    SessionWorldCrisesV1220Mixin,
    SessionQualityOfLifeV1180Mixin,
    SessionUpgradeV1193Mixin,
    SessionGreatWorldV1200Mixin,
    SessionSoulAncientsV1330Mixin,
    SessionSixErasV1310Mixin,
    SessionImperialEconomyV1320Mixin,
    SessionCommandRegistryMixin,
    SessionPasswordRecoveryV1222Mixin,
    SessionCommandLoopMixin
):
    """Player session composed from focused subsystem mixins."""

    async def quests(self, args=""):
        from network.protocol_gameplay_utils import normalize_lookup_text
        if normalize_lookup_text(args or "") in ("lockouts", "zablokowane", "odnowienia"):
            return await self.show_lockouts_v11706("questy")
        return await super().quests(args)

    async def mob_defeated(self, mob):
        # Keep the canonical reward path (including helper XP) unchanged.
        # Diagnostics distinguish reward work from physical EQ ledger checks.
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('kill_rewards'):
            return await super().mob_defeated(mob)

    async def read_line(self):
        """Finish an expired Windows TCP read as a disconnect, not a failed command.

        The original native reader remains SHA/AST-locked in its mixin.
        Returning None lets the existing login/command loops exit and lets
        MudServer.handle_client run session.close(), saving character state.
        """
        if getattr(getattr(self, 'server', None), '_stopping_v11687', False):
            return None
        try:
            result = await super().read_line()
            if getattr(getattr(self, 'server', None), '_stopping_v11687', False):
                return None
            return result
        except OSError as exc:
            # Windows overlapped socket read may raise OSError(WinError 121)
            # rather than ConnectionError. This is a transport timeout, not a
            # fish/mine/etc command exception. Preserve all other OSErrors.
            if getattr(exc, 'winerror', None) != 121 and getattr(exc, 'errno', None) != 121:
                raise
            return None


    async def show_profession_atlas_v1602(self, query=""):
        """Complete live profession atlas; original historical 14 remain unchanged."""
        from core.bootstrap_economy_professions import TOOL_PROFESSION_MAP
        from core.progression_600 import PROFESSION_MAX_LEVEL, TOOL_MAX_LEVEL
        from systems.new_professions import PROFESSIONS, BASE_ACTIONS
        from player.session_mixins.atlas_codex import SessionAtlasCodexMixin
        from systems.profession_quest_expansion import PROFESSION_QUEST_SPECS_V0700
        from data.quests import QUESTS
        all_names = sorted(set(TOOL_PROFESSION_MAP.values()), key=str.casefold)
        lookup = self.normalize_description_query(query or "")
        if lookup in ("", "lista", "wszystkie", "all"):
            await self.send(f"ATLAS PROFESJI: liczba zawodów {len(all_names)}. Profesje i narzędzia: poziomy 1-{PROFESSION_MAX_LEVEL}.")
            for start in range(0, len(all_names), 8):
                await self.send("Profesje: " + "; ".join(all_names[start:start+8]) + ".")
            await self.send("Szczegóły: atlas profesje <nazwa>. Pozostałe działy: atlas odkrycia, ryby, rudy, drewno, geody, zioła.")
            return
        for name, (tool_type, tool_id, tool_name) in PROFESSIONS.items():
            if lookup in (self.normalize_description_query(name),
                          self.normalize_description_query(name).replace(' ', '_')):
                await self.send(f"ATLAS PROFESJI: {name}. Poziom 1-{PROFESSION_MAX_LEVEL}. Narzędzie: {tool_name}, do {TOOL_MAX_LEVEL}.")
                await self.send(f"Komendy: profesja status {name}; profesja czynnosci {name}; profesja kup {name}.")
                actions = [a for a in BASE_ACTIONS if a.prof == name]
                for a in actions:
                    await self.send(f"pracuj {name} {a.code} [próg] — {a.title}, teren: {a.region}, od poziomu {a.min_level}.")
                await self.send(f"Zlecenia: profesja zamowienie {name}; profesja oddaj {name}. Progi: 1, 25, 75, 150, 300, 500, 700.")
                await self.send(f"Powiązane zadania w katalogu: {sum(1 for q in QUESTS.values() if q.get('required_profession') == name or q.get('reward_profession') == name)}.")
                return
        from systems.profession_quest_expansion import PROFESSION_QUEST_SPECS_V0700
        historical = {self.normalize_description_query(spec[0])
                      for spec in PROFESSION_QUEST_SPECS_V0700}
        for tool_type, name in TOOL_PROFESSION_MAP.items():
            if lookup == self.normalize_description_query(name) and lookup not in historical:
                await self.send(f"ATLAS PROFESJI: {name}. Profesja 1-{PROFESSION_MAX_LEVEL}; narzędzie 1-{TOOL_MAX_LEVEL}.")
                await self.send(f"Typ narzędzia: {tool_type}. Postęp: profesje info / narzedzia info.")
                await self.send(f"Zadania powiązane: {sum(1 for q in QUESTS.values() if q.get('required_profession') == name or q.get('reward_profession') == name)}. Szczegóły: quest i help {name}.")
                return
        await SessionAtlasCodexMixin.show_profession_atlas_v1602(self, query)

    async def show_atlas(self, query=""):
        """Accurate dynamic profession index, with legacy resource atlas."""
        from core.bootstrap_economy_professions import TOOL_PROFESSION_MAP
        from player.session_mixins.atlas_codex import SessionAtlasCodexMixin
        q = self.normalize_description_query(query or "")
        if not q:
            await self.send(f"ATLAS. Odkrycia świata, profesje ({len(set(TOOL_PROFESSION_MAP.values()))}), ryby, drewno, rudy, geody i zioła.")
            await self.send("atlas profesje — aktualny katalog zawodów; atlas profesje <nazwa> — opis; atlas odkrycia — postępy świata.")
            await self.send("atlas ryby / rzeka / jezioro / morze / ocean; atlas drewno / rudy / geody / zioła; atlas <nazwa surowca>.")
            return
        from systems.profession_quest_expansion import PROFESSION_QUEST_SPECS_V0700
        historical = {name for name, *_ in PROFESSION_QUEST_SPECS_V0700}
        for name in TOOL_PROFESSION_MAP.values():
            if name not in historical and q == self.normalize_description_query(name):
                await self.show_profession_atlas_v1602(name)
                return
        await SessionAtlasCodexMixin.show_atlas(self, query)

    # v116.00.44: live room-search index. The original route guards and
    # historical contracts stay intact; only exact/partial catalog searches
    # use precomputed aliases instead of normalizing 37k rooms per command.
    _v11644_room_index = None

    def _v11644_get_room_index(self):
        import time
        from core.classes_skills import ROOMS
        from core.mines_threat import GUIDE_DESTINATION_ALIASES
        from data import catalog_mutations
        stamp = (id(ROOMS), len(ROOMS), len(GUIDE_DESTINATION_ALIASES),
                 catalog_mutations.ROOM_NAMES_GENERATION_V11691)
        cache = Session._v11644_room_index
        now = time.monotonic()
        if cache and cache[0] == stamp and now - cache[1] < 3600.0:
            return cache[2]
        # Only provable controlled additions can extend the existing index.
        # Other changes retain the old complete comparison, including the
        # hourly safety refresh and untracked length changes.
        previous = cache[3] if cache and cache[0][0] == stamp[0] and len(cache) > 3 else {}
        append_keys = None
        if (cache and len(cache) > 4 and cache[4] is ROOMS
                and now - cache[1] < 3600.0 and stamp[3] > cache[0][3]):
            records = [row for row in catalog_mutations.ROOM_NAME_MUTATIONS_V11693
                       if row[0] > cache[0][3]]
            count = stamp[3] - cache[0][3]
            if (len(records) == count and records[0][0] == cache[0][3] + 1
                    and records[-1][0] == stamp[3]
                    and all(cid == id(ROOMS) and rid in ROOMS and
                            (rid not in previous or previous[rid][0] ==
                             (ROOMS[rid]['name'], ROOMS[rid].get('zone', '')))
                            for _, cid, rid in records)):
                keys = list(dict.fromkeys(rid for _, _, rid in records if rid not in previous))
                if len(ROOMS) == len(previous) + len(keys):
                    from itertools import islice
                    tail = list(islice(reversed(ROOMS), len(keys)))
                    if set(tail) == set(keys):
                        if not keys:
                            Session._v11644_room_index = (stamp, cache[1], cache[2], previous, ROOMS, cache[5])
                            return cache[2]
                        append_keys = list(reversed(tail))
        if append_keys is None:
            # A safety refresh still verifies every room. If the names and
            # order are unchanged, reuse the existing index rather than
            # reallocating tens of thousands of lists and tuples on the loop.
            source = ROOMS.items()
            if cache and cache[4] is ROOMS and len(previous) == len(ROOMS):
                source = list(source)
                if all(rid == old_rid and previous[rid][0] ==
                       (room['name'], room.get('zone', ''))
                       for (rid, room), old_rid in zip(source, previous)):
                    Session._v11644_room_index = (stamp, now, cache[2], previous, ROOMS, cache[5])
                    return cache[2]
            signatures = {}
            zones, exact, aliases = {}, {}, {}
        else:
            # This is synchronous; no other task can see an incomplete update.
            Session._v11644_room_index = None
            signatures = previous
            zones, exact, aliases = cache[2]
            source = ((rid, ROOMS[rid]) for rid in append_keys)
        changed_zones = set()
        for rid, room in source:
            signature = (room['name'], room.get('zone', ''))
            old = previous.get(rid)
            if old is not None and old[0] == signature:
                z, names, sort_name = old[1:]
                signatures[rid] = old
            else:
                z = self.normalize_room_query(room.get('zone') or '')
                names = tuple(a for a in self.room_search_aliases(rid, room) if a)
                sort_name = self.normalize_room_query(room['name'])
                signatures[rid] = (signature, z, names, sort_name)
            if z:
                zones.setdefault(z, []).append(rid)
                changed_zones.add(z)
            aliases[rid] = names
            for alias in names:
                exact.setdefault(alias, []).append(rid)
        for zone in changed_zones:
            zones[zone].sort(key=lambda rid: signatures[rid][3])
        data = (zones, exact, aliases)
        # Keep the original rebuild time across incremental updates, so the
        # periodic full safety refresh cannot be postponed indefinitely.
        built_at = now if append_keys is None else cache[1]
        Session._v11644_room_index = (stamp, built_at, data, signatures, ROOMS, {})
        return data

    def find_guide_npc(self, query):
        from data.npcs import NPCS
        from data.rooms import ROOMS
        from systems.current_catalog_lookup_v11690 import guide_npc_match
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('guide_npc_search'):
            return guide_npc_match(NPCS, ROOMS, query, self.normalize_room_query)

    def rooms_in_exact_zone(self, query):
        normalized = self.normalize_room_query(self.guide_zone_query_name(query))
        zones, _, _ = self._v11644_get_room_index()
        return list(zones.get(normalized, ()))

    def find_room_matches(self, query):
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase("guide_room_search"):
            return self._find_room_matches_v11691(query)

    def _find_room_matches_v11691(self, query):
        import re
        from core.classes_skills import ROOMS
        from core.mines_threat import GUIDE_DESTINATION_ALIASES
        q = self.normalize_room_query(query)
        if not q:
            return []
        shortcut = GUIDE_DESTINATION_ALIASES.get(q)
        if shortcut in ROOMS:
            return [shortcut]
        zones, exact, aliases = self._v11644_get_room_index()
        zone_query = self.normalize_room_query(self.guide_zone_query_name(q))
        if zone_query in zones:
            return list(zones[zone_query])
        # Keep historical broad cave/tower destinations and protected floors.
        if q in ('wieza','tower','jaskinia','cave') or re.fullmatch(
                r'(?:krypta|crypt|pietro|pietro krypty|krypta pietro|crypt floor|wieza|wieza astralna|astral|astralna wieza|poziom wiezy|astral floor|kopalnia|mine|poziom kopalni|kopalnia poziom|mine floor)\s*\d+|(?:deep dungeon|uoss deep dungeon|deep)\s+(?:(?:floor|pietro)\s+)?\d+', q):
            return super().find_room_matches(query)
        if q in exact:
            return sorted(set(exact[q]), key=lambda rid: ROOMS[rid]['name'].lower())
        memo = self._v11644_room_index[5]
        if q in memo:
            return list(memo[q])
        # Search distinct normalized aliases once, not every room's aliases.
        # Preserve the old room insertion order before the historical sort.
        matched = set()
        for name, ids in exact.items():
            if q in name:
                matched.update(ids)
        partial = [rid for rid in aliases if rid in matched] if matched else []
        result = sorted(set(partial), key=lambda rid: ROOMS[rid]['name'].lower())
        if len(result) <= 1024:
            if len(memo) >= 256:
                memo.pop(next(iter(memo)))
            memo[q] = tuple(result)
        return result

    def shortest_path(self, start_room, target_room):
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('guide_path'):
            return super().shortest_path(start_room, target_room)

    def shortest_path_within_floor_v11340(self, start_room, target_room, floor_parser, floor_number):
        from functools import lru_cache
        from core.perf_diagnostics_v11320 import performance_phase
        # Per-call only: never carry topology or player state across routes.
        with performance_phase('guide_floor_path'):
            return super().shortest_path_within_floor_v11340(
                start_room, target_room, lru_cache(maxsize=None)(floor_parser), floor_number)

    def global_discovery_atlas_catalog_v1120(self):
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('atlas_catalog'):
            return super().global_discovery_atlas_catalog_v1120()

    def global_discovery_atlas_state_v1120(self):
        from core.perf_diagnostics_v11320 import performance_phase
        from systems.atlas_eq_reads_v11707 import atlas_state_v11707
        from player.session_mixins.exploration_progress import GLOBAL_DISCOVERY_ATLAS_CATEGORIES_V1120
        with performance_phase('atlas_state'):
            return atlas_state_v11707(self, self.global_discovery_atlas_catalog_v1120(),
                                      GLOBAL_DISCOVERY_ATLAS_CATEGORIES_V1120)

    @equipment_read_snapshot
    def combat_xp_power_v023(self):
        # Keep the original progression formula and its historical AST intact.
        # Five effective stats use the same read-only EQ snapshot, never a
        # cached progression result between movements or experience awards.
        from systems.hotpaths_v11709 import stats_scope
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('combat_power'), stats_scope(self):
            return super().combat_xp_power_v023()

    async def show_exits(self, args=""):
        # Explicit detailed exits retain the original threat information.
        # Automatic look() uses a plain list, so NVDA does not announce a
        # difficulty warning on each exit of every room in the same terrain.
        if args and self.normalize_room_query(args) in ("info", "pelne", "pełne", "full", "cele", "targets"):
            return await super().show_exits(args)
        from data.rooms import ROOMS
        from systems.dungeons_regions import ASTRAL_MIN_SOUL_LEVEL
        from systems.terrain_warnings_v11709 import ordinary_exits
        return await ordinary_exits(self, ROOMS, ASTRAL_MIN_SOUL_LEVEL)

    def score_vitals_v11693(self):
        from systems.hotpaths_v11709 import stats_scope
        with stats_scope(self):
            return super().score_vitals_v11693()

    def score_attributes_v11693(self):
        from systems.hotpaths_v11709 import stats_scope
        with stats_scope(self):
            return super().score_attributes_v11693()

    def recommended_exp_areas_v2910(self, level=None, *, soul_level=None):
        from systems.hotpaths_v11709 import entry_scope
        with entry_scope(self):
            return super().recommended_exp_areas_v2910(level, soul_level=soul_level)

    def exp_area_level_up_hint_v2910(self, old_level, new_level):
        from systems.hotpaths_v11709 import entry_scope
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('reward_level_hint'), entry_scope(self):
            return super().exp_area_level_up_hint_v2910(old_level, new_level)

    def exp_area_soul_level_up_hint_v2910(self, old_soul_level, new_soul_level):
        from systems.hotpaths_v11709 import entry_scope
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('reward_soul_hint'), entry_scope(self):
            return super().exp_area_soul_level_up_hint_v2910(old_soul_level, new_soul_level)

    async def show_exp_areas(self, query=''):
        # A single read-only rendering must not recompute class mastery,
        # equipment, five effective stats and the SQLite bank for every row.
        # This snapshot lives ONLY during this command; combat/level changes
        # are visible to the very next request.
        import asyncio
        self._v11644_expareas_power = self.combat_xp_power_v023()
        self._v11705_exp_targets = (asyncio.current_task(), {})
        try:
            return await super().show_exp_areas(query)
        finally:
            self.__dict__.pop('_v11644_expareas_power', None)
            self.__dict__.pop('_v11705_exp_targets', None)

    def exp_area_target_power(self, area, room_id=None):
        # One list can request an area's entry threat several times. Cache
        # only for the owning command and the current catalogue/calendar.
        from systems.hotpaths_v11709 import entry_cache
        local_cache = entry_cache(self)
        scope = self.__dict__.get('_v11705_exp_targets')
        if (scope is None and local_cache is None) or room_id:
            return super().exp_area_target_power(area, room_id=room_id)
        import asyncio
        from data import catalog_mutations as cm
        from core.classes_skills import ROOMS
        from core.mines_threat import EXP_AREA_TARGET_POWER
        from systems.content_registry import MOB_SPAWNS
        from systems.seasons_v117 import active_month
        if local_cache is None and asyncio.current_task() is not scope[0]:
            return super().exp_area_target_power(area, room_id=room_id)
        stamp = (id(ROOMS), len(ROOMS), cm.ROOM_NAMES_GENERATION_V11691,
                 id(MOB_SPAWNS), len(MOB_SPAWNS), active_month(),
                 cm.CATALOG_MUTATION_COUNTS.total())
        key = (str(area.get('id')), str(area.get('guide')), area.get('soul_min'),
               EXP_AREA_TARGET_POWER.get(area.get('id')), stamp)
        cache = local_cache if local_cache is not None else scope[1]
        if key not in cache:
            cache[key] = super().exp_area_target_power(area, room_id=room_id)
        return cache[key]

    async def equipment(self, mode=''):
        return await self.equipment_v11707(mode)

    def character_progression_power(self):
        snapshot = self.__dict__.get('_v11644_expareas_power')
        if snapshot is not None:
            return snapshot
        return super().character_progression_power()

    async def show_guide_destinations(self, category=''):
        # Long lists are paged for NVDA. Their source is the LIVE world, not
        # the obsolete 14-profession literal or a historical 11-dungeon list.
        import re
        from systems.seasons_v117 import active_month, available
        month=active_month()
        from core.classes_skills import ROOMS
        from core.bootstrap_economy_professions import TOOL_PROFESSION_MAP
        from systems.content_registry import NPCS
        from core.mines_threat import GUIDE_DESTINATION_ALIASES
        q = self.normalize_room_query(category)
        match = re.fullmatch(
            r'(profesje|professions|crafting|wszystko|all|pelna|full|tereny|regions|regiony|zones|npc|npcs|postacie)(?: (\d+))?',
            q)
        if match:
            kind, page_text = match.groups()
            page = int(page_text or '1')
            if page < 1:
                await self.send('Numer strony zaczyna się od 1.')
                return
            if kind in ('profesje','professions','crafting'):
                all_names = sorted(set(TOOL_PROFESSION_MAP.values()), key=self.normalize_room_query)
                tools_by_prof = {name: tool for tool, name in TOOL_PROFESSION_MAP.items()}
                # Verified legacy NPCs: do not manufacture a mentor for a new job.
                basic = {
                    'Wędkarstwo':'specialist_fishing', 'Górnictwo':'specialist_mining',
                    'Drwalstwo':'specialist_woodcutting', 'Zielarstwo':'specialist_herbalism',
                    'Kowalstwo':'specialist_crafting', 'Gotowanie':'specialist_cooking',
                    'Alchemia':'specialist_alchemy', 'Jubilerstwo':'jeweler_mirella',
                    'Krawiectwo':'tailor_lysa', 'Garbarstwo':'leatherworker_soren',
                    'Stolarstwo':'carpenter_edric', 'Zaklinanie':'guild_quartermaster_arcane',
                    'Archeologia':'specialist_archaeology', 'Kartografia':'specialist_cartography',
                }
                from systems.profession_paths_v601 import SPEC as path_specs
                basic.update({name: npc_id for name, npc_id, *_ in path_specs})
                for name in all_names:
                    if name not in basic:
                        tool = tools_by_prof[name]
                        matching = [nid for nid, npc in NPCS.items()
                                    if npc.get('specialist_tool_type') == tool
                                    and npc.get('room') in ROOMS]
                        if len(matching) == 1:
                            basic[name] = matching[0]
                first = (page-1)*12
                chunk = all_names[first:first+12]
                pages = max(1,(len(all_names)+11)//12)
                if not chunk:
                    await self.send(f'Brak strony {page}. Dostępne 1-{pages}.')
                    return
                await self.send(f'PROWADZENIE — PROFESJE {len(all_names)}/{len(all_names)}. Strona {page}/{pages}.')
                for name in chunk:
                    npc = NPCS.get(basic.get(name), {})
                    room_id = npc.get('room')
                    if npc.get('name') and room_id in ROOMS:
                        await self.send(f'{name}: {npc["name"]}, {ROOMS[room_id]["name"]}. prowadz {npc["name"]}.')
                    else:
                        await self.send(f'{name}: brak potwierdzonego mistrza. Atlas: atlas profesje {name}.')
                if page < pages:
                    await self.send(f'Następna: prowadz lista profesje {page+1}.')
                return
            if kind in ('tereny','regions','regiony','zones'):
                items = sorted({str(r.get('zone') or '') for rid,r in ROOMS.items() if r.get('zone') and available(rid,month)},
                               key=self.normalize_room_query)
                heading, cmd = 'TERENY', 'tereny'
            elif kind in ('npc','npcs','postacie'):
                items = sorted({str(n.get('name')) for n in NPCS.values()
                                if n.get('name') and n.get('room') in ROOMS and available(n.get('room'),month)},
                               key=self.normalize_room_query)
                heading, cmd = 'NPC', 'npc'
            else:
                # Pagination also bounds the old unmanageable 215k-character
                # `prowadz lista wszystko` stream. Real rooms remain searchable.
                items = sorted({str(r.get('name') or rid) for rid,r in ROOMS.items()
                                if available(rid,month) and not rid.startswith(('crypt_floor_','astral_floor_',
                                'mythic_crypt_floor_','mythic_astral_floor_'))},
                               key=self.normalize_room_query)
                heading, cmd = 'WSZYSTKIE LOKACJE', 'wszystko'
            first = (page-1)*20
            chunk = items[first:first+20]
            pages = max(1,(len(items)+19)//20)
            if not chunk:
                await self.send(f'Brak strony {page}. Dostępne 1-{pages}.')
                return
            await self.send(f'PROWADZENIE — {heading}: {len(items)}. Strona {page}/{pages}.')
            for name in chunk:
                await self.send(f'{name}: prowadz {name}.')
            if page < pages:
                await self.send(f'Następna: prowadz lista {cmd} {page+1}.')
            return
        if q in ('lochy','dungeons','dungeon','endgame'):
            await super().show_guide_destinations(category)
            if 'uoss_deep_dungeon_entry_v11331' in ROOMS:
                await self.send('Deep Dungeon UOSS: prowadz deep dungeon. Wejście przez windę; piętra wymagają normalnego odblokowania.')
            return
        if not q:
            # The original index describes just 14 teachers, even though
            # the current 38-class catalog is dynamic.
            await self.send('PROWADZENIE / WALK — KATEGORIE')
            await self.send('miasto, miasta, gildia (aktualni nauczyciele), profesje ('
                            + str(len(set(TOOL_PROFESSION_MAP.values())))
                            + '), eq, tereny, lochy, npc, wszystko.')
            await self.send('Długie listy: prowadz lista profesje 2; prowadz lista tereny 2; prowadz lista wszystko 2.')
            return
        return await super().show_guide_destinations(category)

    def max_hp(self):
        """Single-call snapshot removes duplicate EQ/SQLite lookups.

        Do not hold the cache across await, combat actions or separate calls:
        upgrading/removing equipment must take effect on the very next call.
        """
        key = '_read_only_equipment_cache_v1262'
        if key in self.__dict__:
            return super().max_hp()
        self.__dict__[key] = {}
        try:
            return super().max_hp()
        finally:
            self.__dict__.pop(key, None)

    def max_mana(self):
        """Use a fresh read-only equipment snapshot for this calculation only."""
        key = '_read_only_equipment_cache_v1262'
        if key in self.__dict__:
            return super().max_mana()
        self.__dict__[key] = {}
        try:
            return super().max_mana()
        finally:
            self.__dict__.pop(key, None)

    async def move(self, direction, preserve_auto_mining=False):
        """Measure manual and guide steps without changing travel permission."""
        from core.perf_diagnostics_v11320 import begin, finish
        scope, token = begin('move')
        try:
            return await super().move(direction, preserve_auto_mining=preserve_auto_mining)
        finally:
            finish(scope, token, minimum=0.25)

    async def discover_room(self, room_id, announce=True):
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('room_discovery'):
            return await super().discover_room(room_id, announce=announce)

    async def look(self, query=""):
        """Add ground-drop information after the immutable native room view.

        This additive wrapper preserves the audited historical
        SessionPerceptionMapsMixin.look AST and all its early returns.
        """
        if self.character is None:
            await self.send('Najpierw wybierz postać w menu.')
            return
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('room_view'):
            await SessionPerceptionMapsMixin.look(self, query)
        if not str(query or "").strip() and self.character:
            if self.server.world.room_ground_loot(self.character.room_id):
                await self.show_ground_loot()

# v12.00.8: game-mechanics-preserving sound events layered above audited methods.
from systems.v115.optional_sound import install_sound_hooks_v1208 as _sound_install_v1208
_sound_install_v1208(Session)
# v117: additive calendar/encounter guards after the native sound hooks.
from systems.seasons_v117 import install_session as _install_session_v117
_install_session_v117(Session)
