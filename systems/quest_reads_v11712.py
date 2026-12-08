# -*- coding: utf-8 -*-
"""Catalogue-only crafting variants and cooperative quest report output."""
import asyncio
from time import perf_counter
from data import catalog_mutations as cm
from core.perf_diagnostics_v11320 import performance_phase

_index = None


def _bases(item):
    crafted, resource = item.get('crafted_base_id_v03054'), item.get('base_resource_id')
    if crafted and resource and str(crafted) != str(resource):
        return str(crafted), str(resource)
    if crafted or resource:
        return (str(crafted or resource),)
    return ()


def prepare_crafted_index(items):
    global _index
    stamp = cm.ITEMS_GENERATION_V11320
    old = _index
    if old is not None and old[0] is items and old[1] == stamp and old[2] == len(items):
        return old[3]
    keys = None
    if old is not None and old[0] is items and stamp > old[1]:
        count = stamp - old[1]
        if count <= len(cm.ITEM_MUTATIONS_V11691):
            records = list(cm.ITEM_MUTATIONS_V11691)[-count:]
            if all(e[0] == old[1]+i+1 and e[1] == id(items) for i,e in enumerate(records)):
                keys = set(e[2] for e in records)
                # Root additions/removals have exact length accounting, and
                # untracked changes in size force a full rebuild.
                roots = {e[2] for e in records if len(e[4]) == 1}
                if abs(len(items)-old[2]) > len(roots):
                    keys = None
    # Fail closed on an interrupted incremental update.
    _index = None
    with performance_phase('quest_craft_index'):
        if keys is None:
            groups, reverse = {}, {}
            for key, item in items.items():
                bases = _bases(item)
                if bases:
                    reverse[key] = bases
                    for base in bases:
                        groups.setdefault(base, set()).add(str(key))
        else:
            groups, reverse = old[3], old[4]
            for key in keys:
                for base in reverse.pop(key, ()):
                    groups[base].discard(str(key))
                    if not groups[base]:
                        del groups[base]
                if key in items:
                    bases = _bases(items[key])
                    if bases:
                        reverse[key] = bases
                        for base in bases:
                            groups.setdefault(base, set()).add(str(key))
        _index = (items, stamp, len(items), groups, reverse)
        return groups


def crafted_equivalents(actor, items, base_id):
    from systems.crafting_quality import parse_crafting_quality_variant_v0332
    base_id = str(base_id)
    ids = {base_id}
    ids.update(prepare_crafted_index(items).get(base_id, ()))
    # Keep the original fallback for persisted, unregistered quality variants.
    try:
        for row in actor.server.db.inventory(actor.account_id):
            item_id = str(row['item_id'])
            parsed = parse_crafting_quality_variant_v0332(item_id)
            if parsed and parsed.get('base_id') == base_id:
                ids.add(item_id)
    except Exception as exc:
        print(f'QUEST_CRAFT_QUALITY_SCAN_ERROR: {type(exc).__name__}: {exc}', flush=True)
    return tuple(sorted(ids))


def resource_equivalents(items, item_id):
    # Same canonical-base and missing-ID rules as v116.90, using the
    # shared catalogue-only variant index instead of rescanning all items.
    base = str(items.get(item_id, {}).get('base_resource_id') or item_id)
    result = {key for key in prepare_crafted_index(items).get(base, ())
              if str(items.get(key, {}).get('base_resource_id') or '') == base}
    if base in items and str(items[base].get('base_resource_id') or base) == base:
        result.add(base)
    return result or {item_id}


class QuestOutput:
    """Keep every original line/history entry; yield even if drain is immediate."""
    def __init__(self, actor):
        self.actor = actor
        self.lines = 0
        self.last = perf_counter()

    async def send(self, line):
        with performance_phase('quest_list_send'):
            await self.actor.send(line)
        self.lines += 1
        if self.lines >= 8 or perf_counter() - self.last >= 0.02:
            self.lines = 0
            await asyncio.sleep(0)
            self.last = perf_counter()


