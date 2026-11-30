# -*- coding: utf-8 -*-
"""Focused handlers for formerly inline command-loop branches (v0.49.0)."""
from __future__ import annotations
from systems.runtime_activation import enabled as _sb107_runtime_enabled

from core.command_catalog import COMMAND_LOOP_BREAK
from network.protocol_gameplay_utils import normalize_lookup_text
from core.mine_tunnels import mine_direction, HORIZONTAL_MINE_DIRECTIONS


class SessionCommandSpecialHandlersMixin:
    async def command_lifetime_v0490(self, args):
        history_prefix = str(args or "").strip().split(maxsplit=1)[0] if str(args or "").strip() else ""
        if self.normalize_history_category(history_prefix) or self.normalize_description_query(history_prefix) in (
            "clear", "wyczysc", "wyczyść", "reset",
        ):
            await self.show_history_buffer(args)
        else:
            await self.show_lifetime_statistics()

    async def command_leaderboards_v0490(self, args):
        if normalize_lookup_text(args or "") in (
            "profesje", "profession", "professions", "bossowie", "bosses",
            "kolekcje", "collection", "rekordy", "records", "gildie", "guilds",
            "mentor", "mentorzy",
        ):
            await self.leaderboards_v03052(args)
        else:
            await self.show_leaderboards(args)

    async def command_codex_v0490(self, args):
        codex_args = (args or "").strip()
        codex_norm = self.normalize_description_query(codex_args)
        if codex_norm in ("klasy", "klasa", "class", "classes"):
            await self.show_class_codex("info")
        elif codex_norm.startswith("klasy ") or codex_norm.startswith("klasa "):
            await self.show_class_codex(codex_args.split(maxsplit=1)[1])
        elif codex_norm.startswith("class ") or codex_norm.startswith("classes "):
            await self.show_class_codex(codex_args.split(maxsplit=1)[1])
        else:
            await self.show_world_codex(args)

    async def command_channels_v0490(self, args):
        parts = str(args or "").strip().split(maxsplit=1)
        if parts and normalize_lookup_text(parts[0]) in ("history", "historia"):
            await self.show_channel_history_v03051(parts[1] if len(parts) > 1 else "gossip")
        else:
            await self.show_channels_v03050()

    async def command_mentor_v0490(self, args):
        normalized = normalize_lookup_text(str(args or "").strip())
        if normalized in ("zadania", "tasks"):
            await self.mentor_tasks_v03051(False)
        elif normalized in ("odbierz", "claim"):
            await self.mentor_tasks_v03051(True)
        else:
            await self.mentor_v03052(args)

    async def command_profesja107(self, args):
        """Eight persistent Soulbound 107 professions with consumed materials."""
        from core.archetypes.chaos import PROFESSION_SPECS
        from systems.profession_generations.chaos import process
        from systems.runtime_activation import enabled as current_enabled
        if not current_enabled():
            await self.send('Profesje Chaosu są dostępne dopiero w v107.')
            return
        if self.account_id is None or self.character is None:
            await self.send('Najpierw zaloguj postać.')
            return
        value=str(args or '').strip().casefold()
        if value in ('','lista','list','help','pomoc'):
            await self.send('Profesje Chaosu. Wpisz profesja107 numer, aby wykonać pracę.')
            for i,(name,tool,label,ingredient) in enumerate(PROFESSION_SPECS,1):
                await self.send(f'{i}. {name}, narzędzie: {label}, surowiec: {ingredient}.')
            return
        if not value.isdecimal() or not 1<=int(value)<=8:
            await self.send('Nieznana profesja. Wpisz profesja107 lista.')
            return
        try:
            messages,progress,product=process(self.server.db,self.account_id,int(value)-1,
                                    self.grant_profession_progress)
        except Exception:
            import logging
            logging.getLogger(__name__).exception('v107 profession action rolled back')
            await self.send('Nie udało się wykonać pracy profesji. Nie utracono surowców.')
            return
        if messages is None:
            await self.send(progress)
            return
        await self.send('Wykonano pracę i zapisano wyrób: '+product)
        for message in messages:
            await self.send(str(message))
        for quest_id,_,_ in progress:
            if hasattr(self,'announce_active_quest_progress'):
                await self.announce_active_quest_progress(quest_id)

    async def command_profesja110(self, args):
        """Profesje v110, odizolowane od komend i transakcji v107."""
        from systems.runtime_activation import enabled as current_enabled
        from core.archetypes.expansion import PROFESSION_SPECS
        from systems.profession_generations.expansion import process
        if not current_enabled():
            await self.send('Profesje v110 niedostępne przed zatwierdzonym wydaniem.')
            return
        if self.account_id is None or self.character is None:
            await self.send('Najpierw zaloguj postać.')
            return
        value=str(args or '').strip().casefold()
        if value in ('','lista','list','help','pomoc'):
            await self.send('Profesje v110. Narzędzia kupisz na targu za 1200 srebra, raz na postać. Wpisz profesja110 numer.')
            for index,(name,tool,label,ingredient) in enumerate(PROFESSION_SPECS,1):
                await self.send(f'{index}. {name}; narzędzie: {label}; surowiec: {ingredient}.')
            return
        if not value.isdecimal() or not 1<=int(value)<=len(PROFESSION_SPECS):
            await self.send('Nieznana profesja. Wpisz profesja110 lista.')
            return
        try:
            messages,changed,product=process(self.server.db,self.account_id,int(value)-1,
                                              self.grant_profession_progress)
        except Exception as exc:
            print('V110_PROFESSION_ERROR: '+type(exc).__name__+': '+str(exc),flush=True)
            await self.send('Praca nieudana; transakcja wycofana.')
            return
        if messages is None:
            await self.send(changed)
            return
        await self.send('Wykonano profesję. Wyrób: '+product)
        for message in messages:
            await self.send(str(message))
        for qid,_,_ in changed:
            if hasattr(self,'announce_active_quest_progress'):
                await self.announce_active_quest_progress(qid)

    async def command_wydarzenie110(self, args):
        """Krótki status NVDA bez skanowania świata i zapisów SQLite."""
        from systems.runtime_activation import enabled
        if not enabled():
            await self.send('Wydarzenia v110 niedostępne przed zatwierdzonym wydaniem.')
            return
        from systems.global_events.status import text_status
        await self.send(text_status(self.server.db.conn))

    async def command_swieta_v111(self, args):
        from systems.runtime_activation import enabled
        if not enabled():
            await self.send('Świąteczny kalendarz v111 nie jest aktywny.')
            return
        from systems.holiday.events import calendar_text
        await self.send(calendar_text())

    async def command_proby_v111(self, args):
        """Tylko podgląd prób; nagrody trafiają automatycznie po walce."""
        from systems.runtime_activation import enabled
        if not enabled():
            await self.send('Próby świąteczne v111 nie są aktywne.')
            return
        from systems.holiday.prizes import prize_info
        if self.account_id is None or not self.character:
            await self.send('Próby wymagają zalogowanej postaci.')
            return
        db=self.server.db
        master=int(db.master_account_for_character(int(self.account_id)))
        status=prize_info(db.conn,master)
        await self.send(
            f'PRÓBY V111: dzisiaj {status["daily"]}/{status["daily_goal"]}, '
            f'nagroda {"przyznana" if status["daily_claimed"] else "automatyczna po ukończeniu"}. '
            f'Tydzień boss {status["weekly"]}/{status["weekly_goal"]}, '
            f'nagroda {"przyznana" if status["weekly_claimed"] else "automatyczna po ukończeniu"}. '
            'Nie trzeba odbierać nagród komendą.')

    async def command_magitek_v107(self, args):
        """Staging-only Magitek command, never changes the generic skill router."""
        import os
        if not _sb107_runtime_enabled():
            await self.send('Komenda Magitek jest dostępna tylko w testowej v107.')
            return
        if not self.character or self.character.class_name != 'Magitek':
            await self.send('mtek wymaga aktywnej klasy Magitek.')
            return
        parts=str(args or '').strip().split(maxsplit=1)
        if parts and parts[0].casefold() == 'magicite':
            from systems.magitek.magicite import magicite_command
            await magicite_command(self, parts[1] if len(parts)>1 else '')
            return
        await self.command_skill_v0490(args)

    async def command_skill_v0490(self, args):
        skill_args = str(args or "").strip()
        skill_args_norm = normalize_lookup_text(skill_args)
        if skill_args_norm in ("info", "help", "opis"):
            await self.show_skill_help("")
            return
        if any(skill_args_norm.startswith(prefix) for prefix in ("info ", "help ", "opis ")):
            query = skill_args.split(maxsplit=1)[1] if " " in skill_args else ""
            if not await self.show_skill_help(query):
                await self.send("Nie znam takiej umiejętności ani spella. Wpisz skillnames.")
            return
        await self.use_class_skill(args)

    async def command_fish_v0490(self, args):
        mode = str(args or "").strip().lower()
        if mode in ("on", "start", "1"):
            await self.set_auto_fishing(True)
        elif mode in ("off", "stop", "0"):
            await self.set_auto_fishing(False)
        elif mode:
            await self.send("Użycie: fish, fish on, fish off, low on albo low off.")
        else:
            await self.fish()

    async def command_mine_v0490(self, args):
        mode = str(args or '').strip().lower()
        self.mine_direction_choice_v1603 = False
        parts = mode.split(maxsplit=1)
        if parts and parts[0] in ('on', 'start'):
            auto_choices = ('north', 'south', 'east', 'west', 'northeast',
                            'northwest', 'southeast', 'southwest', 'up', 'down')
            choice = (parts[1] if len(parts) > 1 else '').strip()
            direction = (auto_choices[int(choice)-1]
                         if choice.isdecimal() and 1 <= int(choice) <= 10
                         else mine_direction(choice)) if choice else None
            if len(parts) > 1 and direction is None:
                await self.send('Nie znam kierunku. Użyj: north, south, east, west, northeast, northwest, southeast, southwest, up, down.')
                return
            await self.set_auto_mining(True, direction=direction)
        elif mode in ('off', 'stop', '0'):
            await self.set_auto_mining(False)
        elif mode:
            # v1.60.3: the direction chosen from `kop kierunki` is continuous.
            # Accept both full Polish/English names and accessible numbered choices.
            choices = ('north', 'south', 'east', 'west', 'northeast',
                       'northwest', 'southeast', 'southwest', 'up', 'down')
            if mode in ('kierunki', 'directions', 'kierunek', 'lista', 'list'):
                self.mine_direction_choice_v1603 = True
                await self.send(
                    'Wybierz kierunek: 1 północ, 2 południe, 3 wschód, '
                    '4 zachód, 5 północny wschód, 6 północny zachód, '
                    '7 południowy wschód, 8 południowy zachód, '
                    '9 góra, 10 dół. Wpisz kop <numer> albo kop <kierunek>. '
                    'Możesz też wpisać sam numer 1-10 bez kop. Po wyborze '
                    'auto-kopanie ruszy samodzielnie. Zatrzymanie: kop off.'
                )
                return
            selection = mode.removeprefix('wybierz ').strip()
            direction = (choices[int(selection)-1]
                         if selection.isdecimal() and 1 <= int(selection) <= 10
                         else mine_direction(selection))
            if direction is None:
                await self.send('Nieznany kierunek. Wpisz kop kierunki, aby zobaczyć wybór od 1 do 10.')
                return
            await self.set_auto_mining(True, direction=direction)
        else:
            await self.mine()

    async def command_woodcut_v0490(self, args):
        mode = str(args or "").strip().lower()
        if mode in ("on", "start", "1"):
            await self.set_auto_woodcutting(True)
        elif mode in ("off", "stop", "0"):
            await self.set_auto_woodcutting(False)
        elif mode:
            await self.send("Użycie: tnij, tnij on, tnij off, woodcut on albo woodcut off.")
        else:
            await self.woodcut()

    async def command_herb_v0490(self, args):
        mode = str(args or "").strip().lower()
        if mode in ("on", "start", "1"):
            await self.set_auto_herbalism(True)
        elif mode in ("off", "stop", "0"):
            await self.set_auto_herbalism(False)
        elif mode:
            await self.send("Użycie: zbieraj, zbieraj on albo zbieraj off.")
        else:
            await self.gather_herb()

    async def command_craft_v0490(self, args):
        if not str(args or "").strip():
            await self.send("Użycie: craft <receptura>. Wpisz receptury.")
        else:
            await self.craft_item_v03114(args)

    async def command_jewelcraft_v0490(self, args):
        if not str(args or "").strip():
            await self.send("Użycie: jub <receptura>. Wpisz receptury jubilerstwo.")
        else:
            await self.jewelcraft_item(args)

    async def command_cook_v0490(self, args):
        cook_mode = str(args or "").strip().lower()
        if cook_mode in ("lista", "list", "receptury", "przepisy"):
            await self.show_recipes("cook")
        elif not cook_mode:
            await self.send("Użycie: gotuj <potrawa>. Wpisz gotuj lista albo receptury cook.")
        else:
            await self.cook_item(args)

    async def command_alchemy_v0490(self, args):
        if not str(args or "").strip():
            await self.send("Użycie: alchemia <mikstura>. Wpisz receptury alchemia.")
        else:
            await self.alchemy_item(args)

    async def command_equip_v0490(self, args):
        equip_target = self.normalize_description_query(str(args or "").strip())
        if equip_target in ("druzyna", "druzyne", "party"):
            await self.create_party()
        else:
            await self.equip_item(args)

    async def command_save_v0490(self):
        self.server.db.save_character(self.character)
        await self.send("Postać zapisana.")

    async def command_quit_v0490(self):
        await self.send("Zapisuję postać i wracam do wyboru postaci.")
        from core.perf_diagnostics_v11320 import performance_phase
        with performance_phase('logout_save'):
            await self.leave_current_character_for_selection()

        # The selection menu waits for input: do not count it as server CPU work.
        import time as _perf_time_v102009
        _menu_started_v102009 = _perf_time_v102009.perf_counter()
        try:
            selected = await self.character_selection_flow()
        finally:
            self._perf_intentional_wait_v102009 = getattr(
                self, '_perf_intentional_wait_v102009', 0.0
            ) + (_perf_time_v102009.perf_counter() - _menu_started_v102009)
        if selected is True:
            await self.enter_world()
            return None

        # Opcja 4 w MENU POSTACI wylogowuje konto. Zachowujemy wtedy
        # normalny ekran logowania bez rozłączania klienta.
        if not self.closed and self.master_account_id is None:
            _login_started_v11690 = _perf_time_v102009.perf_counter()
            try:
                logged_in = await self.login_flow()
            finally:
                self._perf_intentional_wait_v102009 += (
                    _perf_time_v102009.perf_counter() - _login_started_v11690)
            if logged_in:
                await self.enter_world()
                return None

        self.closed = True
        return COMMAND_LOOP_BREAK
