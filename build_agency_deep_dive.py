#!/usr/bin/env python3
"""Build the agency tab from existing USAspending CSVs. No network requests.
Usage: python3 build_agency_deep_dive.py
Keeps exact award keys and legal recipients; never rolls orders into IDV totals.
"""
import base64, collections, csv, datetime, gzip, hashlib, json, pathlib, re
ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / 'data'
DEPTS = {'069':'DOT','086':'HUD','014':'Interior','070':'DHS'}
NAMES = {'DOT':'Department of Transportation','HUD':'Department of Housing and Urban Development','Interior':'Department of the Interior','DHS':'Department of Homeland Security'}
START, END = '2016-12-16', '2026-12-15'
def date(s):
    s=(s or '')[:10]
    try: return datetime.date.fromisoformat(s).isoformat()
    except ValueError: return None
def number(s):
    try:
        n=float(s)
        return n if abs(n)<999999999999 else None
    except (TypeError,ValueError): return None
def dept(code,name):
    return DEPTS.get((code or '').zfill(3)) or next((k for k,v in NAMES.items() if v.lower()==(name or '').lower()), None)
def classify(r):
    d=r.get('prime_award_base_transaction_description','').lower(); p=r.get('product_or_service_code_description','').lower()
    # The boilerplate 'IT AND TELECOM' prefix is not evidence of network work.
    clean_psc=re.sub(r'^it and telecom(?:munications)?\s*[-:]?\s*','',p).replace('other it and telecommunications','')
    text=d+' '+clean_psc
    themes=[('Cybersecurity',r'cyber|security operations|zero trust|information assurance|\brmf\b'),('End-user & service desk',r'help.?desk|service desk|desktop|end.user|seat management'),('Network & telecom',r'network|telecom|\bwan\b|\blan\b|circuit|wireless'),('Cloud & hosting',r'cloud|hosting|data cent[er]+|\biaas\b|\bpaas\b'),('Application services',r'application|software develop|devsecops|\bdevops\b|programming|modernization'),('Data & analytics',r'analytics|data (management|science|warehouse|processing)|database'),('IT advisory & program support',r'program management|advisory|consult|strategic planning')]
    service=next((name for name,pat in themes if re.search(pat,text)), 'Other IT / unclear')
    explicit=bool(re.search(r'managed services?|help.?desk|service desk|desktop support|end.user support|seat management|network (operations|support|maintenance)|security operations|system[s]? administration|infrastructure (support|operations)|it (operations|support)|information technology support|hosting|cloud services?|operations and maintenance|\bo\s*&\s*m\b|sustainment', d))
    psc_service=bool(re.search(r'(it and telecom|it and telecommunications|information technology).*(support|operations|hosting|service delivery)',p))
    product=bool(re.search(r'license|subscription|hardware|equipment|renewal of software',d)) and not explicit
    if service=='Other IT / unclear' and (explicit or psc_service): service='Enterprise IT operations'
    if product: service='Products / licenses (review)'
    return service, ('Description evidence' if explicit else 'PSC support evidence' if psc_service and not product else 'Broader IT context')
