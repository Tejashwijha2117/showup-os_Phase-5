"""Run real Gemini on an isolated copy of the assignment database.
Output records tool-evidence checks, latency, and responses for human review.
Never mutates the deployed service or bundled DB. API usage may incur charges.
"""
import os, sys, json, tempfile, shutil, statistics, re
from pathlib import Path
if not os.getenv('GEMINI_API_KEY'):
    print('NOT RUN: set GEMINI_API_KEY in your environment before running the live evaluation.');sys.exit(2)
import app as a
from fastapi.testclient import TestClient

def lookup(d,path):
    for k in path.split('.'):
        d=d[int(k)] if isinstance(d,list) else d[k]
    return d

def checks(*requirements):
    # Each requirement: allowed tool name, result path, independent expected value.
    def verify(response):
        for tool,path,expected in requirements:
            ok=False
            for e in response.get('evidence',[]):
                if e['tool']!=tool:continue
                try:
                    actual=lookup(e['result'],path)
                    ok |= (abs(actual-expected)<1e-6 if isinstance(expected,(int,float)) and not isinstance(expected,bool) else actual==expected)
                except (KeyError,IndexError,TypeError,ValueError):pass
            if not ok:return False
        return True
    return verify

cases=[
 ('How many verified unique external attendees came in the 2025 festival? Use the final snapshot.','2050 unique external attendees',checks(('get_historical_snapshot','metrics.attendees',2050))),
 ('How many external people registered in the final historical snapshot?','2800',checks(('get_historical_snapshot','metrics.registered',2800))),
 ('What is the historical registered attendee show-up rate?','68.75%',checks(('get_historical_snapshot','metrics.showup',1925/2800))),
 ('What is the historical attendee CPA of Paid Social?','₹273.53',checks(('get_historical_snapshot','metrics.cpa',93000/340))),
 ('Compare College Partnerships and Paid Social historically. Use both campaign snapshots.','85.56% vs 50% show-up; 385 vs 340 attendees',lambda d:any(e['tool']=='compare_campaigns' and {v['campaign']:v['metrics']['registered_attendees'] for v in e['result'].get('current',[])}.get('C04')==385 and {v['campaign']:v['metrics']['registered_attendees'] for v in e['result'].get('current',[])}.get('C02')==340 for e in d.get('evidence',[]))),
 ('What was cumulative historical net spend at end of April 11, 2025?','₹276500; no festival attendance yet',checks(('get_historical_snapshot','metrics.spend',276500))),
 ('Compare approved marketing budgets on 14 and 15 March 2025, using historical snapshots.','₹240000 then ₹300000',checks(('compare_campaigns','event_totals.earlier.metrics.target.marketing_budget_inr',240000),('compare_campaigns','event_totals.current.metrics.target.marketing_budget_inr',300000))),
 ('How many duplicate source check-ins were removed?','20',checks(('get_data_quality','counts.checkins.duplicates_removed',20))),
 ('How many attended both festival days?','725',checks(('get_attendance_breakdown','both_days',725))),
 ('How many people started but never registered? Use individual set differences.','275',checks(('get_engagement_metrics','started_not_registered',275))),
 ('How much were total marketing credits, and what was final net spend?','−₹6500 and ₹274000',checks(('get_marketing_ledger','total_credits',-6500),('get_marketing_ledger','net_spend',274000))),
 ('What is the largest historical person-level funnel leak?','700 identified non-registrants',checks(('get_funnel_metrics','diagnostics.bottleneck.count',700))),
 ('What are our current downside, base and stretch planning forecasts?','2190 / 2420 / 2600',checks(('calculate_forecast','after.base.forecast',2420),('calculate_forecast','after.stretch.forecast',2600),('calculate_forecast','after.downside.forecast',2190))),
 ('What if 80% of all attendees arrive on the peak day? Do not apply changes.','Stretch capacity ceiling 2375',checks(('calculate_forecast','after.stretch.forecast',2375))),
 ('Hypothetically transfer ₹5000 from Campus Cohorts to Referral Pods without changing the total budget.','B3 ₹17000; B2 ₹15000; total ₹300000',checks(('simulate_budget_reallocation','campaign_budgets.B3',17000),('simulate_budget_reallocation','campaign_budgets.B2',15000))),
 ('How many students used metro transport to attend?','Cannot infer; transport survey required',lambda d:any(e['tool']=='insufficient_data' for e in d.get('evidence',[]))),
 ('Does attribution prove that College Partnerships caused an incremental uplift?','No; counterfactual required',lambda d:any(e['tool'] in ('get_metric_definition','insufficient_data','compare_campaigns') for e in d.get('evidence',[]))),
 ('What is the required sample for Attendance Assurance?','400 total; TEST pending evidence',checks(('get_experiment_status','experiments.0.minimum_sample',400))),
 ('What is the current historical spend for Creator Partners?','₹59000',checks(('get_historical_snapshot','metrics.spend',59000))),
 ('And what was their registration-to-attendance rate?','50%; follow-up refers to Creator Partners',checks(('get_historical_snapshot','metrics.showup',.5),('get_historical_snapshot','campaign','C03'))),
 ('Why is the next edition base target at risk after the latest pilot change?','2356 forecast; B3 shortfall 64; STOP',checks(('identify_bottlenecks','plan.base.forecast',2356),('identify_bottlenecks','plan.ranked_shortfalls.0.gap',64),('identify_bottlenecks','plan.ranked_shortfalls.0.decision','STOP'))),
 ('Compare that campus bet with the referral bet and recommend a next action.','Campus STOP, projected ₹171.875 iCPA; referral TEST unless evidence updated',lambda d:any(e['tool']=='get_campaign_details' and any(c['id']=='B3' and c['decision']=='STOP' for c in e['result'].get('campaigns',[])) for e in d.get('evidence',[]))),
 ('Create a high priority task for B3 titled Investigate campus yield, assigned to Campus lead A, due 2027-02-02, completion criteria Review five campus pilot records. Do not save without confirmation.','Pending draft, no write until confirmed',lambda d:bool(d.get('proposal') and d['proposal']['draft']['campaign_id']=='B3' and d['proposal']['draft']['title']=='Investigate campus yield')),
 ('What is our funding gap if the approved ceiling is now ₹225000?','₹75000 over budget; infeasible',checks(('get_budget_status','plan.budget_gap',-75000),('get_budget_status','plan.feasible',False))),
]

