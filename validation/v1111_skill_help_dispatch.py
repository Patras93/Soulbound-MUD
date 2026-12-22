# -*- coding: utf-8 -*-
"""v11.00.11: help NAME must show skill documentation, never cast a skill."""
from __future__ import annotations
from validation.release_contracts import release_valid
import asyncio
from types import SimpleNamespace
import server  # Install complete HELP and 22-class skill indexes.
from core.classes_skills import CLASS_SKILLS
from core.bootstrap_economy_professions import VERSION
from player.session_mixins.help_system import SessionHelpSystemMixin
from player.session_mixins.combat_skills import SessionCombatSkillsMixin
from systems.gameplay_balance_v11718 import recovery_skill, RECOVERY_MANA_PERCENT
from world.world_state import _FINAL_SKILL_HELP_EXACT_INDEX, _FINAL_SKILL_HELP_SEARCH_ROWS
from storage.db_shared import normalize_lookup_text

class _Probe(SessionHelpSystemMixin):
    def __init__(self):
        self.sent=[]
        self.lookups=[]
    def is_admin(self): return False
    async def send(self, value, *args, **kwargs): self.sent.append(str(value))
    async def show_skill_help(self, query):
        self.lookups.append(str(query))
        await self.send('HELP SKILL: ' + str(query))
        return True

class _DB:
    def knows_skill(self, account_id, skill_id): return False

class _Actual(SessionHelpSystemMixin, SessionCombatSkillsMixin):
    def __init__(self, klass, mana_pool=1000):
        self.sent=[]
        self.klass=klass
        self.mana_pool=mana_pool
        self.current_mana=mana_pool
        self.server=SimpleNamespace(db=_DB())
        self.account_id=1
    def is_admin(self): return False
    async def send(self, value, *args, **kwargs): self.sent.append(str(value))
    def skill_queue_type(self, skill): return 'normal'
    def skill_queue_type_label(self, kind): return 'ręczna'
    def skill_required_mastery(self, skill): return int(skill.get('unlock') or 1)
    def class_mastery_level(self, klass): return 1
    def active_class_names(self): return (self.klass,)
    def class_teacher(self, klass): return (None,None)
    # These are state providers, not replacement implementations for the
    # real shared MP calculator. Run the same code as actual player sessions.
    def max_mana(self): return self.mana_pool
    def equipment_mp_cost_multiplier_v11176(self): return 1.0
    def mec_support_effect_v11149(self): return False
    def mec_vmax_active_v0319(self): return False

async def _help(text, session):
    await session.show_help(text)
    return session

