#!/usr/bin/env python3
"""
pull.py - Pull federal IT services contracts from USAspending.gov (the public
FPDS record) and build data/data.json for the Federal IT Competitor Map.

Usage:
    python3 pull.py                # full pull: request download, wait, build
    python3 pull.py --build-only   # rebuild data.json from the CSVs already in data/
    python3 pull.py --min 10000000 # change the value floor (default $1M)

No third-party packages required (Python 3.8+ standard library only).
"""
import argparse, csv, datetime as dt, io, json, os, re, sys, time, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
API = 'https://api.usaspending.gov/api/v2'
NAICS = ['541511', '541512', '541513', '541519']
CONTRACT_TYPES = ['A', 'B', 'C', 'D']
IDV_TYPES = ['IDV_A', 'IDV_B', 'IDV_B_A', 'IDV_B_B', 'IDV_B_C', 'IDV_C', 'IDV_D', 'IDV_E']
START = '2009-10-01'
NO_CAP = 999999999999.99

# ----------------------------------------------------------------------------
# 1. Download from USAspending
# ----------------------------------------------------------------------------
def api(path, body=None, timeout=120):
    req = urllib.request.Request(API + path, headers={'Content-Type': 'application/json', 'User-Agent': 'federal-it-map/1.0'})
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(req, data, timeout=timeout) as r:
        return json.loads(r.read())

def request_download(min_value, end, kind):
    """kind='contracts': contracts/orders, with the value floor applied by USAspending (on money obligated).
       kind='idvs': ordering vehicles, no floor (their obligations sit on the orders, so the floor is applied
       locally on ceiling or obligations instead)."""
    filters = {
        'time_period': [{'start_date': START, 'end_date': end}],
        'naics_codes': NAICS,
        'award_type_codes': CONTRACT_TYPES if kind == 'contracts' else IDV_TYPES,
    }
    if kind == 'contracts' and min_value > 0:
        filters['award_amounts'] = [{'lower_bound': min_value}]
    r = api('/download/awards/', {'filters': filters, 'columns': [], 'file_format': 'csv'})
    print('USAspending accepted the %s request: %s' % (kind, r['file_name']))
    return r['file_name'], r['file_url']

def wait_for(file_name):
    while True:
        s = api('/download/status?file_name=' + file_name, timeout=60)
        st = s.get('status')
        print('  status: %s  (%.0fs elapsed, %s rows)' % (st, float(s.get('seconds_elapsed') or 0), s.get('total_rows') or '?'))
        if st == 'finished':
            return s
        if st == 'failed':
            sys.exit('USAspending download failed: ' + str(s.get('message')))
        time.sleep(15)

def fetch_zip(file_url, kind):
    os.makedirs(DATA, exist_ok=True)
    dest = os.path.join(DATA, 'usaspending_%s.zip' % kind)
    print('Downloading', file_url)
    req = urllib.request.Request(file_url, headers={'User-Agent': 'federal-it-map/1.0'})
    with urllib.request.urlopen(req, timeout=600) as r, open(dest, 'wb') as f:
        got = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk); got += len(chunk)
            print('\r  %d MB' % (got >> 20), end='', flush=True)
    print()
    with zipfile.ZipFile(dest) as z:
        for n in z.namelist():
            if n.lower().endswith('.csv') and 'PrimeAwardSummaries' in n:
                z.extract(n, DATA)
                os.replace(os.path.join(DATA, n), os.path.join(DATA, '%s_PrimeAwardSummaries.csv' % kind))
                print('  extracted', n, '->', '%s_PrimeAwardSummaries.csv' % kind)
    return dest

# ----------------------------------------------------------------------------
# 2. Classification helpers (rule-based, mirrors the original map's method notes)
# ----------------------------------------------------------------------------
DEPT = [
    (r'^Department of Defense|Department of the (Army|Navy|Air Force)|Defense ', 'DoD'),
    (r'Health and Human Services', 'HHS'), (r'General Services Administration', 'GSA'),
    (r'Homeland Security', 'DHS'), (r'Veterans Affairs', 'VA'), (r'Treasury', 'Treasury'),
    (r'Department of Justice', 'DOJ'), (r'Department of State', 'State'), (r'Department of Commerce', 'Commerce'),
    (r'Department of the Interior', 'Interior'), (r'Department of Transportation', 'DOT'),
    (r'Department of Agriculture', 'USDA'), (r'Department of Energy', 'DOE'), (r'Social Security', 'SSA'),
    (r'Aeronautics and Space', 'NASA'), (r'Department of Labor', 'DOL'), (r'Department of Education', 'Education'),
    (r'Securities and Exchange', 'SEC'), (r'Environmental Protection', 'EPA'), (r'Office of Personnel Management', 'OPM'),
    (r'Nuclear Regulatory', 'NRC'), (r'Housing and Urban', 'HUD'), (r'National Science Foundation', 'NSF'),
    (r'International Development', 'USAID'), (r'Judiciary|Courts', 'Judiciary'), (r'Legislative|Library of Congress|Government Accountability|Congress', 'Legislative'),
    (r'Smithsonian', 'Smithsonian'), (r'Federal Communications', 'FCC'), (r'Federal Trade', 'FTC'),
    (r'Federal Deposit', 'FDIC'), (r'Executive Office of the President', 'EOP'), (r'Peace Corps', 'Peace Corps'),
    (r'Small Business Administration', 'SBA'), (r'National Archives', 'NARA'), (r'Railroad Retirement', 'RRB'),
    (r'Consumer Financial', 'CFPB'), (r'Federal Reserve|Federal Energy Regulatory|Commodity Futures', 'Other'),
]
def department(agency):
    for pat, lab in DEPT:
        if re.search(pat, agency or '', re.I):
            return lab
    return 'Other'

