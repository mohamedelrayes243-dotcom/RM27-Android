#!/usr/bin/env python3
"""Build and embed OpenFootballBase 2026/27 top-flight squads into RM27."""
from __future__ import annotations
import argparse, datetime, hashlib, json, tarfile, tempfile, urllib.parse
from pathlib import Path

ARABIC_COUNTRY_CODE_LABELS = {
    'EGY':'الدوري المصري', 'SAU':'الدوري السعودي', 'ENG':'الدوري الإنجليزي',
    'ESP':'الدوري الإسباني', 'GER':'الدوري الألماني', 'DEU':'الدوري الألماني',
    'ITA':'الدوري الإيطالي', 'FRA':'الدوري الفرنسي', 'POR':'الدوري البرتغالي',
    'NED':'الدوري الهولندي', 'NLD':'الدوري الهولندي', 'TUR':'الدوري التركي',
}
ARABIC_COUNTRY_LABELS = {
    "egypt": "الدوري المصري", "saudi arabia": "الدوري السعودي",
    "england": "الدوري الإنجليزي", "spain": "الدوري الإسباني",
    "germany": "الدوري الألماني", "italy": "الدوري الإيطالي",
    "france": "الدوري الفرنسي", "portugal": "الدوري البرتغالي",
    "netherlands": "الدوري الهولندي", "turkey": "الدوري التركي",
    "türkiye": "الدوري التركي",
}
POSITION = {"GK": "حارس", "DF": "دفاع", "MF": "وسط", "FW": "هجوم"}


def safe_extract(tf: tarfile.TarFile, destination: Path) -> None:
    root = destination.resolve()
    for member in tf.getmembers():
        target = (root / member.name).resolve()
        if target != root and root not in target.parents:
            raise RuntimeError(f"Unsafe archive path: {member.name}")
        if member.issym() or member.islnk():
            raise RuntimeError(f"Links are not accepted in source archive: {member.name}")
    tf.extractall(destination)


