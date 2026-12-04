# -*- coding: utf-8 -*-
"""Declarative command router introduced in Soulbound v0.39.0.

Simple commands are data here; only commands with custom branching remain in
command_loop.py. This keeps aliases and direct handler calls easy to audit.
"""
from systems.runtime_activation import enabled as _sb107_runtime_enabled

import asyncio

from core.command_catalog import COMMAND_CATALOG, COMMAND_LOOP_BREAK
from network.protocol_gameplay_utils import normalize_lookup_text
from world.economy_quests import LOOT_FILTER_INPUTS

COMMAND_TEXT = object()
COMMAND_NAME = object()

COMMAND_REGISTRY = {
    'bronduszy': ('soul_weapon_command_v10500', (COMMAND_TEXT,), {}),
    'bronzywiol': ('soul_weapon_command_v10500', (COMMAND_TEXT,), {}),
    'imperium7': ('imperium7_command', (COMMAND_TEXT,), {}),
    'profesje6': ('profesje6_command', (COMMAND_TEXT,), {}),
    # v11.00.6: readable player commands; numeric historical names remain valid.
    'profesja': ('profesje6_command', (COMMAND_TEXT,), {}),
    'pracuj': ('profession_work_shortcut_v1106', (COMMAND_TEXT,), {}),
    'czynnosci': ('handle_custom_activities_v3500', (COMMAND_TEXT,), {}),
    'karawana': ('imperium_caravan_shortcut_v1106', (COMMAND_TEXT,), {}),
    'lowy': ('imperium_hunts_shortcut_v1106', (COMMAND_TEXT,), {}),
    'wyprawa': ('imperium_voyage_shortcut_v1106', (COMMAND_TEXT,), {}),
    'rozbudowa': ('imperium7_command', (COMMAND_TEXT,), {}),
    'lowiectwo': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Łowiectwo'), {}),
    'rolnictwo': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Rolnictwo'), {}),
    'hodowla': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Hodowla zwierząt'), {}),
    'okretnictwo': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Okrętownictwo'), {}),
    'murarstwo': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Murarstwo'), {}),
    'inzynieria': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Inżynieria'), {}),
    'kupiectwo': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Kupiectwo'), {}),
    'zeglarstwo': ('profession_named_shortcut_v1106', (COMMAND_TEXT, 'Żeglarstwo'), {}),
    'mistrzprof': ('master_professions_v2200', (COMMAND_TEXT,), {}),
    'tytani': ('titan_command_v2100', (COMMAND_TEXT,), {}),
    'lochy7': ('dungeon_secrets_command_v2100', (COMMAND_TEXT,), {}),
    'wymiary': ('dimensions_v2000', (COMMAND_TEXT,), {}),
    'ocean5': ('ocean5_v2000', (COMMAND_TEXT,), {}),
    'frakcje': ('factions_v2000', (COMMAND_TEXT,), {}),
    'arena': ('arena_v2000', (COMMAND_TEXT,), {}),
    'podziemia': ('underground_guide_v1900', (COMMAND_TEXT,), {}),
    'taktyka': ('tactics_v1800', (COMMAND_TEXT,), {}),
    'mistrzostwo': ('class_mastery_v1800', (COMMAND_TEXT,), {}),
    'bogowie': ('chaos_bosses_v1800', (COMMAND_TEXT,), {}),
    'reakcje': ('reactions_info_v1800', (COMMAND_TEXT,), {}),
    'fame': ('fame_v1702', (COMMAND_TEXT,), {}),
    'miniony': ('minions_v11665', (COMMAND_TEXT,), {}),
    'minion': ('minions_v11665', (COMMAND_TEXT,), {}),
    # v116.67: cast/c are aliases of canonical 'skill', not separate
    # minion handlers. Retired player summons cannot be called through them.
    'mag': ('mage_elementals_v1702', (COMMAND_TEXT,), {}),
    'zywiolak': ('mage_elementals_v1702', (COMMAND_TEXT,), {}),
    'niebo': ('sky_v1700', (COMMAND_TEXT,), {}),
    'chowaniec': ('summons_v1700', (COMMAND_TEXT,), {}),
    'chowance': ('summons_v1700', (COMMAND_TEXT,), {}),
    'nekro': ('necro_v1700', (COMMAND_TEXT,), {}),
    'druid': ('druid_v1700', (COMMAND_TEXT,), {}),
    'call': ('druid_call_v1708', (COMMAND_TEXT,), {}),
    'order': ('druid_order_v1708', (COMMAND_TEXT,), {}),
    'miasto': ('city_v1700', (COMMAND_TEXT,), {}),
    'przebudzenie': ('classes_v1700', (COMMAND_TEXT,), {}),
    'era60': ('era_legends_v1600', (COMMAND_TEXT,), {}),
    'kontynent': ('forgotten_continent_v1500', (COMMAND_TEXT,), {}),
    'lochy50': ('forgotten_dungeons_v1500', (COMMAND_TEXT,), {}),
    'medale': ('legendary_achievements_v1370', (COMMAND_TEXT,), {}),
    'kronikapostaci': ('legendary_achievements_v1370', ('kronika',), {}),
    'gospodarka': ('economy4_command_v1360', (COMMAND_TEXT,), {}),
    'handel4': ('economy4_command_v1360', (COMMAND_TEXT,), {}),
    'ocean4': ('ocean4_command_v1350', (COMMAND_TEXT,), {}),
    'flotabitwa': ('ocean4_command_v1350', (COMMAND_TEXT,), {}),
    'ery': ('show_six_eras_v1310', (COMMAND_TEXT,), {}),
    'dziedzictwo': ('soul_legacy_v1330', (COMMAND_TEXT,), {}),
    'imperium': ('imperial_command_v1320', (COMMAND_TEXT,), {}),
    'armia': ('army_command_v1320', (COMMAND_TEXT,), {}),
    'oblezenie': ('siege_command_v1320', (COMMAND_TEXT,), {}),
    'aukcja': ('auction_command_v1320', (COMMAND_TEXT,), {}),
    'stocznia': ('shipyard_command_v1320', (COMMAND_TEXT,), {}),
    'classguild': ('show_guild', (COMMAND_TEXT,), {}),
    'guildquest': ('guild_class_quest', (COMMAND_TEXT,), {}),
    'guildexam': ('guild_exam', (COMMAND_TEXT,), {}),
    'guildbounty': ('guild_bounty', (COMMAND_TEXT,), {}),
    'bounty': ('handle_bounty', (COMMAND_TEXT,), {}),
    'hunters1225': ('handle_hunters_v1225', (COMMAND_TEXT,), {}),
    'legendarycontracts': ('handle_legendary_contracts_v022', (COMMAND_TEXT,), {}),
    'worldprojects': ('show_world_projects_v022', (COMMAND_TEXT,), {}),
    'worldproject': ('handle_world_project_v022', (COMMAND_TEXT,), {}),
    'fishrecords': ('show_fish_records_v022', (COMMAND_TEXT,), {}),
    'chronicle': ('show_server_chronicle_v03811', (COMMAND_TEXT,), {}),
    'help': ('show_help', (COMMAND_TEXT,), {}),
    'wimpy': ('handle_wimpy', (COMMAND_TEXT,), {}),
    'eventxp': ('show_double_xp_event', (), {}),
    'adwent': ('advent_v108', (COMMAND_TEXT,), {}),
    'tempoexp': ('tempo_exp_v108', (COMMAND_TEXT,), {}),
    'encoding': ('set_encoding', (COMMAND_TEXT,), {}),
    'describe': ('describe_target', (COMMAND_TEXT,), {}),
    'changes': ('show_latest_changes', (COMMAND_TEXT,), {}),
    'progress': ('show_progress', (COMMAND_TEXT,), {}),
    'gaps': ('show_progress_gaps_v0590', (COMMAND_TEXT,), {}),
    'craftorders': ('handle_crafting_orders_v0600', (COMMAND_TEXT,), {}),
    'compareeq': ('compare_equipment_v0600', (COMMAND_TEXT,), {}),
    'itemsource': ('show_item_sources_v0610', (COMMAND_TEXT,), {}),
    'itemuses': ('show_item_uses_v0611', (COMMAND_TEXT,), {}),
    'recipegaps': ('show_recipe_gaps_v0611', (COMMAND_TEXT,), {}),
    'availablerecipes': ('show_available_recipes_v0611', (COMMAND_TEXT,), {}),
    'reciperoute': ('show_recipe_route_v0614', (COMMAND_TEXT,), {}),
    'historybuffer': ('show_history_buffer', (COMMAND_TEXT,), {}),
    'regionprogress': ('show_region_progress', (), {}),
    'exploration': ('show_exploration', (COMMAND_TEXT,), {}),
    'ep': ('show_exploration_points_v3007', (COMMAND_TEXT,), {}),
    'achievements': ('achievements_plus_v1192', (COMMAND_TEXT,), {}),
    'navigation2': ('navigation_v1191', (COMMAND_TEXT,), {}),
    'career2': ('career_v1192', (COMMAND_TEXT,), {}),
    'greatworld': ('great_world_v1200', (COMMAND_TEXT,), {}),
    'marketquotes1260': ('market_quotes_command_v1260', (COMMAND_TEXT,), {}),
    'grandex1260': ('grand_expedition_v1260', (COMMAND_TEXT,), {}),
    'legendaryexpeditions1210': ('legendary_expeditions_v1210', (COMMAND_TEXT,), {}),
    'titles': ('show_titles', (), {}),
    'title': ('set_title', (COMMAND_TEXT,), {}),
    'collection': ('show_collection', (COMMAND_TEXT,), {}),
    'collection2': ('collection_codex_v03052', (COMMAND_TEXT,), {}),
    'completion': ('completion_v03052', (), {}),
    'deathrecap': ('recap2_v0320', (), {'death': True}),
    'combatrecap': ('recap2_v0320', (), {'death': False}),
    'loothistory': ('loot_history_v03052', (COMMAND_TEXT,), {}),
    'nvda': ('accessibility_v03052', (COMMAND_TEXT,), {}),
    'museum': ('show_museum_v0260', (COMMAND_TEXT,), {}),
    'prestige': ('show_prestige_v0260', (), {}),
    'bosscodex': ('show_boss_codex', (COMMAND_TEXT,), {}),
    'drophistory': ('loot_history_v03052', (COMMAND_TEXT,), {}),
    'lootfilter': ('set_loot_filter', (COMMAND_TEXT,), {}),
    'combatlog': ('set_combat_log', (COMMAND_TEXT,), {}),
    'aoe': ('handle_aoe_setting_v11120', (COMMAND_TEXT,), {}),
    'forma': ('handle_soul_weapon_relic_v11179', (COMMAND_TEXT,), {}),
    'formy': ('handle_soul_weapon_relic_v11179', (COMMAND_TEXT,), {}),
    'relic': ('handle_soul_weapon_relic_v11179', (COMMAND_TEXT,), {}),
    'relikt': ('handle_soul_weapon_relic_v11179', (COMMAND_TEXT,), {}),
    'look': ('look', (COMMAND_TEXT,), {}),
    'corpse': ('show_corpses', (COMMAND_TEXT,), {}),
    'lootcorpse': ('loot_corpse', (COMMAND_TEXT,), {}),
    'getcorpseitem': ('get_from_corpse', (COMMAND_TEXT,), {}),
    'groundloot': ('show_ground_loot', (COMMAND_TEXT,), {}),
    'groundtake': ('take_ground_loot', (COMMAND_TEXT,), {}),
    'cryptinfo': ('show_crypt_info', (), {}),
    'astralinfo': ('show_astral_info', (), {}),
    'astralportal': ('use_astral_portal', (COMMAND_TEXT,), {}),
    'portal': ('use_crypt_portal', (COMMAND_TEXT,), {}),
    'gigantportal': ('use_giant_fortress_portal_v10800', (COMMAND_TEXT,), {}),
    'exits': ('show_exits', (COMMAND_TEXT,), {}),
    'map': ('show_map', (COMMAND_TEXT,), {}),
    'cartography': ('show_cartography_profession_v1100', (COMMAND_TEXT,), {}),
    'cartographyworld': ('show_cartography_v024', (), {}),
    'archaeology': ('show_archaeology_v1100', (COMMAND_TEXT,), {}),
    'excavate': ('excavate_v1100', (COMMAND_TEXT,), {}),
    'survey': ('survey_v1100', (COMMAND_TEXT,), {}),
    'wydarzenia107': ('show_v107_chaos_events', (), {}),
    'worldevents': ('show_world_events', (), {}),
    'dynamicevents': ('show_dynamic_events_v029', (), {}),
    'nemesis': ('show_nemesis_v029', (), {}),
    'globalgenerator': ('show_global_generator_v025', (COMMAND_TEXT,), {}),
    'weather': ('show_weather_v015', (), {}),
    'biomemastery': ('show_biome_mastery_v015', (COMMAND_TEXT,), {}),
    'worldquest': ('handle_dynamic_world_quest_v015', (COMMAND_TEXT,), {}),
    'factions': ('show_factions_v016', (COMMAND_TEXT,), {}),
    'worldbosses': ('show_world_bosses_v016', (), {}),
    'legendaryrares': ('show_legendary_rares_v016', (), {}),
    'travelers': ('show_travelers_v016', (), {}),
    'artifacts': ('show_artifacts_v017', (), {}),
    'biomesets': ('show_biome_sets_v017', (COMMAND_TEXT,), {}),
    'factionstories': ('show_faction_stories_v017', (COMMAND_TEXT,), {}),
    'season': ('show_season_v018', (), {}),
    'expeditions': ('show_expeditions_v018', (), {}),
    'expedition': ('start_expedition_v018', (COMMAND_TEXT,), {}),
    'transport': ('transport_v03052', (COMMAND_TEXT,), {}),
    'greatruins': ('show_great_ruins_v018', (), {}),
    'legendaryevents': ('show_legendary_events_v018', (), {}),
    'endless': ('show_endless_v018', (), {}),
    'megadungeons': ('show_megadungeons_v020', (), {}),
    'gauntlets': ('show_gauntlets_v020', (), {}),
    'gauntlet': ('start_gauntlet_v020', (COMMAND_TEXT,), {}),
    'mythicbosses': ('show_mythic_bosses_v020', (), {}),
    'superbosses': ('show_superbosses_v11135', (COMMAND_TEXT,), {}),
    'time': ('show_server_time_v11706', (), {}),
    'lockouts': ('show_lockouts_v11706', (COMMAND_TEXT,), {}),
    'superboss': ('enter_superboss_v11138', (COMMAND_TEXT,), {}),
    'deepdungeon': ('show_uoss_deep_dungeon_status_v11331', (COMMAND_TEXT,), {}),
    'deepelevator': ('use_uoss_deep_dungeon_elevator_v11331', (COMMAND_TEXT,), {}),
    'pomocnik': ('choose_superboss_helper_v11138', (COMMAND_TEXT,), {}),
    'weaponspoil': ('exchange_weapon_spoils_v11141', (COMMAND_TEXT,), {}),
    'artifactupgrade': ('artifact_upgrade_v020', (COMMAND_TEXT,), {}),
    'endgamegoals': ('show_endgame_goals_v020', (), {}),
    'ascension': ('show_ascension_v021', (COMMAND_TEXT,), {}),
    'worldtier': ('handle_world_tier_v021', (COMMAND_TEXT,), {}),
    'mythicsets': ('show_mythic_sets_v021', (COMMAND_TEXT,), {}),
    'endlessgauntlet': ('handle_endless_gauntlet_v021', (COMMAND_TEXT,), {}),
    'mythicprogression': ('show_mythic_progression_v021', (), {}),
    'instancesecret': ('discover_instance_secret', (COMMAND_TEXT,), {}),
    'bestiary': ('show_bestiary', (COMMAND_TEXT,), {}),
    'atlas': ('show_atlas', (COMMAND_TEXT,), {}),
    'classcodex': ('show_class_codex', (COMMAND_TEXT,), {}),
    'chest': ('open_treasure_chest', (COMMAND_TEXT,), {}),
    'where': ('show_where', (COMMAND_TEXT,), {}),
    'treasures': ('show_treasures_v1180', (COMMAND_TEXT,), {}),
    'tasks': ('show_tasks_v1180', (COMMAND_TEXT,), {}),
    'expareas': ('show_exp_areas', (COMMAND_TEXT,), {}),
    'terraininfo': ('show_terrain_info', (COMMAND_TEXT,), {}),
    'dungeon_exit': ('dungeon_exit', (), {}),
    'dungeonexit': ('dungeon_exit', (), {}),
    'who': ('who', (), {}),
    'say': ('say', (COMMAND_TEXT,), {}),
    'gossip': ('channel_broadcast_v03050', ('gossip', COMMAND_TEXT), {}),
    'newbie': ('channel_broadcast_v03050', ('newbie', COMMAND_TEXT), {}),
    'trade': ('channel_broadcast_v03050', ('trade', COMMAND_TEXT), {}),
    'ignore': ('handle_ignore_v03051', (COMMAND_TEXT, False), {}),
    'unignore': ('handle_ignore_v03051', (COMMAND_TEXT, True), {}),
    'afk': ('handle_afk_v03051', (COMMAND_TEXT,), {}),
    'whois': ('whois_v03051', (COMMAND_TEXT,), {}),
    'mail': ('handle_mail_v03051', (COMMAND_TEXT,), {}),
    'postal': ('handle_postal_v0522', (COMMAND_TEXT,), {}),
    'cityreputation': ('show_city_reputation_v0710', (COMMAND_TEXT,), {}),
    'activityjournal': ('show_activity_journal_v0560', (COMMAND_TEXT,), {}),
    'whattodo': ('show_what_to_do_v0560', (COMMAND_TEXT,), {}),
    'board': ('handle_board_v03051', (COMMAND_TEXT,), {}),
    'lfg': ('handle_lfg_v03051', (COMMAND_TEXT,), {}),
    'newbieprotect': ('newbie_protection_v03051', (COMMAND_TEXT,), {}),
    'house': ('housing_v03052', (COMMAND_TEXT,), {}),
    'records': ('records_v03051', (COMMAND_TEXT,), {}),
    'inspect': ('inspect_v03051', (COMMAND_TEXT,), {}),
    'inspectprivacy': ('inspect_privacy_v03051', (COMMAND_TEXT,), {}),
    'tell': ('tell', (COMMAND_TEXT,), {}),
    'reply': ('reply_private_v0928', (COMMAND_TEXT,), {}),
    'teleportleader': ('teleport_to_party_leader', (COMMAND_TEXT,), {}),
    'party': ('handle_party', (COMMAND_TEXT,), {}),
    'druzyny': ('show_remote_parties_v11679', (COMMAND_TEXT,), {}),
    'group': ('handle_party', (COMMAND_TEXT,), {}),
    'grupa': ('handle_party', (COMMAND_TEXT,), {}),
    'partyinvite': ('party_invite', (COMMAND_TEXT,), {}),
    'partyaccept': ('party_accept', (), {}),
    'partydecline': ('party_decline', (), {}),
    'partyleave': ('leave_party', (), {'announce': True}),
    'partykick': ('party_kick', (COMMAND_TEXT,), {}),
    'partydisband': ('disband_party', (), {}),
    'partyleader': ('transfer_party_leader', (COMMAND_TEXT,), {}),
    'partyprotect': ('protect_party', (COMMAND_TEXT,), {}),
    'partychat': ('party_chat', (COMMAND_TEXT,), {}),
    'assist': ('assist_party_member', (COMMAND_TEXT,), {}),
    'partyrevive': ('revive_party_member_v0371', (COMMAND_TEXT,), {}),
    'playerresp': ('respawn_downed_player_v11343', (COMMAND_TEXT,), {}),
    'selfrespawn': ('respawn_from_downed_v0371', (), {'auto': False}),
    'najemnicy': ('handle_mercenaries_v1170', ('lista',), {}),
    'najemnik': ('handle_mercenaries_v1170', (COMMAND_TEXT,), {}),
    'wielkiewydarzenia': ('handle_world_crises_v1220', (COMMAND_TEXT,), {}),
    'charisma': ('show_charisma', (), {}),
    'multiclass': ('handle_multiclass', (COMMAND_TEXT,), {}),
    'rest': ('handle_rest', (COMMAND_TEXT,), {}),
    'stats': ('show_stats', (COMMAND_TEXT,), {}),
    'hp': ('show_hp', (), {}),
    'score': ('show_score', (), {}),
    'buffs': ('show_active_effects_v11331', (), {}),
    'effects': ('show_active_effects_v11331', (), {}),
    'efekty': ('show_active_effects_v11331', (), {}),
    'level': ('show_character_level', (), {}),
    'xp': ('xp_chat_v1201', (COMMAND_TEXT,), {}),
    'news': ('news_channel_v1204', (COMMAND_TEXT,), {}),
    'experience': ('show_experience_cap_v2009', (COMMAND_TEXT,), {}),
    'expbank': ('show_exp_bank_v2011', (COMMAND_TEXT,), {}),
    'your': ('show_experience_cap_v2009', (COMMAND_TEXT,), {}),
    'mana': ('handle_mana_command', (COMMAND_TEXT,), {}),
    'declension': ('show_name_declension', (), {}),
    'skills': ('show_skills', (COMMAND_TEXT,), {}),
    'spells': ('show_spells', (COMMAND_TEXT,), {}),
    'skillnames': ('show_all_skill_names', (), {}),
    'skillqueue': ('handle_skill_queue', (COMMAND_TEXT,), {}),
    'learn': ('learn_class_skill', (COMMAND_TEXT,), {}),
    'job': ('handle_job_set', (COMMAND_TEXT,), {}),
    'soul': ('show_soul', (COMMAND_TEXT,), {}),
    'money': ('show_money', (), {}),
    'bank': ('handle_bank', (COMMAND_TEXT,), {}),
    'net': ('show_container', ('net',), {}),
    'bag': ('show_container', ('bag',), {}),
    'woodpile': ('show_container', ('woodpile',), {}),
    'herbbag': ('show_container', ('herbbag',), {}),
    'craftbox': ('show_craftbox_v0925', (COMMAND_TEXT,), {}),
    'salvage': ('salvage_equipment_v0925', (COMMAND_TEXT,), {}),
    'reforge': ('reforge_equipment_v0925', (COMMAND_TEXT,), {}),
    'equpgrade': ('upgrade_equipment_v03042', (COMMAND_TEXT,), {}),
    'ewolucja': ('evolve_equipment_v10500', (COMMAND_TEXT,), {}),
    'evolveeq': ('evolve_equipment_v10500', (COMMAND_TEXT,), {}),
    'runes': ('handle_runes_v03114', (COMMAND_TEXT,), {}),
    'socketrune': ('socket_rune_v0925', (COMMAND_TEXT,), {}),
    'playerguild': ('handle_guild_v0926', (COMMAND_TEXT,), {}),
    'masteryachievements': ('show_mastery_achievements_v0925', (), {}),
    'put': ('put_in_container', (COMMAND_TEXT,), {}),
    'take': ('take_from_container', (COMMAND_TEXT,), {}),
    'professions': ('show_professions', (COMMAND_TEXT,), {}),
    'ship': ('show_ship_v1000', (COMMAND_TEXT,), {}),
    'sail': ('sail_v1000', (COMMAND_TEXT,), {}),
    'oceantreasure': ('ocean_treasure_v1000', (COMMAND_TEXT,), {}),
    'oceantrade': ('ocean_trade_v1000', (COMMAND_TEXT,), {}),
    'ranks': ('show_profession_ranks', (), {}),
    'tools': ('show_tools', (COMMAND_TEXT,), {}),
    'toolinfo_fishing': ('show_single_tool', ('fishing',), {}),
    'toolinfo_mining': ('show_single_tool', ('mining',), {}),
    'toolinfo_woodcutting': ('show_single_tool', ('woodcutting',), {}),
    'toolinfo_crafting': ('show_single_tool', ('crafting',), {}),
    'toolinfo_cooking': ('show_single_tool', ('cooking',), {}),
    'toolinfo_herbalism': ('show_single_tool', ('herbalism',), {}),
    'toolinfo_alchemy': ('show_single_tool', ('alchemy',), {}),
    'toolinfo_jewelcrafting': ('show_single_tool', ('jewelcrafting',), {}),
    'toolinfo_tailoring': ('show_single_tool', ('tailoring',), {}),
    'toolinfo_leatherworking': ('show_single_tool', ('leatherworking',), {}),
    'toolinfo_carpentry': ('show_single_tool', ('carpentry',), {}),
    'toolinfo_enchanting': ('show_single_tool', ('enchanting',), {}),
    'toolinfo_archaeology': ('show_single_tool', ('archaeology',), {}),
    'toolinfo_cartography': ('show_single_tool', ('cartography_profession',), {}),
    'tiers': ('show_tool_tiers', (), {}),
    'guide': ('start_guide_task', (COMMAND_TEXT,), {}),
    'route': ('show_route', (COMMAND_TEXT,), {}),
    'location': ('show_location', (), {}),
    'mineinfo': ('command_mineinfo_v1260', (COMMAND_TEXT,), {}),
    'sell': ('sell_command', (COMMAND_TEXT,), {}),
    'protecteq': ('protect_item_v1280', (COMMAND_TEXT,), {}),
    'unprotecteq': ('unprotect_item_v1280', (COMMAND_TEXT,), {}),
    'recipes': ('show_recipes', (COMMAND_TEXT,), {}),
    'smelt': ('smelt_item_v03114', (COMMAND_TEXT,), {}),
    'materialconversion': ('material_conversion_v03114', (), {}),
    'refine': ('refine_v03114', (COMMAND_TEXT,), {}),
    'socketcraft': ('socket_craft_v03114', (COMMAND_TEXT,), {}),
    'hartuj': ('harden_equipment_v11342', (COMMAND_TEXT,), {}),
    'vmaxupgrade': ('vmax_upgrade_v03114', (COMMAND_TEXT,), {}),
    'techsets': ('show_tech_sets_v03114', (), {}),
    'techupgrade': ('tech_set_upgrade_v0320', (COMMAND_TEXT,), {}),
    'partyquest': ('party_quest_status_v0320', (), {}),
    'dungeonbonus': ('dungeon_party_bonus_status_v0320', (), {}),
    'blacksmithinginfo': ('show_blacksmithing_info', (), {}),
    'jewelcraftinginfo': ('show_jewelcrafting_info', (), {}),
    'cookinginfo': ('show_cooking_info', (), {}),
    'krawiectwo': ('v03053_show_profession', ('Krawiectwo',), {}),
    'garbarstwo': ('v03053_show_profession', ('Garbarstwo',), {}),
    'stolarstwo': ('v03053_show_profession', ('Stolarstwo',), {}),
    'zaklinanie': ('v03053_show_profession', ('Zaklinanie',), {}),
    'szyj': ('v03053_craft', ('Krawiectwo', COMMAND_TEXT), {}),
    'garbuj': ('v03053_craft', ('Garbarstwo', COMMAND_TEXT), {}),
    'stolarka': ('v03053_craft', ('Stolarstwo', COMMAND_TEXT), {}),
    'zaklinaj': ('v03053_enchant', (COMMAND_TEXT,), {}),
    'enchants': ('v03053_enchants', (), {}),
    'gems': ('show_gems', (), {}),
    'geodes': ('show_geodes', (), {}),
    'geodeopen': ('open_geode', (COMMAND_TEXT,), {}),
    'cutgem': ('cut_gem', (COMMAND_TEXT,), {}),
    'socketgem': ('socket_gem', (COMMAND_TEXT,), {}),
    'gemsockets': ('show_socketed_gems', (), {}),
    'techsalvage': ('tech_salvage_v03111', (COMMAND_TEXT,), {}),
    'techcraft': ('tech_craft_v03111', (COMMAND_TEXT,), {}),
    'vmaxstatus': ('vmax_status_v03111', (), {}),
    'inventory': ('inventory', (), {}),
    'equipment': ('equipment', (COMMAND_TEXT,), {}),
    'autoequip': ('auto_equip_best_v03040', (), {}),
    'classsets': ('show_class_sets', (COMMAND_TEXT,), {}),
    'equipringauto': ('equip_shortcut_dual_v03020', ('ring', COMMAND_TEXT), {}),
    'equipcharmauto': ('equip_shortcut_dual_v03020', ('charm', COMMAND_TEXT), {}),
    'equipearringauto': ('equip_shortcut_dual_v03020', ('earring', COMMAND_TEXT), {}),
    'equipaccessoryauto': ('equip_shortcut_dual_v03020', ('accessory', COMMAND_TEXT), {}),
    'unequip': ('unequip_item', (COMMAND_TEXT,), {}),
    'giveeq': ('give_player', (COMMAND_TEXT,), {}),
    'use': ('use_item', (COMMAND_TEXT,), {}),
    'shop': ('shop', (COMMAND_TEXT,), {}),
    'buy': ('buy', (COMMAND_TEXT,), {}),
    'talk': ('talk', (COMMAND_TEXT,), {}),
    'deliver': ('deliver_quest_item', (COMMAND_TEXT,), {}),
    'questaccept': ('accept_quest_command', (COMMAND_TEXT,), {}),
    'turnin': ('turn_in_quest_command', (COMMAND_TEXT,), {}),
    'waterinfo': ('show_water_info', (), {}),
    'fishjournal': ('show_fish_journal', (COMMAND_TEXT,), {}),
    'teachers': ('show_teachers', (), {}),
    'quests': ('quests', (COMMAND_TEXT,), {}),
    'consider': ('consider_mob', (COMMAND_TEXT,), {}),
    'attack': ('attack', (COMMAND_TEXT,), {}),
    'flee': ('flee', (), {}),
    'unlock': ('unlock_context', (COMMAND_TEXT,), {}),
    'accountrecovery': ('account_recovery_command_v1222', (COMMAND_TEXT,), {}),
    'accountemail': ('account_email_command_v1223', (COMMAND_TEXT,), {}),
    'admin': ('admin_command', (COMMAND_TEXT,), {}),
    'wipe': ('wipe_command', (COMMAND_TEXT,), {}),
}


