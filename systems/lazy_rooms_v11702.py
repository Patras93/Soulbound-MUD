# -*- coding: utf-8 -*-
"""Room-local spawn lifecycle. No persistent DB changes or per-mob tasks.

The catalogue contains spawn definitions, not active enemies. Historical audit
World() is eager; the actual MudServer always constructs World(lazy=True).
"""
from collections import defaultdict
from dataclasses import fields, MISSING
import time
import random


class LazyRooms:
    IDLE_SECONDS = 30

    def __init__(self, world, mob_type, spawn_pairs):
        self.world = world
        self.mob_type = mob_type
        self.initial = defaultdict(list)
        for room, template in spawn_pairs:
            self.initial[room].append(template)
        self.pending = defaultdict(dict)
        self.known = set()
        self.sleeping = defaultdict(dict)
        self.idle_since = {}
        self.last_occupied = set()
        self.occupants = None
        self._waking = set()
        self.defaults = {f.name: f.default for f in fields(mob_type) if f.default is not MISSING}

    def occupied(self):
        return set(self.occupants()) if self.occupants is not None else set()

    def is_occupied(self, room):
        return self.occupants is None or room in self.occupied()

    def register(self, room, template, key):
        # Called by the native runtime registrar AFTER catalogue registration
        # and terrain scaling, preserving existing identities and deduplication.
        if key not in self.known:
            self.pending[room][key] = template
        if self.is_occupied(room) and room not in self._waking:
            self.wake(room)

    def _index(self, mob):
        home = getattr(self.world, '_v117_home', None)
        if home is not None:
            keys = home[mob.home_room_id]
            if mob.key not in keys:
                keys.append(mob.key)
                self.world._v117_prepared.discard(mob.home_room_id)

    def _make(self, room, key, template, now):
        from data.mobs import MOB_TEMPLATES
        from core.runtime_rules import get_rule
        from world.dynamic_content import MOB_WANDER_MIN_SECONDS, MOB_WANDER_MAX_SECONDS
        if key in self.known or key in self.world.mobs:
            return
        template = self.world._elite_spawn_template_v11338(template)
        get_rule('v0190_apply_combat_template')(MOB_TEMPLATES[template])
        self.world._restore_v105_authored_stage(room, template)
        mob = self.mob_type(key=key, room_id=room, template_id=template,
                            hp=MOB_TEMPLATES[template]['max_hp'], home_room_id=room,
                            next_wander_at=now + random.uniform(MOB_WANDER_MIN_SECONDS, MOB_WANDER_MAX_SECONDS))
        self.world.mobs[key] = mob
        self.known.add(key)
        self._index(mob)

    def wake(self, room, now=None):
        from systems.seasons_v117 import available
        if not available(room, getattr(self.world, '_v117_month', None)) or room in self._waking:
            return False
        from data.mobs import MOB_TEMPLATES
        from systems.dungeons_regions import resolve_world_spawn_template
        from systems.mob_recovery_v1405 import restore_idle_hp_tick_v1405
        now = time.time() if now is None else float(now)
        self.idle_since.pop(room, None)
        if not self.initial.get(room) and not self.pending.get(room) and not self.sleeping.get(room):
            return False
        self._waking.add(room)
        changed = False
        try:
            counts = {}
            for template in self.initial.get(room, ()):
                template = resolve_world_spawn_template(template)
                template = self.world._terrain_scaled_template_v0362(room, template)
                counts[template] = counts.get(template, 0) + 1
                self._make(room, f'{room}:{template}:{counts[template]}', template, now)
                changed = True
            self.initial.pop(room, None)
            for key, template in tuple(self.pending.get(room, {}).items()):
                self._make(room, key, template, now)
                self.pending[room].pop(key)
                changed = True
            self.pending.pop(room, None)
            records = self.sleeping.get(room, {})
            for key, (since, state) in tuple(records.items()):
                # Preserve all encounter-local fields, including dynamically
                # attached debuffs, AUTO LVL identity, boss stages and timers.
                mob = self.mob_type(key=key, room_id=room, template_id=state['template_id'], hp=state['hp'])
                vars(mob).update(state)
                ticks = min(10, int(max(0, now - since) // 15))
                if ticks:
                    restore_idle_hp_tick_v1405(mob, MOB_TEMPLATES.get(mob.template_id, {}), ticks=ticks)
                self.world.mobs[key] = mob
                records.pop(key)
                changed = True
            self.sleeping.pop(room, None)
        finally:
            self._waking.discard(room)
        if changed:
            # Native refresh alone is responsible for respawn and expiration;
            # no fresh kill or payout is fabricated during rehydration.
            self.world._last_refresh_at = 0.0
            self.world.refresh(force=True)
        return changed

    def _sleep(self, mob, now):
        state = {k: v for k, v in vars(mob).items() if k not in self.defaults or v != self.defaults[k]}
        self.sleeping[mob.room_id][mob.key] = (now, state)
        self.world.mobs.pop(mob.key, None)
        self.world._last_refresh_at = 0.0

    def _remove_stale_index(self):
        # Refresh drops all cached strong references to sleeping objects.
        self.world._last_refresh_at = 0.0
        self.world.refresh(force=True)

    def close_seasons(self, month):
        from systems.seasons_v117 import available
        now = time.time()
        for mob in tuple(self.world.mobs.values()):
            if not available(mob.home_room_id, month) or not available(mob.room_id, month):
                mob.engaged_by = None
                mob.aoe_engaged_by = None
                self._sleep(mob, now)
                mob.alive = False  # invalidate old combat references after closure
        # Do not call refresh here: seasonal sync itself is called by refresh.
        self.world._last_live_by_room = {}
        self.world._last_live_counts = {}

    def remove_nemesis(self, account_id):
        prefix = f'v029nemesis:{int(account_id)}:'
        for room, records in tuple(self.sleeping.items()):
            for key in tuple(records):
                if key.startswith(prefix):
                    records.pop(key)
            if not records:
                self.sleeping.pop(room, None)

    def tick(self, sessions, *, now=None, sanitize=None):
        from systems.seasons_v117 import available
        now = time.time() if now is None else float(now)
        online = [s for s in sessions if not s.closed and s.character is not None]
        occupied = {s.character.room_id for s in online}
        active_keys = {getattr(s, 'combat_mob_key', None) for s in online}
        # Catch all arrival mechanisms, including remote party teleports and
        # silent guided travel, without polling the static catalogue.
        for room in occupied - self.last_occupied:
            if available(room, getattr(self.world, '_v117_month', None)):
                self.world.ensure_runtime_room(room)
        self.last_occupied = occupied
        by_room = defaultdict(list)
        for mob in self.world.mobs.values():
            by_room[mob.room_id].append(mob)
        changed = False
        for room, mobs in by_room.items():
            if room in occupied:
                self.idle_since.pop(room, None)
                continue
            since = self.idle_since.setdefault(room, now)
            if now - since < self.IDLE_SECONDS:
                continue
            for mob in mobs:
                if sanitize and mob.engaged_by:
                    sanitize(mob)
                if sanitize and not mob.engaged_by and mob.key not in active_keys:
                    # No player in this room and no remaining combat target:
                    # a stale AoE marker must not pin an idle room forever.
                    mob.aoe_engaged_by = None
            if any(m.engaged_by or m.aoe_engaged_by or m.key in active_keys for m in mobs):
                continue
            # Store a wandering mob at its actual position. Its original
            # home slot remains registered and cannot create a duplicate.
            for mob in mobs:
                self._sleep(mob, now)
                changed = True
            if not any(m.key in self.world.mobs for m in mobs):
                self.idle_since.pop(room, None)
        for room in tuple(self.idle_since):
            if room not in by_room:
                self.idle_since.pop(room, None)
        if changed:
            self._remove_stale_index()
        return changed