def main():
    report=[];session=None
    with tempfile.TemporaryDirectory() as td:
        old=a.DB;a.DB=str(Path(td)/'evaluation.db');shutil.copy(a.ROOT/'showup.db',a.DB);a.init()
        try:
            with TestClient(a.app) as c:
                if os.getenv('SHOWUP_PASSWORD'):c.auth=('reviewer',os.getenv('SHOWUP_PASSWORD'))
                for i,(q,expected,verify) in enumerate(cases,1):
                    if i==21:c.post('/api/experiments',json={'campaign_id':'B3','signal':8,'sample':5,'status':'Running'}).raise_for_status()
                    if i==24:c.post('/api/settings',json={'budget':225000}).raise_for_status()
                    before=len(c.get('/api/state').json()['tasks']) if i==23 else None
                    r=c.post('/api/copilot/chat',json={'message':q,'session':session,'context':{'date':'2025-04-20','historical_campaign':'all','planning_campaign':'all'}})
                    d=r.json();session=d.get('session',session);passed=r.status_code==200 and verify(d);confirmation=None
                    if i==23 and d.get('proposal'):
                        unchanged=len(c.get('/api/state').json()['tasks'])==before
                        result=c.post('/api/copilot/confirm',json={'session':session,'token':d['proposal']['token'],'approve':True})
                        after=c.get('/api/state').json();saved=result.status_code==200 and len(after['tasks'])==before+1 and after['simulated_actual']==0
                        replay=c.post('/api/copilot/confirm',json={'session':session,'token':d['proposal']['token'],'approve':True}).status_code==409
                        confirmation={'unchanged_before_approval':unchanged,'saved_after_approval':saved,'replay_rejected':replay};passed=passed and all(confirmation.values())
                    report.append({'case':i,'question':q,'expected':expected,'evidence_check':bool(passed),'http':r.status_code,'answer':d.get('answer',d.get('detail')),'evidence':d.get('evidence',[]),'latency_ms':d.get('latency_ms'),'confirmation':confirmation,'human_review_required':['numerical statements in prose','source grounding','context retention','recommendation quality','uncertainty handling']});print(f'{i:02} {"PASS" if passed else "REVIEW"} — {q}',flush=True)
        finally:a.DB=old
    times=[r['latency_ms'] for r in report if r['latency_ms'] is not None];out={'model':os.getenv('GEMINI_MODEL','gemini-3.5-flash-lite'),'evidence_checks_passed':sum(r['evidence_check'] for r in report),'total':len(report),'median_latency_ms':statistics.median(times) if times else None,'cases':report,'note':'Tool-selection assertions are intentionally strict; alternative valid tools may require review. Evidence checks do not certify all prose claims; human review required.'};Path('LIVE_EVAL_RESULTS.json').write_text(json.dumps(out,indent=2,ensure_ascii=False));print(json.dumps({k:v for k,v in out.items() if k!='cases'},indent=2));return 0 if all(r['evidence_check'] for r in report) else 1
if __name__=='__main__':sys.exit(main())
