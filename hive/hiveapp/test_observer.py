import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase, override_settings

from . import observer, work
from .models import Activity, Brick, Finding, SolutionLink
from .nectar import build_id


class ObserverChecks(TransactionTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(connection.settings_dict['NAME'])
        self.ledger = Path(self.temp.name) / 'log.json'
        self.watch = observer.Observer(self.path,self.ledger)
        self.owner = get_user_model().objects.create_user('local-observer',is_staff=True)
        self.other = get_user_model().objects.create_user('contributor')
        # TransactionTestCase flushes seeded rows after each test.
        from .nectar import PROJECT_KEY
        if not build_id():
            Brick.objects.create(title='Root',creation_key=PROJECT_KEY,state='group')
        self.root = Brick.objects.get(pk=build_id())
        self.base = Brick.objects.create(parent=self.root,title='Prevent overlap in map labels',
                                         state='done',assignee=self.owner)
        self.result = Finding.objects.create(brick=self.base,author=self.owner,reviewer=self.other,
                           decision='accepted',kind='delivery',summary='VERIFIED SUMMARY',evidence='INTERNAL')
        self.task = Brick.objects.create(parent=self.root,title='Improve map labels',
                                  creator=self.owner,state='working',assignee=self.owner,criteria='NOT SHARED')
        work.record(self.task,self.owner,'hidden activity text')
        self.client.force_login(self.owner)

    def test_staff_get_only(self):
        self.watch.sample()
        with patch.object(observer,'_monitor',self.watch):
            self.assertContains(self.client.get('/'),'spark-observer-link')
            self.assertContains(self.client.get('/observer/'),'Reveal picks')
            self.assertEqual(self.client.post('/observer/data/').status_code,405)
            normal=self.client.get('/observer/data/')
            self.assertEqual(normal['Cache-Control'],'no-store')
            self.assertNotContains(normal,'picks')
            self.assertNotContains(normal,'rounds')
            expanded=self.client.get('/observer/data/?show=1')
            self.assertContains(expanded,'picks')
            self.assertContains(expanded,'rounds')
            self.client.force_login(self.other)
            self.assertNotContains(self.client.get('/'),'spark-observer-link')
            for url in ('/observer/','/observer/data/?show=1'):
                self.assertEqual(self.client.get(url).status_code,404)
            self.client.logout()
            for url in ('/observer/','/observer/data/?show=1'):
                self.assertEqual(self.client.get(url).status_code,302)

    def test_privacy_idle_and_scope(self):
        Brick.objects.create(title='OTHER ROOT')
        Brick.objects.create(parent=self.root,title='REMOVED',archived_at=observer.datetime.now(observer.timezone.utc))
        work.comment(self.owner,self.task.pk,self.task.version,'DO NOT STORE')
        before=Activity.objects.count()
        self.watch.sample()
        self.assertEqual(before,Activity.objects.count())
        info=json.dumps(self.watch.report(True))
        for word in ('OTHER ROOT','REMOVED','NOT SHARED','INTERNAL','DO NOT STORE','VERIFIED SUMMARY','hidden activity text'):
            self.assertNotIn(word,info)
        raw=self.ledger.read_text('utf8')
        for s in (self.task.title,self.owner.username,'DO NOT STORE',self.base.title):
            self.assertNotIn(s,raw)
        with patch.object(observer,'commit',side_effect=AssertionError):
            self.watch.sample()
            observer.Observer(self.path,self.ledger).sample()

    def test_frozen_predictions_and_subsequent_link(self):
        self.watch.sample()
        i=str(self.task.pk)
        first=self.watch.frame[1]['first'][i]
        self.assertEqual(first['picks'][0]['source'],self.base.pk)
        self.assertEqual(first['observed'],{})
        SolutionLink.objects.create(task=self.task,result=self.result,actor=self.owner,reason='test')
        work.record(self.task,self.owner,'changed source')
        self.watch.sample()
        saved=self.watch.frame[1]['first'][i]
        self.assertEqual(saved['picks'],first['picks'])
        self.assertGreater(saved['observed'][str(self.base.pk)],first['revision'])
        self.assertEqual(first['observed'],{})
        restarted=observer.Observer(self.path,self.ledger)
        restarted.sample()
        self.assertEqual(restarted.report(True),self.watch.report(True))
        work.change(self.task,self.owner,'review',state='review')
        restarted.sample()
        r=restarted.report(True)
        self.assertIn(self.task.pk,r['rounds'][-2]['moved'])
        self.assertEqual(r['rounds'][-1]['focus'],self.task.pk)
        self.assertEqual(next(t for t in r['tasks'] if t['id']==self.task.id)['first'],'working')

    def test_existing_link_excluded_and_no_retroactive_credit(self):
        SolutionLink.objects.create(task=self.task,result=self.result,actor=self.owner,reason='pre-existing')
        self.watch.sample()
        first=self.watch.frame[1]['first'][str(self.task.pk)]
        self.assertIn(self.base.pk,first['original'])
        self.assertNotIn(self.base.pk,[p['source'] for p in first['picks']])
        fresh=Brick.objects.create(parent=self.root,title='Improve map labels again',reuse=self.result)
        work.record(fresh,self.owner,'new task')
        self.watch.sample()
        row=next(t for t in self.watch.report(True)['tasks'] if t['id']==fresh.pk)
        self.assertEqual(row['newLinks'],[])
        self.assertEqual(row['links'],[self.base.pk])
        self.assertGreater(row['since'],first['revision'])

    def test_failure_never_erases_ledger_or_claims_live(self):
        self.watch.sample()
        raw=self.ledger.read_bytes()
        self.watch.checked=0
        self.assertFalse(self.watch.report()['live'])
        self.watch.failed=True
        self.assertEqual(self.watch.report(True),{'live':False})
        older=observer.read_board(self.path)
        older['revision']-=1
        with self.assertRaises(ValueError):
            observer.update(self.watch.frame[1],older,'before')
        self.assertEqual(self.ledger.read_bytes(),raw)

    @override_settings(PUBLIC_ORIGIN='https://example.test', ALLOWED_HOSTS=['example.test', 'testserver'])
    def test_private_only(self):
        self.assertFalse(observer.enabled())
        # A wrong host fails at the proxy boundary. Exercise the observer on the
        # configured origin as well, or that earlier rejection hides a regression.
        self.assertEqual(self.client.get('/observer/data/', secure=True).status_code,400)
        for path in ('/observer/', '/observer/data/'):
            self.assertEqual(self.client.get(path, secure=True, HTTP_HOST='example.test').status_code,404)

    def test_blind_comparison_staff_reveal_and_freeze(self):
        self.watch.sample()
        key=str(self.task.pk)
        with patch.object(observer, '_monitor', self.watch):
            hidden=self.client.get('/observer/data/').json()
            self.assertTrue(hidden['paired'])
            self.assertNotIn('comparison', hidden)
            expanded=self.client.get('/observer/data/?show=1').json()['comparison']
            case=expanded['cases'][key]
            self.assertEqual(expanded['scored'], 0)
            for arm in ('graph', 'chimera'):
                self.assertEqual(case[arm]['source'], self.base.pk)
            self.client.force_login(self.other)
            self.assertEqual(self.client.get('/observer/data/?show=1').status_code, 404)
        raw=self.watch.pairpath.read_text('utf8')
        for s in (self.base.title, self.task.title, self.owner.username, 'NOT SHARED', 'INTERNAL'):
            self.assertNotIn(s,raw)
        self.task.title='New title should not change predictions'
        self.task.save()
        SolutionLink.objects.create(task=self.task,result=self.result,actor=self.owner,reason='test')
        work.record(self.task,self.owner,'new link')
        self.watch.sample()
        score=self.watch.report(True)['comparison']
        self.assertEqual((score['scored'],score['graph'],score['chimera']), (1,1,1))
        self.assertEqual(score['cases'][key],{**case,'later':[self.base.pk]})
        restart=observer.Observer(self.path,self.ledger)
        with patch.object(observer.comparison,'forecast',side_effect=AssertionError):
            restart.sample()
            self.assertEqual(score,restart.report(True)['comparison'])

    def test_new_comparison_does_not_inherit_the_earlier_guess(self):
        self.watch.sample()
        SolutionLink.objects.create(task=self.task,result=self.result,actor=self.owner,reason='old')
        work.record(self.task,self.owner,'already known on launch')
        self.watch.sample()
        self.watch.pairpath.unlink()
        old=self.ledger.read_bytes()
        new=observer.Observer(self.path,self.ledger)
        new.sample()
        first=new.report(True)['comparison']
        key=str(self.task.pk)
        self.assertGreater(first['baseline'], new.report()['baseline'])
        self.assertIsNone(first['cases'][key]['graph'])
        self.assertIsNone(first['cases'][key]['chimera'])
        self.assertEqual(first['scored'], 0)
        self.assertEqual(self.ledger.read_bytes(),old)
        self.assertEqual(new.frame[1]['first'][key]['picks'][0]['source'], self.base.pk)

    def test_bad_pair_file_fails_closed_without_stopping_graph(self):
        self.watch.pairpath.write_text('{invalid', encoding='utf8')
        self.watch.sample()
        self.assertTrue(self.watch.report()['live'])
        self.assertFalse(self.watch.report()['paired'])
        self.assertNotIn('comparison', self.watch.report(True))
        self.assertEqual(self.watch.pairpath.read_text('utf8'),'{invalid')
        self.watch.pairpath.unlink()
        self.watch.sample()
        self.assertTrue(self.watch.report()['paired'])
