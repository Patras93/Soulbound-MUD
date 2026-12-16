# -*- coding: utf-8 -*-
"""Manual fishing, mining, woodcutting and herbalism actions."""

# v0.44.0: explicit dependencies; no compatibility-global injection.
import asyncio
from core.perf_diagnostics_v11320 import intentional_sleep
import random
import time
from core.bootstrap_economy_professions import tool_tier, tool_tier_bonus_chance, tool_tier_name, v0250_gather_hotspot
from core.classes_skills import ORE_ATLAS_LEVELS, ROOMS
from core.mines_threat import ITEMS
from core.progression_600 import PROFESSION_MAX_LEVEL
from core.progression_resources import (
    FISHING_ROOMS,
    HERBALISM_ROOMS,
    PROFESSION_COOLDOWN,
    WOODCUTTING_ROOMS,
    balanced_gather_tool_xp,
    is_mining_room,
    mine_floor_number,
    mining_mithril_currency_chance,
    v096_fishing_reward_scale,
)
from network.protocol_gameplay_utils import roll_profession_gather_quantity
from systems.dungeons_regions import profession_dungeon_floor
from systems.equipment_crafting import GEM_QUALITY_INFO, roll_mining_geode
from systems.game_feel_rewards import gather_jackpot_v11324
from systems.items_resources import (
    RARE_FISH_VARIANT_IDS,
    base_fish_species_id,
    fish_jackpot_xp_multiplier_v1138,
    fish_rarity_label,
    fish_species_rarity,
    fish_trophy_value_multiplier_v1138,
    format_fish_length,
    format_fish_weight,
    roll_fish_measurement,
    roll_fish_variant,
    roll_herb_variant,
    rare_resource_xp_multiplier_v1138,
    roll_mining_vein,
    roll_wood_variant,
)
from world.generation_systems import active_profession_event_for_room, v0140_gather_event_bonus, v0150_environment_bonus

from events.contracts import ResourceGatheredEvent
from core.mine_tunnels import mine_tunnel_coords, HORIZONTAL_MINE_DIRECTIONS, MINE_DIRECTION_LABELS
from systems.v115.profession_sites import has_site as _v115_has_site
from systems.v115.regional_crafting import grant_after_native_gather as _v115_regional_material