async def show_active_quests(self):
    from data.quests import QUESTS
    from systems.hotpaths_v11709 import stats_scope
    output = QuestOutput(self)
    rows = [
        row for row in self.server.db.quest_rows(self.account_id)
        if row["status"] == "active" and row["quest_id"] in QUESTS
    ]
    if not rows:
        self.quest_list_context = None
        await output.send("Nie masz aktywnych questów.")
        return
    self.quest_list_context = {
        "source": "active",
        "quest_ids": [row["quest_id"] for row in rows],
    }
    await output.send(f"AKTYWNE ZADANIA: {len(rows)}.")
    for number, row in enumerate(rows, 1):
        quest = QUESTS[row["quest_id"]]
        with performance_phase("quest_list_progress"), stats_scope(self):
            progress, ready = self.quest_progress_for_turnin(row["quest_id"])
            stock = self.quest_turnin_stock_status(row["quest_id"])
        state = "ZAKTUALIZOWANO — GOTOWE DO ODDANIA" if ready else "aktywne"
        stock_text = ""
        if stock is not None:
            have, stock_needed, label = stock
            missing = max(0, int(stock_needed) - int(have))
            stock_text = f" Do oddania {have} z {stock_needed}: {label}."
            if missing:
                stock_text += f" Brakuje {missing}."
        await output.send(
            f"{number}. {quest['name']}. {state}. "
            f"Postęp {progress} z {quest['needed']}.{stock_text} NPC: {quest['giver']}."
        )
    await output.send("Szczegóły: quest info <numer>.")


async def show_completed_quests(self):
    from data.quests import QUESTS
    from config.balance import QUEST_REPEAT_COOLDOWN_SECONDS
    output = QuestOutput(self)
    rows = [
        row for row in self.server.db.quest_rows(self.account_id)
        if int(row["completion_count"] or 0) > 0 and row["quest_id"] in QUESTS
    ]
    if not rows:
        self.quest_list_context = None
        await output.send("Nie masz jeszcze ukończonych questów.")
        return
    rows.sort(
        key=lambda row: (int(row["completed_at"] or 0), row["quest_id"]),
        reverse=True,
    )
    self.quest_list_context = {
        "source": "completed",
        "quest_ids": [row["quest_id"] for row in rows],
    }
    await output.send(f"UKOŃCZONE ZADANIA: {len(rows)}.")
    for number, row in enumerate(rows, 1):
        quest = QUESTS[row["quest_id"]]
        count = int(row["completion_count"] or 0)
        extra = ""
        if row["status"] == "active":
            extra = " Obecnie ponownie aktywny."
        elif quest.get("repeatable"):
            cooldown = int(
                quest.get("repeat_cooldown", QUEST_REPEAT_COOLDOWN_SECONDS)
            )
            remaining = self.server.db.repeat_quest_seconds_remaining(
                self.account_id, row["quest_id"], cooldown
            )
            if remaining > 0:
                extra = (
                    " Powtórka za "
                    + self.format_duration_short(remaining)
                    + "."
                )
            else:
                extra = " Dostępny do ponownego przyjęcia."
        await output.send(
            f"{number}. {quest['name']}. Ukończono {count} razy.{extra}"
        )
    await output.send("Szczegóły: quest info <numer>.")


async def show_hourly_quests(self):
    from data.quests import QUESTS
    from systems.hotpaths_v11709 import stats_scope
    output = QuestOutput(self)
    quest_ids = self.hourly_quest_ids()
    self.quest_list_context = {"source": "hourly", "quest_ids": quest_ids}
    if not quest_ids:
        await output.send("Brak godzinnych zleceń.")
        return
    await output.send(
        f"GODZINNE ZLECENIA: {len(quest_ids)}. Wszystkie są zawsze dostępne; "
        "każde odnawia się niezależnie po 60 minutach od ukończenia."
    )
    for number, quest_id in enumerate(quest_ids, 1):
        quest = QUESTS[quest_id]
        with performance_phase("quest_list_progress"), stats_scope(self):
            state = self.quest_offer_state(quest_id)
        await output.send(
            f"{number}. {quest['name']}. {state}. "
            f"Cel: {quest['description']}"
        )
    await output.send(
        "Przyjmowanie: quest accept <numer>. Możesz przyjąć wszystkie dostępne godzinne zlecenia. "
        "Gotowe zlecenie oddajesz komendą oddaj quest <numer> z listy aktywnych."
    )