SA = {
    'app': 'App development & modernization', 'cloud': 'Cloud & data center', 'ent': 'Enterprise IT & managed services',
    'eu': 'End-user & desktop support', 'net': 'Network & telecom', 'cyber': 'Cybersecurity', 'cons': 'IT consulting & program support',
    'data': 'Data, analytics & AI', 'erp': 'ERP & financial systems', 'health': 'Health IT', 'prod': 'IT products + services catalog', 'other': 'Other',
}
PSC_MAP = {
    'D301': 'ent', 'D302': 'app', 'D303': 'data', 'D304': 'net', 'D305': 'cloud', 'D306': 'cons', 'D307': 'app', 'D308': 'app',
    'D309': 'net', 'D310': 'cyber', 'D311': 'data', 'D312': 'data', 'D313': 'app', 'D314': 'cons', 'D315': 'data', 'D316': 'net',
    'D317': 'cloud', 'D318': 'ent', 'D319': 'ent', 'D320': 'ent', 'D321': 'eu', 'D322': 'net', 'D324': 'erp', 'D325': 'cloud', 'D399': 'ent',
    'DA': 'app', 'DB': 'cloud', 'DC': 'data', 'DD': 'ent', 'DE': 'eu', 'DF': 'cons', 'DG': 'net', 'DH': 'cloud', 'DJ': 'cyber', 'DK': 'cloud',
    'R408': 'cons', 'R410': 'cons', 'R413': 'cons', 'R425': 'cons', 'R499': 'cons', 'R4': 'cons', 'R7': 'cons', 'R6': 'cons', 'B5': 'cons',
    'J0': 'ent', 'N0': 'ent', 'W0': 'prod', '70': 'prod', '58': 'net', '74': 'prod', '7A': 'prod', '7B': 'prod', '7C': 'prod', '7D': 'prod',
    '7E': 'prod', '7F': 'prod', '7G': 'prod', '7H': 'prod', '7J': 'prod', '7K': 'prod',
}
KW = [
    (r'cyber|security operations|\bsoc\b|zero trust|\bciso\b|information assurance|\brmf\b|\bfisma\b', 'cyber'),
    (r'\bcloud\b|data cent(er|re)|hosting|\baws\b|azure|\bgcp\b|co-?location|\bsaas\b|\bpaas\b|\biaas\b|\bfedramp\b', 'cloud'),
    (r'help ?desk|service desk|desktop support|end[- ]user|workstation|tier ?[12]\b|seat management', 'eu'),
    (r'\bnetwork|telecom|\bvoip\b|\bwan\b|\blan\b|circuit|\bsatcom\b|wireless|unified communications', 'net'),
    (r'\berp\b|financial (system|management)|\bsap\b|oracle (e-?business|federal financials)|momentum|accounting system', 'erp'),
    (r'health (it|record|information)|\behr\b|\bemr\b|clinical|medical record|\bvista\b|\bcerner\b|\bepic\b|telehealth', 'health'),
    (r'artificial intelligence|\bai\b|machine learning|analytic|data (science|warehouse|lake|management|platform)|business intelligence|\bbig data\b', 'data'),
    (r'modern(iz|is)ation|software development|agile|devsecops|\bdevops\b|application development|web development|app(lication)? (support|maintenance|development)', 'app'),
    (r'program (management|support)|advisory|consult|acquisition support|\bpmo\b|strategic planning|governance', 'cons'),
    (r'operations and maintenance|\bo&m\b|managed service|enterprise it|infrastructure|sustainment|system administration', 'ent'),
    (r'license|software (maintenance|subscription)|hardware|equipment|\bcots\b|reseller', 'prod'),
]
def service_area(psc, desc):
    d = (desc or '').lower()
    code = (psc or '').upper()
    base = None
    for k in (code[:4], code[:2]):
        if k in PSC_MAP:
            base = PSC_MAP[k]; break
    # description keywords override a weak or missing PSC
    for pat, key in KW:
        if re.search(pat, d):
            if base in (None, 'other', 'ent', 'cons', 'app', 'prod') or key in ('cyber', 'cloud', 'health', 'erp', 'net', 'eu'):
                return SA[key]
            break
    return SA[base or 'other']

