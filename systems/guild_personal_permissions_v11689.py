# -*- coding: utf-8 -*-
"""Direct guild development rights, scoped to a single membership."""
from storage.db_shared import normalize_lookup_text

DEVELOPMENT_PERMISSIONS = ('upgrade_guild', 'upgrade_hall', 'upgrade_buildings', 'upgrade_city', 'summon_boss')


def personal_access(row):
    # Old read-only fixtures and older membership projections inherit the role.
    value = int(row['delegated_access']) if 'delegated_access' in row.keys() else 0
    return value if value in (-1, 0, 1) else -1


def find_member(conn, cid, name):
    # Exact name, including offline characters; do not guess a partial match.
    wanted = normalize_lookup_text(name)
    if not wanted:
        return None
    rows = conn.execute('''SELECT m.account_id,m.rank,m.delegated_access,ch.name
        FROM player_clan_members m JOIN characters ch ON ch.account_id=m.account_id
        WHERE m.clan_id=?''', (cid,)).fetchall()
    matches = [r for r in rows if normalize_lookup_text(r['name']) == wanted]
    return matches[0] if len(matches) == 1 else None


async def handle_personal_permissions(actor, action, rest, membership):
    db = actor.server.db
    conn = db.conn
    cid = int(membership['clan_id'])
    # Only the actual leader can mutate privileges, never a delegated member.
    if action != 'uprawnienia' and str(membership['rank']) != 'leader':
        await actor.send('Tylko lider może nadawać lub odbierać uprawnienia i rangi.')
        return
    first, _, tail = rest.strip().partition(' ')
    mode = {'nadaj': 1, 'odbierz': -1, 'dziedzicz': 0}.get(action)
    rank = None
    if action == 'uprawnienia':
        if rest.strip():
            target = find_member(conn, cid, rest)
        else:
            target = find_member(conn, cid, actor.character.name)
    elif normalize_lookup_text(first) == 'uprawnienia':
        target = find_member(conn, cid, tail)
    elif action == 'nadaj' and tail:
        target = find_member(conn, cid, first)
        rank = db.guild_role_by_name_v0926(cid, tail)
        # Never permit promotion to leader through rank assignment.
        if not rank or rank['role_key'] == 'leader':
            await actor.send('Nie ma takiej rangi do nadania. Użyj gildia rangi.')
            return
    else:
        await actor.send('Użycie: gildia nadaj/odbierz/dziedzicz uprawnienia <gracz>; gildia nadaj <gracz> <ranga>.')
        return
    if target is None:
        await actor.send('Nie znaleziono jednoznacznego członka twojej Gildii. Podaj pełne imię postaci.')
        return
    name = str(target['name'])
    if action == 'uprawnienia':
        role = db.guild_role_v0926(cid, target['rank'])
        override = personal_access(target)
        leader = target['rank'] == 'leader'
        from network.protocol_gameplay_utils import V0926_GUILD_PERMISSION_LABELS
        flags = []
        for key, label in V0926_GUILD_PERMISSION_LABELS.items():
            allowed = leader or (override == 1 if key in DEVELOPMENT_PERMISSIONS and override else bool(role and role[key]))
            flags.append(f'{label}: {"tak" if allowed else "nie"}')
        state = 'lider' if leader else {1:'nadane indywidualnie', -1:'odebrane indywidualnie', 0:'według rangi'}[override]
        await actor.send(f'{name}: ranga {role["name"] if role else target["rank"]}. Prawa rozbudowy: {state}. ' + '; '.join(flags) + '.')
        return
    if target['rank'] == 'leader':
        await actor.send('Lider zachowuje wszystkie uprawnienia i rangę Lider.')
        return
    if rank is not None:
        field, value = 'rank', rank['role_key']
        message = f'{name} otrzymuje rangę {rank["name"]}.'
    else:
        field, value = 'delegated_access', mode
        message = {1:f'{name} otrzymuje pięć uprawnień rozbudowy i bossów.', -1:f'{name}: odebrano pięć uprawnień rozbudowy i bossów.', 0:f'{name}: prawa rozbudowy ponownie wynikają z rangi.'}[mode]
    # Fixed SQL field, one savepoint for membership and audit, no await until done.
    conn.execute('SAVEPOINT guild_personal_v11689')
    try:
        cur = conn.execute(f"UPDATE player_clan_members SET {field}=? WHERE clan_id=? AND account_id=? AND rank!='leader'", (value, cid, target['account_id']))
        if cur.rowcount != 1:
            raise RuntimeError('Członkostwo zmieniło się podczas nadawania praw')
        conn.execute('INSERT INTO player_clan_log(clan_id,actor_account_id,message) VALUES(?,?,?)', (cid, actor.account_id, f'{actor.character.name}: {message}'))
    except BaseException:
        conn.execute('ROLLBACK TO guild_personal_v11689')
        conn.execute('RELEASE guild_personal_v11689')
        raise
    conn.execute('RELEASE guild_personal_v11689')
    conn.commit()
    await actor.send(message)
