# -*- coding: utf-8 -*-
"""HP, level, XP, score, stats and Soul profile."""

import time

# v0.44.0: explicit dependencies; no compatibility-global injection.
from core.bootstrap_economy_professions import (
    SOUL_MILESTONE_GUARDIAN_REDUCTION,
    SOUL_MILESTONE_NAMES,
    SOUL_MILESTONE_SPECIALIZATION_BONUS,
    SOUL_MILESTONE_TIERS,
    SOUL_TRIAL_QUEST_IDS,
    currency_reading_text,
    soul_trial_difficulty_band,
    stat_quality_label,
)
from core.classes_skills import ROOMS
from core.progression_600 import (
    CHARACTER_MAX_LEVEL,
    CLASS_MASTERY_MAX_LEVEL,
    SOUL_MAX_LEVEL,
    SOUL_MAX_TIER,
    SOUL_TIER_THRESHOLDS,
    soul_tier_required_level,
    SOUL_WEAPON_MASTERY_MAX_LEVEL,
    soul_tier_title_for_class,
    soul_weapon_trait_for_tier_v11193,
    soul_weapon_trait_totals_v11193,
)
from core.progression_resources import character_xp_to_next, class_mastery_xp_to_next
from systems.content_registry import QUESTS
from systems.experience_cap_v2009 import experience_cap_v2009
from systems.profile_live_v10400 import current_cap_label
from core.live_level_caps_v5200 import can_grow