# v0.49.0: the remaining custom branches formerly embedded in command_loop.py
# are ordinary registry entries too.  Their focused wrapper methods live in
# command_special_handlers.py; direct equipment shortcuts can call the final
# gameplay method without wrappers.
COMMAND_REGISTRY.update({
    'lifetime': ('command_lifetime_v0490', (COMMAND_TEXT,), {}),
    'leaderboards': ('command_leaderboards_v0490', (COMMAND_TEXT,), {}),
    'codex': ('command_codex_v0490', (COMMAND_TEXT,), {}),
    'channels': ('command_channels_v0490', (COMMAND_TEXT,), {}),
    'mentor': ('command_mentor_v0490', (COMMAND_TEXT,), {}),
    'emote': ('emote_v03051', (COMMAND_NAME, COMMAND_TEXT), {}),
    'smile': ('emote_v03051', (COMMAND_NAME, COMMAND_TEXT), {}),
    'wave': ('emote_v03051', (COMMAND_NAME, COMMAND_TEXT), {}),
    'cheer': ('emote_v03051', (COMMAND_NAME, COMMAND_TEXT), {}),
    'friends': ('handle_friends_v0928', (COMMAND_TEXT,), {}),
    'skill': ('command_skill_v0490', (COMMAND_TEXT,), {}),
    'craftmastery': ('show_crafting_mastery_v03054', (COMMAND_TEXT,), {}),
    'mistrzostwocraftu': ('show_crafting_mastery_v03054', (COMMAND_TEXT,), {}),
    'fish': ('command_fish_v0490', (COMMAND_TEXT,), {}),
    'mine': ('command_mine_v0490', (COMMAND_TEXT,), {}),
    'woodcut': ('command_woodcut_v0490', (COMMAND_TEXT,), {}),
    'herb': ('command_herb_v0490', (COMMAND_TEXT,), {}),
    'craft': ('command_craft_v0490', (COMMAND_TEXT,), {}),
    'obrabiaj': ('process_wood_v1108', (COMMAND_TEXT,), {}),
    'jewelcraft': ('command_jewelcraft_v0490', (COMMAND_TEXT,), {}),
    'cook': ('command_cook_v0490', (COMMAND_TEXT,), {}),
    'alchemy': ('command_alchemy_v0490', (COMMAND_TEXT,), {}),
    'equiphead': ('equip_shortcut_slot_v03016', ('head', COMMAND_TEXT), {}),
    'equipbody': ('equip_shortcut_slot_v03016', ('body', COMMAND_TEXT), {}),
    'equipshield': ('equip_shortcut_slot_v03016', ('shield', COMMAND_TEXT), {}),
    'equiphands': ('equip_shortcut_slot_v03016', ('hands', COMMAND_TEXT), {}),
    'equiplegs': ('equip_shortcut_slot_v03016', ('legs', COMMAND_TEXT), {}),
    'equipfeet': ('equip_shortcut_slot_v03016', ('feet', COMMAND_TEXT), {}),
    'equipcharm': ('equip_shortcut_slot_v03016', ('charm1', COMMAND_TEXT), {}),
    'equipcharm2': ('equip_shortcut_slot_v03016', ('charm2', COMMAND_TEXT), {}),
    'equipring1': ('equip_shortcut_slot_v03016', ('ring1', COMMAND_TEXT), {}),
    'equipring2': ('equip_shortcut_slot_v03016', ('ring2', COMMAND_TEXT), {}),
    'equipnecklace': ('equip_shortcut_slot_v03016', ('necklace', COMMAND_TEXT), {}),
    'equipearring1': ('equip_shortcut_slot_v03016', ('earring1', COMMAND_TEXT), {}),
    'equipearring2': ('equip_shortcut_slot_v03016', ('earring2', COMMAND_TEXT), {}),
    'equipshoulders': ('equip_shortcut_slot_v03016', ('shoulders', COMMAND_TEXT), {}),
    'equipbelt': ('equip_shortcut_slot_v03016', ('belt', COMMAND_TEXT), {}),
    'equipcloak': ('equip_shortcut_slot_v03016', ('cloak', COMMAND_TEXT), {}),
    'equipbracers': ('equip_shortcut_slot_v03016', ('bracers', COMMAND_TEXT), {}),
    'equipbracelet': ('equip_shortcut_slot_v03016', ('bracelet', COMMAND_TEXT), {}),
    'equiprelic': ('equip_shortcut_slot_v03016', ('relic', COMMAND_TEXT), {}),
    'equip': ('command_equip_v0490', (COMMAND_TEXT,), {}),
    'save': ('command_save_v0490', (), {}),
    'quit': ('command_quit_v0490', (), {}),
})

