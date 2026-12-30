"""Private Spark observer. No ORM writes, model requests or board commands."""
import json
import logging
import os
import re
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from . import comparison
from .workspace import PROJECT_KEY
from .structured_graph import learning
from .structured_graph.fusion_common import source_lists
from .structured_graph.history_common import words
from .structured_graph.learn_common import rank
from .structured_graph.priority_common import topics

LOG = logging.getLogger(__name__)
INTERVAL = 3
POLICY = 'spark-ab-01'
PENDING = {'open', 'working', 'review'}
STATES = PENDING | {'done'}
LEDGER = 'observer-v1.json'


def enabled():
    return not settings.PUBLIC_ORIGIN and os.environ.get('HIVE_OBSERVER', '1') != '0'


def read_board(path, previous=None):
    """One consistent read. Pull only the scoped task metadata used below."""
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=.4)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        rev = db.execute('SELECT coalesce(max(id),0) FROM hiveapp_activity').fetchone()[0]
        if rev == previous:
            return None
        root = db.execute('SELECT id FROM hiveapp_brick WHERE creation_key=? AND parent_id IS NULL '
                          'AND creator_id IS NULL', (UUID(PROJECT_KEY).hex,)).fetchone()
        if not root:
            raise ValueError('Missing project root')
        rows = db.execute("""
            WITH RECURSIVE tree(id) AS (
              SELECT ? UNION SELECT b.id FROM hiveapp_brick b JOIN tree t ON t.id=b.parent_id
            )
            SELECT b.id, b.title, b.state, b.branch_of_id, b.parent_id, b.reuse_id, b.source_id,
                   b.project, u.username, CASE WHEN instr(b.criteria,'Based on task #')>0
                   THEN b.criteria ELSE '' END AS refs
            FROM tree JOIN hiveapp_brick b ON tree.id=b.id
            LEFT JOIN auth_user u ON u.id=b.assignee_id
            WHERE b.archived_at IS NULL AND b.id<>? AND b.state IN ('open','working','review','done')
            ORDER BY b.id
        """, (root[0],root[0])).fetchall()
        tasks = {r['id']:dict(id=r['id'],title=r['title'],state=r['state'],
                               owner=r['username'] or '',project=r['project'] or '',
                               parent=r['parent_id'],last=0,stage=0,at=None,actor='',action='') for r in rows}
        ids = ','.join('?' for _ in tasks) or 'NULL'
        results = {f:t for f,t in db.execute(
            f"SELECT id,brick_id FROM hiveapp_finding WHERE decision='accepted' AND brick_id IN ({ids})",
            tuple(tasks)) if tasks[t]['state']=='done'}
        links = set()
        for row in rows:
            task = row['id']
            if row['branch_of_id'] in tasks:
                links.add((row['branch_of_id'],task,'branch'))
            for result in (row['reuse_id'],row['source_id']):
                if result in results:
                    links.add((results[result],task,'solution'))
            for src,res in re.findall(r'^Based on task #(\d{1,20}) · result #(\d{1,20})$',row['refs'],re.M):
                if results.get(int(res)) == int(src):
                    links.add((int(src),task,'solution'))
        explicit = []
        link_max = db.execute('SELECT coalesce(max(id),0) FROM hiveapp_solutionlink').fetchone()[0]
        for link_id,dest,res in db.execute(
                f'SELECT id,task_id,result_id FROM hiveapp_solutionlink WHERE task_id IN ({ids})',tuple(tasks)):
            if res in results:
                links.add((results[res],dest,'solution'))
                explicit.append((link_id,results[res],dest))
        # Never select activity text, note bodies, drafts, attachments or evidence.
        events = db.execute(f"""
            SELECT a.id, a.brick_id, a.created, u.username,
                   json_extract(a.transition,'$.kind') AS kind,
                   json_extract(a.transition,'$.before.state') AS prior,
                   json_extract(a.transition,'$.after.state') AS after
            FROM hiveapp_activity a JOIN auth_user u ON a.actor_id=u.id
            WHERE a.brick_id IN ({ids}) ORDER BY a.id DESC
        """, tuple(tasks))
        for e in events:
            task = tasks[e['brick_id']]
            if not task['last']:
                action = {'comment':'Left a note','connection':'Changed a source','link':'Linked work',
                          'image':'Added media','peer':'Updated a peer check'}.get(e['kind'])
                if not action and e['prior'] != e['after']:
                    action = {'open':'Opened','review':'Submitted','working':'Started work',
                              'done':'Accepted'}.get(e['after'])
                    if e['prior']=='review' and e['after']=='working':
                        action = 'Requested changes'
                task.update(last=e['id'],actor=e['username'],action=action or 'Updated',
                            at=e['created'].replace(' ','T')+'Z')
            if not task['stage'] and e['prior'] != e['after']:
                task['stage'] = e['id']
            if all(t['last'] and t['stage'] for t in tasks.values()):
                break
    return dict(revision=rev, tasks=tasks, links=sorted(links), accepted=set(results.values()),
                explicit=explicit, linkMax=link_max)


