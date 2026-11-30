# -*- coding: utf-8 -*-
"""Soulbound v0.49.0 Session command loop.

The loop now parses transport/state only. Command identity, aliases, handlers and
state-safety metadata live in the central command registry.
"""
from __future__ import annotations

import time
import sqlite3

from core.command_catalog import COMMAND_LOOP_BREAK
from core.mines_threat import DIRECTION_ALIASES
from player.session_mixins.command_registry import command_state_safe, resolve_session_command


class SessionCommandLoopMixin:
    async def command_loop(self):
        # Enable only for a running, authenticated game server. Historical
        # offline fixtures keep their old allocator contract for migration tests.
        self.server.db._manual_bank_only_v11325 = True
        self.server.db._uncapped_awards_v11664 = True
        self.server.db._rebalanced_awards_v11664 = True
        self.server.db._retired_mercenaries_v11664 = True
        self.server.db._retired_player_minions_v11665 = True
        while not self.closed:
            # Cichy prompt dla NVDA: klient po prostu czeka na kolejną linię.
            raw = await self.read_line()
            if raw is None:
                break
            if self.smelt_task_active_v1124():
                _busy_parts = raw.split(maxsplit=1)
                _busy_token = _busy_parts[0].lower() if _busy_parts else ""
                _busy_args = _busy_parts[1] if len(_busy_parts) > 1 else ""
                _busy_command = resolve_session_command(_busy_token, _busy_args)
                _busy_control = (
                    _busy_command == "smelt"
                    and self.normalize_description_query(_busy_args) in {
                        "stop", "off", "przerwij", "koniec", "status", "stan"
                    }
                )
                # Read-only QoL status must remain usable during long smelting.
                if _busy_command == "tasks":
                    _busy_control = True
                if not _busy_control:
                    await self.send(
                        "Trwa przetapianie. Wpisz przetop status albo przetop stop "
                        "przed wykonaniem innej akcji."
                    )
                    continue

            if raw.startswith("'"):
                await self.say(raw[1:])
                continue
            if raw.strip() == "/":
                await self.teleport_to_temple_command()
                continue

            if self.guide_choice_state:
                normalized_raw = self.normalize_room_query(raw)
                if raw.strip().isdigit() or normalized_raw in ("anuluj", "cancel", "stop"):
                    handled = await self.handle_guide_choice_number(raw)
                    if handled:
                        continue
                else:
                    self.guide_choice_state = None

            # v1.60.3: after `kop kierunki` a bare digit 1..10 is a choice.
            # Only one following input may use this shortcut; no collisions
            # with other numbered menus or ordinary game commands.
            if getattr(self, 'mine_direction_choice_v1603', False):
                self.mine_direction_choice_v1603 = False
                if raw.strip() in {str(i) for i in range(1, 11)}:
                    await self.command_mine_v0490(raw.strip())
                    continue

            # v113.00.25: menu numeryczne i wybór kierunku kopalni wygrywają
            # z prywatnymi aliasami użytkownika. Rozwijamy polecenie tylko raz.
            from systems.player_aliases import process_alias_input
            _alias_handled, raw = await process_alias_input(self, raw)
            if _alias_handled:
                continue

            # Naturalne nazwy wejść do instancji są pre-parserem świata, nie
            # aliasami komend; mogą zawierać więcej niż jeden wyraz.
            if await self.try_dungeon_entry_command_v03812(raw):
                continue

            parts = raw.split(maxsplit=1)
            token = parts[0].lower() if parts else ""
            args = parts[1] if len(parts) > 1 else ""

            # Samo "walk" działa jak lokalny spis celów w aktualnym mieście.
            # "prowadz" bez argumentu zachowuje dotychczasową pomoc ogólną.
            if token == "walk" and not args.strip():
                await self.show_current_city_walk_destinations()
                continue

            command = resolve_session_command(token, args)
            # v108: mine exit and back are real commands, including on dug tunnels.
            # Only intercept while inside the mine; do not alter generic back commands.
            if token in ("wyjscie", "wyjście", "cofnij", "back"):
                from core.progression_resources import mine_floor_number
                from core.mine_tunnels import mine_tunnel_coords
                _mine_room = self.character.room_id
                if (mine_floor_number(_mine_room) is not None or
                        mine_tunnel_coords(_mine_room, self.account_id) is not None):
                    if (self.is_downed_v0371() or getattr(self, 'current_hp', 0) <= 0):
                        await self.send('Jesteś powalony lub martwy. Najpierw się odrodź.')
                        continue
                    if self.combat_mob_key or self.moving or self.guiding:
                        await self.send('Nie możesz opuścić kopalni ani wrócić w trakcie walki lub ruchu.')
                        continue
                    if token in ("cofnij", "back"):
                        previous = getattr(self, "previous_room_id", None)
                        from core.classes_skills import ROOMS
                        directions = list((ROOMS.get(_mine_room, {}).get('exits') or {}).items())
                        from core.mine_tunnels import HORIZONTAL_MINE_DIRECTIONS
                        from core.mine_tunnels import mine_tunnel_coords as _coords
                        position = _coords(_mine_room, self.account_id)
                        if position:
                            floor, x, y = position
                            for d in HORIZONTAL_MINE_DIRECTIONS:
                                target = self.server.db.mine_tunnel_target_v1251(self.account_id, floor, x, y, d)
                                if target is not None:
                                    directions.append((d, target))
                        back_direction = next((d for d, dest in directions if dest == previous), None)
                        if back_direction:
                            await self.move(back_direction)
                        else:
                            await self.send("Brak poprzedniego sąsiedniego chodnika. Wpisz wyjscie, aby opuścić kopalnię.")
                    else:
                        await self.dungeon_exit()
                    continue
            direction = DIRECTION_ALIASES.get(command)
            self._last_command_for_diagnostics = command

            if self.is_downed_v0371():
                if direction or not command_state_safe(command, "downed"):
                    remaining = max(0, int(round(self.party_downed_until_v0371 - time.time())))
                    await self.send(
                        f"Jesteś powalony. Pozostało około {remaining} s na wskrzeszenie. "
                        "Poproś o pomoc: gossip <tekst> lub newbie <tekst>; możesz też wpisać odrodz."
                    )
                    continue

            if self.resting and not direction and not command_state_safe(command, "rest"):
                await self.stop_rest(announce=True, reason="wykonujesz inną akcję")

            if self.guide_task_active() and (
                direction or not command_state_safe(command, "guide")
            ):
                await self.cancel_guide(
                    announce=True,
                    reason="Prowadzenie przerwane: wykonujesz ręczny ruch albo inną aktywność.",
                )

            if direction:
                await self.move(direction)
                continue

            from core.perf_diagnostics_v11320 import begin as _perf_begin_v11320, finish as _perf_finish_v11320
            _perf_scope_v11320, _perf_token_v11320 = _perf_begin_v11320(command or token)
            _perf_started_v0718 = time.perf_counter()
            self._perf_intentional_wait_v102009 = 0.0
            # v1.26.2: cache immutable EQ readouts only for the duration of a
            # single read-only STATY request. Never carry these values into
            # combat, crafting, equipping, or another command.
            _read_only_stats_v1262 = (
                command == "stats" or
                (command in ("eq", "equipment") and
                 str(args or "").strip().casefold() not in
                 ("auto", "automatycznie", "najlepsze", "best"))
            )
            if _read_only_stats_v1262:
                self._read_only_equipment_cache_v1262 = {}
            try:
                dispatched = await self.dispatch_registered_command(command, args)
            finally:
                if _read_only_stats_v1262:
                    self.__dict__.pop("_read_only_equipment_cache_v1262", None)
                _perf_finish_v11320(_perf_scope_v11320, _perf_token_v11320,
                    intentional_wait=getattr(self, '_perf_intentional_wait_v102009', 0.0))
            _perf_elapsed_v0718 = time.perf_counter() - _perf_started_v0718
            # Deliberate recipe timers and character-menu input are not engine work.
            _perf_wait_v102009 = min(_perf_elapsed_v0718, max(0.0, float(
                getattr(self, '_perf_intentional_wait_v102009', 0.0))))
            _perf_work_v102009 = max(0.0, _perf_elapsed_v0718 - _perf_wait_v102009)
            self.__dict__.pop('_perf_intentional_wait_v102009', None)
            if _perf_work_v102009 >= 0.25:
                print(
                    f"[PERF SLOW COMMAND] {command or token}: "
                    f"praca={_perf_work_v102009:.3f}s, "
                    f"oczekiwanie={_perf_wait_v102009:.3f}s",
                    flush=True,
                )
                # Never record raw arguments: a command may contain a secret.
                try:
                    self.server.db.record_slow_command_v1224(command or token, _perf_work_v102009)
                except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
                    print(f"[ADMIN DIAGNOSTICS] Slow command not recorded: {type(exc).__name__}", flush=True)
            if dispatched is COMMAND_LOOP_BREAK:
                break
            if dispatched:
                # A StreamReader with queued input and a non-blocking drain
                # need not suspend at all. Give combat/world/other sessions a
                # turn between completed commands without adding a timer or
                # changing skill cooldowns, movement speed or payout order.
                import asyncio
                await asyncio.sleep(0)
                continue

            await self.send("Nieznana komenda. Wpisz help.")

    async def leave_current_character_for_selection(self):
            """Zapisz i wyprowadź aktywną postać ze świata bez zamykania połączenia."""
            if not self.character:
                self.account_id = None
                return

            # Zatrzymaj wszystkie aktywności przypisane do bieżącej postaci.
            self.clear_downed_v0371(cancel_task=True)
            if self.guide_task_active():
                await self.cancel_guide(announce=False)
            if self.resting or self.rest_task:
                await self.stop_rest(announce=False)
            await self.stop_smelt_v1124(announce=False)
            await self.stop_standing_regen_v1124()
            if self.auto_fishing or self.auto_fishing_task:
                await self.stop_auto_fishing(announce=False)
            if self.auto_mining or self.auto_mining_task:
                await self.stop_auto_mining(announce=False)
            if self.auto_woodcutting or self.auto_woodcutting_task:
                await self.stop_auto_woodcutting(announce=False)
            if self.auto_herbalism or self.auto_herbalism_task:
                await self.stop_auto_herbalism(announce=False)

            await self.leave_party(announce=False)
            old_name = self.character.name

            await self.stop_realtime_combat()
            self.server.release_all_engagements_for_session(self)
            self.combat_mob_key = None

            await self.show_session_summary()
            self.server.db.save_character(self.character)
            self.server.db.mark_player_logout_v0363(self.account_id)
            # Krótki komunikat dla wszystkich postaci online, także poza pokojem.
            await self.server.broadcast_all(
                f"Gracz {old_name} wylogował się.", history_category="system", exclude=self
            )

            # Wyczyść tylko stan sesyjny postaci. Konto główne zostaje zalogowane.
            self.account_id = None
            self.character = None
            self.current_hp = 0
            self.current_mana = 0
            self.combat_hp_warn_level = 0
            self.skill_cooldowns = {}
            self.skill_guard = 0
            self.skill_evade = False
            self.skill_evade_lockout_until = 0.0
            self.active_skill_buffs = {}
            self._party_auto_heal_busy = False
            self.skill_queue_cursors = {"physical": 0, "magic": 0}
            self.skill_queue_next_type = "physical"
            self.auto_queue_casting = False
            self.guide_choice_state = None
            self.quest_list_context = None
            self.previous_room_id = None
            self.last_private_sender_account_id = None
            self.last_private_sender_name = None
            self._session_summary = None

    async def close(self):
            if getattr(self, '_close_completed_v11687', False):
                return
            from network.shutdown_v11687 import close_writer
            try:
                self.clear_downed_v0371(cancel_task=True)
                if self.guide_task_active():
                    await self.cancel_guide(announce=False)
                await self.stop_realtime_combat()
                if self.resting or self.rest_task:
                    await self.stop_rest(announce=False)
                await self.stop_smelt_v1124(announce=False)
                await self.stop_standing_regen_v1124()
                if self.auto_fishing or self.auto_fishing_task:
                    await self.stop_auto_fishing(announce=False)
                if self.auto_mining or self.auto_mining_task:
                    await self.stop_auto_mining(announce=False)
                if self.auto_woodcutting or self.auto_woodcutting_task:
                    await self.stop_auto_woodcutting(announce=False)
                if self.auto_herbalism or self.auto_herbalism_task:
                    await self.stop_auto_herbalism(announce=False)
                if self.character:
                    await self.leave_party(announce=False)
                self.closed = True
                if self.character:
                    self.server.release_all_engagements_for_session(self)
                    self.server.db.save_character(self.character)
                    self.server.db.mark_player_logout_v0363(self.account_id)
                self._close_completed_v11687 = True
                if self.character and not getattr(self.server, '_stopping_v11687', False):
                    await self.server.broadcast_all(
                        f"Gracz {self.character.name} wylogował się.",
                        history_category="system", exclude=self,
                    )
            finally:
                self.closed = True
                await close_writer(self.writer)