# Command-state policy is metadata, not parser code.  The loop asks the
# catalog whether the resolved canonical command is safe in a given state.
DOWNED_SAFE_COMMANDS = {
    "activityjournal", "whattodo", "gaps", "compareeq", "itemsource", "itemuses", "recipegaps", "availablerecipes", "reciperoute",
    "help", "look", "party", "group", "grupa", "partychat", "say", "tell", "reply", "who", "gossip", "newbie", "channels",
    "where", "hp", "score", "records", "chronicle", "selfrespawn", "treasures", "tasks",
    "historybuffer", "lifetime", "ep", "deathrecap", "combatrecap", "navigation2", "career2", "greatworld",
}
REST_SAFE_COMMANDS = {
    "activityjournal", "whattodo", "gaps", "compareeq", "itemsource", "itemuses", "recipegaps", "availablerecipes", "reciperoute",
    "rest", "help", "encoding", "describe", "changes", "look", "level", "xp", "wimpy", "eventxp",
    "corpse", "cryptinfo", "astralinfo", "consider", "waterinfo", "fishjournal", "exits", "map",
    "worldevents", "atlas", "codex", "bestiary", "where", "who", "gossip", "newbie", "trade",
    "channels", "mentor", "expareas", "terraininfo", "classsets", "say", "stats", "hp", "score",
    "mana", "declension", "skills", "spells", "skillnames", "skillqueue", "soul", "money", "net",
    "bag", "woodpile", "herbbag", "professions", "ranks", "tools", "toolinfo_fishing",
    "toolinfo_mining", "toolinfo_woodcutting", "toolinfo_crafting", "toolinfo_cooking",
    "toolinfo_herbalism", "toolinfo_alchemy", "toolinfo_jewelcrafting", "toolinfo_tailoring", "toolinfo_leatherworking",
    "toolinfo_carpentry", "toolinfo_enchanting", "toolinfo_archaeology", "toolinfo_cartography", "jewelcraftinginfo", "gems",
    "gemsockets", "tiers", "location", "route", "guide", "recipes", "inventory", "equipment", "shop",
    "teachers", "quests", "charisma", "multiclass", "back", "dungeonexit", "progress", "exploration", "ep",
    "achievements", "titles", "title", "collection", "bosscodex", "bounty", "hunters1225", "drophistory", "lootfilter",
    "regionprogress", "combatlog", "lifetime", "historybuffer", "treasures", "tasks", "navigation2", "career2", "greatworld", "craftbox", "craftmastery",
    "mistrzostwocraftu", "runes", "clan", "masteryachievements", "friends", "ignore", "unignore", "afk",
    "whois", "mail", "postal", "cityreputation", "board", "lfg", "newbieprotect", "house", "records", "inspect", "inspectprivacy",
    "emote", "smile", "wave", "cheer", "collection2", "completion", "deathrecap", "combatrecap",
    "loothistory", "chronicle", "nvda", "krawiectwo", "garbarstwo", "stolarstwo", "zaklinanie", "szyj",
    "garbuj", "stolarka", "enchants",
}
GUIDE_SAFE_COMMANDS = {
    "activityjournal", "whattodo", "gaps", "compareeq", "itemsource", "itemuses", "recipegaps", "availablerecipes", "reciperoute",
    "guide", "route", "help", "encoding", "describe", "changes", "wimpy", "eventxp", "look", "level",
    "xp", "exits", "map", "atlas", "codex", "bestiary", "where", "who", "whois", "terraininfo",
    "location", "stats", "hp", "score", "money", "soul", "skills", "spells", "skillnames", "inventory",
    "equipment", "quests", "progress", "exploration", "ep", "achievements", "titles", "weather", "biomemastery",
    "worldquest", "superbosses", "superboss", "deepdungeon", "deepelevator", "pomocnik", "artifacts", "biomesets", "factionstories", "season", "expeditions", "transport",
    "greatruins", "legendaryevents", "endless", "megadungeons", "gauntlets", "mythicbosses", "archaeology", "cartography", "cartographyworld",
    "artifactupgrade", "endgamegoals", "collection", "museum", "prestige", "bosscodex", "leaderboards",
    "bounty", "hunters1225", "chronicle", "legendarycontracts", "worldprojects", "worldproject", "fishrecords",
    "drophistory", "combatlog", "lifetime", "historybuffer", "treasures", "tasks", "navigation2", "career2", "greatworld", "fishjournal", "say", "gossip", "newbie",
    "trade", "channels", "mentor", "tell", "reply", "friends", "postal", "cityreputation", "craftbox", "craftmastery",
    "mistrzostwocraftu", "runes", "clan", "masteryachievements", "partychat",
}

