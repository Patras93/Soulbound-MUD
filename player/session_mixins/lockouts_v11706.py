# -*- coding: utf-8 -*-
"""Read-only clock and personal reset timers. Existing gates own all rules."""
from datetime import datetime, timedelta, timezone


def duration_v11706(seconds):
    seconds = max(0, int(seconds))
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return (("1 dzień " if days == 1 else f"{days} dni ") if days else "") + f"{hours} godz. {minutes} min {seconds} sek."


def local_stamp_v11706(value):
    return value.astimezone().strftime("%d.%m.%Y %H:%M:%S %Z (UTC%z)")


def clock_lines_v11706(now):
    return (f"Czas serwera: {local_stamp_v11706(now)}.",
            f"Czas UTC: {now.astimezone(timezone.utc):%d.%m.%Y %H:%M:%S}.",
            "Czasy odnowienia: lockouts / zablokowane.")


def lockout_rows_v11706(session, include_bosses=True, include_quests=True):
    from data.quests import QUESTS
    from world.equipment_help import QUEST_REPEAT_COOLDOWN_SECONDS
    from world.uoss_superbosses import UOSS_SUPERBOSS_ENCOUNTERS_V11134
    from world.uoss_superboss_runtime import superboss_lockout_remaining_v11157
    from systems.quest_calendar_v10400 import cadence_for_quest
    db, account = session.server.db, session.account_id
    bosses, quests = [], []
    if include_bosses:
        for key, spec in UOSS_SUPERBOSS_ENCOUNTERS_V11134.items():
            if not spec.get('lockout_hours'):
                continue
            seconds = superboss_lockout_remaining_v11157(db, account, key)
            if seconds > 0:
                bosses.append((seconds, str(spec.get('name', key)), ''))
    if include_quests:
        # Iterate only this account's recorded quests, not the global catalogue.
        for row in db.quest_rows(account):
            if row['status'] != 'completed':
                continue
            key = row['quest_id']
            spec = QUESTS.get(key, {})
            if not spec.get('repeatable'):
                continue
            seconds = db.repeat_quest_seconds_remaining(account, key, int(
                spec.get('repeat_cooldown', QUEST_REPEAT_COOLDOWN_SECONDS)))
            if seconds > 0:
                cadence = cadence_for_quest(key, spec)
                label = {'day_utc': 'reset dzienny UTC', 'week_utc': 'reset tygodniowy UTC'}.get(cadence, 'od ukończenia')
                quests.append((seconds, str(spec.get('name', key)), label))
    return sorted(bosses), sorted(quests)


class SessionLockoutsV11706Mixin:
    async def show_server_time_v11706(self):
        for line in clock_lines_v11706(datetime.now(timezone.utc)):
            await self.send(line)

    async def show_lockouts_v11706(self, args=''):
        from network.protocol_gameplay_utils import normalize_lookup_text
        mode = normalize_lookup_text(args or '')
        boss_only = mode in ('boss', 'bossy', 'bossowie', 'bosses', 'superboss', 'superbossy', 'superbosses')
        quest_only = mode in ('quest', 'questy', 'quests', 'zadania')
        if mode and not (boss_only or quest_only or mode in ('all', 'wszystkie')):
            await self.send('Użycie: lockouts / zablokowane [bossy|questy].')
            return
        now = datetime.now(timezone.utc)
        bosses, quests = lockout_rows_v11706(self, not quest_only, not boss_only)
        await self.send('BLOKADY CZASOWE TWOJEGO KONTA — najkrótszy czas najpierw.')
        for enabled, title, rows in ((not quest_only, 'Superbossowie', bosses), (not boss_only, 'Questy powtarzalne', quests)):
            if not enabled:
                continue
            await self.send(f'{title}: {len(rows)} aktywnych blokad.')
            if not rows:
                await self.send('Brak aktywnych blokad czasowych.')
            for seconds, name, label in rows:
                suffix = f'; {label}' if label else ''
                await self.send(f'{name}: pozostało {duration_v11706(seconds)}; odnowienie około {local_stamp_v11706(now + timedelta(seconds=seconds))}{suffix}.')
        await self.send('Koniec blokady czasowej nie zastępuje wymagań wejścia, warunków questa ani kalendarza wydarzeń.')