class SessionGatheringActionsMixin:

    async def legendary_profession_discovery_v12811(self, profession, tool_level, profession_level):
            """Exceptionally rare, genuinely sellable loot; normal gathering remains unchanged."""
            ids = {"fishing": "v12811_leviathan_pearl",
                   "mining": "v12811_worldheart_core",
                   "woodcutting": "v12811_eternal_timber",
                   "herbalism": "v12811_phoenix_bloom"}
            item_id = ids.get(profession)
            if not item_id or min(int(tool_level), int(profession_level)) < 40:
                return False
            # Roughly 0.08% to 0.5% per successful harvest. No multi-drop chain.
            chance = min(0.005, 0.0008 + 0.000012 * min(int(tool_level), int(profession_level)))
            if random.random() >= chance:
                return False
            # v1.30.0: więcej różnorodności trofeów bez zwiększania częstości dropu.
            variant_pool={
                'fishing':('v12811_leviathan_pearl','v1300_ocean_fish'),
                'mining':('v12811_worldheart_core','v1300_deep_ore','v1300_mystery_gem'),
                'woodcutting':('v12811_eternal_timber','v1300_lost_wood'),
                'herbalism':('v12811_phoenix_bloom','v1300_ancient_herb'),
            }
            item_id=random.choice(variant_pool.get(profession,(item_id,)))
            self.server.db.add_item(self.account_id, item_id, 1)
            await self.record_item_collection(item_id, source=f"Legendarne odkrycie: {profession}", announce=True)
            await self.send(f"O KURDE — WIELKIE ODKRYCIE! {ITEMS[item_id]['name']} x1. "
                            "Przedmiot trafia do plecaka. Możesz go sprzedać lub zachować na legendarną recepturę Reliktu Odkrywcy.")
            return True

    def profession_ready(self):
            now = time.time()
            remaining = PROFESSION_COOLDOWN - (now - self.last_profession_action)
            if remaining > 0:
                return False, remaining
            self.last_profession_action = now
            return True, 0.0

    def current_infinite_gather_feature(self, tool_type=None):
            """Bonus aktualnego proceduralnego sektora zbieractwa.

            Dane są zapisane w definicji pokoju, więc zwykły świat i ręcznie
            przygotowane poziomy zachowują dokładnie dotychczasowe nagrody.
            """
            room = ROOMS.get(self.character.room_id, {}) if self.character else {}
            feature = room.get("infinite_gather_feature") or {}
            event_feature = v0140_gather_event_bonus(self.character.room_id, tool_type=tool_type) if self.character else {"label":"", "quantity_bonus":0, "xp_mult":1.0}
            env_feature = v0150_environment_bonus(self.character.room_id, tool_type=tool_type) if self.character else {"label":"", "quantity_bonus":0, "xp_mult":1.0}
            global_feature = v0250_gather_hotspot(self.character.room_id, tool_type=tool_type) if self.character else {"label":"", "quantity_bonus":0, "xp_mult":1.0}
            labels = [
                str(feature.get("label", "") or ""),
                str(event_feature.get("label", "") or ""),
                str(env_feature.get("label", "") or ""),
                str(global_feature.get("label", "") or ""),
            ]
            return {
                "label": " + ".join(label for label in labels if label),
                "quantity_bonus": (
                    max(0, int(feature.get("quantity_bonus", 0) or 0))
                    + max(0, int(event_feature.get("quantity_bonus", 0) or 0))
                    + max(0, int(env_feature.get("quantity_bonus", 0) or 0))
                    + max(0, int(global_feature.get("quantity_bonus", 0) or 0))
                ),
                "xp_mult": (
                    max(1.0, float(feature.get("xp_mult", 1.0) or 1.0))
                    * max(1.0, float(event_feature.get("xp_mult", 1.0) or 1.0))
                    * max(1.0, float(env_feature.get("xp_mult", 1.0) or 1.0))
                    * max(1.0, float(global_feature.get("xp_mult", 1.0) or 1.0))
                ),
            }

    async def announce_infinite_gather_feature(self, feature):
            if not feature.get("label"):
                self.last_gather_feature_signature = None
                return
            qty = int(feature.get("quantity_bonus", 0) or 0)
            xp_mult = float(feature.get("xp_mult", 1.0) or 1.0)
            # v0.30.7: pogoda/pora i inne stałe warunki sektora nie są
            # powtarzane przy każdym połowie, wydobyciu, cięciu lub zbiorze.
            # Gdy warunki faktycznie się zmienią, nowy komunikat padnie raz.
            signature = (str(feature.get("label", "")), qty, round(xp_mult, 6))
            if signature == self.last_gather_feature_signature:
                return
            self.last_gather_feature_signature = signature
            parts = []
            if qty:
                parts.append(f"+{qty} do bazowego zbioru")
            if xp_mult > 1.0:
                parts.append(f"+{int(round((xp_mult - 1.0) * 100))} procent XP profesji i narzędzia")
            await self.send(
                f"SPECJALNY SEKTOR — {feature['label']}: " + ", ".join(parts) + "."
            )

    async def fish(self, from_auto=False):
            if self.combat_mob_key:
                await self.send("Nie możesz łowić podczas walki.")
                return
            if self.character.room_id not in FISHING_ROOMS and not active_profession_event_for_room(self.character.room_id, "fishing") and not _v115_has_site(self.character.room_id, ROOMS.get(self.character.room_id), "fishing"):
                await self.send("Tutaj nie ma odpowiedniego łowiska.")
                return
            if self.server.db.item_qty(self.account_id, "fishing_rod") <= 0:
                await self.send("Do Wędkarstwa potrzebujesz Wędki. Kup ją u Rybaka Tomasa na Targu Rybnym.")
                return
            ready, remaining = self.profession_ready()
            if not ready:
                if from_auto:
                    await intentional_sleep(max(0.05, float(remaining)))
                    ready, remaining = self.profession_ready()
                    if not ready:
                        return
                else:
                    await self.send("Musisz chwilę odczekać przed kolejnym zarzuceniem wędki.")
                    return

            tool = self.server.db.tool(self.account_id, "fishing")
            tool_level = int(tool["level"])
            profession_level = self.profession_level_for_tool("fishing")
            action_seconds = self.profession_action_seconds(
                "fishing", profession_level
            )
            await self.send(
                f"Zarzucasz Wędkę. Czas połowu: "
                f"{action_seconds} sekund."
            )
            await intentional_sleep(action_seconds)

            habitat = self.fishing_habitat()
            base_item_id = self.fishing_loot(
                tool_level, habitat=habitat
            )
            item_id = roll_fish_variant(
                base_item_id, tool_level, profession_level
            )
            base_quantity = roll_profession_gather_quantity(tool_level, profession_level, "fishing")
            if item_id != base_item_id:
                base_quantity = 1  # exceptional specimen: one find, not a bulk harvest
            gather_feature = self.current_infinite_gather_feature("fishing")
            base_quantity += gather_feature["quantity_bonus"] if item_id == base_item_id else 0
            self.store_profession_resource(item_id, base_quantity)
            item = ITEMS[item_id]
            await self.legendary_profession_discovery_v12811("fishing", tool_level, profession_level)
            resource_quest_quantity = base_quantity
            if item_id != base_item_id:
                await self.send(
                    f"RZADKI POŁÓW: {item.get('rare_resource_label', 'rzadki')}. "
                    f"Wartość wariantu x{int(item.get('rare_value_multiplier', 1) or 1)}."
                )
            await self.send(
                f"Łowisz: {item['name']} x{base_quantity}. "
                "Połów trafia do Siatki na ryby."
            )
            await self.announce_infinite_gather_feature(gather_feature)

            current_tier = tool_tier(tool_level)
            bonus_chance = min(
                0.50,
                tool_tier_bonus_chance(tool_level)
                + self.character.racial_profession_bonus_chance()
            )
            if bonus_chance > 0 and item_id == base_item_id and random.random() < bonus_chance:
                self.store_profession_resource(item_id, 1)
                resource_quest_quantity += 1
                await self.send(
                    f"Bonus Tieru {current_tier} Wędki: wyciągasz dodatkowo {item['name']} x1."
                )


            _o_kurde_gather_v11324 = gather_jackpot_v11324(
                tool_level, profession_level, random.random()
            ) if item_id == base_item_id else None
            _o_kurde_gather_xp_v11324 = 1.0
            if _o_kurde_gather_v11324:
                _o_kurde_extra_v11324 = max(1, int(resource_quest_quantity))
                self.store_profession_resource(item_id, _o_kurde_extra_v11324)
                resource_quest_quantity += _o_kurde_extra_v11324
                _o_kurde_gather_xp_v11324 = float(
                    _o_kurde_gather_v11324["xp_multiplier"]
                )
                await self.send(
                    "O KURDE — WYJĄTKOWO OBFITY POŁÓW: "
                    f"dodatkowo {ITEMS[item_id]['name']} x{_o_kurde_extra_v11324}; "
                    f"XP profesji i narzędzia x{_o_kurde_gather_xp_v11324:.2f}."
                )

            species_id = base_fish_species_id(item_id)
            trophy_value_mult = fish_trophy_value_multiplier_v1138(item_id)
            if trophy_value_mult >= 1.50:
                await self.send(
                    f"TROFEUM WĘDKARSKIE: {ITEMS[species_id]['name']}. "
                    f"Premia wartości gatunku x{trophy_value_mult:.2f}."
                )
            measurements = [
                roll_fish_measurement(item_id)
                for _ in range(max(1, resource_quest_quantity))
            ]
            best_length = max(length for length, _weight in measurements)
            best_weight = max(weight for _length, weight in measurements)
            journal_result = self.server.db.record_fish_catch(
                self.account_id, species_id, resource_quest_quantity,
                best_length, best_weight, self.character.room_id,
            )
            global_record_before_v03811 = self.server.db.fish_global_record_v022(species_id)
            global_record_v022 = self.server.db.record_fishing_global_v022(
                species_id, item_id, self.character.name, best_length, best_weight, self.account_id
            )
            try:
                self.server.db.record_server_fish_record_v03811(
                    self.account_id, self.character.name, species_id, item_id,
                    best_length, best_weight, global_record_v022,
                    had_global_record=(global_record_before_v03811 is not None),
                )
            except Exception as exc:
                print(f"FISH_SERVER_RECORD_ERROR: {type(exc).__name__}: {exc}", flush=True)
            await self.record_item_collection(
                species_id, source=self.fishing_water_type() or "łowisko",
                announce=True, record_history=False, amount=resource_quest_quantity
            )
            await self.send(
                f"Okaz: {format_fish_length(best_length)}, {format_fish_weight(best_weight)}. "
                f"Rzadkość gatunku: {fish_rarity_label(species_id)}."
            )
            if journal_result["new_species"]:
                await self.send(
                    f"NOWY GATUNEK W DZIENNIKU RYB: {ITEMS[species_id]['name']}."
                )
                self.server.db.add_lifetime_stat(
                    self.account_id, "fish_species_discovered", 1
                )
            elif journal_result["new_length_record"] or journal_result["new_weight_record"]:
                parts = []
                if journal_result["new_length_record"]:
                    parts.append(
                        f"długość {format_fish_length(journal_result['best_length_mm'])}"
                    )
                if journal_result["new_weight_record"]:
                    parts.append(
                        f"masa {format_fish_weight(journal_result['best_weight_g'])}"
                    )
                await self.send(
                    f"NOWY REKORD {ITEMS[species_id]['name']}: "
                    + ", ".join(parts) + "."
                )
                self.server.db.add_lifetime_stat(
                    self.account_id, "fish_record_updates", 1
                )
            if fish_species_rarity(species_id) == "legendary":
                if hasattr(self.server.db, 'add_server_chronicle_event_v03811'):
                    self.server.db.add_server_chronicle_event_v03811(
                        'rzadki_polow', f'{self.character.name} złowił legendarny okaz: {ITEMS[species_id]["name"]}.',
                        account_id=self.account_id, actor_name=self.character.name,
                        subject_id=species_id, subject_name=ITEMS[species_id]['name'], importance=3)
                self.server.db.add_lifetime_stat(
                    self.account_id, "legendary_fish_caught", resource_quest_quantity
                )
            if global_record_v022.get("new_global_length") or global_record_v022.get("new_global_weight") or global_record_v022.get("new_global_rarest"):
                parts=[]
                if global_record_v022.get("new_global_length"): parts.append("rekord długości serwera")
                if global_record_v022.get("new_global_weight"): parts.append("rekord masy serwera")
                if global_record_v022.get("new_global_rarest"): parts.append("najrzadszy okaz serwera")
                await self.send("REKORDY WĘDKARSKIE — " + ", ".join(parts) + ".")

            await self.announce_gathering_order_progress_v0713("fish", resource_quest_quantity)
            await self.server.events.publish(ResourceGatheredEvent(
                session=self, action="fishing", item_id=item_id, quantity=resource_quest_quantity,
                category="fish", bounty_kind="fish", dynamic_kind="fish", legendary_kind="fish",
                faction="waters", faction_reason="fishing", lifetime_stat="fish_caught",
                secondary_category=f"fish_{habitat}", distinct_category="fish",
                distinct_item_id=species_id,
                rare_achievement="rare_fish_caught" if item_id in RARE_FISH_VARIANT_IDS else None,
                rare_lifetime_stat="rare_fish_caught" if item_id in RARE_FISH_VARIANT_IDS else None,
            ))
            await _v115_regional_material(self, "fishing")

            fish_xp_scale = v096_fishing_reward_scale(profession_level)
            floor_xp_mult = gather_feature["xp_mult"]
            jackpot_xp_mult = fish_jackpot_xp_multiplier_v1138(item_id)
            profession_xp = max(
                1,
                int(round(
                    (10 + random.randint(0, 5))
                    * fish_xp_scale
                    * floor_xp_mult
                    * jackpot_xp_mult
                    * _o_kurde_gather_xp_v11324
                )),
            )
            tool_xp = balanced_gather_tool_xp(
                "fishing",
                max(
                    1,
                    int(round(
                        (8 + random.randint(0, 4))
                        * fish_xp_scale
                        * floor_xp_mult
                        * min(2.75, jackpot_xp_mult)
                        * _o_kurde_gather_xp_v11324
                    )),
                ),
            )
            if jackpot_xp_mult >= 1.35:
                await self.send(
                    f"BONUS ZA WYJĄTKOWY POŁÓW: Wędkarstwo i Wędka x{jackpot_xp_mult:.2f} XP."
                )
            fish_content_level = self.profession_content_level_v11342(
                item_id=base_item_id
            )
            messages, profession_level, new_tool_level = self.grant_profession_progress(
                "Wędkarstwo", profession_xp, "fishing", tool_xp,
                content_level=fish_content_level, content_key=item_id,
            )
            for msg in messages:
                await self.send(msg)
            await self.sync_extended_achievements()
            if ITEMS.get(base_item_id, {}).get("deep_ocean") or ROOMS.get(self.character.room_id, {}).get("deep_ocean_fishing"):
                try:
                    self.server.db.conn.execute(
                        "UPDATE ocean_ship_v1000 SET deep_catches=deep_catches+1 WHERE account_id=?",
                        (self.account_id,),
                    )
                    map_name = self.maybe_grant_ocean_treasure_map_v1000() if hasattr(self, "maybe_grant_ocean_treasure_map_v1000") else None
                    self.server.db.conn.commit()
                    if map_name:
                        await self.send(f"MAPA SKARBU: podczas połowu znajdujesz {map_name}. Wpisz skarby.")
                except Exception as exc:
                    print(f"OCEAN_TREASURE_MAP_GRANT_ERROR: {type(exc).__name__}: {exc}", flush=True)
            if new_tool_level != tool_level:
                await self.send(
                    f"Wędka ma teraz poziom {new_tool_level}, Tier "
                    f"{tool_tier(new_tool_level)}: "
                    f"{tool_tier_name('fishing', new_tool_level)}."
                )

    async def mine(self, from_auto=False, direction=None):
            if direction in HORIZONTAL_MINE_DIRECTIONS and mine_tunnel_coords(
                self.character.room_id, self.account_id) is None:
                await self.send('Boczne chodniki można drążyć tylko wewnątrz Kopalni Głębinowej.')
                return
            if self.combat_mob_key:
                await self.send("Nie możesz wydobywać podczas walki.")
                return
            if not is_mining_room(self.character.room_id) and not active_profession_event_for_room(self.character.room_id, "mining") and not _v115_has_site(self.character.room_id, ROOMS.get(self.character.room_id), "mining"):
                await self.send("Tutaj nie ma odpowiedniego złoża.")
                return
            if self.server.db.item_qty(self.account_id, "pickaxe") <= 0:
                await self.send("Do Górnictwa potrzebujesz Kilofa. Kup go u Górnika Torena przy Wejściu do Kopalni Głębinowej.")
                return
            ready, remaining = self.profession_ready()
            if not ready:
                if from_auto:
                    await intentional_sleep(max(0.05, float(remaining)))
                    ready, remaining = self.profession_ready()
                    if not ready:
                        return
                else:
                    await self.send("Musisz chwilę odczekać przed kolejnym uderzeniem kilofa.")
                    return

            tool = self.server.db.tool(self.account_id, "mining")
            tool_level = int(tool["level"])
            profession_level = self.profession_level_for_tool("mining")
            action_seconds = self.profession_action_seconds(
                "mining", profession_level
            )
            await self.send(
                f"Rozpoczynasz wydobycie Kilofem. "
                f"Czas wydobycia: {action_seconds} sekund."
            )
            await intentional_sleep(action_seconds)

            gather_feature = self.current_infinite_gather_feature("mining")
            item_id = self.mining_loot(
                tool_level, self.character.room_id
            )

            if not item_id or item_id not in ITEMS:
                await self.send("Nie udało się odnaleźć prawidłowego urobku dla tego poziomu kopalni.")
                return

            vein = roll_mining_vein(
                tool_level, profession_level, mine_floor_number(self.character.room_id)
                if profession_dungeon_floor(self.character.room_id)[0] != "crystal_mine"
                else max(1, int(profession_dungeon_floor(self.character.room_id)[1]) * 10)
            )
            vein_quantity = int(vein["quantity"]) + (gather_feature["quantity_bonus"] if vein["key"] != "legendary" else 0)
            self.store_profession_resource(item_id, vein_quantity)
            mined_resource_quantity = vein_quantity
            await self.legendary_profession_discovery_v12811("mining", tool_level, profession_level)
            item = ITEMS[item_id]
            await self.record_item_collection(
                item_id, source="Górnictwo", announce=True, record_history=False, amount=vein_quantity
            )
            await self.send(
                f"ŻYŁA: {vein['name']}. "
                f"Wydobywasz: {item['name']} x{vein_quantity}. "
                "Urobek trafia do Sakwy górniczej."
            )
            await self.announce_infinite_gather_feature(gather_feature)

            current_tier = tool_tier(tool_level)
            bonus_chance = min(
                0.50,
                tool_tier_bonus_chance(tool_level)
                + self.character.racial_profession_bonus_chance()
            )
            if bonus_chance > 0 and vein["key"] != "legendary" and random.random() < bonus_chance:
                self.store_profession_resource(item_id, 1)
                mined_resource_quantity += 1
                await self.send(
                    f"Bonus Tieru {current_tier} Kilofa: wydobywasz dodatkowo {item['name']} x1."
                )


            _o_kurde_gather_v11324 = gather_jackpot_v11324(
                tool_level, profession_level, random.random()
            ) if vein["key"] != "legendary" else None
            _o_kurde_gather_xp_v11324 = 1.0
            if _o_kurde_gather_v11324:
                _o_kurde_extra_v11324 = max(1, int(mined_resource_quantity))
                self.store_profession_resource(item_id, _o_kurde_extra_v11324)
                mined_resource_quantity += _o_kurde_extra_v11324
                _o_kurde_gather_xp_v11324 = float(
                    _o_kurde_gather_v11324["xp_multiplier"]
                )
                await self.send(
                    "O KURDE — WYJĄTKOWO OBFITY UROBEK: "
                    f"dodatkowo {ITEMS[item_id]['name']} x{_o_kurde_extra_v11324}; "
                    f"XP profesji i narzędzia x{_o_kurde_gather_xp_v11324:.2f}."
                )

            # v0.34.4: Mithril jest walutą, nie rudą. Jest niezależnym bonusem
            # i nigdy nie zastępuje normalnego urobku.
            floor_for_currency = mine_floor_number(self.character.room_id)
            dungeon_for_currency, dungeon_floor_for_currency = profession_dungeon_floor(self.character.room_id)
            if dungeon_for_currency == "crystal_mine":
                floor_for_currency = min(PROFESSION_MAX_LEVEL, max(1, int(dungeon_floor_for_currency) * 10))
            mithril_chance = mining_mithril_currency_chance(
                tool_level, profession_level, floor_for_currency or 1
            )
            if mithril_chance > 0 and random.random() < mithril_chance:
                self.character.mithril += 1
                self.server.db.save_character(self.character)
                self.server.db.add_lifetime_stat(self.account_id, "mithril_mined", 1)
                await self.send(
                    "MITHRIL: odkrywasz czysty mithril walutowy x1. "
                    "Trafia bezpośrednio do wspólnego portfela konta."
                )

            gem_id = self.mining_gem_drop(
                tool_level, profession_level, self.character.room_id,
            )
            if gem_id:
                self.store_profession_resource(gem_id, 1)
                quality = ITEMS[gem_id].get("gem_quality", "raw")
                quality_text = GEM_QUALITY_INFO.get(quality, GEM_QUALITY_INFO["raw"])["label"]
                await self.send(
                    f"KLEJNOT {quality_text.upper()}: znajdujesz {ITEMS[gem_id]['name']} x1. "
                    "Kamień trafia do Sakwy Górnika."
                )
                await self.record_item_collection(
                    gem_id, source="Górnictwo: klejnot", announce=True, record_history=False
                )
                await self.advance_achievement("gems_found", 1)
                self.server.db.add_lifetime_stat(self.account_id, "gems_found", 1)

            floor_for_geode = mine_floor_number(self.character.room_id)
            dungeon_name, dungeon_floor = profession_dungeon_floor(self.character.room_id)
            if dungeon_name == "crystal_mine":
                floor_for_geode = min(PROFESSION_MAX_LEVEL, int(dungeon_floor) * 10)
            geode_id = roll_mining_geode(
                tool_level, profession_level, floor_for_geode or 1
            )
            if geode_id:
                self.store_profession_resource(geode_id, 1)
                await self.send(
                    f"GEODA: znajdujesz {ITEMS[geode_id]['name']} x1. "
                    "Trafia do Sakwy Górnika. Otwórz: open geode / otwórz geodę."
                )

            await self.announce_gathering_order_progress_v0713("ore", mined_resource_quantity)
            await self.server.events.publish(ResourceGatheredEvent(
                session=self, action="mining", item_id=item_id, quantity=mined_resource_quantity,
                category="ore", bounty_kind="mine", dynamic_kind="mine", legendary_kind="gather",
                faction="miners", faction_reason="mining", lifetime_stat="ore_mined",
            ))
            await _v115_regional_material(self, "mining")

            floor_xp_mult = gather_feature["xp_mult"]
            vein_xp_mult = {
                "common": 1.00,
                "rich": 1.25,
                "crystal": 1.70,
                "legendary": 2.75,
            }.get(str(vein.get("key") or "common"), 1.00)
            if vein_xp_mult >= 1.50:
                await self.send(
                    f"JACKPOT GÓRNICZY: {vein['name']}. Profession/Tool XP x{vein_xp_mult:.2f}."
                )
            mining_content_level = max(
                1,
                int(
                    ORE_ATLAS_LEVELS.get(
                        item_id,
                        self.profession_content_level_v11342(item_id=item_id),
                    )
                    or 1
                ),
            )
            messages, profession_level, new_tool_level = self.grant_profession_progress(
                "Górnictwo",
                max(
                    1,
                    int(round(
                        (10 + random.randint(0, 5))
                        * floor_xp_mult
                        * vein_xp_mult
                        * _o_kurde_gather_xp_v11324
                    )),
                ),
                "mining",
                balanced_gather_tool_xp(
                    "mining",
                    max(
                        1,
                        int(round(
                            (8 + random.randint(0, 4))
                            * floor_xp_mult
                            * vein_xp_mult
                            * _o_kurde_gather_xp_v11324
                        )),
                    ),
                ),
                content_level=mining_content_level, content_key=item_id,
            )
            for msg in messages:
                await self.send(msg)
            await self.sync_extended_achievements()
            if new_tool_level != tool_level:
                await self.send(
                    f"Kilof ma teraz poziom {new_tool_level}, Tier "
                    f"{tool_tier(new_tool_level)}: "
                    f"{tool_tier_name('mining', new_tool_level)}."
                )
            if new_tool_level >= 80 and tool_level < 80:
                await self.send(
                    "Twój Kilof osiągnął poziom 80. Od poziomu kopalni 80 możesz znaleźć mithril bezpośrednio jako walutę."
                )

            floor = mine_floor_number(self.character.room_id)
            if floor is not None and direction in HORIZONTAL_MINE_DIRECTIONS:
                pos = mine_tunnel_coords(self.character.room_id, self.account_id)
                if pos is None:
                    return
                level, x, y = pos
                result = self.server.db.mine_tunnel_hit_v1251(
                    self.account_id, level, x, y, direction)
                if result['opened']:
                    if result['new']:
                        from core.mine_world_v1260 import geology_v1260
                        dx,dy = HORIZONTAL_MINE_DIRECTIONS[direction]
                        nx,ny=x+dx,y+dy
                        geo=geology_v1260(level,nx,ny)
                        discovery=self.server.db.mine_discover_v1260(
                            self.account_id,level,nx,ny,self.character.name)
                        if discovery['new']:
                            await self.send(f'ODKRYCIE KOPALNI: {geo["name"]}. {geo["description"]}')
                        if discovery['global_first'] and geo['kind'] in ('rare_ore','vault','ruins','chamber','lost_city','ancient_kingdom','giant_cavern'):
                            await self.send('LEGENDARNE ODKRYCIE: jako pierwszy odkrywasz tę komnatę!')
                            if hasattr(self.server.db,'add_server_chronicle_event_v03811'):
                                self.server.db.add_server_chronicle_event_v03811(
                                    'odkrycie', f'{self.character.name} jako pierwszy odkrył {geo["name"]} '
                                    f'na poziomie {level}, X={nx}, Y={ny}.',
                                    account_id=self.account_id,actor_name=self.character.name,
                                    subject_id=f'mine:{level}:{nx}:{ny}',subject_name=geo['name'],importance=3,
                                    event_key=f'mine:first:{level}:{nx}:{ny}')
                    await self.send(
                        f'PRZEBITY CHODNIK: {MINE_DIRECTION_LABELS[direction]}. '
                        f'Otwierasz przejście na poziomie {level}.')
                    # Movement uses the same validation as any other passage;
                    # when auto-digging we must NOT cancel the running task.
                    if from_auto and self.auto_mining:
                        await self.move(direction, preserve_auto_mining=True)
                    else:
                        await self.move(direction)
                else:
                    await self.send(
                        f'Ściana {MINE_DIRECTION_LABELS[direction]}: '
                        f"{result['hits']} z {result['required_hits']} uderzeń.")
                return
            if floor is not None:
                wall = self.server.db.add_mine_wall_hit(
                    self.account_id, floor
                )
                if wall["unlocked_floor"] is not None:
                    unlocked = wall["unlocked_floor"]
                    await self.send(
                        f"Przebijasz ścianę w dół! "
                        f"Odblokowano Kopalnię - poziom {unlocked}."
                    )
                    if (from_auto and self.auto_mining) or direction == 'down':
                        descended = await self.auto_mine_descend_if_unlocked() if from_auto else False
                        if direction == 'down' and not from_auto:
                            await self.move('down')
                            descended = True
                        if not descended and from_auto:
                            await self.send(
                                "Ściana jest przebita, ale auto-kopanie "
                                "nie może bezpiecznie zejść w dół."
                            )
                elif floor == wall["max_floor_unlocked"]:
                    required_hits = wall["wall_required_hits"]
                    await self.send(
                        f"Ściana w dół: {wall['wall_hits']} z "
                        f"{required_hits} uderzeń."
                    )

    async def woodcut(self, from_auto=False):
            if self.combat_mob_key:
                await self.send("Nie możesz ścinać drzew podczas walki.")
                return
            if self.character.room_id not in WOODCUTTING_ROOMS and not active_profession_event_for_room(self.character.room_id, "woodcutting") and not _v115_has_site(self.character.room_id, ROOMS.get(self.character.room_id), "woodcutting"):
                await self.send("Tutaj nie ma odpowiednich drzew do Drwalstwa.")
                return
            if self.server.db.item_qty(self.account_id, "saw") <= 0:
                await self.send("Do Drwalstwa potrzebujesz Piły. Kup ją u Mistrza Drwalstwa Orena w Leśniczówce.")
                return
            ready, remaining = self.profession_ready()
            if not ready:
                if from_auto:
                    await intentional_sleep(max(0.05, float(remaining)))
                    ready, remaining = self.profession_ready()
                    if not ready:
                        return
                else:
                    await self.send("Musisz chwilę odczekać przed kolejnym cięciem.")
                    return

            tool = self.server.db.tool(self.account_id, "woodcutting")
            tool_level = int(tool["level"])
            profession_level = self.profession_level_for_tool("woodcutting")
            action_seconds = self.profession_action_seconds(
                "woodcutting", profession_level
            )
            await self.send(
                f"Rozpoczynasz cięcie Piłą. "
                f"Czas cięcia: {action_seconds} sekund."
            )
            await intentional_sleep(action_seconds)

            base_item_id = self.woodcutting_loot(
                tool_level, self.character.room_id
            )
            item_id = roll_wood_variant(
                base_item_id, tool_level, profession_level
            )
            base_quantity = roll_profession_gather_quantity(tool_level, profession_level, "woodcutting")
            if item_id != base_item_id:
                base_quantity = 1  # exceptional specimen: one find, not a bulk harvest
            gather_feature = self.current_infinite_gather_feature("woodcutting")
            base_quantity += gather_feature["quantity_bonus"] if item_id == base_item_id else 0
            self.store_profession_resource(item_id, base_quantity)
            resource_quest_quantity = base_quantity
            item = ITEMS[item_id]
            await self.legendary_profession_discovery_v12811("woodcutting", tool_level, profession_level)
            if item_id != base_item_id:
                await self.send(
                    f"RZADKI WARIANT DRZEWA: "
                    f"{item.get('rare_resource_label', 'rzadki')}."
                )
            await self.send(
                f"Pozyskujesz: {item['name']} x{base_quantity}. "
                "Drewno trafia na Stos drewna."
            )
            await self.announce_infinite_gather_feature(gather_feature)

            current_tier = tool_tier(tool_level)
            bonus_chance = min(
                0.50,
                tool_tier_bonus_chance(tool_level)
                + self.character.racial_profession_bonus_chance()
            )
            if bonus_chance > 0 and item_id == base_item_id and random.random() < bonus_chance:
                self.store_profession_resource(item_id, 1)
                resource_quest_quantity += 1
                await self.send(
                    f"Bonus Tieru {current_tier} Piły: pozyskujesz dodatkowo {item['name']} x1."
                )


            _o_kurde_gather_v11324 = gather_jackpot_v11324(
                tool_level, profession_level, random.random()
            ) if item_id == base_item_id else None
            _o_kurde_gather_xp_v11324 = 1.0
            if _o_kurde_gather_v11324:
                _o_kurde_extra_v11324 = max(1, int(resource_quest_quantity))
                self.store_profession_resource(item_id, _o_kurde_extra_v11324)
                resource_quest_quantity += _o_kurde_extra_v11324
                _o_kurde_gather_xp_v11324 = float(
                    _o_kurde_gather_v11324["xp_multiplier"]
                )
                await self.send(
                    "O KURDE — WYJĄTKOWO OBFITY ZBIÓR DREWNA: "
                    f"dodatkowo {ITEMS[item_id]['name']} x{_o_kurde_extra_v11324}; "
                    f"XP profesji i narzędzia x{_o_kurde_gather_xp_v11324:.2f}."
                )

            await self.record_item_collection(
                item_id, source="Drwalstwo", announce=True, record_history=False, amount=resource_quest_quantity
            )
            await self.announce_gathering_order_progress_v0713("wood", resource_quest_quantity)
            await self.server.events.publish(ResourceGatheredEvent(
                session=self, action="woodcutting", item_id=item_id, quantity=resource_quest_quantity,
                category="wood", bounty_kind="wood", dynamic_kind="wood", legendary_kind="gather",
                faction="green_path", faction_reason="woodcutting", lifetime_stat="wood_gathered",
            ))
            await _v115_regional_material(self, "woodcutting")

            floor_xp_mult = gather_feature["xp_mult"]
            rare_xp_mult = rare_resource_xp_multiplier_v1138(item_id)
            if rare_xp_mult >= 1.35:
                await self.send(
                    f"BONUS ZA WYJĄTKOWE DREWNO: Drwalstwo i Piła x{rare_xp_mult:.2f} XP."
                )
            wood_content_level = self.profession_content_level_v11342(
                item_id=item_id
            )
            messages, profession_level, new_tool_level = self.grant_profession_progress(
                "Drwalstwo",
                max(
                    1,
                    int(round(
                        (10 + random.randint(0, 5))
                        * floor_xp_mult
                        * rare_xp_mult
                        * _o_kurde_gather_xp_v11324
                    )),
                ),
                "woodcutting",
                balanced_gather_tool_xp(
                    "woodcutting",
                    max(
                        1,
                        int(round(
                            (8 + random.randint(0, 4))
                            * floor_xp_mult
                            * rare_xp_mult
                            * _o_kurde_gather_xp_v11324
                        )),
                    ),
                ),
                content_level=wood_content_level, content_key=item_id,
            )
            for msg in messages:
                await self.send(msg)
            await self.sync_extended_achievements()
            if new_tool_level != tool_level:
                await self.send(
                    f"Piła ma teraz poziom {new_tool_level}, Tier "
                    f"{tool_tier(new_tool_level)}: "
                    f"{tool_tier_name('woodcutting', new_tool_level)}."
                )

    async def gather_herb(self, from_auto=False):
            if self.character.room_id == "herbalist_hut":
                await self.send("W Chacie Zielarki nie zbiera się ziół. Wyjdź na teren zielarski.")
                return
            if self.combat_mob_key:
                await self.send("Nie możesz zbierać ziół podczas walki.")
                return
            if self.character.room_id not in HERBALISM_ROOMS and not active_profession_event_for_room(self.character.room_id, "herbalism") and not _v115_has_site(self.character.room_id, ROOMS.get(self.character.room_id), "herbalism"):
                await self.send("Tutaj nie ma odpowiednich ziół.")
                return
            if self.server.db.item_qty(self.account_id, "herbalist_sickle") <= 0:
                await self.send("Do Zielarstwa potrzebujesz Sierpa Zielarskiego. Kup go u Mistrzyni Zielarstwa Seny w Ogrodzie Zielarskim.")
                return
            ready, remaining = self.profession_ready()
            if not ready:
                if from_auto:
                    await intentional_sleep(max(0.05, float(remaining)))
                    ready, remaining = self.profession_ready()
                    if not ready:
                        return
                else:
                    await self.send("Musisz chwilę odczekać przed kolejnym zbiorem.")
                    return

            tool = self.server.db.tool(self.account_id, "herbalism")
            old_level = int(tool["level"])
            profession_level = self.profession_level_for_tool("herbalism")
            action_seconds = self.profession_action_seconds(
                "herbalism", profession_level
            )
            await self.send(
                f"Rozpoczynasz zbiór Sierpem Zielarskim. "
                f"Czas zbioru: {action_seconds} sekund."
            )
            await intentional_sleep(action_seconds)

            if self.character.room_id == "herbalist_hut":
                await self.send("Zbiór przerwany: w Chacie Zielarki nie zbiera się ziół.")
                return
            base_item_id = self.herbalism_loot(
                old_level, self.character.room_id
            )
            item_id = roll_herb_variant(
                base_item_id, old_level, profession_level
            )
            base_quantity = roll_profession_gather_quantity(old_level, profession_level, "herbalism")
            if item_id != base_item_id:
                base_quantity = 1  # exceptional specimen: one find, not a bulk harvest
            gather_feature = self.current_infinite_gather_feature("herbalism")
            base_quantity += gather_feature["quantity_bonus"] if item_id == base_item_id else 0
            self.store_profession_resource(item_id, base_quantity)
            resource_quest_quantity = base_quantity
            await self.legendary_profession_discovery_v12811("herbalism", old_level, profession_level)
            if item_id != base_item_id:
                await self.send(
                    f"RZADKI WARIANT ROŚLINY: "
                    f"{ITEMS[item_id].get('rare_resource_label', 'rzadki')}."
                )
            await self.send(
                f"Zbierasz: {ITEMS[item_id]['name']} x{base_quantity}. "
                "Roślina trafia do Torby Zielarskiej."
            )
            await self.announce_infinite_gather_feature(gather_feature)

            bonus_chance = min(
                0.50,
                tool_tier_bonus_chance(old_level) + self.character.racial_profession_bonus_chance()
            )
            if bonus_chance > 0 and item_id == base_item_id and random.random() < bonus_chance:
                self.store_profession_resource(item_id, 1)
                resource_quest_quantity += 1
                await self.send(
                    f"Bonus Tieru {tool_tier(old_level)} Sierpa Zielarskiego: "
                    f"zbierasz dodatkowo {ITEMS[item_id]['name']} x1."
                )


            _o_kurde_gather_v11324 = gather_jackpot_v11324(
                old_level, profession_level, random.random()
            ) if item_id == base_item_id else None
            _o_kurde_gather_xp_v11324 = 1.0
            if _o_kurde_gather_v11324:
                _o_kurde_extra_v11324 = max(1, int(resource_quest_quantity))
                self.store_profession_resource(item_id, _o_kurde_extra_v11324)
                resource_quest_quantity += _o_kurde_extra_v11324
                _o_kurde_gather_xp_v11324 = float(
                    _o_kurde_gather_v11324["xp_multiplier"]
                )
                await self.send(
                    "O KURDE — WYJĄTKOWO OBFITY ZBIÓR ZIÓŁ: "
                    f"dodatkowo {ITEMS[item_id]['name']} x{_o_kurde_extra_v11324}; "
                    f"XP profesji i narzędzia x{_o_kurde_gather_xp_v11324:.2f}."
                )

            await self.record_item_collection(
                item_id, source="Zielarstwo", announce=True, record_history=False, amount=resource_quest_quantity
            )
            await self.announce_gathering_order_progress_v0713("herb", resource_quest_quantity)
            await self.server.events.publish(ResourceGatheredEvent(
                session=self, action="herbalism", item_id=item_id, quantity=resource_quest_quantity,
                category="herb", bounty_kind="herb", dynamic_kind="herb", legendary_kind="gather",
                faction="green_path", faction_reason="herbalism", lifetime_stat="herbs_gathered",
            ))
            await _v115_regional_material(self, "herbalism")

            floor_xp_mult = gather_feature["xp_mult"]
            rare_xp_mult = rare_resource_xp_multiplier_v1138(item_id)
            if rare_xp_mult >= 1.35:
                await self.send(
                    f"BONUS ZA WYJĄTKOWĄ ROŚLINĘ: Zielarstwo i Sierp x{rare_xp_mult:.2f} XP."
                )
            herb_content_level = self.profession_content_level_v11342(
                item_id=item_id
            )
            messages, profession_level, new_tool_level = self.grant_profession_progress(
                "Zielarstwo",
                max(
                    1,
                    int(round(
                        (10 + random.randint(0, 5))
                        * floor_xp_mult
                        * rare_xp_mult
                        * _o_kurde_gather_xp_v11324
                    )),
                ),
                "herbalism",
                balanced_gather_tool_xp(
                    "herbalism",
                    max(
                        1,
                        int(round(
                            (8 + random.randint(0, 4))
                            * floor_xp_mult
                            * rare_xp_mult
                            * _o_kurde_gather_xp_v11324
                        )),
                    ),
                ),
                content_level=herb_content_level, content_key=item_id,
            )
            for msg in messages:
                await self.send(msg)
            await self.sync_extended_achievements()
            if new_tool_level != old_level:
                await self.send(
                    f"Sierp Zielarski ma teraz poziom {new_tool_level}, Tier "
                    f"{tool_tier(new_tool_level)}: {tool_tier_name('herbalism', new_tool_level)}."
                )
