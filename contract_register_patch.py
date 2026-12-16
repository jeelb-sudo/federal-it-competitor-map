"""Add a start-year chart and a distinct, searchable awardee column."""
CHART = '''    <section class="card" id="contract-start-card">
      <div class="card-head"><div><h2>When these contracts started</h2><p class="hint" id="start-hint"></p></div></div>
      <div class="scroll" id="chart-start"></div>
    </section>
'''
JS = '''function contractWinners(c){
  if(c.namedWinners)return c.namedWinners;
  var seen=new Set();c.namedWinners=c.seats.filter(function(a){if(!a.company||seen.has(a.company))return false;seen.add(a.company);return true}).slice().sort(function(a,b){return a.company.localeCompare(b.company)});
  return c.namedWinners;
}
function winnerNames(c){return contractWinners(c).map(function(a){return a.company}).join('; ')||c.incumbent||'Not reported'}
function winnerLink(a){return a.own?'<a href="'+esc(a.url)+'" target="_blank" rel="noopener" title="Open a recorded award for this company">'+esc(a.company)+'</a>':esc(a.company)}
function awardedTo(c){
  var winners=contractWinners(c);if(!winners.length)return esc(c.incumbent||'Not reported');
  var h=winnerLink(winners[0]),others=winners.length-1;
  if(others)h+='<details class="awardee-more holders"><summary>'+nfmt(others)+' other'+(others===1?'':'s')+'</summary><div class="hl">'+winners.slice(1).map(function(a){return '<div class="hrow">'+winnerLink(a)+'</div>'}).join('')+'</div></details>';
  return h;
}
function renderStartChart(){
  var rows=ctSorted(),counts={},missing=0;
  rows.forEach(function(c){if(typeof c.award_t!=='number'||!Number.isFinite(c.award_t)){missing++;return}var y=Math.floor(c.award_t+1e-6);counts[y]=(counts[y]||0)+1});
  var years=Object.keys(counts).map(Number).sort(function(a,b){return a-b}),el=$('#chart-start');
  $('#start-hint').textContent=nfmt(rows.length-missing)+' contracts with a recorded award/start year; '+nfmt(missing)+' without one. Calendar years from the existing snapshot, not verified performance-start dates. Matches the register filters; each contract is counted once, regardless of its number of awardees.';
  if(!years.length){el.innerHTML='<div class="empty">No recorded start years match these filters.</div>';return}
  var lo=years[0],hi=years[years.length-1];if(hi-lo<150){years=[];for(var y=lo;y<=hi;y++)years.push(y)}
  var W=Math.max(640,years.length*42),H=255,max=Math.max.apply(null,Object.values(counts)),step=(W-24)/years.length;
  var h='<svg viewBox="0 0 '+W+' '+H+'" style="min-width:'+W+'px;width:100%;height:auto" role="img" aria-label="Contract counts by recorded start year"><title>Contracts by recorded award or start year</title><line x1="12" y1="220" x2="'+(W-12)+'" y2="220" stroke="var(--line)"/>';
  years.forEach(function(y,i){var n=counts[y]||0,x=12+i*step,bh=n/max*180;h+='<g data-year="'+y+'" data-count="'+n+'"><title>'+y+': '+nfmt(n)+' contracts</title><rect x="'+(x+5)+'" y="'+(220-bh)+'" width="'+Math.max(1,step-10)+'" height="'+bh+'" rx="2" fill="var(--accent)"/><text x="'+(x+step/2)+'" y="'+(212-bh)+'" text-anchor="middle" font-size="11" fill="var(--ink)">'+(n?nfmt(n):'')+'</text><text x="'+(x+step/2)+'" y="242" text-anchor="middle" font-size="11" fill="var(--ink-2)">'+y+'</text></g>'});
  el.innerHTML=h+'</svg>';
}
'''
PATCHES = [
("var cols=['id','parent_id','contract','agency'", "var cols=['id','parent_id','contract','awarded_to','agency'"),
("return csvCell(c[k])", "return csvCell(k==='awarded_to'?winnerNames(c):c[k])"),
('    <section class="card">\n      <div class="card-head">\n        <div><h2>Contract register</h2>', CHART+'    <section class="card">\n      <div class="card-head">\n        <div><h2>Contract register</h2>'),
('var CT_COLS=[', JS+'var CT_COLS=['),
("{k:'contract',l:'Contract'},{k:'department',l:'Department',opts:ALL_D.slice().sort()}", "{k:'contract',l:'Contract'},{k:'awarded_to',l:'Awarded to',fv:winnerNames},{k:'department',l:'Department',opts:ALL_D.slice().sort()}"),
("  var tbl=$('#contracts'),list=ctSorted();", "  renderStartChart();\n  var tbl=$('#contracts'),list=ctSorted();"),
("thead('ct',CT_COLS)+'<tbody><tr><td class=\"empty\" colspan=\"9\">", "thead('ct',CT_COLS)+'<tbody><tr><td class=\"empty\" colspan=\"10\">"),
("+(c.incumbent?' · '+esc(c.incumbent):'')+(c.link_note?' · '+esc(c.link_note):'')+'</div>'+holdersBlock(c)+'</td><td class=\"nw\">'", "+(c.link_note?' · '+esc(c.link_note):'')+'</div></td><td class=\"mid\">'+awardedTo(c)+'</td><td class=\"nw\">'"),
("d.classList.contains('holders')&&d.open", "d.classList.contains('holders')&&d.hasAttribute('data-ci')&&d.open")
]

def enhance_contract_register(html):
    if 'id="contract-start-card"' in html:
        return html
    for old, new in PATCHES:
        if html.count(old) != 1:
            raise ValueError('Contract register enhancement needs review: expected unique baseline text')
        html = html.replace(old, new, 1)
    return html