SA_WORD = {
    'App development & modernization': 'software development work', 'Cloud & data center': 'cloud and data-center services',
    'Enterprise IT & managed services': 'day-to-day IT services', 'End-user & desktop support': 'help-desk and desktop support',
    'Network & telecom': 'network and telecom services', 'Cybersecurity': 'cybersecurity work', 'IT consulting & program support': 'IT advice and program support',
    'Data, analytics & AI': 'data, analytics and AI work', 'ERP & financial systems': 'ERP and financial-systems work', 'Health IT': 'health IT work',
    'IT products + services catalog': 'IT equipment, software and related services', 'Other': 'related technical services',
}
SA_VERB = {
    'App development & modernization': 'builds and updates software for', 'Cloud & data center': 'runs cloud and data-center services for',
    'Enterprise IT & managed services': 'runs day-to-day IT systems for', 'End-user & desktop support': 'runs help-desk and desktop support for',
    'Network & telecom': 'runs networks and telecom for', 'Cybersecurity': 'provides cybersecurity services to', 'IT consulting & program support': 'provides IT advice and program support to',
    'Data, analytics & AI': 'does data, analytics and AI work for', 'ERP & financial systems': 'runs ERP and financial systems for', 'Health IT': 'does health IT work for',
    'IT products + services catalog': 'supplies IT equipment, software and related services to', 'Other': 'provides technical services to',
}
ONGOING = ['operations and maintenance', 'support services', 'sustainment', 'maintenance', 'operations', 'help desk', 'hosting', 'managed services',
           'bridge', 'licenses', 'subscription', 'support']
PROJECT = ['modernization', 'migration', 'deployment', 'implementation', 'transition', 'upgrade', 'replacement', 'installation', 'pilot',
           'proof of concept', 'prototype', 'assessment', 'study', 'design and build', 'build-out', 'one-time', 'one time']
def renewal(desc, area, is_idv, multi):
    d = (desc or '').lower()
    if is_idv:
        return 1, ('A shared ordering vehicle; these are normally re-bid when they expire.' if multi else 'An ordering vehicle; these are normally re-bid when they expire.')
    m = re.search(r'\b(ii|iii|iv|v|2\.0|3\.0|follow[- ]on|recompete|re-compete)\b', d)
    if m:
        return 1, 'The title suggests a repeat of earlier work ("%s").' % m.group(1).upper()
    for w in PROJECT:
        if w in d:
            return 0, 'The description points to a defined project ("%s").' % w
    for w in ONGOING:
        if w in d:
            return 1, 'The description points to ongoing work ("%s").' % w
    return 1, 'No project wording in the description; %s is usually re-bid when the contract ends.' % SA_WORD[area]

SET_ASIDE = [
    (r'8\(A\).*SOLE|8A.*SOLE', '8(a) sole source'), (r'8\(A\)|8A', '8(a)'), (r'SDVOSB|SERVICE.?DISABLED', 'SDVOSB'), (r'HUBZONE|HZ', 'HUBZone'),
    (r'EDWOSB|WOSB|WOMEN', 'WOSB'), (r'INDIAN|BUY INDIAN|ISBEE', 'Indian small business'), (r'VETERAN|VOSB', 'VOSB'),
    (r'PARTIAL', 'Small business set-aside (partial)'), (r'SMALL BUSINESS|\bSBA\b|SBP|ESB|SB SET', 'Small business set-aside'),
    (r'LOCAL AREA|RURAL|OTHER', 'Other set-aside'),
]
def set_aside(code, desc):
    t = ((code or '') + ' ' + (desc or '')).upper().strip()
    if not t or t in ('NONE', 'NO SET ASIDE USED.', 'NO SET ASIDE USED', 'NO PREFERENCE USED'):
        return 'Unrestricted'
    for pat, lab in SET_ASIDE:
        if re.search(pat, t):
            return lab
    return 'Unrestricted'

COMPETED = [
    (r'NOT COMPETED UNDER SAP', 'Not competed (simplified process)'), (r'COMPETED UNDER SAP', 'Competed (simplified process)'),
    (r'AFTER EXCLUSION', 'Competed among a limited pool'), (r'FULL AND OPEN', 'Open competition'),
    (r'NON-?COMPETITIVE DELIVERY ORDER', 'Not competed (sole source)'), (r'COMPETITIVE DELIVERY ORDER|FOLLOW ON TO COMPETED', 'Competed among vehicle holders'),
    (r'NOT AVAILABLE FOR COMPETITION', 'Not open to competition'), (r'NOT COMPETED', 'Not competed (sole source)'),
]
COMPETED_CODE = {'A': 'Open competition', 'B': 'Not open to competition', 'C': 'Not competed (sole source)', 'D': 'Competed among a limited pool',
                 'E': 'Competed among vehicle holders', 'F': 'Competed (simplified process)', 'G': 'Not competed (simplified process)',
                 'CDO': 'Competed among vehicle holders', 'NDO': 'Not competed (sole source)'}
