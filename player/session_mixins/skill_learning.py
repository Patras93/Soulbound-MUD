from systems.runtime_activation import enabled as _sb107_runtime_enabled
# Native method implementations with ordinary, declared dependencies.

# -*- coding: utf-8 -*-
"""Skill discovery, catalog, learning and target validation."""

# v0.44.0: explicit dependencies; no compatibility-global injection.
import math
import random
import time
from systems.gameplay_balance_v11718 import recovery_skill
from core.bootstrap_economy_professions import SOUL_MILESTONE_TIERS, SOUL_TRIAL_QUEST_IDS
from core.classes_skills import (
    CLASSES, CLASS_SKILLS, NATURAL_SKILL_INTENTS, ROOMS, effective_skill_mana_cost,
    MEC_PROTOCOL_SKILLS_V11155,
)
from core.progression_600 import (
    SKILL_MAX_LEVEL, SOUL_MAX_TIER, SOUL_TIER_THRESHOLDS,
    soul_tier_title_for_class, soul_weapon_trait_for_tier_v11193,
    soul_tier_required_level,
)
from core.progression_resources import (
    skill_cooldown_multiplier, skill_xp_to_next, v0190_mob_stage,
    v0190_scaled_gain, skill_power_multiplier,
)
from network.protocol_gameplay_utils import find_by_name, normalize_lookup_text
from systems.content_registry import MOB_TEMPLATES, NPCS, QUESTS
from systems.soul_ancients_v1330 import ancient_attack
from systems.soul_evolutions_v1332 import council_allies
from systems.equipment_crafting import GUILD_REPUTATION_MAX
from world.economy_quests import v0863_is_boss_template