class SessionCharacterProfileMixin:

    async def active_effects_status_text_v11331(self):
            """NVDA-friendly live temporary effect summary for every class."""
            # V-MAX has its own expiry/Overheat transition; refresh it before
            # reading the generic active buff container so the status is truthful.
            await self.mec_refresh_vmax_v0319()
            self.cleanup_skill_buffs()

            now = time.time()
            buffs = getattr(self, "active_skill_buffs", {}) or {}
            entries = []

            def _priority(row):
                key, data = row
                name = str(data.get("name") or key)
                if name.casefold() == "v-max":
                    return (0, name.casefold())
                if str(data.get("source") or "").casefold() == "v-max":
                    return (1, name.casefold())
                return (2, name.casefold())

            for skill_id, data in sorted(buffs.items(), key=_priority):
                until = float(data.get("until", 0.0) or 0.0)
                if until and until <= now:
                    continue
                name = str(data.get("name") or skill_id).strip()
                if not name:
                    continue
                remaining = max(0, int(until - now + 0.999)) if until else 0
                label = f"{name} {remaining} s" if remaining else name
                source = str(data.get("source") or "").strip()
                if (
                    source
                    and source.casefold() != "v-max"
                    and self.character
                    and source.casefold() != str(self.character.name).casefold()
                ):
                    label += f" od {source}"
                entries.append(label)

            if int(getattr(self, "skill_guard", 0) or 0) > 0:
                entries.append(
                    f"Guard {int(self.skill_guard)} redukcji, następne trafienie"
                )
            if bool(getattr(self, "skill_evade", False)):
                entries.append("Evade, następny atak")
            if self.mec_overheat_active_v0319():
                entries.append("Overheat, do zakończenia akcji regeneracyjnej")

            if not entries:
                return "Aktywne efekty: brak."
            return "Aktywne efekty: " + "; ".join(entries) + "."

    async def show_active_effects_v11331(self):
            await self.send("AKTYWNE EFEKTY")
            await self.send(await self.active_effects_status_text_v11331())
            await self.send(
                "Pokazywane są bieżące czasowe buffy i stany bojowe. "
                "Stałe pasywki klasowe nie są tu powtarzane."
            )

    async def show_hp(self):
            """Krótki stan zasobów i aktywnych efektów pod NVDA."""
            await self.send(f"HP: {self.current_hp} z {self.max_hp()}.")
            await self.send(f"Mana: {self.current_mana} z {self.max_mana()}.")
            await self.send(await self.active_effects_status_text_v11331())

    async def show_character_level(self):
            """Every earned character/class/stat/skill/profession/tool level, NVDA-friendly."""
            from systems.level_overview_v23216 import level_overview_lines_v23216
            c = self.character
            if not can_grow("postac", c.character_level):
                await self.send(f"Poziom postaci: {c.character_level} ({current_cap_label('postac')}). Maksymalny poziom.")
            else:
                needed = character_xp_to_next(c.character_level)
                missing = max(0, int(needed) - int(c.character_xp))
                await self.send(
                    f"Poziom postaci: {c.character_level} ({current_cap_label('postac')}). "
                    f"EXP {c.character_xp} z {needed}. Brakuje {missing} EXP do Levelu {c.character_level + 1}."
                )
            if not can_grow("dusza", c.soul_level):
                await self.send(f'Dusza: Soul Level {c.soul_level} ({current_cap_label("dusza")}). Soul XP: maksimum.')
            else:
                soul_need = max(0, int(c.soul_xp_to_next()))
                soul_xp = max(0, int(c.soul_xp))
                await self.send(
                    f'Dusza: Soul Level {c.soul_level} ({current_cap_label("dusza")}). '
                    f'Soul XP {soul_xp} z {soul_need}. '
                    f'Brakuje {max(0, soul_need - soul_xp)} Soul XP do poziomu {c.soul_level + 1}.'
                )
                if c.soul_progress_is_tier_locked():
                    await self.send('Soul XP zablokowany do odblokowania kolejnego Soul Tier.')
            for line in level_overview_lines_v23216(
                    self.server.db.conn, self.account_id, c.class_name,
                    uncapped=bool(getattr(self.server.db, '_uncapped_awards_v11664', False))):
                await self.send(line)

    async def show_character_xp(self):
            """Stan EXP postaci z dokładną liczbą brakującą do następnego Levelu."""
            c = self.character
            if getattr(self.server.db, '_uncapped_awards_v11664', False):
                multi = None
            else:
                from systems.multi_cap_v23215 import multi_cap_calculation_v23217
                multi = multi_cap_calculation_v23217(self.server.db.conn, self.account_id)
            if multi and not getattr(self.server.db, '_uncapped_awards_v11664', False):
                cap = int(multi[0]); await self.send(f"Cel EXP: {cap // 2}. Multi Cap EXP: {cap}.")
            if not can_grow("postac", c.character_level):
                await self.send(f"EXP postaci: maksimum. Poziom {c.character_level} ({current_cap_label('postac')}).")
                return
            needed = character_xp_to_next(c.character_level)
            missing = max(0, int(needed) - int(c.character_xp))
            await self.send(
                f"EXP postaci: {c.character_xp} z {needed}. "
                f"Brakuje {missing} EXP do Levelu {c.character_level + 1}."
            )

    async def show_experience_cap_v2009(self, raw=""):
            """Live XP without a per-award CAP; legacy fixtures preserved."""
            if getattr(self.server.db, '_uncapped_awards_v11664', False):
                await self.send('Limit EXP i Multi CAP wyłączone. Nagrody naliczane bezpośrednio, EXP Bank nieaktywny.')
                await self.send('Wymagania poziomów pozostają bez zmian. Soul XP blokuje wymagany unlock Tieru.')
                return
            from systems.multi_cap_v23215 import multi_cap_calculation_v23217
            result = multi_cap_calculation_v23217(self.server.db.conn, self.account_id)
            if result is None:
                await self.send("Nie można odczytać Multi Cap z bazy postaci.")
                return
            cap, levels, parts, cap_parts = result
            await self.send(f"Cel EXP: {int(cap) // 2}. Multi Cap EXP: {cap} za pojedynczą nagrodę.")
            await self.send(f"Suma poziomów wliczanych do Multi CAP: {levels}.")
            await self.send("Składniki: " + "; ".join(
                f"{name}: {amount} poziomów, +{cap_parts[name]} EXP"
                for name, amount in parts.items()) + ".")
            await self.send("Przyrost co 10 poziomów: 1-10 +500; 11-20 +1000; "
                            "21-30 +5000; 31-40 +7500; dalej stawka +2500 co 10 poziomów, bez końca. "
                            "Premie OLC Multi Cap, jeśli włączone, powiększają te wkłady.")
            await self.send(
                "Ten sam limit dotyczy osobno każdej nagrody dla postaci, "
                "każdej klasy, Duszy, statystyki, skilla, profesji i narzędzia. "
                "EXP nie jest dzielony między kategorie."
            )
            await self.send(
                "Multi CAP rośnie wyłącznie dzięki poziomowi postaci, "
                "głównej klasie i zdobytym wzniesieniom. Dusza, Soul Tier, "
                "Broń Duszy, statystyki, skille, profesje i narzędzia "
                "rozwijają się niezależnie i nie zwiększają CAP. "
                "Archiwalne klasy można uwzględnić ustawieniem OLC multi_cap_all_owned_classes."
            )
            await self.send(
                "Doublecap silnego bossa: do " + str(cap * 2)
                + " EXP na nagrodę. Nowe nagrody nie zmieniają salda starego banku. "
                  "Multi Cap nie podnosi sam nagród ani progów awansu."
            )

    async def show_exp_bank_v2011(self, raw=""):
            """Read-only archive of historic bank balances; never pay live XP."""
            if getattr(self.server.db, '_uncapped_awards_v11664', False):
                rows = self.server.db.experience_bank_rows_v2011(self.account_id)
                entries = [(kind, key, amount) for kind,key,amount in rows if amount > 0]
                await self.send('EXP Bank wyłączony. Dawne salda zachowane w SQLite jako archiwum, bez automatycznych wypłat.')
                if entries:
                    await self.send('Archiwalne EXP: ' + '; '.join(f'{kind} {key}: {amount}' for kind,key,amount in entries) + '.')
                else:
                    await self.send('Brak sald archiwalnych.')
                return
            action = ' '.join(str(raw or '').strip().casefold().split())
            if action in ('odbierz wszystko', 'wyplac wszystko', 'wypłać wszystko',
                          'withdraw all', 'claim all'):
                from systems.manual_exp_bank_v11325 import redeem_exp_bank
                await redeem_exp_bank(self, all_balances=True)
                return
            if action in ('odbierz','withdraw','claim'):
                from systems.manual_exp_bank_v11325 import redeem_exp_bank
                await redeem_exp_bank(self)
                return
            rows = self.server.db.experience_bank_rows_v2011(self.account_id)
            entries = [(kind, key, amount) for kind, key, amount in rows if amount > 0]
            await self.send("EXP BANK — zachowane saldo doświadczenia z wcześniejszych nagród.")
            if not entries:
                await self.send("EXP Bank jest pusty.")
            else:
                labels = {'character': 'Postać', 'soul': 'Dusza', 'class': 'Klasa',
                          'stat': 'Statystyka', 'profession': 'Profesja',
                          'tool': 'Narzędzie', 'skill': 'Umiejętność'}
                totals = {}
                for kind, key, amount in entries:
                    totals[kind] = totals.get(kind, 0) + amount
                    await self.send(f"{labels.get(kind, kind)} {key}: {amount} EXP w banku.")
                await self.send("EXP Bank razem według kategorii: " + "; ".join(
                    f"{labels.get(kind, kind)} {amount}"
                    for kind, amount in sorted(totals.items())) + ".")
            await self.send(
                "Nowe nagrody nie pobierają EXP z banku ani nie odkładają do niego nadwyżek. "
                "expbank odbierz — wypłata do Multi Cap. "
                "expbank odbierz wszystko — wypłata całego dostępnego salda każdej dziedziny, "
                "bez limitu pojedynczej nagrody. Zablokowane lub technicznie "
                "niemożliwe do zapisania EXP pozostaje w banku."
            )

    def score_vitals_v11693(self):
            from core.perf_diagnostics_v11320 import profile_reads_v11693, performance_phase
            with performance_phase('score_vitals'), profile_reads_v11693(self):
                return (f"HP: {self.current_hp} z {self.max_hp()}.",
                        f"Mana: {self.current_mana} z {self.max_mana()}.")

    def score_attributes_v11693(self):
            from core.perf_diagnostics_v11320 import profile_reads_v11693, performance_phase
            with performance_phase('score_attributes'), profile_reads_v11693(self):
                return (f"Siła: {self.effective_strength()}.",
                        f"Zręczność: {self.effective_dexterity()}.",
                        f"Kondycja: {self.effective_constitution()}.",
                        f"Inteligencja: {self.effective_intelligence()}.",
                        f"Siła Woli: {self.effective_willpower()}.")

    async def show_score(self):
            """Czytelne podsumowanie rzeczywistej progresji postaci i Duszy."""
            c = self.character
            active_classes = self.active_class_names()
            room = ROOMS.get(c.room_id, {})

            await self.send("SCORE")
            await self.send(f"Postać: {c.name}.")
            await self.send(f"Rasa: {c.race}.")
            await self.send(f"Klasa główna: {c.class_name}.")
            await self.send(f"Poziom postaci: {c.character_level} ({current_cap_label('postac')}). EXP: {c.character_xp} z {character_xp_to_next(c.character_level) if can_grow("postac", c.character_level) else 0}.")
            for class_name in active_classes:
                row = self.server.db.class_progress_row(self.account_id, class_name)
                level = int(row["level"] or 1)
                xp = int(row["xp"] or 0)
                if not can_grow("bieglosc", level):
                    await self.send(
                        f"Biegłość {class_name}: {level} ({current_cap_label('bieglosc')}). Maksimum."
                    )
                else:
                    needed = class_mastery_xp_to_next(level)
                    missing = max(0, int(needed) - xp)
                    await self.send(
                        f"Biegłość {class_name}: {level} ({current_cap_label('bieglosc')}). "
                        f"EXP: {xp} z {needed}. Brakuje {missing} EXP do Biegłości {level + 1}."
                    )
            await self.send(f"Broń Duszy: {c.soul_weapon}.")
            await self.send(f"Soul Level: {c.soul_level} ({current_cap_label('dusza')}).")
            if not can_grow("dusza", c.soul_level):
                await self.send(f"Soul XP: maksimum. Soul Level {c.soul_level} ({current_cap_label('dusza')}).")
            else:
                soul_required = max(0, int(c.soul_xp_to_next()))
                soul_current = max(0, int(c.soul_xp))
                soul_remaining = max(0, soul_required - soul_current)
                await self.send(
                    f"Soul XP: {soul_current} z {soul_required}. "
                    + (f"Brakuje {soul_remaining} Soul XP do Soul Level {int(c.soul_level) + 1}." if soul_remaining else "Nadwyżka Soul XP zachowana. Jeden Soul Level na nagrodę.")
                )
                if c.soul_progress_is_tier_locked():
                    await self.send(
                        f"Soul XP zablokowany do odblokowania Soul Tier "
                        f"{int(c.soul_tier) + 1}."
                    )
            await self.send(f"Soul Tier: {c.soul_tier} (bez limitu) — {soul_tier_title_for_class(c.soul_tier, c.class_name)}.")
            await self.send(f"Soul Weapon Mastery: {c.soul_weapon_mastery_level} ({current_cap_label('bron_duszy')}). XP: {c.soul_weapon_mastery_xp} z {c.soul_weapon_mastery_xp_to_next() if can_grow("bron_duszy", c.soul_weapon_mastery_level) else 0}.")
            for line in self.score_vitals_v11693():
                await self.send(line)
            await self.send(await self.active_effects_status_text_v11331())
            for line in self.score_attributes_v11693():
                await self.send(line)
            await self.send(f"Charyzma: {c.charisma}.")
            await self.send(
                "Portfel: "
                + currency_reading_text(
                    c.silver, c.gold, c.mithril,
                    full_names=True, include_zero=True,
                )
                + "."
            )
            await self.send(f"Lokacja: {room.get('name') or 'Nieznana lokacja'}.")
            await self.send(f"Strefa: {room.get('zone', 'brak')}.")
            area = self.exp_area_for_room(c.room_id)
            if area:
                label, target, power = self.exp_area_dynamic_threat(area, room_id=c.room_id)
                await self.send(f"Ocena terenu dla tej postaci: {label}.")
                await self.send(
                    f"Poziom postaci: {c.character_level}. Orientacyjna siła bojowa: {power}/{CHARACTER_MAX_LEVEL}. Próg terenu: {target}/{CHARACTER_MAX_LEVEL}. "
                    f"{self.exp_area_safety_summary_v110016(area, room_id=c.room_id)}"
                )
            else:
                await self.send(
                    self.combat_power_explanation_v110016()
                )
            await self.send(
                f"Rozwój postaci: postać {current_cap_label('postac')}; "
                f"biegłość klas {current_cap_label('bieglosc')}; "
                f"Dusza {current_cap_label('dusza')}; "
                f"Broń Duszy {current_cap_label('bron_duszy')}. "
                "Statystyki bazowe bez limitu. Generator Core usunięty. "
                "Ograniczenia techniczne SQLite nadal obowiązują."
            )

    async def show_stats(self, mode=""):
            mode = self.normalize_description_query(mode)
            detailed = mode in (
                "info", "pelne", "pełne", "szczegoly", "szczegóły",
                "details", "mechanika",
            )
            c = self.character
            bonuses = self.equipment_bonus_totals()
            active_classes = self.active_class_names()

            if not detailed:
                await self.send("STATY")
                await self.send(f"Postać: {c.name}.")
                await self.send(f"Rasa: {c.race}.")
                await self.send(f"Klasa główna: {c.class_name}.")
                await self.send(f"Aktywne klasy: {', '.join(active_classes)}.")
                stat_values = (
                    ("strength", "Siła", c.strength, self.effective_strength()),
                    ("dexterity", "Zręczność", c.dexterity, self.effective_dexterity()),
                    ("constitution", "Kondycja", c.constitution, self.effective_constitution()),
                    ("intelligence", "Inteligencja", c.intelligence, self.effective_intelligence()),
                    ("willpower", "Siła Woli", c.willpower, self.effective_willpower()),
                    ("charisma", "Charyzma", c.charisma, c.charisma),
                )
                for stat_key, label, base_value, effective_value in stat_values:
                    effective_text = (
                        f" Efektywna {effective_value}."
                        if effective_value != base_value else ""
                    )
                    await self.send(
                        f"{label}: {base_value} — {stat_quality_label(base_value)}."
                        f"{effective_text} EXP {c.stat_progress_for(stat_key)} z "
                        f"{c.stat_growth_threshold_for(stat_key)}."
                    )
                await self.send(f"HP: {self.current_hp} z {self.max_hp()}.")
                await self.send(f"Mana: {self.current_mana} z {self.max_mana()}.")
                await self.send(f"Obrona fizyczna: {self.defense()}.")
                await self.send(f"Obrona magiczna: {self.magic_defense()}.")
                await self.send(f"Atak fizyczny: {self.physical_power()}.")
                await self.send(f"Moc czarów: {self.spell_power() if self.max_mana() > 0 else 0}.")
                await self.send(f"Unik: {int(self.dodge_chance() * 100)} procent.")
                await self.send(f"Krytyk: {int(round(self.critical_chance() * 100))} procent.")
                await self.send("Każda statystyka ma własny, niezależny licznik EXP.")
                await self.send("Wpisz staty info po pełne szczegóły albo help staty po pomoc.")
                return

            await self.send("STATY INFO")
            await self.send("Postać posiada własny poziom i EXP. Każda statystyka ma dodatkowo niezależny licznik EXP.")
            stat_rows = (
                ("strength", "Siła", c.strength, self.effective_strength(), bonuses["strength"]),
                ("dexterity", "Zręczność", c.dexterity, self.effective_dexterity(), bonuses["dexterity"]),
                ("constitution", "Kondycja", c.constitution, self.effective_constitution(), bonuses["constitution"]),
                ("intelligence", "Inteligencja", c.intelligence, self.effective_intelligence(), bonuses["intelligence"]),
                ("willpower", "Siła Woli", c.willpower, self.effective_willpower(), bonuses["willpower"]),
                ("charisma", "Charyzma", c.charisma, c.charisma, 0),
            )
            for stat_key, label, base, effective, gear_bonus in stat_rows:
                await self.send(f"{label}: baza {base} — {stat_quality_label(base)}.")
                if stat_key != "charisma":
                    await self.send(f"{label}: efektywna {effective}. Bonus EQ i klejnotów +{gear_bonus}.")
                else:
                    await self.send(f"{label}: efektywna {effective}.")
                await self.send(
                    f"{label}: EXP {c.stat_progress_for(stat_key)} z "
                    f"{c.stat_growth_threshold_for(stat_key)} do następnego wzrostu."
                )
            await self.send(f"HP: {self.current_hp} z {self.max_hp()}. Bonus EQ +{bonuses['hp']}.")
            await self.send(f"Mana: {self.current_mana} z {self.max_mana()}. Bonus EQ +{bonuses['mana']}.")
            await self.send(f"Obrona fizyczna: {self.defense()}.")
            await self.send(f"Obrona magiczna: {self.magic_defense()}.")
            await self.send(f"Szybkość: {self.speed()}.")
            await self.send(f"Krytyk: {int(round(self.critical_chance() * 100))} procent.")
            await self.send(f"Mnożnik krytyka: {int(self.critical_multiplier() * 100)} procent.")
            await self.send(f"Unik: {int(self.dodge_chance() * 100)} procent.")
            await self.send("Kondycja zwiększa maksymalne HP każdej klasy.")
            await self.send("Inteligencja zwiększa maksymalną Manę każdej klasy.")
            await self.send("Zręczność zwiększa szybkość, unik i krytyki każdej klasy.")
            await self.send(
                "Siła zwiększa obrażenia fizyczne i daje 25 procent swojego wpływu "
                "jako wtórne skalowanie magicznych skilli i spelli."
            )
            await self.send(f"Pasyw rasy {c.race}: {c.racial_passive_text()}.")
            for class_name in active_classes:
                await self.send(f"Pasyw klasy {class_name}: {c.class_passive_text_for(class_name)}.")
            await self.send(f"Bonus Broni Duszy klasy głównej: {c.soul_weapon_class_bonus_text()}.")
            await self.send(self.crypt_set_bonus_text())
            await self.send(self.astral_set_bonus_text())
            for line in self.class_set_status_lines():
                await self.send(line)
            await self.send(f"Rabat sklepowy z Charyzmy: {c.shop_discount_percent()} procent.")
            await self.send(f"Limit drużyny jako lider: {c.party_capacity()}.")

    def soul_milestone_text(self, tier):
            tier = int(tier)
            if tier not in SOUL_MILESTONE_TIERS:
                return ""
            name = SOUL_MILESTONE_NAMES[tier]
            c = self.character
            if c.class_name == "Łotrzyk":
                damage = c.soul_weapon_rogue_damage_bonus_percent()
                dodge = int(round(c.soul_weapon_dodge_bonus() * 100))
                effect = (
                    f"specjalizacja Łotrzyka: obrażenia fizyczne Broni Duszy "
                    f"+{damage} procent, unik z Broni Duszy +{dodge} pp"
                )
            elif c.class_name == "Strażnik":
                amount = SOUL_MILESTONE_GUARDIAN_REDUCTION[tier]
                effect = f"dodatkowa redukcja obrażeń +{amount} procent"
            else:
                amount = SOUL_MILESTONE_SPECIALIZATION_BONUS[tier]
                effect = f"dodatkowa specjalizacja Broni Duszy +{amount} procent"
            return f"{name}: {effect}."

    def soul_next_goal_text(self):
            c = self.character
            next_tier = c.soul_tier + 1
            next_title = soul_tier_title_for_class(next_tier, c.class_name)
            needed = soul_tier_required_level(next_tier)
            if c.soul_level < needed:
                goal = f"Następny cel: Soul {needed} dla Tieru {next_tier} — {next_title}."
                return goal

            quest_id = SOUL_TRIAL_QUEST_IDS.get(next_tier)
            if quest_id and next_tier % 10 == 0:
                if self.soul_tier_quest_completed(next_tier):
                    return f"Próba Tieru {next_tier} — {next_title} ukończona. Wpisz unlock."
                band = soul_trial_difficulty_band(next_tier)
                return (
                    f"Soul wymagany osiągnięty. Tier {next_tier} — {next_title} wymaga "
                    f"Próby Broni Duszy u Kapłana Elora. Pasmo: {band}."
                )
            return f"Tier {next_tier} — {next_title} jest gotowy. Wpisz unlock."

    async def show_soul(self, mode=""):
            mode = self.normalize_description_query(mode)
            detailed = mode in (
                "info", "pelne", "pełne", "szczegoly", "szczegóły",
                "details", "progi", "tiers", "tiery", "proby", "próby",
            )
            c = self.character

            if not detailed:
                await self.send("DUSZA")
                await self.send(f"Broń Duszy: {c.soul_weapon}.")
                await self.send(f"Soul Level: {c.soul_level} ({current_cap_label('dusza')}).")
                await self.send(f"Soul Tier: {c.soul_tier} (bez limitu) — {soul_tier_title_for_class(c.soul_tier, c.class_name)}.")
                await self.send(f"Soul Weapon Mastery: {c.soul_weapon_mastery_level} ({current_cap_label('bron_duszy')}).")
                if can_grow("bron_duszy", c.soul_weapon_mastery_level):
                    await self.send(f"Mastery XP: {c.soul_weapon_mastery_xp} z {c.soul_weapon_mastery_xp_to_next()}.")
                else:
                    await self.send("Mastery XP: maksimum.")
                await self.send(f"Moc Broni Duszy: {c.soul_power()}.")
                if can_grow("dusza", c.soul_level):
                    if c.soul_progress_is_tier_locked():
                        await self.send(
                            f"Soul XP: ZABLOKOWANY na Soul Poziom {c.soul_level}. "
                            f"Najpierw odblokuj Tier {c.soul_tier + 1}."
                        )
                    else:
                        await self.send(f"Soul XP: {c.soul_xp} z {c.soul_xp_to_next()}." + (" Nadwyżka zachowana; maksymalnie 1 Soul Level na nagrodę." if c.soul_xp >= c.soul_xp_to_next() else ""))
                        await self.send(f"Mnożnik wymaganego Soul XP: x{c.soul_xp_multiplier():.2f}.")
                else:
                    await self.send("Soul XP: maksimum.")
                await self.send(f"Bonus klasowy: {c.soul_weapon_class_bonus_text()}.")
                await self.send(self.soul_next_goal_text())
                await self.send("Wpisz dusza info po wszystkie progi, Próby i status następnego odblokowania.")
                return

            await self.send("DUSZA INFO")
            await self.send(f"Soul Level jest osobnym rozwojem Broni Duszy (bez limitu). Nie jest levelem postaci.")
            await self.send("Soul Level zatrzymuje się na progu następnego Tieru. Dalszy Soul XP rusza dopiero po ukończeniu Próby i użyciu unlock.")
            await self.send(f"Skille klasowe odblokowuje Biegłość właściwej klasy (bez limitu). Soul Level rozwija Broń Duszy osobno.")
            await self.send(f"Broń Duszy: {c.soul_weapon}.")
            await self.send(f"Soul Level: {c.soul_level} ({current_cap_label('dusza')}).")
            await self.send(f"Soul Tier: {c.soul_tier} (bez limitu) — {soul_tier_title_for_class(c.soul_tier, c.class_name)}.")
            await self.send(f"Soul Weapon Mastery: {c.soul_weapon_mastery_level} ({current_cap_label('bron_duszy')}).")
            if can_grow("bron_duszy", c.soul_weapon_mastery_level):
                await self.send(f"Mastery XP: {c.soul_weapon_mastery_xp} z {c.soul_weapon_mastery_xp_to_next()}. XP wpada tylko za zwykłe trafienia Bronią Duszy.")
            else:
                await self.send(f"Mastery XP: maksimum. Soul Weapon Mastery {SOUL_WEAPON_MASTERY_MAX_LEVEL}.")
            _mastery = c.soul_weapon_mastery_bonus()
            await self.send(
                f"Premie Mastery: +{_mastery['damage_percent']:.1f}% obrażeń podstawowego ataku; "
                f"+{_mastery['crit_chance']*100:.1f} pp krytyka; +{_mastery['crit_damage_percent']:.1f}% obrażeń krytycznych; "
                f"+{_mastery['boss_damage_percent']:.1f}% przeciw bossom; "
                f"{_mastery['echo_chance']*100:.1f}% szansy na Echo zadające {_mastery['echo_damage_percent']:.0f}% obrażeń."
            )
            await self.send(f"Moc Broni Duszy: {c.soul_power()}.")
            if can_grow("dusza", c.soul_level):
                if c.soul_progress_is_tier_locked():
                    await self.send(
                        f"Soul XP: ZABLOKOWANY na Soul Poziom {c.soul_level}. "
                        f"Najpierw odblokuj Tier {c.soul_tier + 1}."
                    )
                else:
                    await self.send(f"Soul XP: {c.soul_xp} z {c.soul_xp_to_next()}." + (" Nadwyżka zachowana; maksymalnie 1 Soul Level na nagrodę." if c.soul_xp >= c.soul_xp_to_next() else ""))
                    await self.send(f"Mnożnik wymaganego Soul XP: x{c.soul_xp_multiplier():.2f}.")
            else:
                await self.send(f"Soul XP: maksimum. Soul Level {SOUL_MAX_LEVEL}.")
            await self.send(f"Bonus klasowy Broni Duszy: {c.soul_weapon_class_bonus_text()}.")
            trait = soul_weapon_trait_for_tier_v11193(c.soul_tier, c.class_name)
            totals = soul_weapon_trait_totals_v11193(c.soul_tier, c.class_name)
            if trait:
                await self.send(f"Najnowsza właściwość T{c.soul_tier}: {trait['name']}. {trait['description']}.")
            await self.send(
                f"Łączne właściwości klasy {c.class_name}: +{totals['damage_percent']:.1f}% obrażeń podstawowego ataku; "
                f"+{totals['crit_chance']*100:.1f} pp krytyka; +{totals['crit_damage_percent']:.0f}% obrażeń krytycznych; "
                f"{totals['lifesteal_percent']:.1f}% wysysania życia; +{totals['execute_damage_percent']:.1f}% obrażeń przy celu do 35% HP; "
                f"+{totals['boss_damage_percent']:.1f}% obrażeń przeciw bossom; {totals['mana_restore_percent']:.1f}% obrażeń zwracane jako Mana."
            )
            await self.send("Progi Soul: wymagany Soul Level = docelowy Tier razy 10, od T2. T1 jest startowy.")
            await self.send(f"Próby u Kapłana Elora co 10 Tierów do T{SOUL_MAX_TIER}. Dalej: rozwój według Soul Level bez nowych Prób.")
            await self.send("Po ukończeniu Próby wpisz unlock, aby odblokować przygotowany Tier.")
            # v103: nie wypowiadaj 499 szczegółowych wierszy przez NVDA.
            # Pokaz tylko najbliższe proby wokół obecnego Tieru; pozostałe
            # poziomy nie są ukryte, a admin live era soul NUMER je pokazuje.
            first_tier = max(2, int(c.soul_tier) - 2)
            last_tier = int(c.soul_tier) + 8
            await self.send(f"Najbliższe Próby: Tiery {first_tier}–{last_tier}."
                            " Rozwój bez limitu.")
            for tier in range(first_tier, last_tier + 1):
                quest_id = SOUL_TRIAL_QUEST_IDS.get(tier) if tier % 10 == 0 else None
                quest = QUESTS.get(quest_id, {}) if quest_id else {}
                required_soul = soul_tier_required_level(tier)
                row = self.server.db.quest(self.account_id, quest_id) if quest_id else None
                if c.soul_tier >= tier:
                    state = "Tier odblokowany"
                elif row and row["status"] == "completed":
                    state = "Próba ukończona; wpisz unlock"
                elif row and row["status"] == "active":
                    needed = int(quest.get("needed", 1))
                    progress = int(row["progress"])
                    state = f"Próba aktywna; postęp {progress} z {needed}"
                elif c.soul_level < required_soul:
                    state = f"zablokowana do Soul {required_soul}"
                elif c.soul_tier < tier - 1:
                    state = f"najpierw odblokuj Tier {tier - 1}"
                else:
                    state = "dostępna u Kapłana Elora"
                band = quest.get("trial_band", soul_trial_difficulty_band(tier)) if quest_id else "bez Próby"
                trait = soul_weapon_trait_for_tier_v11193(tier, c.class_name)
                trait_text = f" Właściwość: {trait['name']} - {trait['description']}." if trait else ""
                tier_title = soul_tier_title_for_class(tier, c.class_name)
                await self.send(f"Tier {tier}: {tier_title}. Wymaga Soul {required_soul}. Próba: {band}. {state}." + trait_text)

            await self.send("KAMIENIE MILOWE BRONI DUSZY")
            for milestone_tier in SOUL_MILESTONE_TIERS:
                state = "aktywne" if c.soul_tier >= milestone_tier else "zablokowane"
                await self.send(f"T{milestone_tier}: {self.soul_milestone_text(milestone_tier)} Stan: {state}.")
            await self.send(self.soul_next_goal_text())
            await self.send(
                "Mityczna Krypta jest dostępna bez progu Soul Level; Mityczna Wieża Astralna nadal wymaga Soul 100. "
                "Nie wymagają ukończenia zwykłej Krypty ani zwykłej Wieży."
            )
            await self.send("Wysokopoziomowe elity i bossowie mogą dawać bardzo duże ilości Soul XP.")