def competed(code, desc):
    t = (desc or '').upper().strip()
    for pat, lab in COMPETED:
        if re.search(pat, t):
            return lab
    return COMPETED_CODE.get((code or '').upper().strip(), t.capitalize() if t else 'Not reported')

ALIASES = [
    (r'general dynamics|\bgdit\b|csra\b', 'General Dynamics (GDIT)'), (r'booz allen', 'Booz Allen Hamilton'), (r'^leidos|lockheed martin information systems|abacus technology', 'Leidos'),
    (r'accenture', 'Accenture Federal Services'), (r'peraton|perspecta|^dxc|vencore|enterprise services llc|hewlett packard enterprise|hp enterprise services|electronic data systems', 'Peraton'),
    (r'deloitte', 'Deloitte'), (r'\bcaci\b', 'CACI'), (r'\bsaic\b|science applications international', 'SAIC'), (r'\bcgi\b', 'CGI Federal'),
    (r'international business machines|\bibm\b', 'IBM'), (r'northrop grumman', 'Northrop Grumman'), (r'lockheed martin', 'Lockheed Martin'),
    (r'mantech', 'ManTech'), (r'asrc federal', 'ASRC Federal'), (r'maximus', 'Maximus'), (r'govcio|salient crgt|information innovators', 'GovCIO'),
    (r'raytheon|\brtx\b', 'RTX (Raytheon)'), (r'guidehouse|pricewaterhousecoopers public sector', 'Guidehouse'), (r'^oracle', 'Oracle'), (r'ntt data|keane', 'NTT Data'),
    (r'bae systems', 'BAE Systems'), (r'amentum|jacobs technology|^pae ', 'Amentum'), (r'^icf\b', 'ICF'), (r'^microsoft', 'Microsoft'), (r'^dell\b', 'Dell'),
    (r'^parsons', 'Parsons'), (r'\bkbr\b|kellogg brown', 'KBR'), (r'huntington ingalls|\bhii\b', 'HII'), (r'cognosante', 'Cognosante'),
    (r'world wide technology', 'World Wide Technology'), (r'carahsoft', 'Carahsoft'), (r'^sev1tech', 'Sev1Tech'), (r'tyler technologies', 'Tyler Technologies'),
    (r'^cdw', 'CDW'), (r'^at&t|at&t', 'AT&T'), (r'^verizon', 'Verizon'), (r'^lumen|centurylink|level 3', 'Lumen'), (r'^cisco', 'Cisco'),
    (r'ernst & young|^ey\b', 'EY'), (r'\bkpmg\b', 'KPMG'), (r'^mitre', 'MITRE'), (r'^unisys', 'Unisys'), (r'^iron bow', 'Iron Bow'),
    (r'ernst and young', 'EY'), (r'^red river', 'Red River'), (r'^sirius', 'Sirius'), (r'^presidio', 'Presidio'), (r'^insight public', 'Insight Public Sector'),
    (r'^amazon|amazon web services', 'Amazon Web Services'), (r'^google', 'Google'), (r'^palantir', 'Palantir'), (r'^anduril', 'Anduril'),
]
SMALLWORDS = {'of', 'and', 'the', 'for', 'de', 'la'}
def title(s):
    out = []
    for w in (s or '').lower().split():
        if w in ('llc', 'inc', 'inc.', 'llc.', 'l.l.c.', 'ltd', 'corp', 'corp.', 'co.', 'plc', 'lp', 'l.p.', 'jv', 'usa', 'us'):
            out.append({'llc': 'LLC', 'llc.': 'LLC', 'l.l.c.': 'LLC', 'inc': 'Inc.', 'inc.': 'Inc.', 'ltd': 'Ltd.', 'corp': 'Corp.', 'corp.': 'Corp.',
                        'co.': 'Co.', 'plc': 'PLC', 'lp': 'LP', 'l.p.': 'LP', 'jv': 'JV', 'usa': 'USA', 'us': 'US'}[w])
        elif w in SMALLWORDS and out:
            out.append(w)
        elif len(w) <= 4 and not re.search(r'[aeiouy]', w) and w.isalpha():
            out.append(w.upper())   # acronyms like FCN, CDW, GTSI
        else:
            out.append(w[:1].upper() + w[1:])
    return ' '.join(out)
SUFFIX = re.compile(r'\b(incorporated|inc|llc|l l c|corporation|corp|limited|ltd|company|co|lp|l p|plc|the|a|an)\b')
def norm_key(name):
    k = re.sub(r'[^a-z0-9]+', ' ', (name or '').lower())
    k = re.sub(r'\bincorporated\b', 'inc', k)
    k = SUFFIX.sub(' ', k)
    return re.sub(r'\s+', ' ', k).strip()