def options(t, board, kind):
    """Use Spark's A+B rankers, with a stricter abstention gate for passive suggestions."""
    tasks=board['tasks']
    related={s for s,d,_ in board['links'] if d==t} | {d for s,d,_ in board['links'] if s==t}
    titles={i:x['title'] for i,x in tasks.items() if i!=t}
    q=tasks[t]['title']
    terms={w for w in words(q) if len(w)>=4} - {'task','spark','hive','make','work','with','this','that'}
    picks=[]
    pool=sorted((i for i in titles if i not in related and
                 (i in board['accepted'] if kind=='solution' else tasks[i]['state'] in PENDING
                  and tasks[i]['parent']==tasks[t]['parent'])),reverse=True)
    if not pool:
        return []
    edges=[(s,d) for s,d,k in board['links'] if k==kind and t not in (s,d)]
    lists=source_lists(q,pool,titles,edges,kind)
    for candidate in rank(q,pool,titles,edges,kind,lists,{},learning.choose):
        i=candidate['id']
        common=terms.intersection(words(titles[i]))
        topic=topics(q) & topics(titles[i])
        if not (common or topic or candidate['strong']):
            continue
        picks.append(dict(source=i,kind=kind,reason='exact' if candidate['strong'] else
                          'terms' if common else 'topic',a=i in lists['A'],b=i in lists['B']))
    return picks


def suggestions(t, board):
    picks = []
    for kind in ('solution', 'branch'):
        picks.extend(options(t, board, kind)[:1])
    return picks


def next_focus(board):
    """Explicit comparison rule. Prefer a review, then ongoing work, then open tasks."""
    queue=[t for t in board['tasks'].values() if t['state'] in PENDING]
    if not queue:
        return None
    def key(t):
        return (['review','working','open'].index(t['state']),t['stage'],t['id'])
    return min(queue,key=key)['id']


def update(previous, board, now):
    rev=board['revision']
    if previous and (previous['revision']>rev or previous['policy']!=POLICY):
        raise ValueError('Board or observer version changed')
    if previous and rev==previous['revision']:
        if previous['stages']!={str(i):t['state'] for i,t in board['tasks'].items()}:
            raise ValueError('Snapshot does not match the saved workspace')
        return previous
    tasks=board['tasks']
    state=previous or dict(policy=POLICY,start=now,baseline=rev,first={},rounds=[],stages={})
    # Keep a first look permanently separate from later, potentially revealing links.
    first=state['first'].copy()
    for i,t in tasks.items():
        key=str(i)
        current=sorted(s for s,d,k in board['links'] if d==i)
        if key not in first:
            first[key]=dict(revision=rev,at=now,state=t['state'],original=current,
                            picks=suggestions(i,board) if t['state'] in PENDING else [],observed={})
        else:
            old=first[key]
            changed={str(s):rev for s in current if s not in old['original'] and str(s) not in old['observed']}
            if changed:
                first[key]={**old,'observed':{**old['observed'],**changed}}
    stages={str(i):t['state'] for i,t in tasks.items()}
    turns=state['rounds'][:]
    if not previous or stages!=state['stages']:
        if turns:
            moved=[i for i,t in tasks.items() if state['stages'].get(str(i))!=t['state']]
            turns[-1]={**turns[-1],'end':rev,'moved':sorted(moved)}
        turns.append(dict(revision=rev,at=now,focus=next_focus(board)))
    return {**state,'revision':rev,'first':first,'stages':stages,'rounds':turns[-100:]}


