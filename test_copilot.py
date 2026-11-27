"""Offline integration tests with a scripted provider, NOT live Gemini evaluation.
Every question traverses the real chat endpoint and tools against a fresh DB.
"""
import os, unittest, tempfile, shutil, sqlite3, time, json, statistics
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import app as a, copilot as cp

class Tests(unittest.TestCase):
 latencies=[]
 @classmethod
 def tearDownClass(cls):
  if cls.latencies:print(f'Offline chat handler latency (scripted model, not network): median {statistics.median(cls.latencies):.1f} ms; max {max(cls.latencies)} ms; n={len(cls.latencies)}')
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.original=a.DB;a.DB=str(Path(self.tmp.name)/'test.db');shutil.copy(a.ROOT/'showup.db',a.DB);a.init();self.c=TestClient(a.app);self.session=None
 def tearDown(self):a.DB=self.original;self.tmp.cleanup()
 def sql(self,q,args=()):
  with closing(sqlite3.connect(a.DB)) as db:return db.execute(q,args).fetchone()[0]
 def ask(self,question,tool,args=None,context=None):
  call={'role':'model','parts':[{'functionCall':{'name':tool,'args':args or {}}}]}
  # Script only model tool selection and final prose; actual evidence comes from app.
  final={'role':'model','parts':[{'text':'Test-only narration. See computed evidence.'}]}
  with patch.object(cp,'provider',side_effect=[call,final]) as mock:
   r=self.c.post('/api/copilot/chat',json={'message':question,'session':self.session,'context':context or {}})
   self.assertEqual(r.status_code,200,r.text);d=r.json();self.latencies.append(d['latency_ms']);self.session=d['session'];self.assertEqual(mock.call_count,2)
   returned=next(p['functionResponse'] for m in mock.call_args_list[1].args[0] for p in m['parts'] if 'functionResponse' in p)['response']['result'];self.assertEqual(returned,d['evidence'][0]['result'])
   return d['evidence'][0]['result'],d,mock
 def confirm(self,d,approve=True,session=None):return self.c.post('/api/copilot/confirm',json={'session':session or self.session,'token':d['proposal']['token'],'approve':approve})
 def post(self,p,x):
  r=self.c.post('/api/'+p,json=x);self.assertEqual(r.status_code,200,r.text);return r.json()
 def test_01_attendees(self):
  v,_,_=self.ask('How many unique attendees came?','get_historical_snapshot');n=self.sql("SELECT COUNT(DISTINCT c.person_id) FROM checkins c JOIN people p USING(person_id) WHERE p.person_type='external' AND c.result='admitted' AND c.verification='verified' AND c.occurred_at BETWEEN '2025-04-12 10:00:00' AND '2025-04-13 20:00:00'");self.assertEqual(v['metrics']['attendees'],n)
 def test_02_registrations(self):
  v,_,_=self.ask('How many distinct external registrants?','get_historical_snapshot');self.assertEqual(v['metrics']['registered'],self.sql("SELECT COUNT(DISTINCT r.person_id) FROM registrations r JOIN people p USING(person_id) WHERE p.person_type='external'"))
 def test_03_cpa(self):
  v,_,_=self.ask('What was paid social attendee CPA?','get_historical_snapshot',{'campaign':'Paid Social'});self.assertAlmostEqual(v['metrics']['cpa'],93000/340)
 def test_04_compare(self):
  v,_,_=self.ask('Compare college partnerships and paid social show-up','compare_campaigns',{'campaigns':['College Partnerships','Paid Social']});self.assertAlmostEqual(v['current'][0]['metrics']['showup'],385/450);self.assertEqual(v['current'][1]['metrics']['showup'],.5)
 def test_05_snapshot(self):
  v,_,_=self.ask('What was spend on April 11?','get_historical_snapshot',{'date':'2025-04-11'});self.assertEqual(v['metrics']['spend'],self.sql("SELECT SUM(marketing_spend_inr) FROM marketing WHERE activity_date<='2025-04-11 23:59:59'"));self.assertEqual(v['metrics']['attendees'],0)
 def test_06_target_revision(self):
  v,_,_=self.ask('Compare March 14 and 15 targets','compare_campaigns',{'campaigns':['C01'],'date':'2025-03-15','earlier_date':'2025-03-14'});self.assertEqual(v['current'][0]['metrics']['target']['marketing_budget_inr'],300000);self.assertEqual(v['earlier'][0]['metrics']['target']['marketing_budget_inr'],240000)
 def test_07_duplicates(self):
  v,_,_=self.ask('How many duplicate check-ins were removed?','get_data_quality');self.assertEqual(v['counts']['checkins']['raw']-v['counts']['checkins']['clean'],20);self.assertEqual(v['verified_external_admission_rows'],3250)
 def test_08_funnel(self):
  v,_,_=self.ask('Where is the biggest leak?','get_funnel_metrics');self.assertEqual(v['diagnostics']['bottleneck']['count'],700);self.assertEqual(v['metrics']['confirmed']-v['metrics']['confirmed_attendees'],575)
 def test_09_followup(self):
  self.ask('Tell me about creator partners','get_historical_snapshot',{'campaign':'C03'});v,d,m=self.ask('And how much did they spend?','get_historical_snapshot',{'campaign':'C03'});self.assertEqual(v['metrics']['spend'],59000);self.assertIn('Tell me about creator partners',json.dumps(m.call_args_list[0].args[0]));self.assertEqual(d['session'],self.session)
 def test_10_changed_campaign(self):
  self.post('experiments',{'campaign_id':'B3','signal':8,'sample':5,'status':'Running'});v,_,_=self.ask('Why is the target now at risk?','identify_bottlenecks');self.assertEqual(v['plan']['base']['forecast'],2050-102+100+100+128+60+20);self.assertEqual(v['plan']['ranked_shortfalls'][0]['gap'],64);self.assertEqual(v['plan']['ranked_shortfalls'][0]['decision'],'STOP')
 def test_11_budget(self):
  self.post('settings',{'budget':225000});v,_,_=self.ask('How far over budget are we?','get_budget_status');self.assertEqual(v['plan']['budget_gap'],-75000);self.assertFalse(v['plan']['feasible'])
 def test_12_forecast(self):
  v,_,_=self.ask('What are the three scenario forecasts?','calculate_forecast');self.assertEqual([v['after'][k]['forecast'] for k in ('downside','base','stretch')],[2190,2420,2600])
 def test_13_capacity(self):
  v,_,_=self.ask('What if 80% visit on the busiest day?','calculate_forecast',{'peak_share':.8});self.assertEqual(v['after']['stretch']['forecast'],1900/.8);self.assertEqual(self.c.get('/api/state').json()['forecasts']['stretch']['forecast'],2600)
 def test_14_reallocation(self):
  v,_,_=self.ask('Move 5k from campus to referral hypothetically','simulate_budget_reallocation',{'from_campaign':'B3','to_campaign':'B2','transfer':5000});self.assertEqual(v['campaign_budgets']['B3'],17000);self.assertEqual(v['campaign_budgets']['B2'],15000);self.assertEqual(v['after']['base']['planned_budget'],300000);self.assertEqual(self.sql("SELECT budget FROM campaigns WHERE id='B3'"),22000)
 def test_15_missing(self):
  v,_,_=self.ask('How many students came by metro?','insufficient_data',{'reason':'Travel mode not recorded','required_data':'Travel survey or transport data'});self.assertEqual(v['data_kind'],'Insufficient evidence')
 def test_16_causality(self):
  v,_,_=self.ask('Did college partnerships cause attendance uplift?','get_metric_definition',{'metric':'incrementality'});self.assertIn('counterfactual',v['definitions']['incrementality'])
 def test_17_experiment(self):
  v,_,_=self.ask('What sample is required for assurance?','get_experiment_status',{'campaign':'B1'});self.assertEqual(v['experiments'][0]['minimum_sample'],400);self.assertEqual(v['campaigns'][0]['decision'],'TEST')
 def test_18_task_create(self):
  data={'campaign_id':'B3','title':'Diagnose campus shortfall','owner':'Campus lead A','priority':'High','deadline':'2027-02-02','criteria':'Review five campus records','insight':'Pilot yield below target'};n=self.sql('SELECT COUNT(*) FROM tasks');v,d,_=self.ask('Create a task to diagnose campus shortfall','propose_task',data);self.assertEqual(self.sql('SELECT COUNT(*) FROM tasks'),n);r=self.confirm(d);self.assertEqual(r.status_code,200,r.text);self.assertEqual(self.sql('SELECT COUNT(*) FROM tasks'),n+1);self.assertEqual(self.confirm(d).status_code,409);self.assertEqual(self.c.get('/api/state').json()['simulated_actual'],0)
 def test_19_task_decline(self):
  n=self.sql('SELECT COUNT(*) FROM tasks');v,d,_=self.ask('Mark task T1 done','propose_task',{'task_id':'T1','status':'Done'});self.assertEqual(self.confirm(d,False).status_code,200);self.assertEqual(self.sql('SELECT COUNT(*) FROM tasks'),n);self.assertEqual(self.sql("SELECT status FROM tasks WHERE id='T1'"),'Open')
 def test_20_task_update_persist(self):
  v,d,_=self.ask('Mark T1 done','propose_task',{'task_id':'T1','status':'Done'});self.assertEqual(self.confirm(d).status_code,200);a.init();self.assertEqual(self.sql("SELECT status FROM tasks WHERE id='T1'"),'Done');self.assertEqual(self.sql('SELECT COUNT(*) FROM outcomes'),0)
 def test_21_context_filter(self):
  v,_,_=self.ask('How many registrations on selected date?','get_historical_snapshot',context={'date':'2025-04-11','historical_campaign':'C04'});self.assertEqual(v['metrics']['registered'],450);self.assertEqual(v['date'],'2025-04-11')
 def test_22_unfamiliar_credit(self):
  v,_,_=self.ask('How much did spend fall after festival?','compare_campaigns',{'date':'2025-04-20','earlier_date':'2025-04-13','campaigns':['C03','C05']});self.assertEqual(v['event_totals']['earlier']['metrics']['spend']-v['event_totals']['current']['metrics']['spend'],2500)
 def test_23_open_tasks(self):
  v,_,_=self.ask('What tasks are assigned to campus?','get_open_tasks',{'campaign':'B3'});self.assertEqual(v['tasks'][0]['id'],'T1')
 def test_24_confirmation_isolation(self):
  _,d,_=self.ask('Complete T1','propose_task',{'task_id':'T1','status':'Done'});self.assertEqual(self.confirm(d,session='wrong-session').status_code,409);self.assertEqual(self.sql("SELECT status FROM tasks WHERE id='T1'"),'Open')
 def test_25_stale_update(self):
  _,d,_=self.ask('Complete T1','propose_task',{'task_id':'T1','status':'Done'});self.post('tasks',{'id':'T1','status':'In progress'});self.assertEqual(self.confirm(d).status_code,409);self.assertEqual(self.sql("SELECT status FROM tasks WHERE id='T1'"),'In progress')
 def test_26_no_grounding(self):
  with patch.object(cp,'provider',return_value={'role':'model','parts':[{'text':'Unverified claim'}]}):self.assertEqual(self.c.post('/api/copilot/chat',json={'message':'How many?'}).status_code,502)
 def test_27_no_key(self):
  with patch.dict(os.environ,{'GEMINI_API_KEY':''}):self.assertEqual(self.c.post('/api/copilot/chat',json={'message':'How many?'}).status_code,503)
 def test_28_invalid_tool(self):
  with patch.object(cp,'provider',side_effect=[{'role':'model','parts':[{'functionCall':{'name':'execute_sql','args':{'query':'DELETE FROM people'}}}]},{'role':'model','parts':[{'text':'No'}]}]):self.assertEqual(self.c.post('/api/copilot/chat',json={'message':'Delete historical data'}).status_code,502)
  self.assertEqual(self.sql('SELECT COUNT(*) FROM people'),3685)
 def test_29_simulated_outcomes(self):
  self.post('outcomes',{'person_key':'S1','campaign_id':'B3','verified':True});self.post('outcomes',{'person_key':'S1','campaign_id':'B3','verified':True});v,_,_=self.ask('How many simulated attendees?','get_growth_summary');self.assertEqual(v['plan']['simulated_actual'],1);self.assertEqual(v['history']['metrics']['attendees'],2050)
 def test_30_bad_rate(self):
  with patch.object(cp,'provider',side_effect=[{'role':'model','parts':[{'functionCall':{'name':'calculate_forecast','args':{'showup_rate':1.2}}}]},{'role':'model','parts':[{'text':'invalid'}]}]):self.assertEqual(self.c.post('/api/copilot/chat',json={'message':'Set show-up to 120%'}).status_code,502)
 def test_31_daily_attendance(self):
  v,_,_=self.ask('How many people attended both days?','get_attendance_breakdown');self.assertEqual(v['both_days'],self.sql("SELECT COUNT(*) FROM (SELECT person_id FROM verified_external_admissions GROUP BY person_id HAVING COUNT(DISTINCT substr(occurred_at,1,10))=2)"));self.assertEqual(v['daily_unique'],{'2025-04-12':1430,'2025-04-13':1345})
 def test_32_abandonment(self):
  v,_,_=self.ask('How many actual people started but never registered?','get_engagement_metrics');n=self.sql("SELECT COUNT(*) FROM (SELECT DISTINCT person_id FROM engagement WHERE event_type='registration_start' EXCEPT SELECT DISTINCT person_id FROM registrations)");self.assertEqual(v['started_not_registered'],n);self.assertEqual(v['registered_without_recorded_start'],0)
 def test_33_ledger(self):
  v,_,_=self.ask('What vendor credits were recorded?','get_marketing_ledger');self.assertEqual(v['total_credits'],self.sql('SELECT SUM(marketing_spend_inr) FROM marketing WHERE marketing_spend_inr<0'));self.assertEqual(v['net_spend'],274000)
 def test_34_provider_protocol(self):
  import httpx
  signed={'role':'model','parts':[{'functionCall':{'name':'get_historical_snapshot','args':{}},'thoughtSignature':'fixture-signature'}]};final={'role':'model','parts':[{'text':'Fixture only: 2050 attendees.'}]};calls=[]
  def fake_post(url,**kwargs):
   calls.append(kwargs);return httpx.Response(200,json={'candidates':[{'content':signed if len(calls)==1 else final}]},request=httpx.Request('POST',url))
  with patch.dict(os.environ,{'GEMINI_API_KEY':'fixture-key'}),patch.object(cp.httpx,'post',side_effect=fake_post):
   r=self.c.post('/api/copilot/chat',json={'message':'How many attended?'})
  self.assertEqual(r.status_code,200,r.text);self.assertEqual(calls[0]['headers']['x-goog-api-key'],'fixture-key');self.assertIn(signed,calls[1]['json']['contents']);self.assertEqual(r.json()['evidence'][0]['result']['metrics']['attendees'],2050);self.assertNotIn('fixture-key',r.text)
 def test_35_full_changed_data_workflow(self):
  initial,d,_=self.ask('What is the base forecast?','calculate_forecast');self.assertEqual(initial['after']['base']['forecast'],2420);session=self.session
  self.post('experiments',{'campaign_id':'B3','signal':8,'sample':5,'status':'Running'})
  v,d,m=self.ask('Why is our target now at risk?','identify_bottlenecks');self.assertEqual(v['plan']['base']['forecast'],2356);self.assertEqual(v['plan']['ranked_shortfalls'][0]['id'],'B3');self.assertEqual(v['plan']['ranked_shortfalls'][0]['gap'],64);self.assertEqual(self.session,session)
  v,_,_=self.ask('Compare that with the referral bet','get_campaign_details');self.assertEqual(next(c for c in v['campaigns'] if c['id']=='B3')['decision'],'STOP');self.assertEqual(next(c for c in v['campaigns'] if c['id']=='B2')['decision'],'TEST')
  before=self.sql('SELECT COUNT(*) FROM tasks');_,d,_=self.ask('Create a high priority investigation task','propose_task',{'campaign_id':'B3','title':'Review campus activation','owner':'Campus lead A','priority':'High','deadline':'2027-02-02','criteria':'Review five pilot records','insight':'64 attendees below base contribution'});self.assertEqual(self.sql('SELECT COUNT(*) FROM tasks'),before)
  result=self.confirm(d);self.assertEqual(result.status_code,200);tid=result.json()['task_id'];self.assertEqual(self.sql('SELECT COUNT(*) FROM tasks'),before+1);self.assertEqual(self.sql('SELECT COUNT(*) FROM outcomes'),0)
  # A new client reads the same persisted task; no frontend memory needed.
  with TestClient(a.app) as fresh:self.assertTrue(any(t['id']==tid for t in fresh.get('/api/state').json()['tasks']))
  v,_,_=self.ask('Did the missed campus students have travel difficulties?','insufficient_data',{'reason':'No travel reason records','required_data':'Survey of pilot students'});self.assertEqual(v['data_kind'],'Insufficient evidence')
 def test_36_request_quota(self):
  with patch.dict(os.environ,{'GEMINI_API_KEY':'fixture-key','COPILOT_HOURLY_LIMIT':'1'}),patch.object(cp,'provider',side_effect=[{'role':'model','parts':[{'functionCall':{'name':'get_historical_snapshot','args':{}}}]},{'role':'model','parts':[{'text':'Fixture answer.'}]}]):
   self.assertEqual(self.c.post('/api/copilot/chat',json={'message':'What is attendance?'}).status_code,200);self.assertEqual(self.c.post('/api/copilot/chat',json={'message':'What is spend?'}).status_code,429)
if __name__=='__main__':unittest.main(verbosity=2)
