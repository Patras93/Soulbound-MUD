# -*- coding: utf-8 -*-
"""Real SQLite and native USE with a full synthetic character/physical EQ."""
import asyncio
import os
import socket
import tempfile
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def run():
    from core import perf_diagnostics_v11320 as perf
    from core.classes_skills import RACES, CLASSES, CLASS_SKILLS
    from data.items import ITEMS
    from player.character import Character
    from player.session import Session
    from storage.database import Database
    from systems import hotpaths_v11709, atlas_eq_reads_v11707 as eq
    from systems.equipment_shadow_slots_v10600 import prepare_on_disposable_copy

    checks = 0

    def ck(ok, label):
        nonlocal checks
        assert ok, f'v117.00.16 USE: {label}'
        checks += 1

    def clean(actor):
        return eq._EQ.get() is None and not any(
            key in vars(actor) for key in ('_read_only_equipment_cache_v1262', '_burst_reads_v11681'))

    class Actor(Session):
        async def send(self, message, **kwargs):
            assert clean(self), 'equipment cache escaped into async send'
            self.messages.append(message)
            await asyncio.sleep(0)

    with tempfile.TemporaryDirectory(prefix='sb-current-use-latency-') as td:
        db = Database(str(Path(td) / 'fixture.sqlite'))
        try:
            actors = []
            race = next(row for row in RACES if row[0] == 'Cyborg')
            cls = next(row for row in CLASSES if row[0] == 'Mec')
            # 21 worn pieces, including four pairs of identical templates.
            # Synthetic item data exercises real armor math, slots and ledger,
            # without modifying the live catalogue or any player database.
            slots = ('accessory1','accessory2','belt','body','bracelet','bracers',
                     'charm1','charm2','cloak','earring1','earring2','feet','hands',
                     'head','legs','neck','relic','ring1','ring2','shield','shoulder')
            duplicates = {'accessory2':'accessory1','charm2':'charm1',
                          'earring2':'earring1','ring2':'ring1'}
            ids = {slot:'fixture_use_' + duplicates.get(slot,slot) for slot in slots}
            catalog = {iid:dict(name=iid,type='armor',slot=slot.rstrip('12'),defense=15,
                                affix='dexterity',affix_amount=43,
                                stats=dict(strength=59,constitution=34,intelligence=41,willpower=41),
                                properties=dict(max_hp_pct=1,max_mana_pct=1),
                                attack=49,magic_attack=49,
                                class_shop_item=True,required_class='Mec')
                       for slot,iid in ids.items()}
            with patch.dict(ITEMS,catalog):
                for i in range(2):
                    name = f'FixtureUse{i}'
                    aid = db.create_account(f'fixture-use-{i}','fixture-password')
                    db.create_character(aid,name,race,cls,dict.fromkeys(('nom','gen','dat','acc','ins','loc','voc'),name))
                    actor = Actor(SimpleNamespace(db=db, party_sessions=lambda *args, **kw: []),None,None)
                    actor.account_id = aid
                    actor.character = Character.from_row(db.character_for_account(aid))
                    actor.character.character_level = 140
                    actor.character.soul_level = 128
                    actor.character.soul_tier = 12
                    actor.current_hp = 1
                    actor.current_mana = 1
                    actor.combat_mob_key = None
                    actor.messages = []
                    actors.append(actor)
                    for slot,iid in (ids.items() if not i else [('body',ids['body'])]):
                        db.add_item(aid,iid)
                        db.equip(aid,slot,iid)
                    db.world_tier_v021(aid)
                    db.add_item(aid,'mana_potion',3)
                # The actual physical ledger migration works exclusively on
                # this disposable fixture. No production authorization changed.
                prepare_on_disposable_copy(db.conn,catalog,confirm_disposable_copy=True)
                db._v106_shadow_slots_disposable_copy = True
                db._v106_shadow_item_catalog = catalog
                a,b = actors
                with patch.dict('os.environ',{'SOULBOUND_V106_STAGING':'1'}):
                    def measure(func):
                        scope,token=perf.begin('use_fixture')
                        try:
                            result = func()
                        finally:
                            perf.finish(scope,token,minimum=float('inf'))
                        return result,scope

                    cure = next(skill for skill in CLASS_SKILLS['Mec'] if skill.get('mec_special')=='cure_beam')
                    def stats(actor):
                        return (actor.max_hp(),actor.max_mana(),actor.defense(),
                                actor.magic_defense(),actor.dodge_chance(),actor.healing_power_v1125(),
                                actor.physical_power(),actor.spell_power(),
                                actor.offensive_skill_core_power_v11185({'scale':'attack','secondary_scale':'dexterity'},37),
                                actor.healing_skill_amount_v11196(cure,actor,1.0))

                    before_changes = db.conn.total_changes
                    with patch.object(hotpaths_v11709,'stats_scope',lambda actor:nullcontext()):
                        old,old_scope = measure(lambda:stats(a))
                    new,new_scope = measure(lambda:stats(a))
                    ck(old == new,'exact HP/mana/defense/attack/healing/dodge parity')
                    ck(new_scope.sql_queries < old_scope.sql_queries,'fewer real SQLite queries')
                    ck(new_scope.phases['eq_ledger'][0] < old_scope.phases['eq_ledger'][0],
                       'fewer physical ledger validations')
                    ck(db.conn.total_changes == before_changes and new_scope.sql_commits == 0,'read calculations do not write')
                    ck(clean(a) and clean(b),'cache released')
                    ck(b.max_hp() < a.max_hp(),'another account has separate stats')

                    async def use(actor,query):
                        scope,token=perf.begin('use')
                        try:
                            await actor.use_item(query)
                        finally:
                            perf.finish(scope,token,minimum=float('inf'))
                        return (actor.current_hp,actor.current_mana,actor.messages[:]),scope

                    def run_use(query):
                        a.current_hp=a.current_mana=1
                        a.messages.clear()
                        return asyncio.run(use(a,query))

                    with patch.object(hotpaths_v11709,'stats_scope',lambda actor:nullcontext()):
                        old_use, old_use_scope = run_use('potion')
                    new_use,new_use_scope = run_use('potion')
                    ck(old_use == new_use and new_use[0]>1,'native USE potion exactly same messages and restored HP')
                    ck(db.item_qty(a.account_id,'healing_potion')==0,'one potion consumed for each use')
                    ck(new_use_scope.sql_queries < old_use_scope.sql_queries,'USE potion reduces actual SQL')
                    ck('use_item' in new_use_scope.phases,'item phase present')
                    mana_use,mana_scope = run_use('mana')
                    ck(mana_use[1]>1 and db.item_qty(a.account_id,'mana_potion')==2,'native mana use consumes exactly one item')
                    a.current_hp,a.current_mana=a.max_hp(),a.max_mana()
                    a.messages.clear()
                    asyncio.run(use(a,'mana'))
                    ck(db.item_qty(a.account_id,'mana_potion')==2,'full resources do not consume item')
                    ck(clean(a),'no cache across USE awaits')

                    # Actual learned Mec skill, not only its early rejection.
                    db._uncapped_awards_v11664 = True
                    db.learn_skill(a.account_id,cure['id'])
                    a.current_hp=1
                    a.current_mana=a.max_mana()
                    mp=a.current_mana
                    a.messages.clear()
                    skill_before = db.skill_progress(a.account_id,cure['id'])
                    skill_use,skill_scope=asyncio.run(use(a,'skill Cure Beam'))
                    skill_after = db.skill_progress(a.account_id,cure['id'])
                    ck(1<skill_use[0]<=1+max(1,a.max_hp()*40//100) and skill_use[1]<mp,'native learned Cure Beam heals within cap and pays mana')
                    ck(skill_after['uses']==skill_before['uses']+1,'real skill usage recorded exactly once')
                    ck((skill_after['level'],skill_after['xp']) > (skill_before['level'],skill_before['xp']),'real skill XP paid')
                    ck('use_skill' in skill_scope.phases and clean(a),'successful skill phase and clean awaits')

                    # Equip mutation between calls must be immediately visible,
                    # and corrupt physical ownership must still fail closed.
                    db.unequip(a.account_id,'body')
                    ck(a.max_hp()<new[0] and b.max_hp()>0,'next calculation sees unequip, other account intact')
                    db.conn.execute('UPDATE inventory SET quantity=0 WHERE account_id=? AND item_id=?',
                                    (a.account_id,ids['head']))
                    db.conn.commit()
                    try:
                        a.max_hp()
                    except RuntimeError as exc:
                        ck('liczba kopii' in str(exc),'corrupt ledger still rejected')
                    else:
                        raise AssertionError('corrupt physical ledger accepted')
                    ck(clean(a),'snapshot restored after exception')
                    # Scope identity, nested fresh state, and direct skill route.
                    a.current_hp=0
                    a.messages.clear()
                    _,skill_scope=asyncio.run(use(a,'skill anything'))
                    ck('use_skill' in skill_scope.phases and any('Martwa' in m for m in a.messages),
                       'skill route phase with original dead-character guard')
                    ck(clean(a),'skill route does not retain cache')
                    print(f'v117.00.16 USE: {checks}/{checks} PASS; stat SQL {old_scope.sql_queries}->{new_scope.sql_queries}; '
                          f'ledger {old_scope.phases["eq_ledger"][0]}->{new_scope.phases["eq_ledger"][0]}; '
                          f'potion SQL {old_use_scope.sql_queries}->{new_use_scope.sql_queries}',flush=True)
        finally:
            db.conn.close()
    return checks


if __name__ == '__main__':
    # Real catalogue bootstrap in a private subprocess. Strip any inherited
    # server/DB coordinates so this test can never connect to the live game.
    for key in list(os.environ):
        if key.startswith(('SOULBOUND_','RAILWAY_')) or key=='PORT':
            os.environ.pop(key,None)
    with tempfile.TemporaryDirectory(prefix='soulbound-predeploy-stage-') as td:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        os.environ.update(SOULBOUND_UNIVERSAL_STAGING='1',SOULBOUND_HOST='127.0.0.1',
                          SOULBOUND_PORT=str(port),SOULBOUND_DB=str(Path(td)/'test.sqlite'),
                          SOULBOUND_WORLD_SEED_FILE=str(Path(td)/'seed.txt'))
        import server
        try:
            run()
        finally:
            server._BOOT_SOCKET.close()