for _safe_v1370 in (DOWNED_SAFE_COMMANDS, REST_SAFE_COMMANDS, GUIDE_SAFE_COMMANDS):
    _safe_v1370.update(('kontynent', 'lochy50', 'era60'))
    _safe_v1370.update(('medale', 'kronikapostaci'))

DOWNED_SAFE_COMMANDS.add('ery')
REST_SAFE_COMMANDS.add('ery')
GUIDE_SAFE_COMMANDS.add('ery')

COMMAND_CATALOG.add_alias('deski', 'obrabiaj', source='player/session_mixins/command_registry.py')

for _alias,_target in (('forgotten','kontynent'),('continent','kontynent'),('saga50','kontynent'),('echodungeon','lochy50')):
    COMMAND_CATALOG.add_alias(_alias,_target,source='player/session_mixins/command_registry.py')

# v107 staging: UOSS-style `mtek firebeam` through canonical skill command.
import os as _v107_command_env
if _sb107_runtime_enabled():
    COMMAND_REGISTRY['mtek'] = ('command_magitek_v107', (COMMAND_TEXT,), {})
    COMMAND_REGISTRY['profesja107'] = ('command_profesja107', (COMMAND_TEXT,), {})

from systems.runtime_activation import enabled as _sb110_commands_enabled
if _sb110_commands_enabled():
    COMMAND_REGISTRY['profesja110'] = ('command_profesja110', (COMMAND_TEXT,), {})
    COMMAND_REGISTRY['wydarzenie110'] = ('command_wydarzenie110', (COMMAND_TEXT,), {})