def commit(path, data):
    """Atomic replacement. No titles, handles or prose go into the ledger."""
    tmp=None
    try:
        with tempfile.NamedTemporaryFile('w',dir=path.parent,encoding='utf8',delete=False) as f:
            tmp=Path(f.name)
            json.dump(data,f,ensure_ascii=True,separators=(',',':'),allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def present(board,state,show):
    tasks=board['tasks']
    rows=[]
    for i,task in tasks.items():
        key=str(i)
        entry=state['first'][key]
        links=[s for s,d,_ in board['links'] if d==i]
        row={k:task[k] for k in ('id','title','state','owner','last','action','actor','at')}
        row.update(links=sorted(set(links)),first=entry['state'],since=entry['revision'],
                   newLinks=[int(k) for k in entry['observed'] if int(k) in tasks])
        if show:
            row['picks']=[p for p in entry['picks'] if p['source'] in tasks]
        rows.append(row)
    data=dict(revision=state['revision'],baseline=state['baseline'],start=state['start'],
              tasks=sorted(rows,key=lambda t:(-t['last'],-t['id'])),revealed=show)
    if show:
        data['rounds']=[{**r,'moved':[i for i in r.get('moved',[]) if i in tasks]}
                        for r in state['rounds'] if r['focus'] is None or r['focus'] in tasks]
    return data


class Observer:
    def __init__(self, path, ledger):
        self.path=path
        self.ledger=ledger
        self.frame=None
        self.pairpath=ledger.with_name(comparison.LEDGER)
        self.pair=None
        self.pair_failed=False
        self.checked=0
        self.failed=False
        self.stop=threading.Event()

    def sample(self):
        old=self.frame
        previous=old[1] if old else None
        board=read_board(self.path,previous['revision'] if previous else None)
        if board is not None:
            if not previous and self.ledger.exists():
                previous=json.loads(self.ledger.read_text('utf8'))
            state=update(previous,board,datetime.now(timezone.utc).isoformat())
            if state is not previous:
                commit(self.ledger,state)
            self.frame=(board,state)
        if board is not None or self.pair_failed:
            try:
                board=self.frame[0]
                prior=self.pair
                if prior is None and self.pairpath.exists():
                    prior=json.loads(self.pairpath.read_text('utf8'))
                paired=comparison.advance(prior,board,datetime.now(timezone.utc).isoformat(),options)
                if paired is not prior:
                    commit(self.pairpath,paired)
                self.pair=paired
                self.pair_failed=False
            except Exception:
                if not self.pair_failed:
                    LOG.warning('Blind comparison paused. Graph is still observing.')
                self.pair_failed=True
        self.checked=time.monotonic()
        self.failed=False

    def run(self):
        while not self.stop.is_set():
            try:
                self.sample()
            except Exception:
                if not self.failed:
                    LOG.warning('Spark observer paused. Board remains available.')
                self.failed=True
            self.stop.wait(INTERVAL)

    def report(self,show=False):
        frame=self.frame
        if not frame or self.failed or time.monotonic()-self.checked>INTERVAL*4:
            return dict(live=False)
        data=dict(live=True,**present(*frame,show))
        pair=self.pair
        data['paired']=bool(pair and not self.pair_failed and pair['revision']==data['revision'])
        if data['paired']:
            data['pairBaseline']=pair['baseline']
            data['pairCount']=sum(int(k) in frame[0]['tasks'] for k in pair['cases'])
            if show:
                data['comparison']=comparison.report(pair,frame[0]['tasks'])
        return data


_monitor=None


def start():
    global _monitor
    if not enabled() or _monitor is not None:
        return
    _monitor=Observer(Path(settings.DATABASES['default']['NAME']),settings.DATA_DIR / LEDGER)
    threading.Thread(target=_monitor.run,name='spark-observer',daemon=True).start()


@login_required
@require_GET
def dashboard(request):
    if not request.user.is_staff or not enabled():
        raise Http404
    return render(request,'observer.html')


@login_required
@require_GET
def snapshot(request):
    if not request.user.is_staff or not enabled():
        raise Http404
    return JsonResponse(_monitor.report(request.GET.get('show')=='1') if _monitor else {'live':False})