def run_regression():
    checks=0
    def ck(condition, why):
        nonlocal checks
        checks+=1
        if not condition: raise AssertionError('HELP SKILLI v11.00.11: '+why)
    ck(release_valid(VERSION, '11.00.11') and server.VERSION==VERSION, 'release version')
    # Legacy 22-class test can run on an expanded v107/v110 server. It still
    # verifies ALL 22 original authored catalogues and their 5527 skills;
    # newer skills have independent v107/v110 functional gates.
    from core.archetypes.chaos import CLASS_SPECS as v107_classes
    from core.magitek.catalogue import CLASS_NAME as magitek_class
    from core.archetypes.expansion import CLASS_SPECS as v110_classes
    new_names={magitek_class}|{x[0] for x in v107_classes}|{x[0] for x in v110_classes}
    legacy_skills={name:skills for name,skills in CLASS_SKILLS.items() if name not in new_names}
    ck(len(legacy_skills)==22 and len(CLASS_SKILLS) in (22,30,38),
       '22 original class catalogues complete and expanded count legal')
    ck(len(_FINAL_SKILL_HELP_SEARCH_ROWS)==5527, 'global historical matching index complete')
    ck(sum(len(v) for v in legacy_skills.values())==5527, 'all 5527 original skills retained')
    for klass, skills in legacy_skills.items():
        ck(bool(skills), 'class skills '+klass)
        # Real dispatch without the extra "skill" keyword, plus accented
        # and accent-free variants; no action/cast can be invoked.
        for skill in (skills[0], skills[len(skills)//2], skills[-1]):
            name=skill['name']
            sid=skill['id']
            ck(bool(_FINAL_SKILL_HELP_EXACT_INDEX.get(normalize_lookup_text(name))), 'index name '+sid)
            for query in (name, normalize_lookup_text(name), sid, 'skill '+name):
                sess=asyncio.run(_help(query, _Probe()))
                ck(len(sess.lookups)==1 and normalize_lookup_text(sess.lookups[0])==normalize_lookup_text(query), 'help dispatch '+query+' / '+str(sess.sent[:3])+' / '+str(sess.lookups))
                ck(sess.sent[0].startswith('HELP SKILL:'), 'help result '+query)
        # Check one real, complete help page, including unlearned skills.
        sk=skills[0]
        sess=asyncio.run(_help(sk['name'], _Actual(klass)))
        ck(sess.sent and sess.sent[0]=='HELP SKILL: '+sk['name']+'.', 'real help name '+klass)
        ck(any('Klasa: '+klass in t for t in sess.sent), 'real help class '+klass)
        ck(any(t.startswith('Status:') for t in sess.sent), 'real help status '+klass)
        # v117.00.20: the historical dispatch fixture must expose the actual
        # shared combat-cost API, and HELP must report the paid recovery cost
        # at both an ordinary and a large mana pool without casting anything.
        sample=next((sk for sk in skills if recovery_skill(sk)
                     and sess.combat_skill_mana_cost_v11191(sk,klass)>0),None)
        if sample:
            nominal=sess.combat_skill_mana_cost_v11191(sample,klass)
            for pool in (1000,100000):
                actor=_Actual(klass,pool)
                await_help=asyncio.run(_help('skill '+sample['id'],actor))
                floor=(max(0,pool-10000)*RECOVERY_MANA_PERCENT[sample['kind']]+99)//100
                expected=max(nominal,floor)
                ck(any(t.startswith(f'Mana: {expected}.') for t in await_help.sent),
                   'real recovery mana help '+klass+' '+str(pool))
                ck(actor.current_mana==pool,'help must not spend mana '+klass)
    # Historical command aliases for renamed skills must continue to open help.
    sample_aliases=0
    for klass, skills in legacy_skills.items():
        sample=next((sk for sk in skills if sk.get('pre_v1110_skill_name')),None)
        if sample:
            old=sample['pre_v1110_skill_name']
            sess=asyncio.run(_help(old,_Probe()))
            ck(len(sess.lookups)==1 and normalize_lookup_text(sess.lookups[0])==normalize_lookup_text(old), 'old skill alias '+klass)
            sample_aliases+=1
    ck(sample_aliases==22,'legacy alias samples for all classes')
    # Existing docs, commands, unknown names remain help-only.
    for topic in ('', 'kupiectwo','klasy','komendy','najemnicy','skill','tematy',
                  'proste komendy','niewymyslonytemat987654321'):
        sess=asyncio.run(_help(topic, _Probe()))
        ck(bool(sess.sent), 'nonempty help '+topic)
        ck(not sess.lookups, 'non-skill topic not redirected '+topic)
    for prefix in ('help ', 'pomoc '):
        skill=CLASS_SKILLS['Paladyn'][0]
        sess=asyncio.run(_help(prefix+skill['name'],_Probe()))
        ck(len(sess.lookups)==1 and normalize_lookup_text(sess.lookups[0])==normalize_lookup_text(prefix+skill['name']), 'prefixed spell '+prefix)
    print(f'HELP SKILLI v11.00.11: {checks} checks PASS; 22 klasy; nowe nazwy, stare aliasy i ID; prawdziwy opis skilla')
    return checks

if __name__=='__main__': run_regression()