from systems.runtime_activation import enabled as _sb111_commands_enabled
if _sb111_commands_enabled():
    COMMAND_REGISTRY['swieta'] = ('command_swieta_v111', (COMMAND_TEXT,), {})
    COMMAND_REGISTRY['kalendarz'] = ('command_swieta_v111', (COMMAND_TEXT,), {})
    COMMAND_REGISTRY['proby'] = ('command_proby_v111', (COMMAND_TEXT,), {})

for _alias, _target in (('czas', 'time'), ('zablokowane', 'lockouts')):
    COMMAND_CATALOG.add_alias(_alias, _target, source='player/session_mixins/command_registry.py')
for _safe in (DOWNED_SAFE_COMMANDS, REST_SAFE_COMMANDS, GUIDE_SAFE_COMMANDS):
    _safe.update(('time', 'lockouts'))

for _canonical, (_handler, _positional, _keywords) in COMMAND_REGISTRY.items():
    COMMAND_CATALOG.register_handler(
        _canonical, _handler, source="player/session_mixins/command_registry.py",
        help_topic=_canonical, kind="session",
    )

COMMAND_CATALOG.add_alias('drużyny', 'druzyny', source='player/session_mixins/command_registry.py')

for _alias in ('teleport', 'tp', 'teleportdolidera', 'tpdolidera'):
    COMMAND_CATALOG.add_alias(_alias, 'teleportleader', source='player/session_mixins/command_registry.py')
