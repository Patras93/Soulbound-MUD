# -*- coding: utf-8 -*-
"""One advisory per terrain entry; ordinary exits retain actual restrictions."""


def entered_terrain(rooms, old, target):
    if old == target or old not in rooms or target not in rooms:
        return False
    current = str(rooms[old].get('zone') or '').strip().casefold()
    destination = str(rooms[target].get('zone') or '').strip().casefold()
    # Unknown areas do not create an artificial boundary on every room.
    return bool(destination and destination != current)


def entry_warning(actor, rooms, old, target):
    if not entered_terrain(rooms, old, target):
        return ''
    from core.mines_threat import v0866_room_threat_profile, v0866_threat_label
    from core.progression_600 import CHARACTER_MAX_LEVEL
    target_level = int(rooms[target].get('recommended_mastery', 0) or 0)
    character_level = max(1, int(getattr(actor.character, 'character_level', 1) or 1))
    if target_level and character_level < target_level:
        # Prefer the level warning rather than repeating the same advisory
        # in another message about a jump in combat difficulty.
        return (f'Ostrzeżenie: to bardzo trudny teren. Zalecany Level postaci {target_level}; '
                f'masz Level {character_level}. Wchodzisz na własne ryzyko.')
    current = v0866_room_threat_profile(old, fallback=1)
    destination = v0866_room_threat_profile(target, fallback=1)
    current_danger = max(int(current.get('target') or 1), int(current.get('boss_max') or 0))
    target_danger = max(int(destination.get('target') or 1), int(destination.get('boss_max') or 0))
    if target_danger - current_danger < 25:
        return ''
    player_power = actor.character_progression_power()
    if target_danger - player_power < 20:
        return ''
    return (f'UWAGA: przed tobą gwałtowny wzrost zagrożenia. '
            f'Docelowy poziom około {target_danger}/{CHARACTER_MAX_LEVEL}, '
            f'twoja siła około {player_power}/{CHARACTER_MAX_LEVEL}. '
            f'Ocena: {v0866_threat_label(target_danger, player_power)}.')


async def ordinary_exits(actor, rooms, astral_min):
    """The automatically read exit list is not a repeated danger advisory."""
    room = rooms[actor.character.room_id]
    if not room['exits']:
        await actor.send('Wyjścia: brak.')
        return
    exits = []
    for direction, target_id in room['exits'].items():
        if target_id not in rooms:
            world = getattr(actor.server, 'world', None)
            if world is not None:
                world.ensure_runtime_room(target_id)
        target = rooms.get(target_id, {})
        target_name = str(target.get('name') or str(target_id).replace('_', ' '))
        base = f'{actor.route_direction_name(direction)}: {target_name}'
        # These are genuine gate conditions, not optional difficulty hints.
        if actor.giant_fortress_ascent_blocked_for_player(actor.character.room_id, direction):
            base += ', zablokowane przez bossa Twierdzy Gigantów'
        elif actor.crypt_descent_blocked_for_player(actor.character.room_id, direction):
            base += ', zablokowane przez bossa Krypty'
        elif actor.astral_ascent_blocked_for_player(actor.character.room_id, direction):
            base += ', zablokowane przez bossa Wieży'
        elif actor.astral_entry_blocked(target_id):
            base += f', wymaga Soul Level {astral_min}'
        exits.append(base)
    await actor.send('Kierunki: ' + ', '.join(actor.route_direction_name(d) for d in room['exits']) + '.')
    await actor.send('Wyjścia:')
    for line in exits:
        await actor.send(line)