class SessionSkillLearningMixin:
    async def unlock(self, multi=False):
            if multi:
                # v105: no mass-spam; one persistent save and one NVDA message.
                start = int(self.character.soul_tier)
                limit = start
                stop_reason = ''
                while limit < max(start + 1, int(self.character.soul_level) // 10):
                    # Beyond the existing T6000 trials, all future thresholds
                    # follow one arithmetic curve. Do not run millions of loop
                    # iterations for a high-level character using unlock multi.
                    if limit >= SOUL_MAX_TIER:
                        limit = max(limit, int(self.character.soul_level) // 10)
                        break
                    trial_tier = limit + 1
                    needed = soul_tier_required_level(trial_tier)
                    if int(self.character.soul_level) < needed:
                        stop_reason = f'wymaga Soul Level {needed}'
                        break
                    quest_id = SOUL_TRIAL_QUEST_IDS.get(trial_tier) if trial_tier % 10 == 0 else None
                    if quest_id and not self.soul_tier_quest_completed(trial_tier):
                        stop_reason = f'Próba Tieru {trial_tier} u Kapłana Elora'
                        break
                    limit = trial_tier
                if limit == start:
                    await self.send(f'Nie można odblokować Tieru {start+1}: {stop_reason or f"wymaga Soul Level {soul_tier_required_level(start + 1)}"}.')
                    return
                self.character.soul_tier = limit
                self.server.db.save_character(self.character)
                await self.send(f'Odblokowano Soul Tier {start+1}–{limit}. '
                                f'Moc Broni Duszy: {self.character.soul_power()}. '
                                f'Następny cel: {stop_reason or f"Soul Level {soul_tier_required_level(limit + 1)}"}.')
                await self.server.broadcast_room(self.character.room_id,
                    f'{self.character.name} rozwinął Soul Tier do {limit}.',
                    exclude=self, history_category='system')
                return
            next_tier = self.character.soul_tier + 1
            needed_level = soul_tier_required_level(next_tier)
            if self.character.soul_level < needed_level:
                await self.send(
                    f"Tier {next_tier} wymaga Soul Level {needed_level}. "
                    f"Masz Soul Level {self.character.soul_level}."
                )
                return

            required_quest = SOUL_TRIAL_QUEST_IDS.get(next_tier)
            if next_tier % 10 == 0 and required_quest and not self.soul_tier_quest_completed(next_tier):
                await self.send(
                    f"Masz wymagany Soul Level, ale Tier {next_tier} wymaga jeszcze "
                    f"zadania {QUESTS[required_quest]['name']}. "
                    "Idź do Kapłana Elora w Świątyni Odrodzenia."
                )
                return

            self.character.soul_tier = next_tier
            self.server.db.save_character(self.character)
            tier_title = soul_tier_title_for_class(next_tier, self.character.class_name)
            await self.send(
                f"Odblokowano Soul Tier {next_tier}: {tier_title}. "
                f"Moc Broni Duszy: {self.character.soul_power()}."
            )
            # v0.36.8: odblokowanie Soul Tieru jest wydarzeniem lokalnym.
            # Każdy gracz stojący w dokładnie tej samej lokacji dostaje krótką
            # informację, niezależnie od członkostwa w drużynie. Właściciel
            # Tieru ma już pełny komunikat powyżej, więc jest wykluczony z
            # broadcastu, aby NVDA nie czytał awansu dwa razy.
            await self.server.broadcast_room(
                self.character.room_id,
                f"{self.character.name} odblokował Soul Tier {next_tier}: {tier_title}.",
                exclude=self,
                history_category="system",
            )
            await self.send(
                f"Nowy bonus klasowy Broni Duszy: "
                f"{self.character.soul_weapon_class_bonus_text()}."
            )
            trait = soul_weapon_trait_for_tier_v11193(next_tier, self.character.class_name)
            if trait:
                await self.send(
                    f"Nowa właściwość Broni Duszy: {trait['name']}. {trait['description']}."
                )
            if next_tier in SOUL_MILESTONE_TIERS:
                await self.send(
                    "KAMIEŃ MILOWY. " + self.soul_milestone_text(next_tier)
                )
            await self.send(self.soul_next_goal_text())

    def class_skills(self):
            skills = []
            for class_name in self.active_class_names():
                skills.extend(CLASS_SKILLS.get(class_name, []))
            return skills

    def selected_job_ability(self, slot_type):
            skill_id=self.server.db.job_ability_slot(self.account_id,slot_type)
            return self.skill_by_id(skill_id) if skill_id else None

    def job_ability_selected(self, slot_type, skill_id):
            return self.server.db.job_ability_slot(self.account_id,slot_type)==str(skill_id)

    async def handle_job_set(self, raw):
            parts=str(raw or "").strip().split(maxsplit=2)
            if len(parts)<2 or parts[0].casefold()!="set":
                await self.send("Użycie: job set inherent <nazwa> albo job set counter <nazwa>.")
                return
            slot=parts[1].casefold()
            if slot not in ("inherent","counter"):
                await self.send("Dostępne sloty job: inherent, counter.")
                return
            if len(parts)<3:
                current=self.selected_job_ability(slot)
                await self.send(f"{slot}: {current['name'] if current else 'brak'}.")
                return
            wanted=parts[2].strip()
            # UOSS source syntax includes the job name, e.g.
            # "job set counter mec Intercept System". Soulbound also accepts
            # the shorter "job set counter Intercept System".
            if wanted.casefold().startswith("mec "):
                wanted=wanted[4:].strip()
            if wanted.casefold() in ("none","brak","off","wyłącz","wylacz"):
                self.server.db.clear_job_ability_slot(self.account_id,slot)
                await self.send(f"Slot {slot} wyłączony.")
                return
            skill,_target=self.find_skill_from_input(wanted)
            if not skill or str(skill.get("mec_role","")).casefold()!=slot:
                await self.send(f"Nie znajduję nauczonej umiejętności typu {slot} o tej nazwie.")
                return
            if not self.server.db.knows_skill(self.account_id,skill["id"]):
                await self.send(f"Najpierw naucz się: {skill['name']}.")
                return
            if not self.skill_mastery_unlocked(skill):
                await self.send(f"Nie spełniasz jeszcze wymagań: {skill['name']}.")
                return
            self.server.db.set_job_ability_slot(self.account_id,slot,skill["id"])
            await self.send(f"Ustawiono {slot}: {skill['name']}.")

    def class_teacher(self, class_name=None):
            wanted = class_name or self.character.class_name
            from systems.published_classes_v7700 import inherited_parent
            wanted_base=inherited_parent(wanted) or wanted
            for npc_id, npc in NPCS.items():
                if npc.get("teacher_class") == wanted_base:
                    if wanted_base != wanted:
                        npc=dict(npc,teacher_class=wanted)
                    return npc_id, npc
            return None, None

    def normalized_skill_text(self, value):
            return self.normalize_description_query(value)

    def skill_natural_tokens(self, skill):
            tokens = set()
            names = [skill["name"], skill["id"]] + skill.get("aliases", [])
            names += skill.get("natural_tags", [])

            for value in names:
                normalized = self.normalized_skill_text(value)
                if not normalized:
                    continue
                tokens.add(normalized)
                tokens.update(normalized.split())

            return tokens

    def natural_skill_from_input(self, raw):
            raw = str(raw or "").strip()
            normalized = self.normalized_skill_text(raw)
            if not normalized:
                return None, ""

            words = normalized.split()
            raw_words = raw.split()

            # Naturalny intent jest pierwszym słowem.
            intent = words[0]
            spec = NATURAL_SKILL_INTENTS.get(intent)
            if not spec:
                return None, ""

            known = self.server.db.learned_skill_ids(self.account_id)
            candidates = []

            for skill in self.class_skills():
                if skill["id"] not in known:
                    continue
                if not self.skill_mastery_unlocked(skill):
                    continue

                kinds = spec.get("kinds")
                if kinds and skill.get("kind") not in kinds:
                    continue

                wanted_tags = spec.get("tags")
                if wanted_tags:
                    tokens = self.skill_natural_tokens(skill)
                    if not tokens.intersection(wanted_tags):
                        continue

                progress = self.server.db.skill_progress(
                    self.account_id, skill["id"]
                )
                score = (
                    int(skill["unlock"]),
                    int(progress["level"]),
                )
                candidates.append((score, skill))

            if not candidates:
                return None, ""

            candidates.sort(key=lambda entry: entry[0], reverse=True)
            best_score = candidates[0][0]
            best = [
                skill
                for score, skill in candidates
                if score == best_score
            ]

            # Przy remisie nie wybieramy losowo pomiędzy multiclassami.
            if len(best) != 1:
                return None, ""

            target = " ".join(raw_words[1:]) if len(raw_words) > 1 else ""
            return best[0], target

    def find_skill_from_input(self, raw):
            skills = self.class_skills()
            raw = raw.strip()
            if not raw:
                return None, ""

            first = raw.split(maxsplit=1)
            if first[0].isdigit():
                number = int(first[0])
                if 1 <= number <= len(skills):
                    return (
                        skills[number - 1],
                        first[1] if len(first) > 1 else "",
                    )

            normalized = self.normalized_skill_text(raw)
            matches = []

            # Najpierw pełne nazwy, ID i oficjalne aliasy.
            for skill in skills:
                for name in [skill["name"], skill["id"]] + skill.get("aliases", []):
                    n = self.normalized_skill_text(name)
                    if normalized == n:
                        matches.append((len(n), skill, ""))
                    elif normalized.startswith(n + " "):
                        word_count = len(name.split())
                        target = " ".join(raw.split()[word_count:])
                        matches.append((len(n), skill, target))

            if matches:
                matches.sort(key=lambda x: x[0], reverse=True)
                return matches[0][1], matches[0][2]

            # Naturalne intencje, np. heal, tarcza, ogien, ciecie, pocisk.
            natural_skill, natural_target = self.natural_skill_from_input(raw)
            if natural_skill:
                return natural_skill, natural_target

            # Fallback: krótka nazwa po fragmencie pełnej nazwy/aliasu,
            # ale tylko jeśli wskazuje dokładnie jeden skill.
            shortcut_matches = {}
            raw_words = raw.split()

            for skill in skills:
                shortcuts = set()
                names = [skill["name"]] + skill.get("aliases", [])
                for name in names:
                    n = self.normalized_skill_text(name)
                    words = n.split()
                    if not words:
                        continue

                    shortcuts.update(words)

                    for count in range(1, len(words)):
                        shortcuts.add(" ".join(words[:count]))
                        shortcuts.add(" ".join(words[count:]))

                shortcuts.difference_update({
                    "maly", "male", "wielki", "wielkie", "cios",
                    "uderzenie", "bariera", "duszy", "krwi",
                    "umyslu", "energii",
                })

                for shortcut in shortcuts:
                    if normalized == shortcut:
                        target = ""
                    elif normalized.startswith(shortcut + " "):
                        word_count = len(shortcut.split())
                        target = " ".join(raw_words[word_count:])
                    else:
                        continue

                    shortcut_matches.setdefault(skill["id"], []).append(
                        (len(shortcut), skill, target)
                    )

            if len(shortcut_matches) != 1:
                return None, ""

            only_matches = next(iter(shortcut_matches.values()))
            only_matches.sort(key=lambda x: x[0], reverse=True)
            return only_matches[0][1], only_matches[0][2]

    def class_codex_class_name(self, query):
            value = self.normalize_description_query(query or "")
            if not value:
                return None
            english = {
                "warrior": "Wojownik",
                "berserker": "Berserker",
                "rogue": "Łotrzyk",
                "hunter": "Łowca",
                "monk": "Mnich",
                "guardian": "Strażnik",
                "mage": "Mag",
                "necromancer": "Nekromanta",
                "priest": "Kapłan",
                "cleric": "Kapłan",
                "warlock": "Czarownik",
                "druid": "Druid",
                "psionic": "Psionik",
                "psion": "Psionik",
            }
            if value in english:
                return english[value]
            return self.find_class_name(query)

    def class_codex_training_cost(self, class_name, skill):
            base_cost = self.skill_training_cost_silver(skill)
            discount = self.character.guild_training_discount(class_name)
            final_cost = max(1, int(round(base_cost * (1.0 - discount))))
            return base_cost, final_cost, discount

    async def show_class_codex(self, args=""):
            """NVDA-friendly class skill codex with teacher, Soul requirement and current price."""
            raw = (args or "").strip()
            normalized = self.normalize_description_query(raw)
            all_classes = [row[0] for row in CLASSES]
            active = self.active_class_names()
            learned = self.server.db.learned_skill_ids(self.account_id)

            if normalized in ("", "info", "pomoc", "help"):
                await self.send(
                    "CODEX KLASOWY. Użycie: kodeksklasowy <klasa>, "
                    "kodeksklasowy moje albo kodeksklasowy wszystkie. "
                    "English: classcodex <class>, classcodex mine, classcodex all."
                )
                await self.send("Klasy: " + ", ".join(all_classes) + ".")
                return

            if normalized in ("moje", "mine", "my", "aktywne", "active"):
                classes = list(active)
            elif normalized in ("wszystkie", "all", "pełny", "pelny", "full"):
                classes = list(all_classes)
            else:
                class_name = self.class_codex_class_name(raw)
                if not class_name:
                    await self.send(
                        "Nie rozpoznaję klasy. Użyj kodeksklasowy info, aby usłyszeć listę klas."
                    )
                    return
                classes = [class_name]

            if not classes:
                await self.send("Nie masz aktywnej klasy do pokazania.")
                return

            for class_name in classes:
                teacher_id, teacher = self.class_teacher(class_name)
                teacher_name = teacher["name"] if teacher else "brak nauczyciela"
                teacher_room = (
                    ROOMS[teacher["room"]]["name"]
                    if teacher and teacher.get("room") in ROOMS
                    else "nieznana lokacja"
                )
                rep = self.character.guild_reputation(class_name)
                rank = self.character.guild_rep_rank(class_name)
                discount_percent = int(round(self.character.guild_training_discount(class_name) * 100))
                active_text = "aktywna" if class_name in active else "nieaktywna"
                await self.send(
                    f"CODEX KLASOWY: {class_name}. Klasa {active_text}. "
                    f"Nauczyciel: {teacher_name}. Sala: {teacher_room}. "
                    f"Reputacja Gildii: {rep}/{GUILD_REPUTATION_MAX}, {rank[1]}. "
                    f"Rabat na naukę: {discount_percent} procent."
                )

                skills = CLASS_SKILLS.get(class_name, [])
                if not skills:
                    await self.send("Brak zdefiniowanych umiejętności tej klasy.")
                    continue

                for number, skill in enumerate(skills, 1):
                    base_cost, final_cost, discount = self.class_codex_training_cost(class_name, skill)
                    if skill["id"] in learned:
                        row = self.server.db.skill_progress(self.account_id, skill["id"])
                        level = int(row["level"])
                        status = f"ODBLOCKOWANA I NAUCZONA, Skill Level {level}"
                    elif class_name not in active:
                        if self.class_mastery_level(class_name) < int(skill["unlock"]):
                            status = (
                                f"ZABLOKOWANA: klasa nieaktywna i wymaga Biegłości {skill['unlock']}"
                            )
                        else:
                            status = "ZABLOKOWANA: klasa nieaktywna"
                    elif self.class_mastery_level(class_name) < int(skill["unlock"]):
                        status = f"ZABLOKOWANA: wymaga Biegłości {skill['unlock']}"
                    else:
                        status = "ODBLOKOWANA: dostępna do nauki"

                    if discount > 0:
                        cost = (
                            f"{self.training_cost_text(final_cost)} po rabacie {int(round(discount*100))} procent; "
                            f"cena bazowa {self.training_cost_text(base_cost)}"
                        )
                    else:
                        cost = self.training_cost_text(final_cost)

                    mana = (self.combat_skill_payment_v11720(skill, class_name) if recovery_skill(skill)
                            else effective_skill_mana_cost(skill, class_name))
                    mana_text = f" Mana {mana}." if mana else ""
                    await self.send(
                        f"{number}. {skill['name']}. Biegłość {skill['unlock']}. "
                        f"Nauczyciel: {teacher_name}, {teacher_room}. "
                        f"Koszt: {cost}. Status: {status}."
                        f"{mana_text}"
                        + (f" Mechaniczny cooldown {skill.get('cooldown', 0)} sekund." if skill.get("mechanic_cooldown") else " Bez cooldownu.")
                        + f" {skill.get('desc', '')}"
                    )

    async def show_all_skill_names(self):
            await self.send("NAZWY SKILLI WSZYSTKICH KLAS")
            for class_name in [cls[0] for cls in CLASSES]:
                skills = CLASS_SKILLS.get(class_name, [])
                names = ", ".join(
                    f"{index}. {skill['name']}"
                    for index, skill in enumerate(skills, 1)
                )
                await self.send(f"{class_name}: {names}.")
            await self.send(
                "Nazw możesz używać w komendach skill <nazwa> oraz naucz <nazwa>."
            )

    async def show_skill_catalog_names(self, class_names, title):
            """NVDA-friendly compact catalog: names in chunks, grouped by class."""
            class_names = list(class_names or [])
            await self.send(title)
            total = 0
            for class_name in class_names:
                skills = list(CLASS_SKILLS.get(class_name, []))
                total += len(skills)
                await self.send(f"{class_name}: {len(skills)} umiejętności.")
                if not skills:
                    continue
                chunk_size = 20
                for start_index in range(0, len(skills), chunk_size):
                    chunk = skills[start_index:start_index + chunk_size]
                    first = start_index + 1
                    last = start_index + len(chunk)
                    names = ", ".join(
                        f"{index}. {skill['name']}"
                        for index, skill in enumerate(chunk, first)
                    )
                    await self.send(f"{class_name} {first}-{last}: {names}.")
            await self.send(
                f"Łącznie: {total}. Szczegóły konkretnej umiejętności: "
                "help <nazwa>, help skill <nazwa> albo skill info <nazwa>."
            )

    async def show_skills(self, args=""):
            mode = normalize_lookup_text(str(args or "").strip())
            all_classes = [row[0] for row in CLASSES]
            if mode in ("all", "wszystkie", "wszystko", "pelne", "pelny", "full"):
                await self.show_skill_catalog_names(
                    all_classes,
                    "SKILLS ALL. Wszystkie skille i spelle wszystkich 14 klas.",
                )
                return

            # Wygodne skills <klasa> bez konieczności otwierania kodeksu.
            if mode:
                matched = next(
                    (name for name in all_classes if normalize_lookup_text(name) == mode),
                    None,
                )
                if matched:
                    await self.show_skill_catalog_names(
                        [matched], f"SKILLS: {matched}."
                    )
                    return
                await self.send(
                    "Użycie: skills, skills all albo skills <klasa>."
                )
                return

            active = self.active_class_names()
            learned = self.server.db.learned_skill_ids(self.account_id)
            await self.send(
                f"UMIEJĘTNOŚCI AKTYWNYCH KLAS. Klasy: {', '.join(active)}. "
                f"Soul Level: {self.character.soul_level}."
            )

            global_number = 0
            for class_name in active:
                teacher_id, teacher = self.class_teacher(class_name)
                teacher_room = (
                    ROOMS[teacher["room"]]["name"] if teacher else "nieznana lokacja"
                )
                await self.send(f"Klasa {class_name}:")
                mastery = self.class_mastery_level(class_name)
                visible_skills = [
                    skill
                    for skill in CLASS_SKILLS.get(class_name, [])
                    if skill["id"] in learned or mastery >= int(skill.get("unlock", 1) or 1)
                ]
                if not visible_skills:
                    await self.send(
                        "Brak umiejętności dostępnych na aktualnej Biegłości tej klasy."
                    )
                    continue
                for skill in visible_skills:
                    global_number += 1
                    progress_text = ""
                    skill_level = 1

                    if skill["id"] in learned:
                        row = self.server.db.skill_progress(
                            self.account_id, skill["id"]
                        )
                        skill_level = int(row["level"])
                        if skill_level >= SKILL_MAX_LEVEL:
                            progress_text = (
                                f" Skill Level {skill_level}, maksymalny."
                            )
                        else:
                            progress_text = (
                                f" Skill Level {skill_level}, XP {row['xp']} z "
                                f"{skill_xp_to_next(skill_level)}, użycia {row['uses']}."
                            )
                        status = "nauczona"
                    else:
                        status = (
                            f"gotowa do nauki u {teacher['name']} "
                            f"w lokacji {teacher_room}"
                        )

                    mana_cost = (self.combat_skill_payment_v11720(skill, class_name) if recovery_skill(skill)
                                 else effective_skill_mana_cost(skill, class_name))
                    mana = f", Mana {mana_cost}" if mana_cost else ""
                    if skill.get("mechanic_cooldown"):
                        effective_cd = self.effective_skill_cooldown(skill, skill_level)
                        remaining = max(
                            0, int(self.skill_cooldown_ready_at_v0364(skill) - time.time() + 0.999)
                        )
                        cooldown_text = f" Mechaniczny cooldown {effective_cd} sekund"
                        if remaining:
                            cooldown_text += f", pozostało {remaining} sekund"
                        cooldown_text += "."
                    else:
                        cooldown_text = " Bez cooldownu."

                    await self.send(
                        f"{global_number}. {skill['name']}. {status}."
                        f"{progress_text}{mana}{cooldown_text} {skill['desc']}"
                    )

            await self.send(
                "Numery dotyczą wspólnej listy aktywnych klas. "
                "Przy nauczycielu komenda learn <numer> używa lokalnej listy jego klasy."
            )
            await self.send(
                f"Każdy nauczony skill ma własny Skill Level 1-{SKILL_MAX_LEVEL} i XP. "
                "Lista pokazuje tylko skille odblokowane na aktualnej Biegłości klasy."
            )

    async def show_spells(self, args=""):
            mode = normalize_lookup_text(str(args or "").strip())
            magic_classes = [name for name, class_type, _weapon, _power in CLASSES if class_type == "magic"]
            if mode in ("all", "wszystkie", "wszystko", "pelne", "pelny", "full"):
                await self.show_skill_catalog_names(
                    magic_classes,
                    "SPELLS ALL. Czary wszystkich klas magicznych.",
                )
                return

            if mode:
                matched = next(
                    (name for name in magic_classes if normalize_lookup_text(name) == mode),
                    None,
                )
                if matched:
                    await self.show_skill_catalog_names([matched], f"SPELLS: {matched}.")
                    return
                await self.send(
                    "Użycie: spells, spells all, spels all, czary albo spells <klasa magiczna>."
                )
                return

            active_magic = [name for name in self.active_class_names() if name in magic_classes]
            if not active_magic:
                await self.send(
                    "Nie masz aktywnej klasy magicznej. Wpisz spells all, aby poznać wszystkie czary."
                )
                return
            await self.show_skill_catalog_names(
                active_magic,
                "CZARY AKTYWNYCH KLAS MAGICZNYCH.",
            )

    def protected_friendly_npc(self, query):
            room_id = self.character.room_id
            candidates = {
                npc_id: npc
                for npc_id, npc in NPCS.items()
                if npc.get("room") == room_id
            }
            if not candidates:
                return None

            found = find_by_name(candidates, query)
            if not found:
                return None
            return found[1]

    async def reject_friendly_npc_attack(self, query):
            npc = self.protected_friendly_npc(query)
            if not npc:
                return False

            await self.send(
                f"{npc['name']} jest pokojowym i chronionym NPC-em. "
                "Sprzedawców, nauczycieli, postaci zadaniowych i innych "
                "pomocnych NPC-ów nie można atakować ani zabijać."
            )
            return True

    def protected_player_target(self, query):
            raw = normalize_lookup_text(str(query or "").strip())
            if not raw:
                return None
            for session in list(self.server.sessions):
                if session.closed or not session.character:
                    continue
                if session.character.room_id != self.character.room_id:
                    continue
                if normalize_lookup_text(session.character.name) == raw:
                    return session
            return None

    async def reject_player_attack(self, query):
            target = self.protected_player_target(query)
            if not target:
                return False
            if target is self:
                await self.send(
                    "Nie możesz zaatakować własnej postaci. PvP jest wyłączone w Soulbound."
                )
            else:
                await self.send(
                    f"Nie możesz zaatakować gracza {target.character.name}. "
                    "PvP jest wyłączone: gracze nie mogą ranić ani zabijać innych graczy."
                )
            return True

    def skill_progress_data(self, skill):
            if not self.server.db.knows_skill(self.account_id, skill["id"]):
                return {"level": 0, "xp": 0, "uses": 0}
            row = self.server.db.skill_progress(self.account_id, skill["id"])
            return {
                "level": int(row["level"]),
                "xp": int(row["xp"]),
                "uses": int(row["uses"]),
            }

    def effective_skill_cooldown(self, skill, skill_level):
            if not skill.get("mechanic_cooldown"):
                return 0
            return max(
                1,
                int(round(int(skill.get("cooldown", 0) or 0) * skill_cooldown_multiplier(skill_level)))
            )

    def skill_content_stage_v11342(self, skill):
            stages=[]
            for key in (
                "generator_level","required_mastery","required_level",
                "min_level","level","req_level",
            ):
                try:
                    value=int(skill.get(key,0) or 0)
                except (TypeError,ValueError):
                    value=0
                if value>0:
                    stages.append(value)
            if self.combat_mob_key:
                mob=self.server.world.mobs.get(self.combat_mob_key)
                if mob and mob.alive and mob.room_id==self.character.room_id:
                    template=MOB_TEMPLATES.get(mob.template_id,{})
                    if template:
                        stages.append(v0190_mob_stage(template))
            if not stages:
                try:
                    stages.append(int(self.highest_active_class_mastery()))
                except (TypeError,ValueError):
                    stages.append(1)
            return max(1,min(800,max(stages)))

    async def grant_skill_use_xp(self, skill):
            current=self.skill_progress_data(skill)
            raw_gain=25+random.randint(0,10)
            skill_level=max(1,current.get("level",1))
            content_stage=self.skill_content_stage_v11342(skill)
            gain=v0190_scaled_gain(
                raw_gain,skill_level,"skill",30
            )
            gain=max(
                1,
                int(round(
                    gain
                    * self.progression_content_multiplier_v11342(
                        content_stage
                    )
                )),
            )
            gain=self.apply_double_xp(gain)
            from systems.experience_bank_v2011 import banked_experience_v2011
            gain=banked_experience_v2011(
                self.server.db, self.account_id, gain, 'skill', skill_level,
                source_key=skill['id'])
            result = self.server.db.add_skill_xp(
                self.account_id, skill["id"], gain
            )
            if result["level_ups"]:
                await self.send(
                    f"{skill['name']} awansuje na Skill Level {result['level']}.",
                    combat_detail="essential" if self.combat_mob_key else None,
                )
            if result["level"] >= SKILL_MAX_LEVEL:
                await self.send(
                    f"{skill['name']}: Skill Level {SKILL_MAX_LEVEL}. Maksymalny poziom.",
                    combat_detail="full" if self.combat_mob_key else None,
                )
            else:
                await self.send(
                    f"{skill['name']}: Skill XP +{gain}. "
                    f"Level {result['level']}, XP {result['xp']} z {result['next_xp']}.",
                    combat_detail="full" if self.combat_mob_key else None,
                )
            # v0.33.0: pasywne umiejętności tej samej klasy również rozwijają się
            # podczas realnego używania aktywnych skilli. Dostają 25% bazowego Skill XP,
            # dzięki czemu ich poziom 1-600 ma znaczenie bez osobnej komendy cast.
            if str(skill.get("kind", "")) != "passive":
                skill_class = self.skill_class_name(skill)
                passive_gain = max(1, gain // 4)
                for passive in CLASS_SKILLS.get(skill_class, []):
                    if passive.get("kind") != "passive" or passive.get("id") == skill.get("id"):
                        continue
                    if not self.server.db.knows_skill(self.account_id, passive["id"]):
                        continue
                    # Mec Protocols level from real use of their own authored branch,
                    # not from unrelated Mec actions. Other passive/inherent skills
                    # preserve the existing class-wide passive XP behavior.
                    protocol_specials=MEC_PROTOCOL_SKILLS_V11155.get(passive["id"])
                    if protocol_specials is not None:
                        if str(skill.get("mec_special","")) not in set(protocol_specials):
                            continue
                    passive_level = max(1, int(self.skill_progress_data(passive).get('level', 1)))
                    passive_paid = banked_experience_v2011(
                        self.server.db, self.account_id, passive_gain,
                        'skill', passive_level, source_key=passive['id'])
                    self.server.db.add_skill_xp(self.account_id, passive["id"], passive_paid)
            return result

    def skill_scale_value(self, scale):
            # v0.34.6: respektuj autorskie źródło mocy konkretnego skilla.
            # Łowca/Łotrzyk oraz zręcznościowe techniki Mnicha/Meca/Inżyniera
            # muszą naprawdę liczyć Zręczność zamiast wpadać w fallback Siły.
            scale = str(scale or "strength").lower()
            if scale == "intelligence":
                return self.effective_intelligence()
            if scale == "dexterity":
                return self.effective_dexterity()
            return self.effective_strength()

    def engagement_block_message(self, mob):
            name = MOB_TEMPLATES[mob.template_id]["name"]
            if self.server.party_key_for_account(self.account_id) is None:
                return f"{name} walczy już z innym graczem."
            return f"{name} walczy już z graczem spoza twojej drużyny."

    async def skill_combat_target(self, query):
            if str(query or "").strip() and await self.reject_player_attack(query):
                return None
            self.server.world.refresh()
            mob = None
            if self.combat_mob_key:
                mob = self.server.world.mobs.get(self.combat_mob_key)
                if not mob or not mob.alive or mob.room_id != self.character.room_id:
                    self.combat_mob_key = None
                    mob = None

            if mob is None:
                if not query.strip():
                    party_targets = self.server.party_engaged_mobs(
                        self, self.character.room_id
                    )
                    if len(party_targets) == 1:
                        mob = party_targets[0]
                    elif len(party_targets) > 1:
                        await self.send(
                            "Drużyna walczy z kilkoma przeciwnikami. Podaj nazwę celu: "
                            + ", ".join(
                                MOB_TEMPLATES[target.template_id]["name"]
                                for target in party_targets
                            )
                            + "."
                        )
                        return None
                    else:
                        await self.send("Ta umiejętność wymaga celu. Podaj nazwę przeciwnika.")
                        return None
                if mob is None:
                    if await self.reject_player_attack(query):
                        return None
                    if await self.reject_friendly_npc_attack(query):
                        return None
                    mob = self.server.world.find_mob(self.character.room_id, query)
                    if not mob:
                        await self.send("Nie widzę tutaj takiego przeciwnika.")
                        return None
                if not self.server.engagement_allowed(self, mob):
                    await self.send(self.engagement_block_message(mob))
                    return None
                was_unengaged = not mob.engaged_by
                protector = await self.server.apply_party_protection(self, mob)
                if was_unengaged:
                    if mob.engaged_at <= 0:
                        mob.engaged_at = time.monotonic()
                    if not mob.engaged_by:
                        mob.engaged_by = self.character.name
                    mob.combat_turn = 0
                    mob.player_hits = 0
                    mob.boss_opening_summoned_v1301 = False
                    mob.boss_last_summon_turn_v1281 = -1
                # Skill openers can kill a boss before its first normal turn;
                # the opening guardian must join before damage is applied.
                await self.boss_summon_wave_v1301(mob, opening=True)
                self.combat_mob_key = mob.key
                await self.server.broadcast_room(
                    self.character.room_id,
                    f"{self.character.name} rozpoczyna walkę umiejętnością klasową.",
                    exclude=self,
                )
                await self.send(
                    "Rozpoczyna się walka w czasie rzeczywistym. Cel został ustawiony; ataki i auto kolejka działają automatycznie."
                )
            return mob

    async def apply_boss_defense(self, mob, damage):
            if not mob or not mob.alive:
                return max(0, int(damage))

            template = MOB_TEMPLATES[mob.template_id]
            mechanic = template.get("boss_mechanic")
            damage = max(0, int(damage))

            # Tiger Rampage lowers both physical and magical defense. Mobs do not
            # expose separate mutable defense values, so Soulbound represents the
            # dual defense loss as increased incoming damage while the break lasts.
            if (
                damage>0
                and int(
                    getattr(mob,"v11196_tiger_defense_break_rounds",0) or 0
                )>0
            ):
                damage=max(
                    1,int(round(
                        damage
                        * max(
                            1.0,
                            float(
                                getattr(
                                    mob,
                                    "v11196_tiger_defense_break_damage_multiplier",
                                    1.15,
                                )
                                or 1.15
                            ),
                        )
                    ))
                )

            # Real 10-second monster ally guard: shared with normal hits and skills.
            from systems.monster_ai import monster_ai_guard_damage_v1160
            damage = monster_ai_guard_damage_v1160(mob, damage)
            elite_affix = template.get("elite_affix")
            if elite_affix == "armored" and damage > 0:
                reduced = max(
                    1,
                    int(round(damage * 0.70)),
                )
                await self.send_combat(
                    f"Affix Opancerzony redukuje obrażenia "
                    f"z {damage} do {reduced}."
                )
                damage = reduced

            if not mechanic:
                return damage

            mob.player_hits += 1

            if mechanic == "grave_shield" and mob.player_hits % 3 == 0:
                reduced = max(1, damage // 2) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} aktywuje Tarczę Grobowca. "
                    f"Twoje obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "ethereal_evade" and random.random() < 0.25:
                await self.send_combat(
                    f"{template['name']} rozpływa się w eterze i całkowicie unika trafienia."
                )
                return 0

            if mechanic == "hundred_lord" and mob.player_hits % 4 == 0:
                reduced = max(1, int(round(damage * 0.60))) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} tworzy Pieczęć Stu Pięter. "
                    f"Obrażenia zostają zredukowane z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "iron_bones" and mob.player_hits % 3 == 0:
                reduced = max(1, int(round(damage * 0.55))) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} wzmacnia Żelazne Kości. "
                    f"Obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "phantom_emperor" and random.random() < 0.30:
                await self.send_combat(
                    f"{template['name']} wykonuje Widmowy Unik i znika przed trafieniem."
                )
                return 0

            if mechanic == "final_guardian" and mob.player_hits % 4 == 0:
                reduced = max(1, damage // 2) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} aktywuje Straż Końca. "
                    f"Obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "two_hundred_lord" and mob.player_hits % 5 == 0:
                reduced = max(1, damage // 2) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} aktywuje Barierę Końca. "
                    f"Obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "stellar_barrier" and mob.player_hits % 3 == 0:
                reduced = max(1, damage // 2) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} aktywuje Gwiezdną Barierę. "
                    f"Obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "comet_evade" and random.random() < 0.25:
                await self.send_combat(
                    f"{template['name']} wykonuje Unik Komety i znika przed trafieniem."
                )
                return 0

            if mechanic == "firmament_guard" and mob.player_hits % 4 == 0:
                reduced = max(1, damage // 2) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} aktywuje Straż Firmamentu. "
                    f"Obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "astral_sovereign" and mob.player_hits % 5 == 0:
                reduced = max(1, damage // 2) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} aktywuje Barierę Suwerena. "
                    f"Obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            if mechanic == "crystal_lord" and mob.player_hits % 4 == 0:
                reduced = max(1, damage // 2) if damage > 0 else 0
                await self.send_combat(
                    f"{template['name']} aktywuje Kryształową Barierę. "
                    f"Obrażenia spadają z {damage} do {reduced}."
                )
                return reduced

            return damage

    async def boss_phase_multiplier(self, mob, template):
            is_boss = bool(
                template.get("world_boss")
                or template.get("crypt_boss")
                or template.get("astral_boss")
                or template.get("mythic_crypt_boss")
                or template.get("mythic_astral_boss")
                or template.get("boss_mechanic")
            )
            if not is_boss:
                return 1.0

            max_hp_for_phase = (
                max(1, int(getattr(mob, "adaptive_max_hp_v11330", 0) or template.get("max_hp", 1)))
                if template.get("ancient_avatar_v1330")
                else max(1, int(template.get("max_hp", 1)))
            )
            ratio = mob.hp / max_hp_for_phase
            if ratio <= 0.25:
                stage, mult = 3, 1.60
            elif ratio <= 0.50:
                stage, mult = 2, 1.35
            elif ratio <= 0.75:
                stage, mult = 1, 1.15
            else:
                stage, mult = 0, 1.0

            if template.get("ancient_avatar_v1330"):
                # Guardian role progression uses this encounter-local phase field.
                mob.v1230_boss_phase = stage
            if stage > int(getattr(mob, "phase_stage", 0)):
                mob.phase_stage = stage
                await self.send(
                    f"FAZA {stage + 1}. {template['name']} staje się groźniejszy. "
                    f"Siła kontrataków: +{int(round((mult - 1.0) * 100))} procent."
                )
            return mult

    async def boss_attack_profile(self, mob, template):
            from systems.authored_threat_v11714 import periodic_heal_amount, is_fixed_encounter
            mob.combat_turn += 1
            turn = mob.combat_turn
            mechanic = template.get("boss_mechanic")
            profile = {
                "damage_type": template.get("damage_type", "physical"),
                "damage_multiplier": 1.0,
                "defense_factor": 1.0,
                "drain_pct": 0.0,
            }

            profile["damage_multiplier"] *= await self.boss_phase_multiplier(
                mob, template
            )

            if mechanic == "bone_crush" and turn % 3 == 0:
                profile["damage_multiplier"] = 1.60
                await self.send(f"{template['name']} używa Kościanego Miażdżenia.")

            elif mechanic == "blood_drain" and turn % 3 == 0:
                profile["damage_multiplier"] = 1.25
                profile["drain_pct"] = 0.50
                await self.send(f"{template['name']} używa Krwawego Drenażu.")

            elif mechanic == "ash_curse" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.25
                profile["defense_factor"] = 0.50
                await self.send(
                    f"{template['name']} rzuca Klątwę Popiołu. "
                    "Połowa twojej obrony magicznej zostaje pominięta."
                )

            elif mechanic == "catacomb_echo" and turn % 4 == 0:
                profile["damage_multiplier"] = 1.70
                await self.send(
                    f"{template['name']} wyzwala Echo Katakumb. "
                    "To jedna, ale wyjątkowo silna odpowiedź bossa."
                )

            elif mechanic == "spectral_shift":
                profile["damage_type"] = "magic" if turn % 2 else "physical"
                await self.send(
                    f"{template['name']} zmienia widmową fazę. "
                    f"Ten kontratak jest "
                    f"{'magiczny' if profile['damage_type'] == 'magic' else 'fizyczny'}."
                )

            elif mechanic == "necro_regen" and turn % 4 == 0:
                heal = periodic_heal_amount(template, 7)
                before = mob.hp
                mob.hp = min(template["max_hp"], mob.hp + heal)
                actual = mob.hp - before
                if actual > 0:
                    await self.send(
                        f"{template['name']} używa Nekroregeneracji "
                        f"i odzyskuje {actual} HP. "
                        f"Boss: {mob.hp} z {template['max_hp']} HP."
                    )

            elif mechanic == "bone_rage":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] = 1.50
                    await self.send(
                        f"{template['name']} walczy w Furii Króla Kości."
                    )

            elif mechanic == "hundred_lord":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] *= 1.25
                if turn % 3 == 0:
                    profile["damage_type"] = "magic"
                    profile["damage_multiplier"] *= 1.50
                    profile["defense_factor"] = 0.75
                    await self.send(
                        f"{template['name']} używa Załamania Duszy."
                    )
                elif mob.hp <= template["max_hp"] // 2:
                    await self.send(
                        f"{template['name']} walczy w drugiej fazie."
                    )

            elif mechanic == "soul_breaker" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.45
                profile["defense_factor"] = 0.75
                await self.send(
                    f"{template['name']} używa Rozdarcia Duszy."
                )

            elif mechanic == "abyss_queen" and turn % 4 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.35
                profile["drain_pct"] = 0.40
                await self.send(
                    f"{template['name']} używa Drenażu Otchłani."
                )

            elif mechanic == "iron_bones" and turn % 3 == 0:
                profile["damage_type"] = "physical"
                profile["damage_multiplier"] = 1.60
                await self.send(
                    f"{template['name']} wykonuje Uderzenie Żelaznych Kości."
                )

            elif mechanic == "black_flame" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.55
                profile["defense_factor"] = 0.50
                await self.send(
                    f"{template['name']} uwalnia Czarny Płomień."
                )

            elif mechanic == "endless_echo" and turn % 4 == 0:
                profile["damage_multiplier"] = 1.85
                await self.send(
                    f"{template['name']} wyzwala Bezdenne Echo."
                )

            elif mechanic == "astral_reaper":
                profile["damage_type"] = "magic" if turn % 2 else "physical"
                if turn % 5 == 0:
                    profile["damage_multiplier"] = 1.60
                    await self.send(
                        f"{template['name']} wykonuje Astralne Żniwo."
                    )
                else:
                    await self.send(
                        f"{template['name']} zmienia astralną fazę. "
                        f"Kontratak jest "
                        f"{'magiczny' if profile['damage_type'] == 'magic' else 'fizyczny'}."
                    )

            elif mechanic == "void_regen":
                if turn % 4 == 0:
                    heal = periodic_heal_amount(template, 8)
                    before = mob.hp
                    mob.hp = min(template["max_hp"], mob.hp + heal)
                    actual = mob.hp - before
                    if actual > 0:
                        await self.send(
                            f"{template['name']} regeneruje {actual} HP energią Pustki. "
                            f"Boss: {mob.hp} z {template['max_hp']} HP."
                        )
                if turn % 3 == 0:
                    profile["damage_type"] = "magic"
                    profile["damage_multiplier"] = 1.30

            elif mechanic == "phantom_emperor" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.60
                profile["defense_factor"] = 0.75
                await self.send(
                    f"{template['name']} używa Cesarskiego Widma."
                )

            elif mechanic == "final_guardian":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] = 1.60
                    await self.send(
                        f"{template['name']} wchodzi w Ostatnią Straż."
                    )

            elif mechanic == "two_hundred_lord":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] *= 1.35
                if turn % 3 == 0:
                    profile["damage_type"] = "magic"
                    profile["damage_multiplier"] *= 1.65
                    profile["defense_factor"] = 0.60
                    await self.send(
                        f"{template['name']} używa Załamania Wieczności."
                    )
                elif mob.hp <= template["max_hp"] // 2:
                    await self.send(
                        f"{template['name']} walczy w finałowej fazie Dwustu Pięter."
                    )

            elif mechanic == "astral_shift":
                profile["damage_type"] = (
                    "magic" if turn % 2 else "physical"
                )
                await self.send(
                    f"{template['name']} zmienia Astralną Fazę. "
                    f"Kontratak jest "
                    f"{'magiczny' if profile['damage_type'] == 'magic' else 'fizyczny'}."
                )

            elif mechanic == "stellar_barrier" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.35
                await self.send(
                    f"{template['name']} wystrzeliwuje Gwiezdną Lancę."
                )

            elif mechanic == "nebula_drain" and turn % 4 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.40
                profile["drain_pct"] = 0.45
                await self.send(
                    f"{template['name']} używa Drenażu Nebuli."
                )

            elif mechanic == "comet_evade" and turn % 3 == 0:
                profile["damage_multiplier"] = 1.55
                await self.send(
                    f"{template['name']} uderza Szarżą Komety."
                )

            elif mechanic == "starfire" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.55
                profile["defense_factor"] = 0.50
                await self.send(
                    f"{template['name']} wyzwala Gwiezdny Ogień."
                )

            elif mechanic == "orbital_echo" and turn % 4 == 0:
                profile["damage_multiplier"] = 1.85
                await self.send(
                    f"{template['name']} wyzwala Echo Orbitalne."
                )

            elif mechanic == "constellation_burst" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.65
                profile["defense_factor"] = 0.70
                await self.send(
                    f"{template['name']} wyzwala Rozbłysk Konstelacji."
                )

            elif mechanic == "astral_regen":
                if turn % 4 == 0:
                    heal = periodic_heal_amount(template, 8)
                    before = mob.hp
                    mob.hp = min(
                        template["max_hp"],
                        mob.hp + heal,
                    )
                    actual = mob.hp - before
                    if actual > 0:
                        await self.send(
                            f"{template['name']} regeneruje {actual} HP "
                            "energią Astralu."
                        )
                if turn % 3 == 0:
                    profile["damage_type"] = "magic"
                    profile["damage_multiplier"] = 1.35

            elif mechanic == "stellar_storm" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.70
                profile["defense_factor"] = 0.70
                await self.send(
                    f"{template['name']} przywołuje Gwiezdną Burzę."
                )

            elif mechanic == "firmament_guard":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] = 1.60
                    await self.send(
                        f"{template['name']} przechodzi w Ostatnią Straż Firmamentu."
                    )

            elif mechanic == "astral_sovereign":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] *= 1.35
                if turn % 3 == 0:
                    profile["damage_type"] = "magic"
                    profile["damage_multiplier"] *= 1.70
                    profile["defense_factor"] = 0.60
                    await self.send(
                        f"{template['name']} używa Astralnego Załamania."
                    )
                elif mob.hp <= template["max_hp"] // 2:
                    await self.send(
                        f"{template['name']} wchodzi w fazę Suwerena."
                    )

            elif mechanic == "goblin_king" and turn % 3 == 0:
                profile["damage_multiplier"] = 1.50
                await self.send(
                    f"{template['name']} wykonuje Królewską Szarżę."
                )

            elif mechanic == "shadow_alpha":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] = 1.40
                    await self.send(
                        f"{template['name']} wpada w Szał Cienia."
                    )

            elif mechanic == "ruin_warden" and turn % 4 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.35
                profile["defense_factor"] = 0.75
                await self.send(
                    f"{template['name']} uwalnia Runiczny Wybuch."
                )

            elif mechanic == "crystal_lord" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] = 1.45
                await self.send(
                    f"{template['name']} wyzwala Kryształowy Promień."
                )

            elif mechanic == "bandit_combo" and turn % 3 == 0:
                profile["damage_multiplier"] = 1.40
                await self.send(
                    f"{template['name']} wykonuje Brutalną Kombinację."
                )

            elif mechanic == "giant_crush" and turn % 3 == 0:
                profile["damage_multiplier"] *= 1.60
                await self.send(
                    f"{template['name']} wykonuje Miażdżenie Giganta."
                )

            elif mechanic == "cyclops_beam" and turn % 3 == 0:
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] *= 1.55
                profile["defense_factor"] = min(
                    profile["defense_factor"], 0.70
                )
                await self.send(
                    f"{template['name']} wyzwala Promień Cyklopa."
                )

            elif mechanic == "boulder_storm" and turn % 4 == 0:
                profile["damage_multiplier"] *= 1.85
                await self.send(
                    f"{template['name']} wywołuje Burzę Głazów."
                )

            elif mechanic == "giant_thunder":
                if turn % 2:
                    profile["damage_type"] = "magic"
                if turn % 3 == 0:
                    profile["damage_multiplier"] *= 1.65
                    await self.send(
                        f"{template['name']} przywołuje Grom Gigantów."
                    )

            elif mechanic == "giant_king":
                if mob.hp <= template["max_hp"] // 2:
                    profile["damage_multiplier"] *= 1.40
                if turn % 3 == 0:
                    profile["damage_multiplier"] *= 1.70
                    await self.send(
                        f"{template['name']} używa Królewskiego Trzęsienia."
                    )

            elite_affix = template.get("elite_affix")
            if elite_affix == "vampiric":
                profile["drain_pct"] = max(
                    profile["drain_pct"], 0.25 if is_fixed_encounter(template) else 0.35
                )
            elif elite_affix == "regenerating":
                if turn % 3 == 0:
                    heal = periodic_heal_amount(template, 4)
                    before = mob.hp
                    mob.hp = min(
                        template["max_hp"],
                        mob.hp + heal,
                    )
                    actual = mob.hp - before
                    if actual > 0:
                        await self.send(
                            f"Affix Regenerujący odnawia "
                            f"{actual} HP przeciwnika."
                        )
            elif elite_affix == "ice":
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] *= 1.15
            elif elite_affix == "fire":
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] *= 1.25
            elif elite_affix == "astral":
                profile["damage_type"] = (
                    "magic" if turn % 2 else "physical"
                )
                profile["damage_multiplier"] *= 1.30
                profile["defense_factor"] = min(
                    profile["defense_factor"], 0.75
                )
            elif elite_affix == "furious":
                profile["damage_multiplier"] *= 1.40
            elif elite_affix == "storm":
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] *= 1.30
                profile["defense_factor"] = min(profile["defense_factor"], 0.88)
            elif elite_affix == "toxic":
                profile["damage_multiplier"] *= 1.15
                profile["defense_factor"] = min(profile["defense_factor"], 0.65)
            elif elite_affix == "cursed":
                profile["damage_type"] = "magic"
                profile["damage_multiplier"] *= 1.20
                profile["defense_factor"] = min(
                    profile["defense_factor"], 0.82
                )

            # Authored ancient avatars exchange elemental techniques each phase.
            # Their real guardians are spawned by the existing boss wave system.
            if template.get('ancient_avatar_v1330'):
                max_hp=max(1,int(getattr(mob,'adaptive_max_hp_v11330',0) or template.get('max_hp',1)))
                ratio=max(0.0,float(mob.hp)/max_hp)
                phase=3 if ratio<=.25 else 2 if ratio<=.50 else 1 if ratio<=.75 else 0
                ancient=ancient_attack(mob.template_id,turn,phase)
                if ancient:
                    profile['damage_type']=ancient['damage_type']
                    profile['damage_multiplier']*=ancient['damage_multiplier']
                    profile['defense_factor']=min(profile['defense_factor'],ancient['defense_factor'])
                    profile['drain_pct']=max(profile['drain_pct'],ancient['drain_pct'])
                    if ancient['special']:
                        await self.send(f"{template['name']} używa {ancient['special']}! Żywioł: {ancient['element']}. Faza {phase+1}/4.")
                # Ally support is scoped to the shared arena: no remote healing,
                # no support from dead bosses, no effect on independent UOSS.
                allies = council_allies(self.server.world.room_mobs(mob.room_id), mob.room_id, mob)
                if allies and turn % 4 == 0:
                    partner = min(allies, key=lambda m: m.hp / max(1, int(getattr(m,'adaptive_max_hp_v11330',0) or MOB_TEMPLATES[m.template_id]['max_hp'])))
                    partner_max = max(1,int(getattr(partner,'adaptive_max_hp_v11330',0) or MOB_TEMPLATES[partner.template_id]['max_hp']))
                    amount = max(1,int(partner_max * .03))
                    healed = max(0,min(amount, partner_max - partner.hp))
                    if healed:
                        partner.hp += healed
                        await self.send(f"RADA STAROŻYTNYCH: {template['name']} uzdrawia {MOB_TEMPLATES[partner.template_id]['name']} za {healed} HP.")
                if allies and turn % 5 == 0:
                    profile['damage_multiplier'] *= 1.12
                    await self.send(f"RADA STAROŻYTNYCH: {template['name']} wykonuje wspólny atak z sojusznikiem!")
            return profile

    async def mec_intercept_incoming_attack_v11196(self, mob):
            """Interrupt one incoming enemy attack when Intercept System is selected."""
            if not mob or not mob.alive:
                return False
            if not self.job_ability_selected(
                "counter","v0319_mec_intercept_system"
            ):
                return False
            _intercept=self.skill_by_id("v0319_mec_intercept_system")
            if not (
                _intercept
                and self.server.db.knows_skill(
                    self.account_id,_intercept["id"]
                )
            ):
                return False

            _stat_values={
                "strength":max(1,int(self.effective_strength())),
                "dexterity":max(1,int(self.effective_dexterity())),
                "intelligence":max(1,int(self.effective_intelligence())),
                "willpower":max(1,int(self.effective_willpower())),
            }
            _stat_name,_stat_value=max(
                _stat_values.items(),
                key=lambda item:(item[1],item[0]),
            )
            _counter_skill=dict(_intercept)
            _counter_skill["scale"]=_stat_name
            _counter_level=max(
                1,min(
                    SKILL_MAX_LEVEL,
                    int(
                        self.server.db.skill_progress(
                            self.account_id,_intercept["id"]
                        )["level"]
                    ),
                )
            )
            _counter_type=(
                "magic"
                if _stat_name in ("intelligence","willpower")
                else "physical"
            )
            # UOSS Base AP 1000 is a learning cost, not counter damage.
            # Intercept power comes from the selected effective offensive stat,
            # EQ/Soul Power and Skill Level through the shared combat core.
            _counter_core=self.offensive_skill_core_power_v11185(
                _counter_skill,
                0,
            )
            _counter_mult=(
                skill_power_multiplier(_counter_level)
                * self.offensive_skill_damage_multiplier_v11186(
                    _counter_skill,_counter_type
                )
            )
            counter=max(1,int(round(_counter_core*_counter_mult)))
            counter=await self.apply_boss_defense(mob,counter)
            counter=self.v0210_adjust_player_damage(counter)
            counter=min(max(0,int(mob.hp)),max(0,int(counter)))
            mob.hp-=counter
            self._recap52_dealt=(
                int(getattr(self,"_recap52_dealt",0) or 0)+counter
            )
            _stat_labels={
                "strength":"Siła",
                "dexterity":"Zręczność",
                "intelligence":"Inteligencja",
                "willpower":"Siła Woli",
            }
            template=MOB_TEMPLATES[mob.template_id]
            await self.send_combat(
                f"Intercept System przerywa atak {template['name']} i "
                f"kontruje laserami za {counter}. Najwyższy stat: "
                f"{_stat_labels[_stat_name]} {_stat_value}. "
                f"Skill Level {_counter_level}.",
                "normal",
            )
            await self.grant_skill_use_xp(_intercept)
            if mob.hp<=0:
                await self.mob_defeated(mob)
            return True

    async def enemy_counterattack(self, mob):
            if not mob or not mob.alive:
                return
            template = MOB_TEMPLATES[mob.template_id]
            profile = await self.boss_attack_profile(mob, template)
            _incoming_context_v11341 = dict(
                getattr(self, "_incoming_attack_context_v11341", {}) or {}
            )
            self._incoming_attack_context_v11341 = {}
            now=time.time()
            # Legacy seconds-based Feedback repair removed. Self-Repair recovery is
            # handled only by the exact source rule: full Feedback damage after 3 owner rounds.
            # v0.31.9: runtime status effects used by Mec/Engineer authored kits.
            periodic=0
            if now < float(getattr(mob,"v0319_poison_until",0.0) or 0.0):
                periodic += max(1,int(getattr(mob,"v0319_poison_power",1) or 1))
            if now < float(getattr(mob,"v0319_hp_leak_until",0.0) or 0.0):
                periodic += max(1,int(template.get("max_hp",1)*0.025))
            if periodic:
                mob.hp -= periodic
                await self.send_combat(f"Efekty technologiczne zadają {periodic} obrażeń {template['name']}. HP {max(0,mob.hp)}.","normal")
                if mob.hp <= 0:
                    await self.mob_defeated(mob); return
            if now < float(getattr(mob,"v0319_sleep_until",0.0) or 0.0):
                mob.v0319_sleep_until=0.0
                await self.send_combat(f"{template['name']} śpi i traci turę.","normal"); return
            if now < float(getattr(mob,"v0319_disabled_until",0.0) or 0.0):
                await self.send_combat(f"{template['name']} jest wyłączony przez Jammer i traci turę.","normal"); return
            if now < float(getattr(mob,"v0319_slow_until",0.0) or 0.0) and getattr(mob,"combat_turn",0)%2==0:
                await self.send_combat(f"{template['name']} jest spowolniony i traci turę.","full"); return
            if now < float(getattr(mob,"v0319_blind_until",0.0) or 0.0) and random.random()<0.35:
                await self.send_combat(f"{template['name']} pudłuje przez Blind.","normal"); return

            # Fallback for any direct counterattack call outside the
            # normal realtime loop. The realtime loop intercepts earlier so sourced
            # special enemy attacks are cancelled as a whole action as well.
            if await self.mec_intercept_incoming_attack_v11196(mob):
                return

            if self.skill_evade:
                self.skill_evade = False
                await self.send_combat(
                    f"{template['name']} atakuje, ale aktywna umiejętność gwarantuje unik.",
                    "normal",
                )
                return

            if random.random() < self.dodge_chance():
                await self.send_combat(
                    f"{template['name']} atakuje, ale unikasz ciosu dzięki szybkości.",
                    "normal",
                )
                return

            damage_type = profile["damage_type"]
            if damage_type == "magic":
                full_reduction = self.magic_defense()
                defense_name = "obrona magiczna"
            else:
                full_reduction = self.defense()
                defense_name = "obrona fizyczna"

            raw_damage = max(1, int(round(
                template["damage"] * profile["damage_multiplier"] * self.v0210_enemy_damage_multiplier()
            )))
            requested_reduction = max(
                0,
                int(round(full_reduction * profile["defense_factor"]))
            )
            # Płaska obrona nie może sama wyzerować trafienia. Zwykłe moby mogą
            # stracić do 75% bazowego ciosu, bossowie do 60%; późniejsze guardy,
            # pasywy rasowe i klasowe nadal działają niezależnie.
            defense_cap_ratio = 0.60 if v0863_is_boss_template(template) else 0.75
            defense_cap = max(0, int(math.floor(raw_damage * defense_cap_ratio)))
            reduction = min(requested_reduction, defense_cap)
            incoming = max(
                1,
                raw_damage + random.randint(-2, 2) - reduction
            )

            if self.skill_guard > 0:
                guard = self.skill_guard
                self.skill_guard = 0
                before = incoming
                incoming = max(1, incoming - guard)
                self._recap32_guard_saved=int(getattr(self,"_recap32_guard_saved",0))+max(0,before-incoming)
                await self.send_combat(
                    f"Aktywna osłona redukuje trafienie dodatkowo o "
                    f"{before - incoming} obrażeń.",
                    "full",
                )

            if damage_type == "physical":
                physical_race_percent = (
                    self.character.racial_physical_damage_reduction_percent()
                )
                if physical_race_percent > 0:
                    before_physical_race = incoming
                    incoming = max(
                        1,
                        int(round(
                            incoming
                            * (1.0 - physical_race_percent / 100.0)
                        ))
                    )
                    prevented = max(
                        0, before_physical_race - incoming
                    )
                    if prevented > 0:
                        await self.send_combat(
                            f"Rasowa odporność Trolla redukuje obrażenia "
                            f"fizyczne o {physical_race_percent} procent, "
                            f"czyli o {prevented} obrażeń.",
                            "full",
                        )

            incoming, racial_prevented = (
                self.character.apply_racial_damage_reduction(incoming)
            )
            if racial_prevented > 0:
                await self.send_combat(
                    f"Pasyw rasy {self.character.race} redukuje trafienie o "
                    f"{self.character.racial_damage_reduction_percent()} procent, "
                    f"czyli o {racial_prevented} obrażeń.",
                    "full",
                )

            incoming, class_prevented = (
                self.character.apply_class_damage_reduction(incoming)
            )
            if class_prevented > 0:
                await self.send_combat(
                    f"Pasyw klasy {self.character.class_name} redukuje trafienie o "
                    f"{self.character.class_damage_reduction_percent()} procent, "
                    f"czyli o {class_prevented} obrażeń.",
                    "full",
                )

            # Raid v106 (staging): 1–6 rzeczywistych graczy. Jedno AoE bossa
            # trafia kazdego czlonka druzyny, dlatego pojedynczy cios podlega
            # kontrolowanemu budzetowi max HP. Tylko dobrze wyszkolone postaci:
            # slabsze nadal odczuwaja historyczna presje poziomu.
            from systems.v106_raid_six_survival import cap_raid_incoming_v106
            incoming = cap_raid_incoming_v106(self, mob, template, incoming)

            # V-MAX package effects are source-backed statuses. Do not apply
            # invented Protect/Shell percentages or Regen amounts here.
            self._last_death_cause_v11341 = {
                "killer": str(template.get("name") or mob.template_id),
                "template_id": str(mob.template_id),
                "mob_key": str(getattr(mob, "key", "") or ""),
                "ability": str(_incoming_context_v11341.get("ability") or ""),
                "element": str(_incoming_context_v11341.get("element") or ""),
                "damage_type": str(damage_type or ""),
                "damage": int(incoming),
            }
            hp_lost = min(max(0, int(self.current_hp)), max(0, int(incoming)))
            self.current_hp -= incoming
            self._monster_magic_last_hit_v1151 = True
            self._recap52_taken=int(getattr(self,"_recap52_taken",0))+max(0,int(incoming))
            if time.time() < float(getattr(mob,"v0319_air_anchor_until",0.0) or 0.0) and mob.alive:
                anchor=max(1,int(getattr(mob,"v0319_air_anchor_power",1) or 1))
                mob.hp-=anchor
                await self.send_combat(f"Air Anchor odpowiada na atak: {template['name']} otrzymuje {anchor} obrażeń.","normal")
                if mob.hp<=0:
                    await self.mob_defeated(mob); return
            await self.send_combat(
                f"{template['name']} atakuje. Typ obrażeń: "
                f"{'magiczne' if damage_type == 'magic' else 'fizyczne'}. "
                f"{defense_name.capitalize()} zatrzymuje {reduction} obrażeń. "
                f"Otrzymujesz {incoming}. "
                f"Twoje życie: {max(0, self.current_hp)} z {self.max_hp()}.",
                "normal",
            )
            await self.server.party_combat_broadcast(
                self,
                f"{template['name']} trafia {self.character.name} za {incoming}. "
                f"HP {max(0, self.current_hp)} z {self.max_hp()}.",
                detail="normal",
            )
            await self.combat_hp_warning()

            drain_pct = float(profile.get("drain_pct", 0.0))
            if drain_pct > 0 and mob.alive:
                from systems.authored_threat_v11714 import is_fixed_encounter, fixed_lifesteal_amount
                if is_fixed_encounter(template):
                    heal = fixed_lifesteal_amount(template, hp_lost, drain_pct)
                else:
                    heal = max(1, int(round(incoming * drain_pct)))
                before = mob.hp
                mob.hp = min(template["max_hp"], mob.hp + heal)
                actual = mob.hp - before
                if actual > 0:
                    await self.send_combat(
                        f"{template['name']} wysysa życie i odzyskuje "
                        f"{actual} HP. Boss: {mob.hp} z "
                        f"{template['max_hp']} HP.",
                        "normal",
                    )

            if self.current_hp <= 0:
                await self.die(template["name"])
                return
            await self.server.auto_priest_party_heal(self)
            await self.maybe_auto_wimpy()

    def natural_learn_skill_from_input(
            self,
            raw,
            class_skills,
        ):
            normalized = self.normalize_description_query(raw)
            if not normalized:
                return None

            words = normalized.split()
            intent = words[0]
            spec = NATURAL_SKILL_INTENTS.get(intent)
            if not spec:
                return None

            candidates = []
            learned = self.server.db.learned_skill_ids(
                self.account_id
            )

            for skill in class_skills:
                if not self.skill_mastery_unlocked(skill):
                    continue

                kinds = spec.get("kinds")
                if kinds and skill.get("kind") not in kinds:
                    continue

                wanted_tags = spec.get("tags")
                if wanted_tags:
                    tokens = self.skill_natural_tokens(skill)
                    if not tokens.intersection(wanted_tags):
                        continue

                # Najpierw preferuj najwyżej odblokowany skill,
                # którego gracz jeszcze nie zna.
                unknown_bonus = (
                    1 if skill["id"] not in learned else 0
                )
                score = (
                    unknown_bonus,
                    int(skill["unlock"]),
                )
                candidates.append((score, skill))

            if not candidates:
                return None

            candidates.sort(
                key=lambda entry: entry[0],
                reverse=True,
            )
            best_score = candidates[0][0]
            best = [
                skill
                for score, skill in candidates
                if score == best_score
            ]

            # W obrębie jednego nauczyciela klasy remis powinien być
            # bardzo rzadki. Nie zgadujemy przy identycznym wyniku.
            if len(best) != 1:
                return None

            return best[0]

    async def learn_class_skill(self, raw):
            if self.combat_mob_key:
                await self.send("Nie możesz uczyć się umiejętności podczas walki.")
                return

            teacher_id, teacher = self.teacher_here_for_active_class()
            if not teacher:
                await self.send(
                    "Musisz być przy nauczycielu jednej ze swoich aktywnych klas. "
                    "Wpisz teachers, aby sprawdzić lokacje."
                )
                return

            class_name = teacher["teacher_class"]
            mastery = self.class_mastery_level(class_name)
            # `learn` displays only presently unlocked, unknown skills; the
            # historical full catalogue indexes stay stable for `learn <nr>`.
            class_skills = list(CLASS_SKILLS.get(class_name, []))
            value = str(raw or "").strip()
            if not value:
                # Only unlocked, not-yet-learned skills appear in the concise
                # `learn` list. `talk` still shows the complete teacher catalogue.
                await self.teacher_lesson(teacher, only_available=True)
                return
            normalized = self.normalize_description_query(value)
            if normalized.startswith("sie ") or normalized.startswith("się "):
                split = value.split(maxsplit=1)
                value = split[1] if len(split) > 1 else ""

            skill = None
            if value.strip().isdigit():
                number = int(value.strip())
                if 1 <= number <= len(class_skills):
                    skill = class_skills[number - 1]
            else:
                wanted = self.normalize_description_query(value)
                for candidate in class_skills:
                    names = [
                        candidate["name"], candidate["id"]
                    ] + candidate.get("aliases", [])
                    if any(
                        wanted == self.normalize_description_query(name)
                        for name in names
                    ):
                        skill = candidate
                        break

                # Naturalna nauka: naucz leczenie, naucz tarcza,
                # naucz ogien, naucz ciecie, naucz pocisk itd.
                if not skill:
                    skill = self.natural_learn_skill_from_input(
                        value,
                        [candidate for candidate in class_skills
                         if mastery >= int(candidate.get("unlock", 1) or 1)],
                    )

            if not skill:
                await self.send(
                    f"Nie rozpoznaję umiejętności klasy {class_name}. "
                    f"Możesz użyć pełnej nazwy albo naturalnej kategorii, "
                    f"np. naucz leczenie, naucz tarcza, naucz ciecie, "
                    f"naucz pocisk lub naucz ogien. "
                    f"Wpisz talk {teacher['name']}."
                )
                return

            if self.server.db.knows_skill(self.account_id, skill["id"]):
                await self.send(f"Już znasz umiejętność {skill['name']}.")
                return

            mastery = self.class_mastery_level(class_name)
            if mastery < int(skill["unlock"]):
                await self.send(
                    f"{skill['name']} wymaga Biegłości klasy {skill['unlock']}, "
                    f"a masz {mastery}."
                )
                return

            training_cost = self.skill_training_cost_silver(skill)

            _training_discount = self.character.guild_training_discount(class_name)
            training_cost = max(1, int(round(training_cost * (1.0 - _training_discount))))

            cost_text = self.training_cost_text(training_cost)
            if not self.pay_training_cost(training_cost):
                await self.send(
                    f"Nauka {skill['name']} kosztuje {cost_text}. "
                    "Nie masz wystarczającej ilości pieniędzy."
                )
                return

            self.server.db.learn_skill(self.account_id, skill["id"])
            auto_role = self.auto_register_learned_skill_v3005(skill)
            await self.send(
                f"{teacher['name']} uczy cię umiejętności klasy "
                f"{class_name}: {skill['name']}. Cena: {cost_text}."
            )
            await self.send(
                f"Nauczono. {skill['name']} zaczyna na Skill Level 1."
            )
            if auto_role == "passive":
                await self.send("Ta umiejętność działa automatycznie lub nie wymaga kolejki.")
            else:
                await self.send(
                    f"Automatyczne używanie: {skill['name']} dodano do kolejki "
                    f"{self.skill_queue_type_label(auto_role)} bez limitu miejsc. "
                    "Podczas ataku zostanie użyty, kiedy będzie gotowy. "
                    "Możesz wyłączyć automatyczne skille komendą kolejka off."
                )




# v107 experimental Magitek effects. No effect on production v106.
import os as _v107_magitek_env
if _sb107_runtime_enabled():
    from systems.magitek.support import install_runic_adapter as _v107_install_magitek
    _v107_install_magitek(SessionSkillLearningMixin)