COMMAND_CATALOG.add_alias('prezent', 'adwent', source='player/session_mixins/command_registry.py')
for _alias in ('ziemia', 'ground'):
    COMMAND_CATALOG.add_alias(_alias, 'groundloot', source='player/session_mixins/command_registry.py')
for _alias in ('podnies', 'podnieś', 'pickup'):
    COMMAND_CATALOG.add_alias(_alias, 'groundtake', source='player/session_mixins/command_registry.py')

for _alias in ("lowcy", "łowcy", "tablicalowcow", "hunterboard"):
    COMMAND_CATALOG.add_alias(_alias, "hunters1225", source="player/session_mixins/command_registry.py")

for _alias in ("mercenary", "mercenaries", "tawerna"):
    COMMAND_CATALOG.add_alias(_alias, "najemnik" if _alias == "mercenary" else "najemnicy", source="player/session_mixins/command_registry.py")

# Unicode profession names and natural-language aliases.
for _alias, _target in (
    ('łowiectwo','lowiectwo'), ('żeglarstwo','zeglarstwo'),
    ('inżynieria','inzynieria'), ('okrętownictwo','okretnictwo'),
    ('łowy','lowy'), ('karawany','karawana'),
    ('profesje nowe','profesja'), ('zawod','profesja'), ('zawód','profesja'),
):
    COMMAND_CATALOG.add_alias(_alias, _target, source='player/session_mixins/command_registry.py')