def age_from_birth(date_text, precision):
    if not date_text or int(precision or 0) != 11:
        return None
    try:
        born = datetime.date.fromisoformat(str(date_text)[:10])
        today = datetime.date(2026, 12, 15)
        return today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    except (TypeError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--archive', required=True)
    ap.add_argument('--html', default='index.html')
    ap.add_argument('--assets', default='app/src/main/assets')
    ap.add_argument('--out-js', default='rm27-seasonal-rosters.js')
    ap.add_argument('--report', default='rm27-merge-report.json')
    args = ap.parse_args()
    try:
        import duckdb
    except ImportError as exc:
        raise SystemExit('DuckDB is required. Run: python -m pip install duckdb') from exc

    with tempfile.TemporaryDirectory(prefix='rm27_ofb_') as tmp:
        root = Path(tmp)
        with tarfile.open(args.archive, 'r:gz') as tf:
            safe_extract(tf, root)
        manifest_path = root / 'manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        season = manifest.get('seasons', {}).get('2026/27')
        if not season:
            raise SystemExit('The source archive has no 2026/27 season.')
        files = manifest['tables']
        squad_path = root / season['files']['squad']['path']
        comp_path = root / files['competition']['path']
        country_path = root / files['country']['path']
        birth_path = root / files['birth']['path']
        source_path = root / files['squad_source']['path']
        profile_path = root / files['player_profile']['path']
        con = duckdb.connect(database=':memory:')
        def qpath(p): return str(p).replace("'", "''")
        sql = f"""
        SELECT s.season, s.competition, c.name_en AS competition_name,
               c.country_code, co.name_en AS country_name, c.level,
               s.club, s.player, s.player_qid, s.link_lang, s.link_title,
               s.shirt_number, s.position, s.nationality, s.nat_flag,
               s.stint, s.confidence, s.source, s.source_section, s.listed_in,
               b.birth_date, b.precision AS birth_precision,
               ss.source_title, ss.source_revid, ss.source_lang,
               pr.full_name, pr.height_cm, pr.photo_url, pr.photo_page,
               pr.photo_license, pr.photo_author
        FROM read_parquet('{qpath(squad_path)}') s
        JOIN read_parquet('{qpath(comp_path)}') c ON s.competition=c.code
        LEFT JOIN read_parquet('{qpath(country_path)}') co ON c.country_code=co.code
        LEFT JOIN read_parquet('{qpath(birth_path)}') b ON s.player_qid=b.player_qid
        LEFT JOIN read_parquet('{qpath(source_path)}') ss
          ON ss.season=s.season AND ss.competition=s.competition
         AND ss.club=s.club AND ss.rank=1
        LEFT JOIN read_parquet('{qpath(profile_path)}') pr
          ON s.player_qid=pr.player_qid
        WHERE s.season='2026/27' AND c.level=1
        ORDER BY c.country_code, c.name_en, s.club, s.player
        """
        rows = con.execute(sql).fetchall()
        cols = [d[0] for d in con.description]
        con.close()
        if not rows:
            raise SystemExit('No 2026/27 level-1 squad rows were found in the source archive.')

        records, seen, used_ids = [], set(), set()
        clubs_by_league = {}
        for raw in rows:
            r = dict(zip(cols, raw))
            country_code = str(r.get('country_code') or '').upper()
            country_name = str(r.get('country_name') or 'Unknown country').strip()
            competition_name = str(r.get('competition_name') or r.get('competition') or 'Top Division').strip()
            league = ARABIC_COUNTRY_CODE_LABELS.get(country_code) or ARABIC_COUNTRY_LABELS.get(country_name.casefold(), f'{country_name} — {competition_name}')
            club = str(r['club']).strip()
            player = str(r['player']).strip()
            if not club or not player:
                continue
            key = (country_code, str(r['competition']), club, str(r.get('player_qid') or player).casefold())
            if key in seen:
                continue
            seen.add(key)
            clubs_by_league.setdefault(league, set()).add(club)
            raw_id = f"{country_code}|{r['competition']}|{club}|{r.get('player_qid') or player}"
            digest = hashlib.sha1(raw_id.encode('utf-8')).hexdigest()
            numeric_id = int(digest[:8], 16) & 0x7fffffff
            if numeric_id == 0: numeric_id = 1
            while numeric_id in used_ids:
                numeric_id = 1 if numeric_id >= 0x7ffffffe else numeric_id + 1
            used_ids.add(numeric_id)
            age = age_from_birth(r.get('birth_date'), r.get('birth_precision'))
            title = str(r.get('source_title') or club)
            lang = str(r.get('source_lang') or 'en')
            source_url = f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
            player_url = None
            if r.get('link_lang') and r.get('link_title'):
                player_url = f"https://{r['link_lang']}.wikipedia.org/wiki/{urllib.parse.quote(str(r['link_title']).replace(' ', '_'))}"
            license_text = str(r.get('photo_license') or '').strip()
            license_lower = license_text.casefold()
            photo_is_open = bool(r.get('photo_url')) and any(token in license_lower for token in ('cc by', 'cc0', 'public domain', 'gfdl', 'gnu free documentation'))
            photo_url = str(r.get('photo_url')) if photo_is_open else None
            records.append({
                'id': numeric_id, 'dbId': 'ofb-' + digest[:16], 'name': player,
                'club': club, 'league': league, 'competitionCode': r['competition'],
                'countryCode': country_code, 'position': POSITION.get(r.get('position'), 'غير محدد'),
                'age': age, 'shirtNumber': r.get('shirt_number'),
                'nationality': r.get('nationality'), 'nationalityFlag': r.get('nat_flag'),
                'playerQid': r.get('player_qid'), 'stint': r.get('stint'),
                'confidence': r.get('confidence'), 'sourceTable': r.get('source'),
                'sourceSection': r.get('source_section'), 'listedIn': r.get('listed_in'),
                'sourceTitle': title, 'sourceRevision': r.get('source_revid'),
                'sourceUrl': source_url, 'playerPageUrl': player_url,
                'birthDate': r.get('birth_date') if age is not None else None,
                'ageKnown': age is not None, 'fullName': r.get('full_name'),
                'heightCm': r.get('height_cm'), 'photoUrl': photo_url,
                'photoPage': r.get('photo_page') if photo_url else None,
                'photoLicense': license_text if photo_url else None,
                'photoAuthor': r.get('photo_author') if photo_url else None,
                'rating': None, 'marketValueEURm': None,
            })
        if not records:
            raise SystemExit('Filtered source rows were empty after normalization.')

        counts = {k: len(v) for k, v in clubs_by_league.items() if v}
        payload = {
            'meta': {
                'name': 'RM27 OpenFootballBase 2026/27 — worldwide first divisions',
                'source': 'OpenFootballBase-Data',
                'sourceUrl': 'https://github.com/florentfougeres/OpenFootballBase-Data',
                'sourceRelease': 'data-1.46.6', 'season': '2026/27',
                'competitionLevel': 1, 'coverage': 'All countries and all level-1 competitions present in the source release',
                'sourceRowsInSeason': season['files']['squad']['rows'],
                'mergedUniquePlayers': len(records),
                'licensedPhotoRecords': sum(1 for x in records if x.get('photoUrl')),
                'uniqueClubCompetitionPairs': sum(counts.values()),
                'uniqueLeagues': len(counts),
                'clubsByLeague': counts,
                'generatedAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                'license': 'Wikipedia-derived text: CC BY-SA 4.0; Wikidata-derived fields: CC0. Retain attribution and share-alike obligations.',
                'limitations': [
                    'Season snapshot, not a live registration feed.',
                    'Only player photos with an explicitly recorded open licence are embedded; other players use the game placeholder.',
                    'This build does not yet map the separate player_rating/player_value tables; until their field semantics are verified, game rating/value remain clearly marked balance defaults.',
                    'Game balancing uses a clearly marked default rating/value; these are not real-world metrics.',
                    'Age is included only when Wikidata birth-date precision is day-level.',
                    'Club names follow source English Wikipedia page titles; they may not match existing Arabic display names.'
                ]
            },
            'players': records,
        }
        Path(args.report).write_text(json.dumps(payload['meta'], ensure_ascii=False, indent=2), encoding='utf-8')
        js = r'''/* RM27 v7.6 — embedded source roster bridge; generated by build_rm27_database.py */
window.RM27_SOURCE_SQUADS=__RM27_PAYLOAD__;
(()=>{'use strict';
 const data=window.RM27_SOURCE_SQUADS;
 const db=window.BM44_DB, rosters=window.BM44_ROSTERS, api=window.BM44;
 if(!data||!db||!rosters||!api){console.error('[RM27] roster bridge: game database not ready');return;}
 const emoji={'حارس':'🧤','دفاع':'🛡️','وسط':'🎯','هجوم':'⚽','غير محدد':'⚽'};
 const leagues=data.meta.clubsByLeague||{};
 api.populateClubs=function(){const league=document.getElementById('bm44-league')?.value;const sel=document.getElementById('bm43-club');if(!sel)return;sel.replaceChildren();for(const name of (db.leagues[league]||[])){const option=document.createElement('option');option.value=name;option.textContent=name;sel.appendChild(option);}const note=document.getElementById('bm44-roster-note');if(note)note.textContent=`${league||'الدوري'}: ${(db.leagues[league]||[]).length} نادياً في قاعدة الموسم.`;};
 // Source rosters replace generated/reference rosters for every imported top division.
 for(const league of Object.keys(leagues)){
   db.leagues[league]=[];
   for(const key of Object.keys(rosters))if(key.startsWith(league+'::'))rosters[key]=[];
 }
 const grouped={};
 for(const row of data.players){
   const league=row.league,club=row.club,key=league+'::'+club;
   if(!db.leagues[league])db.leagues[league]=[];
   if(!db.leagues[league].includes(club))db.leagues[league].push(club);
   (grouped[key]??=[]).push({
     id:row.id,dbId:row.dbId,sourcePlayerId:row.playerQid||row.dbId,
     n:row.name,pos:row.position,age:row.age,r:60,price:0.5,wage:0.006,
     club,league,emoji:emoji[row.position]||'⚽',shirtNumber:row.shirtNumber,
     nationality:row.nationality,nationalityFlag:row.nationalityFlag,
     playerQid:row.playerQid,fitness:100,morale:75,contractYears:2,
     photoUrl:row.photoUrl||null,photoKind:row.photoUrl?'licensed_player_photo':'no_licensed_photo',
     photoRightsStatus:row.photoUrl?'open_license':null,photoSourcePage:row.photoPage||null,
     photoLicense:row.photoLicense||null,photoAuthor:row.photoAuthor||null,
     fullName:row.fullName||null,heightCm:row.heightCm||null,
     dataProvenance:{status:'source_recorded',source:'OpenFootballBase-Data / Wikipedia 2026/27 squad snapshot',
       sourceUrl:row.sourceUrl,playerPageUrl:row.playerPageUrl,sourceTitle:row.sourceTitle,
       sourceRevision:row.sourceRevision,sourceSection:row.sourceSection,confidence:row.confidence,
       listedIn:row.listedIn,competitionCode:row.competitionCode,countryCode:row.countryCode,
       stint:row.stint,checkedAt:data.meta.generatedAt,ageKnown:row.ageKnown,
       ratingAndValue:'game-balance defaults only; not source data',
       defaultRating:60,defaultMarketValueEURm:0.5,
       note:'قائمة موسم 2026/27 من مصدر مفتوح. التقييم 60 والقيمة 0.5 مليون يورو افتراضات توازن داخل اللعبة وليست بيانات حقيقية. الصورة مضافة فقط عند وجود ترخيص مفتوح مسجل.'}
   });
 }
 for(const [key,list] of Object.entries(grouped))rosters[key]=list;
 // Reinitialize career club selectors after adding source leagues and clubs.
 try{api.init();}catch(e){console.warn('[RM27] selector refresh',e);}
 window.RM27_DATABASE={meta:data.meta,leagues:Object.keys(leagues),counts:{leagues:Object.keys(leagues).length,sourceSeasonPlayers:data.meta.mergedUniquePlayers,sourceSeasonClubs:data.meta.uniqueClubCompetitionPairs},players:data.players};
 const oldSummary=api.getDatabaseSummary;
 api.getDatabaseSummary=()=>({...((typeof oldSummary==='function'&&oldSummary())||{}),sourceSeasonPlayers:data.meta.mergedUniquePlayers,sourceSeasonClubs:data.meta.uniqueClubCompetitionPairs});
 if(window.BM47){window.BM47.summary=()=>({...window.RM27_DATABASE.counts,players:data.meta.mergedUniquePlayers,sourceRecorded:data.meta.mergedUniquePlayers,verified:0,fictional:0});}
 if(window.BM47&&window.BM44_currentLeague)try{window.BM47.syncMarket();}catch(e){console.warn('[RM27] market refresh',e);}
 const status=document.getElementById('rm27-open-data-status');if(status)status.textContent=`تم تحميل ${data.meta.mergedUniquePlayers.toLocaleString('en-US')} لاعباً من ${data.meta.uniqueClubCompetitionPairs.toLocaleString('en-US')} نادياً في ${data.meta.uniqueLeagues.toLocaleString('en-US')} دوري/مسابقة من موسم 2026/27. صور مرخصة: ${data.meta.licensedPhotoRecords.toLocaleString('en-US')}.`;
 window.dispatchEvent(new CustomEvent('rm27:source-rosters-loaded',{detail:data.meta}));
 console.info('[RM27] 2026/27 source squads loaded',data.meta);
})();
'''.replace('__RM27_PAYLOAD__', json.dumps(payload, ensure_ascii=False, separators=(',', ':')))
        out_js = Path(args.out_js)
        out_js.write_text(js, encoding='utf-8')
        html_path = Path(args.html)
        if not html_path.exists():
            raise SystemExit(f'HTML file not found: {html_path}')
        html = html_path.read_text(encoding='utf-8')
        tag = '<script src="rm27-seasonal-rosters.js"></script>'
        if tag not in html:
            idx = html.lower().rfind('</body>')
            if idx < 0: raise SystemExit('Could not find </body> in index.html')
            html = html[:idx] + '\n' + tag + '\n' + html[idx:]
        html = html.replace('RM27 — RAYES MANAGER 2027', 'RM27 — RAYES MANAGER 2027 | v7.6')
        html_path.write_text(html, encoding='utf-8')
        assets = Path(args.assets)
        assets.mkdir(parents=True, exist_ok=True)
        (assets / 'index.html').write_text(html, encoding='utf-8')
        (assets / 'rm27-seasonal-rosters.js').write_text(js, encoding='utf-8')
        print(json.dumps({'season':'2026/27','players':len(records),'clubs':sum(counts.values()),'clubsByLeague':counts,'outputJS':str(out_js),'androidAssets':str(assets)},ensure_ascii=False,indent=2))

if __name__ == '__main__':
    main()