def build():
    if not (DATA/'contracts_PrimeAwardSummaries.csv').exists():
        raise FileNotFoundError('Existing award CSVs are required. Restore your local data folder or run pull.py before building the agency tab.')
    old=json.loads((DATA/'data.json').read_text())['meta']; unique={}; duplicates=0; source_rows=0; files=[]
    for fn in ['contracts_PrimeAwardSummaries.csv','idvs_PrimeAwardSummaries.csv']:
        path=DATA/fn
        if not path.exists(): continue
        files.append({'file':fn,'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        with path.open(newline='',encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                source_rows+=1
                a=dept(r.get('awarding_agency_code'),r.get('awarding_agency_name')); fund=dept(r.get('funding_agency_code'),r.get('funding_agency_name'))
                if not (a or fund): continue
                key=r.get('contract_award_unique_key')
                if not key: raise ValueError('Missing unique award key; refusing synthetic merge')
                if key in unique:
                    duplicates+=1
                    if (r.get('last_modified_date') or '') <= (unique[key].get('last_modified_date') or ''): continue
                unique[key]=r
    rows=[]
    for key,r in sorted(unique.items()):
        service,evidence=classify(r); idv=r.get('award_or_idv_flag','').upper()=='IDV' or bool(r.get('idv_type_code'))
        start=date(r.get('award_base_action_date')) or date(r.get('period_of_performance_start_date'))
        if start and start>END: continue
        rows.append(dict(key=key,piid=r.get('award_id_piid'),kind='Vehicle' if idv else 'Contract / order',type=r.get('idv_type') if idv else r.get('award_type'),vendor=r.get('recipient_name') or 'Unknown recipient',vendorKey=r.get('recipient_uei') or r.get('recipient_duns') or 'NAME:'+r.get('recipient_name',''),parentVendor=r.get('recipient_parent_name'),uei=r.get('recipient_uei'),agency=dept(r.get('awarding_agency_code'),r.get('awarding_agency_name')),fundAgency=dept(r.get('funding_agency_code'),r.get('funding_agency_name')),awarding=r.get('awarding_agency_name'),funding=r.get('funding_agency_name'),bureau=r.get('awarding_sub_agency_name'),fundBureau=r.get('funding_sub_agency_name'),office=r.get('awarding_office_name'),fundOffice=r.get('funding_office_name'),start=start,performanceStart=date(r.get('period_of_performance_start_date')),currentEnd=date(r.get('period_of_performance_current_end_date')),potentialEnd=date(r.get('period_of_performance_potential_end_date')),orderingEnd=date(r.get('ordering_period_end_date')),latestAction=date(r.get('award_latest_action_date')),obligated=number(r.get('total_obligated_amount')),currentValue=number(r.get('current_total_value_of_award')),potentialValue=number(r.get('potential_total_value_of_award')),service=service,msp=evidence,description=r.get('prime_award_base_transaction_description',''),psc=r.get('product_or_service_code'),pscDescription=r.get('product_or_service_code_description'),naics=r.get('naics_code'),parent=r.get('parent_award_id_piid'),parentAgency=r.get('parent_award_agency_name'),solicitation=r.get('solicitation_identifier'),solicitationDate=date(r.get('solicitation_date')),procedure=r.get('solicitation_procedures') or 'Not reported',competition=r.get('extent_competed') or 'Not reported',setAside=r.get('type_of_set_aside') or 'Not reported',pricing=r.get('type_of_contract_pricing') or 'Not reported',offers=number(r.get('number_of_offers_received')),size=r.get('contracting_officers_determination_of_business_size') or 'Not reported',url=r.get('usaspending_permalink') or 'https://www.usaspending.gov/award/'+key,modified=r.get('last_modified_date')))
    contacts=json.loads((DATA/'contacts.json').read_text()) if (DATA/'contacts.json').exists() else []
    contacts=[x for x in contacts if x.get('department') in NAMES]
    payload={'meta':{'built':'2026-12-16','sourcePulled':old.get('pulled'),'sourceMin':old.get('min_value'),'windowStart':START,'windowEnd':END,'naics':['541511','541512','541513','541519'],'files':files,'sourceRows':source_rows,'duplicateRowsRemoved':duplicates,'uniqueRecords':len(rows),'defaultScope':'Award base date within ten-year window; contracts/orders only; awarding department; IT MSP candidates','limitations':['Existing contracts extract has a $1M API floor. No new minimum is applied here, but missing smaller awards cannot be recovered from this snapshot.','Only four IT NAICS are covered. MSP classification is a transparent heuristic, not a complete IT MSP census.','Source downloaded '+str(old.get('pulled'))+'; no new API pull or current leadership verification was performed.','Award summaries contain cumulative obligations, not annual spending or cash paid. Current values and potential values include different option scopes.','Unique award keys are counted once. Vehicles are separate from contracts/orders; no child-order money is added to parent vehicles.','End dates are latest recorded dates, not observed historical completion events or confirmed recompetes. 2026 is incomplete.','Distinct solicitation identifiers on awarded records are only a proxy. RFI/RFQ/RFP release counts and unsuccessful/cancelled notices are absent.','Recipient identities use UEI, then DUNS, then exact names. No speculative parent-company mergers.','Agency counts depend on awarding versus funding attribution; either-side view can overlap across agencies.','Default cohort uses award base dates in the decade; legacy awards can be included using the cohort control.']},'rows':rows,'contacts':contacts}
    target=DATA/'agency_deep_dive.json'; target.write_text(json.dumps(payload,separators=(',',':')),encoding='utf-8')
    template=ROOT/'agency-deep-dive.template.html'
    if template.exists():
        packed=base64.b64encode(gzip.compress(target.read_bytes(),compresslevel=9,mtime=0)).decode('ascii')
        (ROOT/'agency-deep-dive.html').write_text(template.read_text().replace('__AGENCY_DATA_GZIP_BASE64__',packed),encoding='utf-8')
    report={}
    for ag in NAMES:
        rr=[r for r in rows if r['agency']==ag and r['kind']=='Contract / order' and r['start'] and START<=r['start']<=END]
        report[ag]={'contracts':len(rr),'mspCandidates':sum(r['msp']!='Broader IT context' for r in rr),'obligations':round(sum(r['obligated'] or 0 for r in rr),2),'currentEnd2027':sum((r['currentEnd'] or '').startswith('2027') for r in rr),'potentialEnd2027':sum((r['potentialEnd'] or '').startswith('2027') for r in rr)}
    print(json.dumps({'output':str(target),'records':len(rows),'duplicatesRemoved':duplicates,'allITDecadeByAwarding':report},indent=2))
if __name__=='__main__': build()