# v11.00.7 — same handlers, readable names across all era-numbered systems.
# A name which already has a different meaning is NEVER overwritten.
VERSIONLESS_COMMAND_ALIASES_V1107 = (
    ('lochy7', ('sekretylochu', 'tajemnicelochu')),
    ('lochy50', ('zapomnianelochy', 'legendarnepodziemia')),
    ('era60', ('era', 'sagalegend')),
    ('ocean5', ('morza', 'oceany')),
    ('ocean4', ('flota', 'bitwamorska')),
    ('handel4', ('handelimperium', 'handelkrolestw')),
    ('collection2', ('kodekskolekcji', 'kolekcjekodeks')),
    ('navigation2', ('nawigacja',)),
    ('career2', ('kariera',)),
    ('marketquotes1260', ('cenyrynkowe', 'notowaniarynkowe')),
    ('grandex1260', ('wielkawyprawa',)),
    ('legendaryexpeditions1210', ('legendarnewyprawy', 'wyprawylegend')),
    ('mistrzprof', ('mistrzowieprofesji', 'mistrzowiepracy')),
    ('hunters1225', ('lowcy', 'łowcy')),
    ('profesje6', ('zawody',)),
    ('imperium7', ('zyweimperium',)),
    ('craftmastery', ('mistrzostworzemiosla',)),
    ('guildquest', ('zadaniaklasowe',)),
    ('guildexam', ('egzaminklasowy',)),
    ('guildbounty', ('zleceniagildii',)),
    ('classguild', ('gildiaklasowa',)),
)
for _canonical_v1107, _aliases_v1107 in VERSIONLESS_COMMAND_ALIASES_V1107:
    for _alias_v1107 in _aliases_v1107:
        _existing_v1107 = COMMAND_CATALOG.resolve(_alias_v1107)
        if _existing_v1107 not in (_alias_v1107, _canonical_v1107):
            raise RuntimeError(f'Niebezpieczny alias {_alias_v1107}: {_existing_v1107} != {_canonical_v1107}')
        COMMAND_CATALOG.add_alias(_alias_v1107, _canonical_v1107,
                                  source='player/session_mixins/command_registry.py')