def company(recipient, parent):
    for name in (parent, recipient):
        n = (name or '').lower()
        for pat, lab in ALIASES:
            if re.search(pat, n):
                return lab
    return title(parent or recipient or 'Unknown')

def fnum(v):
    try:
        return float(v) if v not in (None, '') else None
    except ValueError:
        return None
def tdec(s):
    if not s:
        return None
    try:
        d = dt.date.fromisoformat(s[:10])
    except ValueError:
        return None
    return round(d.year + (d.month - 1) / 12, 3)
def col(row, *names):
    for n in names:
        if n in row and row[n] not in (None, ''):
            return row[n]
    return ''

# ----------------------------------------------------------------------------
# 3. Build data.json
# ----------------------------------------------------------------------------
def load_rows():
    rows = []
    for fn in sorted(os.listdir(DATA)):
        if fn.lower().endswith('.csv') and 'PrimeAwardSummaries' in fn:
            print('  reading', fn)
            with open(os.path.join(DATA, fn), newline='', encoding='utf-8-sig') as f:
                for r in csv.DictReader(f):
                    rows.append(r)
    return rows

def build(min_value, pulled):
    today = dt.date.today()
    now_t = round(today.year + (today.month - 1) / 12 + (today.day - 1) / 365, 3)
    rows = load_rows()
    print('  %d award rows read' % len(rows))
    contracts, seats = [], []            # contracts: dicts; seats: per-holder awards
    by_piid = {}                           # piid -> contract index (for parent links)
    groups = {}                            # multi-award IDV groups keyed by solicitation / parent

    def classify(r):
        is_idv = col(r, 'award_or_idv_flag').upper() == 'IDV' or bool(col(r, 'idv_type'))
        idv_type = col(r, 'idv_type_code', 'idv_type').upper()
        multi = 'MULTIPLE' in col(r, 'multiple_or_single_award_idv', 'multiple_or_single_award_idv_code').upper()
        type_code = col(r, 'award_type_code', 'type_of_contract_award_code').upper()
        type_desc = col(r, 'award_type', 'type_of_contract_award').upper()
        parent = col(r, 'parent_award_id_piid')
        if is_idv:
            if 'GWAC' in idv_type or idv_type == 'A':
                at = 'GWAC'
            elif 'BPA' in idv_type or idv_type == 'E':
                at = 'BPA'
            elif 'FSS' in idv_type or idv_type == 'C':
                at = 'Schedule'
            elif 'BOA' in idv_type or idv_type == 'D':
                at = 'BOA'
            else:
                at = 'Multi-award IDIQ' if multi else 'Single-award IDIQ'
        else:
            if type_code == 'D' or 'DEFINITIVE' in type_desc:
                at = 'Definitive contract'
            elif type_code == 'A' or 'BPA CALL' in type_desc:
                at = 'BPA call'
            elif type_code == 'B' or 'PURCHASE ORDER' in type_desc:
                at = 'Purchase order'
            else:
                at = 'Task order'
        return is_idv, multi, at, parent

    # ---- pass 1: parse every row into a record -------------------------------------------------------
    recs, seen = [], set()
    for r in rows:
        gid0 = col(r, 'contract_award_unique_key', 'award_unique_key', 'generated_internal_id') or col(r, 'award_id_piid')
        if gid0 in seen:
            continue
        seen.add(gid0)
        is_idv, multi, at, parent = classify(r)
        piid = col(r, 'award_id_piid')
        ceiling = fnum(col(r, 'potential_total_value_of_award', 'base_and_all_options_value'))
        obl = fnum(col(r, 'total_obligated_amount')) or 0.0
        if ceiling is not None and ceiling >= NO_CAP - 1:
            ceiling = None
        desc = col(r, 'prime_award_base_transaction_description', 'transaction_description', 'description')
        desc = re.sub(r'IGF::[A-Z]+::IGF\s*(FOR\s+(OTHER|CRITICAL|CLOSELY ASSOCIATED)\s+FUNCTIONS?\s*-?\s*)?', '', desc, flags=re.I).strip(' -:;')
        agency = col(r, 'awarding_sub_agency_name') or col(r, 'awarding_agency_name')
        top = col(r, 'awarding_agency_name')
        area = service_area(col(r, 'product_or_service_code'), desc)
        sa = set_aside(col(r, 'type_of_set_aside_code'), col(r, 'type_of_set_aside'))
        size = col(r, 'contracting_officers_determination_of_business_size').upper()
        sz = 'S' if 'SMALL' in size and 'OTHER' not in size else ('L' if size else 'N')
        sb = 'SB set-aside' if sa not in ('Unrestricted', 'Other set-aside') else ('Small-firm winner' if sz == 'S' else 'Unrestricted')
        start_t = tdec(col(r, 'period_of_performance_start_date'))
        end_t = tdec(col(r, 'ordering_period_end_date') if is_idv else '') or tdec(col(r, 'period_of_performance_potential_end_date')) or tdec(col(r, 'period_of_performance_current_end_date'))
        ren, why = renewal(desc, area, is_idv, multi)
        name = company(col(r, 'recipient_name'), col(r, 'recipient_parent_name'))
        offers = fnum(col(r, 'number_of_offers_received'))
        comp = competed(col(r, 'extent_competed_code'), col(r, 'extent_competed'))
        gid = col(r, 'contract_award_unique_key', 'award_unique_key', 'generated_internal_id')
        title_ = re.sub(r'\s+', ' ', desc).strip()
        title_ = (title_[:1].upper() + title_[1:].lower()) if title_ else ''
        rec = dict(id=piid, parent_id=parent or None, contract=title_, agency=agency, department=department(top), award_type=at,
                   ceiling_usd=ceiling, obligated_usd=obl, award_t=start_t, expiry_t=end_t, service_area=area, set_aside=sa,
                   small_business=sb, awardees=1, awardees_label='1', offers=int(offers) if offers is not None else None, competed=comp,
                   status='Active' if (end_t or 0) >= now_t else 'Completed', summary='', renewal=ren, renewal_why=why, u=gid, source='USAspending',
                   incumbent=name, award_label=None, expiry_label=None, ceiling_label=None, caps_angle=None, link_note=None, earned_usd=obl,
                   _is_idv=is_idv, _multi=multi, _psc=col(r, 'product_or_service_code'), _sol=col(r, 'solicitation_identifier'), _desc=desc)
        rec['_seat'] = dict(company=name, sz=sz, size={'S': 'Small', 'L': 'Large', 'N': 'Not stated'}[sz], multi=1 if (is_idv and multi) else 0,
                            award_t=start_t, expiry_t=end_t, value_usd=ceiling if ceiling is not None else obl, set_aside=sa, gid=gid, obl=obl, piid=piid)
        recs.append(rec)

    # ---- money on ordering vehicles = orders placed under them (USAspending keeps obligations on the orders) ----
    # Only orders that clear the value floor are in this pull, so this is a floor-level estimate, noted in the method.
    orders_under = {}
    for rec in recs:
        if not rec['_is_idv'] and rec['parent_id']:
            orders_under[rec['parent_id']] = orders_under.get(rec['parent_id'], 0) + rec['obligated_usd']
    for rec in recs:
        if rec['_is_idv']:
            rec['obligated_usd'] = max(rec['obligated_usd'], orders_under.get(rec['id'], 0))
            rec['_seat']['obl'] = rec['obligated_usd']

    # ---- value floor (after vehicle money is known) ----
    recs = [rec for rec in recs if rec['ceiling_usd'] is None or max(rec['ceiling_usd'], rec['obligated_usd']) >= min_value]

    # ---- pass 2: group holders of the same multi-award vehicle (union-find over several weak keys) ----
    # USAspending gives every holder its own row; the solicitation number is the official link but is often blank
    # or formatted differently per row, so we also link rows that share a PIID stem (same office, same series)
    # together with the same ceiling or the same description opening.
    parent_of = {}
    def find(x):
        while parent_of.setdefault(x, x) != x:
            parent_of[x] = parent_of[parent_of[x]]; x = parent_of[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb: parent_of[ra] = rb
    def stem(piid):
        return re.sub(r'\d{1,4}$', '', re.sub(r'[^A-Za-z0-9]', '', piid)).upper()
    def norm(s):
        return re.sub(r'[^a-z0-9]', '', (s or '').lower())
    multi_recs = [rec for rec in recs if rec['_is_idv']]
    key_owner = {}
    for i, rec in enumerate(multi_recs):
        keys = []
        st = stem(rec['id'])
        nd = norm(rec['_desc'])
        if rec['_multi']:
            if rec['_sol']:
                keys.append('S|' + norm(rec['_sol']) + '|' + rec['agency'])
            if len(st) >= 6:
                keys.append('C|' + st + '|' + rec['agency'] + '|' + str(rec['ceiling_usd']))
                if len(nd) >= 8:
                    keys.append('D|' + st + '|' + rec['agency'] + '|' + nd[:15])
            if len(nd) >= 12:
                keys.append('F|' + rec['agency'] + '|' + nd)
        else:
            # BPAs / schedules are often not flagged multiple-award even when many firms hold the same agreement
            if len(st) >= 6 and len(nd) >= 12:
                keys.append('E|' + st + '|' + rec['agency'] + '|' + nd)
            if len(st) >= 6 and rec['ceiling_usd'] is not None and rec['ceiling_usd'] >= 1e8:
                keys.append('E2|' + st + '|' + rec['agency'] + '|' + str(rec['ceiling_usd']))
        for k in keys:
            if k in key_owner: union(i, key_owner[k])
            else: key_owner[k] = i
    groups = {}
    for i, rec in enumerate(multi_recs):
        groups.setdefault(find(i), []).append(rec)

    contracts = []
    grouped_ids = set()
    for members in groups.values():
        members.sort(key=lambda m: (m['award_t'] or 9e9, m['id']))
        g = members[0]
        # one seat per company; keep its earliest record, add up its money
        by_co = {}
        for m in members:
            st = m['_seat']
            if st['company'] in by_co:
                by_co[st['company']]['obl'] += st['obl']
            else:
                by_co[st['company']] = dict(st)
        g['_seats'] = list(by_co.values()); g['_piids'] = [m['id'] for m in members]
        g['awardees'] = len(by_co)
        g['obligated_usd'] = sum(m['obligated_usd'] for m in members)
        g['earned_usd'] = g['obligated_usd']
        ceils = [m['ceiling_usd'] for m in members]
        g['ceiling_usd'] = None if any(c is None for c in ceils) else max(ceils)
        g['award_t'] = min((m['award_t'] for m in members if m['award_t'] is not None), default=None)
        g['expiry_t'] = max((m['expiry_t'] for m in members if m['expiry_t'] is not None), default=None)
        g['status'] = 'Active' if (g['expiry_t'] or 0) >= now_t else 'Completed'
        g['offers'] = max((m['offers'] for m in members if m['offers'] is not None), default=None)
        cnt = {}
        for m in members: cnt[m['contract']] = cnt.get(m['contract'], 0) + 1
        g['contract'] = max(cnt, key=lambda t: (cnt[t], len(t)))
        sol = next((m['_sol'] for m in members if m['_sol']), None)
        g['id'] = sol or stem(g['id']) + '…'
        if len(by_co) > 1:
            g['award_type'] = 'Multi-award IDIQ' if g['award_type'] == 'Single-award IDIQ' else g['award_type']
            g['link_note'] = "link opens one holder's record (%s)" % g['_seat']['company']
        contracts.append(g); grouped_ids.update(id(m) for m in members)
    for rec in recs:
        if id(rec) not in grouped_ids:
            rec['_seats'] = [rec['_seat']]; rec['_piids'] = [rec['id']]
            contracts.append(rec)
    for c in contracts:
        if not c['contract']:
            c['contract'] = c['award_type'] + ' ' + c['id']
        if len(c['contract']) > 90:
            c['contract'] = c['contract'][:89].rstrip() + '…'
    contracts.sort(key=lambda c: (c['award_t'] or 0, c['id']))

    # merge company-name variants (punctuation / suffix differences) under one display name
    forms = {}
    for c in contracts:
        for st in c['_seats']:
            forms.setdefault(norm_key(st['company']), {}).setdefault(st['company'], 0)
            forms[norm_key(st['company'])][st['company']] += 1
    canon = {k: max(v.items(), key=lambda kv: (kv[1], -len(kv[0])))[0] for k, v in forms.items()}
    for c in contracts:
        for st in c['_seats']:
            st['company'] = canon[norm_key(st['company'])]
        if c['awardees'] == 1:
            c['incumbent'] = c['_seats'][0]['company']
    # summaries, labels, parent links
    for c in contracts:
        n = c['awardees']
        if n > 1:
            c['awardees_label'] = '{:,}'.format(n); c['incumbent'] = '%d holders' % n
            c['summary'] = 'A shared %s contract that agencies use to order %s; %d companies in this data hold a place on it.' % (c['agency'], SA_WORD[c['service_area']], n)
        elif c['_is_idv']:
            c['summary'] = '%s is the only company on this %s ordering contract, which is used to buy %s.' % (c['incumbent'], c['agency'], SA_WORD[c['service_area']])
        else:
            c['summary'] = '%s %s the %s under this contract.' % (c['incumbent'], SA_VERB[c['service_area']], c['agency'])
    idx_of = {}
    for i, c in enumerate(contracts):
        for p in c['_piids']:
            idx_of.setdefault(p, i)
    # "earned": money on an IDV less orders already listed on their own under it
    child_obl = {}
    for c in contracts:
        if c['parent_id'] and c['parent_id'] in idx_of and not c['_is_idv']:
            child_obl[c['parent_id']] = child_obl.get(c['parent_id'], 0) + c['obligated_usd']
    for c in contracts:
        c['parent_id'] = c['parent_id'] if c['parent_id'] in idx_of else None
        c['earned_usd'] = c['obligated_usd']
        for s in c['_seats']:
            s['earned'] = s['obl']

    keys = ['id', 'parent_id', 'contract', 'agency', 'department', 'award_type', 'ceiling_usd', 'obligated_usd', 'award_t', 'expiry_t', 'service_area',
            'set_aside', 'small_business', 'awardees', 'awardees_label', 'offers', 'competed', 'status', 'summary', 'renewal', 'renewal_why', 'u',
            'source', 'incumbent', 'link_note', 'earned_usd']
    rnd = lambda v: None if v is None else round(v)
    out_rows, out_awards = [], []
    for i, c in enumerate(contracts):
        c['ceiling_usd'] = rnd(c['ceiling_usd']); c['obligated_usd'] = rnd(c['obligated_usd']); c['earned_usd'] = rnd(c['earned_usd'])
        out_rows.append([c[k] for k in keys])
        for s in c['_seats']:
            out_awards.append([i, s['company'], s['sz'], s['size'], s['multi'], s['award_t'], s['expiry_t'], rnd(s['value_usd']), s['set_aside'], None, None,
                               s['gid'], round(s['obl']), round(s['earned'])])
    n_c = sum(1 for c in contracts if not c['_is_idv']); n_v = len(contracts) - n_c
    floor_label = '$%sM' % ('{:,}'.format(int(min_value / 1e6)) if min_value >= 1e6 else '%.1f' % (min_value / 1e6)) if min_value else '$0'
    meta = {'now_t': now_t, 'pulled': pulled, 'min_value': min_value, 'artifact': False, 'method': [
        "Where the data comes from: USAspending.gov, the public record of federal contract awards (FPDS), pulled live by this local app through the USAspending download API. It covers awards that started from October 2009 (fiscal year 2010) to the pull date, in four IT services industry codes (NAICS 541511, 541512, 541513 and 541519), with money committed or a ceiling of %s or more." % floor_label,
        "What is counted: {:,} contracts and orders and {:,} ordering vehicles. Companies holding places on the same multi-award vehicle (same solicitation) are shown as one contract with many holders, so this page counts {:,} contracts in total.".format(n_c, n_v, len(contracts)),
        "The 'Value of single-award wins' figure leaves out orders placed under a single-award ordering contract that is itself in the data, so the same money is not counted twice.",
        "Value means ceiling (the most that can be ordered), not money spent. On multi-award vehicles the ceiling is shared by every holder and is never credited to one company. Some vehicles are recorded with a stand-in ceiling of $999,999,999,999.99; these show as 'No cap'.",
        "'Where the money actually went' and each 'money committed' figure use obligations, the money actually committed so far, as reported by USAspending. For an ordering vehicle (IDIQ, BPA, GWAC, schedule) USAspending records the money on the orders, not the vehicle, so the vehicle's figure here is the total of the orders placed under it that clear the %s floor; orders below the floor are not in this pull, so vehicle totals are a lower bound." % floor_label,
        "End dates are the potential end dates with all options. Ordering vehicles do not carry one, so their ordering-period end date is used.",
        "Renewable versus one-time is a rule-based reading of each contract description (for example 'sustainment' or 'help desk' versus 'migration' or 'deployment'). It is not an official designation, and thin descriptions default to renewable.",
        "Service areas come from the product and service code on each award, adjusted by keywords in the description. One-line summaries are generated from those fields.",
        "Company size comes from the contracting officer's determination at the time of award. Company names are grouped under the parent company where the record gives one, and common variants are merged.",
        "Data pulled on %s. Run pull.py again to refresh." % pulled,
    ]}
    data = {'meta': meta, 'contracts': {'k': keys, 'r': out_rows}, 'awards': out_awards, 'watch': []}
    with open(os.path.join(DATA, 'data.json'), 'w') as f:
        json.dump(data, f, separators=(',', ':'))
    print('Built data/data.json: %d contracts (%d vehicles), %d award positions' % (len(contracts), n_v, len(out_awards)))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--min', type=float, default=1_000_000, help='value floor in dollars (default 1,000,000)')
    ap.add_argument('--build-only', action='store_true', help='skip the download; rebuild from CSVs in data/')
    ap.add_argument('--contracts-file', help='reuse an already-generated USAspending file for contracts (skips that request)')
    ap.add_argument('--idvs-file', help='reuse an already-generated USAspending file for vehicles (skips that request)')
    a = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    today = dt.date.today().isoformat()
    if not a.build_only:
        jobs = {}
        for kind, given in (('contracts', a.contracts_file), ('idvs', a.idvs_file)):
            if given:
                jobs[kind] = (given, 'https://files.usaspending.gov/generated_downloads/' + given)
            else:
                jobs[kind] = request_download(a.min, today, kind)
        print('Waiting for USAspending to generate the files (this can take 5-30 minutes)...')
        for kind, (name, url) in jobs.items():
            wait_for(name)
            fetch_zip(url, kind)
        with open(os.path.join(DATA, 'pulled.txt'), 'w') as f:
            f.write(today)
    pulled = open(os.path.join(DATA, 'pulled.txt')).read().strip() if os.path.exists(os.path.join(DATA, 'pulled.txt')) else today
    build(a.min, pulled)

if __name__ == '__main__':
    main()