for _alias, _target in (("piętro", "pietro"), ("floor", "pietro"),
                        ("expcap", "experience"), ("experiencecap", "experience"),
                        ("capexp", "experience"), ("exp", "experience")):
    COMMAND_CATALOG.add_alias(_alias, _target, source='player/session_mixins/command_registry.py')
for _safe in (REST_SAFE_COMMANDS, GUIDE_SAFE_COMMANDS, DOWNED_SAFE_COMMANDS):
    _safe.update(("experience", "your", "expbank", "druzyny"))

# v1.13.42: czytelne polskie polecenie jest kanoniczne, ale zachowujemy
# angielskie odpowiedniki dla graczy używających starych skrótów.
for _alias in ("harden", "hardening", "hartowanie"):
    COMMAND_CATALOG.add_alias(
        _alias,
        "hartuj",
        source="player/session_mixins/command_registry.py",
    )
for _alias in ("resp", "respi", "respawn"):
    COMMAND_CATALOG.add_alias(
        _alias,
        "playerresp",
        source="player/session_mixins/command_registry.py",
    )
for _alias in ("kryzys", "kryzysy", "duzewydarzenia", "worldcrises"):
    COMMAND_CATALOG.add_alias(_alias, "wielkiewydarzenia", source="player/session_mixins/command_registry.py")
for _alias,_target in (('oblężenie','oblezenie'),('army','armia'),('auction','aukcja'),('shipyard','stocznia'),('empire','imperium')):
    COMMAND_CATALOG.add_alias(_alias,_target,source='player/session_mixins/command_registry.py')
for _alias in ('legendarneosiagniecia', 'legendaryachievements'):
    COMMAND_CATALOG.add_alias(_alias, 'medale', source='player/session_mixins/command_registry.py')
for _alias in ('wielkieery', 'sixeras', 'sixeras1310'):
    COMMAND_CATALOG.add_alias(_alias, 'ery', source='player/session_mixins/command_registry.py')

for _canonical in DOWNED_SAFE_COMMANDS | REST_SAFE_COMMANDS | GUIDE_SAFE_COMMANDS:
    COMMAND_CATALOG.set_policy(
        _canonical,
        downed_safe=_canonical in DOWNED_SAFE_COMMANDS,
        rest_safe=_canonical in REST_SAFE_COMMANDS,
        guide_safe=_canonical in GUIDE_SAFE_COMMANDS,
    )


def resolve_session_command(token, args=""):
    """Resolve one user command through the authoritative v0.49 catalog."""
    raw = str(token or "").strip().lower()
    arg_words = str(args or "").strip().split(maxsplit=1)
    if raw in ("gdzie", "where") and arg_words and arg_words[0].strip().lower() in ("zdobyc", "zdobyć", "zdobadz", "zdobądź", "get", "find"):
        return "itemsource"
    first_arg = normalize_lookup_text(arg_words[0]) if arg_words else ""
    if raw in ("handel", "trade") and first_arg in ("morski", "ocean", "sea"):
        return "oceantrade"
    if raw in ("do", "what") and first_arg in ("czego", "uses", "use"):
        return "itemuses"
    if raw in ("braki", "gaps", "missing") and first_arg in ("receptura", "recipe", "przepis"):
        return "recipegaps"
    if raw in ("receptury", "recipes", "przepisy", "craft") and first_arg in ("mozliwe", "possible", "available"):
        return "availablerecipes"
    if raw in ("receptura", "recipe", "przepis") and first_arg in ("droga", "route", "path", "sciezka"):
        return "reciperoute"
    # Preserve legacy `profesje` overview while routing actionable new-profession
    # subcommands through the existing v6 engine (one immutable SQLite ledger).
    if raw in ('profesje', 'professions') and first_arg in {
        'lista','kup','status','czynnosci','praca','zamowienie','oddaj','dostarcz','nasiona'
    }:
        # `profesje lista` used to display status too; it now gives complete
        # info and all new professions, without changing bare `profesje`.
        return 'profesje6'
    if raw == "loot" and str(args or "").strip().lower() in LOOT_FILTER_INPUTS:
        return "lootfilter"
    return COMMAND_CATALOG.resolve(raw)


def command_state_safe(command, state):
    definition = COMMAND_CATALOG.definition(command)
    if definition is None:
        return False
    if state == "downed":
        return bool(definition.downed_safe)
    if state == "rest":
        return bool(definition.rest_safe)
    if state == "guide":
        return bool(definition.guide_safe)
    raise ValueError(f"Unknown command safety state: {state}")


class SessionCommandRegistryMixin:
    async def dispatch_registered_command(self, command, args):
        spec = COMMAND_REGISTRY.get(command)
        if spec is None:
            return False
        method_name, positional, keywords = spec

        def _resolve(value):
            if value is COMMAND_TEXT:
                return args
            if value is COMMAND_NAME:
                return command
            return value

        resolved_positional = tuple(_resolve(value) for value in positional)
        resolved_keywords = {key: _resolve(value) for key, value in keywords.items()}
        try:
            method = getattr(self, method_name, None)
            if not callable(method):
                raise RuntimeError(
                    f"COMMAND_REGISTRY missing callable handler: "
                    f"{method_name} for command {command}"
                )
            result = await method(*resolved_positional, **resolved_keywords)
            if result is COMMAND_LOOP_BREAK:
                return COMMAND_LOOP_BREAK
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            report = self.server.report_runtime_error(
                exc, command=command, handler=method_name
            )
            try:
                await self.send(
                    f"Wystąpił błąd komendy [{report['error_id']}]. "
                    "Sesja pozostaje aktywna; identyfikator błędu jest zapisany w logu serwera."
                )
            except Exception:
                raise
        return True
